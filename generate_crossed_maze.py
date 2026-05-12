#!/usr/bin/env python3
from __future__ import annotations

import argparse
from pathlib import Path

from crossed_maze import build_model, write_model


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Generate a basic weave/crossed tile maze model from a Scheme-style "
            "tile solution. Cross tiles are concretized as horizontal-over or "
            "vertical-over."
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
        help="Output weave-tile-maze-v1 JSON model path",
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
    args = parser.parse_args()

    model = build_model(args.solution_file, args.seed, args.crossing_mode)
    write_model(model, args.output)
    print(
        f"wrote {args.output}: {model.rows}x{model.cols}, "
        f"{len(model.crossings)} crossings"
    )


if __name__ == "__main__":
    main()
