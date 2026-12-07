"""Print receiving sheets and stage-clothing kit tags."""

from seamgrade.handoff.work_sheets import mm,page,table,text


def receiving_page(overview):
    pieces=[]
    for kit in overview["kits"]:
        for item in kit["assigned"]:
            pieces.append((kit["label"],kit["wearer"],item["description"],item["size"],item["marker"],item["line"],
                           item["copy"],mm(item["v"])))
    misses=[(row["kit"],row["piece"],row["size"],row["count"]) for row in overview["missing"]]
    loose=[(row["description"],row["size"],row["marker"],row["line"],row["copy"],mm(row["v"])) for row in overview["unassigned"]]
    info="<p>"+text(overview["source"])+" · "+text(overview["date"])+" · receiving at "+text(overview["rack"])+"</p>"
    core=table(("Kit","Wearer","Piece","Size","Roll","Cut line","Copy","From roll start mm"),pieces)
    shortage=table(("Kit ID","Piece","Size","Still needed"),misses)
    extras=table(("Piece","Size","Roll","Cut line","Copy","From roll start mm"),loose)
    return page(overview["name"],info+"<h2>Cut copies allocated</h2>"+core+"<h2>Still needed</h2>"+shortage+
                "<h2>Cut copies waiting for a kit</h2>"+extras+
                "<p class=sign>Received by ____________________________</p>")


def tag_page(overview):
    styles=(
        "<style>.kit-tags{display:grid;grid-template-columns:repeat(2,1fr);gap:9px}"
        ".kit-tag{border:1px dashed #718b7d;break-inside:avoid;padding:8px 10px}"
        ".kit-tag h2{margin:0;font-size:14pt}.kit-tag ul{padding-left:23px}.kit-tag p{margin-block:6px}"
        "@media screen and (max-width:540px){.kit-tags{grid-template-columns:1fr}}</style>"
    )
    entries=[]
    for kit in overview["kits"]:
        units="".join("<li>"+text(row["description"])+" · roll "+text(row["marker"])+" / #"+str(row["copy"])+"</li>"
                      for row in kit["assigned"])
        mismatch=("" if kit["complete"] else '<p><strong>Incomplete kit. See the receiving list.</strong></p>')
        entries.append('<article class=kit-tag><h2>'+text(kit["label"])+"</h2><p>"+text(kit["wearer"])+
                       " · "+text(kit["size"])+" · due "+text(kit["date"])+"</p><p>"+text(kit["note"])+"</p>"+
                       mismatch+"<ul>"+units+"</ul><p>"+text(overview["rack"])+"</p></article>")
    return page(overview["name"]+" · kit tags",styles+"<div class=kit-tags>"+"".join(entries)+"</div>")
