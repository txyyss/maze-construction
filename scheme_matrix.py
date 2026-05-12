from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable


def parse_scheme_int_matrix(
    path: Path, allowed_values: Iterable[int] | None = None
) -> list[list[int]]:
    tokens = re.findall(r"\(|\)|-?\d+", path.read_text())
    index = 0

    def parse_expr() -> object:
        nonlocal index
        if index >= len(tokens):
            raise ValueError("Unexpected end of Scheme list")
        token = tokens[index]
        index += 1
        if token == "(":
            result = []
            while index < len(tokens) and tokens[index] != ")":
                result.append(parse_expr())
            if index >= len(tokens):
                raise ValueError("Unclosed Scheme list")
            index += 1
            return result
        if token == ")":
            raise ValueError("Unexpected closing parenthesis")
        return int(token)

    parsed = parse_expr()
    if index != len(tokens):
        raise ValueError("Unexpected tokens after matrix")
    if not isinstance(parsed, list) or not parsed:
        raise ValueError("Expected a non-empty matrix")

    matrix: list[list[int]] = []
    width: int | None = None
    allowed = set(allowed_values) if allowed_values is not None else None
    for row in parsed:
        if not isinstance(row, list) or not row:
            raise ValueError("Expected every matrix row to be a non-empty list")
        converted = [int(value) for value in row]
        if width is None:
            width = len(converted)
        elif len(converted) != width:
            raise ValueError("Expected a rectangular matrix")
        if allowed is not None:
            unknown = set(converted) - allowed
            if unknown:
                raise ValueError(f"Unsupported tile index value(s): {sorted(unknown)}")
        matrix.append(converted)
    return matrix
