"""Setup commands and safe repository file updates for connecting agents."""

import argparse
import json
import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

CHECKED_ON = "2026-12-31"
SERVER_NAME = "research-bridge"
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
    """Return the documented command and settings text for connecting an agent."""
    url = mcp_url.rstrip("/")
    if agent is SetupAgent.CLAUDE_CODE:
        text = json.dumps(
            {"mcpServers": {SERVER_NAME: {"type": "streamable-http", "url": url}}},
            indent=2,
        )
        return SetupInstruction(
            command=f"claude mcp add --transport http {SERVER_NAME} {url}",
            file=".mcp.json",
            text=text,
            checked_on=CHECKED_ON,
        )
    if agent is SetupAgent.CODEX:
        return SetupInstruction(
            command=f"codex mcp add {SERVER_NAME} --url {url}",
            file="~/.codex/config.toml",
            text=f'[mcp_servers.{SERVER_NAME}]\nurl = "{url}"\n',
            checked_on=CHECKED_ON,
        )
    if agent is SetupAgent.ANTIGRAVITY:
        text = json.dumps(
            {"mcpServers": {SERVER_NAME: {"serverUrl": url}}},
            indent=2,
        )
        return SetupInstruction(
            command="",
            file=".agents/mcp_config.json",
            text=text,
            checked_on=CHECKED_ON,
        )
    text = json.dumps({"mcpServers": {SERVER_NAME: {"url": url}}}, indent=2)
    return SetupInstruction(
        command="",
        file=".cursor/mcp.json",
        text=text,
        checked_on=CHECKED_ON,
    )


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
            change.path.write_text(change.after, encoding="utf-8")


def _plan_mcp_json(path: Path, mcp_url: str, *, remove: bool) -> FileChange | None:
    before = path.read_text(encoding="utf-8") if path.exists() else None
    data = _parse_mcp_json(path, before)
    servers = data.get("mcpServers")
    if servers is None:
        servers = {}
    if not isinstance(servers, dict):
        raise TypeError(
            f"{path} has a non-object 'mcpServers' field. Fix it before running again."
        )

    if remove:
        if SERVER_NAME not in servers:
            return None
        updated_servers = {key: val for key, val in servers.items() if key != SERVER_NAME}
        updated_data = {**data, "mcpServers": updated_servers}
        if not updated_data["mcpServers"]:
            updated_data.pop("mcpServers")
        after = json.dumps(updated_data, indent=2) + "\n" if updated_data else None
        return FileChange(path=path, before=before, after=after)

    entry = {"type": "streamable-http", "url": mcp_url.rstrip("/")}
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
    before = path.read_text(encoding="utf-8") if path.exists() else None
    text = before or ""
    pattern = re.compile(
        rf"\n*{re.escape(SECTION_START)}.*?{re.escape(SECTION_END)}\n*",
        re.DOTALL,
    )
    if remove:
        if SECTION_START not in text:
            return None
        cleaned = pattern.sub("\n\n", text).strip()
        after = f"{cleaned}\n" if cleaned else None
        return FileChange(path=path, before=before, after=after)

    section = (
        f"{SECTION_START}\n"
        f"## Research Bridge ({project_key})\n\n"
        "Before starting work, take a task from the `research-bridge` MCP server with "
        "`list_tasks` and `take_task`. If there is no queued task for you, stop and tell the "
        "person.\n"
        f"{SECTION_END}\n"
    )
    if SECTION_START in text and SECTION_END in text:
        replaced = pattern.sub(f"\n\n{section}", text).lstrip("\n")
        if replaced == text:
            return None
        return FileChange(path=path, before=before, after=replaced)

    prefix = f"{text.rstrip()}\n\n" if text.strip() else ""
    after = f"{prefix}{section}"
    return FileChange(path=path, before=before, after=after)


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
    changes = plan_repo_connect(repo, args.project, args.url, remove=args.remove)
    if not changes:
        print("No changes needed.")  # noqa: T201
        return 0
    for change in changes:
        action = "DELETE" if change.after is None else "UPDATE"
        print(f"--- {action} {change.path} ---")  # noqa: T201
        print(change.after or "")  # noqa: T201
    if not args.yes:
        reply = input("Apply these changes? [y/N] ").strip().lower()
        if reply not in {"y", "yes"}:
            print("Cancelled. No files changed.")  # noqa: T201
            return 0
    apply_changes(changes)
    print("Done.")  # noqa: T201
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
