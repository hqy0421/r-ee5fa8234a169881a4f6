"""A workroom for production calculations, separate from point and seam editing."""

from datetime import date
from pathlib import Path
import tkinter as tk
from tkinter import filedialog,messagebox,ttk

from seamgrade.design.workroom import deserialize,project_fingerprint,store_workroom
from seamgrade.workshop.controls import save_output
from seamgrade.workshop.kit_drawer import KitDrawer
from seamgrade.workshop.marker_drawer import MarkerDrawer
from seamgrade.workshop.measure_drawer import FitDrawer,TapeDrawer
from seamgrade.workshop.remnant_drawer import RemnantDrawer
from seamgrade.workshop.sewing_drawer import SewingDrawer
from seamgrade.workshop.swatch_drawer import SwatchDrawer
from seamgrade.workshop.printer_drawer import PrinterDrawer


class Workroom(tk.Toplevel):
    def __init__(self,owner,project,current_size):
        super().__init__(owner)
        self.title(project.name+" · Workroom")
        self.geometry("1170x770")
        self.minsize(850,650)
        self.transient(owner)
        self.project=project
        self.size=tk.StringVar(self,value=current_size)
        self.status=tk.StringVar(self)
        self.size.trace_add("write",lambda *args:self.pending())
        self.ready=False
        self.remembered={}
        style=ttk.Style(self)
        style.configure("WorkTitle.TLabel",font=("TkDefaultFont",10,"bold"),foreground="#375847")
        style.configure("WorkError.TLabel",foreground="#a44835")
        surface=ttk.Frame(self,padding=10)
        surface.pack(fill="both",expand=True)
        top=ttk.Frame(surface)
        top.pack(fill="x",pady=(0,5))
        ttk.Label(top,text=project.name+" · Workroom",style="Heading.TLabel").pack(side="left")
        ttk.Button(top,text="Close",command=self.destroy).pack(side="right",padx=3)
        self.size_combo=ttk.Combobox(top,state="readonly",values=project.sizes,textvariable=self.size,width=10)
        self.size_combo.pack(side="right",padx=6)
        ttk.Label(top,text="Review size").pack(side="right")
        self.tabs=ttk.Notebook(surface)
        self.tabs.pack(fill="both",expand=True)
        self.drawers={}
        def tapes():
            return self.drawers["tape"].collect()

        today=date.today().isoformat()
        def marker():
            return self.drawers["marker"]

        for klass in (TapeDrawer,FitDrawer,MarkerDrawer,SewingDrawer):
            drawer=klass(self.tabs,project,self.size,tapes,today,self.pending)
            self.tabs.add(drawer,text=drawer.title)
            self.drawers[drawer.category]=drawer
        for klass in (SwatchDrawer,PrinterDrawer,KitDrawer,RemnantDrawer):
            drawer=klass(self.tabs,project,self.size,tapes,today,self.pending,marker_provider=marker)
            self.tabs.add(drawer,text=drawer.title)
            self.drawers[drawer.category]=drawer
        bar=ttk.Frame(surface)
        bar.pack(fill="x",pady=(2,4))
        self.calculate_button=ttk.Button(bar,text="Calculate worksheet",command=self.calculate)
        self.calculate_button.pack(side="left",padx=(0,7))
        ttk.Button(bar,text="Open input…",command=self.open_inputs).pack(side="left",padx=(0,7))
        ttk.Button(bar,text="Save input…",command=self.save_inputs).pack(side="left",padx=(0,7))
        self.print_button=ttk.Button(bar,text="Export handoff HTML…",command=self.print_page)
        self.print_button.pack(side="left",padx=(0,7))
        self.marker_button=ttk.Button(bar,text="Export selected roll SVG…",command=self.export_marker)
        self.marker_button.pack(side="left",padx=(0,7))
        self.csv_button=ttk.Button(bar,text="Export cut positions CSV…",command=self.export_coordinates)
        self.csv_button.pack(side="left")
        self.index_button=ttk.Button(bar,text="Export page index…",command=self.export_index)
        self.index_button.pack(side="left",padx=7)
        self.tile_button=ttk.Button(bar,text="Export page SVG…",command=self.export_tile)
        self.tile_button.pack(side="left",padx=6)
        self.tags_button=ttk.Button(bar,text="Export tags…",command=self.export_tags)
        self.tags_button.pack(side="left",padx=7)
        self.status_label=ttk.Label(surface,textvariable=self.status,wraplength=1050)
        self.status_label.pack(fill="x",anchor="w")
        self.tabs.bind("<<NotebookTabChanged>>",lambda event:self.tab_changed())
        self.ready=True
        self.tab_changed()
        self.calculate()

    def pending(self):
        self.status.set("Inputs changed. Recalculate this worksheet before handing it off.")

    def current(self):
        return self.nametowidget(self.tabs.select())

    def tab_changed(self):
        if not self.ready:
            return
        active=self.current()
        for trigger in (self.marker_button,self.csv_button):
            trigger.state(["!disabled"] if active.category=="marker" else ["disabled"])
        for item in (self.index_button,self.tile_button):
            item.state(["!disabled"] if active.category=="printer" else ["disabled"])
        self.tags_button.state(["!disabled"] if active.category in ("kit","remnant") else ["disabled"])
        self.status.set("Review this drawer at the selected size and calculate using its current inputs.")

    def execute(self,fn,success=None):
        try:
            result=fn()
            self.status_label.configure(style="TLabel")
            if success:
                self.status.set(success(result))
            return result
        except (ValueError,KeyError,OSError) as error:
            self.status_label.configure(style="WorkError.TLabel")
            self.status.set(str(error))
            return None

    def calculate(self):
        active=self.current()
        return self.execute(active.calculate,lambda result:active.title+" calculated from "+self.project.name+".")

    def open_inputs(self):
        card=self.current()
        source=filedialog.askopenfilename(parent=self,filetypes=[("Workroom JSON","*.json")])
        if not source:
            return
        def load():
            data=deserialize(Path(source),card.category)
            if data.source!=project_fingerprint(self.project) and not messagebox.askyesno(
                "Different pattern source","Recheck these inputs against the pattern currently open?",parent=self
            ):
                return None
            card.replace(data.data)
            card.calculate()
            self.remembered[card.category]=Path(source)
            return Path(source)
        self.execute(load,lambda where:"Opened "+where.name if where else "Kept the current worksheet.")

    def save_inputs(self):
        card=self.current()
        name=self.remembered.get(card.category,Path(card.category+"-workroom.json")).name
        location=filedialog.asksaveasfilename(parent=self,defaultextension=".json",initialfile=name,
                                               filetypes=[("Workroom JSON","*.json")])
        if not location:
            return
        def save():
            current=card.collect()
            destination=Path(location)
            store_workroom(destination,card.category,self.project,current)
            self.remembered[card.category]=destination
            return destination
        self.execute(save,lambda where:"Saved independent worksheet "+where.name+".")

    def print_page(self):
        card=self.current()
        self.execute(lambda:save_output(self,("Printable HTML",".html"),card.category+"-handoff.html",card.document),
                     lambda where:"Wrote "+where.name+"." if where else "No report written.")

    def export_marker(self):
        card=self.current()
        if card.category=="marker":
            self.execute(lambda:save_output(self,("True-scale cloth SVG",".svg"),"cloth-marker.svg",card.marker),
                         lambda where:"Wrote "+where.name+"." if where else "No marker written.")

    def export_coordinates(self):
        card=self.current()
        if card.category=="marker":
            self.execute(lambda:save_output(self,("Cut positions",".csv"),"cut-positions.csv",card.coordinates),
                         lambda where:"Wrote "+where.name+"." if where else "No marker coordinates written.")


    def export_index(self):
        card=self.current()
        if card.category=="printer":
            self.execute(lambda:save_output(self,("Printer index",".html"),"printer-index.html",card.index),
                         lambda where:"Wrote "+where.name+"." if where else "No index written.")


    def export_tags(self):
        card=self.current()
        if card.category in ("kit","remnant"):
            filename="wardrobe-kit-tags.html" if card.category=="kit" else "fabric-reuse-tags.html"
            self.execute(lambda:save_output(self,("Printable tags",".html"),filename,card.labels),
                         lambda where:"Wrote "+where.name+"." if where else "No tags written.")


    def export_tile(self):
        card=self.current()
        if card.category=="printer":
            selected=card.selected_tile()
            stem=selected.label() if selected else "print-page"
            self.execute(lambda:save_output(self,("True-scale print page",".svg"),stem+".svg",card.tile_svg),
                         lambda where:"Wrote "+where.name+"." if where else "No print tile written.")
