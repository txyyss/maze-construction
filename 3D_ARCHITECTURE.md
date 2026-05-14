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
    build_crossed_3d_plan.py
    check_crossed_3d_step_baseline.py
    convert_step_to_stl.py
    crossed_3d_step_baseline.sha256
    export_crossed_3d_solid.py
    make_blender_maze_scene.py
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

## Crossed Export Flow

For crossed/weave examples, the export pipeline has three separate model
layers:

```text
examples/crossed/*-sol.txt
  -> *.maze.json
     mathematical maze model: nodes, links, crossings, openings, height_plan
  -> *.3d-plan.json
     backend-independent geometric primitives
  -> backend output
     STEP/STL now, Godot scene data later
```

The first step generates the maze's mathematical/topological model:

```bash
python -m core.generate_crossed_maze examples/crossed/art-sol.txt -o crossed-art.maze.json --seed 1
```

The second step converts that model to a geometric 3D plan. This is where all
3D sizing parameters belong:

```bash
python -m export.build_crossed_3d_plan crossed-art.maze.json -o crossed-art.3d-plan.json
```

The final step is backend-specific. For STEP/STL, the backend reads only the
3D plan and must not reinterpret maze topology or change geometric dimensions:

```bash
python -m export.export_crossed_3d_solid crossed-art.3d-plan.json --step crossed-art-3d.step
```

## Crossed 3D Plan

Crossed/weave 3D geometry should go through:

```text
export/build_crossed_3d_plan.py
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

The command writes a backend-independent 3D plan JSON:

```bash
python -m export.build_crossed_3d_plan crossed-art.maze.json -o crossed-art.3d-plan.json
```

All geometric sizing options belong to this step.

## Backends

`export/export_crossed_3d_solid.py` reads the crossed 3D plan JSON and converts
its primitives to `build123d` solids/faces for STEP/STL export. It does not read
`*.maze.json` and does not expose geometric sizing options.

```bash
python -m export.export_crossed_3d_solid crossed-art.3d-plan.json --step crossed-art-3d.step
```

`export/make_blender_maze_scene.py` imports generated STL files and sets up
materials, HDRI/lights, cameras, still rendering, and `.blend` output. It should
not contain maze topology or crossing-height rules.

Future Godot code should consume the same 3D plan JSON and translate its
primitives to Godot meshes/collision shapes instead of reimplementing
crossing, height, bridge, stair, or solution-ribbon rules.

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
