from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.crossed_maze import (
    Side,
    json_cell,
    json_node_ref,
    json_nodes_by_id,
    opening_node_sides,
    ordered_opening_node_sides,
    read_model,
    solve_model_path,
)


Point2D = tuple[float, float]
SpatialKey = tuple[int, int]
SupportStrategy = Literal["solid", "posts"]
WORLD_SIDE_DELTA: dict[Side, Point2D] = {
    "north": (0.0, 1.0),
    "south": (0.0, -1.0),
    "east": (1.0, 0.0),
    "west": (-1.0, 0.0),
}
FUSE_SPATIAL_CELL_SPAN = 8
CROSSED_3D_PLAN_FORMAT = "crossed-3d-plan"


@dataclass(frozen=True)
class Crossed3DOptions:
    cell_size: float
    lane_width: float
    base_height: float
    level_height: float
    base_plate_height: float
    opening_extension: float
    stair_segments: int
    solution_width: float
    solution_lift: float
    solution_thickness: float
    support_strategy: SupportStrategy
    support_width: int

    def __post_init__(self) -> None:
        if self.cell_size <= 0:
            raise ValueError("solid cell size must be positive")
        if not 0 < self.lane_width < self.cell_size:
            raise ValueError("lane width must be greater than 0 and less than cell size")
        if self.base_height <= 0:
            raise ValueError("base height must be positive")
        if self.level_height <= 0:
            raise ValueError("level height must be positive")
        if self.base_plate_height < 0:
            raise ValueError("base plate height must not be negative")
        if self.opening_extension < 0:
            raise ValueError("opening extension must not be negative")
        if self.stair_segments < 1:
            raise ValueError("stair segments must be at least 1")
        if self.solution_width <= 0:
            raise ValueError("solution width must be positive")
        if self.solution_width > self.lane_width:
            raise ValueError("solution width must not exceed lane width")
        if self.solution_lift <= 0:
            raise ValueError("solution lift must be positive")
        if self.solution_thickness <= 0:
            raise ValueError("solution thickness must be positive")
        if self.solution_thickness >= self.solution_lift:
            raise ValueError("solution thickness must be less than solution lift")
        if self.support_strategy not in {"solid", "posts"}:
            raise ValueError("support strategy must be 'solid' or 'posts'")
        if self.support_width <= 0:
            raise ValueError("support width must be positive")
        if self.support_width > self.lane_width:
            raise ValueError("support width must not exceed lane width")

    def top_z(self, level: int | float) -> float:
        return self.base_height + level * self.level_height

    def bridge_bottom_z(self, level: int | float) -> float:
        return self.connector_bottom_z(self.top_z(level))

    def connector_bottom_z(self, top: float) -> float:
        return max(0.0, top - self.base_height)


DEFAULT_CROSSED_3D_OPTIONS = Crossed3DOptions(
    cell_size=8.0,
    lane_width=4.0,
    base_height=2.0,
    level_height=5.0,
    base_plate_height=0.25,
    opening_extension=0.0,
    stair_segments=4,
    solution_width=3.0,
    solution_lift=2.0,
    solution_thickness=0.15,
    support_strategy="posts",
    support_width=1,
)

CROSSED_3D_OPTION_ARGUMENTS = (
    (
        ("--cell-size", "--solid-cell-size"),
        "cell_size",
        float,
        "3D size of one maze cell in model units",
    ),
    (("--lane-width",), "lane_width", float, "Width of platforms and connectors"),
    (
        ("--base-height",),
        "base_height",
        float,
        "Top height of integer level 0 above the model bottom",
    ),
    (
        ("--level-height",),
        "level_height",
        float,
        "Vertical height represented by one integer height level",
    ),
    (
        ("--base-plate-height",),
        "base_plate_height",
        float,
        "Thickness of the full rectangular base plate",
    ),
    (
        ("--opening-extension",),
        "opening_extension",
        float,
        "Length of entry/exit extensions outside the maze base",
    ),
    (
        ("--stair-segments",),
        "stair_segments",
        int,
        "Number of intermediate block steps for a one-level transition",
    ),
    (("--solution-width",), "solution_width", float, "Width of the solution ribbon"),
    (
        ("--solution-lift",),
        "solution_lift",
        float,
        "Vertical gap between platform top and solution ribbon",
    ),
    (
        ("--solution-thickness",),
        "solution_thickness",
        float,
        "Positive thickness of the raised solution ribbon",
    ),
    (
        ("--support-strategy",),
        "support_strategy",
        str,
        "Support strategy for raised platforms: solid or posts",
    ),
    (
        ("--support-width",),
        "support_width",
        int,
        "Integer width of square support posts, not exceeding lane width",
    ),
)


MazeBoxKind = Literal["base_plate", "platform", "bridge", "connector", "opening", "support"]
SolutionRibbonKind = Literal["node", "link", "opening"]


@dataclass(frozen=True)
class BoxPrimitive:
    kind: MazeBoxKind
    min_x: float
    min_y: float
    max_x: float
    max_y: float
    bottom: float
    top: float
    spatial_key: SpatialKey | None


@dataclass(frozen=True)
class SlopedSegmentPrimitive:
    kind: Literal["stair"]
    start: Point2D
    end: Point2D
    width: float
    bottom_start: float
    bottom_end: float
    top: float
    spatial_key: SpatialKey


@dataclass(frozen=True)
class RibbonBoxPrimitive:
    kind: SolutionRibbonKind
    center: Point2D
    width: float
    top: float
    thickness: float


@dataclass(frozen=True)
class RibbonSegmentPrimitive:
    kind: SolutionRibbonKind
    start: Point2D
    start_z: float
    end: Point2D
    end_z: float
    width: float
    thickness: float


MazePrimitive = BoxPrimitive | SlopedSegmentPrimitive
SolutionPrimitive = RibbonBoxPrimitive | RibbonSegmentPrimitive
MAZE_PRIMITIVE_CLASSES = {
    "box": BoxPrimitive,
    "sloped_segment": SlopedSegmentPrimitive,
}
SOLUTION_PRIMITIVE_CLASSES = {
    "ribbon_box": RibbonBoxPrimitive,
    "ribbon_segment": RibbonSegmentPrimitive,
}


@dataclass(frozen=True)
class Crossed3DPlan:
    rows: int
    cols: int
    maze_primitives: tuple[MazePrimitive, ...]
    solution_primitives: tuple[SolutionPrimitive, ...]
    walk_graph: dict[str, object]


def write_crossed_3d_plan(
    path: Path,
    plan: Crossed3DPlan,
    *,
    parameters: Crossed3DOptions | None = None,
) -> None:
    path.write_text(
        json.dumps(
            crossed_3d_plan_to_dict(plan, parameters=parameters),
            ensure_ascii=True,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def read_crossed_3d_plan(path: Path) -> Crossed3DPlan:
    data = json.loads(path.read_text(encoding="utf-8"))
    return crossed_3d_plan_from_dict(data)


def crossed_3d_plan_to_dict(
    plan: Crossed3DPlan,
    *,
    parameters: Crossed3DOptions | None = None,
) -> dict[str, object]:
    result: dict[str, object] = {
        "format": CROSSED_3D_PLAN_FORMAT,
        "coordinate_system": {
            "point_order": ["x", "y", "z"],
            "x": "maze column axis, increasing east/right",
            "y": "maze row axis transformed to world coordinates, increasing north/up",
            "z": "vertical height",
        },
        "rows": plan.rows,
        "cols": plan.cols,
        "maze_primitives": [
            maze_primitive_to_dict(primitive) for primitive in plan.maze_primitives
        ],
        "solution_primitives": [
            solution_primitive_to_dict(primitive)
            for primitive in plan.solution_primitives
        ],
        "walk_graph": plan.walk_graph,
    }
    if parameters is not None:
        result["parameters"] = crossed_3d_options_to_dict(parameters)
    return result


def crossed_3d_plan_from_dict(data: object) -> Crossed3DPlan:
    plan_data = data
    plan_format = plan_data.get("format")
    if plan_format != CROSSED_3D_PLAN_FORMAT:
        raise ValueError(
            f"Expected {CROSSED_3D_PLAN_FORMAT!r} format, got {plan_format!r}"
        )
    return Crossed3DPlan(
        int(plan_data["rows"]),
        int(plan_data["cols"]),
        tuple(
            maze_primitive_from_dict(primitive)
            for primitive in plan_data["maze_primitives"]
        ),
        tuple(
            solution_primitive_from_dict(primitive)
            for primitive in plan_data["solution_primitives"]
        ),
        dict(plan_data.get("walk_graph", {})),
    )


def crossed_3d_options_to_dict(options: Crossed3DOptions) -> dict[str, object]:
    return asdict(options)


def maze_primitive_to_dict(primitive: MazePrimitive) -> dict[str, object]:
    if isinstance(primitive, BoxPrimitive):
        return primitive_to_dict("box", primitive)
    if isinstance(primitive, SlopedSegmentPrimitive):
        return primitive_to_dict("sloped_segment", primitive)
    raise TypeError(f"Unsupported maze primitive: {primitive!r}")


def maze_primitive_from_dict(data: object) -> MazePrimitive:
    primitive_type, primitive = typed_primitive_dict(data)
    if "spatial_key" in primitive:
        primitive["spatial_key"] = optional_int_pair(primitive.get("spatial_key"))
    if primitive_type == "sloped_segment":
        primitive["start"] = point2(primitive.get("start"))
        primitive["end"] = point2(primitive.get("end"))
    return MAZE_PRIMITIVE_CLASSES[primitive_type](**primitive)


def solution_primitive_to_dict(primitive: SolutionPrimitive) -> dict[str, object]:
    if isinstance(primitive, RibbonBoxPrimitive):
        return primitive_to_dict("ribbon_box", primitive)
    if isinstance(primitive, RibbonSegmentPrimitive):
        return primitive_to_dict("ribbon_segment", primitive)
    raise TypeError(f"Unsupported solution primitive: {primitive!r}")


def solution_primitive_from_dict(data: object) -> SolutionPrimitive:
    primitive_type, primitive = typed_primitive_dict(data)
    if primitive_type == "ribbon_box":
        primitive["center"] = point2(primitive.get("center"))
    elif primitive_type == "ribbon_segment":
        primitive["start"] = point2(primitive.get("start"))
        primitive["end"] = point2(primitive.get("end"))
    return SOLUTION_PRIMITIVE_CLASSES[primitive_type](**primitive)


def primitive_to_dict(primitive_type: str, primitive: object) -> dict[str, object]:
    return {"type": primitive_type, **asdict(primitive)}


def typed_primitive_dict(value: object) -> tuple[str, dict[str, object]]:
    primitive = dict(value)
    primitive_type = str(primitive.pop("type"))
    return primitive_type, primitive


def point2(value: object) -> Point2D:
    return float(value[0]), float(value[1])


def point3_to_json(point: tuple[float, float, float]) -> list[float]:
    return [point[0], point[1], point[2]]


def int_pair(value: object) -> SpatialKey:
    return int(value[0]), int(value[1])


def optional_int_pair(value: object) -> SpatialKey | None:
    if value is None:
        return None
    return int_pair(value)


def build_crossed_3d_plan(
    model: dict[str, object],
    options: Crossed3DOptions,
    *,
    include_solution: bool,
) -> Crossed3DPlan:
    rows = int(model["rows"])
    cols = int(model["cols"])
    nodes = model["nodes"]
    links = model["links"]

    heights = model_heights(model)
    validate_bridge_clearance(model, options, include_solution=include_solution)
    nodes_by_id = json_nodes_by_id(nodes)
    crossing_over_nodes = crossing_node_set(model, "over_node")
    support_node_ids = (
        key_support_node_ids(model, nodes_by_id, heights, crossing_over_nodes)
        if options.support_strategy == "posts"
        else set()
    )

    maze_primitives: list[MazePrimitive] = []
    if options.base_plate_height > 0:
        maze_primitives.append(
            BoxPrimitive(
                "base_plate",
                0.0,
                0.0,
                cols * options.cell_size,
                rows * options.cell_size,
                0.0,
                options.base_plate_height,
                None,
            )
        )

    for node_id, node in sorted(nodes_by_id.items()):
        center = node_center(node, rows, options.cell_size)
        height_level = heights[node_id]
        top = options.top_z(height_level)
        if node_id in crossing_over_nodes:
            primitive = centered_box_primitive(
                "bridge",
                center,
                options.lane_width,
                options.bridge_bottom_z(height_level),
                top,
                node_spatial_key(node),
            )
        else:
            platform_bottom = (
                0.0
                if options.support_strategy == "solid"
                else options.connector_bottom_z(top)
            )
            primitive = centered_box_primitive(
                "platform",
                center,
                options.lane_width,
                platform_bottom,
                top,
                node_spatial_key(node),
            )
        maze_primitives.append(primitive)
        if node_id in support_node_ids:
            support_top = options.connector_bottom_z(top)
            if support_top > 0:
                maze_primitives.append(
                    centered_box_primitive(
                        "support",
                        center,
                        options.support_width,
                        0.0,
                        support_top,
                        node_spatial_key(node),
                    )
                )

    for link in links:
        left = json_node_ref(link, "from")
        right = json_node_ref(link, "to")
        key = link_spatial_key(nodes_by_id[left], nodes_by_id[right])
        maze_primitives.extend(
            link_primitives(
                nodes_by_id[left],
                nodes_by_id[right],
                heights[left],
                heights[right],
                rows,
                options,
                key,
            )
        )

    for node_id, side in opening_node_sides(model):
        node = nodes_by_id[node_id]
        center = node_center(node, rows, options.cell_size)
        dx, dy = WORLD_SIDE_DELTA[side]
        start = (
            center[0] + dx * options.lane_width / 2,
            center[1] + dy * options.lane_width / 2,
        )
        end = (
            center[0] + dx * (options.cell_size / 2 + options.opening_extension),
            center[1] + dy * (options.cell_size / 2 + options.opening_extension),
        )
        height_level = heights[node_id]
        top = options.top_z(height_level)
        maze_primitives.append(
            segment_box_primitive(
                "opening",
                start,
                end,
                options.lane_width,
                options.connector_bottom_z(top),
                top,
                node_spatial_key(node),
            )
        )

    solution_primitives: list[SolutionPrimitive] = []
    if include_solution:
        solution_primitives = build_solution_ribbon_primitives(
            model,
            nodes_by_id,
            heights,
            rows,
            options,
        )
    walk_graph = build_walk_graph(model, nodes_by_id, heights, rows, options)
    return Crossed3DPlan(
        rows,
        cols,
        tuple(maze_primitives),
        tuple(solution_primitives),
        walk_graph,
    )


def key_support_node_ids(
    model: dict[str, object],
    nodes_by_id: dict[str, dict[str, object]],
    heights: dict[str, int],
    crossing_over_nodes: set[str],
) -> set[str]:
    neighbors = node_neighbor_ids(model)
    opening_nodes = {node_id for node_id, _side in opening_node_sides(model)}
    support_nodes: set[str] = set()

    for node_id, node in nodes_by_id.items():
        if node_id in crossing_over_nodes:
            continue
        node_neighbors = neighbors.get(node_id, [])
        if node_id in opening_nodes or len(node_neighbors) <= 1:
            support_nodes.add(node_id)
            continue
        if any(heights[neighbor_id] != heights[node_id] for neighbor_id in node_neighbors):
            support_nodes.add(node_id)
            continue
        if len(node_neighbors) != 2:
            continue
        directions = [
            node_direction(node, nodes_by_id[neighbor_id])
            for neighbor_id in node_neighbors
        ]
        if not opposite_directions(directions[0], directions[1]):
            support_nodes.add(node_id)

    return support_nodes


def node_neighbor_ids(model: dict[str, object]) -> dict[str, list[str]]:
    neighbors: dict[str, list[str]] = {}
    for link in model["links"]:
        left = json_node_ref(link, "from")
        right = json_node_ref(link, "to")
        neighbors.setdefault(left, []).append(right)
        neighbors.setdefault(right, []).append(left)
    return neighbors


def node_direction(
    from_node: dict[str, object],
    to_node: dict[str, object],
) -> tuple[int, int]:
    from_row, from_col = node_cell(from_node)
    to_row, to_col = node_cell(to_node)
    return sign(to_row - from_row), sign(to_col - from_col)


def opposite_directions(
    left: tuple[int, int],
    right: tuple[int, int],
) -> bool:
    return left[0] == -right[0] and left[1] == -right[1]


def sign(value: int) -> int:
    return (value > 0) - (value < 0)


def build_walk_graph(
    model: dict[str, object],
    nodes_by_id: dict[str, dict[str, object]],
    heights: dict[str, int],
    rows: int,
    options: Crossed3DOptions,
) -> dict[str, object]:
    nodes = [
        {
            "id": node_id,
            "position": point3_to_json(node_walk_position(node, heights[node_id], rows, options)),
        }
        for node_id, node in sorted(nodes_by_id.items())
    ]
    edges = []
    for link in model["links"]:
        left = json_node_ref(link, "from")
        right = json_node_ref(link, "to")
        edges.append(
            {
                "from": left,
                "to": right,
                "kind": "link",
                "polyline": [
                    point3_to_json(node_walk_position(nodes_by_id[left], heights[left], rows, options)),
                    point3_to_json(node_walk_position(nodes_by_id[right], heights[right], rows, options)),
                ],
            }
        )

    openings = []
    for index, (node_id, side) in enumerate(ordered_opening_node_sides(model)):
        opening_id = f"opening:{index}"
        node_position = node_walk_position(nodes_by_id[node_id], heights[node_id], rows, options)
        opening_position = opening_walk_position(
            nodes_by_id[node_id],
            heights[node_id],
            side,
            rows,
            options,
        )
        openings.append(
            {
                "id": opening_id,
                "node_id": node_id,
                "side": side,
                "position": opening_position,
            }
        )
        nodes.append({"id": opening_id, "position": point3_to_json(opening_position)})
        edges.append(
            {
                "from": opening_id,
                "to": node_id,
                "kind": "opening",
                "polyline": [
                    point3_to_json(opening_position),
                    point3_to_json(node_position),
                ],
            }
        )

    solution_path = list(solve_model_path(model, nodes_by_id))
    if len(openings) == 2:
        start_opening = openings[0]
        end_opening = openings[1]
        if solution_path and solution_path[0] != start_opening["node_id"]:
            solution_path.reverse()
        solution_path = [start_opening["id"], *solution_path, end_opening["id"]]
    return {
        "nodes": nodes,
        "edges": edges,
        "start_node": openings[0]["id"] if openings else None,
        "end_node": openings[1]["id"] if len(openings) > 1 else None,
        "solution_path": solution_path,
    }


def build_solution_ribbon_primitives(
    model: dict[str, object],
    nodes_by_id: dict[str, dict[str, object]],
    heights: dict[str, int],
    rows: int,
    options: Crossed3DOptions,
) -> list[SolutionPrimitive]:
    path = solve_model_path(model, nodes_by_id, use_opening_roles=False)
    primitives: list[SolutionPrimitive] = []
    for node_id in path:
        primitives.append(
            node_ribbon_primitive(
                nodes_by_id[node_id],
                heights[node_id],
                rows,
                options,
            )
        )
    for left, right in zip(path, path[1:]):
        primitives.append(
            ribbon_between_primitive(
                nodes_by_id[left],
                nodes_by_id[right],
                heights[left],
                heights[right],
                rows,
                options,
            )
        )
    for node_id, side in opening_node_sides(model):
        primitives.append(
            opening_ribbon_primitive(
                nodes_by_id[node_id],
                heights[node_id],
                side,
                rows,
                options,
            )
        )
    if not primitives:
        raise ValueError("Solution path produced no ribbon parts")
    return primitives


def model_heights(model: dict[str, object]) -> dict[str, int]:
    height_plan = model["height_plan"]
    heights = height_plan["heights"]
    return {str(node_id): int(height) for node_id, height in heights.items()}


def validate_bridge_clearance(
    model: dict[str, object],
    options: Crossed3DOptions,
    *,
    include_solution: bool,
) -> None:
    gap_levels = int(model["height_plan"]["parameters"]["gap_levels"])
    if gap_levels <= 0:
        raise ValueError("height_plan parameters must include a positive gap_levels value")
    connector_thickness = options.base_height
    clearance = gap_levels * options.level_height - connector_thickness
    if clearance <= 0:
        raise ValueError(
            "connector thickness leaves no clearance under crossing bridges: "
            f"gap_levels * level_height - connector_thickness = {clearance:g}"
        )
    if include_solution and options.solution_lift >= clearance:
        raise ValueError(
            "solution lift must be lower than crossing clearance: "
            f"solution_lift = {options.solution_lift:g}, clearance = {clearance:g}"
        )


def crossing_node_set(model: dict[str, object], key: str) -> set[str]:
    return {crossing[key] for crossing in model["crossings"]}


def node_cell(node: dict[str, object]) -> tuple[int, int]:
    return json_cell(node)


def node_spatial_key(node: dict[str, object]) -> SpatialKey:
    return cell_spatial_key(*node_cell(node))


def link_spatial_key(
    left_node: dict[str, object],
    right_node: dict[str, object],
) -> SpatialKey:
    left_row, left_col = node_cell(left_node)
    right_row, right_col = node_cell(right_node)
    return cell_spatial_key((left_row + right_row) // 2, (left_col + right_col) // 2)


def cell_spatial_key(row: int, col: int) -> SpatialKey:
    return row // FUSE_SPATIAL_CELL_SPAN, col // FUSE_SPATIAL_CELL_SPAN


def node_center(node: dict[str, object], rows: int, cell_size: float) -> Point2D:
    row, col = node_cell(node)
    return (col + 0.5) * cell_size, grid_y_to_world(rows, row + 0.5, cell_size)


def node_walk_position(
    node: dict[str, object],
    height: int,
    rows: int,
    options: Crossed3DOptions,
) -> tuple[float, float, float]:
    center = node_center(node, rows, options.cell_size)
    return center[0], center[1], options.top_z(height)


def opening_walk_position(
    node: dict[str, object],
    height: int,
    side: Side,
    rows: int,
    options: Crossed3DOptions,
) -> tuple[float, float, float]:
    center = node_center(node, rows, options.cell_size)
    dx, dy = WORLD_SIDE_DELTA[side]
    return (
        center[0] + dx * (options.cell_size / 2 + options.opening_extension),
        center[1] + dy * (options.cell_size / 2 + options.opening_extension),
        options.top_z(height),
    )


def grid_y_to_world(rows: int, grid_y: float, cell_size: float) -> float:
    return (rows - grid_y) * cell_size


def link_primitives(
    left_node: dict[str, object],
    right_node: dict[str, object],
    left_height: int,
    right_height: int,
    rows: int,
    options: Crossed3DOptions,
    spatial_key: SpatialKey,
) -> list[MazePrimitive]:
    left_center = node_center(left_node, rows, options.cell_size)
    right_center = node_center(right_node, rows, options.cell_size)
    start, end = connector_endpoints(left_center, right_center, options.lane_width)
    height_delta = right_height - left_height
    if abs(height_delta) > 1:
        raise ValueError(
            f"Link height difference is greater than 1: {left_node!r}, {right_node!r}"
        )

    if height_delta == 0:
        top = options.top_z(left_height)
        return [
            segment_box_primitive(
                "connector",
                start,
                end,
                options.lane_width,
                options.connector_bottom_z(top),
                top,
                spatial_key,
            )
        ]

    primitives: list[MazePrimitive] = []
    left_top = options.top_z(left_height)
    right_top = options.top_z(right_height)
    stair_rise = abs(right_top - left_top) / (options.stair_segments + 1)
    if stair_rise >= options.base_height:
        raise ValueError(
            "Each stair rise must be lower than base height to build a sloped "
            f"underside: rise = {stair_rise:g}, base height = {options.base_height:g}"
        )
    for index in range(options.stair_segments):
        start_fraction = index / options.stair_segments
        end_fraction = (index + 1) / options.stair_segments
        top = left_top + (right_top - left_top) * (
            (index + 1) / (options.stair_segments + 1)
        )
        if height_delta > 0:
            bottom_start = top - options.base_height
            bottom_end = top - (options.base_height - stair_rise)
        else:
            bottom_start = top - (options.base_height - stair_rise)
            bottom_end = top - options.base_height
        primitives.append(
            SlopedSegmentPrimitive(
                "stair",
                interpolate(start, end, start_fraction),
                interpolate(start, end, end_fraction),
                options.lane_width,
                bottom_start,
                bottom_end,
                top,
                spatial_key,
            )
        )
    return primitives


def node_ribbon_primitive(
    node: dict[str, object],
    height: int,
    rows: int,
    options: Crossed3DOptions,
) -> RibbonBoxPrimitive:
    center = node_center(node, rows, options.cell_size)
    z = options.top_z(height) + options.solution_lift
    return RibbonBoxPrimitive("node", center, options.solution_width, z, options.solution_thickness)


def ribbon_between_primitive(
    left_node: dict[str, object],
    right_node: dict[str, object],
    left_height: int,
    right_height: int,
    rows: int,
    options: Crossed3DOptions,
) -> RibbonSegmentPrimitive:
    left_center = node_center(left_node, rows, options.cell_size)
    right_center = node_center(right_node, rows, options.cell_size)
    start, end = connector_endpoints(left_center, right_center, options.solution_width)
    return RibbonSegmentPrimitive(
        "link",
        start,
        options.top_z(left_height) + options.solution_lift,
        end,
        options.top_z(right_height) + options.solution_lift,
        options.solution_width,
        options.solution_thickness,
    )


def opening_ribbon_primitive(
    node: dict[str, object],
    height: int,
    side: Side,
    rows: int,
    options: Crossed3DOptions,
) -> RibbonSegmentPrimitive:
    center = node_center(node, rows, options.cell_size)
    dx, dy = WORLD_SIDE_DELTA[side]
    start = (
        center[0] + dx * options.solution_width / 2,
        center[1] + dy * options.solution_width / 2,
    )
    end = (
        center[0] + dx * options.cell_size / 2,
        center[1] + dy * options.cell_size / 2,
    )
    z = options.top_z(height) + options.solution_lift
    return RibbonSegmentPrimitive(
        "opening",
        start,
        z,
        end,
        z,
        options.solution_width,
        options.solution_thickness,
    )


def centered_box_primitive(
    kind: MazeBoxKind,
    center: Point2D,
    width: float,
    bottom: float,
    top: float,
    spatial_key: SpatialKey | None,
) -> BoxPrimitive:
    center_x, center_y = center
    return BoxPrimitive(
        kind,
        center_x - width / 2,
        center_y - width / 2,
        center_x + width / 2,
        center_y + width / 2,
        bottom,
        top,
        spatial_key,
    )


def segment_box_primitive(
    kind: MazeBoxKind,
    start: Point2D,
    end: Point2D,
    width: float,
    bottom: float,
    top: float,
    spatial_key: SpatialKey | None,
) -> BoxPrimitive:
    start_x, start_y = start
    end_x, end_y = end
    if abs(start_y - end_y) < 1e-9:
        return BoxPrimitive(
            kind,
            min(start_x, end_x),
            start_y - width / 2,
            max(start_x, end_x),
            start_y + width / 2,
            bottom,
            top,
            spatial_key,
        )
    if abs(start_x - end_x) < 1e-9:
        return BoxPrimitive(
            kind,
            start_x - width / 2,
            min(start_y, end_y),
            start_x + width / 2,
            max(start_y, end_y),
            bottom,
            top,
            spatial_key,
        )
    raise ValueError(f"Expected axis-aligned connector: {(start, end)}")


def connector_endpoints(
    start: Point2D,
    end: Point2D,
    platform_width: float,
) -> tuple[Point2D, Point2D]:
    start_x, start_y = start
    end_x, end_y = end
    offset = platform_width / 2
    if abs(start_y - end_y) < 1e-9:
        direction = 1.0 if end_x > start_x else -1.0
        return (
            (start_x + direction * offset, start_y),
            (end_x - direction * offset, end_y),
        )
    if abs(start_x - end_x) < 1e-9:
        direction = 1.0 if end_y > start_y else -1.0
        return (
            (start_x, start_y + direction * offset),
            (end_x, end_y - direction * offset),
        )
    raise ValueError(f"Expected adjacent axis-aligned node centers: {(start, end)}")


def interpolate(start: Point2D, end: Point2D, fraction: float) -> Point2D:
    return (
        start[0] + (end[0] - start[0]) * fraction,
        start[1] + (end[1] - start[1]) * fraction,
    )


def add_crossed_3d_option_arguments(parser: argparse.ArgumentParser) -> None:
    for flags, attribute, value_type, help_text in CROSSED_3D_OPTION_ARGUMENTS:
        parser.add_argument(
            *flags,
            dest=attribute,
            type=value_type,
            default=getattr(DEFAULT_CROSSED_3D_OPTIONS, attribute),
            help=f"{help_text} (default: %(default)s)",
        )


def crossed_3d_options_from_args(args: argparse.Namespace) -> Crossed3DOptions:
    return Crossed3DOptions(
        **{
            field: getattr(args, field)
            for field in crossed_3d_options_to_dict(DEFAULT_CROSSED_3D_OPTIONS)
        }
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Build a backend-independent crossed maze 3D plan from a maze JSON model."
        )
    )
    parser.add_argument(
        "model_file",
        type=Path,
        help="Input crossed maze JSON model with a height_plan field",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        required=True,
        help="Output crossed 3D plan JSON file",
    )
    add_crossed_3d_option_arguments(parser)
    solution_group = parser.add_mutually_exclusive_group()
    solution_group.add_argument(
        "--show-solution-path",
        action="store_true",
        default=True,
        help="Include raised solution ribbon primitives in the plan (default)",
    )
    solution_group.add_argument(
        "--hide-solution-path",
        action="store_false",
        dest="show_solution_path",
        help="Do not include solution ribbon primitives in the plan",
    )
    args = parser.parse_args()

    options = crossed_3d_options_from_args(args)
    model = read_model(args.model_file)
    plan = build_crossed_3d_plan(
        model,
        options,
        include_solution=args.show_solution_path,
    )
    write_crossed_3d_plan(args.output, plan, parameters=options)
    print(
        f"wrote {args.output} "
        f"({len(plan.maze_primitives)} maze primitives, "
        f"{len(plan.solution_primitives)} solution primitives)"
    )


if __name__ == "__main__":
    main()
