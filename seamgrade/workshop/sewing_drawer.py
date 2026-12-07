"""Desktop machine settings and a measured sewing-work worksheet."""

import tkinter as tk
from tkinter import ttk

from seamgrade.fit.operations import OPERATIONS,assembly_forecast,machine,machine_document,operation,sewing_defaults
from seamgrade.handoff.work_sheets import assembly_sheet
from seamgrade.workshop.controls import Collection,Fields,Table,field,next_id


class SewingDrawer(ttk.Frame):
    category="sewing"
    title="Sewing operations"

    def __init__(self,owner,project,size,tape_provider,today,changed):
        super().__init__(owner,padding=9)
        self.project=project
        self.size=size
        self.changed=changed
        self.fields=ttk.Frame(self)
        self.fields.pack(fill="x")
        self.summary=tk.StringVar(self)
        ttk.Label(self,textvariable=self.summary).pack(anchor="w",pady=(8,4))
        self.results=Table(self,[("Operation",210),"Machine","Passes","Travel mm","Thread m","Time min","Seam check"],6)
        self.results.pack(fill="both",expand=True)
        self.machines=Table(self,[("Machine",165),"Operations","Total min","Thread m"],3)
        self.machines.pack(fill="x",pady=(5,0))
        self.replace(sewing_defaults(project,today))

    def replace(self,raw):
        self.data=machine_document(self.project,raw)
        for child in self.fields.winfo_children():
            child.destroy()
        self.entry=Fields(self.fields,[field("name","Working order"),field("date","Date (YYYY-MM-DD)"),
                                       field("operator","Operator"),field("allowance","Thread ends each pass mm","float"),
                                       field("efficiency","Speed fraction","float")],self.data,5)
        self.entry.pack(fill="x")
        machines,jobs=self.data["rates"],self.data["jobs"]
        rack=ttk.Panedwindow(self.fields,orient="horizontal")
        rack.pack(fill="x")
        cabinet=Collection(rack,"Machines",machines,[("Name",160),"Speed mm/min","Thread multiplier"],
            lambda:{"id":next_id("machine",machines),"label":"Machine","speed":800,"ratio":3},
            lambda row:[field("id","Machine ID"),field("label","Display name"),
                        field("speed","Working speed mm/min","float"),field("ratio","Thread multiplier","float")],
            lambda row:(row["label"],row["speed"],row["ratio"]),self.changed,machine)
        def defaults():
            match=self.project.matches[0].id if self.project.matches else ""
            first=next(iter(self.project.pieces.values()))
            return {"id":next_id("job",jobs),"mode":"pair" if match else "edge","ref":match or first.edges[0].id,"piece":first.id,
                    "machine":machines[0]["id"] if machines else "","passes":1,"perimeter":False,"minutes":2}
        def definitions(row):
            return [field("id","Operation ID"),field("mode","Work on",choices=OPERATIONS),
                    field("piece","Piece for edge work",choices=self.project.pieces),
                    field("ref","Pair or edge ID"),
                    field("machine","Machine",choices=[row["id"] for row in machines]),field("passes","Pass count","int"),
                    field("minutes","Setup minutes","float"),field("perimeter","All around this piece","bool")]
        def configure(options):
            info=ttk.Label(options,wraplength=510)
            info.grid(row=7,column=0,columnspan=2,sticky="w")
            def show(*args):
                mode=options.variables["mode"].get()
                piece=options.variables["piece"].get()
                values=[item.id for item in self.project.matches] if mode=="pair" else [
                    item.id for item in self.project.pieces[piece].edges] if piece in self.project.pieces else []
                info.configure(text="Existing IDs: "+", ".join(values))
            for name in ("mode","piece"):
                options.variables[name].trace_add("write",show)
            show()
        queue=Collection(rack,"Operations",jobs,["Type","Reference","Machine","Passes"],
            defaults,definitions,lambda row:(row["mode"],row["ref"],row["machine"],row["passes"]),self.changed,
            lambda raw:operation(raw,self.project,{row["id"] for row in machines}),configure)
        rack.add(cabinet,weight=2)
        rack.add(queue,weight=3)

    def collect(self):
        return machine_document(self.project,{**self.data,**self.entry.values()})

    def calculate(self):
        current=assembly_forecast(self.project,self.collect(),self.size.get())
        self.results.refill((row["id"],(row["caption"],row["machine_name"],row["passes"],row["mm"],row["thread_m"],
                                       row["minutes_total"],"OK" if row["ready"] else "Review pair")) for row in current["rows"])
        self.machines.refill((str(index),(row["machine"],row["work"],row["minutes"],row["thread_m"]))
                             for index,row in enumerate(current["totals"]))
        self.summary.set(f"{current['size']} · {current['minutes']:.2f} min · {current['thread_m']:.2f} m thread"
                         +f" · {current['blockers']} result(s) need review")
        return current

    def document(self):
        return assembly_sheet(self.calculate())
