from __future__ import annotations

from collections.abc import Hashable
from typing import TypeVar


NodeT = TypeVar("NodeT", bound=Hashable)


def add_undirected_edge(graph: dict[NodeT, list[NodeT]], left: NodeT, right: NodeT) -> None:
    if left not in graph or right not in graph:
        raise ValueError(f"Edge references an unknown node: {left!r}, {right!r}")
    if left == right:
        raise ValueError(f"Self edge is not allowed: {left!r}")
    graph[left].append(right)
    graph[right].append(left)


def validate_tree(graph: dict[NodeT, list[NodeT]], edge_count: int) -> None:
    if not graph:
        raise ValueError("Graph is empty")
    expected_edges = len(graph) - 1
    if edge_count != expected_edges:
        raise ValueError(
            f"Expected a connected tree with {expected_edges} edges, found {edge_count}"
        )

    start = next(iter(graph))
    if len(connected_nodes(graph, start)) != len(graph):
        raise ValueError("Graph is not connected")


def tree_path(graph: dict[NodeT, list[NodeT]], start: NodeT, end: NodeT) -> tuple[NodeT, ...]:
    if start not in graph or end not in graph:
        raise ValueError(f"Path endpoints are not in the graph: {start!r}, {end!r}")

    previous: dict[NodeT, NodeT | None] = {start: None}
    queue = [start]
    for current in queue:
        if current == end:
            break
        for neighbor in graph[current]:
            if neighbor not in previous:
                previous[neighbor] = current
                queue.append(neighbor)

    if end not in previous:
        raise ValueError(f"No graph path connects {start!r} to {end!r}")

    path = [end]
    while path[-1] != start:
        prior = previous[path[-1]]
        if prior is None:
            raise ValueError(f"No graph path connects {start!r} to {end!r}")
        path.append(prior)
    path.reverse()
    return tuple(path)


def connected_nodes(graph: dict[NodeT, list[NodeT]], start: NodeT) -> set[NodeT]:
    seen = {start}
    stack = [start]
    while stack:
        current = stack.pop()
        for neighbor in graph[current]:
            if neighbor not in seen:
                seen.add(neighbor)
                stack.append(neighbor)
    return seen
