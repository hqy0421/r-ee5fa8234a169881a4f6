"""Allocate actual cut copies into labeled wardrobe kits."""

from seamgrade.design.work_values import identity,indexed,line,many,object_fields,quantity,stamp


def new_kit_list(project,today):
    first=project.sizes[0]
    return {"name":project.name+" kit handoff","date":today,"rack":"Wardrobe shelf","kits":[
        {"id":"one","label":"Dress rehearsal kit","wearer":"Stage sample","size":first,
         "date":today,"pieces":[{"id":piece.id,"copies":1} for piece in project.pieces.values()],"note":""}
    ]}


def _pieces(entries,project):
    seen=set()
    rows=[]
    for part in many(entries,40,"Kit pieces"):
        object_fields(part,"id copies","Kit piece")
        key=part["id"]
        if not isinstance(key,str) or key not in project.pieces or key in seen:
            raise ValueError("Kit piece is unknown or already listed.")
        seen.add(key)
        rows.append({"id":key,"copies":quantity(part["copies"],1,50,"Kit copies",integer=True)})
    return rows


def kit_entry(raw,project):
    object_fields(raw,"id label wearer size date pieces note","Kit record")
    if raw["size"] not in project.sizes:
        raise ValueError("A kit needs one currently graded size.")
    return {"id":identity(raw["id"],"Kit ID"),"label":line(raw["label"],58,"Kit label"),
            "wearer":line(raw["wearer"],52,"Wearer"),"size":raw["size"],"date":stamp(raw["date"],"Needed date"),
            "pieces":_pieces(raw["pieces"],project),"note":line(raw["note"],115,"Dressing room note",True)}


def kit_list(raw,project):
    object_fields(raw,"name date rack kits","Kit list")
    items=indexed([kit_entry(row,project) for row in many(raw["kits"],32,"Wardrobe kits")])
    return {"name":line(raw["name"],75,"Kit worksheet"),"date":stamp(raw["date"],"Handoff date"),
            "rack":line(raw["rack"],60,"Receiving shelf or room"),"kits":list(items.values())}


def _marker_units(project,marker):
    stock={}
    for row in marker["rolls"]:
        roll=row["roll"]
        for piece in row["pieces"]:
            key=piece["piece"],piece["size"]
            source=stock.setdefault(key,[])
            source.append({"marker":roll["id"],"line":piece["line"],"copy":piece["copy"],"size":piece["size"],
                           "piece":piece["piece"],"description":project.pieces[piece["piece"]].name,"v":piece["y"]})
    for units in stock.values():
        units.sort(key=lambda row:(row["marker"],row["v"],row["line"],row["copy"]))
    return stock


def fit_kits(project,marker,raw):
    box=kit_list(raw,project)
    pool=_marker_units(project,marker)
    taken=[]
    warnings=[]
    for kit in sorted(box["kits"],key=lambda row:(row["date"],row["id"])):
        received=[]
        for demand in kit["pieces"]:
            name=project.pieces[demand["id"]].name
            units=pool.get((demand["id"],kit["size"]),[])
            needed=demand["copies"]
            provides=units[:needed]
            del units[:needed]
            received.extend(provides)
            short=needed-len(provides)
            if short:
                warnings.append({"kit":kit["id"],"piece":name,"size":kit["size"],"count":short})
        taken.append({**kit,"assigned":received,"complete":len(received)==sum(row["copies"] for row in kit["pieces"])})
    left=[]
    for order in pool.values():
        left.extend(order)
    return {"name":box["name"],"rack":box["rack"],"date":box["date"],"kits":taken,
            "missing":warnings,"unassigned":left,"source":marker["project"]}


def parse_parts(source,project):
    result=[]
    for row in source.split(","):
        if not row.strip():
            continue
        fields=row.strip().split("=",1)
        if len(fields)!=2 or not fields[1].strip().isdigit():
            raise ValueError("Enter piece quantities as piece=2, other-piece=1.")
        result.append({"id":fields[0].strip(),"copies":int(fields[1])})
    return _pieces(result,project)


def format_parts(source):
    return ", ".join(f"{row['id']}={row['copies']}" for row in source)
