"""Estimate actual sewing operation lengths, thread and stage-work totals."""

from seamgrade.design.work_values import identity,indexed,line,many,object_fields,quantity,stamp
from seamgrade.handoff.patterns import prepare


OPERATIONS=("pair","edge","basting")


def sewing_defaults(project,today):
    pairs=[{"id":"m-"+str(index),"mode":"pair","ref":match.id,"piece":"",
            "machine":"lockstitch","passes":1,"perimeter":False,"minutes":2}
           for index,match in enumerate(project.matches,1)]
    return {"name":project.name+" machine order","date":today,"operator":"","allowance":60,"efficiency":.75,
            "rates":[{"id":"lockstitch","label":"Lockstitch","speed":850,"ratio":2.5},
                     {"id":"overlock","label":"Overlock","speed":920,"ratio":5.5}],
            "jobs":pairs[:60]}


def machine(raw):
    object_fields(raw,"id label speed ratio","Machine")
    return {"id":identity(raw["id"],"Machine ID"),"label":line(raw["label"],58,"Machine name"),
            "speed":quantity(raw["speed"],15,6000,"Sewing speed in mm per minute"),
            "ratio":quantity(raw["ratio"],1,15,"Thread consumption multiplier")}


def operation(raw,project,types):
    object_fields(raw,"id mode ref piece machine passes perimeter minutes","Workshop operation")
    code=identity(raw["id"],"Operation ID")
    mode=raw["mode"]
    if mode not in OPERATIONS:
        raise ValueError("Unknown assembly operation.")
    if not isinstance(raw["machine"],str) or raw["machine"] not in types:
        raise ValueError("Each operation requires a known machine.")
    if type(raw["perimeter"]) is not bool or not isinstance(raw["piece"],str) or not isinstance(raw["ref"],str):
        raise ValueError("Operation coordinates are incomplete.")
    if mode=="pair":
        if not any(match.id==raw["ref"] for match in project.matches):
            raise ValueError("Pair work references a seam pair missing from the project.")
    else:
        if raw["piece"] not in project.pieces:
            raise ValueError("Work references a piece missing from the project.")
        if not raw["perimeter"] and not any(edge.id==raw["ref"] for edge in project.pieces[raw["piece"]].edges):
            raise ValueError("Choose an existing edge for piece work.")
    return {"id":code,"mode":mode,"ref":raw["ref"],"piece":raw["piece"],"machine":raw["machine"],
            "passes":quantity(raw["passes"],1,8,"Pass count",integer=True),"perimeter":raw["perimeter"],
            "minutes":quantity(raw["minutes"],0,120,"Setup minutes")}


def machine_document(project,raw):
    object_fields(raw,"name date operator allowance efficiency rates jobs","Machine order")
    types=indexed([machine(item) for item in many(raw["rates"],12,"Machines")])
    jobs=indexed([operation(item,project,types) for item in many(raw["jobs"],60,"Work operations")])
    return {"name":line(raw["name"],74,"Machine order name"),"date":stamp(raw["date"],"Work order date"),
            "operator":line(raw["operator"],55,"Operator",True),
            "allowance":quantity(raw["allowance"],0,500,"Thread ends per pass in mm"),
            "efficiency":quantity(raw["efficiency"],.15,1,"Estimated speed fraction"),
            "rates":list(types.values()),"jobs":list(jobs.values())}


def measure_job(proof,row):
    if row["mode"]=="pair":
        match=proof.walks[row["ref"]]
        return max(match.left_length,match.right_length),match.match.name,match.fits
    piece=proof.pieces[row["piece"]]
    if row["perimeter"]:
        return sum(trace.length for trace in piece.traces.values()),piece.piece.name+" outline",True
    return piece.traces[row["ref"]].length,piece.piece.name+" · "+row["ref"],True


def assembly_forecast(project,raw,size):
    config=machine_document(project,raw)
    proof=prepare(project,size)
    machines=indexed(config["rates"])
    rows=[]
    for row in config["jobs"]:
        length,caption,ready=measure_job(proof,row)
        rate=machines[row["machine"]]
        machine_mm=length*row["passes"]
        thread_mm=machine_mm*rate["ratio"]+row["passes"]*config["allowance"]
        run=machine_mm/(rate["speed"]*config["efficiency"])
        rows.append({**row,"caption":caption,"machine_name":rate["label"],"ready":ready,
                     "mm":machine_mm,"minutes_total":row["minutes"]+run,"thread_m":thread_mm/1000})
    totals=[]
    for machine_id,rate in machines.items():
        items=[row for row in rows if row["machine"]==machine_id]
        totals.append({"machine":rate["label"],"work":len(items),"minutes":sum(row["minutes_total"] for row in items),
                       "thread_m":sum(row["thread_m"] for row in items)})
    return {"name":config["name"],"date":config["date"],"size":size,"operator":config["operator"],
            "rows":rows,"totals":totals,"blockers":len(proof.issues)+sum(not row["ready"] for row in rows),
            "minutes":sum(row["minutes_total"] for row in rows),"thread_m":sum(row["thread_m"] for row in rows)}
