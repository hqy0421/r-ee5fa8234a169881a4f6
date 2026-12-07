"""Desktop entry and comparison of fabric conditioning measurements."""

import tkinter as tk
from tkinter import ttk

from seamgrade.fabrication.swatches import METHODS,relaxed_board,shrink_estimate,swatch_config,swatch_defaults
from seamgrade.handoff.work_sheets import swatch_sheet
from seamgrade.workshop.controls import Collection,Fields,Table,field,next_id,nice


class SwatchDrawer(ttk.Frame):
    category="swatch"
    title="Fabric conditioning"

    def __init__(self,owner,project,size,tape_provider,today,changed,marker_provider):
        super().__init__(owner,padding=9)
        self.project=project
        self.marker_provider=marker_provider
        self.changed=changed
        self.editor=ttk.Frame(self)
        self.editor.pack(fill="x")
        self.status=tk.StringVar(self)
        self.preview=ttk.Panedwindow(self,orient="horizontal")
        self.preview.pack(fill="both",expand=True,pady=7)
        left=ttk.Frame(self.preview)
        right=ttk.Frame(self.preview)
        self.preview.add(left,weight=2)
        self.preview.add(right,weight=3)
        self.pins=Table(left,["Swatch","Axis","Before","After","Change %","Recheck"],7)
        self.pins.pack(fill="both",expand=True)
        self.marker=Table(right,["Roll","Parts","Need width","Need length","Missing width","Missing length"],5)
        self.marker.pack(fill="both",expand=True)
        self.chart=tk.Canvas(right,bg="#eef0e4",height=190,width=360,highlightthickness=0)
        self.chart.pack(fill="both",expand=True,pady=(7,0))
        self.chart.bind("<Configure>",lambda event:self.draw())
        ttk.Label(self,textvariable=self.status,wraplength=1040).pack(anchor="w")
        self.current=None
        self.replace(swatch_defaults(project,today))

    def replace(self,raw):
        self.data=swatch_config(raw)
        for child in self.editor.winfo_children():
            child.destroy()
        self.controls=Fields(self.editor,[
            field("name","Worksheet"),field("material","Material"),field("date","Date (YYYY-MM-DD)"),
            field("method","Conditioning method",choices=METHODS),field("width","Before width mm","float"),
            field("length","Before length mm","float"),field("maximum","Maximum change (%)","float"),
        ],self.data,4)
        self.controls.pack(fill="x")
        rows=self.data["swatches"]
        sample=Collection(self.editor,"Marked swatches",rows,
            ["Sample","Warp before / after","Weft before / after",("Note",180)],
            lambda:{"id":next_id("swatch",rows),"warp_before":300,"warp_after":300,"weft_before":300,"weft_after":300,"note":""},
            lambda row:[field("id","Swatch ID"),field("warp_before","Warp before mm","float"),field("warp_after","Warp after mm","float"),
                        field("weft_before","Weft before mm","float"),field("weft_after","Weft after mm","float"),field("note","Location note")],
            lambda row:(row["id"],nice(row["warp_before"])+" / "+nice(row["warp_after"]),
                        nice(row["weft_before"])+" / "+nice(row["weft_after"]),row["note"]),self.changed)
        sample.pack(fill="x")

    def collect(self):
        return swatch_config({**self.data,**self.controls.values()})

    def calculate(self):
        self.current=shrink_estimate(self.collect())
        self.reservation=relaxed_board(self.current,self.marker_provider().calculate())
        data=self.current
        self.pins.refill((row["id"]+"-"+row["axis"],(row["id"],row["axis"],row["before"],row["after"],row["movement"],
                          "Recheck" if row["out"] else "Within range"))
                         for row in data["warp"]["rows"]+data["weft"]["rows"])
        self.marker.refill((row["roll"],(row["roll"],row["pieces"],row["need_width"],row["need_length"],
                            row["short_width"],row["short_length"])) for row in self.reservation)
        self.status.set(f"{data['outside']} measurements outside target · estimated cuttable envelope "
                        +f"{data['estimated_width']:.1f} × {data['estimated_length']:.1f} mm.")
        self.draw()
        return data

    def draw(self):
        canvas=self.chart
        canvas.delete("all")
        if self.current is None:
            return
        rows=self.current["warp"]["rows"]+self.current["weft"]["rows"]
        axis=max(1,self.current["config"]["maximum"],*(abs(row["movement"]) for row in rows))
        width=max(140,canvas.winfo_width())
        height=max(120,canvas.winfo_height())
        center=width/2
        step=(height-36)/max(1,len(rows))
        def x(value): return center+value*(center-20)/axis

        canvas.create_line(center,12,center,height-15,fill="#5a6b5e",width=1.3,tags=("zero",))
        limits=self.current["config"]["maximum"]
        for cap in (-limits,limits):
            canvas.create_line(x(cap),15,x(cap),height-18,dash=(4,3),fill="#a57e60")
        for index,row in enumerate(rows):
            y=18+(index+.5)*step
            upto=x(row["movement"])
            canvas.create_line(center,y,upto,y,width=max(1,min(5,step-1)),
                               fill="#a15539" if row["out"] else "#648878",tags=("movement",))
        canvas.create_text(center,height-8,text="Dimensional change % · measured swatches",fill="#31483e")

    def document(self):
        calculated=self.calculate()
        return swatch_sheet(calculated,self.reservation)
