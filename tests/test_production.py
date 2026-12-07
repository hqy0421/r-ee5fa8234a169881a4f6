import copy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

from seamgrade import model,patterns
from seamgrade.desk import SAMPLE
from seamgrade.design.kits import fit_kits,new_kit_list
from seamgrade.design.workroom import cloth_defaults,deserialize,store_workroom
from seamgrade.fabrication.markers import check_marker,place_patterns
from seamgrade.fabrication.print_grid import prepare_print,registration_lines
from seamgrade.fabrication.remnants import initial_remnants,remainder_report
from seamgrade.fabrication.swatches import relaxed_board,shrink_estimate,swatch_defaults
from seamgrade.fit.measurement_check import default_fit,fit_view
from seamgrade.fit.operations import assembly_forecast,sewing_defaults
from seamgrade.grade.tape import compare_sizes,grade_matrix,tape_defaults
from seamgrade.handoff.kit_labels import tag_page
from seamgrade.handoff.print_pages import print_deck,tile_vector
from seamgrade.handoff.work_sheets import marker_svg


class WorkroomTests(unittest.TestCase):
    def setUp(self):
        self.project=model.load(SAMPLE)
        self.cloth=cloth_defaults(self.project,"M")

    def test_tape_has_source_lengths_and_explicit_ease_check(self):
        cfg=tape_defaults(self.project)
        view=grade_matrix(self.project,cfg,"M")
        first=view["tape"][0]
        self.assertAlmostEqual(first["measured"],view["shapes"][first["piece"]]["width"])
        fit=default_fit(cfg,"2026-12-04")
        fit["measurements"][0]["measured"]=first["measured"]+4
        self.assertEqual(fit_view(self.project,cfg,fit,"M")["checks"][0]["result"],"Tight")
        summary=compare_sizes(self.project,cfg,("S","L"))
        self.assertEqual(len(summary["rows"][0]["entries"]),2)

    def test_marker_uses_checked_non_overlapping_cut_footprints(self):
        intent=self.cloth
        intent["orders"][0]["copies"]=2
        proof=place_patterns(self.project,intent)
        self.assertEqual(proof["summary"]["placed"],4)
        for result in proof["rolls"]:
            check_marker(result["roll"],result["pieces"])
        text=marker_svg(proof,"roll-main")
        root=ET.fromstring(text)
        self.assertTrue(root.attrib["height"].endswith("mm"))
        self.assertEqual(len(root.findall("{*}g")),4)
        intent["rolls"]=[]
        invalid=place_patterns(self.project,intent)
        self.assertTrue(invalid["missing"])
        self.assertEqual(invalid["summary"]["placed"],0)

    def test_print_tiles_register_at_the_same_physical_source_position(self):
        paper={"paper":"A4","landscape":False,"margin":10,"overlap":12}
        product=prepare_print(patterns.svg(patterns.prepare(self.project,"M")),paper)
        tiles=product["pages"]
        self.assertGreater(len(tiles),1)
        self.assertEqual(tiles[0].width,190)
        self.assertEqual(tiles[1].x,178)
        marks0=registration_lines(tiles[0],12,product)
        marks1=registration_lines(tiles[1],12,product)
        self.assertIn(("vertical",184),marks0)
        self.assertIn(("vertical",6),marks1)
        self.assertIn("@page{size:210mm 297mm;margin:10mm}",print_deck(product,self.project.name))
        self.assertEqual(ET.fromstring(tile_vector(tiles[1],product)).attrib["width"],"190mm")

    def test_machine_forecast_and_config_round_trip_keep_original_pattern(self):
        plan=sewing_defaults(self.project,"2026-12-04")
        m=assembly_forecast(self.project,plan,"M")
        l=assembly_forecast(self.project,plan,"L")
        self.assertGreater(m["thread_m"],0)
        self.assertGreater(l["blockers"],m["blockers"])
        with TemporaryDirectory() as folder:
            file=Path(folder)/"marker.json"
            store_workroom(file,"marker",self.project,self.cloth)
            self.assertEqual(deserialize(file,"marker").data,self.cloth)
            with self.assertRaisesRegex(ValueError,"same workroom"):
                deserialize(file,"tape")

    def test_kit_quantities_never_reuse_a_cut_copy(self):
        source=place_patterns(self.project,self.cloth)
        kits=new_kit_list(self.project,"2026-12-04")
        first=kits["kits"][0]
        first["size"]="M"
        kits["kits"].append({**copy.deepcopy(first),"id":"two"})
        result=fit_kits(self.project,source,kits)
        self.assertEqual([len(row["assigned"]) for row in result["kits"]],[3,0])
        self.assertEqual(sum(row["count"] for row in result["missing"]),3)
        self.assertIn("Incomplete kit",tag_page(result))

    def test_fabric_review_and_remainders_do_not_modify_the_marker(self):
        source=place_patterns(self.project,self.cloth)
        blanks=swatch_defaults(self.project,"2026-12-04")
        before=copy.deepcopy(source)
        model_=shrink_estimate(blanks)
        self.assertLess(model_["estimated_length"],blanks["length"])
        self.assertTrue(relaxed_board(model_,source))
        report=remainder_report(source,initial_remnants(self.project))
        self.assertTrue(report["kept"] or report["discarded"])
        self.assertEqual(source,before)
