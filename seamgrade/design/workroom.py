"""Store a cutting room's independent roll and preparation worksheet."""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

from seamgrade.design.model import encode, write_text
from seamgrade.design.work_values import identity, indexed, line, many, object_fields, quantity


ORIENTATIONS = ("warp", "reversible", "crosswise")


def stock_roll(raw):
    object_fields(raw,"id label width length edge ends place cost","Fabric roll")
    width=quantity(raw["width"],100,2800,"Roll width")
    length=quantity(raw["length"],100,25000,"Roll length")
    return {"id":identity(raw["id"],"Roll ID"),"label":line(raw["label"],64,"Roll label"),
            "width":width,"length":length,"edge":quantity(raw["edge"],0,width/5,"Each selvage margin"),
            "ends":quantity(raw["ends"],0,length/5,"Each end allowance"),
            "place":line(raw["place"],55,"Storage position"),
            "cost":quantity(raw["cost"],0,200_000,"Cost in cents per metre")}


def demand_card(raw,project):
    object_fields(raw,"id size piece copies turn priority","Cut room quantity")
    if not isinstance(raw["size"],str) or raw["size"] not in project.sizes:
        raise ValueError("Choose an available pattern size.")
    if not isinstance(raw["piece"],str) or raw["piece"] not in project.pieces:
        raise ValueError("Choose a known piece from the project.")
    turn=raw["turn"]
    if turn not in ORIENTATIONS:
        raise ValueError("Choose straight, reversible, or crosswise placement.")
    return {"id":identity(raw["id"],"Quantity line"),"size":raw["size"],"piece":raw["piece"],
            "copies":quantity(raw["copies"],1,30,"Cut quantity",integer=True),"turn":turn,
            "priority":quantity(raw["priority"],0,9,"Cut priority",integer=True)}


def cloth_document(project,raw):
    object_fields(raw,"name rolls orders clearance packing","Cut room plan")
    rolls=[stock_roll(row) for row in many(raw["rolls"],12,"Fabric rolls")]
    orders=[demand_card(row,project) for row in many(raw["orders"],80,"Cut room lines")]
    if sum(row["copies"] for row in orders)>240:
        raise ValueError("Cut room request is limited to 240 individual pieces.")
    if raw["packing"] not in ("length-first","area-first"):
        raise ValueError("Choose the length-first or area-first order.")
    return {"name":line(raw["name"],70,"Cut room sheet"),"rolls":list(indexed(rolls).values()),
            "orders":list(indexed(orders).values()),"clearance":quantity(raw["clearance"],0,80,"Clearance around each piece"),
            "packing":raw["packing"]}


def cloth_defaults(project,size):
    return {"name":project.name+" marker","rolls":[
        {"id":"roll-main","label":"Stage cotton","width":1150,"length":3500,"edge":28,"ends":70,
         "place":"Cutting shelf one","cost":1800},
        {"id":"roll-end","label":"Short end piece","width":820,"length":780,"edge":22,"ends":35,
         "place":"Remnant shelf","cost":0},
    ],"orders":[{"id":"piece-"+str(index),"size":size,"piece":piece.id,"copies":1,"turn":"warp","priority":0}
                for index,piece in enumerate(project.pieces.values(),1)],"clearance":12,"packing":"length-first"}


def project_fingerprint(project):
    text=json.dumps(encode(project),sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False)
    return sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class WorkroomSheet:
    category: str
    source: str
    project: str
    data: dict

    def before_save(self):
        return {"format":"seamgrade-workroom/v1","category":self.category,"source":self.source,
                "project":self.project,"data":self.data}


def deserialize(path,category):
    if Path(path).stat().st_size>240_000:
        raise ValueError("Workroom input file exceeds 240 KB.")
    raw=json.loads(Path(path).read_text(encoding="utf-8-sig"))
    object_fields(raw,"format category source project data","Workroom file")
    if raw["format"]!="seamgrade-workroom/v1" or raw["category"]!=category:
        raise ValueError("Select a workbook from the same workroom drawer.")
    source=raw["source"]
    if not isinstance(source,str) or len(source)!=64 or any(char not in "0123456789abcdef" for char in source):
        raise ValueError("Workroom file has no valid source digest.")
    if not isinstance(raw["data"],dict):
        raise ValueError("Workroom file has no input data.")
    return WorkroomSheet(category,source,line(raw["project"],100,"Source project"),raw["data"])


def store_workroom(path,category,project,data):
    folder=WorkroomSheet(category,project_fingerprint(project),project.name,data)
    write_text(Path(path),json.dumps(folder.before_save(),indent=2,ensure_ascii=False,allow_nan=False)+"\n")
