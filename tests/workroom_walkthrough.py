"""Exercise real Tk drawers and physical outputs without intercepting calculation."""
from pathlib import Path
import argparse
import tkinter as tk
from unittest.mock import patch
from xml.etree import ElementTree as ET

from seamgrade import model
from seamgrade.desk import Desk,SAMPLE


def run(path):
    path.mkdir(parents=True,exist_ok=True)
    root=tk.Tk()
    root.geometry("1240x840")
    try:
        original=Desk(root,model.load(SAMPLE))
        root.update()
        room=original.open_workroom()
        root.update()
        assert room.winfo_ismapped()
        tape=room.drawers["tape"]
        room.tabs.select(tape)
        tape.calculate()
        root.update()
        assert len(tape.canvas.find_withtag("tape"))==1
        assert len(tape.view.tree.get_children())>=3
        fitting=room.drawers["fit"]
        room.tabs.select(fitting)
        fitting.calculate()
        root.update()
        assert fitting.results.tree.get_children()
        marker=room.drawers["marker"]
        room.tabs.select(marker)
        data=marker.calculate()
        root.update()
        assert not data["missing"] and len(marker.canvas.find_withtag("cut"))==data["summary"]["placed"]
        vector=path/"cut-marker.svg"
        with patch("seamgrade.workshop.controls.filedialog.asksaveasfilename",return_value=str(vector)):
            room.marker_button.invoke()
        sheet=ET.parse(vector).getroot()
        assert sheet.attrib["width"].endswith("mm")
        assert len(sheet.findall("{*}g"))==data["summary"]["placed"]
        clock=room.drawers["sewing"]
        room.tabs.select(clock)
        assert clock.calculate()["thread_m"]>0
        print_=room.drawers["printer"]
        room.tabs.select(print_)
        output=print_.calculate()
        root.update()
        assert len(print_.layout.find_withtag("page"))==len(output["pages"])
        paperwork=path/"tiled.html"
        with patch("seamgrade.workshop.controls.filedialog.asksaveasfilename",return_value=str(paperwork)):
            room.print_button.invoke()
        assert "mm;margin:" in paperwork.read_text(encoding="utf8")
        swatch=room.drawers["swatch"]
        room.tabs.select(swatch)
        swatch.calculate()
        root.update()
        assert swatch.chart.find_withtag("movement")
        kit=room.drawers["kit"]
        room.tabs.select(kit)
        root.update()
        assert len(kit.calculate()["kits"])==1
        leftover=room.drawers["remnant"]
        room.tabs.select(leftover)
        assert any(leftover.calculate()[key] for key in ("kept","discarded"))
        room.destroy()
        root.update()
        assert original.proof.size=="M" and original.walk_label.get().startswith("Fits")
        print("Mapped Tk workroom PASS: tape, fitting, physical marker, sewing, tiles, conditioning, kits and remnants")
    finally:
        root.destroy()


if __name__=="__main__":
    choose=argparse.ArgumentParser()
    choose.add_argument("--out",type=Path,required=True)
    run(choose.parse_args().out)
