#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path


STEP_TIMESTAMP_RE = re.compile(rb"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")
DEFAULT_BASELINE = Path(__file__).with_name("crossed_3d_step_baseline.sha256")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Check crossed 3D STEP outputs against normalized SHA256 baselines. "
            "STEP export timestamps are ignored."
        )
    )
    parser.add_argument(
        "--baseline",
        type=Path,
        default=DEFAULT_BASELINE,
        help="Baseline file with normalized SHA256 hashes (default: export/crossed_3d_step_baseline.sha256)",
    )
    parser.add_argument(
        "--step-dir",
        type=Path,
        default=Path("."),
        help="Directory containing the STEP files named by the baseline (default: current directory)",
    )
    args = parser.parse_args()

    failures = check_baseline(args.baseline, args.step_dir)
    if failures:
        sys.exit(1)


def check_baseline(baseline_path: Path, step_dir: Path) -> int:
    failures = 0
    for expected_hash, file_name in read_baseline(baseline_path):
        step_path = step_dir / file_name
        if not step_path.exists():
            print(f"MISSING {step_path}")
            failures += 1
            continue
        actual_hash = normalized_step_sha256(step_path)
        if actual_hash != expected_hash:
            print(f"DIFF {step_path}")
            print(f"  expected {expected_hash}")
            print(f"  actual   {actual_hash}")
            failures += 1
        else:
            print(f"OK {step_path}")
    return failures


def read_baseline(path: Path) -> list[tuple[str, str]]:
    entries = []
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(maxsplit=1)
        if len(parts) != 2:
            raise ValueError(f"Invalid baseline line {line_number}: {raw_line!r}")
        expected_hash, file_name = parts
        if len(expected_hash) != 64:
            raise ValueError(f"Invalid SHA256 hash on line {line_number}: {expected_hash!r}")
        entries.append((expected_hash, file_name))
    if not entries:
        raise ValueError(f"No baseline entries found in {path}")
    return entries


def normalized_step_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for line in handle:
            digest.update(STEP_TIMESTAMP_RE.sub(b"TIMESTAMP", line))
    return digest.hexdigest()


if __name__ == "__main__":
    main()
