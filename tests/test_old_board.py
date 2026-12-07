"""Tests for merging one existing size's old-board field measurements.

The old sheet is deliberately messy: rows are shuffled, a feature name is
shared by vertices and a curve handle, and one sheet carries a correction
large enough that name/role/geometry identity (not proximity to the current
layer) must decide the correspondence.
"""

import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

from seamgrade import model, patterns
from seamgrade.grade.geometry import resolve
from seamgrade.grade.old_board import (
    AMBIGUOUS_IDENTITY,
    CONFLICTING_MEASUREMENT,
    UNKNOWN_PIECE,
    MergeOptions,
    load_board,
    merge_old_board,
    merge_old_board_file,
)
from seamgrade.grade.tape import grade_matrix

SAMPLE = Path(__file__).resolve().parents[1] / "seamgrade" / "samples" / "lantern.json"
SAMPLE_BOARD = Path(__file__).resolve().parents[1] / "seamgrade" / "samples" / "old-board-L.json"
NS = {"s": "http://www.w3.org/2000/svg"}

CORRECTED_L = {
    "front": {
        "neck": (0.0, 0.0), "shoulder": (130.0, 0.0), "hip": (130.0, 174.0),
        "hem": (0.0, 174.0), "side-curve": (156.0, 87.0),
    },
    "back": {
        "shoulder": (0.0, 0.0), "neck": (109.0, 0.0), "hem": (109.0, 174.0),
        "hip": (0.0, 174.0), "side-curve": (-26.0, 87.0),
    },
    "collar": {
        "left": (0.0, 0.0), "right": (109.0, 0.0), "outer-right": (109.0, 36.0),
        "outer-left": (0.0, 36.0), "roll": (54.5, 50.0),
    },
}


class OldBoardMergeTests(unittest.TestCase):
    def setUp(self):
        self.project = model.load(SAMPLE)
        self.before_l = resolve(self.project, "L")
        self.before_s = resolve(self.project, "S")
        self.before_m = resolve(self.project, "M")

    def assert_size_shape(self, project, size, expected):
        graded = resolve(project, size)
        for piece, points in expected.items():
            for name, point in points.items():
                self.assertEqual(graded[piece].points[name], point,
                                 f"{size}/{piece}/{name}")

    def test_sample_sheet_merges_one_size_by_physical_identity(self):
        result = merge_old_board_file(self.project, SAMPLE_BOARD)
        self.assertTrue(result.ok, result.report())
        self.assertEqual(result.size, "L")
        self.assertEqual(result.source, SAMPLE_BOARD.name)
        # Every transcribed point lands on its physical identity, including the
        # 48 mm correction of the back curve handle reached via edge+role.
        self.assert_size_shape(result.project, "L", CORRECTED_L)
        methods = {(c.piece, c.point): c.method for c in result.correspondences}
        self.assertEqual(methods[("back", "side-curve")], "edge-role")
        self.assertEqual(methods[("back", "hip")], "edge-geometry")
        self.assertEqual(methods[("back", "shoulder")], "edge-geometry")
        self.assertIn("成功", result.report())
        self.assertIn("back/side-curve", result.report())
        # Only L changes: S and M resolve exactly as before.
        after_s = resolve(result.project, "S")
        after_m = resolve(result.project, "M")
        self.assertEqual({k: v.points for k, v in after_s.items()},
                         {k: v.points for k, v in self.before_s.items()})
        self.assertEqual({k: v.points for k, v in after_m.items()},
                         {k: v.points for k, v in self.before_m.items()})
        # The input project is never mutated.
        self.assertEqual(resolve(self.project, "L")["back"].points["side-curve"],
                         (-74.0, 87.0))
        # The report dict is JSON-serializable for a file/CLI consumer.
        json.dumps(result.to_dict(), ensure_ascii=False)

    def test_merged_shape_drives_walk_tape_and_svg(self):
        result = merge_old_board_file(self.project, SAMPLE_BOARD)
        self.assertTrue(result.ok, result.report())
        proof = patterns.prepare(result.project, "L")
        self.assertFalse(proof.issues)
        walk = proof.walks["body-side"]
        self.assertTrue(walk.fits, f"{walk.left_length:.2f} / {walk.right_length:.2f}")
        self.assertAlmostEqual(walk.difference, 0.0, places=6)
        self.assertTrue(proof.walks["collar"].fits)

        tape_set = {"name": "back side tape", "lines": [{
            "id": "back-side", "name": "Back side edge", "piece": "back",
            "kind": "edge", "first": "side", "last": "", "target": 0, "tolerance": 0}]}
        matrix = grade_matrix(result.project, tape_set, "L")
        measured = matrix["tape"][0]["measured"]
        # body-side's right side is back/side, the same trace the tape card reads.
        self.assertEqual(walk.match.right.piece, "back")
        self.assertAlmostEqual(measured, walk.right_length, places=6)
        before_matrix = grade_matrix(self.project, tape_set, "L")
        self.assertGreater(abs(before_matrix["tape"][0]["measured"] - measured), 10)

        sheet = ET.fromstring(patterns.svg(proof))
        back = sheet.find("s:g[@data-piece='back']", NS)
        self.assertEqual(back.attrib["data-size"], "L")
        path_d = back.find("s:path", NS).attrib["d"]
        self.assertIn("Q -26,87 0,0", path_d)
        self.assertEqual(len(sheet.findall("s:g[@data-size='L']", NS)), 3)

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "merged-L.json"
            model.save(result.project, path)
            reopened = model.load(path)
        self.assertEqual(reopened, result.project)
        self.assertTrue(patterns.prepare(reopened, "L").walks["body-side"].fits)

    def test_shuffled_rows_and_shared_edge_name_map_without_order(self):
        # Same three physical points, listed in a different order and all
        # carrying the feature name "side"; role + position disambiguate.
        doc = {"size": "L", "pieces": [{"piece": "back", "records": [
            {"label": "side", "role": "vertex", "x": 0, "y": 0},
            {"label": "side", "role": "control", "x": -26, "y": 87},
            {"label": "side", "role": "vertex", "x": 0, "y": 174},
        ]}]}
        result = merge_old_board(self.project, doc)
        self.assertTrue(result.ok, result.report())
        graded = resolve(result.project, "L")["back"].points
        self.assertEqual(graded["shoulder"], (0.0, 0.0))
        self.assertEqual(graded["hip"], (0.0, 174.0))
        self.assertEqual(graded["side-curve"], (-26.0, 87.0))
        self.assertTrue(patterns.prepare(result.project, "L").walks["body-side"].fits)

    def test_same_named_vertex_and_handle_collision_resolves_by_position(self):
        # Two rows share the canonical handle name; one coordinate is actually
        # the hip vertex position and must be claimed by that physical point.
        doc = {"size": "L", "pieces": [{"piece": "back", "records": [
            {"label": "side-curve", "x": 0, "y": 174},
            {"label": "side-curve", "x": -26, "y": 87},
        ]}]}
        result = merge_old_board(self.project, doc)
        self.assertTrue(result.ok, result.report())
        by_point = {(c.piece, c.point): c for c in result.correspondences}
        self.assertEqual(by_point[("back", "hip")].measured, (0.0, 174.0))
        self.assertEqual(by_point[("back", "hip")].method, "name-geometry")
        self.assertEqual(by_point[("back", "side-curve")].measured, (-26.0, 87.0))
        self.assertEqual(by_point[("back", "side-curve")].method, "name")

    def test_conflicting_duplicate_readings_block_the_whole_size(self):
        doc = {"size": "L", "pieces": [{"piece": "back", "records": [
            {"label": "side-curve", "x": -74, "y": 87},
            {"label": "side-curve", "x": -26, "y": 87},
        ]}]}
        result = merge_old_board(self.project, doc)
        self.assertFalse(result.ok)
        self.assertIs(result.project, self.project)
        self.assertEqual(len(result.rechecks), 1)
        item = result.rechecks[0]
        self.assertEqual(item.code, CONFLICTING_MEASUREMENT)
        self.assertEqual((item.piece, item.point), ("back", "side-curve"))
        positions = [position for _, _, position in item.measurements]
        spread = max(math.dist(a, b) for i, a in enumerate(positions)
                     for b in positions[i + 1:])
        self.assertAlmostEqual(spread, 48.0)
        report = result.report()
        self.assertIn("未合入", report)
        self.assertIn("back/side-curve", report)
        self.assertIn("重查", report)
        self.assertIn("-74", report)
        self.assertIn("-26", report)
        # The tier is byte-for-byte the original geometry and deltas.
        self.assertEqual(resolve(result.project, "L")["back"].points["side-curve"],
                         (-74.0, 87.0))
        self.assertEqual(result.project.deltas["L"]["back"]["side-curve"], (-48.0, 7.0))

    def test_ambiguous_position_between_two_points_blocks_and_names_candidates(self):
        doc = {"size": "L", "pieces": [{"piece": "collar", "records": [
            {"label": "", "x": 109, "y": 18},
        ]}]}
        result = merge_old_board(self.project, doc)
        self.assertFalse(result.ok)
        self.assertIs(result.project, self.project)
        item = result.rechecks[0]
        self.assertEqual(item.code, AMBIGUOUS_IDENTITY)
        self.assertEqual(item.piece, "collar")
        names = {name for name, _ in item.candidates}
        self.assertTrue({"right", "outer-right"} <= names)
        self.assertIn("无法确定", result.report())
        self.assertEqual(resolve(result.project, "L")["collar"].points["right"],
                         (109.0, 0.0))

    def test_unknown_piece_is_a_recheck_item_not_a_crash(self):
        doc = {"size": "L", "pieces": [{"piece": "breeches", "records": [
            {"name": "knee", "x": 10, "y": 10},
        ]}]}
        result = merge_old_board(self.project, doc)
        self.assertFalse(result.ok)
        self.assertEqual(result.rechecks[0].code, UNKNOWN_PIECE)
        self.assertEqual(result.rechecks[0].piece, "breeches")
        self.assertIn("breeches", result.report())

    def test_agreeing_duplicate_readings_form_one_consensus(self):
        doc = {"size": "L", "pieces": [{"piece": "back", "records": [
            {"label": "neck", "x": 109, "y": 0},
            {"label": "neck", "x": 109.4, "y": 0.2},
        ]}]}
        result = merge_old_board(self.project, doc,
                                 options=MergeOptions(conflict_tolerance=1.0))
        self.assertTrue(result.ok, result.report())
        neck = [c for c in result.correspondences if c.point == "neck"]
        self.assertEqual(len(neck), 2)
        graded = resolve(result.project, "L")["back"].points["neck"]
        self.assertAlmostEqual(graded[0], 109.2)
        self.assertAlmostEqual(graded[1], 0.1)

    def test_chinese_alias_and_large_correction_still_identity_matched(self):
        doc = {"size": "L", "pieces": [{"piece": "back", "records": [
            {"label": "侧曲线", "x": -26, "y": 87},
        ]}]}
        result = merge_old_board(self.project, doc)
        self.assertTrue(result.ok, result.report())
        corr = result.correspondences[0]
        self.assertEqual((corr.piece, corr.point), ("back", "side-curve"))
        self.assertEqual(corr.method, "alias")
        self.assertEqual(resolve(result.project, "L")["back"].points["side-curve"],
                         (-26.0, 87.0))

    def test_base_size_merge_stores_absolute_coordinates_and_keeps_editable(self):
        doc = {"size": "M", "pieces": [{"piece": "front", "records": [
            {"label": "hem", "x": 4, "y": 160},
        ]}]}
        result = merge_old_board(self.project, doc)
        self.assertTrue(result.ok, result.report())
        self.assertEqual(result.project.pieces["front"].points["hem"], (4.0, 160.0))
        stored = result.correspondences[0].stored
        self.assertEqual(stored, (4.0, 160.0))
        # The existing workbench edit path still works on the merged size.
        edited = result.project.edit_point("M", "front", "hem", (6, 161))
        self.assertEqual(edited.pieces["front"].points["hem"], (6.0, 161.0))

    def test_merge_then_further_workbench_edits_chain(self):
        result = merge_old_board_file(self.project, SAMPLE_BOARD)
        self.assertTrue(result.ok)
        # Workbench Apply for a non-base size writes a new delta on top.
        revised = result.project.edit_point("L", "back", "side-curve", (2, 7))
        graded = resolve(revised, "L")["back"].points
        self.assertEqual(graded["side-curve"], (-24.0, 87.0))
        # Other merged points survive the later edit.
        self.assertEqual(graded["neck"], (109.0, 0.0))
        # Other sizes keep their own layers untouched (S back handle is -26,74).
        self.assertEqual(resolve(revised, "S")["back"].points["side-curve"],
                         (-26.0, 74.0))

    def test_csv_sheet_loads_and_merges(self):
        csv_text = (
            "piece,label,role,x,y\n"
            "back,side,control,-26,87\n"
            "back,side,vertex,0,174\n"
            "back,side,vertex,0,0\n"
            "back,neck,,109,0\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "old-board-L.csv"
            path.write_text(csv_text, encoding="utf-8")
            loaded_size, records = load_board(path)
            self.assertEqual(loaded_size, None)  # CSV has no size column value...
            # The CSV header here has no size column; pass the existing size.
            result = merge_old_board_file(self.project, path, size="L")
        self.assertTrue(result.ok, result.report())
        points = resolve(result.project, "L")["back"].points
        self.assertEqual(points["side-curve"], (-26.0, 87.0))
        self.assertEqual(points["hip"], (0.0, 174.0))

    def test_csv_with_size_column(self):
        csv_text = (
            "size,piece,name,x,y,role\n"
            "L,back,side-curve,-26,87,control\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "board.csv"
            path.write_text(csv_text, encoding="utf-8")
            size, records = load_board(path)
            self.assertEqual(size, "L")
            result = merge_old_board_file(self.project, path)
        self.assertTrue(result.ok, result.report())
        self.assertEqual(resolve(result.project, "L")["back"].points["side-curve"],
                         (-26.0, 87.0))

    def test_size_contracts_are_enforced(self):
        one_back_row = [{"piece": "back", "records": [
            {"name": "neck", "x": 109, "y": 0}]}]
        # Sheet declares L; an explicit conflicting size is refused.
        with self.assertRaisesRegex(ValueError, "for size 'L'"):
            merge_old_board(self.project, {"size": "L", "pieces": one_back_row}, size="S")
        # A sheet with no size and no requested size is a usage error.
        with self.assertRaisesRegex(ValueError, "declare a size"):
            merge_old_board(self.project, {"pieces": one_back_row})
        # Unknown target size is rejected by correspondence.
        with self.assertRaisesRegex(ValueError, "Unknown size"):
            merge_old_board(self.project, {"size": "XL", "pieces": one_back_row})

    def test_bare_row_list_and_string_coordinates_are_accepted(self):
        # A sheet may be a bare list of rows and hand-typed numbers may be strings.
        doc = [
            {"piece": "back", "label": "side", "role": "control", "x": "-26", "y": "87"},
            {"piece": "back", "label": "side", "role": "vertex", "x": 0, "y": 174},
        ]
        result = merge_old_board(self.project, doc, size="L")
        self.assertTrue(result.ok, result.report())
        points = resolve(result.project, "L")["back"].points
        self.assertEqual(points["side-curve"], (-26.0, 87.0))
        self.assertEqual(points["hip"], (0.0, 174.0))

    def test_array_rows_with_role_use_section_piece_hint(self):
        doc = {"size": "L", "pieces": [{"piece": "back", "records": [
            ["side", -26, 87, "control"],
            ["side", 0, 174, "vertex"],
            ["side", 0, 0, "vertex"],
        ]}]}
        result = merge_old_board(self.project, doc)
        self.assertTrue(result.ok, result.report())
        points = resolve(result.project, "L")["back"].points
        self.assertEqual(points["side-curve"], (-26.0, 87.0))
        self.assertEqual(points["hip"], (0.0, 174.0))
        self.assertEqual(points["shoulder"], (0.0, 0.0))

    def test_size_can_be_declared_on_the_piece_section(self):
        doc = {"pieces": [{"piece": "back", "size": "L", "records": [
            {"name": "neck", "x": 109, "y": 0}]}]}
        result = merge_old_board(self.project, doc)
        self.assertTrue(result.ok, result.report())
        self.assertEqual(result.size, "L")
        self.assertEqual(resolve(result.project, "L")["back"].points["neck"], (109.0, 0.0))

    def test_cli_merge_success_and_blocked_exit_codes(self):
        repo_root = Path(__file__).resolve().parents[1]
        env = dict(os.environ, PYTHONPATH=str(repo_root) + os.pathsep + os.environ.get("PYTHONPATH", ""))
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            out_project = directory / "merged.json"
            out_report = directory / "report.txt"
            ok = subprocess.run(
                [sys.executable, "-B", "-m", "seamgrade.grade.old_board",
                 str(SAMPLE), str(SAMPLE_BOARD), "--out", str(out_project),
                 "--report", str(out_report)],
                cwd=repo_root, env=env, capture_output=True, text=True, timeout=120)
            self.assertEqual(ok.returncode, 0, ok.stderr + ok.stdout)
            self.assertIn("成功", out_report.read_text(encoding="utf-8"))
            merged = model.load(out_project)
            self.assertEqual(resolve(merged, "L")["back"].points["side-curve"], (-26.0, 87.0))

            conflict = directory / "conflict.json"
            conflict.write_text(json.dumps({"size": "L", "pieces": [{"piece": "back", "records": [
                {"label": "side-curve", "x": -74, "y": 87},
                {"label": "side-curve", "x": -26, "y": 87}]}]}), encoding="utf-8")
            blocked = subprocess.run(
                [sys.executable, "-B", "-m", "seamgrade.grade.old_board",
                 str(SAMPLE), str(conflict)],
                cwd=repo_root, env=env, capture_output=True, text=True, timeout=120)
            self.assertEqual(blocked.returncode, 2)
            self.assertIn("未合入", blocked.stdout)
            self.assertIn("实测相互冲突", blocked.stdout)
            self.assertIn("重查", blocked.stdout)

    def test_malformed_sheets_raise_value_error(self):
        with self.assertRaises(ValueError):
            merge_old_board(self.project, {"nope": True})
        with self.assertRaises(ValueError):
            merge_old_board(self.project, {"size": "L", "pieces": [
                {"piece": "back", "records": [{"name": "neck"}]}]})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_board(path)


if __name__ == "__main__":
    unittest.main()
