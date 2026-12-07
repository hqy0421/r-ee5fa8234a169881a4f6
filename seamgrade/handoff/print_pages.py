"""Write a literal-size tiled print job and a page index."""

from copy import deepcopy
from html import escape
from xml.etree import ElementTree as ET

from seamgrade.fabrication.print_grid import neighbors,registration_lines
from seamgrade.handoff.patterns import fmt,text_at
from seamgrade.handoff.work_sheets import page,table


def positioned(parent,x1,y1,x2,y2,stroke="#64745d",kind="guide",width=".24"):
    return ET.SubElement(parent,"line",x1=fmt(x1),y1=fmt(y1),x2=fmt(x2),y2=fmt(y2),
                         attrib={"stroke":stroke,"stroke-width":width,"class":kind})


def ticks(parent,tile,model):
    lines=registration_lines(tile,model["paper"]["overlap"],model)
    for orientation,leading in lines:
        if orientation=="vertical":
            mark=positioned(parent,leading,0,leading,tile.height,width=".2",kind="register")
            mark.set("stroke-dasharray","3 4")
            for across in (7,tile.height-7):
                positioned(parent,leading-2,across,leading+2,across,kind="register-cross")
                positioned(parent,leading,across-2,leading,across+2,kind="register-cross")
        else:
            mark=positioned(parent,0,leading,tile.width,leading,width=".2",kind="register")
            mark.set("stroke-dasharray","3 4")
            for across in (7,tile.width-7):
                positioned(parent,across-2,leading,across+2,leading,kind="register-cross")
                positioned(parent,across,leading-2,across,leading+2,kind="register-cross")


def tile_vector(tile,model):
    width,height=tile.width,tile.height
    root=ET.Element("svg",xmlns="http://www.w3.org/2000/svg",
                    width=fmt(width)+"mm",height=fmt(height)+"mm",
                    viewBox=f"0 0 {fmt(width)} {fmt(height)}",attrib={"data-page":tile.label()})
    ET.SubElement(root,"rect",x="0",y="0",width=fmt(width),height=fmt(height),fill="white",stroke="#777f72",
                  attrib={"stroke-width":".32"})
    defs=ET.SubElement(root,"defs")
    cut=ET.SubElement(defs,"clipPath",id="crop-"+tile.label())
    ET.SubElement(cut,"rect",x="0",y="0",width=fmt(width),height=fmt(height))
    plate=ET.SubElement(root,"g",attrib={"clip-path":"url(#crop-"+tile.label()+")"})
    shift=ET.SubElement(plate,"g",transform=f"translate({fmt(-tile.x)} {fmt(-tile.y)})")
    for original in model["root"]:
        keep=deepcopy(original)
        for node in keep.iter():
            node.tag=node.tag.split("}",1)[-1]
        shift.append(keep)
    ticks(root,tile,model)
    badge=ET.SubElement(root,"g",attrib={"class":"sheet-code"})
    ET.SubElement(badge,"rect",x="1",y="1",width="25",height="7",fill="#fffff4",opacity=".88")
    text_at(badge,2,6,tile.label(),3.6)
    return ET.tostring(root,encoding="unicode")


def print_styles(printer):
    width,height,margin=printer["width"],printer["height"],printer["margin"]
    return (
        f"@page{{size:{fmt(width)}mm {fmt(height)}mm;margin:{fmt(margin)}mm}}"+
        "body{margin:0;font:11pt system-ui;color:#2f443b}section{break-after:page;page-break-after:always}"
        "section:last-of-type{break-after:auto;page-break-after:auto}svg{display:block;max-width:none}"
        ".top{margin-bottom:12px}.instructions{padding:8px 12px}.index{margin:6px 0}"
        ".index td,.index th{border:1px solid #96a590;padding:4px}.index table{border-collapse:collapse}"
        "@media screen{section{margin:6mm auto;border:1px solid #b1b9aa;width:max-content}body{background:#e9eee4}}"
        "@media print{.instructions{display:none}section{padding:0;border:0;margin:0}}"
    )


def print_deck(model,title):
    styles=print_styles(model["paper"])
    name=escape(title,quote=True)
    listing=[]
    markup=[]
    for tile in model["pages"]:
        before,after=neighbors(tile,model)
        sequence=", ".join(f"{label} {identifier}" for label,identifier in [*before,*after])
        listing.append((tile.label(),fmt(tile.x),fmt(tile.y),sequence or "Single page"))
        markup.append('<section id="'+tile.label()+'">'+tile_vector(tile,model)+'</section>')
    intro=(f'<div class=instructions><h1>{name}</h1><p>{len(listing)} pages, '
           f'{model["rows"]} down by {model["columns"]} across. Print at actual size without browser headers. '
           f'Align matching crosses and overlap {model["paper"]["overlap"]:g} mm before trimming.</p>'
           '<div class=index>'+table(("Page","Source x mm","Source y mm","Join to"),listing)+'</div></div>')
    return ('<!doctype html><html lang="en"><meta charset="utf-8"><title>'+name+'</title><style>'+
            styles+'</style><body>'+intro+"".join(markup)+"</body></html>\n")


def registration_index(model):
    rows=[]
    for tile in model["pages"]:
        before,after=neighbors(tile,model)
        rows.append((tile.label(),fmt(tile.x),fmt(tile.y)," · ".join(label+" "+key for label,key in before+after) or "—"))
    inner=table(("Page","Source x mm","Source y mm","Join to"),rows)
    return page("Printer assembly index",inner+"<p>Use the true-scale print pages for physical assembly.</p>")
