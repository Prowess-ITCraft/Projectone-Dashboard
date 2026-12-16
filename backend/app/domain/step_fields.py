"""The questions an engineer answers on a step, from SOP step params, and how an answer is checked. Pure functions.

"fields": [{"key": ..., "type": ..., "label": ..., "required": true, "required_if": {"field": ..., "equals": ...},
            "recommends_format": true}]

Types: "yesno" (true or false), "checkbox" (true or false; unticked is false), "number" (a whole number, 0 or more),
"text" (up to TEXT_MAX characters). `required_if` makes a field required only while another field of the same step has
that value. `recommends_format` marks the one checkbox that makes the checklist recommend a format (the kernel rule);
it is read only here and in the path rules, so the rule lives in the SOP data and nowhere else.
"""

from typing import Any

FIELD_TYPES = ("yesno", "checkbox", "number", "text")
TEXT_MAX = 2000
NUMBER_MAX = 1_000_000


def fields_of(params: dict[str, Any]) -> list[dict[str, Any]]:
    """The well-formed field definitions of a step, in order."""
    found = params.get("fields")
    if not isinstance(found, list):
        return []
    out: list[dict[str, Any]] = []
    for entry in found:
        if not (
            isinstance(entry, dict) and entry.get("key") and entry.get("label") and entry.get("type") in FIELD_TYPES
        ):
            continue
        field: dict[str, Any] = {
            "key": str(entry["key"]),
            "type": str(entry["type"]),
            "label": str(entry["label"]),
            "required": entry.get("required") is True,
            "required_if": None,
            "recommends_format": entry.get("recommends_format") is True,
        }
        cond = entry.get("required_if")
        if isinstance(cond, dict) and cond.get("field") and "equals" in cond:
            field["required_if"] = {"field": str(cond["field"]), "equals": cond["equals"]}
        out.append(field)
    return out


def is_asked(params: dict[str, Any]) -> bool:
    return bool(fields_of(params))


def clean(fields: list[dict[str, Any]], raw: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    """The answers to store, and the first problem found (None when all are fine). An unknown field, a value of the
    wrong type or a text that is too long is a problem; a null or an empty text leaves the field unanswered."""
    by_key = {f["key"]: f for f in fields}
    out: dict[str, Any] = {}
    for key, value in raw.items():
        field = by_key.get(key)
        if field is None:
            return {}, "This step does not ask that question."
        if value is None:
            continue
        kind = field["type"]
        label = field["label"]
        if kind in ("yesno", "checkbox"):
            if not isinstance(value, bool):
                return {}, f"Answer yes or no for: {label}"
            out[key] = value
        elif kind == "number":
            if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= NUMBER_MAX:
                return {}, f"Give a whole number from 0 to {NUMBER_MAX} for: {label}"
            out[key] = value
        else:
            if not isinstance(value, str):
                return {}, f"Write text for: {label}"
            text = value.strip()
            if len(text) > TEXT_MAX:
                return {}, f"Use at most {TEXT_MAX} characters for: {label}"
            if any(ord(c) < 32 and c not in "\n\r\t" for c in text):
                return {}, f"Remove the control characters from: {label}"
            if text:
                out[key] = text
    return out, None


def missing(fields: list[dict[str, Any]], answers: dict[str, Any]) -> list[str]:
    """The labels of the required fields that have no answer yet. A checkbox always has one (unticked is false)."""
    out: list[str] = []
    for field in fields:
        if field["type"] == "checkbox" or field["key"] in answers:
            continue
        cond = field["required_if"]
        needed = field["required"] or (cond is not None and answers.get(cond["field"]) == cond["equals"])
        if needed:
            out.append(field["label"])
    return out


def recommends_format(fields: list[dict[str, Any]], answers: dict[str, Any]) -> bool:
    """Whether a checkbox marked `recommends_format` is ticked."""
    return any(f["recommends_format"] and answers.get(f["key"]) is True for f in fields)
