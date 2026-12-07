"""Walk both sewn edges from the corresponding start ends."""

from dataclasses import dataclass

from seamgrade.grading import GradedPiece
from seamgrade.model import Match, Point, Side


def notch_distances(piece: GradedPiece, side: Side, reverse=False):
    length = piece.traces[side.edge].length
    return {n.name: length * (1 - n.fraction if reverse else n.fraction)
            for n in piece.piece.notches if n.edge == side.edge}


@dataclass(frozen=True)
class Station:
    name: str
    left: float | None
    right: float | None

    @property
    def difference(self):
        if self.left is None or self.right is None:
            return None
        return self.right - self.left


@dataclass(frozen=True)
class Walk:
    match: Match
    left_length: float
    right_length: float
    stations: tuple[Station, ...]

    @property
    def difference(self):
        return self.right_length - self.left_length

    @property
    def fits(self):
        limit = self.match.tolerance + 1e-8
        return (min(self.left_length, self.right_length) > 0
                and abs(self.difference) <= limit
                and all(row.difference is not None and abs(row.difference) <= limit
                        for row in self.stations))


def compare(match: Match, pieces: dict[str, GradedPiece]) -> Walk:
    left, right = pieces[match.left.piece], pieces[match.right.piece]
    a = notch_distances(left, match.left)
    b = notch_distances(right, match.right, match.reverse)
    ordered = sorted(a.keys() | b.keys(), key=lambda key: (a.get(key, b.get(key)), key))
    return Walk(match, left.traces[match.left.edge].length,
                right.traces[match.right.edge].length,
                tuple(Station(name, a.get(name), b.get(name)) for name in ordered))


def walk_positions(match: Match, pieces: dict[str, GradedPiece], distance: float) -> tuple[Point, Point]:
    left = pieces[match.left.piece].traces[match.left.edge]
    right = pieces[match.right.piece].traces[match.right.edge]
    return left.at(distance)[0], right.at(right.length - distance if match.reverse else distance)[0]
