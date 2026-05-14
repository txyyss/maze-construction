#!/usr/bin/env python3
from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path
from typing import Literal

from crossed_maze import (
    Side,
    json_cell,
    json_node_ref,
    json_nodes_by_id,
    opening_node_sides,
    read_model,
    solve_model_path,
)


Point2D = tuple[float, float]
Point3D = tuple[float, float, float]
Size3D = tuple[float, float, float]
SpatialKey = tuple[int, int]
OutputKind = Literal["step", "stl"]
FUSE_SPATIAL_CELL_SPAN = 8
FUSE_FANOUT = 16

WORLD_SIDE_DELTA: dict[Side, Point2D] = {
    "north": (0.0, 1.0),
    "south": (0.0, -1.0),
    "east": (1.0, 0.0),
    "west": (-1.0, 0.0),
}


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Render a weave/crossed maze with an embedded height_plan as a first-pass "
            "3D platform/bridge model."
        )
    )
    parser.add_argument(
        "model_file",
        type=Path,
        help="Input JSON weave model with a height_plan field",
    )
    parser.add_argument("--step", type=Path, help="Write a 3D STEP rendering")
    parser.add_argument("--stl", type=Path, help="Write a 3D STL rendering")
    parser.add_argument("--maze-step", type=Path, help="Write only the maze body to STEP")
    parser.add_argument("--maze-stl", type=Path, help="Write only the maze body to STL")
    parser.add_argument(
        "--solution-step",
        type=Path,
        help="Write only the raised solution ribbon to STEP",
    )
    parser.add_argument(
        "--solution-stl",
        type=Path,
        help="Write only the raised solution ribbon to STL",
    )
    parser.add_argument(
        "--solid-cell-size",
        type=float,
        default=8.0,
        help="3D size of one maze cell in model units, typically millimeters (default: 8)",
    )
    parser.add_argument(
        "--lane-width",
        type=float,
        default=None,
        help="Width of platforms and connectors (default: 4)",
    )
    parser.add_argument(
        "--base-height",
        type=float,
        default=4.0,
        help="Top height of integer level 0 above the model bottom (default: 4)",
    )
    parser.add_argument(
        "--level-height",
        type=float,
        default=5.0,
        help="Vertical height represented by one integer height level (default: 5)",
    )
    parser.add_argument(
        "--base-plate-height",
        type=float,
        default=0.25,
        help="Thickness of the full rectangular base plate (default: 0.25)",
    )
    parser.add_argument(
        "--opening-extension",
        type=float,
        default=0.0,
        help="Length of entry/exit extensions outside the maze base (default: 0)",
    )
    parser.add_argument(
        "--stair-segments",
        type=int,
        default=4,
        help="Number of intermediate block steps used for a one-level height transition (default: 4)",
    )
    parser.add_argument(
        "--fuse-maze",
        action="store_true",
        help=(
            "Boolean-union maze pieces within spatial chunks before export; "
            "cleaner than raw pieces and scalable for large mazes"
        ),
    )
    parser.add_argument(
        "--global-fuse-maze",
        action="store_true",
        help=(
            "Also try to union the fused spatial chunks into one body; "
            "can be very slow on larger mazes"
        ),
    )
    solution_group = parser.add_mutually_exclusive_group()
    solution_group.add_argument(
        "--show-solution-path",
        action="store_true",
        default=True,
        help="Include a raised solution ribbon in the 3D output (default)",
    )
    solution_group.add_argument(
        "--hide-solution-path",
        action="store_false",
        dest="show_solution_path",
        help="Do not include the 3D solution ribbon",
    )
    parser.add_argument(
        "--solution-width",
        type=float,
        default=None,
        help="Width of the solution ribbon (default: 3)",
    )
    parser.add_argument(
        "--solution-lift",
        type=float,
        default=2.0,
        help="Vertical gap between the platform top and solution ribbon (default: 2)",
    )
    parser.add_argument(
        "--solution-thickness",
        type=float,
        default=0.15,
        help="Thickness of the solution ribbon; use 0 for a surface-only ribbon (default: 0.15)",
    )
    args = parser.parse_args()

    output_paths = (
        args.step,
        args.stl,
        args.maze_step,
        args.maze_stl,
        args.solution_step,
        args.solution_stl,
    )
    if not any(output_paths):
        parser.error(
            "Specify at least one output: --step, --stl, --maze-step, "
            "--maze-stl, --solution-step, or --solution-stl"
        )

    model = read_model(args.model_file)
    options = SolidOptions(
        cell_size=args.solid_cell_size,
        lane_width=(
            args.lane_width
            if args.lane_width is not None
            else 4.0
        ),
        base_height=args.base_height,
        level_height=args.level_height,
        base_plate_height=args.base_plate_height,
        opening_extension=args.opening_extension,
        stair_segments=args.stair_segments,
        fuse_maze=args.fuse_maze or args.global_fuse_maze,
        global_fuse_maze=args.global_fuse_maze,
        show_solution_path=args.show_solution_path,
        solution_width=args.solution_width,
        solution_lift=args.solution_lift,
        solution_thickness=args.solution_thickness,
    )

    for path, output_kind in ((args.step, "step"), (args.stl, "stl")):
        if path is None:
            continue
        export_crossed_solid(model, path, options, output_kind)
        print(f"wrote {path}")

    export_crossed_parts(
        model,
        options,
        maze_outputs=((args.maze_step, "step"), (args.maze_stl, "stl")),
        solution_outputs=((args.solution_step, "step"), (args.solution_stl, "stl")),
    )


class SolidOptions:
    def __init__(
        self,
        cell_size: float,
        lane_width: float,
        base_height: float,
        level_height: float,
        base_plate_height: float,
        opening_extension: float,
        stair_segments: int,
        fuse_maze: bool,
        global_fuse_maze: bool,
        show_solution_path: bool,
        solution_width: float | None,
        solution_lift: float,
        solution_thickness: float,
    ) -> None:
        self.cell_size = cell_size
        self.lane_width = lane_width
        self.base_height = base_height
        self.level_height = level_height
        self.base_plate_height = base_plate_height
        self.opening_extension = opening_extension
        self.stair_segments = stair_segments
        self.fuse_maze = fuse_maze
        self.global_fuse_maze = global_fuse_maze
        self.show_solution_path = show_solution_path
        self.solution_width = solution_width if solution_width is not None else 3.0
        self.solution_lift = solution_lift
        self.solution_thickness = solution_thickness
        self.validate()

    def validate(self) -> None:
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


def export_crossed_solid(
    model: dict[str, object],
    path: Path,
    options: SolidOptions,
    output_kind: OutputKind,
) -> None:
    from build123d import Compound

    maze_compound, solution = build_crossed_parts(
        model,
        options,
        include_solution=options.show_solution_path,
    )
    result = maze_compound
    if solution is not None:
        result = Compound([maze_compound, solution])
    export_shape(result, path, output_kind)


def export_crossed_parts(
    model: dict[str, object],
    options: SolidOptions,
    *,
    maze_outputs: tuple[tuple[Path | None, OutputKind], ...],
    solution_outputs: tuple[tuple[Path | None, OutputKind], ...],
) -> None:
    maze_paths = [(path, kind) for path, kind in maze_outputs if path is not None]
    solution_paths = [(path, kind) for path, kind in solution_outputs if path is not None]
    if not maze_paths and not solution_paths:
        return

    maze_compound, solution = build_crossed_parts(
        model,
        options,
        include_solution=bool(solution_paths),
    )
    for path, output_kind in maze_paths:
        export_shape(maze_compound, path, output_kind)
        print(f"wrote {path}")
    for path, output_kind in solution_paths:
        if solution is None:
            raise ValueError("Solution output requested, but no solution ribbon was built")
        export_shape(solution, path, output_kind)
        print(f"wrote {path}")


def export_shape(shape: object, path: Path, output_kind: OutputKind) -> None:
    from build123d import export_step, export_stl

    if output_kind == "step":
        ok = export_step(shape, str(path))
    elif output_kind == "stl":
        ok = export_stl(shape, str(path))
    else:
        raise ValueError(f"Unsupported 3D output kind: {output_kind}")
    if not ok:
        raise RuntimeError(f"Failed to export {path}")


def build_crossed_parts(
    model: dict[str, object],
    options: SolidOptions,
    *,
    include_solution: bool,
):
    from build123d import Compound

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

    maze_shapes: list[tuple[object, SpatialKey | None]] = []
    if options.base_plate_height > 0:
        maze_shapes.append(
            (
                aligned_box(
                    (0.0, 0.0, 0.0),
                    (
                        cols * options.cell_size,
                        rows * options.cell_size,
                        options.base_plate_height,
                    ),
                ),
                None,
            )
        )

    for node_id, node in sorted(nodes_by_id.items()):
        center = node_center(node, rows, options.cell_size)
        height_level = heights[node_id]
        top = options.top_z(height_level)
        if node_id in crossing_over_nodes:
            shape = centered_box(
                center,
                options.lane_width,
                options.bridge_bottom_z(height_level),
                top,
            )
        else:
            shape = centered_box(center, options.lane_width, 0.0, top)
        maze_shapes.append((shape, node_spatial_key(node)))

    for link in links:
        if not isinstance(link, dict):
            raise ValueError("Model contains a non-object link")
        left = json_node_ref(link, "from")
        right = json_node_ref(link, "to")
        if left not in nodes_by_id or right not in nodes_by_id:
            raise ValueError(f"Link references an unknown node: {left!r}, {right!r}")
        key = link_spatial_key(nodes_by_id[left], nodes_by_id[right])
        for shape in link_solids(
            nodes_by_id[left],
            nodes_by_id[right],
            heights[left],
            heights[right],
            rows,
            options,
        ):
            maze_shapes.append((shape, key))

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
        maze_shapes.append(
            (
                segment_solid(
                    start,
                    end,
                    options.lane_width,
                    options.connector_bottom_z(top),
                    top,
                ),
                node_spatial_key(node),
            )
        )

    if options.fuse_maze:
        maze_compound = fuse_spatial_shapes(
            maze_shapes,
            final_fuse=options.global_fuse_maze,
        )
    else:
        maze_compound = Compound([shape for shape, _key in maze_shapes])
    solution = None
    if include_solution:
        solution = solution_ribbon(model, nodes_by_id, heights, rows, options)
    return maze_compound, solution


def fuse_spatial_shapes(
    entries: list[tuple[object, SpatialKey | None]],
    final_fuse: bool,
):
    if not entries:
        raise ValueError("Cannot fuse an empty shape list")
    unkeyed = []
    keyed: defaultdict[SpatialKey, list[object]] = defaultdict(list)
    for shape, key in entries:
        if key is None:
            unkeyed.append(shape)
        else:
            keyed[key].append(shape)

    chunks_by_key = {key: fuse_shapes(keyed[key]) for key in sorted(keyed)}
    chunks = unkeyed + [chunks_by_key[key] for key in sorted(chunks_by_key)]
    if final_fuse:
        return fuse_shapes(chunks, fanout=8)

    from build123d import Compound

    return Compound(chunks)


def fuse_shapes(shapes: list[object], fanout: int = FUSE_FANOUT):
    if not shapes:
        raise ValueError("Cannot fuse an empty shape list")
    if fanout < 2:
        raise ValueError("Fuse fanout must be at least 2")

    current = list(shapes)
    while len(current) > 1:
        next_round = []
        for index in range(0, len(current), fanout):
            group = current[index : index + fanout]
            if len(group) == 1:
                next_round.append(group[0])
            else:
                next_round.append(clean_fuse_result(group[0].fuse(*group[1:])))
        current = next_round
    return current[0]


def clean_fuse_result(shape: object):
    from build123d import Compound

    if not hasattr(shape, "clean"):
        shape = Compound(list(shape))
    shape = shape.clean()
    if not hasattr(shape, "fix"):
        shape = Compound(list(shape))
    shape = shape.fix()
    if not hasattr(shape, "fuse"):
        shape = Compound(list(shape))
    return shape


def model_heights(model: dict[str, object]) -> dict[str, int]:
    height_plan = model.get("height_plan")
    if not isinstance(height_plan, dict):
        raise ValueError("Model is missing height_plan; regenerate it with generate_crossed_maze.py")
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
    options: SolidOptions,
    *,
    include_solution: bool,
) -> None:
    height_plan = model.get("height_plan")
    if not isinstance(height_plan, dict):
        raise ValueError("Model is missing height_plan; regenerate it with generate_crossed_maze.py")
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


def link_solids(
    left_node: dict[str, object],
    right_node: dict[str, object],
    left_height: int,
    right_height: int,
    rows: int,
    options: SolidOptions,
):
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
            segment_solid(
                start,
                end,
                options.lane_width,
                options.connector_bottom_z(top),
                top,
            )
        ]

    solids = []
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
        solids.append(
            sloped_bottom_segment_solid(
                interpolate(start, end, start_fraction),
                interpolate(start, end, end_fraction),
                options.lane_width,
                bottom_start,
                bottom_end,
                top,
            )
        )
    return solids


def solution_ribbon(
    model: dict[str, object],
    nodes_by_id: dict[str, dict[str, object]],
    heights: dict[str, int],
    rows: int,
    options: SolidOptions,
):
    path = solve_model_path(model, nodes_by_id)
    parts = []
    for node_id in path:
        parts.append(
            node_ribbon_patch(
                nodes_by_id[node_id],
                heights[node_id],
                rows,
                options,
            )
        )
    for left, right in zip(path, path[1:]):
        parts.append(
            ribbon_face_between(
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
        parts.append(
            opening_ribbon_face(
                nodes_by_id[node_id],
                heights[node_id],
                side,
                rows,
                options,
            )
        )
    if not parts:
        raise ValueError("Solution path produced no ribbon parts")
    return fuse_shapes(parts)


def node_ribbon_patch(
    node: dict[str, object],
    height: int,
    rows: int,
    options: SolidOptions,
):
    center = node_center(node, rows, options.cell_size)
    z = options.top_z(height) + options.solution_lift
    return ribbon_box(
        center,
        options.solution_width,
        z,
        options.solution_thickness,
    )


def ribbon_face_between(
    left_node: dict[str, object],
    right_node: dict[str, object],
    left_height: int,
    right_height: int,
    rows: int,
    options: SolidOptions,
):
    left_center = node_center(left_node, rows, options.cell_size)
    right_center = node_center(right_node, rows, options.cell_size)
    start, end = connector_endpoints(left_center, right_center, options.solution_width)
    return ribbon_face(
        start,
        options.top_z(left_height) + options.solution_lift,
        end,
        options.top_z(right_height) + options.solution_lift,
        options.solution_width,
        options.solution_thickness,
    )


def opening_ribbon_face(
    node: dict[str, object],
    height: int,
    side: Side,
    rows: int,
    options: SolidOptions,
):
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
    return ribbon_face(start, z, end, z, options.solution_width, options.solution_thickness)


def ribbon_box(
    center: Point2D,
    width: float,
    top: float,
    thickness: float,
):
    center_x, center_y = center
    bottom = top - thickness
    if thickness == 0:
        return ribbon_face(
            (center_x - width / 2, center_y),
            top,
            (center_x + width / 2, center_y),
            top,
            width,
            0.0,
        )
    return rect_solid(
        center_x - width / 2,
        center_y - width / 2,
        center_x + width / 2,
        center_y + width / 2,
        bottom,
        top,
    )


def ribbon_face(
    start: Point2D,
    start_z: float,
    end: Point2D,
    end_z: float,
    width: float,
    thickness: float,
):
    from build123d import Face, Wire, extrude

    start_x, start_y = start
    end_x, end_y = end
    half_width = width / 2
    if abs(start_y - end_y) < 1e-9:
        points = [
            (start_x, start_y - half_width, start_z),
            (end_x, end_y - half_width, end_z),
            (end_x, end_y + half_width, end_z),
            (start_x, start_y + half_width, start_z),
        ]
    elif abs(start_x - end_x) < 1e-9:
        points = [
            (start_x - half_width, start_y, start_z),
            (end_x - half_width, end_y, end_z),
            (end_x + half_width, end_y, end_z),
            (start_x + half_width, start_y, start_z),
        ]
    else:
        raise ValueError(f"Expected axis-aligned solution segment: {(start, end)}")
    face = Face(Wire.make_polygon(points, close=True))
    if width <= 0:
        raise ValueError("Solution ribbon width must be positive")
    if thickness == 0:
        return face
    return extrude(face, amount=thickness, dir=(0, 0, -1))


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


def centered_box(center: Point2D, width: float, bottom: float, top: float):
    center_x, center_y = center
    return rect_solid(
        center_x - width / 2,
        center_y - width / 2,
        center_x + width / 2,
        center_y + width / 2,
        bottom,
        top,
    )


def segment_solid(
    start: Point2D,
    end: Point2D,
    width: float,
    bottom: float,
    top: float,
):
    start_x, start_y = start
    end_x, end_y = end
    if abs(start_y - end_y) < 1e-9:
        return rect_solid(
            min(start_x, end_x),
            start_y - width / 2,
            max(start_x, end_x),
            start_y + width / 2,
            bottom,
            top,
        )
    if abs(start_x - end_x) < 1e-9:
        return rect_solid(
            start_x - width / 2,
            min(start_y, end_y),
            start_x + width / 2,
            max(start_y, end_y),
            bottom,
            top,
        )
    raise ValueError(f"Expected axis-aligned connector: {(start, end)}")


def sloped_bottom_segment_solid(
    start: Point2D,
    end: Point2D,
    width: float,
    bottom_start: float,
    bottom_end: float,
    top: float,
):
    from build123d import Solid, Wire

    start_x, start_y = start
    end_x, end_y = end
    half_width = width / 2
    if bottom_start >= top or bottom_end >= top:
        raise ValueError(
            "Invalid sloped stair underside: "
            f"bottom_start={bottom_start:g}, bottom_end={bottom_end:g}, top={top:g}"
        )

    if abs(start_y - end_y) < 1e-9:
        start_wire = Wire.make_polygon(
            [
                (start_x, start_y - half_width, bottom_start),
                (start_x, start_y + half_width, bottom_start),
                (start_x, start_y + half_width, top),
                (start_x, start_y - half_width, top),
            ],
            close=True,
        )
        end_wire = Wire.make_polygon(
            [
                (end_x, end_y - half_width, bottom_end),
                (end_x, end_y + half_width, bottom_end),
                (end_x, end_y + half_width, top),
                (end_x, end_y - half_width, top),
            ],
            close=True,
        )
    elif abs(start_x - end_x) < 1e-9:
        start_wire = Wire.make_polygon(
            [
                (start_x - half_width, start_y, bottom_start),
                (start_x + half_width, start_y, bottom_start),
                (start_x + half_width, start_y, top),
                (start_x - half_width, start_y, top),
            ],
            close=True,
        )
        end_wire = Wire.make_polygon(
            [
                (end_x - half_width, end_y, bottom_end),
                (end_x + half_width, end_y, bottom_end),
                (end_x + half_width, end_y, top),
                (end_x - half_width, end_y, top),
            ],
            close=True,
        )
    else:
        raise ValueError(f"Expected axis-aligned stair segment: {(start, end)}")

    return Solid.make_loft([start_wire, end_wire], ruled=True)


def rect_solid(
    min_x: float,
    min_y: float,
    max_x: float,
    max_y: float,
    bottom: float,
    top: float,
):
    if top <= bottom:
        raise ValueError(f"Invalid vertical interval: bottom={bottom:g}, top={top:g}")
    return aligned_box((min_x, min_y, bottom), (max_x - min_x, max_y - min_y, top - bottom))


def aligned_box(origin: Point3D, size: Size3D):
    from build123d import Align, Box, Location

    return Location(origin) * Box(*size, align=(Align.MIN, Align.MIN, Align.MIN))


if __name__ == "__main__":
    main()
