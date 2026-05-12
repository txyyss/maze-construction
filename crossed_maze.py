#!/usr/bin/env python3
from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Literal

from scheme_matrix import parse_scheme_int_matrix as parse_int_matrix


Cell = tuple[int, int]
Point = tuple[float, float]
Segment = tuple[Point, Point]
Side = Literal["north", "south", "east", "west"]
CrossingMode = Literal["random", "horizontal-over", "vertical-over"]
Axis = Literal["horizontal", "vertical"]


@dataclass(frozen=True)
class CellBox:
    x1: float
    x2: float
    x3: float
    x4: float
    y1: float
    y2: float
    y3: float
    y4: float

TILE_DIRECTIONS: dict[int, tuple[Side, ...]] = {
    1: ("north", "east"),
    2: ("south", "east"),
    3: ("south", "west"),
    4: ("north", "west"),
    5: ("north", "south"),
    6: ("west", "east"),
    7: ("north", "south", "east", "west"),
    8: (),
}

TILE_NAMES: dict[int, str] = {
    1: "turn-north-east",
    2: "turn-south-east",
    3: "turn-south-west",
    4: "turn-north-west",
    5: "straight-north-south",
    6: "straight-east-west",
    7: "cross",
    8: "empty",
}

SIDE_DELTA: dict[Side, Cell] = {
    "north": (-1, 0),
    "south": (1, 0),
    "east": (0, 1),
    "west": (0, -1),
}

OPPOSITE_SIDE: dict[Side, Side] = {
    "north": "south",
    "south": "north",
    "east": "west",
    "west": "east",
}


@dataclass
class Node:
    row: int
    col: int
    layer: str
    links: set[str] = field(default_factory=set)

    @property
    def node_id(self) -> str:
        return node_id(self.layer, self.row, self.col)


@dataclass
class UnionFind:
    parent: dict[str, str]

    @classmethod
    def from_nodes(cls, nodes: Iterable[str]) -> "UnionFind":
        return cls({node: node for node in nodes})

    def find(self, node: str) -> str:
        parent = self.parent[node]
        if parent != node:
            self.parent[node] = self.find(parent)
        return self.parent[node]

    def union(self, left: str, right: str) -> bool:
        left_root = self.find(left)
        right_root = self.find(right)
        if left_root == right_root:
            return False
        self.parent[right_root] = left_root
        return True

    def add(self, node: str) -> None:
        if node in self.parent:
            raise ValueError(f"Duplicate union-find node: {node}")
        self.parent[node] = node


@dataclass(frozen=True)
class CrossedTileModel:
    rows: int
    cols: int
    tile_codes: tuple[tuple[int, ...], ...]
    cells: tuple[tuple[dict[str, object], ...], ...]
    nodes: tuple[dict[str, object], ...]
    links: tuple[dict[str, object], ...]
    fixed_links: tuple[dict[str, object], ...]
    crossings: tuple[dict[str, object], ...]
    openings: tuple[dict[str, object], ...]
    algorithm: dict[str, object]
    source: dict[str, object]

    def to_json_dict(self) -> dict[str, object]:
        return {
            "schema": "weave-tile-maze-v1",
            "rows": self.rows,
            "cols": self.cols,
            "tile_codes": [list(row) for row in self.tile_codes],
            "cells": [[dict(cell) for cell in row] for row in self.cells],
            "nodes": [dict(node) for node in self.nodes],
            "links": [dict(link) for link in self.links],
            "fixed_links": [dict(link) for link in self.fixed_links],
            "crossings": [dict(crossing) for crossing in self.crossings],
            "openings": [dict(opening) for opening in self.openings],
            "algorithm": self.algorithm,
            "source": self.source,
        }


def parse_scheme_int_matrix(path: Path) -> list[list[int]]:
    return parse_int_matrix(path, TILE_DIRECTIONS)


def build_model(
    solution_file: Path,
    seed: int | None,
    crossing_mode: CrossingMode = "random",
) -> CrossedTileModel:
    matrix = parse_scheme_int_matrix(solution_file)
    rows = len(matrix)
    cols = len(matrix[0])
    rng = random.Random(seed)

    nodes = make_initial_over_nodes(rows, cols)
    crossing_axes: dict[str, Axis] = {}
    crossing_sources: dict[str, str] = {}
    candidates = initial_kruskal_candidates(rows, cols)
    uf = UnionFind.from_nodes(nodes)
    fixed_links: list[dict[str, object]] = []
    openings = find_openings(matrix)
    solution_path = find_solution_path(matrix)
    path_neighbor_pairs = partition_path(solution_path)

    for row in range(rows):
        for col in range(cols):
            if matrix[row][col] == 7:
                crossing_links = add_crossing(
                    row,
                    col,
                    choose_crossing_over(crossing_mode, rng),
                    "source-tile",
                    nodes,
                    crossing_axes,
                    crossing_sources,
                    uf,
                    candidates,
                    require_unlinked=True,
                    require_success=True,
                )
                fixed_links.extend(crossing_links)
                cell = (row, col)
                path_neighbor_pairs = [
                    pair
                    for pair in path_neighbor_pairs
                    if cell not in pair
                ]

    fixed_links.extend(
        add_fixed_path_links(path_neighbor_pairs, nodes, uf)
    )

    for row, col in solution_path:
        add_path_crossing(row, col, "vertical", nodes, crossing_axes, crossing_sources, uf, candidates)
        add_path_crossing(row, col, "horizontal", nodes, crossing_axes, crossing_sources, uf, candidates)

    add_random_crossings(rows, cols, rng, nodes, crossing_axes, crossing_sources, uf, candidates)

    rng.shuffle(candidates)
    for left, right in candidates:
        merge_nodes(nodes, uf, left, right, require_merge=False)

    cells, crossings = build_cells(rows, cols, matrix, nodes, crossing_axes, crossing_sources)
    links = serialize_links(nodes)

    return CrossedTileModel(
        rows=rows,
        cols=cols,
        tile_codes=tuple(tuple(row) for row in matrix),
        cells=tuple(tuple(row) for row in cells),
        nodes=tuple(serialize_node(node, nodes) for node in sorted(nodes.values(), key=node_sort_key)),
        links=tuple(links),
        fixed_links=tuple(fixed_links),
        crossings=tuple(crossings),
        openings=tuple(openings),
        algorithm={
            "name": "weave-kruskal",
            "seed": seed,
            "crossing_mode": crossing_mode,
            "solution_path_cells": len(solution_path),
        },
        source={"tile_file": str(solution_file)},
    )


def make_initial_over_nodes(rows: int, cols: int) -> dict[str, Node]:
    nodes: dict[str, Node] = {}
    for row in range(rows):
        for col in range(cols):
            over = Node(row=row, col=col, layer="over")
            nodes[over.node_id] = over
    return nodes


def initial_kruskal_candidates(rows: int, cols: int) -> list[tuple[str, str]]:
    candidates = []
    for row in range(rows):
        for col in range(cols):
            current = node_id("over", row, col)
            if col + 1 < cols:
                candidates.append((current, node_id("over", row, col + 1)))
            if row + 1 < rows:
                candidates.append((current, node_id("over", row + 1, col)))
    return candidates


def find_openings(matrix: list[list[int]]) -> list[dict[str, object]]:
    rows = len(matrix)
    cols = len(matrix[0])
    openings: list[dict[str, object]] = []
    for row in range(rows):
        for col in range(cols):
            for side in TILE_DIRECTIONS[matrix[row][col]]:
                if not in_bounds(rows, cols, step((row, col), side)):
                    openings.append({"cell": [row, col], "side": side})
    return openings


def find_solution_path(matrix: list[list[int]]) -> list[Cell]:
    rows = len(matrix)
    cols = len(matrix[0])
    endings = [
        (row, col)
        for row in range(rows)
        for col in range(cols)
        if any(
            not in_bounds(rows, cols, step((row, col), side))
            for side in TILE_DIRECTIONS[matrix[row][col]]
        )
    ]
    if len(endings) != 2:
        raise ValueError(f"Expected exactly two solution endpoints, found {len(endings)}")

    start, end = endings
    start_dir = first_interior_solution_direction(matrix, start)
    path: list[Cell] = []
    current = start
    direction = start_dir
    limit = rows * cols * 4
    for _ in range(limit):
        path.append(current)
        if current == end:
            return path
        current = step(current, direction)
        if not in_bounds(rows, cols, current):
            raise ValueError(f"Solution path left the grid before reaching the end: {current}")
        code = matrix[current[0]][current[1]]
        direction = next_solution_direction(code, direction)
    raise ValueError("Solution path tracing did not terminate")


def first_interior_solution_direction(matrix: list[list[int]], cell: Cell) -> Side:
    rows = len(matrix)
    cols = len(matrix[0])
    for side in TILE_DIRECTIONS[matrix[cell[0]][cell[1]]]:
        neighbor = step(cell, side)
        if in_bounds(rows, cols, neighbor) and matrix[neighbor[0]][neighbor[1]] != 8:
            return side
    raise ValueError(f"Solution endpoint has no interior direction: {cell}")


def next_solution_direction(code: int, incoming: Side) -> Side:
    transitions: dict[int, dict[Side, Side]] = {
        1: {"south": "east", "west": "north"},
        2: {"north": "east", "west": "south"},
        3: {"north": "west", "east": "south"},
        4: {"south": "west", "east": "north"},
        5: {"north": "north", "south": "south"},
        6: {"west": "west", "east": "east"},
        7: {"north": "north", "south": "south", "west": "west", "east": "east"},
    }
    try:
        return transitions[code][incoming]
    except KeyError as exc:
        raise ValueError(f"Tile {code} cannot continue from direction {incoming}") from exc


def partition_path(path: list[Cell]) -> list[tuple[Cell, Cell]]:
    return list(zip(path, path[1:]))


def add_fixed_path_links(
    path_neighbor_pairs: list[tuple[Cell, Cell]],
    nodes: dict[str, Node],
    uf: UnionFind,
) -> list[dict[str, object]]:
    fixed_links: list[dict[str, object]] = []
    for left_cell, right_cell in path_neighbor_pairs:
        left = node_id("over", left_cell[0], left_cell[1])
        right = node_id("over", right_cell[0], right_cell[1])
        merge_nodes(nodes, uf, left, right, require_merge=True)
        fixed_links.append(
            {
                "from": left,
                "to": right,
                "cells": [list(left_cell), list(right_cell)],
            }
        )
    return fixed_links


def add_crossing(
    row: int,
    col: int,
    over_axis: Axis,
    source: str,
    nodes: dict[str, Node],
    crossing_axes: dict[str, Axis],
    crossing_sources: dict[str, str],
    uf: UnionFind,
    candidates: list[tuple[str, str]],
    *,
    require_unlinked: bool,
    require_success: bool = False,
) -> list[dict[str, object]]:
    if not can_place_crossing(row, col, nodes, crossing_axes, uf, require_unlinked):
        if require_success:
            raise ValueError(f"Could not place required crossing at {(row, col)}")
        return []

    over = node_id("over", row, col)
    under = node_id("under", row, col)
    nodes[under] = Node(row=row, col=col, layer="under")
    uf.add(under)
    crossing_axes[over] = over_axis
    crossing_sources[over] = source
    remove_candidate_edges_incident(candidates, over)

    fixed_links: list[dict[str, object]] = []
    for left, right in crossing_edges(row, col, over_axis, under):
        merge_nodes(nodes, uf, left, right, require_merge=True)
        if source == "source-tile":
            fixed_links.append(
                {
                    "from": left,
                    "to": right,
                    "cells": [list(json_cell_from_id(left)), list(json_cell_from_id(right))],
                }
            )
    return fixed_links


def can_place_crossing(
    row: int,
    col: int,
    nodes: dict[str, Node],
    crossing_axes: dict[str, Axis],
    uf: UnionFind,
    require_unlinked: bool,
) -> bool:
    over = node_id("over", row, col)
    if over not in nodes or over in crossing_axes:
        return False
    if require_unlinked and nodes[over].links:
        return False
    neighbor_ids = neighbor_node_ids(row, col)
    if any(neighbor not in nodes for neighbor in neighbor_ids):
        return False
    north, south, west, east = neighbor_ids
    return can_merge(uf, east, west) and can_merge(uf, north, south)


def crossing_edges(
    row: int,
    col: int,
    over_axis: Axis,
    under: str,
) -> list[tuple[str, str]]:
    over = node_id("over", row, col)
    north, south, west, east = neighbor_node_ids(row, col)
    if over_axis == "horizontal":
        return [(west, over), (over, east), (north, under), (under, south)]
    return [(north, over), (over, south), (west, under), (under, east)]


def add_path_crossing(
    row: int,
    col: int,
    over_axis: Axis,
    nodes: dict[str, Node],
    crossing_axes: dict[str, Axis],
    crossing_sources: dict[str, str],
    uf: UnionFind,
    candidates: list[tuple[str, str]],
) -> bool:
    over = node_id("over", row, col)
    north, south, west, east = neighbor_node_ids(row, col)
    if not all(node in nodes for node in (over, north, south, west, east)):
        return False
    if over in crossing_axes or not is_axis_passage(nodes[over], nodes, over_axis):
        return False

    if over_axis == "vertical":
        protected_cells = ((row, col), (row - 1, col), (row + 1, col))
        bridge_nodes = (west, east)
    else:
        protected_cells = ((row, col), (row, col - 1), (row, col + 1))
        bridge_nodes = (north, south)

    if any(has_under_cell(crossing_axes, cell) for cell in protected_cells):
        return False
    merge_checks = ((over, bridge_nodes[0]), (over, bridge_nodes[1]), bridge_nodes)
    if not all(can_merge(uf, left, right) for left, right in merge_checks):
        return False
    under = add_under_node(row, col, nodes, crossing_axes, crossing_sources, uf, over_axis, "path-crossing")
    remove_candidate_edges_incident(candidates, over)
    for bridge_node in bridge_nodes:
        merge_nodes(nodes, uf, bridge_node, under, require_merge=True)
    return True


def neighbor_node_ids(row: int, col: int) -> tuple[str, str, str, str]:
    return (
        node_id("over", row - 1, col),
        node_id("over", row + 1, col),
        node_id("over", row, col - 1),
        node_id("over", row, col + 1),
    )


def add_under_node(
    row: int,
    col: int,
    nodes: dict[str, Node],
    crossing_axes: dict[str, Axis],
    crossing_sources: dict[str, str],
    uf: UnionFind,
    over_axis: Axis,
    source: str,
) -> str:
    over = node_id("over", row, col)
    under = node_id("under", row, col)
    if under in nodes:
        raise ValueError(f"Duplicate under node at {(row, col)}")
    nodes[under] = Node(row=row, col=col, layer="under")
    uf.add(under)
    crossing_axes[over] = over_axis
    crossing_sources[over] = source
    return under


def add_random_crossings(
    rows: int,
    cols: int,
    rng: random.Random,
    nodes: dict[str, Node],
    crossing_axes: dict[str, Axis],
    crossing_sources: dict[str, str],
    uf: UnionFind,
    candidates: list[tuple[str, str]],
) -> None:
    if rows <= 2 or cols <= 2:
        return
    for _ in range((rows - 1) * (cols - 1)):
        row = rng.randrange(1, rows - 1)
        col = rng.randrange(1, cols - 1)
        add_crossing(
            row,
            col,
            choose_crossing_over("random", rng),
            "random-crossing",
            nodes,
            crossing_axes,
            crossing_sources,
            uf,
            candidates,
            require_unlinked=True,
        )


def is_axis_passage(node: Node, nodes: dict[str, Node], axis: Axis) -> bool:
    directions = set(node_directions(node, nodes))
    if axis == "vertical":
        return directions == {"north", "south"}
    return directions == {"west", "east"}


def has_under_cell(crossing_axes: dict[str, Axis], cell: Cell) -> bool:
    return node_id("over", cell[0], cell[1]) in crossing_axes


def can_merge(uf: UnionFind, left: str, right: str) -> bool:
    return uf.find(left) != uf.find(right)


def merge_nodes(
    nodes: dict[str, Node],
    uf: UnionFind,
    left: str,
    right: str,
    *,
    require_merge: bool,
) -> bool:
    merged = uf.union(left, right)
    if not merged:
        if require_merge:
            raise ValueError(f"Could not merge already-connected nodes: {left} -- {right}")
        return False
    link_nodes(nodes, left, right)
    return True


def remove_candidate_edges_incident(candidates: list[tuple[str, str]], node: str) -> None:
    candidates[:] = [
        (left, right)
        for left, right in candidates
        if left != node and right != node
    ]


def json_cell_from_id(value: str) -> Cell:
    _, row, col = value.split(":")
    return int(row), int(col)


def link_nodes(nodes: dict[str, Node], left: str, right: str) -> None:
    nodes[left].links.add(right)
    nodes[right].links.add(left)


def build_cells(
    rows: int,
    cols: int,
    matrix: list[list[int]],
    nodes: dict[str, Node],
    crossing_axes: dict[str, Axis],
    crossing_sources: dict[str, str],
) -> tuple[list[list[dict[str, object]]], list[dict[str, object]]]:
    cells: list[list[dict[str, object]]] = []
    crossings: list[dict[str, object]] = []
    for row in range(rows):
        cell_row = []
        for col in range(cols):
            over_id = node_id("over", row, col)
            over_node = nodes[over_id]
            over_dirs = node_directions(over_node, nodes)
            cell: dict[str, object] = {
                "cell": [row, col],
                "source_code": matrix[row][col],
                "over": {
                    "node": over_id,
                    "tile": tile_name(over_dirs),
                    "directions": list(over_dirs),
                },
            }
            over_axis = crossing_axes.get(over_id)
            if over_axis is not None:
                under_id = node_id("under", row, col)
                under_node = nodes[under_id]
                under_dirs = node_directions(under_node, nodes)
                under_axis = "vertical" if over_axis == "horizontal" else "horizontal"
                cell["crossing"] = {
                    "tile": f"cross-{over_axis}-over",
                    "over": over_axis,
                    "under": under_axis,
                    "source": crossing_sources.get(over_id, "unknown"),
                }
                cell["under"] = {
                    "node": under_id,
                    "tile": f"under-{tile_name(under_dirs)}",
                    "directions": list(under_dirs),
                }
                crossings.append(
                    {
                        "cell": [row, col],
                        "tile": f"cross-{over_axis}-over",
                        "over": over_axis,
                        "under": under_axis,
                        "over_node": over_id,
                        "under_node": under_id,
                        "source": crossing_sources.get(over_id, "unknown"),
                    }
                )
            cell_row.append(cell)
        cells.append(cell_row)
    return cells, crossings


def choose_crossing_over(crossing_mode: CrossingMode, rng: random.Random) -> Axis:
    if crossing_mode == "horizontal-over":
        return "horizontal"
    if crossing_mode == "vertical-over":
        return "vertical"
    if crossing_mode == "random":
        return "horizontal" if rng.randrange(2) == 0 else "vertical"
    raise ValueError(f"Unsupported crossing mode: {crossing_mode}")


def side_axis(side: Side) -> Axis:
    if side in ("west", "east"):
        return "horizontal"
    return "vertical"


def node_directions(node: Node, nodes: dict[str, Node]) -> tuple[Side, ...]:
    directions = []
    for linked_id in sorted(node.links):
        linked = nodes[linked_id]
        drow = linked.row - node.row
        dcol = linked.col - node.col
        if (drow, dcol) == (-1, 0):
            directions.append("north")
        elif (drow, dcol) == (1, 0):
            directions.append("south")
        elif (drow, dcol) == (0, -1):
            directions.append("west")
        elif (drow, dcol) == (0, 1):
            directions.append("east")
        else:
            raise ValueError(f"Non-adjacent link: {node.node_id} -- {linked_id}")
    order = {"north": 0, "south": 1, "west": 2, "east": 3}
    return tuple(sorted(directions, key=order.__getitem__))


def tile_name(directions: tuple[Side, ...]) -> str:
    dirs = set(directions)
    if not dirs:
        return "empty"
    if len(dirs) == 1:
        return f"dead-end-{next(iter(dirs))}"
    if dirs == {"north", "south"}:
        return "straight-north-south"
    if dirs == {"west", "east"}:
        return "straight-east-west"
    if dirs == {"north", "east"}:
        return "turn-north-east"
    if dirs == {"south", "east"}:
        return "turn-south-east"
    if dirs == {"south", "west"}:
        return "turn-south-west"
    if dirs == {"north", "west"}:
        return "turn-north-west"
    if len(dirs) == 3:
        missing = sorted({"north", "south", "west", "east"} - dirs)[0]
        return f"tee-missing-{missing}"
    if len(dirs) == 4:
        return "four-way"
    raise ValueError(f"Unsupported direction set: {directions}")


def serialize_node(node: Node, nodes: dict[str, Node]) -> dict[str, object]:
    directions = node_directions(node, nodes)
    return {
        "id": node.node_id,
        "cell": [node.row, node.col],
        "layer": node.layer,
        "tile": tile_name(directions),
        "directions": list(directions),
        "links": sorted(node.links),
    }


def serialize_links(nodes: dict[str, Node]) -> list[dict[str, object]]:
    result = []
    seen = set()
    for left in sorted(nodes):
        for right in sorted(nodes[left].links):
            edge = tuple(sorted((left, right)))
            if edge in seen:
                continue
            seen.add(edge)
            result.append({"from": edge[0], "to": edge[1]})
    return result


def node_sort_key(node: Node) -> tuple[int, int, int]:
    layer = 0 if node.layer == "over" else 1
    return node.row, node.col, layer


def step(cell: Cell, side: Side) -> Cell:
    drow, dcol = SIDE_DELTA[side]
    return cell[0] + drow, cell[1] + dcol


def in_bounds(rows: int, cols: int, cell: Cell) -> bool:
    row, col = cell
    return 0 <= row < rows and 0 <= col < cols


def node_id(layer: str, row: int, col: int) -> str:
    prefix = "o" if layer == "over" else "u"
    return f"{prefix}:{row}:{col}"


def normalize_cell_edge(left: Cell, right: Cell) -> tuple[Cell, Cell]:
    return (left, right) if left <= right else (right, left)


def write_model(model: CrossedTileModel, path: Path) -> None:
    path.write_text(json.dumps(model.to_json_dict(), indent=2) + "\n")


def read_model(path: Path) -> dict[str, object]:
    data = json.loads(path.read_text())
    if data.get("schema") != "weave-tile-maze-v1":
        raise ValueError(f"Unsupported crossed maze model schema: {data.get('schema')!r}")
    solve_model_path(data)
    return data


def solve_model_path(
    model: dict[str, object],
    nodes_by_id: dict[str, dict[str, object]] | None = None,
) -> tuple[str, ...]:
    if nodes_by_id is None:
        nodes = model.get("nodes")
        if not isinstance(nodes, list):
            raise ValueError("Model is missing a nodes list")
        nodes_by_id = json_nodes_by_id(nodes)

    graph = model_link_graph(model, nodes_by_id)
    openings = opening_node_sides(model)
    if len(openings) != 2:
        raise ValueError(f"Expected exactly two maze openings, found {len(openings)}")
    start = openings[0][0]
    end = openings[1][0]
    return graph_path(graph, start, end)


def model_link_graph(
    model: dict[str, object],
    nodes_by_id: dict[str, dict[str, object]],
) -> dict[str, list[str]]:
    graph: dict[str, list[str]] = {node_id_value: [] for node_id_value in nodes_by_id}
    links = model.get("links")
    if not isinstance(links, list):
        raise ValueError("Model is missing a links list")

    seen_edges: set[tuple[str, str]] = set()
    for link in links:
        if not isinstance(link, dict):
            raise ValueError("Model contains a non-object link")
        left = json_node_ref(link, "from")
        right = json_node_ref(link, "to")
        if left == right:
            raise ValueError(f"Self link is not allowed: {left!r}")
        if left not in graph or right not in graph:
            raise ValueError(f"Link references an unknown node: {left!r}, {right!r}")
        edge = tuple(sorted((left, right)))
        if edge in seen_edges:
            raise ValueError(f"Duplicate link: {left!r}, {right!r}")
        seen_edges.add(edge)
        graph[left].append(right)
        graph[right].append(left)

    validate_link_tree(graph, len(seen_edges))
    return graph


def validate_link_tree(graph: dict[str, list[str]], edge_count: int) -> None:
    if not graph:
        raise ValueError("Model link graph is empty")
    expected_edges = len(graph) - 1
    if edge_count != expected_edges:
        raise ValueError(
            f"Expected a connected tree with {expected_edges} links, found {edge_count}"
        )

    start = next(iter(graph))
    seen = {start}
    stack = [start]
    while stack:
        current = stack.pop()
        for neighbor in graph[current]:
            if neighbor not in seen:
                seen.add(neighbor)
                stack.append(neighbor)
    if len(seen) != len(graph):
        raise ValueError("Model links do not form a connected tree")


def graph_path(graph: dict[str, list[str]], start: str, end: str) -> tuple[str, ...]:
    if start not in graph or end not in graph:
        raise ValueError(f"Path endpoints are not in the graph: {start!r}, {end!r}")

    previous: dict[str, str | None] = {start: None}
    queue = [start]
    for current in queue:
        if current == end:
            break
        for neighbor in graph[current]:
            if neighbor not in previous:
                previous[neighbor] = current
                queue.append(neighbor)

    if end not in previous:
        raise ValueError(f"No maze path connects {start!r} to {end!r}")

    path = [end]
    while path[-1] != start:
        prior = previous[path[-1]]
        if prior is None:
            raise ValueError(f"No maze path connects {start!r} to {end!r}")
        path.append(prior)
    path.reverse()
    return tuple(path)


def write_svg(
    model: dict[str, object],
    path: Path,
    cell_size: float = 24.0,
    inset: float | None = None,
    margin: float = 8.0,
    wall_width: float = 2.0,
    show_solution_path: bool = True,
    solution_color: str = "#d71920",
    solution_width: float | None = None,
    background_color: str = "#eef7ff",
    passage_color: str = "white",
) -> None:
    rows = int(model["rows"])
    cols = int(model["cols"])
    if inset is None:
        inset = cell_size / 4.0
    if cell_size <= 0:
        raise ValueError("cell_size must be positive")
    if margin < 0:
        raise ValueError("margin must not be negative")
    if wall_width <= 0:
        raise ValueError("wall_width must be positive")
    if not 0 < inset < cell_size / 2.0:
        raise ValueError("inset must be greater than 0 and less than half the cell size")
    road_width = cell_size - 2 * inset
    if solution_width is None:
        solution_width = max(1.0, road_width * 0.6)
    if solution_width <= 0:
        raise ValueError("solution_width must be positive")
    if solution_width > road_width:
        raise ValueError("solution_width must not be wider than the passage width")

    width = cols * cell_size + 2 * margin
    height = rows * cell_size + 2 * margin
    under_passage_shapes: list[str] = []
    over_passage_shapes: list[str] = []
    solution_shapes: list[str] = []
    under_lines: list[str] = []
    over_lines: list[str] = []

    nodes = model.get("nodes")
    if not isinstance(nodes, list):
        raise ValueError("Model is missing a nodes list")
    nodes_by_id = json_nodes_by_id(nodes)
    opening_directions = opening_directions_by_node(model)

    for node in nodes:
        if not isinstance(node, dict):
            raise ValueError("Model contains a non-object node")
        layer = node.get("layer")
        node_openings = opening_directions.get(str(node.get("id")), set())
        passage_polygons = [
            svg_polygon(polygon)
            for polygon in cell_passage_polygons(node, cell_size, inset, margin, node_openings)
        ]
        segments = cell_wall_segments(node, cell_size, inset, margin, node_openings)
        lines = [svg_line(segment) for segment in segments]
        if layer == "under":
            under_passage_shapes.extend(passage_polygons)
            under_lines.extend(lines)
        elif layer == "over":
            over_passage_shapes.extend(passage_polygons)
            over_lines.extend(lines)
        else:
            raise ValueError(f"Unsupported node layer: {layer!r}")

    if show_solution_path:
        solution_shapes = [
            svg_polygon(polygon)
            for polygon in solution_path_polygons(
                model,
                nodes_by_id,
                cell_size,
                inset,
                margin,
                solution_width,
                wall_width / 2.0,
            )
        ]

    under_passage_svg = "\n    ".join(under_passage_shapes)
    over_passage_svg = "\n    ".join(over_passage_shapes)
    solution_svg = "\n    ".join(solution_shapes)
    under_svg = "\n    ".join(under_lines)
    over_svg = "\n    ".join(over_lines)
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width:g}" height="{height:g}" viewBox="0 0 {width:g} {height:g}">
  <rect width="100%" height="100%" fill="{background_color}" />
  <g fill="{passage_color}" stroke="none">
    {under_passage_svg}
  </g>
  <g fill="{passage_color}" stroke="none">
    {over_passage_svg}
  </g>
  <g stroke="#111" stroke-width="{wall_width:g}" stroke-linecap="square" shape-rendering="crispEdges">
    {under_svg}
  </g>
  <g stroke="#000" stroke-width="{wall_width:g}" stroke-linecap="square" shape-rendering="crispEdges">
    {over_svg}
  </g>
  <g fill="{solution_color}" stroke="none">
    {solution_svg}
  </g>
</svg>
"""
    path.write_text(svg)


def cell_passage_polygons(
    node: dict[str, object],
    cell_size: float,
    inset: float,
    margin: float,
    opening_directions: set[Side] | None = None,
) -> list[tuple[Point, ...]]:
    box, directions, layer = cell_render_state(
        node, cell_size, inset, margin, opening_directions
    )
    if layer == "over":
        return over_lane_polygons(box, directions)
    if layer == "under":
        return under_lane_polygons(box, directions)
    raise ValueError(f"Unsupported node layer: {layer!r}")


def cell_wall_segments(
    node: dict[str, object],
    cell_size: float,
    inset: float,
    margin: float,
    opening_directions: set[Side] | None = None,
) -> list[Segment]:
    box, directions, layer = cell_render_state(
        node, cell_size, inset, margin, opening_directions
    )
    if layer == "over":
        return over_wall_segments(box, directions)
    if layer == "under":
        return under_wall_segments(box, directions)
    raise ValueError(f"Unsupported node layer: {layer!r}")


def cell_render_state(
    node: dict[str, object],
    cell_size: float,
    inset: float,
    margin: float,
    opening_directions: set[Side] | None = None,
) -> tuple[CellBox, set[Side], object]:
    row, col = json_cell(node)
    directions = json_directions(node)
    if opening_directions:
        directions |= opening_directions
    return cell_box(row, col, cell_size, inset, margin), directions, node.get("layer")


def cell_box(
    row: int,
    col: int,
    cell_size: float,
    inset: float,
    margin: float,
) -> CellBox:
    x1 = margin + col * cell_size
    y1 = margin + row * cell_size
    return CellBox(
        x1=x1,
        x2=x1 + inset,
        x3=x1 + cell_size - inset,
        x4=x1 + cell_size,
        y1=y1,
        y2=y1 + inset,
        y3=y1 + cell_size - inset,
        y4=y1 + cell_size,
    )


def over_lane_polygons(
    box: CellBox,
    directions: set[Side],
) -> list[tuple[Point, ...]]:
    polygons = [rect_polygon(box.x2, box.y2, box.x3, box.y3)]
    if "north" in directions:
        polygons.append(rect_polygon(box.x2, box.y1, box.x3, box.y2))
    if "south" in directions:
        polygons.append(rect_polygon(box.x2, box.y3, box.x3, box.y4))
    if "west" in directions:
        polygons.append(rect_polygon(box.x1, box.y2, box.x2, box.y3))
    if "east" in directions:
        polygons.append(rect_polygon(box.x3, box.y2, box.x4, box.y3))
    return polygons


def under_lane_polygons(
    box: CellBox,
    directions: set[Side],
    center_gap: float = 0.0,
) -> list[tuple[Point, ...]]:
    polygons: list[tuple[Point, ...]] = []
    has_vertical = bool(directions & {"north", "south"})
    has_horizontal = bool(directions & {"west", "east"})
    if has_vertical and has_horizontal:
        raise ValueError(f"Under lane must not mix axes: {sorted(directions)}")
    if "north" in directions:
        polygons.append(rect_polygon(box.x2, box.y1, box.x3, box.y2 - center_gap))
    if "south" in directions:
        polygons.append(rect_polygon(box.x2, box.y3 + center_gap, box.x3, box.y4))
    if "west" in directions:
        polygons.append(rect_polygon(box.x1, box.y2, box.x2 - center_gap, box.y3))
    if "east" in directions:
        polygons.append(rect_polygon(box.x3 + center_gap, box.y2, box.x4, box.y3))
    return polygons


def solution_path_polygons(
    model: dict[str, object],
    nodes_by_id: dict[str, dict[str, object]],
    cell_size: float,
    inset: float,
    margin: float,
    solution_width: float,
    wall_clearance: float,
) -> list[tuple[Point, ...]]:
    road_width = cell_size - 2 * inset
    path_inset = max(0.0, (road_width - solution_width) / 2.0)
    directions_by_node = solution_directions_by_node(model, nodes_by_id)
    polygons: list[tuple[Point, ...]] = []

    for node_id_value, directions in sorted(directions_by_node.items()):
        node = nodes_by_id[node_id_value]
        polygons.extend(
            node_solution_polygons(
                node, directions, cell_size, inset, path_inset, margin, wall_clearance
            )
        )

    polygons.extend(
        opening_solution_polygons(model, cell_size, margin, solution_width)
    )
    return polygons


def solution_directions_by_node(
    model: dict[str, object],
    nodes_by_id: dict[str, dict[str, object]],
) -> dict[str, set[Side]]:
    directions_by_node: dict[str, set[Side]] = {}

    path = solve_model_path(model, nodes_by_id)
    for left, right in zip(path, path[1:]):
        side = direction_between(nodes_by_id[left], nodes_by_id[right])
        directions_by_node.setdefault(left, set()).add(side)
        directions_by_node.setdefault(right, set()).add(OPPOSITE_SIDE[side])

    for node, side in opening_node_sides(model):
        if node not in nodes_by_id:
            raise ValueError(f"Opening references an unknown node: {node!r}")
        directions_by_node.setdefault(node, set()).add(side)

    return directions_by_node


def opening_node_sides(model: dict[str, object]) -> list[tuple[str, Side]]:
    openings = model.get("openings", [])
    if not isinstance(openings, list):
        raise ValueError("Model openings must be a list")
    if not openings:
        return []

    cells = model.get("cells")
    if not isinstance(cells, list):
        raise ValueError("Model with openings is missing a cells list")

    result: list[tuple[str, Side]] = []
    for opening in openings:
        if not isinstance(opening, dict):
            raise ValueError("Model contains a non-object opening")
        cell = json_opening_cell(opening)
        side = json_opening_side(opening)
        row, col = cell
        cell_data = cells[row][col]
        if not isinstance(cell_data, dict):
            raise ValueError(f"Invalid cell data at opening: {cell!r}")
        result.append((node_for_cell_side(cell_data, side), side))
    return result


def direction_between(
    left: dict[str, object],
    right: dict[str, object],
) -> Side:
    left_row, left_col = json_cell(left)
    right_row, right_col = json_cell(right)
    delta = right_row - left_row, right_col - left_col
    if delta == (-1, 0):
        return "north"
    if delta == (1, 0):
        return "south"
    if delta == (0, 1):
        return "east"
    if delta == (0, -1):
        return "west"
    raise ValueError(f"Solution link is not between adjacent cells: {left!r}, {right!r}")


def node_solution_polygons(
    node: dict[str, object],
    directions: set[Side],
    cell_size: float,
    inset: float,
    path_inset: float,
    margin: float,
    wall_clearance: float,
) -> list[tuple[Point, ...]]:
    row, col = json_cell(node)
    box = cell_box(row, col, cell_size, inset + path_inset, margin)
    layer = node.get("layer")
    if layer == "over":
        return over_lane_polygons(box, directions)
    if layer == "under":
        return under_lane_polygons(box, directions, path_inset + wall_clearance)
    raise ValueError(f"Unsupported node layer: {layer!r}")


def opening_solution_polygons(
    model: dict[str, object],
    cell_size: float,
    margin: float,
    solution_width: float,
) -> list[tuple[Point, ...]]:
    openings = model.get("openings", [])
    if not isinstance(openings, list):
        raise ValueError("Model openings must be a list")
    extension = min(margin * 0.75, cell_size / 2.0)
    half_width = solution_width / 2.0
    polygons: list[tuple[Point, ...]] = []
    for opening in openings:
        if not isinstance(opening, dict):
            raise ValueError("Model contains a non-object opening")
        row, col = json_opening_cell(opening)
        side = json_opening_side(opening)
        center_x = margin + (col + 0.5) * cell_size
        center_y = margin + (row + 0.5) * cell_size
        if side == "north":
            y = margin + row * cell_size
            polygons.append(rect_polygon(center_x - half_width, y - extension, center_x + half_width, y))
        elif side == "south":
            y = margin + (row + 1) * cell_size
            polygons.append(rect_polygon(center_x - half_width, y, center_x + half_width, y + extension))
        elif side == "west":
            x = margin + col * cell_size
            polygons.append(rect_polygon(x - extension, center_y - half_width, x, center_y + half_width))
        elif side == "east":
            x = margin + (col + 1) * cell_size
            polygons.append(rect_polygon(x, center_y - half_width, x + extension, center_y + half_width))
    return polygons


def rect_polygon(x1: float, y1: float, x2: float, y2: float) -> tuple[Point, ...]:
    return (x1, y1), (x2, y1), (x2, y2), (x1, y2)


def svg_polygon(polygon: tuple[Point, ...]) -> str:
    points = " ".join(f"{x:g},{y:g}" for x, y in polygon)
    return f'<polygon points="{points}" />'


def over_wall_segments(
    box: CellBox,
    directions: set[Side],
) -> list[Segment]:
    segments: list[Segment] = []

    if "north" in directions:
        segments.extend([((box.x2, box.y1), (box.x2, box.y2)), ((box.x3, box.y1), (box.x3, box.y2))])
    else:
        segments.append(((box.x2, box.y2), (box.x3, box.y2)))

    if "south" in directions:
        segments.extend([((box.x2, box.y3), (box.x2, box.y4)), ((box.x3, box.y3), (box.x3, box.y4))])
    else:
        segments.append(((box.x2, box.y3), (box.x3, box.y3)))

    if "west" in directions:
        segments.extend([((box.x1, box.y2), (box.x2, box.y2)), ((box.x1, box.y3), (box.x2, box.y3))])
    else:
        segments.append(((box.x2, box.y2), (box.x2, box.y3)))

    if "east" in directions:
        segments.extend([((box.x3, box.y2), (box.x4, box.y2)), ((box.x3, box.y3), (box.x4, box.y3))])
    else:
        segments.append(((box.x3, box.y2), (box.x3, box.y3)))

    return segments


def opening_directions_by_node(model: dict[str, object]) -> dict[str, set[Side]]:
    result: dict[str, set[Side]] = {}
    for node, side in opening_node_sides(model):
        result.setdefault(node, set()).add(side)
    return result


def node_for_cell_side(cell_data: dict[str, object], side: Side) -> str:
    crossing = cell_data.get("crossing")
    layer = "over"
    if isinstance(crossing, dict):
        over_axis = crossing.get("over")
        if over_axis not in ("horizontal", "vertical"):
            raise ValueError(f"Invalid crossing over axis: {over_axis!r}")
        layer = "over" if side_axis(side) == over_axis else "under"
    lane = cell_data.get(layer)
    if not isinstance(lane, dict) or not isinstance(lane.get("node"), str):
        raise ValueError(f"Cell is missing a {layer} node")
    return lane["node"]


def under_wall_segments(
    box: CellBox,
    directions: set[Side],
) -> list[Segment]:
    has_vertical = bool(directions & {"north", "south"})
    has_horizontal = bool(directions & {"west", "east"})
    if has_vertical and has_horizontal:
        raise ValueError(f"Under node must not mix axes: {sorted(directions)}")
    if has_vertical:
        return [
            ((box.x2, box.y1), (box.x2, box.y2)),
            ((box.x3, box.y1), (box.x3, box.y2)),
            ((box.x2, box.y3), (box.x2, box.y4)),
            ((box.x3, box.y3), (box.x3, box.y4)),
        ]
    if has_horizontal:
        return [
            ((box.x1, box.y2), (box.x2, box.y2)),
            ((box.x1, box.y3), (box.x2, box.y3)),
            ((box.x3, box.y2), (box.x4, box.y2)),
            ((box.x3, box.y3), (box.x4, box.y3)),
        ]
    return []


def json_cell(node: dict[str, object]) -> Cell:
    return json_cell_value(node.get("cell"), "node cell")


def json_cell_value(value: object, label: str) -> Cell:
    if (
        not isinstance(value, list)
        or len(value) != 2
        or not isinstance(value[0], int)
        or not isinstance(value[1], int)
    ):
        raise ValueError(f"Invalid {label}: {value!r}")
    return value[0], value[1]


def json_nodes_by_id(nodes: list[object]) -> dict[str, dict[str, object]]:
    result: dict[str, dict[str, object]] = {}
    for node in nodes:
        if not isinstance(node, dict):
            raise ValueError("Model contains a non-object node")
        node_id_value = node.get("id")
        if not isinstance(node_id_value, str):
            raise ValueError(f"Invalid node id: {node_id_value!r}")
        if node_id_value in result:
            raise ValueError(f"Duplicate node id: {node_id_value}")
        result[node_id_value] = node
    return result


def json_node_ref(link: dict[str, object], key: str) -> str:
    node = link.get(key)
    if not isinstance(node, str):
        raise ValueError(f"Invalid node reference in {key}: {node!r}")
    return node


def json_opening_cell(opening: dict[str, object]) -> Cell:
    return json_cell_value(opening.get("cell"), "opening cell")


def json_opening_side(opening: dict[str, object]) -> Side:
    side = opening.get("side")
    if side not in SIDE_DELTA:
        raise ValueError(f"Invalid opening side: {side!r}")
    return side


def json_directions(node: dict[str, object]) -> set[Side]:
    directions = node.get("directions")
    if not isinstance(directions, list):
        raise ValueError(f"Invalid node directions: {directions!r}")
    result = set()
    for direction in directions:
        if direction not in SIDE_DELTA:
            raise ValueError(f"Invalid direction: {direction!r}")
        result.add(direction)
    return result


def svg_line(segment: Segment) -> str:
    (x1, y1), (x2, y2) = segment
    return f'<line x1="{x1:g}" y1="{y1:g}" x2="{x2:g}" y2="{y2:g}" />'
