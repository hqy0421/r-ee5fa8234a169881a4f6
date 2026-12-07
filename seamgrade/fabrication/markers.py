"""Place conservative cutting boxes on physical fabric rolls and retain each real contour."""

from dataclasses import dataclass
import math

from seamgrade.design.workroom import cloth_document
from seamgrade.fabrication.cutting import build,CutError,signed_area
from seamgrade.grade.geometry import resolve


@dataclass(frozen=True)
class Slot:
    x: float
    y: float
    width: float
    height: float

    def area(self):
        return self.width*self.height


def bounds(points):
    coords=list(points)
    return tuple(func(point[axis] for point in coords) for func in (min,max) for axis in (0,1))


def vector_for(point,angle):
    a,b=point
    if angle==90:
        return -b,a
    if angle==180:
        return -a,-b
    return a,b


def rotation_choices(mode):
    if mode=="crosswise":
        return 0,90
    if mode=="reversible":
        return 0,180
    return (0,)


def oriented(cut,angle):
    out=tuple(vector_for(point,angle) for point in cut.contour)
    x,y,right,bottom=bounds(out)
    return (x,y),(right-x,bottom-y)


def new_marker(roll):
    width=roll["width"]-2*roll["edge"]
    length=roll["length"]-2*roll["ends"]
    free=[Slot(roll["edge"],roll["ends"],width,length)]
    return {"roll":roll,"free":free,"pieces":[]}


def _split(room,width,height):
    split= []
    spare_y=room.height-height
    spare_x=room.width-width
    if spare_x > 1e-8:
        split.append(Slot(room.x+width,room.y,spare_x,height))
    if spare_y > 1e-8:
        split.append(Slot(room.x,room.y+height,room.width,spare_y))
    return split


def _variants(lanes,cut,mode,margin):
    for index,lane in enumerate(lanes):
        for location,space in enumerate(lane["free"]):
            for angle in rotation_choices(mode):
                corner, spans=oriented(cut,angle)
                width,height=[value+2*margin for value in spans]
                if width>space.width+1e-8 or height>space.height+1e-8:
                    continue
                last=max((row["y"]+row["height"] for row in lane["pieces"]),default=lane["roll"]["ends"])
                used=max(last,space.y+height)
                spare=space.width-width
                rating=(index,used-last,space.y,spare,space.x,angle)
                yield rating,lane,location,space,corner,angle,width,height


def _cuts_by_size(project,orders):
    selectors={size:resolve(project,size) for size in dict.fromkeys(row["size"] for row in orders)}
    options={}
    for key in dict.fromkeys((row["size"],row["piece"]) for row in orders):
        size,name=key
        try:
            options[key]=build(selectors[size][name])
        except CutError as issue:
            options[key]=str(issue)
    return options


def _requests(document,cuts,failures):
    parts=[]
    for row in document["orders"]:
        cut=cuts[row["size"],row["piece"]]
        if isinstance(cut,str):
            failures.append({"line":row["id"],"piece":row["piece"],"size":row["size"],"copy":None,"reason":cut})
            continue
        _, (w,h)=oriented(cut,0)
        for index in range(1,row["copies"]+1):
            parts.append((row,cut,index,w,h))
    def value(item):
        row,_,index,w,h=item
        weight = h if document["packing"]=="length-first" else w*h
        return -row["priority"],-weight,-max(w,h),row["id"],index
    return sorted(parts,key=value)


def _record(request,cut,index,slot,corner,turn,margin,width,height):
    shift=(slot.x+margin-corner[0],slot.y+margin-corner[1])
    def pose(point):
        x,y=vector_for(point,turn)
        return x+shift[0],y+shift[1]

    return {
        "line":request["id"],"piece":request["piece"],"size":request["size"],"copy":index,
        "name":cut.graded.piece.name,"turn":turn,"x":slot.x,"y":slot.y,"width":width,"height":height,
        "contour":tuple(pose(pt) for pt in cut.contour),"seam":tuple(pose(pt) for pt in cut.seam),
        "notches":[{"name":notch.name,"tip":pose(notch.tip),"rim":pose(notch.rim)} for notch in cut.notches],
        "area":abs(signed_area(cut.contour)),
    }


def intersected(a,b):
    return (a["x"]<b["x"]+b["width"]-1e-7 and b["x"]<a["x"]+a["width"]-1e-7 and
            a["y"]<b["y"]+b["height"]-1e-7 and b["y"]<a["y"]+a["height"]-1e-7)


def check_marker(roll,placements):
    for index,item in enumerate(placements):
        if any(intersected(item,other) for other in placements[index+1:]):
            raise ValueError("Physical cut clearances overlap.")
        low,top=roll["edge"],roll["ends"]
        bottom=roll["length"]-top
        right=roll["width"]-low
        if (item["x"]<low-1e-7 or item["y"]<top-1e-7 or item["x"]+item["width"]>right+1e-7 or
                item["y"]+item["height"]>bottom+1e-7):
            raise ValueError("A cutting footprint runs outside usable cloth.")
        for x,y in item["contour"]:
            if x<item["x"]-1e-7 or y<item["y"]-1e-7 or x>item["x"]+item["width"]+1e-7 or y>item["y"]+item["height"]+1e-7:
                raise ValueError("Physical contour runs outside its clearance footprint.")


def _reserve(lane):
    roll=lane["roll"]
    placements=lane["pieces"]
    check_marker(roll,placements)
    amount=roll["ends"]+max((row["y"]+row["height"] for row in placements),default=-roll["ends"])
    used_area=roll["width"]*amount
    cut_area=math.fsum(row["area"] for row in placements)
    usable=roll["length"]-amount
    return {"roll":roll,"pieces":placements,"length":amount,"remnant":usable,
            "area":cut_area,"utilization":cut_area/used_area if used_area else 0,
            "cost":math.ceil(amount/1000*roll["cost"]),
            "free":[row for row in lane["free"] if row.y<amount]}


def place_patterns(project,raw):
    document=cloth_document(project,raw)
    rolls=[new_marker(roll) for roll in document["rolls"]]
    cuts=_cuts_by_size(project,document["orders"])
    failures=[]
    margin=document["clearance"]
    requests=_requests(document,cuts,failures)
    for request,cut,copy,_,_ in requests:
        option=min(_variants(rolls,cut,request["turn"],margin),key=lambda row:row[0],default=None)
        if not option:
            failures.append({"line":request["id"],"piece":request["piece"],"size":request["size"],
                             "copy":copy,"reason":"No usable cloth rectangle fits this footprint with the declared grain and clearance."})
            continue
        _,lane,at,slot,corner,angle,width,height=option
        lane["pieces"].append(_record(request,cut,copy,slot,corner,angle,margin,width,height))
        lane["free"][at:at+1]=_split(slot,width,height)
    plans=[_reserve(roll) for roll in rolls]
    requested=sum(row["copies"] for row in document["orders"])
    placed=sum(len(row["pieces"]) for row in plans)
    return {
        "name":document["name"],"project":project.name,"rolls":plans,"missing":failures,
        "summary":{"pieces":requested,"placed":placed,"mm":sum(row["length"] for row in plans),
                   "cost":sum(row["cost"] for row in plans)},
        "clearance":margin,"packing":document["packing"],
    }
