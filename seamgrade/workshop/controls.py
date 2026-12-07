"""Small shared Tk forms for the workroom calculations."""

from dataclasses import dataclass
from pathlib import Path
import tkinter as tk
from tkinter import filedialog,messagebox,ttk

from seamgrade.design.model import write_text
from seamgrade.design.work_values import number_text


@dataclass(frozen=True)
class Field:
    key:str
    title:str
    mode:str="text"
    choices:tuple=()


def field(key,title,mode="text",choices=()):
    return Field(key,title,mode,tuple(choices))


def nice(value,places=2):
    if value is None:
        return "—"
    return f"{value:.{places}f}" if isinstance(value,float) else str(value)


def next_id(prefix,records):
    all_ids={row["id"] for row in records}
    order=1
    while f"{prefix}-{order}" in all_ids:
        order+=1
    return f"{prefix}-{order}"


class Fields(ttk.Frame):
    def __init__(self,owner,definitions,record,columns=2):
        super().__init__(owner)
        self.definitions=definitions
        self.variables={}
        self.controls={}
        for index,definition in enumerate(definitions):
            frame=ttk.Frame(self)
            row,column=divmod(index,columns)
            frame.grid(row=row,column=column,sticky="ew",padx=(0,9),pady=(3,5))
            self.columnconfigure(column,weight=1)
            value=record.get(definition.key)
            if definition.mode=="bool":
                variable=tk.BooleanVar(self,value=bool(value))
                control=ttk.Checkbutton(frame,text=definition.title,variable=variable)
            else:
                variable=tk.StringVar(self,value=value if value is not None else "")
                label=ttk.Label(frame,text=definition.title)
                label.pack(anchor="w")
                if definition.choices:
                    control=ttk.Combobox(frame,state="readonly",values=definition.choices,textvariable=variable,width=20)
                else:
                    control=ttk.Entry(frame,textvariable=variable,width=26)
            self.variables[definition.key]=variable
            self.controls[definition.key]=control
            control.pack(fill="x")

    def values(self):
        data={}
        for definition in self.definitions:
            value=self.variables[definition.key].get()
            if definition.mode in ("float","int"):
                value=number_text(value,definition.title,definition.mode=="int")
            data[definition.key]=value
        return data

    def select(self,key,choices):
        box=self.controls[key]
        box.configure(values=choices)
        if box.get() not in choices:
            box.set(choices[0] if choices else "")


def record_dialog(owner,title,definitions,defaults,accept,onopen=None):
    window=tk.Toplevel(owner)
    window.title(title)
    window.transient(owner)
    window.resizable(True,False)
    frame=ttk.Frame(window,padding=13)
    frame.pack(fill="both",expand=True)
    options=Fields(frame,definitions,defaults)
    options.pack(fill="x")
    if onopen:
        onopen(options)
    status=tk.StringVar(window)
    ttk.Label(frame,textvariable=status,style="WorkError.TLabel",wraplength=540).pack(anchor="w",pady=(5,6))
    actions=ttk.Frame(frame)
    actions.pack(fill="x")

    def save():
        try:
            accept(options.values())
            window.destroy()
        except (ValueError,KeyError) as issue:
            status.set(str(issue))

    def close():
        window.destroy()

    ttk.Button(actions,text="Apply",command=save).pack(side="left")
    ttk.Button(actions,text="Cancel",command=close).pack(side="left",padx=8)
    window.bind("<Escape>",lambda event:close())
    window.bind("<Return>",lambda event:save())
    window.wait_visibility()
    window.grab_set()
    windows=tuple(options.controls.values())
    if windows:
        windows[0].focus_set()
    return window


class Table(ttk.Frame):
    def __init__(self,owner,headers,height=6):
        super().__init__(owner)
        self.tree=ttk.Treeview(self,columns=list(range(len(headers))),show="headings",height=height,selectmode="browse")
        for index,item in enumerate(headers):
            title,width=item if isinstance(item,tuple) else (item,100)
            self.tree.heading(index,text=title)
            self.tree.column(index,width=width,minwidth=min(width,52),anchor="w",stretch=True)
        vertical=ttk.Scrollbar(self,orient="vertical",command=self.tree.yview)
        horizontal=ttk.Scrollbar(self,orient="horizontal",command=self.tree.xview)
        self.tree.configure(yscrollcommand=vertical.set,xscrollcommand=horizontal.set)
        self.tree.grid(row=0,column=0,sticky="nsew")
        vertical.grid(row=0,column=1,sticky="ns")
        horizontal.grid(row=1,column=0,sticky="ew")
        self.columnconfigure(0,weight=1)
        self.rowconfigure(0,weight=1)

    def refill(self,rows):
        previous=self.selected()
        self.tree.delete(*self.tree.get_children())
        for key,values in rows:
            self.tree.insert("","end",iid=str(key),values=[nice(item) for item in values])
        if previous and self.tree.exists(previous):
            self.tree.selection_set(previous)

    def selected(self):
        choice=self.tree.selection()
        return choice[0] if choice else None


class Collection(ttk.Frame):
    def __init__(self,owner,title,values,columns,defaults,fields_for,summary,changed,validate=None,configure=None):
        super().__init__(owner)
        self.items=values
        self.defaults=defaults
        self.fields_for=fields_for
        self.summary=summary
        self.changed=changed
        self.validate=validate
        self.setup_form=configure
        self.view=Table(self,columns,5)
        self.bar=ttk.Frame(self)
        self.bar.pack(fill="x",pady=(6,4))
        ttk.Label(self.bar,text=title,style="WorkTitle.TLabel").pack(side="left")
        ttk.Button(self.bar,text="Add",command=self.add).pack(side="right",padx=(4,0))
        ttk.Button(self.bar,text="Edit selected",command=self.edit).pack(side="right",padx=(4,0))
        ttk.Button(self.bar,text="Remove selected",command=self.drop).pack(side="right")
        self.view.pack(fill="both",expand=True)
        self.view.tree.bind("<Double-1>",lambda event:self.edit())
        self.draw()

    def draw(self):
        self.view.refill((row["id"],self.summary(row)) for row in self.items)

    def update(self,old,value):
        if old is not None and value["id"]!=old["id"]:
            raise ValueError("Edit the existing ID in its parent worksheet, or create a new record.")
        next=[row for row in self.items if old is None or row["id"]!=old["id"]]
        if any(row["id"]==value["id"] for row in next):
            raise ValueError("Each entry requires a unique ID.")
        if self.validate:
            value=self.validate(value)
        if old is None:
            self.items.append(value)
        else:
            self.items[self.items.index(old)]=value
        self.draw()
        self.changed()

    def picked(self):
        key=self.view.selected()
        return next((row for row in self.items if row["id"]==key),None)

    def add(self):
        trial=self.defaults()
        record_dialog(self.winfo_toplevel(),"New workroom row",self.fields_for(trial),trial,
                      lambda values:self.update(None,values),self.setup_form)

    def edit(self):
        row=self.picked()
        if row:
            record_dialog(self.winfo_toplevel(),"Edit workroom row",self.fields_for(row),row,
                          lambda values:self.update(row,values),self.setup_form)

    def drop(self):
        row=self.picked()
        if row and messagebox.askyesno("Remove row",f"Remove {row['id']} from this input worksheet?",parent=self):
            self.items.remove(row)
            self.draw()
            self.changed()


def save_output(owner,mime,filename,consume):
    label,extension=mime
    destination=filedialog.asksaveasfilename(parent=owner,initialfile=filename,defaultextension=extension,
                                             filetypes=[(label,"*"+extension)])
    if not destination:
        return None
    path=Path(destination)
    write_text(path,consume())
    return path
