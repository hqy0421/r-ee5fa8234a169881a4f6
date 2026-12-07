"""Provide sample reuse-strip stickers calibrated to the marker's origin."""

from seamgrade.handoff.work_sheets import mm,page,table,text


def strip_report(view):
    heads=("Label","Roll","Across mm","Along mm","Width","Length","Measured area m²","Type")
    def cells(rows):
        return [(row["label"],row["roll"],mm(row["x"]),mm(row["y"]),mm(row["width"]),
                 mm(row["height"]),mm(row["area"],3),row["type"]) for row in rows]
    intro="<p>"+text(view["marker"])+" · transfer to "+text(view["shelf"])+".</p>"
    confirmation=('<p>Some cut copies have no position yet. Treat retained strips as an estimate.</p>'
                  if view["estimated"] else '<p>Measure the reserved strips again after cutting.</p>')
    return page(view["name"],intro+confirmation+"<h2>Keep for later work</h2>"+table(heads,cells(view["kept"]))+
                "<h2>Below the current storage threshold</h2>"+table(heads,cells(view["discarded"])))


def strip_tags(view):
    if view["estimated"]:
        raise ValueError("Finish the incomplete marker before printing reuse-strip labels.")
    rules=(
        "<style>.pile{display:grid;grid-template-columns:repeat(2,1fr);gap:9px}"
        "article{border:1px dashed #708476;padding:6px 9px;break-inside:avoid}article h2{margin:0}article p{margin:7px 0}"
        "@media screen and (max-width:550px){.pile{grid-template-columns:1fr}}</style>"
    )
    cards=[]
    for row in view["kept"]:
        source=text(row["roll"]+" • "+row["origin"])
        size=mm(row["width"],1)+" × "+mm(row["height"],1)+" mm"
        target=text(view["shelf"])
        cards.append("<article><h2>"+text(row["label"])+"</h2><p>"+source+"</p><p>"+size+"</p><p>"+target+
                     "</p><p>Verification __________________________</p></article>")
    return page(view["name"]+" · reuse strip labels",rules+"<div class=pile>"+"".join(cards)+"</div>")
