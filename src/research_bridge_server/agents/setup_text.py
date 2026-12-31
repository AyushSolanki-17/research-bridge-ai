"""Setup commands and safe repository file updates for connecting agents."""

import argparse
import difflib
import json
import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

CHECKED_ON = "2026-12-31"
SERVER_NAME = "research-bridge"
TOKEN_PLACEHOLDER = "YOUR_TOKEN"  # noqa: S105 (the person puts their own here)
TOKEN_VARIABLE = "RESEARCH_BRIDGE_TOKEN"  # noqa: S105 (a name, not a token)
SECTION_START = "<!-- research-bridge:start -->"
SECTION_END = "<!-- research-bridge:end -->"


class SetupAgent(StrEnum):
    """Supported agent tools that connect over Streamable HTTP MCP."""

    CLAUDE_CODE = "claude-code"
    CODEX = "codex"
    ANTIGRAVITY = "antigravity"
    CURSOR = "cursor"


@dataclass(frozen=True, slots=True)
class SetupInstruction:
    """Copy-ready instructions for connecting one agent."""

    command: str
    file: str
    text: str
    checked_on: str


@dataclass(frozen=True, slots=True)
class FileChange:
    """A planned edit to one file in a repository."""

    path: Path
    before: str | None
    after: str | None


def build_setup(agent: SetupAgent, mcp_url: str) -> SetupInstruction:
    """Return the documented command and settings text for connecting an agent.

    The person replaces YOUR_TOKEN with the token of a new connection. An empty command means the
    agent has none for this, so the text goes into the file.
    """
    url = mcp_url.rstrip("/")
    bearer = {"Authorization": f"Bearer {TOKEN_PLACEHOLDER}"}
    if agent is SetupAgent.CLAUDE_CODE:
        entry: dict[str, object] = {"type": "http", "url": url, "headers": bearer}
        command = (
            f"claude mcp add --transport http {SERVER_NAME} {url} "
            f'--header "Authorization: Bearer {TOKEN_PLACEHOLDER}"'
        )
        return _json_instruction(command, ".mcp.json", entry)
    if agent is SetupAgent.CODEX:
        command = f"codex mcp add {SERVER_NAME} --url {url} --bearer-token-env-var {TOKEN_VARIABLE}"
        text = (
            f'[mcp_servers.{SERVER_NAME}]\nurl = "{url}"\n'
            f'bearer_token_env_var = "{TOKEN_VARIABLE}"\n\n'
            f"# Set this where you start Codex:\n# export {TOKEN_VARIABLE}={TOKEN_PLACEHOLDER}\n"
        )
        return SetupInstruction(command, "~/.codex/config.toml", text, CHECKED_ON)
    if agent is SetupAgent.ANTIGRAVITY:
        entry = {"serverUrl": url, "headers": bearer}
        return _json_instruction("", ".agents/mcp_config.json", entry)
    return _json_instruction("", ".cursor/mcp.json", {"url": url, "headers": bearer})


def _json_instruction(command: str, file: str, entry: dict[str, object]) -> SetupInstruction:
    text = json.dumps({"mcpServers": {SERVER_NAME: entry}}, indent=2)
    return SetupInstruction(command, file, text, CHECKED_ON)


def plan_repo_connect(
    repo: Path, project_key: str, mcp_url: str, *, remove: bool = False
) -> list[FileChange]:
    """Compute changes to `.mcp.json` and `AGENTS.md` without writing them yet."""
    changes: list[FileChange] = []
    mcp_path = repo / ".mcp.json"
    mcp_change = _plan_mcp_json(mcp_path, mcp_url, remove=remove)
    if mcp_change is not None:
        changes.append(mcp_change)

    agents_path = repo / "AGENTS.md"
    agents_change = _plan_agents_md(agents_path, project_key, remove=remove)
    if agents_change is not None:
        changes.append(agents_change)
    return changes


def apply_changes(changes: list[FileChange]) -> None:
    """Apply planned file edits, deleting a file only if its new content is None."""
    for change in changes:
        if change.after is None:
            if change.path.exists():
                change.path.unlink()
        else:
            change.path.write_text(change.after, encoding="utf-8", newline="")


def _read(path: Path) -> str | None:
    """Read a file with its own line endings, or None if it does not exist."""
    if not path.exists():
        return None
    with path.open(encoding="utf-8", newline="") as handle:
        return handle.read()


def _plan_mcp_json(path: Path, mcp_url: str, *, remove: bool) -> FileChange | None:
    before = _read(path)
    data = _parse_mcp_json(path, before)
    servers = data.get("mcpServers")
    if servers is None:
        servers = {}
    if not isinstance(servers, dict):
        raise TypeError(f"{path} has a non-object 'mcpServers' field. Fix it before running again.")

    if remove:
        if SERVER_NAME not in servers:
            return None
        updated_servers = {key: val for key, val in servers.items() if key != SERVER_NAME}
        updated_data = {**data, "mcpServers": updated_servers}
        if not updated_data["mcpServers"]:
            updated_data.pop("mcpServers")
        after = json.dumps(updated_data, indent=2) + "\n" if updated_data else None
        return FileChange(path=path, before=before, after=after)

    # Claude Code fills the token in from the variable, so no token is written into the folder.
    entry = {
        "type": "http",
        "url": mcp_url.rstrip("/"),
        "headers": {"Authorization": f"Bearer ${{{TOKEN_VARIABLE}:-}}"},
    }
    if servers.get(SERVER_NAME) == entry:
        return None
    updated_data = {**data, "mcpServers": {**servers, SERVER_NAME: entry}}
    after = json.dumps(updated_data, indent=2) + "\n"
    return FileChange(path=path, before=before, after=after)


def _parse_mcp_json(path: Path, content: str | None) -> dict[str, object]:
    if content is None or not content.strip():
        return {}
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError as error:
        raise ValueError(
            f"{path} is not valid JSON ({error.msg}). Fix the file and run again."
        ) from error
    if not isinstance(parsed, dict):
        raise TypeError(f"{path} must contain a JSON object. Fix the file and run again.")
    return parsed


def _plan_agents_md(path: Path, project_key: str, *, remove: bool) -> FileChange | None:
    before = _read(path)
    text = before or ""
    newline = "\r\n" if "\r\n" in text else "\n"
    _require_whole_section(path, text)
    pattern = re.compile(
        rf"(?:\r?\n)*{re.escape(SECTION_START)}.*?{re.escape(SECTION_END)}(?:\r?\n)?",
        re.DOTALL,
    )
    if remove:
        if SECTION_START not in text:
            return None
        cleaned = pattern.sub(newline, text)
        if cleaned.strip():
            return FileChange(path=path, before=before, after=cleaned.lstrip("\r\n"))
        return FileChange(path=path, before=before, after=None)

    lines = (
        SECTION_START,
        f"## Research Bridge ({project_key})",
        "",
        "Before starting work, take a task from the `research-bridge` MCP server with "
        "`list_tasks` and `take_task`. If there is no queued task for you, stop and tell the "
        "person.",
        SECTION_END,
    )
    section = newline.join(lines) + newline
    if SECTION_START in text:
        separator = newline * 2 if text.index(SECTION_START) else ""
        replaced = pattern.sub(lambda _: separator + section, text)
        if replaced == text:
            return None
        return FileChange(path=path, before=before, after=replaced)

    kept = text.rstrip("\r\n")
    prefix = kept + newline * 2 if kept else ""
    return FileChange(path=path, before=before, after=prefix + section)


def _require_whole_section(path: Path, text: str) -> None:
    """Refuse a damaged section, so that no text of the person is taken for ours."""
    starts = text.count(SECTION_START)
    ends = text.count(SECTION_END)
    in_order = starts == 0 or text.find(SECTION_START) < text.find(SECTION_END)
    if starts != ends or starts > 1 or not in_order:
        raise ValueError(
            f"{path} has a damaged Research Bridge section. Remove the lines that hold "
            "'research-bridge:start' or 'research-bridge:end' and run again."
        )


def _describe(change: FileChange) -> str:
    before = (change.before or "").splitlines()
    after = (change.after or "").splitlines()
    target = "removed" if change.after is None else str(change.path)
    diff = difflib.unified_diff(before, after, str(change.path), target, lineterm="")
    return "\n".join(diff)


def main() -> int:
    """CLI entry point used by `make connect repo=/path project=KEY [remove=1]`."""
    parser = argparse.ArgumentParser(description="Add or remove Research Bridge MCP settings.")
    parser.add_argument("--repo", required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--url", default="http://127.0.0.1:8000/mcp")
    parser.add_argument("--remove", action="store_true")
    parser.add_argument("--yes", action="store_true")
    args = parser.parse_args()

    repo = Path(args.repo).expanduser().resolve()
    if not repo.is_dir():
        raise SystemExit(f"Folder does not exist: {repo}")
    try:
        changes = plan_repo_connect(repo, args.project, args.url, remove=args.remove)
    except (OSError, TypeError, ValueError) as error:
        raise SystemExit(f"Nothing was changed. {error}") from error
    if not changes:
        print("No changes needed.")  # noqa: T201
        return 0
    for change in changes:
        print(_describe(change))  # noqa: T201
    if not args.yes and not _confirmed():
        print("Cancelled. No files changed.")  # noqa: T201
        return 0
    apply_changes(changes)
    print("Done.")  # noqa: T201
    if not args.remove:
        print(  # noqa: T201
            f"Make a connection token and set {TOKEN_VARIABLE} to it where you start the agent."
        )
    return 0


def _confirmed() -> bool:
    try:
        reply = input("Apply these changes? [y/N] ")
    except (EOFError, KeyboardInterrupt):
        return False
    return reply.strip().lower() in {"y", "yes"}


if __name__ == "__main__":
    raise SystemExit(main())
