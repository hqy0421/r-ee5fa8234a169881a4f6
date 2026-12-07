"""Fit full-scale sewing exports onto physical printer pages with keyed registration."""

from dataclasses import dataclass
import math
from xml.etree import ElementTree as ET

from seamgrade.design.work_values import object_fields,quantity
from seamgrade.handoff import patterns
from seamgrade.handoff.work_sheets import marker_svg


PAPER={"A4":(210,297),"Letter":(215.9,279.4),"A3":(297,420)}


@dataclass(frozen=True)
class Tile:
    row:int
    column:int
    x:float
    y:float
    width:float
    height:float

    def label(self):
        return f"R{self.row + 1:02d}C{self.column + 1:02d}"


def printer_config(raw):
    object_fields(raw,"paper landscape margin overlap","Printer layout")
    if raw["paper"] not in PAPER or type(raw["landscape"]) is not bool:
        raise ValueError("Choose an available physical printer page and orientation.")
    pair=PAPER[raw["paper"]]
    width,height=reversed(pair) if raw["landscape"] else pair
    margin=quantity(raw["margin"],5,28,"Printer margin in mm")
    inner=(width-2*margin,height-2*margin)
    overlap=quantity(raw["overlap"],6,min(inner)/3,"Page overlap in mm")
    return {**raw,"width":width,"height":height,"printable":inner,"overlap":overlap}


def sheet_dimensions(root):
    def read(key):
        value=root.attrib[key]
        if not value.endswith("mm"):
            raise ValueError("Full-scale SVG must declare both coordinates in mm.")
        return quantity(float(value[:-2]),1,26000,"Full-scale extent")
    box=root.attrib.get("viewBox","").split()
    values=tuple(map(float,box))
    dims=read("width"),read("height")
    if len(values)!=4 or values[:2]!=(0,0) or values[2:]!=dims:
        raise ValueError("Printer expects a physical viewBox starting at the origin.")
    return dims


def grid(width,height,page_width,page_height,overlap):
    stride_x=page_width-overlap
    stride_y=page_height-overlap
    columns=1+max(0,math.ceil((width-page_width-1e-8)/stride_x))
    rows=1+max(0,math.ceil((height-page_height-1e-8)/stride_y))
    if rows*columns>100:
        raise ValueError("More than 100 pages needed. Choose a larger paper format or less overlap.")
    return tuple(Tile(row,column,column*stride_x,row*stride_y,page_width,page_height)
                 for row in range(rows) for column in range(columns))


def source_svg(project,size,marker=None,roll_id=None):
    if marker is not None:
        return marker_svg(marker,roll_id)
    return patterns.svg(patterns.prepare(project,size))


def prepare_print(svg,raw):
    root=ET.fromstring(svg)
    dims=sheet_dimensions(root)
    profile=printer_config(raw)
    width,height=profile["printable"]
    pages=grid(*dims,width,height,profile["overlap"])
    return {"width":dims[0],"height":dims[1],"paper":profile,"pages":pages,"root":root,
            "columns":max(row.column for row in pages)+1,"rows":max(row.row for row in pages)+1}


def neighbors(tile,model):
    before=[]
    if tile.column>0:
        before.append(("Left",Tile(tile.row,tile.column-1,0,0,0,0).label()))
    if tile.row>0:
        before.append(("Above",Tile(tile.row-1,tile.column,0,0,0,0).label()))
    after=[]
    if tile.column+1<model["columns"]:
        after.append(("Right",Tile(tile.row,tile.column+1,0,0,0,0).label()))
    if tile.row+1<model["rows"]:
        after.append(("Below",Tile(tile.row+1,tile.column,0,0,0,0).label()))
    return before,after


def registration_lines(tile,overlap,model):
    stride_x=tile.width-overlap
    stride_y=tile.height-overlap
    offset=overlap/2
    suggested=[]
    if tile.column>0:
        suggested.append(("vertical",offset))
    if tile.column+1<model["columns"]:
        suggested.append(("vertical",stride_x+offset))
    if tile.row>0:
        suggested.append(("horizontal",offset))
    if tile.row+1<model["rows"]:
        suggested.append(("horizontal",stride_y+offset))
    return suggested
