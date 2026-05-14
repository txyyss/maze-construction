from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from core.crossed_maze import (
    Side,
    json_cell,
    json_node_ref,
    json_nodes_by_id,
    opening_node_sides,
    solve_model_path,
)


Point2D = tuple[float, float]
SpatialKey = tuple[int, int]
WORLD_SIDE_DELTA: dict[Side, Point2D] = {
    "north": (0.0, 1.0),
    "south": (0.0, -1.0),
    "east": (1.0, 0.0),
    "west": (-1.0, 0.0),
}
FUSE_SPATIAL_CELL_SPAN = 8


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
        if self.solution_thickness < 0:
            raise ValueError("solution thickness must not be negative")
        if self.solution_thickness >= self.solution_lift:
            raise ValueError("solution thickness must be less than solution lift")

    def top_z(self, level: int | float) -> float:
        return self.base_height + level * self.level_height

    def bridge_bottom_z(self, level: int | float) -> float:
        return self.connector_bottom_z(self.top_z(level))

    def connector_bottom_z(self, top: float) -> float:
        return max(0.0, top - self.base_height)


MazeBoxKind = Literal["base_plate", "platform", "bridge", "connector", "opening"]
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


@dataclass(frozen=True)
class Crossed3DPlan:
    rows: int
    cols: int
    maze_primitives: tuple[MazePrimitive, ...]
    solution_primitives: tuple[SolutionPrimitive, ...]


def build_crossed_3d_plan(
    model: dict[str, object],
    options: Crossed3DOptions,
    *,
    include_solution: bool,
) -> Crossed3DPlan:
    rows = int(model["rows"])
    cols = int(model["cols"])
    nodes = model.get("nodes")
    links = model.get("links")
    if not isinstance(nodes, list):
        raise ValueError("Model is missing a nodes list")
    if not isinstance(links, list):
        raise ValueError("Model is missing a links list")

    heights = model_heights(model)
    validate_bridge_clearance(model, options, include_solution=include_solution)
    nodes_by_id = json_nodes_by_id(nodes)
    validate_height_coverage(nodes_by_id, heights)
    crossing_over_nodes = crossing_node_set(model, "over_node")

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
            primitive = centered_box_primitive(
                "platform",
                center,
                options.lane_width,
                0.0,
                top,
                node_spatial_key(node),
            )
        maze_primitives.append(primitive)

    for link in links:
        if not isinstance(link, dict):
            raise ValueError("Model contains a non-object link")
        left = json_node_ref(link, "from")
        right = json_node_ref(link, "to")
        if left not in nodes_by_id or right not in nodes_by_id:
            raise ValueError(f"Link references an unknown node: {left!r}, {right!r}")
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
    return Crossed3DPlan(rows, cols, tuple(maze_primitives), tuple(solution_primitives))


def build_solution_ribbon_primitives(
    model: dict[str, object],
    nodes_by_id: dict[str, dict[str, object]],
    heights: dict[str, int],
    rows: int,
    options: Crossed3DOptions,
) -> list[SolutionPrimitive]:
    path = solve_model_path(model, nodes_by_id)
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
        if node_id not in nodes_by_id:
            raise ValueError(f"Opening references an unknown node: {node_id!r}")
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
    height_plan = model.get("height_plan")
    if not isinstance(height_plan, dict):
        raise ValueError(
            "Model is missing height_plan; regenerate it with "
            "python -m core.generate_crossed_maze"
        )
    heights = height_plan.get("heights")
    if not isinstance(heights, dict):
        raise ValueError("height_plan is missing a heights object")
    return {str(node_id): int(height) for node_id, height in heights.items()}


def validate_height_coverage(
    nodes_by_id: dict[str, dict[str, object]],
    heights: dict[str, int],
) -> None:
    missing = sorted(set(nodes_by_id) - set(heights))
    if missing:
        raise ValueError(f"height_plan is missing heights for nodes: {missing[:5]!r}")


def validate_bridge_clearance(
    model: dict[str, object],
    options: Crossed3DOptions,
    *,
    include_solution: bool,
) -> None:
    height_plan = model.get("height_plan")
    if not isinstance(height_plan, dict):
        raise ValueError(
            "Model is missing height_plan; regenerate it with "
            "python -m core.generate_crossed_maze"
        )
    parameters = height_plan.get("parameters")
    if not isinstance(parameters, dict):
        raise ValueError("height_plan is missing a parameters object")
    gap_levels = int(parameters.get("gap_levels", 0))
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
    crossings = model.get("crossings")
    if not isinstance(crossings, list):
        raise ValueError("Model is missing a crossings list")
    result = set()
    for crossing in crossings:
        if not isinstance(crossing, dict):
            raise ValueError("Model contains a non-object crossing")
        node = crossing.get(key)
        if not isinstance(node, str):
            raise ValueError(f"Invalid crossing {key}: {node!r}")
        result.add(node)
    return result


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
