#!/usr/bin/env python3
from __future__ import annotations

import json
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Literal

from scheme_matrix import parse_scheme_int_matrix as parse_int_matrix


Cell = tuple[int, int]
Edge = tuple[Cell, Cell]
GridPoint = tuple[int, int]
GridSegment = tuple[GridPoint, GridPoint]
Point2D = tuple[float, float]
Point3D = tuple[float, float, float]
Size3D = tuple[float, float, float]
Side = Literal["north", "south", "east", "west"]

TILE_DIRECTIONS: dict[int, tuple[Side, ...]] = {
    1: ("north", "east"),
    2: ("south", "east"),
    3: ("south", "west"),
    4: ("north", "west"),
    5: ("north", "south"),
    6: ("west", "east"),
    8: (),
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


@dataclass(frozen=True)
class Opening:
    role: str
    cell: Cell
    side: Side


@dataclass(frozen=True)
class MazeModel:
    rows: int
    cols: int
    passages: tuple[Edge, ...]
    solution_path: tuple[Cell, ...]
    openings: tuple[Opening, ...]
    algorithm: dict[str, object]
    source: dict[str, object]

    def to_json_dict(self) -> dict[str, object]:
        return {
            "schema": "orthogonal-maze-v1",
            "cells": "full-rectangular-grid",
            "rows": self.rows,
            "cols": self.cols,
            "passages": [
                [[left[0], left[1]], [right[0], right[1]]]
                for left, right in self.passages
            ],
            "solution_path": [[row, col] for row, col in self.solution_path],
            "openings": [
                {
                    "role": opening.role,
                    "cell": [opening.cell[0], opening.cell[1]],
                    "side": opening.side,
                }
                for opening in self.openings
            ],
            "algorithm": self.algorithm,
            "source": self.source,
        }

    @classmethod
    def from_json_dict(cls, data: dict[str, object]) -> "MazeModel":
        schema = data.get("schema")
        if schema != "orthogonal-maze-v1":
            raise ValueError(f"Unsupported maze schema: {schema!r}")

        passages = tuple(
            normalize_edge((tuple(edge[0]), tuple(edge[1])))  # type: ignore[arg-type]
            for edge in data["passages"]  # type: ignore[index]
        )
        solution_path = tuple(
            (int(cell[0]), int(cell[1]))
            for cell in data.get("solution_path", [])  # type: ignore[union-attr]
        )
        openings = tuple(
            Opening(
                role=str(opening["role"]),
                cell=(int(opening["cell"][0]), int(opening["cell"][1])),
                side=str(opening["side"]),  # type: ignore[arg-type]
            )
            for opening in data["openings"]  # type: ignore[index]
        )
        return cls(
            rows=int(data["rows"]),
            cols=int(data["cols"]),
            passages=tuple(sorted(set(passages))),
            solution_path=solution_path,
            openings=openings,
            algorithm=dict(data.get("algorithm", {})),  # type: ignore[arg-type]
            source=dict(data.get("source", {})),  # type: ignore[arg-type]
        )


def parse_scheme_int_matrix(path: Path) -> list[list[int]]:
    return parse_int_matrix(path, TILE_DIRECTIONS)


def normalize_edge(edge: Edge) -> Edge:
    left, right = edge
    return (left, right) if left <= right else (right, left)


def normalize_grid_segment(segment: GridSegment) -> GridSegment:
    start, end = segment
    return (start, end) if start <= end else (end, start)


def step(cell: Cell, side: Side) -> Cell:
    drow, dcol = SIDE_DELTA[side]
    return cell[0] + drow, cell[1] + dcol


def in_bounds(rows: int, cols: int, cell: Cell) -> bool:
    row, col = cell
    return 0 <= row < rows and 0 <= col < cols


def grid_neighbors(rows: int, cols: int, cell: Cell) -> list[Cell]:
    return [
        neighbor
        for side in ("north", "south", "east", "west")
        if in_bounds(rows, cols, (neighbor := step(cell, side)))
    ]


def border_cells(rows: int, cols: int) -> Iterable[Cell]:
    yield from ((0, col) for col in range(cols))
    yield from ((rows - 1, col) for col in range(cols))
    yield from ((row, 0) for row in range(1, rows - 1))
    yield from ((row, cols - 1) for row in range(1, rows - 1))


def outward_side(matrix: list[list[int]], cell: Cell) -> Side | None:
    rows = len(matrix)
    cols = len(matrix[0])
    row, col = cell
    for side in TILE_DIRECTIONS[matrix[row][col]]:
        if not in_bounds(rows, cols, step(cell, side)):
            return side
    return None


def find_solution_endpoints(matrix: list[list[int]]) -> tuple[Opening, Opening]:
    rows = len(matrix)
    cols = len(matrix[0])
    endpoints: list[Opening] = []
    for cell in border_cells(rows, cols):
        side = outward_side(matrix, cell)
        if side is not None:
            role = "entry" if not endpoints else "exit"
            endpoints.append(Opening(role=role, cell=cell, side=side))

    if len(endpoints) != 2:
        cells = [(opening.cell, opening.side) for opening in endpoints]
        raise ValueError(f"Expected exactly two solution endpoints, found {cells}")
    return endpoints[0], endpoints[1]


def connected_path_neighbor(
    matrix: list[list[int]], cell: Cell, side: Side
) -> Cell | None:
    rows = len(matrix)
    cols = len(matrix[0])
    neighbor = step(cell, side)
    if not in_bounds(rows, cols, neighbor):
        return None
    nrow, ncol = neighbor
    if OPPOSITE_SIDE[side] not in TILE_DIRECTIONS[matrix[nrow][ncol]]:
        return None
    return neighbor


def extract_solution_path(
    matrix: list[list[int]], endpoints: tuple[Opening, Opening] | None = None
) -> tuple[Cell, ...]:
    entry, exit_ = (
        endpoints if endpoints is not None else find_solution_endpoints(matrix)
    )
    current = entry.cell
    previous: Cell | None = None
    path = [current]
    seen = {current}

    while current != exit_.cell:
        row, col = current
        candidates = [
            neighbor
            for side in TILE_DIRECTIONS[matrix[row][col]]
            if (neighbor := connected_path_neighbor(matrix, current, side)) is not None
            and neighbor != previous
        ]
        if len(candidates) != 1:
            raise ValueError(
                f"Expected one next solution cell at {current}, found {candidates}"
            )
        previous, current = current, candidates[0]
        if current in seen and current != exit_.cell:
            raise ValueError(f"Solution path revisits cell {current}")
        path.append(current)
        seen.add(current)

    non_empty = {
        (row, col)
        for row, values in enumerate(matrix)
        for col, value in enumerate(values)
        if value != 8
    }
    if seen != non_empty:
        missing = sorted(non_empty - seen)[:10]
        extra = sorted(seen - non_empty)[:10]
        raise ValueError(
            "Solution path does not match non-empty tiles; "
            f"missing={missing}, extra={extra}"
        )
    return tuple(path)


def wilson_passages(
    rows: int, cols: int, solution_path: tuple[Cell, ...], seed: int | None
) -> tuple[Edge, ...]:
    rng = random.Random(seed)
    passages: set[Edge] = set()
    visited = [[False for _ in range(cols)] for _ in range(rows)]

    for left, right in zip(solution_path, solution_path[1:]):
        passages.add(normalize_edge((left, right)))
    for row, col in solution_path:
        visited[row][col] = True

    def first_unvisited() -> Cell | None:
        for row in range(rows):
            for col in range(cols):
                if not visited[row][col]:
                    return row, col
        return None

    while (start := first_unvisited()) is not None:
        walk = [start]
        positions = {start: 0}
        current = start
        while not visited[current[0]][current[1]]:
            neighbor = rng.choice(grid_neighbors(rows, cols, current))
            existing = positions.get(neighbor)
            if existing is not None:
                for cell in walk[existing + 1 :]:
                    positions.pop(cell, None)
                walk = walk[: existing + 1]
            else:
                positions[neighbor] = len(walk)
                walk.append(neighbor)
            current = walk[-1]

        for left, right in zip(walk, walk[1:]):
            passages.add(normalize_edge((left, right)))
        for row, col in walk:
            visited[row][col] = True

    return tuple(sorted(passages))


def build_model(solution_file: Path, seed: int | None) -> MazeModel:
    matrix = parse_scheme_int_matrix(solution_file)
    entry, exit_ = find_solution_endpoints(matrix)
    solution_path = extract_solution_path(matrix, (entry, exit_))
    rows = len(matrix)
    cols = len(matrix[0])
    passages = wilson_passages(rows, cols, solution_path, seed)
    model = MazeModel(
        rows=rows,
        cols=cols,
        passages=passages,
        solution_path=solution_path,
        openings=(entry, exit_),
        algorithm={"name": "wilson", "seed": seed},
        source={
            "tile_file": str(solution_file),
            "tile_encoding": {
                "1": "north-east corner",
                "2": "south-east corner",
                "3": "south-west corner",
                "4": "north-west corner",
                "5": "vertical",
                "6": "horizontal",
                "8": "not on solution path",
            },
        },
    )
    validate_model(model)
    return model


def validate_model(model: MazeModel) -> None:
    cells = {(row, col) for row in range(model.rows) for col in range(model.cols)}
    passages = set(model.passages)
    if len(passages) != model.rows * model.cols - 1:
        raise ValueError(
            f"Expected {model.rows * model.cols - 1} passages, found {len(passages)}"
        )
    for left, right in passages:
        if left not in cells or right not in cells:
            raise ValueError(f"Passage is out of bounds: {(left, right)}")
        if right not in grid_neighbors(model.rows, model.cols, left):
            raise ValueError(f"Passage does not connect adjacent cells: {(left, right)}")

    graph: dict[Cell, list[Cell]] = {cell: [] for cell in cells}
    for left, right in passages:
        graph[left].append(right)
        graph[right].append(left)

    stack = [(0, 0)]
    seen = set(stack)
    while stack:
        current = stack.pop()
        for neighbor in graph[current]:
            if neighbor not in seen:
                seen.add(neighbor)
                stack.append(neighbor)
    if seen != cells:
        raise ValueError("Maze passages do not form a connected spanning tree")

    solve_model_path(model)


def solve_model_path(model: MazeModel) -> tuple[Cell, ...]:
    entry, exit_ = model_openings(model)
    graph = model_passage_graph(model)
    return graph_path(graph, entry.cell, exit_.cell)


def model_openings(model: MazeModel) -> tuple[Opening, Opening]:
    if len(model.openings) != 2:
        raise ValueError(f"Expected exactly two maze openings, found {len(model.openings)}")
    openings_by_role = {opening.role: opening for opening in model.openings}
    entry = openings_by_role.get("entry", model.openings[0])
    exit_ = openings_by_role.get("exit", model.openings[-1])
    if entry == exit_:
        raise ValueError("Maze entry and exit openings must be distinct")
    return entry, exit_


def model_passage_graph(model: MazeModel) -> dict[Cell, list[Cell]]:
    cells = {(row, col) for row in range(model.rows) for col in range(model.cols)}
    graph: dict[Cell, list[Cell]] = {cell: [] for cell in cells}
    for left, right in model.passages:
        if left not in graph or right not in graph:
            raise ValueError(f"Passage is out of bounds: {(left, right)}")
        graph[left].append(right)
        graph[right].append(left)
    return graph


def graph_path(graph: dict[Cell, list[Cell]], start: Cell, end: Cell) -> tuple[Cell, ...]:
    if start not in graph or end not in graph:
        raise ValueError(f"Path endpoints are not in the graph: {start}, {end}")

    previous: dict[Cell, Cell | None] = {start: None}
    queue = [start]
    for current in queue:
        if current == end:
            break
        for neighbor in graph[current]:
            if neighbor not in previous:
                previous[neighbor] = current
                queue.append(neighbor)

    if end not in previous:
        raise ValueError(f"No maze path connects {start} to {end}")

    path = [end]
    while path[-1] != start:
        prior = previous[path[-1]]
        if prior is None:
            raise ValueError(f"No maze path connects {start} to {end}")
        path.append(prior)
    path.reverse()
    return tuple(path)


def write_model(model: MazeModel, path: Path) -> None:
    path.write_text(json.dumps(model.to_json_dict(), indent=2) + "\n")


def read_model(path: Path) -> MazeModel:
    model = MazeModel.from_json_dict(json.loads(path.read_text()))
    validate_model(model)
    return model


def is_opening(model: MazeModel, cell: Cell, side: Side) -> bool:
    return any(opening.cell == cell and opening.side == side for opening in model.openings)


def wall_segments(model: MazeModel) -> tuple[GridSegment, ...]:
    passages = set(model.passages)
    walls: set[GridSegment] = set()

    for row in range(model.rows):
        for col in range(model.cols):
            cell = (row, col)
            for side, segment in cell_wall_segments(row, col):
                neighbor = step(cell, side)
                if in_bounds(model.rows, model.cols, neighbor):
                    if normalize_edge((cell, neighbor)) not in passages:
                        walls.add(normalize_grid_segment(segment))
                elif not is_opening(model, cell, side):
                    walls.add(normalize_grid_segment(segment))

    return tuple(sorted(walls))


def cell_wall_segments(row: int, col: int) -> tuple[tuple[Side, GridSegment], ...]:
    return (
        ("north", ((col, row), (col + 1, row))),
        ("south", ((col, row + 1), (col + 1, row + 1))),
        ("west", ((col, row), (col, row + 1))),
        ("east", ((col + 1, row), (col + 1, row + 1))),
    )


def merged_wall_segments(
    model: MazeModel,
) -> tuple[GridSegment, ...]:
    horizontal: dict[int, list[tuple[int, int]]] = {}
    vertical: dict[int, list[tuple[int, int]]] = {}

    for (x1, y1), (x2, y2) in wall_segments(model):
        if y1 == y2:
            horizontal.setdefault(y1, []).append((x1, x2))
        elif x1 == x2:
            vertical.setdefault(x1, []).append((y1, y2))
        else:
            raise ValueError(f"Expected axis-aligned wall segment: {((x1, y1), (x2, y2))}")

    merged: list[GridSegment] = []

    for y, intervals in horizontal.items():
        for start, end in merge_intervals(intervals):
            merged.append(((start, y), (end, y)))

    for x, intervals in vertical.items():
        for start, end in merge_intervals(intervals):
            merged.append(((x, start), (x, end)))

    return tuple(sorted(merged))


def merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if not intervals:
        return []

    result = []
    current_start, current_end = sorted(intervals)[0]
    for start, end in sorted(intervals)[1:]:
        if start <= current_end:
            current_end = max(current_end, end)
        else:
            result.append((current_start, current_end))
            current_start, current_end = start, end
    result.append((current_start, current_end))
    return result


def wall_joint_points(model: MazeModel) -> tuple[tuple[int, int], ...]:
    points = set()
    for start, end in merged_wall_segments(model):
        points.add(start)
        points.add(end)
    return tuple(sorted(points))


def write_svg(
    model: MazeModel,
    path: Path,
    cell_size: float = 18.0,
    margin: float = 8.0,
    wall_width: float = 2.0,
) -> None:
    width = model.cols * cell_size + 2 * margin
    height = model.rows * cell_size + 2 * margin

    def point(x: float, y: float) -> tuple[float, float]:
        return margin + x * cell_size, margin + y * cell_size

    wall_lines = []
    for (x1, y1), (x2, y2) in wall_segments(model):
        sx1, sy1 = point(x1, y1)
        sx2, sy2 = point(x2, y2)
        wall_lines.append(
            f'<line x1="{sx1:g}" y1="{sy1:g}" x2="{sx2:g}" y2="{sy2:g}" />'
        )

    solution_path = solve_model_path(model)
    path_points = " ".join(
        f"{point(col + 0.5, row + 0.5)[0]:g},{point(col + 0.5, row + 0.5)[1]:g}"
        for row, col in solution_path
    )

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width:g}" height="{height:g}" viewBox="0 0 {width:g} {height:g}">
  <rect width="100%" height="100%" fill="white" />
  <polyline points="{path_points}" fill="none" stroke="#d33" stroke-width="{max(2.0, cell_size * 0.22):g}" stroke-linecap="round" stroke-linejoin="round" opacity="0.75" />
  <g stroke="black" stroke-width="{wall_width:g}" stroke-linecap="square">
    {"".join(wall_lines)}
  </g>
</svg>
"""
    path.write_text(svg)


def export_solid(
    model: MazeModel,
    path: Path,
    cell_size: float = 8.0,
    wall_thickness: float = 1.0,
    wall_height: float = 5.0,
    floor_thickness: float = 0.8,
    show_solution_path: bool = False,
    solution_width: float | None = None,
    solution_height: float = 1.2,
    solution_floor_gap: float = 0.5,
    solution_end_extension: float | None = None,
) -> None:
    from build123d import Compound, export_step, export_stl

    solids = [
        aligned_box(
            (-wall_thickness / 2, -wall_thickness / 2, 0),
            (
                model.cols * cell_size + wall_thickness,
                model.rows * cell_size + wall_thickness,
                floor_thickness,
            ),
        )
    ]

    for (x1, y1), (x2, y2) in merged_wall_segments(model):
        start = x1 * cell_size, grid_y_to_world(model, y1, cell_size)
        end = x2 * cell_size, grid_y_to_world(model, y2, cell_size)
        solids.append(
            axis_aligned_prism_between(
                start,
                end,
                width=wall_thickness,
                height=floor_thickness + wall_height,
                z=0,
                cap_extension=wall_thickness / 2,
                description="wall segment",
            )
        )

    maze_solid = solids[0].fuse(*solids[1:]).clean().fix()
    result = maze_solid

    if show_solution_path:
        path_solid = make_solution_path_solid(
            model,
            cell_size=cell_size,
            wall_thickness=wall_thickness,
            floor_thickness=floor_thickness,
            wall_height=wall_height,
            width=solution_width if solution_width is not None else 1.2,
            height=solution_height,
            floor_gap=solution_floor_gap,
            end_extension=(
                solution_end_extension
                if solution_end_extension is not None
                else cell_size * 0.75
            ),
        )
        result = Compound([maze_solid, path_solid])

    suffix = path.suffix.lower()
    if suffix == ".stl":
        ok = export_stl(result, str(path))
    elif suffix in {".step", ".stp"}:
        ok = export_step(result, str(path))
    else:
        raise ValueError("3D output must end in .stl, .step, or .stp")
    if not ok:
        raise RuntimeError(f"Failed to export {path}")


def make_solution_path_solid(
    model: MazeModel,
    cell_size: float,
    wall_thickness: float,
    floor_thickness: float,
    wall_height: float,
    width: float,
    height: float,
    floor_gap: float,
    end_extension: float,
):
    if width <= 0:
        raise ValueError("Solution path width must be positive")
    if height <= 0:
        raise ValueError("Solution path height must be positive")
    if floor_gap < 0:
        raise ValueError("Solution path floor gap must be non-negative")
    if floor_gap + height >= wall_height:
        raise ValueError(
            "Solution path must stay below the wall top: "
            f"floor_gap + height = {floor_gap + height:g}, wall_height = {wall_height:g}"
        )
    if width >= cell_size - wall_thickness:
        raise ValueError("Solution path width is too large for the cell size")
    if end_extension < 0:
        raise ValueError("Solution path end extension must be non-negative")

    z = floor_thickness + floor_gap
    solids = []
    polyline = solution_overlay_points(model, cell_size, end_extension)

    for left, right in zip(polyline, polyline[1:]):
        solids.append(
            axis_aligned_prism_between(
                left,
                right,
                width=width,
                height=height,
                z=z,
                description="solution path segment",
            )
        )

    for center_x, center_y in polyline:
        solids.append(centered_square_prism((center_x, center_y), width, height, z))

    return solids[0].fuse(*solids[1:]).clean().fix()


def axis_aligned_prism_between(
    start: Point2D,
    end: Point2D,
    width: float,
    height: float,
    z: float,
    cap_extension: float = 0.0,
    description: str = "segment",
):
    start_x, start_y = start
    end_x, end_y = end
    if start_y == end_y:
        return aligned_box(
            (min(start_x, end_x) - cap_extension, start_y - width / 2, z),
            (abs(end_x - start_x) + 2 * cap_extension, width, height),
        )
    if start_x == end_x:
        return aligned_box(
            (start_x - width / 2, min(start_y, end_y) - cap_extension, z),
            (width, abs(end_y - start_y) + 2 * cap_extension, height),
        )
    raise ValueError(f"Expected axis-aligned {description}: {(start, end)}")


def centered_square_prism(
    center: Point2D,
    width: float,
    height: float,
    z: float,
):
    center_x, center_y = center
    return aligned_box(
        (center_x - width / 2, center_y - width / 2, z), (width, width, height)
    )


def aligned_box(origin: Point3D, size: Size3D):
    from build123d import Align, Box, Location

    return Location(origin) * Box(*size, align=(Align.MIN, Align.MIN, Align.MIN))


def solution_overlay_points(
    model: MazeModel, cell_size: float, end_extension: float
) -> tuple[tuple[float, float], ...]:
    solution_path = solve_model_path(model)
    points = [
        ((col + 0.5) * cell_size, grid_y_to_world(model, row + 0.5, cell_size))
        for row, col in solution_path
    ]
    entry, exit_ = model_openings(model)
    return (
        outside_opening_point(model, entry, cell_size, end_extension),
        *points,
        outside_opening_point(model, exit_, cell_size, end_extension),
    )


def outside_opening_point(
    model: MazeModel, opening: Opening, cell_size: float, extension: float
) -> tuple[float, float]:
    row, col = opening.cell
    center_x = (col + 0.5) * cell_size
    center_y = grid_y_to_world(model, row + 0.5, cell_size)
    if opening.side == "west":
        return -extension, center_y
    if opening.side == "east":
        return model.cols * cell_size + extension, center_y
    if opening.side == "north":
        return center_x, model.rows * cell_size + extension
    if opening.side == "south":
        return center_x, -extension
    raise ValueError(f"Unsupported opening side: {opening.side}")


def grid_y_to_world(model: MazeModel, grid_y: float, cell_size: float) -> float:
    return (model.rows - grid_y) * cell_size
