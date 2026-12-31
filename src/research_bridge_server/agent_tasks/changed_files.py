"""Warns when two open tasks change the same files."""

from collections.abc import Sequence

from research_bridge_server.agent_tasks.models import AgentTaskRow
from research_bridge_server.agent_tasks.task_repository import TaskRepository


def note_changed_files(
    tasks: TaskRepository, row: AgentTaskRow, changed_files: Sequence[str]
) -> list[str]:
    """Save the files a task changed and warn every open task that changes the same ones."""
    cleaned = [item.strip().removeprefix("./") for item in changed_files if item.strip()]
    if not cleaned:
        return list(row.file_warnings)
    merged = tuple(dict.fromkeys([*row.changed_files, *cleaned]))
    warnings = list(row.file_warnings)
    place = row.repository or "this project"
    for other in tasks.list_open_beside(row):
        overlap = sorted(set(merged) & set(other.changed_files))
        if not overlap:
            continue
        files_text = ", ".join(overlap)
        mine = f"File overlap with task {other.id} in {place}: {files_text}."
        theirs = f"File overlap with task {row.id} in {place}: {files_text}."
        if mine not in warnings:
            warnings.append(mine)
        if theirs not in other.file_warnings:
            tasks.update(other.id, file_warnings=[*other.file_warnings, theirs])
    tasks.update(row.id, changed_files=list(merged), file_warnings=warnings)
    return warnings
