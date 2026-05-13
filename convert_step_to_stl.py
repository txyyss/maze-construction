#!/usr/bin/env python3
from __future__ import annotations

import argparse
from pathlib import Path

from build123d import export_stl, import_step


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convert an existing STEP model to a binary STL mesh."
    )
    parser.add_argument("step_file", type=Path, help="Input STEP file")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output STL path; defaults to the STEP path with a .stl suffix",
    )
    parser.add_argument(
        "--tolerance",
        type=float,
        default=0.05,
        help="Linear meshing tolerance in model units (default: 0.05)",
    )
    parser.add_argument(
        "--angular-tolerance",
        type=float,
        default=0.1,
        help="Angular meshing tolerance in radians (default: 0.1)",
    )
    parser.add_argument(
        "--ascii",
        action="store_true",
        help="Write ASCII STL instead of binary STL",
    )
    args = parser.parse_args()

    if args.tolerance <= 0:
        parser.error("--tolerance must be positive")
    if args.angular_tolerance <= 0:
        parser.error("--angular-tolerance must be positive")

    output = args.output if args.output is not None else args.step_file.with_suffix(".stl")
    model = import_step(args.step_file)
    ok = export_stl(
        model,
        output,
        tolerance=args.tolerance,
        angular_tolerance=args.angular_tolerance,
        ascii_format=args.ascii,
    )
    if not ok:
        raise RuntimeError(f"Failed to export {output}")
    print(f"wrote {output}")


if __name__ == "__main__":
    main()
