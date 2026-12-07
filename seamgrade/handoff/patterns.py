"""Prepare a size proof and write a true-scale SVG cutting sheet."""

from dataclasses import dataclass
from pathlib import Path
import xml.etree.ElementTree as ET

from seamgrade import cutting, grading, walking
from seamgrade.model import Point, Project, write_text


@dataclass(frozen=True)
class Proof:
    project: Project
    size: str
    pieces: dict[str, grading.GradedPiece]
    cuts: dict[str, cutting.CutPiece]
    issues: dict[str, str]
    walks: dict[str, walking.Walk]


def prepare(project: Project, size: str) -> Proof:
    pieces = grading.resolve(project, size)
    cuts, issues = {}, {}
    for key, piece in pieces.items():
        try:
            cuts[key] = cutting.build(piece)
        except cutting.CutError as exc:
            issues[key] = str(exc)
    walks = {row.id: walking.compare(row, pieces) for row in project.matches}
    return Proof(project, size, pieces, cuts, issues, walks)


def bounds(points):
    xs, ys = zip(*points)
    return min(xs), min(ys), max(xs), max(ys)


def arrange(proof):
    """Return preview/output placements, using sewing geometry for invalid pieces."""
    gap, top = 18, 32
    x, bottom = gap, top
    offsets = {}
    for key, piece in proof.pieces.items():
        shape = proof.cuts[key].contour if key in proof.cuts else tuple(piece.points.values())
        left, upper, right, lower = bounds(shape)
        offsets[key] = x - left, top - upper
        x += max(70, right - left) + gap
        bottom = max(bottom, top + lower - upper)
    return offsets, max(x, 150), bottom + 38


def fmt(value: float) -> str:
    return f"{value:.6f}".rstrip("0").rstrip(".") or "0"


def pairs(points):
    return " ".join(f"{fmt(x)},{fmt(y)}" for x, y in points)


def curve_path(graded):
    edges = graded.piece.edges
    points = graded.points
    steps = [f"M {pairs([points[edges[0].start]])}"]
    for edge in edges:
        end = points[edge.end]
        if edge.control:
            steps.append(f"Q {pairs([points[edge.control], end])}")
        else:
            steps.append(f"L {pairs([end])}")
    return " ".join([*steps, "Z"])


def text_at(parent, x, y, value, size=4):
    ET.SubElement(parent, "text", x=fmt(x), y=fmt(y), fill="#172c37",
                  **{"font-size": str(size), "font-family": "sans-serif"}).text = value


def svg(proof: Proof) -> str:
    if proof.issues:
        invalid = ", ".join(f"{key}: {issue}" for key, issue in proof.issues.items())
        raise cutting.CutError(invalid)
    offsets, width, height = arrange(proof)
    root = ET.Element("svg", xmlns="http://www.w3.org/2000/svg",
                      width=f"{fmt(width)}mm", height=f"{fmt(height)}mm",
                      viewBox=f"0 0 {fmt(width)} {fmt(height)}")
    ET.SubElement(root, "title").text = f"{proof.project.name} / {proof.size}"
    review = ET.SubElement(root, "desc")
    review.text = "; ".join(
        f"{item.match.name} ({'reverse' if item.match.reverse else 'same'}): "
        f"{'match' if item.fits else 'review'}, {item.difference:+.2f} mm"
        for item in proof.walks.values())
    warnings = sum(not walk.fits for walk in proof.walks.values())
    status = f" — REVIEW {warnings} seam(s)" if warnings else ""
    text_at(root, 18, 12, f"{proof.project.name} / {proof.size}{status}", 5)

    for key, cut in proof.cuts.items():
        dx, dy = offsets[key]
        group = ET.SubElement(root, "g", {"data-piece": key,
                                         "data-size": proof.size,
                                         "transform": f"translate({fmt(dx)} {fmt(dy)})"})
        x0, y0, _, _ = bounds(cut.contour)
        text_at(group, x0, y0 - 4, f"{cut.graded.piece.name} / {proof.size}")
        ET.SubElement(group, "polygon", {"class": "cut", "points": pairs(cut.contour),
                                         "fill": "none", "stroke": "#172c37", "stroke-width": ".35"})
        ET.SubElement(group, "path", {"class": "sew", "d": curve_path(cut.graded),
                                      "fill": "none", "stroke": "#527da0",
                                      "stroke-width": ".24", "stroke-dasharray": "3 2"})
        for notch in cut.notches:
            ET.SubElement(group, "polyline", {
                "class": "notch", "data-edge": notch.edge, "data-name": notch.name,
                "points": pairs([notch.tip, notch.rim]), "fill": "none",
                "stroke": "#8d402d", "stroke-width": ".4"})
            x, y = notch.stitch_point
            text_at(group, x + 2, y - 2, notch.name, 3)
    ET.SubElement(root, "line", {"class": "scale-reference",
                                 "x1": "18", "x2": "118",
                                 "y1": fmt(height - 20), "y2": fmt(height - 20),
                                 "stroke": "#172c37", "stroke-width": ".35"})
    text_at(root, 18, height - 14, "100 mm / Print at actual size")
    return ET.tostring(root, encoding="unicode", xml_declaration=True) + "\n"


def export(proof: Proof, path: Path):
    write_text(path, svg(proof))
