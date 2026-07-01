# Maze Construction

Experimental code for constructing, rendering, exporting, and interactively
exploring 2D/3D mazes from prescribed solution paths.

This is the companion/follow-up repository to
[txyyss/opt-maze](https://github.com/txyyss/opt-maze). `opt-maze` contains the
SMT-based path-synthesis part of the pipeline for the Bridges 2026 paper
*From Patterns to Maze Solutions: An SMT-Based Construction*: it produces
solution paths on a grid, either planar or layered with crossings for woven
mazes. This repository starts after that step. Given a prescribed solution path
encoded as a tile matrix, it constructs complete maze models and turns them
into visual, physical, and interactive forms.

The code is a personal research/prototyping codebase rather than a polished
package. The main pieces are:

- Generate perfect maze models from a prescribed solution path.
- Support both ordinary no-crossing mazes and crossed/weave mazes.
- Derive a height plan for crossed mazes so over/under passages can become a
  simple 3D stepped structure.
- Export backend-independent 3D plan JSON, STEP/STL solids, SVG drawings, and a
  small Godot prototype for interactive exploration.

Generated outputs such as `*.maze.json`, `*.3d-plan.json`, `*.step`, `*.stl`,
`*.svg`, and `*.png` are intentionally ignored by Git.

## Repository Layout

```text
core/       Maze model generation, solving, validation, and height planning.
render/     2D SVG renderers and the crossed 3D NPR SVG renderer.
export/     Crossed 3D plan builder and STEP/STL export helpers.
examples/   Prescribed solution tile matrices used by the generators.
godot/      Godot 4.7 interactive prototype.
```

See `3D_ARCHITECTURE.md` for the crossed 3D model pipeline.

## Setup

The Python tools are intended to be run from the repository root.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Optional tools:

- `rsvg-convert` from librsvg, for converting SVG output to PNG.
- Godot 4.7, for the interactive prototype in `godot/`.

## Crossed Maze Example

Generate a crossed/weave maze model from a prescribed solution tile matrix:

```bash
python -m core.generate_crossed_maze examples/crossed/inf-sol.txt -o crossed-inf.maze.json --seed 1
```

Render the 2D crossed maze:

```bash
python -m render.render_crossed_maze crossed-inf.maze.json --svg crossed-inf.svg
```

Build the backend-independent 3D plan:

```bash
python -m export.build_crossed_3d_plan crossed-inf.maze.json -o crossed-inf.3d-plan.json
```

Export a STEP model:

```bash
python -m export.export_crossed_3d_solid crossed-inf.3d-plan.json --step crossed-inf-3d.step --global-fuse-maze
```

Render a vector NPR-style 3D view:

```bash
python -m render.render_crossed_3d_plan_svg crossed-inf.3d-plan.json --svg crossed-inf-npr.svg --azimuth -70 --elevation 42
```

Convert the SVG to PNG if librsvg is installed:

```bash
rsvg-convert crossed-inf-npr.svg -o crossed-inf-npr.png
```

## No-Crossing Maze Example

Generate an ordinary maze model from a prescribed solution tile matrix:

```bash
python -m core.generate_nocross_maze examples/nocross/inf-sol.txt -o inf.maze.json --seed 1
```

Render SVG and STEP outputs from the same model:

```bash
python -m render.render_nocross_maze inf.maze.json --svg inf.svg --step inf-3d.step
```

## Godot Prototype

The Godot project reads a crossed 3D plan JSON. By default it expects
`crossed-art.3d-plan.json` in the repository root, so generate it before opening
the project:

```bash
python -m core.generate_crossed_maze examples/crossed/art-sol.txt -o crossed-art.maze.json --seed 1
python -m export.build_crossed_3d_plan crossed-art.maze.json -o crossed-art.3d-plan.json
```

Then open `godot/project.godot` with Godot 4.7.

The interactive prototype supports manual movement, a red explored trail,
automatic solution following, and a switchable global camera view. If
`quadrangle_cloudy_4k.exr` exists in the repository root, the prototype uses it
as HDRI lighting; otherwise it silently falls back to plain environment light.

## Notes

- The crossed height planner currently uses dynamic programming over the maze
  tree, not an SMT solver.
- STEP export uses `build123d`; fused exports are cleaner but can be slow for
  larger examples.
- This repository does not include the original paper PDFs, Scheme source
  reference material, generated CAD files, or HDRI environment maps.
