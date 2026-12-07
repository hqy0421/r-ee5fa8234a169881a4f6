"""Write portable, printable reports from the dedicated workroom drawers."""

from html import escape
from xml.etree import ElementTree as ET
import csv
from io import StringIO

from seamgrade.handoff.patterns import fmt,pairs,text_at


def text(value):
    return escape(str(value) if value is not None else "—",quote=True)


def table(headers,rows):
    def make(values,tag):
        return "<tr>"+"".join(f"<{tag}>{text(value)}</{tag}>" for value in values)+"</tr>"
    return "<table><thead>"+make(headers,"th")+"</thead><tbody>"+"".join(make(row,"td") for row in rows)+"</tbody></table>"


def page(title,detail):
    style=(
        "body{margin:13mm;color:#243947;font:11pt system-ui}h1{font-size:21pt}h2{font-size:13pt;margin-top:18px}"
        "table{width:100%;border-collapse:collapse;margin:8px 0 13px}td,th{border:1px solid #81939c;padding:5px 8px;text-align:left}"
        "th{background:#e7edf0}thead{display:table-header-group}tr{break-inside:avoid}.sign{border-bottom:1px solid; padding:6px}"
        "@media print{body{margin:0}}svg{max-width:100%;height:auto}"
    )
    return ('<!doctype html><html lang="en"><meta charset="utf-8"><title>'+text(title)+'</title><style>'+style+
            "</style><body><h1>"+text(title)+"</h1>"+detail+"</body></html>\n")


def mm(value,places=2):
    return "—" if value is None else f"{value:.{places}f}"


def tape_sheet(project,model,matrix):
    list_sizes=matrix["sizes"]
    xrows=[]
    for row in matrix["rows"]:
        lookup={entry["size"]:entry for entry in row["entries"]}
        xrows.append((row["name"], row["piece"], *(mm(lookup[size]["measured"]) for size in list_sizes),mm(row["span"])))
    sizes=table(("Tape line","Piece",*list_sizes,"Range mm"),xrows)
    measures=table(("Name","Type","Measured mm","Target mm","Difference mm","Allowed ± mm","Check"),[
        (row["name"],row["kind"],mm(row["measured"]),mm(row["target"]) if row["target"] else "Reference",
         mm(row["delta"]),mm(row["tolerance"]),row["status"])
        for row in model["tape"]])
    summary=table(("Piece","Outline width mm","Outline height mm","Sew length mm","Area mm²","Notches"),[
        (row["name"],mm(row["width"]),mm(row["height"]),mm(row["perimeter"]),mm(row["area"],0),row["notches"])
        for row in model["shapes"].values()])
    intro="<p>"+text(project.name)+" · "+text(model["size"])+" · actual geometry in millimetres.</p>"
    return page(model["name"],intro+"<h2>Current size</h2>"+measures+
                "<h2>Outline survey</h2>"+summary+"<h2>Across existing sizes</h2>"+sizes)


def fitting_sheet(model,all_sizes):
    detail=table(("Check","Pattern source","Finished mm","Body mm","Ease mm","Available band mm","Finding"),[
        (row["measurement"],row["source"],mm(row["finished_mm"]),mm(row["body_mm"]),mm(row["ease"]),
         f"{row['ease_min']:g} to {row['ease_max']:g}",row["result"])
        for row in model["checks"]])
    other=table(("Size","Body checks","Flagged"),[(row["size"],len(row["checks"]),row["flagged"]) for row in all_sizes])
    name="<p>"+text(model["identity"])+" · "+text(model["date"])+" · size "+text(model["size"])+"</p>"
    note="<p>"+text(model["note"])+"</p>" if model["note"] else ""
    return page(model["name"],name+note+"<h2>Fitting measurements</h2>"+detail+"<h2>Other existing sizes</h2>"+other+
                "<p class=sign>Fitted by _____________________　　Wardrobe confirmed _____________________</p>")


def assembly_sheet(model):
    steps=table(("Operation","Machine","Passes","Travel mm","Thread m","Time min","Seam review"),[
        (row["caption"],row["machine_name"],row["passes"],mm(row["mm"]),mm(row["thread_m"]),mm(row["minutes_total"]),
         "OK" if row["ready"] else "Review original pair") for row in model["rows"]])
    machines=table(("Machine","Operations","Time min","Thread m"),[
        (row["machine"],row["work"],mm(row["minutes"]),mm(row["thread_m"])) for row in model["totals"]])
    intro=f'<p>{text(model["date"])} · size {text(model["size"])} · {model["blockers"]} geometry or pairing findings.</p>'
    return page(model["name"],intro+"<h2>Operation list</h2>"+steps+"<h2>Materials and setup</h2>"+machines+
                "<p class=sign>Prepared for machine by "+text(model["operator"] or "_____________________")+"</p>")


def marker_svg(model,selected):
    lane=next((row for row in model["rolls"] if row["roll"]["id"]==selected),None)
    if lane is None or not lane["pieces"]:
        raise ValueError("Choose a used roll to print at true scale.")
    if model["missing"]:
        raise ValueError("Some pieces do not fit. Resolve the findings before exporting a cut marker.")
    roll=lane["roll"]
    width, height=roll["width"],lane["length"]
    root=ET.Element("svg",xmlns="http://www.w3.org/2000/svg",width=fmt(width)+"mm",height=fmt(height)+"mm",
                    viewBox=f"0 0 {fmt(width)} {fmt(height)}")
    ET.SubElement(root,"title").text=model["project"]+" · "+roll["id"]+" · cloth marker"
    ET.SubElement(root,"desc").text="Conservative boxes preserve clearance. Solid line is cut. Print at 100%."
    if roll["edge"]:
        for x in (roll["edge"],width-roll["edge"]):
            ET.SubElement(root,"line",x1=fmt(x),x2=fmt(x),y1="0",y2=fmt(height),stroke="#7b927c",
                          attrib={"stroke-width":".23","stroke-dasharray":"8 4"})
    for item in lane["pieces"]:
        tag=ET.SubElement(root,"g",attrib={"data-size":item["size"],"data-piece":item["piece"],"data-copy":str(item["copy"])})
        ET.SubElement(tag,"polygon",fill="none",stroke="#233a43",points=pairs(item["contour"]),attrib={"stroke-width":".34"})
        ET.SubElement(tag,"polygon",fill="none",stroke="#697f91",points=pairs(item["seam"]),
                      attrib={"stroke-width":".27","stroke-dasharray":"3 2"})
        for notch in item["notches"]:
            stroke=ET.SubElement(tag,"line",x1=fmt(notch["tip"][0]),y1=fmt(notch["tip"][1]),
                                 x2=fmt(notch["rim"][0]),y2=fmt(notch["rim"][1]),stroke="#9d5b43",attrib={"stroke-width":".35"})
            ET.SubElement(stroke,"title").text=notch["name"]
        text_at(tag,item["x"]+1,item["y"]+5,f"{item['name']} {item['size']} / {item['copy']}",4)
    y=max(8,roll["ends"]/2)
    ET.SubElement(root,"line",x1="10",x2="110",y1=fmt(y),y2=fmt(y),stroke="#385762",attrib={"class":"scale-reference"})
    text_at(root,10,y+5,"100 mm reference",3)
    return ET.tostring(root,encoding="unicode",xml_declaration=True)+"\n"


def marker_sheet(model):
    rolls=table(("Roll","Width mm","Length used mm","Remaining mm","Area use","Cost estimate"),
                [(row["roll"]["label"],mm(row["roll"]["width"]),mm(row["length"]),mm(row["remnant"]),
                  mm(100*row["utilization"],1)+"%",mm(row["cost"]/100)) for row in model["rolls"]])
    rows=[(lane["roll"]["id"],piece["name"],piece["size"],piece["copy"],piece["turn"],
           mm(piece["x"]),mm(piece["y"])) for lane in model["rolls"] for piece in lane["pieces"]]
    details=table(("Roll","Piece","Size","Copy","Rotation °","Across mm","Along mm"),rows)
    absent=table(("Order line","Piece","Size","Copy","Reason"),
                 [(row["line"],row["piece"],row["size"],row["copy"],row["reason"]) for row in model["missing"]])
    return page(model["name"],"<p>"+text(model["project"])+" · cloth clearance "+mm(model["clearance"])+" mm.</p>"
                +"<h2>Fabric usage</h2>"+rolls+"<h2>Actual piece placements</h2>"+details+"<h2>Not placed</h2>"+absent)


def cut_coordinates(model):
    destination=StringIO(newline="")
    writer=csv.writer(destination)
    writer.writerow(("roll","piece","size","copy","angle","left_mm","top_mm","length_mm","width_mm"))
    def clean(item):
        if isinstance(item,str) and item.strip()[:1] in ("=","+","-","@"):
            return "'"+item
        return item
    for lane in model["rolls"]:
        for row in lane["pieces"]:
            writer.writerow(tuple(clean(value) for value in (lane["roll"]["id"],row["piece"],row["size"],row["copy"],
                            row["turn"],row["x"],row["y"],row["height"],row["width"])))
    return "\ufeff"+destination.getvalue()

def swatch_sheet(review,marker):
    config=review["config"]
    recorded=table(("Swatch","Axis","Before mm","After mm","Change %","Condition","Note"),
                    [(row["id"],row["axis"],mm(row["before"]),mm(row["after"]),mm(row["movement"]),
                      "Recheck" if row["out"] else "In band",row["note"])
                     for row in review["warp"]["rows"]+review["weft"]["rows"]])
    loads=table(("Roll","Pieces","Width needed mm","Length needed mm","Width short mm","Length short mm"),
                [(row["roll"],row["pieces"],mm(row["need_width"]),mm(row["need_length"]),mm(row["short_width"]),
                  mm(row["short_length"])) for row in marker])
    intro=f"<p>{text(config['material'])} · {text(config['date'])} · {text(config['method'])}.</p>"
    estimate=f"<p>Observed worst contraction gives {mm(review['estimated_width'])} mm × {mm(review['estimated_length'])} mm.</p>"
    return page(config["name"],intro+estimate+"<h2>Measured swatches</h2>"+recorded+
                "<h2>Compare the current marker against that effective envelope</h2>"+loads)
