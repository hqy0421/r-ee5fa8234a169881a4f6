"""Compare existing garment sizes with explicit fitting rules and observation records."""

from seamgrade.design.work_values import identity, indexed, line, many, object_fields, quantity, stamp
from seamgrade.grade.tape import grade_matrix, tape_config


def _body(raw):
    object_fields(raw, "id label measured note", "Body observation")
    return {"id":identity(raw["id"],"Body field"),"label":line(raw["label"],55,"Body measurement"),
            "measured":quantity(raw["measured"],0,4000,"Measured body value"),
            "note":line(raw["note"],85,"Measurement note",True)}


def _rule(raw, measurements, tape):
    object_fields(raw, "id body tape factor ease_min ease_max", "Fitting check")
    if not isinstance(raw["body"],str) or raw["body"] not in measurements:
        raise ValueError("Fitting check references an unknown body measurement.")
    if not isinstance(raw["tape"],str) or raw["tape"] not in tape:
        raise ValueError("Fitting check references an unknown tape line.")
    lower = quantity(raw["ease_min"],-300,600,"Minimum ease")
    upper = quantity(raw["ease_max"],lower,1200,"Maximum ease")
    return {"id":identity(raw["id"],"Rule ID"),"body":raw["body"],"tape":raw["tape"],
            "factor":quantity(raw["factor"],0.1,8,"Garment reading multiplier"),"ease_min":lower,"ease_max":upper}


def fit_document(project, tape, raw):
    object_fields(raw, "name actor on measurements rules note", "Fit card")
    drawings = tape_config(tape,project)
    known = indexed(drawings["lines"])
    measurements = indexed([_body(row) for row in many(raw["measurements"],48,"Body measurements")])
    checks = indexed([_rule(row,measurements,known) for row in many(raw["rules"],48,"Fit rules")])
    return {"name":line(raw["name"],65,"Fit sheet name"),"actor":line(raw["actor"],65,"Costume wearer"),
            "on":stamp(raw["on"],"Fitting date"),"measurements":list(measurements.values()),
            "rules":list(checks.values()),"note":line(raw["note"],120,"Fit observations",True)}


def default_fit(tape, today):
    if tape["lines"]:
        first = tape["lines"][0]
        body = [{"id":"check-a","label":"Comparison body measurement","measured":100,
                 "note":"Enter the actual measurement for this costume."}]
        checks = [{"id":"rule-a","body":"check-a","tape":first["id"],"factor":1,"ease_min":5,"ease_max":65}]
    else:
        body,checks = [],[]
    return {"name":"Fitting checks","actor":"Stage sample","on":today,
            "measurements":body,"rules":checks,"note":""}


def fit_view(project, tape, raw, chosen):
    document = fit_document(project,tape,raw)
    readings = indexed(grade_matrix(project,tape,chosen)["tape"])
    where = indexed(document["measurements"])
    checks = []
    for row in document["rules"]:
        measured = where[row["body"]]
        garment = readings[row["tape"]]
        cloth_mm = garment["measured"] * row["factor"]
        ease = cloth_mm - measured["measured"]
        label = "Suitable"
        if ease + 1e-8 < row["ease_min"]:
            label = "Tight"
        elif ease - 1e-8 > row["ease_max"]:
            label = "Loose"
        checks.append({**row,"source":garment["name"],"piece":garment["piece"],"measurement":measured["label"],
                       "body_mm":measured["measured"],"finished_mm":cloth_mm,"ease":ease,"result":label})
    misses = sum(row["result"]!="Suitable" for row in checks)
    return {"identity":document["actor"],"name":document["name"],"date":document["on"],
            "size":chosen,"checks":checks,"flagged":misses,"note":document["note"]}


def fitting_results(project,tape,raw):
    return [fit_view(project,tape,raw,size) for size in project.sizes]
