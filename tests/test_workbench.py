from dataclasses import replace
import math
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

from seamgrade import cutting, grading, model, patterns, walking


SAMPLE = Path(__file__).resolve().parents[1] / "seamgrade" / "samples" / "lantern.json"
NS = {"s": "http://www.w3.org/2000/svg"}


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        self.project = model.load(SAMPLE)

    def test_grading_offsets_are_absolute_and_points_are_shared(self):
        base = grading.resolve(self.project, "M")
        small = grading.resolve(self.project, "S")
        large = grading.resolve(self.project, "L")
        self.assertEqual(base["front"].points["hip"], (120, 160))
        self.assertEqual(small["front"].points["hip"], (112, 148))
        self.assertEqual(large["front"].points["hip"], (130, 174))
        self.assertEqual(large["front"].traces["side"].points[-1],
                         large["front"].traces["hem"].points[0])
        self.assertEqual(large["front"].points["side-curve"], (156, 87))

    def test_walk_uses_direction_for_stations_and_cursor(self):
        proof = patterns.prepare(self.project, "M")
        result = proof.walks["body-side"]
        self.assertTrue(result.fits)
        self.assertGreater(result.left_length, 160)
        self.assertAlmostEqual(result.stations[0].left, result.left_length * .28)
        self.assertAlmostEqual(result.stations[0].difference, 0)
        self.assertEqual(walking.walk_positions(result.match, proof.pieces, 0),
                         ((120, 0), (0, 0)))
        direct = walking.compare(replace(result.match, reverse=False), proof.pieces)
        self.assertAlmostEqual(direct.difference, 0)
        self.assertFalse(direct.fits)
        self.assertGreater(direct.stations[0].difference, 65)

    def test_size_specific_mismatch_can_be_corrected_without_affecting_small(self):
        large = patterns.prepare(self.project, "L")
        self.assertFalse(large.walks["body-side"].fits)
        self.assertTrue(large.walks["collar"].fits)
        self.assertGreater(large.walks["body-side"].difference, 5)
        corrected = self.project.edit_point("L", "back", "side-curve", (0, 7))
        self.assertTrue(patterns.prepare(corrected, "L").walks["body-side"].fits)
        self.assertEqual(grading.resolve(self.project, "S"), grading.resolve(corrected, "S"))

    def test_straight_allowance_and_notch_have_physical_distances(self):
        proof = patterns.prepare(self.project, "M")
        self.assertFalse(proof.issues)
        cut = proof.cuts["back"]
        notch = next(item for item in cut.notches if item.name == "Collar stay")
        self.assertAlmostEqual(notch.stitch_point[0], 42)
        self.assertAlmostEqual(notch.rim[0], 42)
        self.assertAlmostEqual(notch.rim[1], -10)
        self.assertAlmostEqual(math.dist(notch.tip, notch.rim), 3)

    def test_mirrored_ring_gets_outward_allowance(self):
        base = self.project.pieces["back"]
        reflected = replace(base, points={name: (-x, y) for name, (x, y) in base.points.items()})
        project = replace(self.project, pieces={**self.project.pieces, "back": reflected})
        back = grading.resolve(project, "M")["back"]
        self.assertLess(cutting.signed_area(back.ring()), 0)
        cut = cutting.build(back)
        self.assertEqual(cut.contour[1], (-110, -10))

    def test_export_contains_actual_geometry_and_warning_for_selected_size(self):
        root = ET.fromstring(patterns.svg(patterns.prepare(self.project, "L")))
        view_box = root.attrib["viewBox"].split()
        self.assertEqual(root.attrib["width"], view_box[2] + "mm")
        self.assertEqual(root.attrib["height"], view_box[3] + "mm")
        scale = root.find("s:line[@class='scale-reference']", NS)
        self.assertEqual(float(scale.attrib["x2"]) - float(scale.attrib["x1"]), 100)
        self.assertIn("REVIEW 1", root.find("s:text", NS).text)
        front = root.find("s:g[@data-piece='front']", NS)
        self.assertEqual(front.attrib["data-size"], "L")
        self.assertIn("Q 156,87 130,174", front.find("s:path", NS).attrib["d"])
        self.assertEqual(len(front.findall("s:polyline[@class='notch']", NS)), 2)

    def test_invalid_geometry_cannot_replace_existing_export(self):
        project = self.project.edit_point("M", "front", "shoulder", (0, 0))
        proof = patterns.prepare(project, "M")
        self.assertIn("front", proof.issues)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pattern.svg"
            path.write_text("prior export", encoding="utf-8")
            with self.assertRaises(cutting.CutError):
                patterns.export(proof, path)
            self.assertEqual(path.read_text(encoding="utf-8"), "prior export")

    def test_save_reopen_keeps_changed_direction_and_offset(self):
        project = self.project.edit_point("L", "back", "side-curve", (0, 7))
        changed = replace(project.matches[0], reverse=False, tolerance=0.5)
        project = project.edit_match(changed)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fitting.json"
            model.save(project, path)
            stored = model.load(path)
        self.assertEqual(stored, project)
        self.assertFalse(patterns.prepare(stored, "L").walks["body-side"].fits)

    def test_bad_pair_is_rejected(self):
        row = self.project.matches[0]
        with self.assertRaisesRegex(ValueError, "different pieces"):
            self.project.edit_match(replace(row, left=row.right))
