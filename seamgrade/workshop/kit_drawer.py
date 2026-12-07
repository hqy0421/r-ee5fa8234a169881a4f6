"""Desktop workroom allocation of measured cut copies to identified costume kits."""

import tkinter as tk
from tkinter import ttk

from seamgrade.design.kits import fit_kits,format_parts,kit_entry,kit_list,new_kit_list,parse_parts
from seamgrade.handoff.kit_labels import receiving_page,tag_page
from seamgrade.workshop.controls import Collection,Fields,Table,field,next_id


class KitDrawer(ttk.Frame):
    category="kit"
    title="Wardrobe kits"

    def __init__(self,owner,project,size,tape_provider,today,changed,marker_provider):
        super().__init__(owner,padding=9)
        self.project=project
        self.size=size
        self.today=today
        self.changed=changed
        self.marker_provider=marker_provider
        self.editor=ttk.Frame(self)
        self.editor.pack(fill="x")
        body=ttk.Panedwindow(self,orient="horizontal")
        body.pack(fill="both",expand=True,pady=6)
        left=ttk.Frame(body)
        right=ttk.Frame(body)
        body.add(left,weight=2)
        body.add(right,weight=3)
        self.allocated=Table(left,[("Kit",190),"Size","Pieces","Check"],8)
        self.allocated.pack(fill="both",expand=True)
        self.allocated.tree.bind("<<TreeviewSelect>>",lambda event:self.paint_focus())
        self.details=Table(right,[("Cut piece",170),"Size","Roll","Order line","Copy","Along mm"],7)
        self.details.pack(fill="both",expand=True)
        self.missing=Table(right,["Kit","Piece","Size","Unallocated"],4)
        self.missing.pack(fill="x",pady=5)
        self.caption=tk.StringVar(self)
        ttk.Label(self,textvariable=self.caption).pack(anchor="w")
        self.current=None
        self.replace(new_kit_list(project,today))

    def replace(self,raw):
        checked=kit_list(raw,self.project)
        self.data={**checked,"kits":[{**row,"pieces":format_parts(row["pieces"])} for row in checked["kits"]]}
        for child in self.editor.winfo_children():
            child.destroy()
        self.info=Fields(self.editor,[field("name","Receiving worksheet"),field("date","Handoff date (YYYY-MM-DD)"),
                                     field("rack","Receiving shelf")],self.data,3)
        self.info.pack(fill="x")
        items=self.data["kits"]
        def defaults():
            return {"id":next_id("kit",items),"label":"Costume kit","wearer":"","size":self.size.get(),
                    "date":self.today,"pieces":", ".join(piece+"=1" for piece in self.project.pieces),"note":""}
        def fields_for(row):
            return [field("id","Kit ID"),field("label","Kit label"),field("wearer","Wearer"),
                    field("size","Assigned size",choices=self.project.sizes),field("date","Needed YYYY-MM-DD"),
                    field("pieces","Pieces: id=quantity, id=quantity"),field("note","Dressing-room note")]
        def validate(raw):
            row=kit_entry({**raw,"pieces":parse_parts(raw["pieces"],self.project)},self.project)
            return {**row,"pieces":format_parts(row["pieces"])}
        rows=Collection(self.editor,"Receiving kits",items,[("Kit",150),"Wearer","Size","Needed on",("Pieces",230)],
                        defaults,fields_for,lambda row:(row["label"],row["wearer"],row["size"],row["date"],row["pieces"]),
                        self.changed,validate)
        rows.pack(fill="x")

    def collect(self):
        cleaned=[{**row,"pieces":parse_parts(row["pieces"],self.project)} for row in self.data["kits"]]
        return kit_list({**self.data,**self.info.values(),"kits":cleaned},self.project)

    def calculate(self):
        reservation=self.marker_provider().calculate()
        self.current=fit_kits(self.project,reservation,self.collect())
        self.allocated.refill((row["id"],(row["label"],row["size"],len(row["assigned"]),
                                         "Complete" if row["complete"] else "Short")) for row in self.current["kits"])
        if not self.allocated.selected() and self.allocated.tree.get_children():
            self.allocated.tree.selection_set(self.allocated.tree.get_children()[0])
        self.caption.set(f"{len(self.current['kits'])} kits · {len(self.current['missing'])} shortages "
                         +f"· {len(self.current['unassigned'])} cut copies awaiting a kit")
        self.paint_focus()
        return self.current

    def paint_focus(self):
        if self.current is None:
            return
        key=self.allocated.selected()
        selected=next((row for row in self.current["kits"] if row["id"]==key),None)
        allocated=selected["assigned"] if selected else []
        self.details.refill((str(index),(row["description"],row["size"],row["marker"],row["line"],row["copy"],row["v"]))
                            for index,row in enumerate(allocated))
        shortages=[row for row in self.current["missing"] if row["kit"]==key]
        self.missing.refill((str(index),(row["kit"],row["piece"],row["size"],row["count"])) for index,row in enumerate(shortages))

    def document(self):
        return receiving_page(self.calculate())

    def labels(self):
        return tag_page(self.calculate())
