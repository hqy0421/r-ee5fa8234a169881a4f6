"""Exercise mapped Tk controls under a real or virtual display."""

import argparse
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from unittest.mock import patch
import xml.etree.ElementTree as ET

from seamgrade import model
from seamgrade.desk import Desk, SAMPLE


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
    root = tk.Tk()
    root.geometry("1150x720")
    try:
        app = Desk(root, model.load(SAMPLE))
        root.update()
        assert root.winfo_ismapped() and len(app.canvas.find_all()) >= 20
        assert app.proof.size == "M" and app.walk_label.get().startswith("Fits")
        choose(root, app.size_box, "L")
        assert app.walk_label.get().startswith("Review")
        assert app.slider.cget("to") > 160
        app.slider.set(60)
        root.update()
        assert "60.0 mm" in app.cursor_label.cget("text")

        choose(root, app.piece_box, app.piece_box["values"][1])
        choose(root, app.point_box, "side-curve")
        app.x_entry.delete(0, "end")
        app.x_entry.insert(0, "0")
        app.point_button.invoke()
        root.update()
        assert app.proof.pieces["back"].points["side-curve"] == (-26, 87)
        assert app.walk_label.get().startswith("Fits")
        assert len(app.stations.get_children()) == 2

        project_path = directory / "fitting.json"
        svg_path = directory / "lantern-L.svg"
        with patch("seamgrade.desk.filedialog.asksaveasfilename", side_effect=[str(project_path), str(svg_path)]):
            button(app, "Save as…").invoke()
            button(app, "Export SVG…").invoke()
        with patch("seamgrade.desk.filedialog.askopenfilename", return_value=str(project_path)):
            button(app, "Open project…").invoke()
        choose(root, app.size_box, "L")
        assert app.proof.pieces["back"].points["side-curve"] == (-26, 87)
        assert app.walk_label.get().startswith("Fits")

        sheet = ET.parse(svg_path).getroot()
        assert sheet.attrib["width"].endswith("mm")
        namespace = {"s": "http://www.w3.org/2000/svg"}
        assert len(sheet.findall("s:g[@data-size='L']", namespace)) == 3
        scale = sheet.find("s:line[@class='scale-reference']", namespace)
        assert float(scale.attrib["x2"]) - float(scale.attrib["x1"]) == 100
        print(f"Tk {root.tk.call('info', 'patchlevel')} canvas={len(app.canvas.find_all())}")
        print("M fits → L review → edit L back control → fits → save/export/reopen → L fits")
        print(f"Cut sheet {sheet.attrib['width']} × {sheet.attrib['height']}: {svg_path}")
    finally:
        root.destroy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    check(parser.parse_args().out)
