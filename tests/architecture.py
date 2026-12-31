"""Finds code that breaks the structure described in `.agents/skills/design-code`."""

import ast
import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

MAX_FILE_LINES = 300
MAX_FUNCTION_LINES = 40
MAX_CLASS_METHODS = 15

SHARED_FOLDERS = frozenset({"core", "database"})
SCREEN_NAMES = frozenset(
    {
        "button",
        "card",
        "home",
        "page",
        "panel",
        "screen",
        "sidebar",
        "tab",
        "view",
        "views",
        "widget",
    }
)
VAGUE_NAMES = frozenset({"base", "common", "helper", "helpers", "manager", "misc", "util", "utils"})
_QUERY_METHODS = frozenset({"execute", "scalar", "scalars", "exec_driver_sql"})
_RAW_SQL_CALLS = frozenset({"text", "literal_column", "exec_driver_sql", "DDL"})
_SIZE_RULES = re.compile(r"#\s*noqa:[^#]*\b(C901|PLR09\d\d)\b")
_WEB_FILES = re.compile(r"(^|_)(router|routes|tools|dependencies)$")
_REPOSITORY_FILES = re.compile(r"(^|_)(repository|store)$")
_PURE_FILES = re.compile(r"(^|_)models$")

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


@dataclass(frozen=True, slots=True)
class Problem:
    """One broken rule. `size` is how far it goes, so that a known problem cannot grow."""

    rule: str
    place: str
    size: int
    fix: str

    @property
    def key(self) -> str:
        """Names the problem without line numbers, so that it survives other edits."""
        return f"{self.rule} {self.place}"


@dataclass(frozen=True, slots=True)
class SourceFile:
    """One parsed file of the package."""

    path: Path
    text: str
    tree: ast.Module

    @property
    def folder(self) -> str:
        """The record folder, or an empty string for a file in the package root."""
        return self.path.parts[0] if len(self.path.parts) > 1 else ""

    @property
    def is_shared(self) -> bool:
        """Whether it is technical code: the root, `core` or `database`."""
        return self.folder == "" or self.folder in SHARED_FOLDERS

    def imports(self) -> Iterator[str]:
        """Every imported module, also inside functions."""
        for node in ast.walk(self.tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                yield node.module
            elif isinstance(node, ast.Import):
                yield from (name.name for name in node.names)


def find_problems(package: Path) -> list[Problem]:
    """Return every broken rule in the package, except in its migrations."""
    files = [
        SourceFile(path.relative_to(package), text := path.read_text(), ast.parse(text))
        for path in sorted(package.rglob("*.py"))
        if "versions" not in path.parts
    ]
    problems = [problem for file in files for problem in _check_file(file, package.name)]
    return [*problems, *_find_repeated_tables(files), *_find_circles(files, package.name)]


def _check_file(file: SourceFile, package: str) -> Iterator[Problem]:
    yield from _check_sizes(file)
    yield from _check_names(file)
    yield from _check_layers(file)
    yield from _check_neighbours(file, package)
    yield from _check_shared_code(file, package)
    yield from _check_raw_sql(file)
    yield from _check_schemas(file)
    yield from _check_broad_excepts(file)


def _check_sizes(file: SourceFile) -> Iterator[Problem]:
    lines = len(file.text.splitlines())
    if lines > MAX_FILE_LINES:
        fix = f"{lines} lines, at most {MAX_FILE_LINES}. Look for a second job and split it."
        yield Problem("file-too-long", str(file.path), lines, fix)
    for node in ast.walk(file.tree):
        if isinstance(node, _FUNCTIONS):
            length = (node.end_lineno or node.lineno) - node.lineno + 1
            if length > MAX_FUNCTION_LINES:
                fix = f"{length} lines, at most {MAX_FUNCTION_LINES}. Move steps to functions."
                yield Problem("function-too-long", f"{file.path}::{node.name}", length, fix)
        elif isinstance(node, ast.ClassDef):
            methods = sum(isinstance(entry, _FUNCTIONS) for entry in node.body)
            if methods > MAX_CLASS_METHODS:
                fix = f"{methods} methods, at most {MAX_CLASS_METHODS}. Give each job a class."
                yield Problem("class-too-big", f"{file.path}::{node.name}", methods, fix)
    if silenced := len(_SIZE_RULES.findall(file.text)):
        fix = "A size or complexity rule is switched off with noqa. Split the code instead."
        yield Problem("size-rule-silenced", str(file.path), silenced, fix)


def _check_names(file: SourceFile) -> Iterator[Problem]:
    for part in file.path.with_suffix("").parts:
        if bad := (SCREEN_NAMES | VAGUE_NAMES) & set(part.split("_")):
            fix = f"'{min(bad)}' names a screen or nothing. Name the record or the action."
            yield Problem("vague-name", str(file.path), 1, fix)


def _check_layers(file: SourceFile) -> Iterator[Problem]:
    if file.is_shared:
        return
    name = file.path.stem
    libraries = {module.split(".")[0] for module in file.imports()}
    if libraries & {"fastapi", "starlette"} and not _WEB_FILES.search(name):
        fix = "Only router, tools and dependencies may know about the web. Raise our own error."
        yield Problem("web-outside-router", str(file.path), 1, fix)
    if "sqlalchemy" in libraries and _PURE_FILES.search(name):
        fix = "Models hold rules and know no database. Move this to the repository."
        yield Problem("database-in-models", str(file.path), 1, fix)
    if _REPOSITORY_FILES.search(name):
        return
    queries = sum(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in _QUERY_METHODS
        for node in ast.walk(file.tree)
    )
    if queries:
        fix = f"{queries} queries outside a repository. Move them to the folder's repository.py."
        yield Problem("query-outside-repository", str(file.path), queries, fix)


def _check_neighbours(file: SourceFile, package: str) -> Iterator[Problem]:
    for module in sorted(set(file.imports())):
        folder, _, rest = module.removeprefix(f"{package}.").partition(".")
        is_ours = module.startswith(f"{package}.")
        if is_ours and rest and folder != file.folder and _REPOSITORY_FILES.search(rest):
            fix = f"It uses the repository of {folder}. Call that folder's service instead."
            yield Problem("foreign-repository", f"{file.path} -> {folder}.{rest}", 1, fix)


def _check_shared_code(file: SourceFile, package: str) -> Iterator[Problem]:
    if file.folder not in SHARED_FOLDERS:
        return
    ours = {m.removeprefix(f"{package}.").split(".")[0] for m in file.imports() if package in m}
    for folder in sorted(ours - SHARED_FOLDERS - {package}):
        fix = f"Shared code may not know {folder}. Pass in what it needs, or move the shared part."
        yield Problem("shared-imports-folder", f"{file.path} -> {folder}", 1, fix)


def _check_raw_sql(file: SourceFile) -> Iterator[Problem]:
    """Only `database` may write SQL by hand, for commands that have no typed form."""
    if file.folder == "database":
        return
    raw = sum(isinstance(node, ast.Call) and _is_raw_sql(node) for node in ast.walk(file.tree))
    if raw:
        fix = "SQL written by hand. Build the query from the columns in database/tables."
        yield Problem("raw-sql", str(file.path), raw, fix)


def _is_raw_sql(call: ast.Call) -> bool:
    name = ast.unparse(call.func).split(".")[-1]
    if name in _RAW_SQL_CALLS:
        return True
    first = call.args[0] if call.args else None
    is_words = isinstance(first, ast.JoinedStr) or (
        isinstance(first, ast.Constant) and isinstance(first.value, str)
    )
    return name in _QUERY_METHODS and is_words


def _check_schemas(file: SourceFile) -> Iterator[Problem]:
    if file.is_shared:
        return
    is_schema_file = file.path.stem.endswith("schemas")
    for node in file.tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        place = f"{file.path}::{node.name}"
        if not is_schema_file and "BaseModel" in {ast.unparse(base) for base in node.bases}:
            yield Problem("schema-elsewhere", place, 1, "Move it to the folder's schemas.py.")
        elif is_schema_file and not node.name.endswith(("Request", "Response")):
            fix = "Name it after what it is, such as CreateTicketRequest or TicketResponse."
            yield Problem("schema-name", place, 1, fix)


def _check_broad_excepts(file: SourceFile) -> Iterator[Problem]:
    broad = sum(
        isinstance(node, ast.ExceptHandler)
        and (node.type is None or ast.unparse(node.type) in {"Exception", "BaseException"})
        for node in ast.walk(file.tree)
    )
    if broad:
        fix = "Catch the error you can handle. Only a border of the program may catch everything."
        yield Problem("broad-except", str(file.path), broad, fix)


def _find_repeated_tables(files: list[SourceFile]) -> Iterator[Problem]:
    places: dict[str, list[str]] = defaultdict(list)
    for file in files:
        for node in ast.walk(file.tree):
            if _is_table(node):
                places[str(node.args[0].value)].append(str(file.path))
    for table, found in sorted(places.items()):
        if len(found) > 1:
            fix = f"Described in {', '.join(found)}. Describe it once and import it."
            yield Problem("repeated-table", table, len(found), fix)


def _is_table(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and ast.unparse(node.func) in {"Table", "sa.Table"}
        and bool(node.args)
        and isinstance(node.args[0], ast.Constant)
    )


def _find_circles(files: list[SourceFile], package: str) -> Iterator[Problem]:
    """Report each import that is part of a circle between folders."""
    needs: dict[str, set[str]] = defaultdict(set)
    folders = {file.folder for file in files if not file.is_shared}
    for file in files:
        for module in file.imports():
            target = module.removeprefix(f"{package}.").split(".")[0]
            if file.folder in folders and target in folders and target != file.folder:
                needs[file.folder].add(target)
    try:
        TopologicalSorter(needs).prepare()
    except CycleError:
        for source, target in sorted((a, b) for a in needs for b in needs[a]):
            if source in _reachable(target, needs):
                fix = "These folders import each other in a circle. Use an event or a port."
                yield Problem("import-circle", f"{source} -> {target}", 1, fix)


def _reachable(start: str, needs: dict[str, set[str]]) -> set[str]:
    seen: set[str] = set()
    waiting = [start]
    while waiting:
        folder = waiting.pop()
        if folder not in seen:
            seen.add(folder)
            waiting.extend(needs.get(folder, ()))
    return seen
