#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Iterable

from shapely.geometry import (
    GeometryCollection,
    LineString,
    MultiLineString,
    MultiPolygon,
    Polygon,
)
from shapely.ops import unary_union
from shapely.strtree import STRtree

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

Point2D = tuple[float, float]
Point3D = tuple[float, float, float]

EPSILON = 1e-9
GEOMETRY_KEY_SCALE = 1_000_000


@dataclass(frozen=True)
class Face3D:
    points: tuple[Point3D, ...]
    normal: Point3D
    material: str
    role: str
    holes: tuple[tuple[Point3D, ...], ...] = ()


@dataclass(frozen=True)
class ProjectedFace:
    geometry: object
    normal: Point3D
    material: str
    role: str
    depth: float
    depth_min: float
    depth_max: float
    depth_a: float
    depth_b: float
    depth_c: float


@dataclass(frozen=True)
class ProjectedEdge:
    geometry: object
    material: str


@dataclass(frozen=True)
class Camera:
    view_dir: Point3D
    screen_x: Point3D
    screen_y_up: Point3D


@dataclass(frozen=True)
class RenderConfig:
    include_solution: bool
    include_base_plate: bool
    z_scale: float
    azimuth: float
    elevation: float


@dataclass(frozen=True)
class SvgConfig:
    scale: float
    margin: float
    edge_width: float
    background_color: str


@dataclass(frozen=True)
class ProjectedScene:
    camera: Camera
    visible_faces: list[ProjectedFace]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Render a crossed maze 3D plan as an orthographic NPR SVG. "
            "The renderer reads backend-independent 3D plan JSON, computes "
            "screen-space visibility, and writes vector output."
        )
    )
    parser.add_argument("plan_file", type=Path, help="Input crossed 3D plan JSON file")
    parser.add_argument("--svg", type=Path, required=True, help="Write SVG output")
    parser.add_argument(
        "--azimuth",
        type=float,
        default=-60.0,
        help="View azimuth in degrees around the vertical axis (default: -60)",
    )
    parser.add_argument(
        "--elevation",
        type=float,
        default=35.0,
        help="View elevation in degrees above the horizontal plane (default: 35)",
    )
    parser.add_argument(
        "--scale",
        type=float,
        default=5.0,
        help="SVG scale factor applied after projection (default: 5)",
    )
    parser.add_argument(
        "--z-scale",
        type=float,
        default=1.0,
        help="Visual vertical exaggeration before projection (default: 1)",
    )
    parser.add_argument(
        "--margin",
        type=float,
        default=24.0,
        help="Blank margin around the projected drawing (default: 24)",
    )
    parser.add_argument(
        "--edge-width",
        type=float,
        default=0.6,
        help="Visible edge stroke width in SVG units, or 0 to disable (default: 0.6)",
    )
    parser.add_argument(
        "--background-color",
        default="white",
        help="SVG background color (default: white)",
    )
    parser.add_argument(
        "--hide-base-plate",
        action="store_true",
        help="Do not draw the rectangular base plate",
    )
    solution_group = parser.add_mutually_exclusive_group()
    solution_group.add_argument(
        "--show-solution-path",
        action="store_true",
        default=True,
        help="Draw the solution as a top-surface ribbon (default)",
    )
    solution_group.add_argument(
        "--hide-solution-path",
        action="store_false",
        dest="show_solution_path",
        help="Do not draw the solution path",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    render_config = RenderConfig(
        include_solution=args.show_solution_path,
        include_base_plate=not args.hide_base_plate,
        z_scale=args.z_scale,
        azimuth=args.azimuth,
        elevation=args.elevation,
    )
    svg_config = SvgConfig(
        scale=args.scale,
        margin=args.margin,
        edge_width=args.edge_width,
        background_color=args.background_color,
    )
    validate_configs(render_config, svg_config)

    plan = json.loads(args.plan_file.read_text())
    scene = build_projected_scene(plan, render_config)
    visible_edges = (
        render_ocp_visible_edges(
            args.plan_file,
            scene.camera,
            include_solution=render_config.include_solution,
        )
        if svg_config.edge_width > 0
        else []
    )

    write_svg(scene.visible_faces, visible_edges, args.svg, svg_config)
    print(f"wrote {args.svg}")


def validate_configs(render_config: RenderConfig, svg_config: SvgConfig) -> None:
    if svg_config.scale <= 0:
        raise SystemExit("--scale must be positive")
    if svg_config.edge_width < 0:
        raise SystemExit("--edge-width must not be negative")
    if render_config.z_scale <= 0:
        raise SystemExit("--z-scale must be positive")


def build_projected_scene(plan: dict[str, object], config: RenderConfig) -> ProjectedScene:
    raw_faces = plan_faces(
        plan,
        include_solution=config.include_solution,
        include_base_plate=config.include_base_plate,
        z_scale=config.z_scale,
    )
    visible_3d_faces = cull_internal_faces(raw_faces)
    scene_faces = fuse_coplanar_faces(visible_3d_faces)
    camera = camera_from_angles(config.azimuth, config.elevation)
    projected_faces = project_faces(scene_faces, camera)
    visible_faces = clip_occluded_faces(projected_faces)
    return ProjectedScene(camera, visible_faces)


def plan_faces(
    plan: dict[str, object],
    *,
    include_solution: bool,
    include_base_plate: bool,
    z_scale: float,
) -> list[Face3D]:
    faces: list[Face3D] = []
    for primitive in plan.get("maze_primitives", []):
        if not isinstance(primitive, dict):
            continue
        if primitive.get("kind") == "base_plate" and not include_base_plate:
            continue
        faces.extend(maze_primitive_faces(primitive, z_scale=z_scale))
    if include_solution:
        for primitive in plan.get("solution_primitives", []):
            if isinstance(primitive, dict):
                faces.extend(solution_primitive_faces(primitive, z_scale=z_scale))
    return faces


def maze_primitive_faces(primitive: dict[str, object], *, z_scale: float) -> list[Face3D]:
    primitive_type = primitive.get("type")
    if primitive_type == "box":
        material = "base_plate" if primitive.get("kind") == "base_plate" else "maze"
        return box_faces(
            float(primitive["min_x"]),
            float(primitive["min_y"]),
            float(primitive["max_x"]),
            float(primitive["max_y"]),
            float(primitive["bottom"]) * z_scale,
            float(primitive["top"]) * z_scale,
            material,
        )
    if primitive_type == "sloped_segment":
        return segment_prism_faces(
            point2(primitive["start"]),
            point2(primitive["end"]),
            float(primitive["width"]),
            float(primitive["bottom_start"]) * z_scale,
            float(primitive["bottom_end"]) * z_scale,
            float(primitive["top"]) * z_scale,
            float(primitive["top"]) * z_scale,
            "maze",
            "stair",
        )
    return []


def solution_primitive_faces(primitive: dict[str, object], *, z_scale: float) -> list[Face3D]:
    primitive_type = primitive.get("type")
    if primitive_type == "ribbon_box":
        top = float(primitive["top"]) * z_scale
        thickness = float(primitive.get("thickness", 0.0)) * z_scale
        center = point2(primitive["center"])
        half = float(primitive["width"]) / 2
        if thickness > EPSILON:
            return box_faces(
                center[0] - half,
                center[1] - half,
                center[0] + half,
                center[1] + half,
                top - thickness,
                top,
                "solution",
            )
        return [
            upward_face(
                (
                    (center[0] - half, center[1] - half, top),
                    (center[0] + half, center[1] - half, top),
                    (center[0] + half, center[1] + half, top),
                    (center[0] - half, center[1] + half, top),
                ),
                "solution",
                "solution_top",
            )
        ]
    if primitive_type == "ribbon_segment":
        start = point2(primitive["start"])
        end = point2(primitive["end"])
        width = float(primitive["width"])
        start_z = float(primitive["start_z"]) * z_scale
        end_z = float(primitive["end_z"]) * z_scale
        thickness = float(primitive.get("thickness", 0.0)) * z_scale
        if thickness > EPSILON:
            return segment_prism_faces(
                start,
                end,
                width,
                start_z - thickness,
                end_z - thickness,
                start_z,
                end_z,
                "solution",
                "solution",
            )
        offset = segment_offset(start, end, width)
        return [
            upward_face(
                (
                    (start[0] + offset[0], start[1] + offset[1], start_z),
                    (end[0] + offset[0], end[1] + offset[1], end_z),
                    (end[0] - offset[0], end[1] - offset[1], end_z),
                    (start[0] - offset[0], start[1] - offset[1], start_z),
                ),
                "solution",
                "solution_top",
            )
        ]
    return []


def box_faces(
    min_x: float,
    min_y: float,
    max_x: float,
    max_y: float,
    bottom: float,
    top: float,
    material: str,
) -> list[Face3D]:
    if top <= bottom + EPSILON:
        return []
    p000 = (min_x, min_y, bottom)
    p100 = (max_x, min_y, bottom)
    p110 = (max_x, max_y, bottom)
    p010 = (min_x, max_y, bottom)
    p001 = (min_x, min_y, top)
    p101 = (max_x, min_y, top)
    p111 = (max_x, max_y, top)
    p011 = (min_x, max_y, top)
    return oriented_faces(
        [
            ((p001, p101, p111, p011), "box_top"),
            ((p000, p010, p110, p100), "box_bottom"),
            ((p000, p001, p011, p010), "box_side"),
            ((p100, p110, p111, p101), "box_side"),
            ((p000, p100, p101, p001), "box_side"),
            ((p010, p011, p111, p110), "box_side"),
        ],
        average_point([p000, p100, p110, p010, p001, p101, p111, p011]),
        material,
    )


def segment_prism_faces(
    start: Point2D,
    end: Point2D,
    width: float,
    bottom_start: float,
    bottom_end: float,
    top_start: float,
    top_end: float,
    material: str,
    role_prefix: str,
) -> list[Face3D]:
    if width <= 0:
        return []
    offset = segment_offset(start, end, width)
    a_top = (start[0] + offset[0], start[1] + offset[1], top_start)
    b_top = (end[0] + offset[0], end[1] + offset[1], top_end)
    c_top = (end[0] - offset[0], end[1] - offset[1], top_end)
    d_top = (start[0] - offset[0], start[1] - offset[1], top_start)
    a_bottom = (start[0] + offset[0], start[1] + offset[1], bottom_start)
    b_bottom = (end[0] + offset[0], end[1] + offset[1], bottom_end)
    c_bottom = (end[0] - offset[0], end[1] - offset[1], bottom_end)
    d_bottom = (start[0] - offset[0], start[1] - offset[1], bottom_start)
    vertices = [a_top, b_top, c_top, d_top, a_bottom, b_bottom, c_bottom, d_bottom]
    return oriented_faces(
        [
            ((a_top, b_top, c_top, d_top), f"{role_prefix}_top"),
            ((a_bottom, d_bottom, c_bottom, b_bottom), f"{role_prefix}_bottom"),
            ((a_top, a_bottom, b_bottom, b_top), f"{role_prefix}_side"),
            ((d_top, c_top, c_bottom, d_bottom), f"{role_prefix}_side"),
            ((a_top, d_top, d_bottom, a_bottom), f"{role_prefix}_side"),
            ((b_top, b_bottom, c_bottom, c_top), f"{role_prefix}_side"),
        ],
        average_point(vertices),
        material,
    )


def oriented_faces(
    polygons: Iterable[tuple[tuple[Point3D, ...], str]],
    solid_center: Point3D,
    material: str,
) -> list[Face3D]:
    faces: list[Face3D] = []
    for polygon, role in polygons:
        normal = polygon_normal(polygon)
        if vector_length(normal) <= EPSILON:
            continue
        face_center = average_point(polygon)
        if dot(normal, sub(face_center, solid_center)) < 0:
            polygon = tuple(reversed(polygon))
            normal = scale(normal, -1)
        faces.append(Face3D(polygon, normalize(normal), material, role))
    return faces


def upward_face(points: tuple[Point3D, ...], material: str, role: str) -> Face3D:
    normal = polygon_normal(points)
    if normal[2] < 0:
        points = tuple(reversed(points))
        normal = scale(normal, -1)
    return Face3D(points, normalize(normal), material, role)


def cull_internal_faces(faces: list[Face3D]) -> list[Face3D]:
    groups: dict[tuple[str, tuple[int, int, int], int], list[Face3D]] = {}
    for face in faces:
        groups.setdefault(canonical_plane_key(face), []).append(face)

    visible: list[Face3D] = []
    for group in groups.values():
        visible.extend(cull_internal_face_group(group))
    return visible


def cull_internal_face_group(faces: list[Face3D]) -> list[Face3D]:
    if len(faces) < 2:
        return faces

    canonical_normal = canonical_group_normal(faces[0])
    basis_u, basis_v = plane_basis(canonical_normal)
    positive_polygons = []
    negative_polygons = []
    face_polygons: list[tuple[Face3D, Polygon]] = []

    for face in faces:
        polygon = face_plane_polygon(face, basis_u, basis_v)
        if polygon.is_empty or polygon.area <= EPSILON:
            continue
        face_polygons.append((face, polygon))
        if dot(face.normal, canonical_normal) > 0:
            positive_polygons.append(polygon)
        else:
            negative_polygons.append(polygon)

    if not positive_polygons or not negative_polygons:
        return faces

    internal_area = unary_union(positive_polygons).intersection(unary_union(negative_polygons))
    if internal_area.is_empty or internal_area.area <= EPSILON:
        return faces

    visible: list[Face3D] = []
    for face, polygon in face_polygons:
        remaining = polygon.difference(internal_area)
        if remaining.is_empty:
            continue
        origin_distance = dot(face.normal, face.points[0])
        for piece in iter_polygons(remaining):
            if piece.area > EPSILON:
                visible.append(
                    face_from_polygon(
                        piece,
                        face.normal,
                        basis_u,
                        basis_v,
                        origin_distance,
                        face.material,
                        face.role,
                    )
                )
    return visible


def face_plane_polygon(face: Face3D, basis_u: Point3D, basis_v: Point3D) -> Polygon:
    polygon = Polygon(
        [plane_point(point, basis_u, basis_v) for point in face.points],
        [
            [plane_point(point, basis_u, basis_v) for point in hole]
            for hole in face.holes
        ],
    )
    return clean_polygon(polygon)


def canonical_group_normal(face: Face3D) -> Point3D:
    normal_key = quantized_point(face.normal)
    canonical_key = canonical_normal_key(normal_key)
    return face.normal if normal_key == canonical_key else scale(face.normal, -1)


def canonical_plane_key(face: Face3D) -> tuple[str, tuple[int, int, int], int]:
    normal_key = quantized_point(face.normal)
    distance_key = quantized_number(dot(face.normal, face.points[0]))
    canonical_key = canonical_normal_key(normal_key)
    if normal_key != canonical_key:
        distance_key = -distance_key
    return face.material, canonical_key, distance_key


def canonical_normal_key(normal_key: tuple[int, int, int]) -> tuple[int, int, int]:
    opposite = tuple(-value for value in normal_key)
    return max(normal_key, opposite)


def fuse_coplanar_faces(faces: list[Face3D]) -> list[Face3D]:
    groups: dict[tuple[str, str, tuple[int, int, int], int], list[Face3D]] = {}
    for face in faces:
        groups.setdefault(coplanar_group_key(face), []).append(face)

    fused: list[Face3D] = []
    for group in groups.values():
        if len(group) == 1:
            fused.extend(group)
            continue
        fused.extend(fuse_face_group(group))
    return fused


def fuse_face_group(faces: list[Face3D]) -> list[Face3D]:
    normal = faces[0].normal
    material = faces[0].material
    role = faces[0].role if all(face.role == faces[0].role for face in faces) else "mixed"
    origin_distance = dot(normal, faces[0].points[0])
    basis_u, basis_v = plane_basis(normal)
    polygons = []
    for face in faces:
        polygon = Polygon([plane_point(point, basis_u, basis_v) for point in face.points])
        if polygon.is_empty or polygon.area <= EPSILON:
            continue
        polygon = clean_polygon(polygon)
        if not polygon.is_empty:
            polygons.append(polygon)
    if not polygons:
        return []

    unioned = unary_union(polygons)
    return [
        face_from_polygon(polygon, normal, basis_u, basis_v, origin_distance, material, role)
        for polygon in iter_polygons(unioned)
        if polygon.area > EPSILON
    ]


def face_from_polygon(
    polygon: Polygon,
    normal: Point3D,
    basis_u: Point3D,
    basis_v: Point3D,
    origin_distance: float,
    material: str,
    role: str,
) -> Face3D:
    exterior = tuple(
        point_from_plane(coord[0], coord[1], normal, basis_u, basis_v, origin_distance)
        for coord in list(polygon.exterior.coords)[:-1]
    )
    holes = tuple(
        tuple(
            point_from_plane(coord[0], coord[1], normal, basis_u, basis_v, origin_distance)
            for coord in list(interior.coords)[:-1]
        )
        for interior in polygon.interiors
    )
    return Face3D(exterior, normal, material, role, holes)


def project_faces(faces: list[Face3D], camera: Camera) -> list[ProjectedFace]:
    projected: list[ProjectedFace] = []
    for face in faces:
        if dot(face.normal, camera.view_dir) <= EPSILON:
            continue
        rings = face_rings(face)
        screen_rings = tuple(
            tuple(project_point(point, camera) for point in ring)
            for ring in rings
        )
        geometry = polygon_from_rings(screen_rings)
        if geometry is None:
            continue
        depths = [dot(point, camera.view_dir) for ring in rings for point in ring]
        depth_a, depth_b, depth_c = depth_coefficients(face, camera)
        projected.append(
            ProjectedFace(
                geometry,
                face.normal,
                face.material,
                face.role,
                sum(depths) / len(depths),
                min(depths),
                max(depths),
                depth_a,
                depth_b,
                depth_c,
            )
        )
    return projected


def polygon_from_rings(rings: tuple[tuple[Point2D, ...], ...]) -> object | None:
    if not rings or len(rings[0]) < 3:
        return None
    polygon = Polygon(rings[0], rings[1:])
    if polygon.is_empty or polygon.area <= EPSILON:
        return None
    polygon = clean_polygon(polygon)
    if polygon.is_empty or polygon.area <= EPSILON:
        return None
    return polygon


def depth_coefficients(face: Face3D, camera: Camera) -> tuple[float, float, float]:
    plane_distance = dot(face.normal, face.points[0])
    normal_x = dot(face.normal, camera.screen_x)
    normal_y = dot(face.normal, camera.screen_y_up)
    normal_depth = dot(face.normal, camera.view_dir)
    if abs(normal_depth) <= EPSILON:
        raise ValueError(f"Visible face is too close to edge-on: {face!r}")
    return (
        -normal_x / normal_depth,
        normal_y / normal_depth,
        plane_distance / normal_depth,
    )


def clip_occluded_faces(faces: list[ProjectedFace]) -> list[ProjectedFace]:
    if not faces:
        return []
    tree = STRtree([face.geometry for face in faces])
    clipped: list[ProjectedFace] = []
    for index, face in enumerate(faces):
        occluders = []
        for candidate_index in tree.query(face.geometry):
            other_index = int(candidate_index)
            if other_index == index:
                continue
            other = faces[other_index]
            if other.depth_max <= face.depth_min + EPSILON:
                continue
            intersection = face.geometry.intersection(other.geometry)
            if intersection.is_empty or intersection.area <= EPSILON:
                continue
            occluded = front_halfplane_intersection(intersection, other, face)
            if not occluded.is_empty and occluded.area > EPSILON:
                occluders.append(occluded)
        visible_geometry = (
            face.geometry.difference(unary_union(occluders))
            if occluders
            else face.geometry
        )
        if visible_geometry.is_empty or visible_geometry.area <= EPSILON:
            continue
        clipped.append(replace(face, geometry=visible_geometry))

    clipped.sort(key=lambda face: (material_order(face.material), face.depth))
    return clipped


def front_halfplane_intersection(
    geometry: object,
    front: ProjectedFace,
    back: ProjectedFace,
) -> object:
    halfplane = depth_halfplane_polygon(
        front.depth_a - back.depth_a,
        front.depth_b - back.depth_b,
        front.depth_c - back.depth_c - EPSILON,
        geometry.bounds,
    )
    if halfplane.is_empty:
        return GeometryCollection()
    return geometry.intersection(halfplane)


def depth_halfplane_polygon(
    a: float,
    b: float,
    c: float,
    bounds: tuple[float, float, float, float],
) -> Polygon | GeometryCollection:
    min_x, min_y, max_x, max_y = bounds
    span = max(max_x - min_x, max_y - min_y, 1.0)
    pad = span * 4.0
    rectangle = [
        (min_x - pad, min_y - pad),
        (max_x + pad, min_y - pad),
        (max_x + pad, max_y + pad),
        (min_x - pad, max_y + pad),
    ]
    clipped = clip_ring_to_halfplane(rectangle, a, b, c)
    if len(clipped) < 3:
        return GeometryCollection()
    polygon = Polygon(clipped)
    return clean_polygon(polygon)


def clean_polygon(polygon: Polygon) -> Polygon:
    return polygon.buffer(0) if not polygon.is_valid else polygon


def clip_ring_to_halfplane(ring: list[Point2D], a: float, b: float, c: float) -> list[Point2D]:
    if abs(a) <= EPSILON and abs(b) <= EPSILON:
        return ring if c > 0 else []

    def signed(point: Point2D) -> float:
        return a * point[0] + b * point[1] + c

    output: list[Point2D] = []
    previous = ring[-1]
    previous_value = signed(previous)
    previous_inside = previous_value >= 0
    for current in ring:
        current_value = signed(current)
        current_inside = current_value >= 0
        if current_inside != previous_inside:
            denominator = previous_value - current_value
            if abs(denominator) > EPSILON:
                t = previous_value / denominator
                output.append(
                    (
                        previous[0] + (current[0] - previous[0]) * t,
                        previous[1] + (current[1] - previous[1]) * t,
                    )
                )
        if current_inside:
            output.append(current)
        previous = current
        previous_value = current_value
        previous_inside = current_inside
    return output


def render_ocp_visible_edges(
    plan_file: Path,
    camera: Camera,
    *,
    include_solution: bool,
) -> list[ProjectedEdge]:
    from export.build_crossed_3d_plan import read_crossed_3d_plan
    from export.export_crossed_3d_solid import build_crossed_parts
    from OCP.HLRBRep import HLRBRep_Algo

    plan = read_crossed_3d_plan(plan_file)
    maze_shape, solution_shape = build_crossed_parts(
        plan,
        include_solution=include_solution,
        fuse_maze=True,
        global_fuse_maze=True,
    )

    algo = HLRBRep_Algo()
    materials = []
    add_hlr_shape(algo, maze_shape, materials, "maze")
    if include_solution and solution_shape is not None:
        add_hlr_shape(algo, solution_shape, materials, "solution")
    algo.Projector(make_hlr_projector(camera))
    algo.Update()
    algo.Hide()
    return visible_edges_from_hlr(algo, materials)


def make_hlr_projector(camera: Camera):
    from OCP.HLRAlgo import HLRAlgo_Projector
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

    return HLRAlgo_Projector(
        gp_Ax2(
            gp_Pnt(0.0, 0.0, 0.0),
            gp_Dir(*camera.view_dir),
            gp_Dir(*camera.screen_x),
        )
    )


def add_hlr_shape(algo: object, shape: object, materials: list[str], material: str) -> None:
    algo.Add(unify_same_domain(wrapped_shape(shape)))
    materials.append(material)


def visible_edges_from_hlr(algo: object, materials: list[str]) -> list[ProjectedEdge]:
    from OCP.HLRBRep import HLRBRep_HLRToShape

    edges: list[ProjectedEdge] = []
    for index, material in enumerate(materials, start=1):
        algo.Select(index)
        visible_shape = HLRBRep_HLRToShape(algo).VCompound()
        geometry = ocp_edges_to_geometry(visible_shape)
        if geometry is not None and not geometry.is_empty:
            edges.append(ProjectedEdge(geometry, material))
    return edges


def wrapped_shape(shape: object):
    return shape.wrapped if hasattr(shape, "wrapped") else shape


def unify_same_domain(shape: object):
    from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain

    unify = ShapeUpgrade_UnifySameDomain(shape, True, True, True)
    unify.Build()
    return unify.Shape()


def ocp_edges_to_geometry(shape: object) -> object | None:
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    lines = []
    explorer = TopExp_Explorer(shape, TopAbs_EDGE)
    while explorer.More():
        edge = TopoDS.Edge_s(explorer.Current())
        line = ocp_edge_to_line(edge)
        if line is not None and line.length > EPSILON:
            lines.append(line)
        explorer.Next()
    if not lines:
        return None
    return unary_union(lines)


def ocp_edge_to_line(edge: object) -> LineString | None:
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GeomAbs import GeomAbs_CurveType

    curve = BRepAdaptor_Curve(edge)
    first = curve.FirstParameter()
    last = curve.LastParameter()
    if last <= first:
        return None

    sample_count = 2 if curve.GetType() == GeomAbs_CurveType.GeomAbs_Line else 24
    points = []
    for index in range(sample_count):
        t = first + (last - first) * index / (sample_count - 1)
        point = curve.Value(t)
        points.append((point.X(), -point.Y()))
    return LineString(points)


def write_svg(
    faces: list[ProjectedFace],
    edges: list[ProjectedEdge],
    path: Path,
    config: SvgConfig,
) -> None:
    if not faces:
        raise ValueError("No visible faces to render")
    bounds = [
        geometry.bounds
        for geometry in [
            *(face.geometry for face in faces),
            *(edge.geometry for edge in edges),
        ]
        if not geometry.is_empty
    ]
    min_x = min(bound[0] for bound in bounds)
    min_y = min(bound[1] for bound in bounds)
    max_x = max(bound[2] for bound in bounds)
    max_y = max(bound[3] for bound in bounds)
    width = (max_x - min_x) * config.scale + config.margin * 2
    height = (max_y - min_y) * config.scale + config.margin * 2

    def svg_point(point: Point2D) -> str:
        x = (point[0] - min_x) * config.scale + config.margin
        y = (point[1] - min_y) * config.scale + config.margin
        return f"{x:.3f},{y:.3f}"

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.3f}" '
            f'height="{height:.3f}" viewBox="0 0 {width:.3f} {height:.3f}">'
        ),
        f'<rect width="100%" height="100%" fill="{config.background_color}"/>',
    ]

    append_face_paths(lines, (face for face in faces if face.material != "solution"), svg_point)
    if config.edge_width > 0:
        append_edge_paths(
            lines,
            (edge for edge in edges if edge.material != "solution"),
            svg_point,
            config.edge_width,
        )
    append_face_paths(lines, (face for face in faces if face.material == "solution"), svg_point)
    if config.edge_width > 0:
        append_edge_paths(
            lines,
            (edge for edge in edges if edge.material == "solution"),
            svg_point,
            config.edge_width,
        )
    lines.append("</svg>")
    path.write_text("\n".join(lines) + "\n")


def append_face_paths(lines: list[str], faces: Iterable[ProjectedFace], svg_point) -> None:
    lines.append('<g stroke="none">')
    for face in faces:
        path_data = svg_area_path_data(face.geometry, svg_point)
        if not path_data:
            continue
        lines.append(
            f'<path d="{path_data}" fill="{face_color(face)}" fill-rule="evenodd"/>'
        )
    lines.append("</g>")


def append_edge_paths(
    lines: list[str],
    edges: Iterable[ProjectedEdge],
    svg_point,
    edge_width: float,
) -> None:
    lines.append('<g fill="none" stroke-linejoin="round" stroke-linecap="round">')
    for edge in edges:
        path_data = svg_line_path_data(edge.geometry, svg_point)
        if not path_data:
            continue
        lines.append(
            f'<path d="{path_data}" stroke="{edge_color(edge)}" '
            f'stroke-width="{edge_width:g}"/>'
        )
    lines.append("</g>")


def svg_area_path_data(geometry: object, svg_point) -> str:
    return " ".join(svg_polygon_path_data(polygon, svg_point) for polygon in iter_polygons(geometry))


def svg_polygon_path_data(polygon: Polygon, svg_point) -> str:
    parts = [svg_ring_path_data(list(polygon.exterior.coords)[:-1], svg_point)]
    parts.extend(
        svg_ring_path_data(list(interior.coords)[:-1], svg_point)
        for interior in polygon.interiors
    )
    return " ".join(part for part in parts if part)


def svg_ring_path_data(ring: list[Point2D], svg_point) -> str:
    if len(ring) < 3:
        return ""
    commands = [f"M {svg_point(ring[0])}"]
    commands.extend(f"L {svg_point(point)}" for point in ring[1:])
    commands.append("Z")
    return " ".join(commands)


def svg_line_path_data(geometry: object, svg_point) -> str:
    commands = []
    for line in iter_lines(geometry):
        coords = list(line.coords)
        if len(coords) < 2:
            continue
        commands.append(f"M {svg_point(coords[0])}")
        commands.extend(f"L {svg_point(point)}" for point in coords[1:])
    return " ".join(commands)


def face_color(face: ProjectedFace) -> str:
    normal = face.normal
    if face.material == "solution":
        return "#e31b23"
    if face.material == "base_plate":
        return "#dce7ee" if normal[2] > 0.45 else "#9eabb6"
    if normal[2] > 0.7:
        return "#f6f0d5"
    if normal[2] < -0.4:
        return "#8f8773"
    if abs(normal[0]) >= abs(normal[1]):
        return "#d9cfb1" if normal[0] > 0 else "#c7bea5"
    return "#b8af98" if normal[1] > 0 else "#e1d7ba"


def edge_color(edge: ProjectedEdge) -> str:
    if edge.material == "solution":
        return "#b11118"
    return "#7f765f"


def material_order(material: str) -> int:
    if material == "base_plate":
        return 0
    if material == "maze":
        return 1
    if material == "solution":
        return 2
    return 3


def camera_from_angles(azimuth_degrees: float, elevation_degrees: float) -> Camera:
    azimuth = math.radians(azimuth_degrees)
    elevation = math.radians(elevation_degrees)
    view_dir = normalize(
        (
            math.cos(elevation) * math.cos(azimuth),
            math.cos(elevation) * math.sin(azimuth),
            math.sin(elevation),
        )
    )
    up = (0.0, 0.0, 1.0)
    screen_x = cross(up, view_dir)
    if vector_length(screen_x) <= EPSILON:
        screen_x = (1.0, 0.0, 0.0)
    screen_x = normalize(screen_x)
    screen_y_up = normalize(cross(view_dir, screen_x))
    return Camera(view_dir, screen_x, screen_y_up)


def iter_polygons(geometry: object) -> Iterable[Polygon]:
    if isinstance(geometry, Polygon):
        yield geometry
    elif isinstance(geometry, MultiPolygon | GeometryCollection):
        for item in geometry.geoms:
            yield from iter_polygons(item)


def iter_lines(geometry: object) -> Iterable[LineString]:
    if isinstance(geometry, LineString):
        if geometry.length > EPSILON:
            yield geometry
    elif isinstance(geometry, MultiLineString | GeometryCollection):
        for item in geometry.geoms:
            yield from iter_lines(item)


def plane_basis(normal: Point3D) -> tuple[Point3D, Point3D]:
    reference = (0.0, 0.0, 1.0) if abs(normal[2]) < 0.9 else (1.0, 0.0, 0.0)
    basis_u = normalize(cross(reference, normal))
    basis_v = normalize(cross(normal, basis_u))
    return basis_u, basis_v


def plane_point(point: Point3D, basis_u: Point3D, basis_v: Point3D) -> Point2D:
    return dot(point, basis_u), dot(point, basis_v)


def point_from_plane(
    u: float,
    v: float,
    normal: Point3D,
    basis_u: Point3D,
    basis_v: Point3D,
    origin_distance: float,
) -> Point3D:
    return add(add(scale(basis_u, u), scale(basis_v, v)), scale(normal, origin_distance))


def project_point(point: Point3D, camera: Camera) -> Point2D:
    return dot(point, camera.screen_x), -dot(point, camera.screen_y_up)


def face_rings(face: Face3D) -> tuple[tuple[Point3D, ...], ...]:
    return (face.points, *face.holes)


def coplanar_group_key(face: Face3D) -> tuple[str, str, tuple[int, int, int], int]:
    normal_key = quantized_point(face.normal)
    plane_key = quantized_number(dot(face.normal, face.points[0]))
    return face.material, face.role, normal_key, plane_key


def quantized_point(point: Point3D) -> tuple[int, int, int]:
    return (
        quantized_number(point[0]),
        quantized_number(point[1]),
        quantized_number(point[2]),
    )


def quantized_number(value: float) -> int:
    return round(value * GEOMETRY_KEY_SCALE)


def point2(value: object) -> Point2D:
    if not isinstance(value, list | tuple) or len(value) != 2:
        raise ValueError(f"Expected a 2D point: {value!r}")
    return float(value[0]), float(value[1])


def segment_offset(start: Point2D, end: Point2D, width: float) -> Point2D:
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    length = math.hypot(dx, dy)
    if length <= EPSILON:
        raise ValueError(f"Zero-length segment: {start!r}, {end!r}")
    half = width / 2
    return -dy / length * half, dx / length * half


def polygon_normal(points: tuple[Point3D, ...]) -> Point3D:
    nx = ny = nz = 0.0
    for index, point in enumerate(points):
        next_point = points[(index + 1) % len(points)]
        nx += (point[1] - next_point[1]) * (point[2] + next_point[2])
        ny += (point[2] - next_point[2]) * (point[0] + next_point[0])
        nz += (point[0] - next_point[0]) * (point[1] + next_point[1])
    return nx, ny, nz


def average_point(points: Iterable[Point3D]) -> Point3D:
    values = list(points)
    count = len(values)
    return (
        sum(point[0] for point in values) / count,
        sum(point[1] for point in values) / count,
        sum(point[2] for point in values) / count,
    )


def add(left: Point3D, right: Point3D) -> Point3D:
    return left[0] + right[0], left[1] + right[1], left[2] + right[2]


def sub(left: Point3D, right: Point3D) -> Point3D:
    return left[0] - right[0], left[1] - right[1], left[2] - right[2]


def scale(vector: Point3D, factor: float) -> Point3D:
    return vector[0] * factor, vector[1] * factor, vector[2] * factor


def dot(left: Point3D, right: Point3D) -> float:
    return left[0] * right[0] + left[1] * right[1] + left[2] * right[2]


def cross(left: Point3D, right: Point3D) -> Point3D:
    return (
        left[1] * right[2] - left[2] * right[1],
        left[2] * right[0] - left[0] * right[2],
        left[0] * right[1] - left[1] * right[0],
    )


def vector_length(vector: Point3D) -> float:
    return math.sqrt(dot(vector, vector))


def normalize(vector: Point3D) -> Point3D:
    length = vector_length(vector)
    if length <= EPSILON:
        return 0.0, 0.0, 0.0
    return vector[0] / length, vector[1] / length, vector[2] / length


if __name__ == "__main__":
    main()
