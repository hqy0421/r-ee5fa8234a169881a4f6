"""Versioned project documents and source edits. All coordinates use millimetres."""

from dataclasses import dataclass, replace
import json
from pathlib import Path
import tempfile

Point = tuple[float, float]


@dataclass(frozen=True)
class Edge:
    id: str
    start: str
    end: str
    control: str | None = None


@dataclass(frozen=True)
class Notch:
    name: str
    edge: str
    fraction: float


@dataclass(frozen=True)
class Piece:
    id: str
    name: str
    points: dict[str, Point]
    edges: tuple[Edge, ...]
    notches: tuple[Notch, ...]
    allowance: float


@dataclass(frozen=True)
class Side:
    piece: str
    edge: str


@dataclass(frozen=True)
class Match:
    id: str
    name: str
    left: Side
    right: Side
    reverse: bool
    tolerance: float


@dataclass(frozen=True)
class Project:
    name: str
    base: str
    sizes: tuple[str, ...]
    pieces: dict[str, Piece]
    deltas: dict[str, dict[str, dict[str, Point]]]
    matches: tuple[Match, ...]

    def offset(self, size: str, piece: str, point: str) -> Point:
        if size not in self.sizes:
            raise ValueError(f"Unknown size {size!r}")
        return self.deltas.get(size, {}).get(piece, {}).get(point, (0.0, 0.0))

    def edit_point(self, size: str, piece: str, point: str, value: Point) -> "Project":
        original = self.pieces[piece]
        if point not in original.points or size not in self.sizes:
            raise ValueError("Select an existing point and size")
        value = vector(value, "point")
        if size == self.base:
            updated = replace(original, points={**original.points, point: value})
            return replace(self, pieces={**self.pieces, piece: updated})
        layer = self.deltas.get(size, {})
        points = layer.get(piece, {})
        return replace(self, deltas={**self.deltas, size: {
            **layer, piece: {**points, point: value}
        }})

    def edit_match(self, entry: Match) -> "Project":
        validate_match(entry, self.pieces)
        rows = tuple(row for row in self.matches if row.id != entry.id)
        return replace(self, matches=(*rows, entry))


def number(value, label, low=-1_000_000, high=1_000_000):
    if type(value) not in (float, int) or not low <= value <= high:
        raise ValueError(f"Invalid {label}: expected finite value in [{low}, {high}]")
    return float(value)


def vector(value, label):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(f"Invalid {label}: expected an x/y pair")
    return tuple(number(component, label) for component in value)


def label(value):
    if not isinstance(value, str) or not value.strip() or any(
        not (code in (9, 10, 13) or 32 <= code <= 0xD7FF
             or 0xE000 <= code <= 0xFFFD or 0x10000 <= code <= 0x10FFFF)
        for code in map(ord, value)
    ):
        raise ValueError("Expected a nonempty text label")
    return value.strip()


def unique(items):
    if len(set(items)) != len(items):
        raise ValueError("Repeated identifier")
    return items


def read_piece(raw):
    points = {label(key): vector(value, "coordinate") for key, value in raw["points"].items()}
    edges = tuple(Edge(label(item["id"]), label(item["start"]), label(item["end"]),
                       label(item["control"]) if "control" in item else None)
                  for item in raw["edges"])
    edge_ids = set(unique([edge.id for edge in edges]))
    if len(edges) < 3:
        raise ValueError("A piece needs at least three edges")
    for index, edge in enumerate(edges):
        if edge.start == edge.end or edge.end != edges[(index + 1) % len(edges)].start:
            raise ValueError("Piece edges must be a directed closed ring")
        if edge.start not in points or edge.end not in points or (
            edge.control and edge.control not in points
        ):
            raise ValueError("An edge refers to an unknown point")
    notches = tuple(Notch(label(item["name"]), label(item["edge"]),
                          number(item["fraction"], "notch fraction", 0.0001, 0.9999))
                     for item in raw.get("notches", []))
    unique([(item.edge, item.name) for item in notches])
    if any(n.edge not in edge_ids for n in notches):
        raise ValueError("A notch refers to an unknown edge")
    return Piece(label(raw["id"]), label(raw["name"]), points, edges, notches,
                 number(raw["allowance"], "allowance", 0, 60))


def validate_match(entry, pieces):
    if entry.left.piece == entry.right.piece:
        raise ValueError("Choose edges on different pieces")
    for side in (entry.left, entry.right):
        if side.piece not in pieces or not any(
            edge.id == side.edge for edge in pieces[side.piece].edges
        ):
            raise ValueError(f"Unknown match side {side.piece}/{side.edge}")
    if type(entry.reverse) is not bool:
        raise ValueError("Match direction must be a boolean")
    number(entry.tolerance, "tolerance", 0, 100)


def decode(raw):
    if type(raw["version"]) is not int or raw["version"] != 1:
        raise ValueError("Unsupported SeamGrade document version")
    sizes = tuple(unique([label(size) for size in raw["sizes"]]))
    base = label(raw["base"])
    if base not in sizes:
        raise ValueError("Base size must exist")
    items = [read_piece(item) for item in raw["pieces"]]
    unique([item.id for item in items])
    pieces = {item.id: item for item in items}
    if not pieces:
        raise ValueError("Project must contain at least one piece")
    deltas = {}
    for size, layer in raw.get("deltas", {}).items():
        if size not in sizes or size == base:
            raise ValueError("Deltas must refer to a non-base size")
        deltas[size] = {}
        for key, points in layer.items():
            if key not in pieces or not points.keys() <= pieces[key].points.keys():
                raise ValueError("Delta refers to an unknown piece or point")
            deltas[size][key] = {k: vector(v, "delta") for k, v in points.items()}
    matches = tuple(
        Match(label(row["id"]), label(row["name"]),
              Side(*map(label, row["left"])), Side(*map(label, row["right"])),
              row["reverse"], row["tolerance"]) for row in raw.get("matches", [])
    )
    unique([item.id for item in matches])
    for item in matches:
        validate_match(item, pieces)
    return Project(label(raw["name"]), base, sizes, pieces, deltas, matches)


def load(path: Path) -> Project:
    try:
        return decode(json.loads(path.read_text(encoding="utf-8")))
    except (KeyError, AttributeError, TypeError, OverflowError) as exc:
        raise ValueError("Malformed SeamGrade project") from exc


def encode(project: Project):
    pieces = []
    for piece in project.pieces.values():
        edges = []
        for edge in piece.edges:
            row = {"id": edge.id, "start": edge.start, "end": edge.end}
            if edge.control is not None:
                row["control"] = edge.control
            edges.append(row)
        pieces.append({"id": piece.id, "name": piece.name, "points": piece.points,
                       "allowance": piece.allowance, "edges": edges,
                       "notches": [vars(item) for item in piece.notches]})
    matches = [dict(id=row.id, name=row.name, left=[row.left.piece, row.left.edge],
                    right=[row.right.piece, row.right.edge], reverse=row.reverse,
                    tolerance=row.tolerance) for row in project.matches]
    return dict(version=1, name=project.name, base=project.base, sizes=project.sizes,
                pieces=pieces, deltas=project.deltas, matches=matches)


def write_text(path: Path, content: str):
    """Finish writing beside the destination before replacing it."""
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                     dir=path.parent, delete=False) as stream:
        staged = Path(stream.name)
        try:
            stream.write(content)
            stream.flush()
            stream.close()
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)


def save(project: Project, path: Path):
    write_text(path, json.dumps(encode(project), ensure_ascii=False, indent=2, allow_nan=False) + "\n")
