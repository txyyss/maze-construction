# 3D Maze Refactor Plan

## Goal

Keep `*.maze.json` as the source of truth, then derive multiple downstream views from it:

- STEP/STL export for CAD, printing, and Blender import.
- Blender scene generation for still rendering.
- Future Godot scene generation for interactive traversal.

The shared logic is not the final mesh format. The shared logic is the conversion from:

```text
maze graph + crossings + height_plan
```

to a backend-independent 3D structural plan.

## Current Direction

Do not make STEP, Blender, and Godot independently reinterpret the maze geometry.

Instead, keep the common 3D layout rules in a small library module:

```text
export/crossed_3d_plan.py
```

This module should not import `build123d`, Blender, or Godot APIs.

It should only produce plain Python data structures/dataclasses that describe the semantic 3D maze structure.

This refactor is intentionally scoped to crossed/weave mazes. The no-cross maze
pipeline is much simpler and already works well; it should not be folded into
this abstraction unless there is a concrete need later.

## Layering

### 1. Core Maze Model

Input:

- `nodes`
- `links`
- `crossings`
- `openings`
- `height_plan`

This is already stored in `*.maze.json`.

This layer should stay independent of 2D rendering, STEP export, Blender, and Godot.

### 2. Backend-Independent 3D Plan

Current module:

```text
export/crossed_3d_plan.py
```

Contents:

- 3D options such as `cell_size`, `lane_width`, `base_height`, `level_height`, `stair_segments`, `solution_width`, `solution_lift`.
- Coordinate helpers such as node center, link endpoints, top height, and connector bottom height.
- Validation shared by all 3D backends, including height coverage and bridge clearance.
- A function that converts a crossed maze model into a list of semantic primitives.

Possible primitive types:

- `platform`: node platform or pillar top.
- `bridge`: over-crossing suspended platform.
- `connector`: horizontal connection between adjacent nodes.
- `stair`: stepped connection between nodes with different heights.
- `opening`: entrance/exit extension.
- `solution_ribbon`: visible solved-path ribbon.
- `walk_graph`: node ids, 3D positions, adjacency, and centerline segments for future movement.

The output should remain compact and semantic. It should not become a generic mesh engine.

### 3. Backends

Existing STEP/STL backend:

```text
export/render_crossed_maze_3d.py
```

Future role:

- Read the 3D plan.
- Convert plan primitives into `build123d` solids/faces.
- Fuse/export as needed.

Existing Blender script:

```text
export/make_blender_maze_scene.py
```

Role:

- Import already-generated STL files.
- Assign materials.
- Set up HDRI/lights/cameras.
- Render still images or save `.blend`.

It should not contain maze geometry rules.

Future Godot backend:

```text
godot/
```

Possible role:

- Read `*.maze.json` directly, or read an exported 3D plan.
- Generate visual meshes and colliders from the 3D plan.
- Use `walk_graph` for controlled movement, camera follow, automatic walking, and red path reveal.

## Why This Matters

STEP and Godot do not need the same final geometry implementation.

STEP needs precise solids and optional fusing.

Godot needs lightweight render/collision primitives and movement paths.

But both should agree on the same higher-level structure:

- where platforms are,
- where bridges are,
- where stairs are,
- where openings are,
- where the solution ribbon goes,
- and how the walkable graph is embedded in 3D.

That shared plan avoids duplicating the subtle height and crossing logic.

## Current Baseline Check

The STEP exporter writes a timestamp into the STEP header, so raw file hashes are
not stable between runs. Use:

```text
python -m export.check_crossed_3d_step_baseline
```

or, for newly generated files in another directory:

```text
python -m export.check_crossed_3d_step_baseline --step-dir /path/to/steps
```

The checker normalizes the timestamp before computing SHA256.

## Suggested Migration Order

1. Extract option/coordinate/validation helpers from `export/render_crossed_maze_3d.py`. Done.
2. Add dataclasses for the backend-independent 3D plan. Done.
3. Make `export/render_crossed_maze_3d.py` build STEP/STL from the plan. Done.
4. Verify existing STEP/STL outputs still behave the same. STEP baseline checking is in place.
5. Add Godot prototype under `Maze/godot/`, using the same plan semantics.

Current layout:

```text
Maze/
  core/
    crossed_maze.py
    crossed_height_plan.py
    generate_crossed_maze.py
    generate_nocross_maze.py
    maze_graph.py
    nocross_maze.py
    scheme_matrix.py
  render/
    render_crossed_maze.py
    render_nocross_maze.py
  export/
    check_crossed_3d_step_baseline.py
    convert_step_to_stl.py
    crossed_3d_plan.py
    crossed_3d_step_baseline.sha256
    make_blender_maze_scene.py
    render_crossed_maze_3d.py
  godot/
  examples/
    crossed/
    nocross/
```
