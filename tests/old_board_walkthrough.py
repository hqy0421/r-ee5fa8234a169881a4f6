"""Drive the "Merge old-board…" workbench flow under a real/virtual display.

Run with Xvfb, e.g.:
    PYTHONPATH=. xvfb-run -a -s '-screen 0 1280x800x24' \
        python3 -B tests/old_board_walkthrough.py --out /tmp/old-board-walk

It proves the full product contract:
  1. the toolbar button merges the shipped messy L old-board sheet and the
     size selector follows the sheet's declared size;
  2. the seam walk ("走尺") turns to Fits on the merged shape;
  3. the exported true-scale SVG paper pattern ("纸样") carries the corrected
     back curve Q -26,87 0,0;
  4. the merged size stays editable through the existing point fields/Apply;
  5. a conflicting second sheet is blocked with a re-measure report and leaves
     the merged tier exactly as it was.
"""

import argparse
import json
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from unittest.mock import patch
import xml.etree.ElementTree as ET

from seamgrade import model
from seamgrade.desk import Desk, SAMPLE, SAMPLE_BOARD

NS = {"s": "http://www.w3.org/2000/svg"}


def choose(root, box, value):
    box.set(value)
    box.event_generate("<<ComboboxSelected>>")
    root.update()


def button(frame, name):
    for child in frame.winfo_children():
        if isinstance(child, ttk.Button) and child.cget("text") == name:
            return child
        found = button(child, name)
        if found is not None:
            return found
    return None


def check(directory):
    directory.mkdir(parents=True, exist_ok=True)
    conflict_path = directory / "conflict-L.json"
    conflict_path.write_text(json.dumps({
        "size": "L",
        "pieces": [{"piece": "back", "records": [
            {"label": "side-curve", "x": -74, "y": 87},
            {"label": "side-curve", "x": -26, "y": 87},
        ]}],
    }, ensure_ascii=False), encoding="utf-8")
    svg_path = directory / "merged-L.svg"

    root = tk.Tk()
    root.geometry("1150x720")
    try:
        app = Desk(root, model.load(SAMPLE))
        root.update()
        assert root.winfo_ismapped() and len(app.canvas.find_all()) >= 20
        assert app.size_box.get() == "M"
        assert app.walk_label.get().startswith("Fits")

        # 1) Toolbar button + file dialog patch -> merge the sample L sheet.
        merge_button = button(app, "Merge old-board…")
        assert merge_button is not None, "Merge old-board… toolbar button missing"
        with patch("seamgrade.desk.filedialog.askopenfilename",
                   return_value=str(SAMPLE_BOARD)):
            merge_button.invoke()
        root.update()

        assert app.size_box.get() == "L", app.size_box.get()
        assert app.proof.size == "L"
        assert app.project.deltas["L"]["back"]["side-curve"] == (0.0, 7.0)
        assert app.proof.pieces["back"].points["side-curve"] == (-26.0, 87.0)
        assert app.walk_label.get().startswith("Fits"), app.walk_label.get()
        assert "Old-board merged" in app.status.get(), app.status.get()
        assert app.board_report is not None and app.board_report.winfo_exists()
        report = app.board_report_text.get("1.0", "end")
        assert "成功" in report and "back/side-curve" in report
        assert "边名+点类型对应" in report

        # 2) Export the merged L paper pattern through the existing Export button.
        with patch("seamgrade.desk.filedialog.asksaveasfilename",
                   return_value=str(svg_path)):
            button(app, "Export SVG…").invoke()
        root.update()
        assert svg_path.exists()
        sheet = ET.parse(svg_path).getroot()
        assert sheet.attrib["width"].endswith("mm")
        back_group = sheet.find("s:g[@data-piece='back']", NS)
        assert back_group is not None
        back_d = back_group.find("s:path", NS).attrib["d"]
        assert "Q -26,87 0,0" in back_d, back_d
        assert len(sheet.findall("s:g[@data-size='L']", NS)) == 3
        scale = sheet.find("s:line[@class='scale-reference']", NS)
        assert float(scale.attrib["x2"]) - float(scale.attrib["x1"]) == 100

        # 3) Keep editing the merged size with the ordinary point fields.
        choose(root, app.piece_box, app.piece_box["values"][1])  # Jacket back · back
        choose(root, app.point_box, "side-curve")
        assert app.dx.get() == "0" and app.dy.get() == "7", (app.dx.get(), app.dy.get())
        app.x_entry.delete(0, "end")
        app.x_entry.insert(0, "3")
        app.point_button.invoke()
        root.update()
        assert app.project.deltas["L"]["back"]["side-curve"] == (3.0, 7.0)
        assert app.proof.pieces["back"].points["side-curve"] == (-23.0, 87.0)

        # Restore the measured identity via the same Apply path.
        app.x_entry.delete(0, "end")
        app.x_entry.insert(0, "0")
        app.point_button.invoke()
        root.update()
        assert app.proof.pieces["back"].points["side-curve"] == (-26.0, 87.0)
        assert app.walk_label.get().startswith("Fits"), app.walk_label.get()

        # 4) A conflicting sheet must block atomically and name the re-check item.
        result = app.merge_board_path(conflict_path)
        root.update()
        assert result is not None and not result.ok
        assert result.project is app.project
        assert result.rechecks[0].code == "conflicting_measurement"
        assert (result.rechecks[0].piece, result.rechecks[0].point) == \
            ("back", "side-curve")
        assert app.proof.pieces["back"].points["side-curve"] == (-26.0, 87.0)
        assert app.project.deltas["L"]["back"]["side-curve"] == (0.0, 7.0)
        assert "blocked" in app.status.get(), app.status.get()
        blocked_report = app.board_report_text.get("1.0", "end")
        assert "未合入" in blocked_report and "重查" in blocked_report
        assert "-74" in blocked_report and "-26" in blocked_report
        assert app.board_report.winfo_exists()
        app.board_report.destroy()
        root.update()

        print(f"Tk {root.tk.call('info', 'patchlevel')} canvas={len(app.canvas.find_all())}")
        print("Merge button -> L identity merge -> walk Fits -> SVG Q -26,87 0,0 "
              "-> workbench edit/restore -> conflict blocked with re-measure report")
        print(f"Merged SVG: {svg_path} ({svg_path.stat().st_size} bytes)")
    finally:
        root.destroy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    check(parser.parse_args().out)
