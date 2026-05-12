#!/usr/bin/env python3
from __future__ import annotations

import argparse
from pathlib import Path

from nocross_maze import build_model, solve_model_path, write_model


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Generate a fixed no-crossing Wilson maze model from a Scheme-style "
            "tile solution. Rendering is done separately by render_nocross_maze.py."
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
        help="Output JSON maze model path",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Random seed for Wilson generation; use the same seed to reproduce a layout",
    )
    args = parser.parse_args()

    model = build_model(args.solution_file, args.seed)
    write_model(model, args.output)
    solution_path = solve_model_path(model)
    print(
        f"wrote {args.output}: {model.rows}x{model.cols}, "
        f"{len(model.passages)} passages, solution length {len(solution_path)}"
    )


if __name__ == "__main__":
    main()
