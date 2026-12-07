"""Visual inspection of usable strips from the real conservative marker."""

import tkinter as tk
from tkinter import ttk

from seamgrade.fabrication.remnants import initial_remnants,remainder_report,remnant_input
from seamgrade.handoff.remnant_labels import strip_report,strip_tags
from seamgrade.workshop.controls import Fields,Table,field


class RemnantDrawer(ttk.Frame):
    category="remnant"
    title="Reusable strips"

    def __init__(self,owner,project,size,tape_provider,today,changed,marker_provider):
        super().__init__(owner,padding=9)
        self.marker_provider=marker_provider
        self.settings=ttk.Frame(self)
        self.settings.pack(fill="x")
        area=ttk.Panedwindow(self,orient="horizontal")
        area.pack(fill="both",expand=True,pady=(8,0))
        info=ttk.Frame(area)
        self.preview=tk.Canvas(area,width=340,height=260,bg="#edf1e6",highlightthickness=0)
        area.add(info,weight=2)
        area.add(self.preview,weight=3)
        self.list=Table(info,[("Strip",135),"Width mm","Length mm","Area m²","Keep"],13)
        self.list.pack(fill="both",expand=True)
        self.list.tree.bind("<<TreeviewSelect>>",lambda event:self.draw())
        self.preview.bind("<Configure>",lambda event:self.draw())
        self.summary=tk.StringVar(self)
        ttk.Label(self,textvariable=self.summary,wraplength=1040).pack(anchor="w")
        self.current=None
        self.replace(initial_remnants(project))

    def replace(self,source):
        self.data=remnant_input(source)
        for child in self.settings.winfo_children():
            child.destroy()
        self.options=Fields(self.settings,[field("name","Reuse worksheet"),field("across","Minimum width mm","float"),
                                          field("along","Minimum length mm","float"),field("minimum","Minimum area m²","float"),
                                          field("shelf","Return to shelf")],self.data,5)
        self.options.pack(fill="x")

    def collect(self):
        return remnant_input(self.options.values())

    def calculate(self):
        self.current=remainder_report(self.marker_provider().calculate(),self.collect())
        view=self.current
        self.list.refill((row["label"],(row["label"],row["width"],row["height"],row["area"],answer))
                         for answer,items in (("Keep",view["kept"]),("Too small",view["discarded"])) for row in items)
        if not self.list.selected() and self.list.tree.get_children():
            self.list.tree.selection_set(self.list.tree.get_children()[0])
        self.summary.set(f"{len(view['kept'])} reusable strips · {view['kept_area']:.3f} m²"
                         +(" · unfinished marker, estimated only" if view["estimated"] else ""))
        self.draw()
        return view

    def draw(self):
        self.preview.delete("all")
        if not self.current:
            return
        selected=self.list.selected()
        matching=next((row for row in self.current["kept"]+self.current["discarded"] if row["label"]==selected),None)
        if not matching:
            return
        info=matching["type"]+" · "+matching["roll"]
        self.preview.create_text(14,18,text=info,anchor="w",fill="#466254")
        width,height=matching["width"],matching["height"]
        factor=min(max(110,self.preview.winfo_width()-65)/width,max(110,self.preview.winfo_height()-75)/height)
        x,y=28,40
        self.preview.create_rectangle(x,y,x+width*factor,y+height*factor,fill="#d8c5a6",outline="#6c7a5c",width=2,tags=("strip",))
        self.preview.create_text(x+width*factor/2,y+height*factor/2,
                                 text=f"{width:.1f} × {height:.1f} mm",fill="#555b46")
        self.preview.create_text(12,self.preview.winfo_height()-11,anchor="w",
                                 text=f"From the roll origin: {matching['x']:.1f}, {matching['y']:.1f} mm",fill="#466254")

    def document(self):
        return strip_report(self.calculate())

    def labels(self):
        return strip_tags(self.calculate())
