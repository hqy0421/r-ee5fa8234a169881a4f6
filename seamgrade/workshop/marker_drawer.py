"""Fabric roll editing and conservative cut previews in the desktop application."""

import tkinter as tk
from tkinter import ttk

from seamgrade.design.workroom import ORIENTATIONS,cloth_defaults,cloth_document,demand_card,stock_roll
from seamgrade.fabrication.markers import place_patterns
from seamgrade.handoff.work_sheets import cut_coordinates,marker_sheet,marker_svg
from seamgrade.workshop.controls import Collection,Fields,Table,field,nice,next_id


INKS=("#7a9784","#8eb0ad","#b79a70","#ae8683","#828aaf")


class MarkerDrawer(ttk.Frame):
    category="marker"
    title="Fabric marker"

    def __init__(self,owner,project,size,tape_provider,today,changed):
        super().__init__(owner,padding=9)
        self.project=project
        self.size=size
        self.changed=changed
        self.current=None
        self.editor=ttk.Frame(self)
        self.editor.pack(fill="x")
        self.message=tk.StringVar(self)
        self.roll_id=tk.StringVar(self)
        split=ttk.Panedwindow(self,orient="horizontal")
        split.pack(fill="both",expand=True,pady=(7,0))
        left=ttk.Frame(split)
        right=ttk.Frame(split)
        split.add(left,weight=3)
        split.add(right,weight=2)
        head=ttk.Frame(left)
        head.pack(fill="x")
        ttk.Label(head,text="Displayed roll").pack(side="left")
        self.roll=ttk.Combobox(head,textvariable=self.roll_id,state="readonly",width=22)
        self.roll.pack(side="left",padx=8)
        self.roll.bind("<<ComboboxSelected>>",lambda event:self.draw())
        self.fabric_info=tk.StringVar(self)
        ttk.Label(left,textvariable=self.fabric_info,wraplength=560).pack(anchor="w",pady=(1,3))
        self.canvas=tk.Canvas(left,bg="#f3efe4",height=238,width=480,highlightthickness=0)
        self.canvas.pack(fill="both",expand=True)
        self.canvas.bind("<Configure>",lambda event:self.draw())
        self.rolls=Table(right,[("Roll",115),"Used mm","Free mm","Cut %"],4)
        self.rolls.pack(fill="x")
        self.issue=Table(right,["Piece","Size",("Reason",260)],4)
        self.issue.pack(fill="both",expand=True)
        ttk.Label(self,textvariable=self.message).pack(anchor="w",pady=5)
        self.replace(cloth_defaults(project,size.get()))

    def replace(self,raw):
        self.data=cloth_document(self.project,raw)
        for item in self.editor.winfo_children():
            item.destroy()
        self.options=Fields(self.editor,[field("name","Marker worksheet"),field("clearance","Clearance (each side) mm","float"),
                                         field("packing","Placement order",choices=("length-first","area-first"))],self.data,3)
        self.options.pack(fill="x")
        parts=self.data["orders"]
        base=self.data["rolls"]
        rows=ttk.Panedwindow(self.editor,orient="horizontal")
        rows.pack(fill="x")
        rolls=Collection(rows,"Rolls in cutting room",base,["Roll","Width","Length","Shelf"],
            lambda:{"id":next_id("roll",base),"label":"Fabric roll","width":1000,"length":4500,"edge":20,"ends":30,"place":"Shelf","cost":0},
            lambda row:[field("id","Roll ID"),field("label","Roll label"),field("width","Width mm","float"),
                        field("length","Length mm","float"),field("edge","Each selvage margin mm","float"),
                        field("ends","Each end allowance mm","float"),field("place","Storage position"),
                        field("cost","Cents per metre","float")],
            lambda row:(row["label"],row["width"],row["length"],row["place"]),self.changed,stock_roll)
        orders=Collection(rows,"Requested pieces",parts,["Piece","Size","Copies","Allowed orientation"],
            lambda:{"id":next_id("piece",parts),"size":self.size.get(),"piece":next(iter(self.project.pieces)),"copies":1,
                    "turn":"warp","priority":0},
            lambda row:[field("id","Quantity line"),field("size","Pattern size",choices=self.project.sizes),
                        field("piece","Pattern piece",choices=self.project.pieces),field("copies","Copies","int"),
                        field("turn","Orientation",choices=ORIENTATIONS),field("priority","Priority <0–9>","int")],
            lambda row:(row["piece"],row["size"],row["copies"],row["turn"]),self.changed,
                          lambda raw:demand_card(raw,self.project))
        rows.add(rolls,weight=2)
        rows.add(orders,weight=2)

    def collect(self):
        return cloth_document(self.project,{**self.data,**self.options.values()})

    def calculate(self):
        self.current=place_patterns(self.project,self.collect())
        view=self.current
        choices=[lane["roll"]["id"] for lane in view["rolls"]]
        previous=self.roll.get()
        self.roll["values"]=choices
        if previous not in choices:
            visible=next((row["roll"]["id"] for row in view["rolls"] if row["pieces"]),None)
            self.roll.set(visible or (choices[0] if choices else ""))
        sum_=view["summary"]
        self.message.set(f"Placed {sum_['placed']} of {sum_['pieces']} · {sum_['mm']:.1f} mm fabric · {sum_['cost']/100:.2f} estimated")
        self.rolls.refill((row["roll"]["id"],(row["roll"]["label"],row["length"],row["remnant"],100*row["utilization"]))
                          for row in view["rolls"])
        self.issue.refill((str(index),(row["piece"],row["size"],row["reason"])) for index,row in enumerate(view["missing"]))
        self.draw()
        return view

    def draw(self):
        canvas=self.canvas
        canvas.delete("all")
        if not self.current:
            return
        lane=next((row for row in self.current["rolls"] if row["roll"]["id"]==self.roll_id.get()),None)
        if lane is None:
            self.fabric_info.set("Select a current fabric roll.")
            return
        roll=lane["roll"]
        stored=roll["place"]
        used=lane["length"]
        free=lane["remnant"]
        self.fabric_info.set(f"{roll['label']} · rack: {stored} → reserved {used:.1f} mm, available remainder {free:.1f} mm.")
        occupied=used or min(roll["length"],500)
        display=min(roll["length"],max(occupied+40,200))
        scale=min(max(80,canvas.winfo_width()-56)/roll["width"],max(100,canvas.winfo_height()-36)/display)
        def coordinates(sequence):
            return [value for x,y in sequence for value in (x*scale+22,y*scale+18)]
        canvas.create_rectangle(*coordinates([(0,0),(roll["width"],display)]),fill="#efe1c7",outline="#a69476",tags=("fabric",))
        for x in (roll["edge"],roll["width"]-roll["edge"]):
            canvas.create_line(*coordinates([(x,0),(x,display)]),dash=(6,4),fill="#8b8069",tags=("selvage",))
        for number,entry in enumerate(lane["pieces"]):
            x,y,w,h=(entry[key] for key in ("x","y","width","height"))
            canvas.create_rectangle(*coordinates([(x,y),(x+w,y+h)]),outline="#868870",dash=(4,2),tags=("clearance",))
            ink=INKS[number%len(INKS)]
            canvas.create_polygon(*coordinates(entry["contour"]),fill=ink,outline="#2f4944",width=1.4,tags=("cut",))
            for notch in entry["notches"]:
                canvas.create_line(*coordinates([notch["tip"],notch["rim"]]),fill="#924934",width=1.7,tags=("notch",))
            a,b=coordinates([(x+w/2,y+h/2)])
            name=entry["piece"]+" "+entry["size"]+" #"+str(entry["copy"])
            canvas.create_text(a,b,text=name,fill="#233c36",tags=("label",))
        if not lane["pieces"]:
            canvas.create_text(22,20,text="No placed pieces on this roll",anchor="nw",fill="#716b59")
        canvas.create_line(22,canvas.winfo_height()-8,22+100*scale,canvas.winfo_height()-8,fill="#435b4e",width=2)

    def document(self):
        return marker_sheet(self.calculate())

    def marker(self):
        return marker_svg(self.calculate(),self.roll_id.get())

    def coordinates(self):
        return cut_coordinates(self.calculate())
