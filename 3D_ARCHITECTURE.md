# 3D Maze Architecture

## Source Of Truth

`*.maze.json` is the source of truth for generated mazes. Renderers and
exporters should derive their output from that model instead of mutating maze
layout data.

For crossed/weave mazes, the model contains:

- `nodes`
- `links`
- `crossings`
- `openings`
- `height_plan`

The `height_plan` is part of the model. SVG, STEP/STL, Blender, and future
Godot code may ignore fields they do not need, but they should not recompute a
different maze topology.

## Directory Layout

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
  examples/
    crossed/
    nocross/
  godot/
```

`core/` owns maze parsing, model generation, validation, solving, and height
planning.

`render/` owns 2D SVG render commands.

`export/` owns backend-independent crossed 3D planning, STEP/STL export,
STEP-to-STL conversion, and Blender scene setup.

`examples/` contains Scheme-style input matrices used for generation examples.

`godot/` is reserved for interactive prototypes.

## Crossed 3D Plan

Crossed/weave 3D geometry should go through:

```text
export/crossed_3d_plan.py
```

This module converts:

```text
maze graph + crossings + height_plan
```

into backend-independent semantic primitives. It should not import `build123d`,
Blender, or Godot APIs.

Current primitive roles include:

- `platform`: node platform or pillar top.
- `bridge`: over-crossing suspended platform.
- `connector`: horizontal connection between adjacent nodes.
- `stair`: stepped connection between nodes with different heights.
- `opening`: entrance/exit extension.
- `solution_ribbon`: visible solved-path ribbon.

Future Godot work should reuse this same structural interpretation instead of
reimplementing crossing and height rules independently.

## Backends

`export/render_crossed_maze_3d.py` reads the crossed 3D plan and converts its
primitives to `build123d` solids/faces for STEP/STL export.

`export/make_blender_maze_scene.py` imports generated STL files and sets up
materials, HDRI/lights, cameras, still rendering, and `.blend` output. It should
not contain maze topology or crossing-height rules.

Future Godot code can either read `*.maze.json` directly and call Python-side
planning/export tooling, or consume a later exported 3D plan format. In either
case, the walkable scene should match the semantics of `export/crossed_3d_plan.py`.

## Baseline Check

The STEP exporter writes a timestamp into the STEP header, so raw file hashes
are not stable between runs. Use the normalized baseline checker from `Maze/`:

```bash
python -m export.check_crossed_3d_step_baseline
```

For newly generated STEP files in another directory:

```bash
python -m export.check_crossed_3d_step_baseline --step-dir /path/to/steps
```

The checker normalizes the timestamp before computing SHA256.
