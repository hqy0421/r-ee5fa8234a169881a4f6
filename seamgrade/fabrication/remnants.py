"""Find rectangular reuse areas left by reserved part footprints."""

from seamgrade.design.work_values import line,object_fields,quantity
from seamgrade.fabrication.markers import intersected


def remnant_input(raw):
    object_fields(raw,"name across along minimum shelf","Remnant sorting")
    return {"name":line(raw["name"],75,"Remnant worksheet"),
            "across":quantity(raw["across"],40,2000,"Minimum width"),
            "along":quantity(raw["along"],40,5000,"Minimum length"),
            "minimum":quantity(raw["minimum"],.001,30,"Minimum salvage area"),
            "shelf":line(raw["shelf"],50,"Remnant shelf")}


def initial_remnants(project):
    return {"name":project.name+" reuse strips","across":220,"along":270,"minimum":.08,"shelf":"Small roll rack"}


def usable_strip(slot,lane):
    roll=lane["roll"]
    # The folded full-width remainder is already in the physical roll allowance.
    high=min(slot.y+slot.height,lane["length"]-roll["ends"])
    low=slot.y
    if high-low<=0:
        return None
    area=slot.width*(high-low)/1e6
    box={"x":slot.x,"y":low,"width":slot.width,"height":high-low}
    if any(intersected(box,row) for row in lane["pieces"]):
        raise ValueError("An apparent reuse strip overlaps a reserved cut.")
    return {**box,"area":area,"type":"Part-length strip"}


def remainder_report(marker,raw):
    settings=remnant_input(raw)
    sections=[]
    discarded=[]
    for lane in marker["rolls"]:
        roll=lane["roll"]
        tail=lane["remnant"]-roll["ends"]
        if not lane["pieces"]:
            continue
        strips=[check for slot in lane["free"] if (check:=usable_strip(slot,lane))]
        if tail>0:
            across=roll["width"]-2*roll["edge"]
            strips.append({"x":roll["edge"],"y":lane["length"],"width":across,"height":tail,
                           "area":across*tail/1e6,"type":"Full-width roll remainder"})
        strips.sort(key=lambda item:(item["y"],item["x"]))
        for count,strip in enumerate(strips,1):
            value={**strip,"roll":roll["id"],"label":roll["id"]+" R"+str(count),"origin":roll["place"]}
            accepted=(strip["width"]>=settings["across"] and strip["height"]>=settings["along"] and strip["area"]>=settings["minimum"])
            if accepted:
                sections.append(value)
            else:
                discarded.append(value)
    return {"name":settings["name"],"shelf":settings["shelf"],"marker":marker["project"],
            "kept":sections,"discarded":discarded,"kept_area":sum(item["area"] for item in sections),
            "estimated":bool(marker["missing"])}
