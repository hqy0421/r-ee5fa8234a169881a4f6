"""Tape measurements and contour summaries on the exact graded sewing geometry."""

import math

from seamgrade.design.work_values import identity, indexed, line, many, object_fields, quantity
from seamgrade.fabrication.cutting import signed_area
from seamgrade.grade.geometry import resolve


TAPE_KINDS = ("direct", "horizontal", "vertical", "edge", "extent-width", "extent-height")


def measurement_card(raw, project):
    object_fields(raw, "id name piece kind first last target tolerance", "Tape line")
    code = identity(raw["id"], "Tape ID")
    name = line(raw["name"], 64, "Tape name")
    piece_name = raw["piece"]
    if not isinstance(piece_name, str) or piece_name not in project.pieces:
        raise ValueError("A tape line references an unknown piece.")
    piece = project.pieces[piece_name]
    kind = raw["kind"]
    if kind not in TAPE_KINDS:
        raise ValueError("Choose a supported tape line type.")
    first, last = raw["first"], raw["last"]
    labels = {edge.id for edge in piece.edges}
    if kind == "edge" and (not isinstance(first, str) or first not in labels or last):
        raise ValueError("Edge length needs one existing edge.")
    if kind in ("direct", "horizontal", "vertical") and (
        not isinstance(first, str) or not isinstance(last, str) or first not in piece.points or last not in piece.points or first == last
    ):
        raise ValueError("A point measurement needs two distinct known handles.")
    if kind.startswith("extent") and (first or last):
        raise ValueError("An extent runs across the whole sewing outline.")
    goal = quantity(raw["target"], 0, 10_000, "Target length")
    tolerance = quantity(raw["tolerance"], 0, 250, "Allowed departure")
    return {"id": code, "name": name, "piece": piece_name, "kind": kind, "first": first,
            "last": last, "target": goal, "tolerance": tolerance}


def tape_config(raw, project):
    object_fields(raw, "name lines", "Tape set")
    pointer = line(raw["name"], 65, "Tape set name")
    records = [measurement_card(value, project) for value in many(raw["lines"], 48, "Tape lines")]
    return {"name": pointer, "lines": list(indexed(records).values())}


def tape_defaults(project):
    sets = []
    for sequence, piece in enumerate(project.pieces.values(), 1):
        sets.append({"id": "width-" + str(sequence), "name": piece.name + " seam width", "piece": piece.id,
                     "kind": "extent-width", "first": "", "last": "", "target": 0, "tolerance": 0})
        sets.append({"id": "edge-" + str(sequence), "name": piece.name + " first edge", "piece": piece.id,
                     "kind": "edge", "first": piece.edges[0].id, "last": "", "target": 0, "tolerance": 0})
    return {"name": project.name + " tape check", "lines": sets[:48]}


def _extent(graded, component):
    curve = graded.ring()
    start = min(curve, key=lambda row: row[component])
    stop = max(curve, key=lambda row: row[component])
    end = (start[0], stop[1]) if component else (stop[0], start[1])
    return stop[component] - start[component], (start, end)


def measure_once(graded, row):
    kind = row["kind"]
    if kind == "edge":
        trace = graded.traces[row["first"]]
        return trace.length, trace.points
    if kind.startswith("extent"):
        return _extent(graded, kind == "extent-height")
    a, b = graded.points[row["first"]], graded.points[row["last"]]
    if kind == "horizontal":
        return abs(b[0] - a[0]), (a, (b[0], a[1]))
    if kind == "vertical":
        return abs(b[1] - a[1]), (a, (a[0], b[1]))
    return math.dist(a, b), (a, b)


def shape_summary(graded):
    ring = graded.ring()
    edges = tuple({"edge": edge.id, "length": graded.traces[edge.id].length,
                   "curved": edge.control is not None, "start": edge.start, "end": edge.end}
                  for edge in graded.piece.edges)
    return {"name": graded.piece.name, "area": abs(signed_area(ring)),
            "perimeter": sum(row["length"] for row in edges), "width": _extent(graded, 0)[0],
            "height": _extent(graded, 1)[0], "ring": ring, "edges": edges,
            "controls": len(graded.points), "notches": len(graded.piece.notches)}


def grade_matrix(project, raw, size):
    settings = tape_config(raw, project)
    chosen = resolve(project, size)
    shapes = {key:shape_summary(value) for key,value in chosen.items()}
    rows = []
    for card in settings["lines"]:
        measured, draw = measure_once(chosen[card["piece"]], card)
        target = card["target"]
        delta = measured-target
        state = "Reference only" if not target else "In band" if abs(delta) <= card["tolerance"] + 1e-9 else "Recheck"
        rows.append({**card,"measured":measured,"delta":delta if target else None,"path":draw,"status":state})
    return {"size":size,"name":settings["name"],"shapes":shapes,"tape":rows,
            "check":sum(row["status"]=="Recheck" for row in rows)}


def compare_sizes(project, raw, sizes):
    if len(sizes)!=len(set(sizes)) or not sizes or len(sizes)>12:
        raise ValueError("Select up to 12 unique existing sizes.")
    lookups = [grade_matrix(project,raw,size) for size in sizes]
    values = {}
    for model in lookups:
        for row in model["tape"]:
            key = row["id"]
            value = values.setdefault(key,{"id": key,"name":row["name"],"piece":row["piece"],"entries":[]})
            value["entries"].append({"size":model["size"],"measured":row["measured"],"status":row["status"]})
    for row in values.values():
        measured = [entry["measured"] for entry in row["entries"]]
        row["span"] = max(measured)-min(measured)
    return {"sizes":sizes,"rows":list(values.values())}
