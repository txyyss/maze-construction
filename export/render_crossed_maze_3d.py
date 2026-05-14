#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path
from typing import Literal

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.crossed_maze import read_model
from export.crossed_3d_plan import (
    BoxPrimitive,
    Crossed3DOptions,
    Crossed3DPlan,
    RibbonBoxPrimitive,
    RibbonSegmentPrimitive,
    SlopedSegmentPrimitive,
    SpatialKey,
    build_crossed_3d_plan,
)


Point2D = tuple[float, float]
Point3D = tuple[float, float, float]
Size3D = tuple[float, float, float]
OutputKind = Literal["step", "stl"]
FUSE_FANOUT = 16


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
        default=4.0,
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
        default=3.0,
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
    options = Crossed3DOptions(
        cell_size=args.solid_cell_size,
        lane_width=args.lane_width,
        base_height=args.base_height,
        level_height=args.level_height,
        base_plate_height=args.base_plate_height,
        opening_extension=args.opening_extension,
        stair_segments=args.stair_segments,
        solution_width=args.solution_width,
        solution_lift=args.solution_lift,
        solution_thickness=args.solution_thickness,
    )
    fuse_maze = args.fuse_maze or args.global_fuse_maze

    for path, output_kind in ((args.step, "step"), (args.stl, "stl")):
        if path is None:
            continue
        export_crossed_solid(
            model,
            path,
            options,
            output_kind,
            include_solution=args.show_solution_path,
            fuse_maze=fuse_maze,
            global_fuse_maze=args.global_fuse_maze,
        )
        print(f"wrote {path}")

    export_crossed_parts(
        model,
        options,
        maze_outputs=((args.maze_step, "step"), (args.maze_stl, "stl")),
        solution_outputs=((args.solution_step, "step"), (args.solution_stl, "stl")),
        fuse_maze=fuse_maze,
        global_fuse_maze=args.global_fuse_maze,
    )


def export_crossed_solid(
    model: dict[str, object],
    path: Path,
    options: Crossed3DOptions,
    output_kind: OutputKind,
    *,
    include_solution: bool,
    fuse_maze: bool,
    global_fuse_maze: bool,
) -> None:
    from build123d import Compound

    maze_compound, solution = build_crossed_parts(
        model,
        options,
        include_solution=include_solution,
        fuse_maze=fuse_maze,
        global_fuse_maze=global_fuse_maze,
    )
    result = maze_compound
    if solution is not None:
        result = Compound([maze_compound, solution])
    export_shape(result, path, output_kind)


def export_crossed_parts(
    model: dict[str, object],
    options: Crossed3DOptions,
    *,
    maze_outputs: tuple[tuple[Path | None, OutputKind], ...],
    solution_outputs: tuple[tuple[Path | None, OutputKind], ...],
    fuse_maze: bool,
    global_fuse_maze: bool,
) -> None:
    maze_paths = [(path, kind) for path, kind in maze_outputs if path is not None]
    solution_paths = [(path, kind) for path, kind in solution_outputs if path is not None]
    if not maze_paths and not solution_paths:
        return

    maze_compound, solution = build_crossed_parts(
        model,
        options,
        include_solution=bool(solution_paths),
        fuse_maze=fuse_maze,
        global_fuse_maze=global_fuse_maze,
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
    options: Crossed3DOptions,
    *,
    include_solution: bool,
    fuse_maze: bool,
    global_fuse_maze: bool,
):
    from build123d import Compound

    plan = build_crossed_3d_plan(model, options, include_solution=include_solution)
    maze_shapes = maze_shapes_from_plan(plan)
    if fuse_maze:
        maze_compound = fuse_spatial_shapes(
            maze_shapes,
            final_fuse=global_fuse_maze,
        )
    else:
        maze_compound = Compound([shape for shape, _key in maze_shapes])
    solution = None
    if plan.solution_primitives:
        solution = solution_ribbon_from_plan(plan)
    return maze_compound, solution


def maze_shapes_from_plan(plan: Crossed3DPlan) -> list[tuple[object, SpatialKey | None]]:
    return [
        (maze_shape_from_primitive(primitive), primitive.spatial_key)
        for primitive in plan.maze_primitives
    ]


def maze_shape_from_primitive(primitive):
    if isinstance(primitive, BoxPrimitive):
        return rect_solid(
            primitive.min_x,
            primitive.min_y,
            primitive.max_x,
            primitive.max_y,
            primitive.bottom,
            primitive.top,
        )
    if isinstance(primitive, SlopedSegmentPrimitive):
        return sloped_bottom_segment_solid(
            primitive.start,
            primitive.end,
            primitive.width,
            primitive.bottom_start,
            primitive.bottom_end,
            primitive.top,
        )
    raise TypeError(f"Unsupported maze primitive: {primitive!r}")


def solution_ribbon_from_plan(plan: Crossed3DPlan):
    parts = [solution_shape_from_primitive(primitive) for primitive in plan.solution_primitives]
    if not parts:
        raise ValueError("Solution path produced no ribbon parts")
    return fuse_shapes(parts)


def solution_shape_from_primitive(primitive):
    if isinstance(primitive, RibbonBoxPrimitive):
        return ribbon_box(
            primitive.center,
            primitive.width,
            primitive.top,
            primitive.thickness,
        )
    if isinstance(primitive, RibbonSegmentPrimitive):
        return ribbon_face(
            primitive.start,
            primitive.start_z,
            primitive.end,
            primitive.end_z,
            primitive.width,
            primitive.thickness,
        )
    raise TypeError(f"Unsupported solution primitive: {primitive!r}")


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
