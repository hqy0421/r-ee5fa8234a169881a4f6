"""Measure fabric relaxation from a swatch and estimate a conservative cut requirement."""

from seamgrade.design.work_values import identity,indexed,line,many,object_fields,quantity,stamp


METHODS=("steam","wash","rest")


def swatch_config(raw):
    object_fields(raw,"name date material method width length maximum swatches","Fabric conditioning sheet")
    method=raw["method"]
    if method not in METHODS:
        raise ValueError("Choose steam, wash or rest.")
    name=line(raw["name"],68,"Conditioning worksheet")
    material=line(raw["material"],64,"Cloth material")
    maximum=quantity(raw["maximum"],0,25,"Maximum absolute dimensional change (%)")
    samples=[]
    for row in many(raw["swatches"],24,"Swatches"):
        object_fields(row,"id warp_before warp_after weft_before weft_after note","Swatch measurements")
        values={key:quantity(row[key],10,2000,key.replace("_"," ")) for key in
                ("warp_before","warp_after","weft_before","weft_after")}
        samples.append({"id":identity(row["id"],"Swatch sample"),**values,"note":line(row["note"],80,"Swatch note",True)})
    return {"name":name,"material":material,"date":stamp(raw["date"],"Observation date"),"method":method,
            "width":quantity(raw["width"],100,2800,"Fabric width before conditioning"),
            "length":quantity(raw["length"],100,25000,"Fabric length before conditioning"),"maximum":maximum,
            "swatches":list(indexed(samples).values())}


def swatch_defaults(project,today):
    return {"name":project.name+" swatch check","material":"Stage cotton","date":today,"method":"steam",
            "width":1200,"length":4200,"maximum":3,"swatches":[
                {"id":"test-a","warp_before":300,"warp_after":294,"weft_before":300,"weft_after":298,"note":"Trial panel centre"},
                {"id":"test-b","warp_before":300,"warp_after":293,"weft_before":300,"weft_after":297,"note":"Near the selvage"},
            ]}


def orientation_stats(rows,label,before,after,limit):
    values=[]
    for row in rows:
        previous=row[before]
        value=row[after]
        movement=100*(value-previous)/previous
        values.append({"id":row["id"],"axis":label,"before":previous,"after":value,"movement":movement,
                       "out":abs(movement)>limit+1e-8,"note":row["note"]})
    if not values:
        return {"rows":[],"minimum":None,"maximum":None,"average":None}
    sizes=[row["movement"] for row in values]
    return {"rows":values,"minimum":min(sizes),"maximum":max(sizes),"average":sum(sizes)/len(sizes)}


def shrink_estimate(raw):
    config=swatch_config(raw)
    limit=config["maximum"]
    warp=orientation_stats(config["swatches"],"Warp","warp_before","warp_after",limit)
    weft=orientation_stats(config["swatches"],"Weft","weft_before","weft_after",limit)
    min_warp=min(0,warp["minimum"] or 0)
    min_weft=min(0,weft["minimum"] or 0)
    rows=warp["rows"]+weft["rows"]
    return {"config":config,"warp":warp,"weft":weft,"outside":sum(row["out"] for row in rows),
            "estimated_width":config["width"]*(1+min_weft/100),
            "estimated_length":config["length"]*(1+min_warp/100)}


def relaxed_board(shrink,reservation):
    worst_width=shrink["estimated_width"]
    worst_length=shrink["estimated_length"]
    rows=[]
    for region in reservation["rolls"]:
        fabric=region["roll"]
        if not region["pieces"]:
            continue
        required_width=max(row["x"]+row["width"] for row in region["pieces"])+fabric["edge"]
        required_length=region["length"]
        width=max(0,required_width-worst_width)
        length=max(0,required_length-worst_length)
        allowed=(width<=1e-8 and length<=1e-8)
        rows.append({"roll":fabric["id"],"pieces":len(region["pieces"]),"need_width":required_width,
                     "need_length":required_length,"short_width":width,"short_length":length,"fits":allowed})
    return rows
