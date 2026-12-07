"""Input primitives for physical fitting and stock records."""

from datetime import date
import math
import re


def object_fields(raw, names, label):
    required = set(names.split())
    if not isinstance(raw, dict) or set(raw) != required:
        raise ValueError(f"{label} requires {', '.join(sorted(required))}.")
    return raw


def many(raw, maximum, label):
    if not isinstance(raw, list) or len(raw) > maximum:
        raise ValueError(f"{label} must contain at most {maximum} entries.")
    return raw


def line(raw, maximum, label, optional=False):
    if not isinstance(raw, str) or len(raw) > maximum or any(ord(char) < 32 for char in raw):
        raise ValueError(f"{label} requires a single line of at most {maximum} characters.")
    cleaned = raw.strip()
    if not cleaned and not optional:
        raise ValueError(f"{label} is required.")
    return cleaned


def identity(raw, label):
    if not isinstance(raw, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,30}", raw):
        raise ValueError(f"{label} requires up to 31 letters, digits, underscores or hyphens.")
    return raw


def quantity(raw, lower, upper, label, integer=False):
    if type(raw) not in (int, float) or not math.isfinite(raw) or not lower <= raw <= upper:
        raise ValueError(f"{label} must be between {lower} and {upper}.")
    if integer and type(raw) is not int:
        raise ValueError(f"{label} must be a whole number.")
    return raw


def stamp(raw, label):
    if not isinstance(raw, str) or not re.fullmatch(r"20\d{2}-\d\d-\d\d", raw):
        raise ValueError(f"{label} must be a valid YYYY-MM-DD date.")
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError as error:
        raise ValueError(f"{label} must be a valid YYYY-MM-DD date.") from error


def indexed(values, key="id"):
    result = {}
    for value in values:
        entry = value[key]
        if entry in result:
            raise ValueError(f"Duplicate record {entry}.")
        result[entry] = value
    return result


def number_text(raw, label, integer=False):
    try:
        return int(raw) if integer else float(raw)
    except (ValueError, TypeError) as error:
        raise ValueError(f"{label} requires a number.") from error
