#!/usr/bin/env python3
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path


def main() -> None:
    args = parse_args(blender_script_args())
    normalize_paths(args)

    import bpy

    if not args.keep_scene:
        clear_scene(bpy)

    objects = import_stl(bpy, args.stl_file, name_prefix="Maze body")
    solution_objects = []
    if args.solution_stl is not None:
        solution_objects = import_stl(
            bpy,
            args.solution_stl,
            name_prefix="Solution ribbon",
        )
    if args.scale != 1.0:
        apply_scale(bpy, objects, args.scale)
        if solution_objects:
            apply_scale(bpy, solution_objects, args.scale)

    apply_maze_material(bpy, objects, args.maze_material)
    if solution_objects:
        assign_material(solution_objects, make_red_plastic_material(bpy))

    bounds = mesh_world_bounds(objects + solution_objects)
    setup_lighting(
        bpy,
        bounds,
        mode=args.lighting,
        hdri_path=args.hdri,
        hdri_strength=args.hdri_strength,
        hdri_rotation=args.hdri_rotation,
        hide_hdri_background=not args.show_hdri_background,
    )
    setup_cameras(bpy, bounds, args.camera_view, args.resolution_size)
    setup_render_defaults(
        bpy,
        args.resolution_size,
        args.render_engine,
        args.samples,
        allow_engine_fallback=args.allow_render_engine_fallback,
    )

    output = args.output if args.output is not None else args.stl_file.with_suffix(".blend")
    if args.render_image is not None:
        render_still_image(bpy, args.render_image)
    bpy.ops.wm.save_as_mainfile(filepath=str(output), relative_remap=False)
    print(f"wrote {output}")


def blender_script_args() -> list[str]:
    if "--" in sys.argv:
        return sys.argv[sys.argv.index("--") + 1 :]
    return sys.argv[1:]


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Import a maze STL into Blender, set basic lights and cameras, and save a .blend scene."
    )
    parser.add_argument("stl_file", type=Path, help="Input STL maze body")
    parser.add_argument(
        "--solution-stl",
        type=Path,
        default=None,
        help="Optional separate STL solution ribbon",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output .blend path; defaults to the STL path with a .blend suffix",
    )
    parser.add_argument(
        "--scale",
        type=float,
        default=1.0,
        help="Uniform scale applied after import (default: 1)",
    )
    parser.add_argument(
        "--keep-scene",
        action="store_true",
        help="Do not delete existing Blender scene contents before importing",
    )
    parser.add_argument(
        "--resolution",
        default="4k",
        help="Render resolution: 1080p, 2k, 4k, 8k, 16k, or WIDTHxHEIGHT (default: 4k)",
    )
    parser.add_argument(
        "--render-engine",
        choices=("cycles", "eevee"),
        default="cycles",
        help="Render engine used for still image output and saved scene (default: cycles)",
    )
    parser.add_argument(
        "--allow-render-engine-fallback",
        action="store_true",
        help="Fall back to EEVEE if the requested render engine is unavailable",
    )
    parser.add_argument(
        "--samples",
        type=int,
        default=96,
        help="Render samples for Cycles/EEVEE still output (default: 96)",
    )
    parser.add_argument(
        "--render-image",
        type=Path,
        default=None,
        help="Also render a still image to this path after building the scene",
    )
    parser.add_argument(
        "--camera-view",
        choices=("overview", "high", "top", "top-perspective", "closeup", "closeup-alt"),
        default="overview",
        help="Active camera view to render/save; top is orthographic, top-perspective is a straight-down perspective view (default: overview)",
    )
    parser.add_argument(
        "--hdri",
        type=Path,
        default=Path("colosseum_4k.exr"),
        help="HDR/EXR environment map used for world lighting (default: colosseum_4k.exr)",
    )
    parser.add_argument(
        "--hdri-strength",
        type=float,
        default=1.4,
        help="HDRI world lighting strength (default: 1.4)",
    )
    parser.add_argument(
        "--hdri-rotation",
        type=float,
        default=0.0,
        help="HDRI rotation around Z in degrees (default: 0)",
    )
    parser.add_argument(
        "--show-hdri-background",
        action="store_true",
        help="Show the HDRI image as the camera background instead of using it only for lighting",
    )
    parser.add_argument(
        "--lighting",
        choices=("hdri", "studio", "combined"),
        default="combined",
        help="Lighting setup: hdri only, studio lights only, or both (default: combined)",
    )
    parser.add_argument(
        "--maze-material",
        choices=("none", "whiteboard", "concrete"),
        default="whiteboard",
        help="Material assigned to the maze body (default: whiteboard)",
    )
    args = parser.parse_args(argv)
    if args.scale <= 0:
        parser.error("--scale must be positive")
    if args.samples <= 0:
        parser.error("--samples must be positive")
    if args.hdri_strength < 0:
        parser.error("--hdri-strength must not be negative")
    args.resolution_size = parse_resolution(args.resolution, parser)
    return args


def normalize_paths(args: argparse.Namespace) -> None:
    args.stl_file = resolve_existing_path(args.stl_file, "input STL")
    if args.solution_stl is not None:
        args.solution_stl = resolve_existing_path(args.solution_stl, "solution STL")
    if args.lighting == "studio":
        args.hdri = resolve_path(args.hdri)
    else:
        args.hdri = resolve_existing_path(args.hdri, "HDRI")
    if args.output is not None:
        args.output = resolve_output_path(args.output)
    if args.render_image is not None:
        args.render_image = resolve_output_path(args.render_image)


def resolve_existing_path(path: Path, label: str) -> Path:
    resolved = resolve_path(path)
    if not resolved.exists():
        raise SystemExit(f"{label} does not exist: {resolved}")
    return resolved


def resolve_output_path(path: Path) -> Path:
    resolved = resolve_path(path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    return resolved


def resolve_path(path: Path) -> Path:
    expanded = path.expanduser()
    if expanded.is_absolute():
        return expanded.resolve()
    return (Path.cwd() / expanded).resolve()


def parse_resolution(value: str, parser: argparse.ArgumentParser) -> tuple[int, int]:
    presets = {
        "1080p": (1920, 1080),
        "2k": (2560, 1440),
        "4k": (3840, 2160),
        "8k": (7680, 4320),
        "16k": (15360, 8640),
    }
    normalized = value.lower()
    if normalized in presets:
        return presets[normalized]

    if "x" in normalized:
        width_text, height_text = normalized.split("x", 1)
        try:
            width = int(width_text)
            height = int(height_text)
        except ValueError:
            parser.error("--resolution must be 1080p, 2k, 4k, 8k, 16k, or WIDTHxHEIGHT")
        if width <= 0 or height <= 0:
            parser.error("--resolution dimensions must be positive")
        return width, height

    parser.error("--resolution must be 1080p, 2k, 4k, 8k, 16k, or WIDTHxHEIGHT")


def clear_scene(bpy) -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()


def import_stl(bpy, path: Path, *, name_prefix: str):
    before = set(bpy.data.objects)
    if hasattr(bpy.ops.wm, "stl_import"):
        bpy.ops.wm.stl_import(filepath=str(path))
    else:
        bpy.ops.import_mesh.stl(filepath=str(path))

    imported = [
        obj
        for obj in bpy.data.objects
        if obj not in before and obj.type == "MESH"
    ]
    if not imported:
        imported = [obj for obj in bpy.context.selected_objects if obj.type == "MESH"]
    if not imported:
        raise RuntimeError(f"No mesh objects were imported from {path}")

    for index, obj in enumerate(imported, start=1):
        obj.name = f"{name_prefix} {index}"
        obj.data.name = f"{obj.name} mesh"
    return imported


def apply_scale(bpy, objects, scale: float) -> None:
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
        obj.scale = (scale, scale, scale)
    bpy.context.view_layer.objects.active = objects[0]
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)


def apply_maze_material(bpy, objects, material_name: str) -> None:
    if material_name == "none":
        return
    if material_name == "whiteboard":
        material = make_whiteboard_material(bpy)
    elif material_name == "concrete":
        material = make_concrete_material(bpy)
    else:
        raise ValueError(f"Unsupported maze material: {material_name}")
    assign_material(objects, material)


def assign_material(objects, material) -> None:
    for obj in objects:
        obj.data.materials.clear()
        obj.data.materials.append(material)


def make_whiteboard_material(bpy):
    material = bpy.data.materials.new("Maze white clay")
    material.diffuse_color = (0.86, 0.84, 0.78, 1.0)
    material.use_nodes = True
    bsdf = material.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        set_node_input(bsdf, "Base Color", material.diffuse_color)
        set_node_input(bsdf, "Metallic", 0.0)
        set_node_input(bsdf, "Roughness", 0.78)
    return material


def make_concrete_material(bpy):
    material = bpy.data.materials.new("Maze procedural concrete")
    material.diffuse_color = (0.58, 0.57, 0.53, 1.0)
    material.use_nodes = True
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    bsdf = nodes.get("Principled BSDF")
    if bsdf is None:
        return material

    color_noise = new_shader_node(nodes, "ShaderNodeTexNoise", "Concrete color noise", (-620, 160))
    set_node_input(color_noise, "Scale", 18.0)
    set_node_input(color_noise, "Detail", 10.0)
    set_node_input(color_noise, "Roughness", 0.58)
    color_ramp = new_shader_node(nodes, "ShaderNodeValToRGB", "Concrete color ramp", (-390, 160))
    set_color_ramp(
        color_ramp,
        [
            (0.18, (0.39, 0.38, 0.35, 1.0)),
            (0.55, (0.57, 0.56, 0.52, 1.0)),
            (1.00, (0.76, 0.74, 0.68, 1.0)),
        ],
    )
    links.new(out_sock(color_noise, "Fac"), in_sock(color_ramp, "Fac"))
    links.new(out_sock(color_ramp, "Color"), in_sock(bsdf, "Base Color"))

    bump_noise = new_shader_node(nodes, "ShaderNodeTexNoise", "Concrete fine bump", (-620, -90))
    set_node_input(bump_noise, "Scale", 75.0)
    set_node_input(bump_noise, "Detail", 12.0)
    set_node_input(bump_noise, "Roughness", 0.64)
    bump = new_shader_node(nodes, "ShaderNodeBump", "Concrete bump", (-390, -90))
    set_node_input(bump, "Strength", 0.055)
    set_node_input(bump, "Distance", 0.22)
    links.new(out_sock(bump_noise, "Fac"), in_sock(bump, "Height"))
    links.new(out_sock(bump, "Normal"), in_sock(bsdf, "Normal"))

    set_node_input(bsdf, "Metallic", 0.0)
    set_node_input(bsdf, "Roughness", 0.86)
    return material


def make_red_plastic_material(bpy):
    material = bpy.data.materials.new("Solution red plastic")
    material.diffuse_color = (0.95, 0.0, 0.0, 1.0)
    material.use_nodes = True

    bsdf = material.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        set_node_input(bsdf, "Base Color", material.diffuse_color)
        set_node_input(bsdf, "Alpha", 1.0)
        set_node_input(bsdf, "Metallic", 0.0)
        set_node_input(bsdf, "Roughness", 0.34)
        set_node_input(bsdf, "Specular IOR Level", 0.45)
        set_node_input(bsdf, "Coat Weight", 0.20)
        set_node_input(bsdf, "Coat Roughness", 0.18)
    return material


def set_color_ramp(
    node,
    stops: list[tuple[float, tuple[float, float, float, float]]],
) -> None:
    ramp = node.color_ramp
    sorted_stops = sorted(stops, key=lambda stop: stop[0])
    while len(ramp.elements) > 2:
        ramp.elements.remove(ramp.elements[-1])
    ramp.elements[0].position = sorted_stops[0][0]
    ramp.elements[0].color = sorted_stops[0][1]
    ramp.elements[1].position = sorted_stops[-1][0]
    ramp.elements[1].color = sorted_stops[-1][1]
    for position, color in sorted_stops[1:-1]:
        element = ramp.elements.new(position)
        element.color = color


def mesh_world_bounds(objects):
    from mathutils import Vector

    minimum = Vector((float("inf"), float("inf"), float("inf")))
    maximum = Vector((float("-inf"), float("-inf"), float("-inf")))
    for obj in objects:
        for corner in obj.bound_box:
            world = obj.matrix_world @ Vector(corner)
            minimum.x = min(minimum.x, world.x)
            minimum.y = min(minimum.y, world.y)
            minimum.z = min(minimum.z, world.z)
            maximum.x = max(maximum.x, world.x)
            maximum.y = max(maximum.y, world.y)
            maximum.z = max(maximum.z, world.z)
    return minimum, maximum


def setup_lighting(
    bpy,
    bounds,
    *,
    mode: str,
    hdri_path: Path,
    hdri_strength: float,
    hdri_rotation: float,
    hide_hdri_background: bool,
) -> None:
    minimum, maximum = bounds
    center = (minimum + maximum) / 2.0
    size = maximum - minimum
    max_dim = max(size.x, size.y, size.z, 1.0)

    world = bpy.context.scene.world or bpy.data.worlds.new("World")
    bpy.context.scene.world = world
    world.color = (0.54, 0.57, 0.60)
    if mode in ("hdri", "combined") and hdri_path.exists():
        setup_hdri_world(
            bpy,
            world,
            hdri_path,
            strength=hdri_strength,
            rotation_degrees=hdri_rotation,
            hide_background=hide_hdri_background,
            background_color=(0.54, 0.57, 0.60, 1.0),
        )
    elif mode in ("hdri", "combined"):
        print(f"warning: HDRI file not found, using plain world light: {hdri_path}")

    if mode == "hdri":
        return

    if mode in ("studio", "combined"):
        bpy.ops.object.light_add(
            type="SUN",
            rotation=(math.radians(36.0), 0.0, math.radians(-42.0)),
        )
        sun = bpy.context.object
        sun.name = "Maze sun"
        sun.data.energy = 3.8
        sun.data.angle = math.radians(2.0)

        bpy.ops.object.light_add(
            type="AREA",
            location=(center.x, center.y, maximum.z + max_dim * 1.1),
        )
        fill = bpy.context.object
        fill.name = "Maze sky fill"
        fill.data.energy = max(200.0, max_dim * 2.0)
        fill.data.size = max_dim * 1.4


def setup_hdri_world(
    bpy,
    world,
    path: Path,
    *,
    strength: float,
    rotation_degrees: float,
    hide_background: bool,
    background_color: tuple[float, float, float, float],
) -> None:
    world.use_nodes = True
    nodes = world.node_tree.nodes
    links = world.node_tree.links
    nodes.clear()

    output = new_shader_node(nodes, "ShaderNodeOutputWorld", "World Output", (600, 0))
    environment = new_shader_node(nodes, "ShaderNodeTexEnvironment", "HDRI Environment", (-520, 120))
    image = bpy.data.images.load(str(path), check_existing=True)
    image.filepath = str(path)
    environment.image = image
    mapping = new_shader_node(nodes, "ShaderNodeMapping", "HDRI Rotation", (-760, 120))
    texcoord = new_shader_node(nodes, "ShaderNodeTexCoord", "World Coordinates", (-980, 120))
    if "Rotation" in mapping.inputs:
        mapping.inputs["Rotation"].default_value[2] = math.radians(rotation_degrees)
    links.new(out_sock(texcoord, "Generated", 0), in_sock(mapping, "Vector"))
    links.new(out_sock(mapping, "Vector"), in_sock(environment, "Vector"))

    hdri_background = new_shader_node(nodes, "ShaderNodeBackground", "HDRI Lighting", (-220, 120))
    set_node_input(hdri_background, "Strength", strength)
    links.new(out_sock(environment, "Color"), in_sock(hdri_background, "Color"))

    if not hide_background:
        links.new(out_sock(hdri_background, "Background"), in_sock(output, "Surface"))
        return

    plain_background = new_shader_node(nodes, "ShaderNodeBackground", "Camera Background", (-220, -120))
    set_node_input(plain_background, "Color", background_color)
    set_node_input(plain_background, "Strength", 0.8)
    light_path = new_shader_node(nodes, "ShaderNodeLightPath", "Light Path", (-220, -360))
    mix = new_shader_node(nodes, "ShaderNodeMixShader", "Hide HDRI From Camera", (180, 0))
    links.new(out_sock(light_path, "Is Camera Ray"), in_sock(mix, "Fac"))
    links.new(out_sock(hdri_background, "Background"), mix.inputs[1])
    links.new(out_sock(plain_background, "Background"), mix.inputs[2])
    links.new(out_sock(mix, "Shader"), in_sock(output, "Surface"))


def new_shader_node(nodes, node_type: str, name: str, location: tuple[int, int]):
    node = nodes.new(type=node_type)
    node.name = name
    node.label = name
    node.location = location
    return node


def in_sock(node, name: str, fallback: int = 0):
    if name in node.inputs:
        return node.inputs[name]
    return node.inputs[fallback]


def out_sock(node, name: str, fallback: int = 0):
    if name in node.outputs:
        return node.outputs[name]
    return node.outputs[fallback]


def set_node_input(node, name: str, value) -> None:
    if name in node.inputs:
        node.inputs[name].default_value = value


def setup_cameras(
    bpy,
    bounds,
    camera_view: str,
    resolution: tuple[int, int],
) -> None:
    from mathutils import Vector

    minimum, maximum = bounds
    center = (minimum + maximum) / 2.0
    size = maximum - minimum
    max_dim = max(size.x, size.y, size.z, 1.0)
    clip_end = max_dim * 25.0
    bpy.context.scene.render.resolution_x = resolution[0]
    bpy.context.scene.render.resolution_y = resolution[1]

    top_camera = make_orthographic_camera(
        bpy,
        "Maze top camera",
        location=(center.x, center.y, maximum.z + max_dim * 1.5),
        target=center,
        ortho_scale=max(size.x, size.y) * 1.12,
        clip_end=clip_end,
    )
    overview_camera = make_perspective_camera(
        bpy,
        "Maze overview camera",
        target=Vector((center.x, center.y, center.z + size.z * 0.12)),
        view_vector=Vector((-0.70, -0.88, 0.64)),
        distance=max_dim * 1.72,
        angle_degrees=46.0,
        clip_end=clip_end,
    )
    high_target = Vector((center.x, center.y, center.z + size.z * 0.04))
    high_view_vector = Vector((-0.08, -0.62, 0.48))
    high_camera = make_perspective_camera(
        bpy,
        "Maze high oblique camera",
        target=high_target,
        view_vector=high_view_vector,
        distance=max_dim * 2.0,
        angle_degrees=44.0,
        clip_end=clip_end,
    )
    fit_perspective_camera_to_bounds(
        bpy,
        high_camera,
        bounds,
        target=high_target,
        view_vector=high_view_vector,
        frame_fill=0.96,
    )
    top_perspective_target = Vector((center.x, center.y, center.z))
    top_perspective_view_vector = Vector((0.0, 0.0, 1.0))
    top_perspective_camera = make_perspective_camera(
        bpy,
        "Maze top perspective camera",
        target=top_perspective_target,
        view_vector=top_perspective_view_vector,
        distance=max_dim * 2.0,
        angle_degrees=44.0,
        clip_end=clip_end,
    )
    fit_perspective_camera_to_bounds(
        bpy,
        top_perspective_camera,
        bounds,
        target=top_perspective_target,
        view_vector=top_perspective_view_vector,
        frame_fill=0.985,
    )
    closeup_target = point_in_bounds(bounds, (0.82, 0.48, 0.53))
    closeup_camera = make_perspective_camera(
        bpy,
        "Maze closeup perspective camera",
        target=closeup_target,
        view_vector=Vector((-0.34, -0.82, 0.45)),
        distance=max_dim * 0.225,
        angle_degrees=48.0,
        clip_end=clip_end,
    )
    closeup_alt_camera = make_perspective_camera(
        bpy,
        "Maze closeup alternate perspective camera",
        target=closeup_target,
        view_vector=Vector((0.82, -0.34, 0.45)),
        distance=max_dim * 0.225,
        angle_degrees=48.0,
        clip_end=clip_end,
    )
    if camera_view == "top":
        bpy.context.scene.camera = top_camera
    elif camera_view == "top-perspective":
        bpy.context.scene.camera = top_perspective_camera
    elif camera_view == "closeup":
        bpy.context.scene.camera = closeup_camera
    elif camera_view == "closeup-alt":
        bpy.context.scene.camera = closeup_alt_camera
    elif camera_view == "high":
        bpy.context.scene.camera = high_camera
    else:
        bpy.context.scene.camera = overview_camera


def point_in_bounds(bounds, fractions: tuple[float, float, float]):
    from mathutils import Vector

    minimum, maximum = bounds
    size = maximum - minimum
    return minimum + Vector(
        (
            size.x * fractions[0],
            size.y * fractions[1],
            size.z * fractions[2],
        )
    )


def make_orthographic_camera(
    bpy,
    name: str,
    *,
    location: tuple[float, float, float],
    target,
    ortho_scale: float,
    clip_end: float,
):
    camera_data = bpy.data.cameras.new(name)
    camera = bpy.data.objects.new(name, camera_data)
    bpy.context.collection.objects.link(camera)
    camera.location = location
    look_at(camera, target)
    camera_data.type = "ORTHO"
    camera_data.ortho_scale = ortho_scale
    camera_data.clip_start = 0.1
    camera_data.clip_end = clip_end
    return camera


def make_perspective_camera(
    bpy,
    name: str,
    *,
    target,
    view_vector,
    distance: float,
    angle_degrees: float,
    clip_end: float,
):
    camera_data = bpy.data.cameras.new(name)
    camera = bpy.data.objects.new(name, camera_data)
    bpy.context.collection.objects.link(camera)
    camera.location = target + view_vector.normalized() * distance
    look_at(camera, target)
    camera_data.type = "PERSP"
    camera_data.angle = math.radians(angle_degrees)
    camera_data.clip_start = 0.1
    camera_data.clip_end = clip_end
    return camera


def fit_perspective_camera_to_bounds(
    bpy,
    camera,
    bounds,
    *,
    target,
    view_vector,
    frame_fill: float,
) -> None:
    distance = (camera.location - target).length
    for _ in range(16):
        camera.location = target + view_vector.normalized() * distance
        look_at(camera, target)
        center_projected_bounds(bpy, camera, bounds)
        projected = projected_bounds(bpy, camera, bounds)
        width = projected[1] - projected[0]
        height = projected[3] - projected[2]
        ratio = max(width / frame_fill, height / frame_fill)
        if 0.985 <= ratio <= 1.015:
            break
        distance *= max(0.55, min(1.85, ratio * 1.02))
    camera.location = target + view_vector.normalized() * distance
    look_at(camera, target)
    center_projected_bounds(bpy, camera, bounds)


def center_projected_bounds(bpy, camera, bounds) -> None:
    center_x, center_y = projected_bounds_center(bpy, camera, bounds)
    adjust_camera_shift(bpy, camera, bounds, axis="x", current_center=center_x)
    adjust_camera_shift(bpy, camera, bounds, axis="y", current_center=center_y)


def adjust_camera_shift(
    bpy,
    camera,
    bounds,
    *,
    axis: str,
    current_center: float,
) -> None:
    attr = "shift_x" if axis == "x" else "shift_y"
    original_shift = getattr(camera.data, attr)
    delta = 0.1
    setattr(camera.data, attr, original_shift + delta)
    shifted_center = projected_bounds_center(bpy, camera, bounds)[0 if axis == "x" else 1]
    derivative = (shifted_center - current_center) / delta
    setattr(camera.data, attr, original_shift)
    if abs(derivative) < 1e-9:
        return
    setattr(camera.data, attr, original_shift + (0.5 - current_center) / derivative)


def projected_bounds_center(bpy, camera, bounds) -> tuple[float, float]:
    min_x, max_x, min_y, max_y = projected_bounds(bpy, camera, bounds)
    return (min_x + max_x) / 2.0, (min_y + max_y) / 2.0


def projected_bounds(bpy, camera, bounds) -> tuple[float, float, float, float]:
    from bpy_extras.object_utils import world_to_camera_view

    scene = bpy.context.scene
    bpy.context.view_layer.update()
    projected = [
        world_to_camera_view(scene, camera, corner)
        for corner in bounds_corners(*bounds)
    ]
    xs = [point.x for point in projected]
    ys = [point.y for point in projected]
    return min(xs), max(xs), min(ys), max(ys)


def bounds_corners(minimum, maximum):
    from mathutils import Vector

    for x in (minimum.x, maximum.x):
        for y in (minimum.y, maximum.y):
            for z in (minimum.z, maximum.z):
                yield Vector((x, y, z))


def look_at(obj, target) -> None:
    direction = target - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def setup_render_defaults(
    bpy,
    resolution: tuple[int, int],
    render_engine: str,
    samples: int,
    *,
    allow_engine_fallback: bool,
) -> None:
    scene = bpy.context.scene
    if render_engine == "cycles":
        try:
            scene.render.engine = "CYCLES"
            scene.cycles.samples = samples
            if hasattr(scene.cycles, "use_denoising"):
                scene.cycles.use_denoising = True
        except Exception:
            if not allow_engine_fallback:
                raise
            set_eevee_engine(scene)
    else:
        set_eevee_engine(scene)

    if hasattr(scene, "eevee"):
        if hasattr(scene.eevee, "taa_render_samples"):
            scene.eevee.taa_render_samples = samples
        for attr in ("use_gtao", "use_ssr"):
            if hasattr(scene.eevee, attr):
                setattr(scene.eevee, attr, True)

    scene.render.resolution_x = resolution[0]
    scene.render.resolution_y = resolution[1]
    set_view_transform(scene, ("AgX", "Filmic", "Standard"))
    set_view_look(scene, ("Medium High Contrast", "High Contrast", "None"))
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0


def set_eevee_engine(scene) -> None:
    for engine in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        try:
            scene.render.engine = engine
            return
        except TypeError:
            continue
    raise RuntimeError("This Blender build does not provide an EEVEE render engine")


def render_still_image(bpy, path: Path) -> None:
    output = path.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    bpy.context.scene.render.filepath = str(output)
    if output.suffix.lower() == ".png":
        bpy.context.scene.render.image_settings.file_format = "PNG"
        bpy.context.scene.render.image_settings.color_mode = "RGBA"
        bpy.context.scene.render.image_settings.color_depth = "8"
    bpy.ops.render.render(write_still=True)
    print(f"rendered {output}")


def set_view_transform(scene, candidates: tuple[str, ...]) -> None:
    for candidate in candidates:
        try:
            scene.view_settings.view_transform = candidate
            return
        except TypeError:
            continue


def set_view_look(scene, candidates: tuple[str, ...]) -> None:
    for candidate in candidates:
        try:
            scene.view_settings.look = candidate
            return
        except TypeError:
            continue


if __name__ == "__main__":
    main()
