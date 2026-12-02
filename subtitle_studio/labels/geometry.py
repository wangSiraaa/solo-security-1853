"""Integer grid geometry for exhibition-label recognition.

The whole identification contract is a set of exact grid cells.  Rotations are
quarter turns because the reader checks sampled lattice points; arbitrary
photographic skew is outside this declarative verification path.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from ..canonical import canonical_hash

Angle = int


def quarter_turn(angle: int) -> int:
    """Normalize an approved angle to a clockwise quarter-turn count 0..3."""

    if isinstance(angle, bool):
        raise ValueError("rotation angle must be an integer")
    value = int(angle) % 360
    if value % 90 != 0:
        raise ValueError(f"only quarter-turn rotations are supported, got {angle!r}")
    return value // 90


def angle_for_q(q: int) -> int:
    return (int(q) % 4) * 90


@dataclass(frozen=True)
class Grid:
    """A rectangular binary grid represented by its filled coordinates."""

    width: int
    height: int
    dots: frozenset[tuple[int, int]]

    def __post_init__(self) -> None:
        if isinstance(self.width, bool) or isinstance(self.height, bool):
            raise ValueError("grid dimensions must be integers")
        if not isinstance(self.width, int) or not isinstance(self.height, int):
            raise TypeError("grid dimensions must be integers")
        if self.width < 1 or self.height < 1:
            raise ValueError("grid dimensions must be positive")
        if not isinstance(self.dots, frozenset):
            object.__setattr__(self, "dots", frozenset(self.dots))
        for point in self.dots:
            if not (
                isinstance(point[0], int)
                and isinstance(point[1], int)
                and not isinstance(point[0], bool)
                and not isinstance(point[1], bool)
            ):
                raise TypeError("grid coordinates must be integers")
            x, y = point
            if not (0 <= x < self.width and 0 <= y < self.height):
                raise ValueError(f"dot {(x, y)} is outside {self.width}x{self.height}")

    @classmethod
    def from_rows(cls, rows: Sequence[str], on: str = "#") -> "Grid":
        if not rows:
            raise ValueError("grid requires at least one row")
        height = len(rows)
        width = len(rows[0])
        if width < 1 or any(len(row) != width for row in rows):
            raise ValueError("all grid rows must have the same positive width")
        dots = {
            (x, y)
            for y, row in enumerate(rows)
            for x, cell in enumerate(row)
            if cell == on
        }
        return cls(width, height, frozenset(dots))

    @classmethod
    def from_matrix(cls, matrix: Sequence[Sequence[int]]) -> "Grid":
        if not matrix:
            raise ValueError("grid matrix requires at least one row")
        height = len(matrix)
        width = len(matrix[0])
        if width < 1 or any(len(row) != width for row in matrix):
            raise ValueError("all matrix rows must have the same positive width")
        dots = {
            (x, y)
            for y, row in enumerate(matrix)
            for x, value in enumerate(row)
            if int(value) != 0
        }
        return cls(width, height, frozenset(dots))

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Grid":
        return cls(
            width=int(data["width"]),
            height=int(data["height"]),
            dots=frozenset((int(x), int(y)) for x, y in data.get("dots", [])),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "width": self.width,
            "height": self.height,
            "dots": sorted(self.dots),
        }

    def to_matrix(self, filled: int = 1, empty: int = 0) -> list[list[int]]:
        matrix = [[empty for _ in range(self.width)] for _ in range(self.height)]
        for x, y in self.dots:
            matrix[y][x] = filled
        return matrix

    def rows(self, on: str = "#", off: str = ".") -> list[str]:
        return [
            "".join(on if (x, y) in self.dots else off for x in range(self.width))
            for y in range(self.height)
        ]

    def ascii_art(self, on: str = "#", off: str = ".") -> str:
        return "\n".join(self.rows(on=on, off=off))

    def rotate_q(self, q: int) -> "Grid":
        """Rotate clockwise by ``q * 90`` degrees in image coordinates."""

        q = int(q) % 4
        rotated: set[tuple[int, int]] = set()
        if q == 0:
            width, height = self.width, self.height
            for x, y in self.dots:
                rotated.add((x, y))
        elif q == 1:  # visual clockwise: (x, y) -> (H-1-y, x)
            width, height = self.height, self.width
            for x, y in self.dots:
                rotated.add((self.height - 1 - y, x))
        elif q == 2:
            width, height = self.width, self.height
            for x, y in self.dots:
                rotated.add((self.width - 1 - x, self.height - 1 - y))
        else:  # q == 3, clockwise 270 / counter-clockwise 90
            width, height = self.height, self.width
            for x, y in self.dots:
                rotated.add((y, self.width - 1 - x))
        return Grid(width, height, frozenset(rotated))

    def rotate_angle(self, angle: int) -> "Grid":
        return self.rotate_q(quarter_turn(angle))

    def variants(self, angles: Iterable[int] = (0, 90, 180, 270)) -> dict[int, Grid]:
        result: dict[int, Grid] = {}
        for angle in angles:
            q = quarter_turn(angle)
            result[angle] = self.rotate_q(q)
        return result

    def fingerprint(self) -> str:
        return canonical_hash(self.to_dict(), prefix="grid_")

    def rotation_family(self) -> frozenset[str]:
        """Fingerprints of all four quarter-turn views."""

        return frozenset(self.rotate_q(q).fingerprint() for q in range(4))


def rotation_collision(grid_a: Grid, grid_b: Grid) -> dict[str, Any] | None:
    """Return the first quarter-turn relation if two grids are rotations.

    Equality at q=0 is included: two different-author plates must not share an
    indistinguishable body even when neither is physically turned.
    """

    for q in range(4):
        if grid_b == grid_a.rotate_q(q):
            return {
                "a_to_b_q": q,
                "a_to_b_angle": angle_for_q(q),
                "relation": f"b = rotate_{angle_for_q(q)}(a)",
            }
    return None
