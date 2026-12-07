"""Desktop setup for full-scale multi-page print alignment."""

import tkinter as tk
from tkinter import ttk

from seamgrade.fabrication.print_grid import PAPER,neighbors,prepare_print,source_svg
from seamgrade.handoff.print_pages import print_deck,registration_index,tile_vector
from seamgrade.workshop.controls import Fields,Table,field,nice


class PrinterDrawer(ttk.Frame):
    category="printer"
    title="Tiled printing"

    def __init__(self,owner,project,size,tape_provider,today,changed,marker_provider=None):
        super().__init__(owner,padding=9)
        self.project=project
        self.size=size
        self.marker_provider=marker_provider
        self.changed=changed
        self.data={"paper":"A4","landscape":False,"margin":9,"overlap":12,"source":"Current size cut sheet"}
        self.editor=ttk.Frame(self)
        self.editor.pack(fill="x")
        split=ttk.Panedwindow(self,orient="horizontal")
        split.pack(fill="both",expand=True,pady=10)
        self.sheet=ttk.Frame(split)
        self.layout=tk.Canvas(split,bg="#eef3ea",width=500,height=300,highlightthickness=0)
        split.add(self.sheet,weight=2)
        split.add(self.layout,weight=3)
        self.tiles=Table(self.sheet,[("Page",78),"Source x","Source y",("Join to",255)],13)
        self.tiles.pack(fill="both",expand=True)
        self.tiles.tree.bind("<<TreeviewSelect>>",self.select_notice)
        self.layout.bind("<Configure>",lambda event:self.draw())
        self.detail_line=tk.StringVar(self)
        ttk.Label(self,textvariable=self.detail_line,wraplength=990).pack(anchor="w",pady=(2,4))
        self.title_line=tk.StringVar(self)
        ttk.Label(self,textvariable=self.title_line).pack(anchor="w")
        self.current=None
        self.replace(self.data)

    def replace(self,raw):
        from seamgrade.fabrication.print_grid import printer_config

        keys={"paper","landscape","margin","overlap","source"}
        if set(raw)!=keys or raw["source"] not in ("Current size cut sheet","Selected fabric roll"):
            raise ValueError("This is not a printer worksheet.")
        printer_config({key:value for key,value in raw.items() if key!="source"})
        self.data=dict(raw)
        for child in self.editor.winfo_children():
            child.destroy()
        self.pick=Fields(self.editor,[field("paper","Paper",choices=PAPER),
                                     field("source","Physical SVG source",choices=("Current size cut sheet","Selected fabric roll")),
                                     field("landscape","Landscape","bool"),
                                     field("margin","Printing margin mm","float"),field("overlap","Overlap mm","float")],self.data,5)
        self.pick.pack(fill="x")
        ttk.Label(self.editor,text="For full-size output, disable browser headers and choose actual size in the print dialog.").pack(
            anchor="w",pady=4)

    def collect(self):
        return self.pick.values()

    def calculate(self):
        config=self.collect()
        source=config.pop("source")
        if source=="Selected fabric roll":
            drawer=self.marker_provider()
            marker=drawer.calculate()
            svg=source_svg(self.project,self.size.get(),marker,drawer.roll_id.get())
        else:
            svg=source_svg(self.project,self.size.get())
        self.current=prepare_print(svg,config)
        model=self.current
        paper=model["paper"]
        width,height=paper["printable"]
        scale_note=f"{width:g} × {height:g} mm each · {paper['overlap']:g} mm registration overlap"
        source_dimensions=f"source {model['width']:g} × {model['height']:g} mm"
        self.title_line.set(f"{source} · {self.size.get()} · {len(model['pages'])} pages · {scale_note}")
        self.layout.configure(takefocus=True)
        self.layout.bind("<FocusIn>",lambda event:self.detail_line.set(source_dimensions+" · select a page for assembly."))

        self.tiles.refill((tile.label(),(tile.label(),tile.x,tile.y,
                           " · ".join(label+" "+key for group in neighbors(tile,model) for label,key in group) or "Single page"))
                          for tile in model["pages"])
        if not self.tiles.selected() and self.tiles.tree.get_children():
            self.tiles.tree.selection_set(self.tiles.tree.get_children()[0])
        self.select_notice()
        return model

    def draw(self):
        self.layout.delete("all")
        if self.current is None:
            return
        model=self.current
        pages=model["pages"]
        full_w=pages[-1].x+pages[-1].width
        full_h=pages[-1].y+pages[-1].height
        scale=min(max(70,self.layout.winfo_width()-35)/full_w,max(70,self.layout.winfo_height()-35)/full_h)
        selected=self.tiles.selected()
        for row in pages:
            pos=(16+row.x*scale,16+row.y*scale)
            active=row.label()==selected
            self.layout.create_rectangle(pos[0],pos[1],pos[0]+scale*row.width,pos[1]+scale*row.height,
               outline="#945f45" if active else "#758b79",width=2.5 if active else 1.1,
               fill="#d6dfcc" if active else "",tags=("page",row.label()))
            self.layout.create_text(pos[0]+4,pos[1]+4,text=row.label(),anchor="nw",fill="#365349")
        self.layout.create_rectangle(16,16,16+model["width"]*scale,16+model["height"]*scale,
                                     dash=(4,3),outline="#325b61",width=1.5,tags=("source",))

    def document(self):
        model=self.calculate()
        return print_deck(model,self.project.name+" · print at actual scale")

    def index(self):
        return registration_index(self.calculate())


    def selected_tile(self,model=None):
        active=model or self.current
        key=self.tiles.selected()
        if not active or not key:
            return None
        return next((row for row in active["pages"] if row.label()==key),None)

    def select_notice(self,event=None):
        tile=self.selected_tile()
        if tile:
            left,right=neighbors(tile,self.current)
            labels=", ".join(label+" "+key for label,key in left+right) or "No neighbor"
            self.detail_line.set(f"{tile.label()} · source origin ({tile.x:.1f}, {tile.y:.1f}) mm · {labels}.")
        else:
            self.detail_line.set("Select a print page to inspect its joining edges.")
        self.draw()

    def tile_svg(self):
        model=self.calculate()
        tile=self.selected_tile(model)
        if tile is None:
            raise ValueError("Choose a single calculated page from the list.")
        return '<?xml version="1.0" encoding="utf-8"?>\n'+tile_vector(tile,model)+"\n"
