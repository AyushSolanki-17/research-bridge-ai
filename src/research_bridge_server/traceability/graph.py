"""Finds what can be reached by following links. It knows no database."""

from collections import defaultdict, deque
from collections.abc import Iterable

from research_bridge_server.traceability.models import Link, RecordKind

Node = tuple[RecordKind, str]
Edge = tuple[Node, Node]


def ends_of(link: Link) -> Edge:
    """Return the two records that a link joins."""
    return (link.from_kind, link.from_id), (link.to_kind, link.to_id)


def without_repeats(stored: list[Link], from_fields: list[Link]) -> list[Link]:
    """Add the links that fields make, except between records that a stored link already joins."""
    joined = {frozenset(ends_of(link)) for link in stored}
    return stored + [link for link in from_fields if frozenset(ends_of(link)) not in joined]


def find_connected(start: Node, links: Iterable[Link]) -> tuple[set[Node], set[Node]]:
    """Return every record connected to the start, and those reached in one direction only."""
    down = [ends_of(link) for link in links]
    up = [(target, source) for source, target in down]
    return _reachable(start, up + down), _reachable(start, up) | _reachable(start, down)


def _reachable(
    start: Node,
    edges: Iterable[Edge],
) -> set[Node]:
    """Return the start and every record that the edges lead to from it."""
    following: dict[Node, list[Node]] = defaultdict(list)
    for source, target in edges:
        following[source].append(target)
    visited = {start}
    queue = deque([start])
    while queue:
        for neighbor in following.get(queue.popleft(), ()):
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append(neighbor)
    return visited
