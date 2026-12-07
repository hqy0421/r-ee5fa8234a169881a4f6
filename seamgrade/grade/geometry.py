"""Resolve piece geometry once for an absolute size layer."""

from bisect import bisect_right
from dataclasses import dataclass
import math

from seamgrade.model import Point, Piece, Project


def add(a: Point, b: Point) -> Point:
    return a[0] + b[0], a[1] + b[1]


def sub(a: Point, b: Point) -> Point:
    return a[0] - b[0], a[1] - b[1]


def scale(a: Point, amount: float) -> Point:
    return a[0] * amount, a[1] * amount


def cross(a: Point, b: Point) -> float:
    return a[0] * b[1] - a[1] * b[0]


def dot(a: Point, b: Point) -> float:
    return a[0] * b[0] + a[1] * b[1]


def lerp(a: Point, b: Point, fraction: float) -> Point:
    return add(a, scale(sub(b, a), fraction))


def flatten(a: Point, b: Point, c: Point, level=0):
    """Subdivide a quadratic with a local sag and excess threshold in mm."""
    ab, bc = lerp(a, b, 0.5), lerp(b, c, 0.5)
    middle = lerp(ab, bc, 0.5)
    excess = math.dist(a, b) + math.dist(b, c) - math.dist(a, c)
    if (math.dist(middle, lerp(a, c, 0.5)) <= 0.02 and excess <= 0.005) or level == 13:
        return (a, c)
    return flatten(a, ab, middle, level + 1)[:-1] + flatten(middle, bc, c, level + 1)


@dataclass(frozen=True)
class Trace:
    points: tuple[Point, ...]
    stations: tuple[float, ...]

    @classmethod
    def measure(cls, points):
        kept = [points[0]]
        lengths = [0.0]
        for point in points[1:]:
            distance = math.dist(kept[-1], point)
            if distance > 1e-8:
                kept.append(point)
                lengths.append(lengths[-1] + distance)
        return cls(tuple(kept), tuple(lengths))

    @property
    def length(self):
        return self.stations[-1]

    def at(self, distance: float) -> tuple[Point, Point]:
        """Return the point and unit tangent in authored edge direction."""
        if self.length == 0:
            return self.points[0], (0.0, 0.0)
        distance = min(max(distance, 0.0), self.length)
        index = min(bisect_right(self.stations, distance) - 1, len(self.points) - 2)
        a, b = self.points[index:index + 2]
        run = self.stations[index + 1] - self.stations[index]
        return lerp(a, b, (distance - self.stations[index]) / run), scale(sub(b, a), 1 / run)


@dataclass(frozen=True)
class GradedPiece:
    piece: Piece
    size: str
    points: dict[str, Point]
    traces: dict[str, Trace]

    def ring(self):
        return tuple(point for edge in self.piece.edges for point in self.traces[edge.id].points[:-1])


def resolve(project: Project, size: str) -> dict[str, GradedPiece]:
    if size not in project.sizes:
        raise ValueError(f"Unknown size {size!r}")
    result = {}
    for key, piece in project.pieces.items():
        points = {name: add(point, project.offset(size, key, name))
                  for name, point in piece.points.items()}
        traces = {}
        for edge in piece.edges:
            a, b = points[edge.start], points[edge.end]
            polyline = flatten(a, points[edge.control], b) if edge.control else (a, b)
            traces[edge.id] = Trace.measure(polyline)
        result[key] = GradedPiece(piece, size, points, traces)
    return result
