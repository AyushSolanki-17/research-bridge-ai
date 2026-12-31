"""New code must follow the structure. Old problems are listed in known_problems.txt.

A known problem may shrink but not grow, and its line must go once it is fixed.
"""

from pathlib import Path

import pytest
from architecture import find_problems

SOURCE = Path(__file__).parent.parent / "src"
PACKAGE = next(path for path in SOURCE.iterdir() if (path / "__init__.py").is_file())
KNOWN = Path(__file__).parent / "known_problems.txt"


def read_known() -> dict[str, int]:
    lines = [line for line in KNOWN.read_text().splitlines() if line and line[0] != "#"]
    return {key: int(size) for key, size in (line.rsplit(" ", 1) for line in lines)}


def test_no_new_code_breaks_the_structure():
    known = read_known()
    new = [entry for entry in find_problems(PACKAGE) if entry.size > known.get(entry.key, 0)]

    assert not new, "Fix the code. Do not add to known_problems.txt:\n" + "\n".join(
        f"- {entry.key}: {entry.fix}" for entry in new
    )


def test_a_fixed_problem_is_removed_from_the_list():
    fixed = sorted(set(read_known()) - {entry.key for entry in find_problems(PACKAGE)})

    assert not fixed, "Well done. Delete these lines from known_problems.txt:\n" + "\n".join(fixed)


MANY_METHODS = "class Big:\n" + "".join(f"    def m{i}(self): ...\n" for i in range(16))
LONG_FUNCTION = "def long():\n" + "    x = 1\n" * 41


@pytest.mark.parametrize(
    ("rule", "files"),
    [
        ("file-too-long", {"tickets/service.py": "x = 1\n" * 301}),
        ("function-too-long", {"tickets/service.py": LONG_FUNCTION}),
        ("class-too-big", {"tickets/service.py": MANY_METHODS}),
        ("size-rule-silenced", {"tickets/service.py": "x = 1  # noqa: S101, C901\n"}),
        ("vague-name", {"home/service.py": ""}),
        ("vague-name", {"tickets/ticket_utils.py": ""}),
        ("web-outside-router", {"tickets/service.py": "from fastapi import HTTPException\n"}),
        ("database-in-models", {"tickets/models.py": "from sqlalchemy import select\n"}),
        ("query-outside-repository", {"tickets/service.py": "connection.execute(1)\n"}),
        ("foreign-repository", {"tickets/service.py": "from app.sprints.repository import X\n"}),
        ("shared-imports-folder", {"core/clock.py": "from app.tickets.models import X\n"}),
        ("raw-sql", {"tickets/repository.py": "c.execute(text('SELECT 1'))\n"}),
        ("schema-elsewhere", {"tickets/router.py": "class A(BaseModel):\n    x: int\n"}),
        ("schema-name", {"tickets/schemas.py": "class NewTicket(BaseModel):\n    x: int\n"}),
        ("raw-sql", {"tickets/repository.py": "c.execute(f'SELECT {x}')\n"}),
        ("broad-except", {"tickets/service.py": "try: ...\nexcept Exception: ...\n"}),
        ("broad-except", {"tickets/service.py": "try: ...\nexcept: ...\n"}),
        (
            "repeated-table",
            {"a/repository.py": 'Table("t", m)\n', "b/repository.py": 'Table("t", m)\n'},
        ),
        (
            "import-circle",
            {
                "a/service.py": "from app.b.service import B\n",
                "b/service.py": "def f():\n    from app.a.service import A\n",
            },
        ),
    ],
)
def test_each_broken_rule_is_found(tmp_path, rule, files):
    package = write_package(tmp_path, files)

    assert {entry.rule for entry in find_problems(package)} == {rule}


def test_code_in_the_right_place_has_no_problems(tmp_path):
    package = write_package(
        tmp_path,
        {
            "core/http.py": "from fastapi import Request\n",
            "sprints/service.py": "class SprintService: ...\n",
            "tickets/router.py": "from fastapi import APIRouter\n",
            "tickets/models.py": "from dataclasses import dataclass\n",
            "tickets/repository.py": 'Table("tickets", m)\nconnection.execute(1)\n',
            "tickets/service.py": "from app.sprints.service import SprintService\n",
        },
    )

    assert find_problems(package) == []


def write_package(folder: Path, files: dict[str, str]) -> Path:
    package = folder / "app"
    for name, text in files.items():
        file = package / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
    return package
