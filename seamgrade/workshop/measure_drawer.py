"""Desktop tape drawer and existing-size fit comparison."""

import tkinter as tk
from tkinter import ttk

from seamgrade.design.work_values import indexed
from seamgrade.fit.measurement_check import default_fit,fit_document,fit_view,fitting_results
from seamgrade.grade.tape import TAPE_KINDS,compare_sizes,grade_matrix,measurement_card,tape_config,tape_defaults
from seamgrade.handoff.work_sheets import fitting_sheet,tape_sheet
from seamgrade.workshop.controls import Collection,Fields,Table,field,next_id,nice


class TapeDrawer(ttk.Frame):
    category="tape"
    title="Tape measurements"

    def __init__(self,owner,project,size,tape_provider,today,changed):
        super().__init__(owner,padding=9)
        self.project=project
        self.size=size
        self.changed=changed
        self.options=None
        self.data=tape_defaults(project)
        self.summary=tk.StringVar(self)
        self.editor=ttk.Frame(self)
        self.editor.pack(fill="x")
        self.result=ttk.Panedwindow(self,orient="horizontal")
        self.result.pack(fill="both",expand=True,pady=(4,0))
        left=ttk.Frame(self.result)
        right=ttk.Frame(self.result)
        self.result.add(left,weight=3)
        self.result.add(right,weight=2)
        self.view=Table(left,[("Measurement",200),"Piece","Size","Measured","Difference","Status"],6)
        self.view.pack(fill="both",expand=True)
        self.view.tree.bind("<<TreeviewSelect>>",lambda event:self.draw())
        self.canvas=tk.Canvas(right,bg="#edf1eb",width=350,height=260,highlightthickness=0)
        self.canvas.pack(fill="both",expand=True)
        self.canvas.bind("<Configure>",lambda event:self.draw())
        ttk.Label(self,textvariable=self.summary).pack(anchor="w",pady=6)
        self.current=None
        self.replace(self.data)

    def replace(self,data):
        self.data=tape_config(data,self.project)
        for child in self.editor.winfo_children():
            child.destroy()
        self.options=Fields(self.editor,[field("name","Tape worksheet name")],self.data,1)
        self.options.pack(fill="x")
        rows=self.data["lines"]
        def defaults():
            piece=next(iter(self.project.pieces))
            return {"id":next_id("tape",rows),"name":"Tape check","piece":piece,"kind":"extent-width",
                    "first":"","last":"","target":0,"tolerance":1}
        def definitions(row):
            return [field("id","Tape ID"),field("name","Measurement label"),field("piece","Pattern piece",choices=self.project.pieces),
                    field("kind","Tape path",choices=TAPE_KINDS),field("first","First handle or edge"),
                    field("last","Last handle"),field("target","Target mm (0 = reference)","float"),
                    field("tolerance","Allowed error ± mm","float")]
        def configure(options):
            def change(*args):
                piece=self.project.pieces.get(options.variables["piece"].get())
                if not piece:
                    return
                kind=options.variables["kind"].get()
                first=options.controls["first"]
                last=options.controls["last"]
                first.configure(state="normal")
                last.configure(state="normal")
                if kind.startswith("extent"):
                    options.variables["first"].set("")
                    options.variables["last"].set("")
                    first.configure(state="disabled")
                    last.configure(state="disabled")
                elif kind=="edge":
                    options.variables["last"].set("")
                    last.configure(state="disabled")
            def show_choices(event=None):
                piece=self.project.pieces.get(options.variables["piece"].get())
                kind=options.variables["kind"].get()
                if piece:
                    label="Edges: "+", ".join(edge.id for edge in piece.edges) if kind=="edge" else "Handles: "+", ".join(piece.points)
                    options.tooltip.configure(text=label)
            options.tooltip=ttk.Label(options,text="",wraplength=535)
            options.tooltip.grid(row=8,column=0,columnspan=2,sticky="w",pady=4)
            for key in ("piece","kind"):
                options.variables[key].trace_add("write",change)
                options.controls[key].bind("<<ComboboxSelected>>",show_choices)
            change()
            show_choices()
        self.rows=Collection(self.editor,"Tape definitions",rows,[("Name",200),"Piece","Path","Target","Allowed ±"],
                             defaults,definitions,lambda row:(row["name"],row["piece"],row["kind"],row["target"],row["tolerance"]),
                             self.changed,lambda raw:measurement_card(raw,self.project),configure)
        self.rows.pack(fill="x")

    def collect(self):
        return tape_config({**self.data,**self.options.values()},self.project)

    def calculate(self):
        config=self.collect()
        self.current=grade_matrix(self.project,config,self.size.get())
        model=self.current
        self.view.refill((row["id"],(row["name"],row["piece"],model["size"],row["measured"],row["delta"],row["status"]))
                         for row in model["tape"])
        if not self.view.selected() and self.view.tree.get_children():
            self.view.tree.selection_set(self.view.tree.get_children()[0])
        self.summary.set(f"{model['size']} · {len(model['tape'])} tape lines · {model['check']} to recheck")
        self.draw()
        return model

    def draw(self):
        self.canvas.delete("all")
        if not self.current:
            return
        measured=next((row for row in self.current["tape"] if row["id"]==self.view.selected()),None)
        if not measured:
            return
        shape=self.current["shapes"][measured["piece"]]
        points=shape["ring"]
        all_points=(*points,*measured["path"])
        left=min(x for x,_ in all_points)
        top=min(y for _,y in all_points)
        width=max(x for x,_ in all_points)-left
        height=max(y for _,y in all_points)-top
        scale=min(max(80,self.canvas.winfo_width()-46)/max(width,1),max(90,self.canvas.winfo_height()-48)/max(height,1))
        def canvas_coords(sequence):
            return [coord for x,y in sequence for coord in ((x-left)*scale+19,(y-top)*scale+26)]
        self.canvas.create_polygon(*canvas_coords(points),fill="#d7e6db",outline="#416b64",width=2,tags=("piece",))
        sequence=canvas_coords(measured["path"])
        self.canvas.create_line(*sequence,fill="#994f37",width=3,tags=("tape",))
        self.canvas.create_text(17,11,text=measured["name"]+" · "+nice(measured["measured"])+" mm",anchor="w",fill="#314d43")

    def document(self):
        result=self.calculate()
        return tape_sheet(self.project,result,compare_sizes(self.project,self.collect(),self.project.sizes))


class FitDrawer(ttk.Frame):
    category="fit"
    title="Wearer fitting"

    def __init__(self,owner,project,size,tape_provider,today,changed):
        super().__init__(owner,padding=9)
        self.project=project
        self.size=size
        self.tape_provider=tape_provider
        self.changed=changed
        self.options=None
        self.editor=ttk.Frame(self)
        self.editor.pack(fill="x")
        self.results=Table(self,[("Body observation",160),("Pattern tape line",190),"Body mm","Finished mm","Ease mm","Finding"],7)
        self.results.pack(fill="both",expand=True,pady=6)
        self.flags=tk.StringVar(self)
        ttk.Label(self,textvariable=self.flags).pack(anchor="w")
        self.replace(default_fit(self.tape_provider(),today))

    def replace(self,source):
        self.data=fit_document(self.project,self.tape_provider(),source)
        for child in self.editor.winfo_children():
            child.destroy()
        self.options=Fields(self.editor,[field("name","Fitting sheet"),field("actor","Wearer"),
                                         field("on","Date (YYYY-MM-DD)"),field("note","Wardrobe note")],self.data,4)
        self.options.pack(fill="x")
        measurements=self.data["measurements"]
        rules=self.data["rules"]
        left=Collection(self.editor,"Body measurements",measurements,[("Observation",190),"mm",("Note",185)],
            lambda:{"id":next_id("body",measurements),"label":"Measured span","measured":100,"note":""},
            lambda row:[field("id","Body field ID"),field("label","Measurement label"),field("measured","Actual mm","float"),field("note","Note")],
            lambda row:(row["label"],row["measured"],row["note"]),self.changed)
        left.pack(fill="x")
        def defaults():
            tape=self.tape_provider()["lines"]
            return {"id":next_id("fit",rules),"body":measurements[0]["id"] if measurements else "",
                    "tape":tape[0]["id"] if tape else "","factor":1,"ease_min":5,"ease_max":50}
        def definitions(row):
            return [field("id","Fitting rule"),field("body","Body field",choices=[item["id"] for item in measurements]),
                    field("tape","Tape line",choices=[item["id"] for item in self.tape_provider()["lines"]]),
                    field("factor","Garment reading multiplier","float"),field("ease_min","Minimum ease mm","float"),
                    field("ease_max","Maximum ease mm","float")]
        right=Collection(self.editor,"Ease rules",rules,["Body field","Tape line","Multiplier","Minimum","Maximum"],
            defaults,definitions,lambda row:(row["body"],row["tape"],row["factor"],row["ease_min"],row["ease_max"]),self.changed)
        right.pack(fill="x")

    def collect(self):
        return fit_document(self.project,self.tape_provider(),{**self.data,**self.options.values()})

    def calculate(self):
        review=fit_view(self.project,self.tape_provider(),self.collect(),self.size.get())
        self.results.refill((row["id"],(row["measurement"],row["source"],row["body_mm"],row["finished_mm"],row["ease"],row["result"]))
                            for row in review["checks"])
        self.flags.set(f"{review['identity']} · {review['size']} · {review['flagged']} fitting adjustment(s)")
        return review

    def document(self):
        review=self.calculate()
        return fitting_sheet(review,fitting_results(self.project,self.tape_provider(),self.collect()))
