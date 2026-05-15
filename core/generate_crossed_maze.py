#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.crossed_height_plan import HeightPlanOptions, plan_heights
from core.crossed_maze import build_model

SIDES = ("north", "south", "east", "west")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Generate a basic weave/crossed tile maze model from a Scheme-style "
            "tile solution and embed a dynamic-programming height plan. Cross "
            "tiles are concretized as horizontal-over or vertical-over."
        )
    )
    parser.add_argument(
        "solution_file",
        type=Path,
        help="Input *-sol.txt file containing a Scheme-style tile index matrix",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        required=True,
        help="Output JSON weave topology model path",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Random seed used when --crossing-mode=random",
    )
    parser.add_argument(
        "--crossing-mode",
        choices=("random", "horizontal-over", "vertical-over"),
        default="random",
        help=(
            "How to concretize tile 7 crossings: random, all horizontal-over, "
            "or all vertical-over (default: random)"
        ),
    )
    parser.add_argument(
        "--clearance-levels",
        type=int,
        default=1,
        help="Required empty vertical levels below each bridge (default: 1)",
    )
    parser.add_argument(
        "--bridge-thickness-levels",
        type=int,
        default=1,
        help="Required bridge slab thickness in height levels (default: 1)",
    )
    parser.add_argument(
        "--entry-side",
        choices=SIDES,
        default="west",
        help="Logical entry side for the solution path (default: west)",
    )
    parser.add_argument(
        "--exit-side",
        choices=SIDES,
        default="east",
        help="Logical exit side for the solution path (default: east)",
    )
    args = parser.parse_args()

    model = build_model(
        args.solution_file,
        args.seed,
        args.crossing_mode,
        args.entry_side,
        args.exit_side,
    )
    model_json = model.to_json_dict()
    model_json["height_plan"] = plan_heights(
        model_json,
        HeightPlanOptions(
            clearance_levels=args.clearance_levels,
            bridge_thickness_levels=args.bridge_thickness_levels,
        ),
    )
    args.output.write_text(json.dumps(model_json, indent=2) + "\n")

    objective = model_json["height_plan"]["objective"]
    print(
        f"wrote {args.output}: {model.rows}x{model.cols}, "
        f"{len(model.crossings)} crossings, max height {objective['max_height']}, "
        f"total step {objective['total_step']}"
    )


if __name__ == "__main__":
    main()
