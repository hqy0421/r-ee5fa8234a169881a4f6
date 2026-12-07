"""Merge field-measured coordinates from an old pattern board.

Old-board sheets are copied by hand, so two hazards are expected:

* rows are recorded in an arbitrary order -- row position can never identify
  a point;
* the same transcribed name can denote either a ring vertex or a quadratic
  curve handle, and those two physical positions are not the same point.

Correspondence is therefore established by *physical identity*: the
transcribed name is evidence, the recorded point kind (vertex/handle) and the
coordinate's position against the current graded shape decide the match.

A merge is atomic for exactly one existing size: either every observation is
confidently corresponded and that size's layer is rewritten through
:meth:`Project.edit_point`, or the size is returned untouched together with a
list of items that must be re-measured.  The project format itself is not
extended; after a successful merge the ordinary workbench, seam walk, tape
checks and SVG export all resolve the merged geometry.
"""

from dataclasses import dataclass
import csv
import io
import json
import math
from pathlib import Path

from seamgrade.design.model import (
    Point, Project, load as load_project, save as save_project, vector,
)
from seamgrade.grade.geometry import resolve


CONFLICT_TOLERANCE = 1.0      # mm: duplicate readings of one identity may disagree by this much
TIE_MARGIN = 5.0              # mm: runner-up gap below which a geometric identity is a tie
GEOMETRIC_TOLERANCE = 15.0   # mm: a geometry-only record must sit this close to a canonical point
IDENTITY_RADIUS = 5.0        # mm: a coordinate this close to a canonical position identifies it


# Stable machine codes for the items that need a re-measurement.
AMBIGUOUS_IDENTITY = "ambiguous_identity"
CONFLICTING_MEASUREMENT = "conflicting_measurement"
UNKNOWN_PIECE = "unknown_piece"


# Transcription variants for the Lantern Jacket point names.  Keys are the
# compact (separator/case-insensitive) canonical names; values are extra
# compact aliases that may appear on an old board.  The matcher stays generic
# for any other project: exact canonical names always work.
ALIASES: dict[str, tuple[str, ...]] = {
    "neck": ("领口", "领窝", "领圈", "neckline"),
    "shoulder": ("肩点", "肩", "shoulderpoint"),
    "hip": ("臀点", "臀", "侧下点", "sidebottom", "hipoint"),
    "hem": ("下摆", "底边", "底摆", "hemline"),
    "side-curve": ("侧曲线", "侧缝曲线", "侧缝柄", "曲线柄", "侧柄",
                   "sidecurve", "sidecurvehandle", "sidehandle", "curvehandle"),
    "left": ("左点", "领左", "leftpoint"),
    "right": ("右点", "领右", "rightpoint"),
    "outer-left": ("外左点", "左外", "outerleft"),
    "outer-right": ("外右点", "右外", "outerright"),
    "roll": ("卷边柄", "翻卷柄", "卷边", "rollhandle"),
}

ROLE_VERTEX = ("vertex", "corner", "endpoint", "v", "顶点", "角", "端点", "拐点")
ROLE_CONTROL = ("control", "handle", "curve", "bezier", "quadratic", "c", "h",
                "柄", "曲线柄", "控制点", "曲线", "曲柄")

LABEL_KEYS = ("label", "name", "point", "id", "tag", "title", "mark",
              "名称", "标签", "点", "点名")
ROLE_KEYS = ("role", "kind", "type", "point_kind", "pointtype", "类别", "角色", "类型", "点类")
# Keys that name the *piece* of a coordinate row.  Generic "id"/"name" are
# point labels inside a row, so they are deliberately absent here.
PIECE_KEYS = ("piece", "piece_id", "pieceid", "piece_name", "piecename",
              "裁片", "裁片名", "片")
# Section headers may identify the piece with the generic id/name keys too.
SECTION_PIECE_KEYS = PIECE_KEYS + ("id", "name")
ROW_KEYS = ("records", "points", "rows", "coordinates", "entries", "measurements",
            "data", "坐标", "实测", "记录")
SIZE_KEYS = ("size", "target_size", "targetsize", "target", "尺码", "码")


@dataclass(frozen=True)
class BoardRecord:
    """One transcribed old-board coordinate row."""

    order: int
    piece: str
    label: str
    pos: Point
    role: str | None = None  # normalized "vertex" | "control" | None


@dataclass(frozen=True)
class Target:
    """A canonical point of one piece in the target size's resolved shape."""

    piece: str
    name: str
    pos: Point
    roles: frozenset[str]


@dataclass(frozen=True)
class RecheckItem:
    """One blocker: the size tier must be left as-is and this item re-measured."""

    code: str
    message: str
    piece: str | None = None
    point: str | None = None
    order: int | None = None
    label: str = ""
    candidates: tuple[tuple[str, float], ...] = ()
    measurements: tuple[tuple[int, str, Point], ...] = ()


@dataclass(frozen=True)
class Mapping:
    """A confident correspondence between one canonical point and its readings."""

    piece: str
    point: str
    records: tuple[BoardRecord, ...]
    value: Point
    method: str


@dataclass(frozen=True)
class Correspondence:
    """Per-record view of a successful merge, including the stored layer value."""

    piece: str
    point: str
    order: int
    label: str
    measured: Point
    method: str
    distance_to_current: float
    stored: Point


@dataclass(frozen=True)
class MergeOptions:
    conflict_tolerance: float = CONFLICT_TOLERANCE
    tie_margin: float = TIE_MARGIN
    geometric_tolerance: float = GEOMETRIC_TOLERANCE
    identity_radius: float = IDENTITY_RADIUS


@dataclass(frozen=True)
class MergeResult:
    ok: bool
    size: str
    project: Project
    correspondences: tuple[Correspondence, ...] = ()
    rechecks: tuple[RecheckItem, ...] = ()
    source: str = ""

    def report(self) -> str:
        return render_report(self)

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "size": self.size,
            "source": self.source,
            "correspondences": [
                {"piece": c.piece, "point": c.point, "order": c.order, "label": c.label,
                 "measured": list(c.measured), "method": c.method,
                 "distance_to_current": round(c.distance_to_current, 3),
                 "stored": list(c.stored)}
                for c in self.correspondences
            ],
            "rechecks": [
                {"code": r.code, "piece": r.piece, "point": r.point, "order": r.order,
                 "label": r.label, "message": r.message,
                 "candidates": [{"point": n, "distance": round(d, 3)} for n, d in r.candidates],
                 "measurements": [{"order": o, "label": l, "coord": list(p)}
                                  for o, l, p in r.measurements]}
                for r in self.rechecks
            ],
        }


def compact(text) -> str:
    """Case/separator-insensitive key for comparing transcribed names."""
    if text is None:
        return ""
    value = str(text).strip().lower()
    for ch in ("-", "_", " ", "　", "\t", ".", "/", "\\", "(", ")", "（", "）"):
        value = value.replace(ch, "")
    return value


_VERTEX_ROLE_KEYS = {compact(token) for token in ROLE_VERTEX}
_CONTROL_ROLE_KEYS = {compact(token) for token in ROLE_CONTROL}


def normalize_role(raw) -> str | None:
    if raw is None:
        return None
    key = compact(raw)
    if not key:
        return None
    if key in _CONTROL_ROLE_KEYS or "control" in key or "handle" in key \
            or "bezier" in key or "quadratic" in key or "柄" in key:
        return "control"
    if key in _VERTEX_ROLE_KEYS or "vertex" in key or "corner" in key \
            or "顶点" in key or "端点" in key:
        return "vertex"
    return None


def _first_key(raw: dict, keys: tuple[str, ...]):
    for key in keys:
        if key in raw and raw[key] not in (None, ""):
            return raw[key]
    lowered = {str(k).strip().lower(): v for k, v in raw.items()}
    for key in keys:
        value = lowered.get(key.lower())
        if value not in (None, ""):
            return value
    return None


def _coord_number(value, axis: str) -> float:
    """Coerce a hand-transcribed coordinate (JSON numbers or numeric strings)."""
    if isinstance(value, bool):
        raise ValueError(f"Old-board coordinate {axis} must be a number, got {value!r}")
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError as exc:
            raise ValueError(
                f"Old-board coordinate {axis} is not numeric: {value!r}") from exc
    raise ValueError(f"Old-board coordinate {axis} must be a number, got {value!r}")


def _coordinate_pair(raw) -> Point | None:
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        return vector((_coord_number(raw[0], "x"), _coord_number(raw[1], "y")),
                      "old-board coordinate")
    if isinstance(raw, dict):
        for key in ("coords", "coordinates", "coord", "xy", "position", "at", "point"):
            value = raw.get(key)
            if isinstance(value, (list, tuple)) and len(value) == 2:
                return vector((_coord_number(value[0], "x"),
                               _coord_number(value[1], "y")), "old-board coordinate")
        x = raw.get("x", raw.get("X", raw.get("px", raw.get("x_mm", raw.get("xmm")))))
        y = raw.get("y", raw.get("Y", raw.get("py", raw.get("y_mm", raw.get("ymm")))))
        if x is not None and y is not None:
            return vector((_coord_number(x, "x"), _coord_number(y, "y")),
                          "old-board coordinate")
    return None


def _record_from_row(row, piece_hint: str | None, order: int) -> BoardRecord:
    if isinstance(row, (list, tuple)):
        role_raw = None
        if len(row) == 3 and isinstance(row[0], str):
            label, coords = row[0], (row[1], row[2])
        elif len(row) == 4 and isinstance(row[0], str):
            label, coords, role_raw = row[0], (row[1], row[2]), row[3]
        elif len(row) == 2 and isinstance(row[0], str) and isinstance(row[1], (list, tuple)):
            label, coords = row[0], row[1]
        elif len(row) == 2:
            label, coords = "", row
        else:
            raise ValueError(f"Old-board row #{order + 1} must be [name, x, y], "
                            f"[name, x, y, role] or an object")
        pos = _coordinate_pair(coords)
        if pos is None:
            raise ValueError(f"Old-board row #{order + 1} has no valid x/y pair")
        return BoardRecord(order, piece_hint or "", str(label).strip(), pos,
                           normalize_role(role_raw))

    if not isinstance(row, dict):
        raise ValueError(f"Old-board row #{order + 1} is not a coordinate record")
    piece = _first_key(row, PIECE_KEYS) or piece_hint or ""
    label_raw = _first_key(row, LABEL_KEYS)
    label = label_raw if isinstance(label_raw, str) else ""
    role_raw = _first_key(row, ROLE_KEYS)
    pos = _coordinate_pair(row)
    if pos is None:
        raise ValueError(f"Old-board row #{order + 1} is missing an x/y coordinate pair")
    return BoardRecord(order, str(piece).strip(), label.strip(),
                       pos, normalize_role(role_raw))


def parse_board(raw) -> tuple[str | None, tuple[BoardRecord, ...]]:
    """Decode a normalized old-board document (JSON object or parsed CSV dict).

    Accepts a single-size sheet in several hand-transcribed shapes:
    ``{"size": "L", "pieces": [{"piece": "back", "records": [...]}]}``,
    ``{"size": "L", "pieces": {"back": [...]}}``, a flat
    ``{"points": [{"piece": "back", "name": ..., "x": ..., "y": ...}]}``
    or even a bare list of coordinate rows.
    """
    if isinstance(raw, (list, tuple)):
        raw = {"points": list(raw)}
    if not isinstance(raw, dict):
        raise ValueError("Old-board sheet must be a JSON object or a list of rows")
    size_raw = _first_key(raw, SIZE_KEYS)
    size = str(size_raw).strip() if size_raw is not None else None

    sections: list[tuple[str | None, list]] = []
    pieces = raw.get("pieces", raw.get("pieces_list"))
    if isinstance(pieces, list):
        for section in pieces:
            if isinstance(section, dict):
                hint = _first_key(section, SECTION_PIECE_KEYS)
                if size is None:
                    section_size = _first_key(section, SIZE_KEYS)
                    if section_size is not None:
                        size = str(section_size).strip()
                rows = None
                for key in ROW_KEYS:
                    if key in section and isinstance(section[key], list):
                        rows = section[key]
                        break
                if rows is None:
                    # The section itself may be a single coordinate row.
                    rows = [section]
                sections.append((str(hint).strip() if hint is not None else None, rows))
            elif isinstance(section, (list, tuple)):
                sections.append((None, list(section)))
            else:
                raise ValueError("Old-board pieces must be sections or coordinate rows")
    elif isinstance(pieces, dict):
        for hint, rows in pieces.items():
            if not isinstance(rows, list):
                raise ValueError(f"Old-board piece {hint!r} must contain a row list")
            sections.append((str(hint).strip(), rows))

    flat = raw.get("points", raw.get("records", raw.get("rows")))
    if isinstance(flat, list):
        sections.append((None, flat))

    if not sections or not any(rows for _, rows in sections):
        raise ValueError("Old-board sheet contains no coordinate rows")

    records: list[BoardRecord] = []
    order = 0
    for hint, rows in sections:
        for row in rows:
            records.append(_record_from_row(row, hint, order))
            order += 1
    if not records:
        raise ValueError("Old-board sheet contains no coordinate rows")
    return size, tuple(records)


def parse_csv_text(text: str) -> tuple[str | None, tuple[BoardRecord, ...]]:
    """Parse a hand-exported CSV/TSV table with a header row."""
    cleaned = text.lstrip("﻿")
    first_line = cleaned.splitlines()[0] if cleaned.splitlines() else ""
    dialect = "excel-tab" if "\t" in first_line else "excel"
    reader = csv.DictReader(io.StringIO(cleaned), dialect=dialect)
    if reader.fieldnames is None:
        raise ValueError("Old-board CSV needs a header row with piece,name,x,y columns")
    headers = [h.strip() for h in reader.fieldnames]
    normalized = {compact(h): h for h in headers}

    def column(*names: str) -> str | None:
        for name in names:
            if compact(name) in normalized:
                return normalized[compact(name)]
        for key, original in normalized.items():
            if any(compact(name) in key for name in names):
                return original
        return None

    piece_col = column("piece", "piece_id", "piece_name", "裁片", "片")
    label_col = column("label", "name", "point", "id", "名称", "点名", "标签")
    x_col = column("x", "px", "x_mm", "xmm", "坐标x")
    y_col = column("y", "py", "y_mm", "ymm", "坐标y")
    role_col = column("role", "kind", "type", "角色", "类型", "点类")
    size_col = column("size", "target_size", "尺码", "码")
    if not x_col or not y_col:
        raise ValueError("Old-board CSV needs x and y columns")
    raw_rows = []
    size = None
    for index, item in enumerate(reader):
        def cell(col):
            value = item.get(col) if col else None
            return value.strip() if isinstance(value, str) else value
        if size is None and size_col and cell(size_col):
            size = cell(size_col)
        row = {
            "piece": cell(piece_col) or "",
            "label": cell(label_col) or "",
            "x": _coerce_number(cell(x_col), index + 2, "x"),
            "y": _coerce_number(cell(y_col), index + 2, "y"),
        }
        if role_col:
            row["role"] = cell(role_col) or ""
        raw_rows.append(row)
    document = {"points": raw_rows}
    if size:
        document["size"] = size
    return parse_board(document)


def _coerce_number(value, line: int, axis: str) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    try:
        return float(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Old-board CSV line {line}: invalid {axis} coordinate {value!r}") from exc


def load_board(path: str | Path) -> tuple[str | None, tuple[BoardRecord, ...]]:
    """Load an old-board sheet from a ``.json`` or ``.csv`` file."""
    path = Path(path)
    text = path.read_text(encoding="utf-8-sig")
    suffix = path.suffix.lower()
    if suffix in (".csv", ".tsv", ".txt"):
        return parse_csv_text(text)
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        if suffix == ".json":
            raise ValueError(f"Malformed old-board JSON: {exc}") from exc
        return parse_csv_text(text)
    return parse_board(raw)


def _build_targets(project: Project, size: str) -> dict[str, list[Target]]:
    graded = resolve(project, size)
    targets: dict[str, list[Target]] = {}
    for piece_id, piece in project.pieces.items():
        vertex_names = {edge.start for edge in piece.edges} | {edge.end for edge in piece.edges}
        control_names = {edge.control for edge in piece.edges if edge.control}
        rows = []
        for name, pos in graded[piece_id].points.items():
            roles = set()
            if name in vertex_names:
                roles.add("vertex")
            if name in control_names:
                roles.add("control")
            if not roles:
                roles.add("vertex")  # every authored point otherwise belongs to the ring
            rows.append(Target(piece_id, name, pos, frozenset(roles)))
        targets[piece_id] = rows
    return targets


def _label_matches(label_key: str, target: Target, piece) -> str | None:
    """Return the match kind if the transcribed label identifies this target."""
    if not label_key:
        return None
    if label_key == compact(target.name):
        return "name"
    for alias in ALIASES.get(target.name, ()):
        if label_key == compact(alias):
            return "alias"
    # A label equal to an edge id points at that edge's vertices/handle.
    for edge in piece.edges:
        if label_key == compact(edge.id):
            names = {edge.start, edge.end}
            if edge.control:
                names.add(edge.control)
            if target.name in names:
                return "edge"
    return None


def _ranked(targets: list[Target], pos: Point) -> list[tuple[float, Target]]:
    return sorted(((math.dist(pos, t.pos), t) for t in targets),
                  key=lambda row: (row[0], row[1].name))


def _geometric_decision(record: BoardRecord, pool: list[Target],
                        options: MergeOptions) -> tuple[Target | None, RecheckItem | None, str]:
    """Assign a record with no decisive name using position alone."""
    if not pool:
        return None, RecheckItem(
            AMBIGUOUS_IDENTITY,
            f"第 {record.order + 1} 行（{record.piece} / “{record.label or '未命名'}”）"
            f"声明的点类型在 {record.piece} 上没有对应点，无法按实物身份对应；请重查该行的点类型与坐标。",
            piece=record.piece or None, order=record.order, label=record.label), "geometry"
    ranked = _ranked(pool, record.pos)
    d0, best = ranked[0]
    d1 = ranked[1][0] if len(ranked) > 1 else math.inf
    candidates = tuple((t.name, d) for d, t in ranked[:4])
    label_text = f"“{record.label}”" if record.label else "无名称"
    if d0 > options.geometric_tolerance:
        return None, RecheckItem(
            AMBIGUOUS_IDENTITY,
            f"{record.piece} 第 {record.order + 1} 行 {label_text} 坐标 "
            f"({record.pos[0]:g}, {record.pos[1]:g}) 距最近的点 {best.name} 仍有 {d0:.1f} mm"
            f"（阈值 {options.geometric_tolerance:g}），无法确定对应哪一个实物点；"
            f"请重查 {record.piece} 的该行坐标或所属裁片。",
            piece=record.piece, point=best.name, order=record.order, label=record.label,
            candidates=candidates), "geometry"
    if d1 - d0 < options.tie_margin:
        runner = ranked[1][1]
        return None, RecheckItem(
            AMBIGUOUS_IDENTITY,
            f"{record.piece} 第 {record.order + 1} 行 {label_text} 坐标 "
            f"({record.pos[0]:g}, {record.pos[1]:g}) 在 {best.name}（{d0:.1f} mm）与 "
            f"{runner.name}（{d1:.1f} mm）之间距离差仅 {d1 - d0:.1f} mm"
            f"（小于 {options.tie_margin:g} mm），同名两种点无法按位置区分；"
            f"请重查该行究竟是顶点还是曲线柄。",
            piece=record.piece, point=best.name, order=record.order, label=record.label,
            candidates=candidates), "geometry"
    return best, None, "geometry"


def _decide_record(record: BoardRecord, targets: list[Target], piece,
                   options: MergeOptions) -> tuple[Target | None, RecheckItem | None, str]:
    """Correspond one row to a canonical point by physical identity."""
    label_key = compact(record.label)
    role_ok = lambda target: record.role is None or record.role in target.roles

    name_hits = [(t, kind) for t in targets
                 if (kind := _label_matches(label_key, t, piece)) in ("name", "alias")]
    exact = [t for t, kind in name_hits if kind == "name"]
    alias = [t for t, kind in name_hits if kind == "alias"]

    # P1: the transcribed name is the canonical point name (or a known alias)
    # and the row's recorded kind agrees with that point's role.
    strong = exact if len(exact) == 1 else alias if len(alias) == 1 and not exact else []
    if len(strong) == 1 and role_ok(strong[0]):
        target = strong[0]
        named_distance = math.dist(record.pos, target.pos)
        # A coordinate sitting exactly on a *different* canonical position is
        # physical evidence that this same-named row is the other point
        # (the vertex/handle name collision the task warns about).
        physical = [(d, other) for d, other in _ranked(targets, record.pos)
                    if other.name != target.name and d <= options.identity_radius]
        if physical and named_distance > options.identity_radius:
            d_other, other = min(physical, key=lambda row: row[0])
            if role_ok(other):
                return other, None, "name-geometry"
        return target, None, "name" if exact else "alias"

    # The name points at one canonical point but the row's kind contradicts
    # its role: the label is the unreliable half; resolve by role + position.
    if len(exact) == 1 and not role_ok(exact[0]):
        pool = [t for t in targets if role_ok(t)]
        target, problem, method = _geometric_decision(record, pool or targets, options)
        if problem:
            return None, problem, method
        return target, None, "role-geometry"

    # P2: the label is an edge/feature name shared by its endpoints and handle.
    edge_hits = [t for t in targets if _label_matches(label_key, t, piece) == "edge"]
    if edge_hits:
        compatible = [t for t in edge_hits if role_ok(t)]
        pool = compatible or edge_hits
        if len(pool) == 1 and (record.role is None or compatible):
            return pool[0], None, "edge-role" if record.role else "edge"
        target, problem, method = _geometric_decision(record, pool, options)
        if problem:
            return None, problem, method
        return target, None, "edge-geometry"

    # P3: no usable name -- geometry and recorded kind decide.
    pool = [t for t in targets if role_ok(t)] if record.role else list(targets)
    target, problem, method = _geometric_decision(record, pool, options)
    if problem:
        return None, problem, method
    return target, None, method


def correspond(project: Project, document: tuple[str | None, tuple[BoardRecord, ...]],
               size: str, options: MergeOptions | None = None
               ) -> tuple[tuple[Mapping, ...], tuple[RecheckItem, ...]]:
    """Plan the correspondence for one size without touching the project."""
    options = options or MergeOptions()
    doc_size, records = document
    if doc_size is not None and compact(doc_size) != compact(size):
        raise ValueError(f"Old-board sheet is for size {doc_size!r}, not {size!r}")
    if size not in project.sizes:
        raise ValueError(f"Unknown size {size!r}")

    targets_by_piece = _build_targets(project, size)
    unknown_pieces = {r.piece for r in records if r.piece not in project.pieces}
    rechecks: list[RecheckItem] = []
    for pid in sorted(unknown_pieces):
        rows = [r for r in records if r.piece == pid]
        sample = rows[0]
        rechecks.append(RecheckItem(
            UNKNOWN_PIECE,
            f"旧板单据里的裁片 {pid!r} 在当前项目中不存在（涉及第 "
            f"{', '.join(str(r.order + 1) for r in rows[:8])} 行）；请核对裁片编号或先在项目中建立该裁片。",
            piece=pid, order=sample.order, label=sample.label))

    groups: dict[tuple[str, str], list[BoardRecord]] = {}
    methods: dict[tuple[str, str], set[str]] = {}
    for record in records:
        if record.piece not in project.pieces:
            continue
        targets = targets_by_piece[record.piece]
        target, problem, _method = _decide_record(
            record, targets, project.pieces[record.piece], options)
        if problem is not None:
            rechecks.append(problem)
            continue
        assert target is not None
        key = (record.piece, target.name)
        groups.setdefault(key, []).append(record)
        methods.setdefault(key, set()).add(_method)

    mappings: list[Mapping] = []
    for (pid, point_name), rows in sorted(groups.items()):
        key = (pid, point_name)
        coords = [r.pos for r in rows]
        spread = max(math.dist(a, b) for i, a in enumerate(coords) for b in coords[i + 1:]) \
            if len(coords) > 1 else 0.0
        if spread > options.conflict_tolerance:
            readings = tuple((r.order, r.label, r.pos) for r in sorted(rows, key=lambda r: r.order))
            detail = "、".join(
                f"第 {r.order + 1} 行“{r.label or '未命名'}”=({r.pos[0]:g}, {r.pos[1]:g})"
                for r in sorted(rows, key=lambda r: r.order))
            rechecks.append(RecheckItem(
                CONFLICTING_MEASUREMENT,
                f"{pid}/{point_name} 有 {len(rows)} 条相互冲突的实测：{detail}；"
                f"最大相差 {spread:.1f} mm（容差 {options.conflict_tolerance:g} mm）。"
                f"请重查 {pid} 裁片上 {point_name} 的实物坐标，确认唯一数值后再合入。",
                piece=pid, point=point_name, order=min(r.order for r in rows),
                label=rows[0].label, measurements=readings))
            continue
        value = (sum(p[0] for p in coords) / len(coords),
                 sum(p[1] for p in coords) / len(coords))
        method = "+".join(sorted(methods[key])) if len(methods[key]) > 1 else next(iter(methods[key]))
        mappings.append(Mapping(pid, point_name, tuple(sorted(rows, key=lambda r: r.order)),
                                value, method))
    mappings.sort(key=lambda m: (m.piece, m.point))
    return tuple(mappings), tuple(rechecks)


def merge_old_board(project: Project, raw, size: str | None = None,
                    options: MergeOptions | None = None, source: str = "") -> MergeResult:
    """Correspond and atomically merge one size's old-board measurements.

    ``raw`` is the parsed sheet document (dict); ``size`` overrides the size
    declared by the sheet.  On any ambiguity or conflict the returned result
    has ``ok=False`` and the *same* project is returned untouched.
    """
    document = parse_board(raw) if not isinstance(raw, tuple) else raw
    doc_size = document[0]
    if doc_size is not None:
        # The sheet itself identifies the one size its measurements belong to.
        target_size = str(doc_size)
        if size is not None and str(size) != target_size:
            raise ValueError(
                f"Old-board sheet is for size {target_size!r}, but size={size!r} was requested")
    else:
        if not size:
            raise ValueError("Old-board sheet must declare a size, or pass size= explicitly")
        target_size = str(size)
    mappings, rechecks = correspond(project, document, target_size, options)
    if rechecks:
        return MergeResult(False, target_size, project, (), rechecks, source)

    before = resolve(project, target_size)
    merged = project
    correspondences: list[Correspondence] = []
    for mapping in mappings:
        pid, point_name = mapping.piece, mapping.point
        measured = mapping.value
        current = before[pid].points[point_name]
        distance = math.dist(measured, current)
        if target_size == project.base:
            stored: Point = measured  # base layer stores absolute coordinates
        else:
            base_point = project.pieces[pid].points[point_name]
            stored = (measured[0] - base_point[0], measured[1] - base_point[1])
        merged = merged.edit_point(target_size, pid, point_name, stored)
        for record in mapping.records:
            correspondences.append(Correspondence(
                pid, point_name, record.order, record.label, record.pos,
                mapping.method, distance, stored))
    correspondences.sort(key=lambda c: (c.piece, c.point, c.order))
    return MergeResult(True, target_size, merged, tuple(correspondences), (), source)


def merge_old_board_file(project: Project, path: str | Path, size: str | None = None,
                         options: MergeOptions | None = None) -> MergeResult:
    """Load a sheet from disk and merge it into ``project``."""
    path = Path(path)
    document = load_board(path)
    return merge_old_board(project, document, size=size, options=options, source=path.name)


def render_report(result: MergeResult) -> str:
    """Human-readable Chinese report naming every correspondence/recheck item."""
    lines = ["旧板实测合入报告", f"尺码：{result.size}"
             + (f"（来源：{result.source}）" if result.source else "")]
    if result.ok:
        lines.append(f"结果：成功 —— {len({(c.piece, c.point) for c in result.correspondences})} "
                     f"个实物点按身份对应并写入该档；其他尺码保持不变。")
        lines.append("")
        lines.append("对应明细（与旧板行序无关）：")
        for c in result.correspondences:
            kind = {"name": "同名直配", "alias": "别名直配", "name-geometry": "同名/位置纠正",
                    "role-geometry": "按点类型+位置对应", "edge": "边名对应",
                    "edge-role": "边名+点类型对应", "edge-geometry": "边名+几何对应",
                    "geometry": "按实物位置对应"}.get(c.method, c.method)
            if result.size == result.project.base:
                stored_text = f"写入绝对坐标 ({c.stored[0]:g}, {c.stored[1]:g})"
            else:
                stored_text = f"写入相对基准 Δ=({c.stored[0]:g}, {c.stored[1]:g})"
            label = f"“{c.label}”" if c.label else "未命名行"
            lines.append(
                f"  ✓ {c.piece}/{c.point} ← 第 {c.order + 1} 行 {label} "
                f"实测 ({c.measured[0]:g}, {c.measured[1]:g}) · {kind} · "
                f"距原档位置 {c.distance_to_current:.1f} mm · {stored_text}")
        lines.append("")
        lines.append("下一步：在工作台选择该尺码即可继续改点；走尺（缝边走位/工位表、"
                     "Workroom 量尺）与导出的纸样 SVG 均使用合入后的形状。")
    else:
        lines.append("结果：未合入 —— 该档原样保留，项目未做任何修改。")
        lines.append(f"需要重查 {len(result.rechecks)} 项：")
        for index, item in enumerate(result.rechecks, 1):
            code = {"ambiguous_identity": "无法确定身份",
                    "conflicting_measurement": "实测相互冲突",
                    "unknown_piece": "裁片不存在"}.get(item.code, item.code)
            lines.append(f"  {index}. [{code}] {item.message}")
            if item.candidates:
                lines.append("       候选位置："
                             + "；".join(f"{name}({distance:.1f} mm)" for name, distance in item.candidates))
            if item.measurements:
                lines.append("       冲突读数："
                             + "；".join(f"第 {order + 1} 行 {label or '未命名'} "
                                        f"({pos[0]:g}, {pos[1]:g})"
                                        for order, label, pos in item.measurements))
        lines.append("")
        lines.append("请按上述条目重查旧板并更正单据后重新合入；在全部条目确定前，该尺码不会被改动。")
    return "\n".join(lines) + "\n"


def main(argv: tuple[str, ...] | None = None) -> int:
    """Command-line entry: merge one old-board sheet into a project JSON."""
    import argparse
    import sys

    parser = argparse.ArgumentParser(
        prog="python -m seamgrade.grade.old_board",
        description="Merge one existing size's old-board measurements into a SeamGrade project.")
    parser.add_argument("project", type=Path, help="SeamGrade project JSON")
    parser.add_argument("board", type=Path, help="Old-board sheet (.json/.csv/.tsv/.txt)")
    parser.add_argument("--size", help="Target size when the sheet does not declare one")
    parser.add_argument("--out", type=Path, help="Write the merged project JSON on success")
    parser.add_argument("--report", type=Path, help="Also write the Chinese report to this file")
    args = parser.parse_args(argv)

    try:
        project = load_project(args.project)
        result = merge_old_board_file(project, args.board, size=args.size)
    except (OSError, ValueError) as exc:
        print(f"Old-board merge failed: {exc}", file=sys.stderr)
        return 1

    report = result.report()
    if args.report:
        args.report.write_text(report, encoding="utf-8")
    else:
        sys.stdout.write(report)

    if not result.ok:
        return 2
    if args.out is not None:
        save_project(result.project, args.out)
        print(f"Merged {result.size} project written to {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
