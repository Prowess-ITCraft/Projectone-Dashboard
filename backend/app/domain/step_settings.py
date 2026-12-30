"""What a checklist step asks for beyond the ordinary, taken from SOP step params. Pure functions.

"required_fields": ["server_name"]      the step stores a server name; the suggestion is used unless one is typed
"default_template": "{customer_name} Server"   the suggested name
"slots": [{"key": ..., "label": ...}]   separate evidence fields, each needing at least one file
"optional": true, "skip_with_reason": true     the engineer may skip the step, giving a reason
"sub_points": ["...", "..."]            shown under the step
"lookup": {"table": ..., "view": ...}   a view of the customer's lookup sheet
"title_aliases": ["...", "..."]         old titles; checklists copied under them still get these params
"fields": [...]                         questions the engineer answers on the step (see step_fields)
"erases_data": true                     the step wipes data: it waits for a backup that was sent back (reconfiguration)
"step_key", "path_group"                where the step sits on a reconfiguration path (see reconfiguration)
"""

import unicodedata
from typing import Any

from app.domain import step_fields

SERVER_NAME_MAX = 100


def slots_of(params: dict[str, Any]) -> list[dict[str, str]]:
    found = params.get("slots")
    if not isinstance(found, list):
        return []
    return [
        {"key": str(s["key"]), "label": str(s["label"])}
        for s in found
        if isinstance(s, dict) and s.get("key") and s.get("label")
    ]


def aliases_of(params: dict[str, Any]) -> list[str]:
    found = params.get("title_aliases")
    return [a for a in found if isinstance(a, str) and a.strip()] if isinstance(found, list) else []


def asks_server_name(params: dict[str, Any]) -> bool:
    return "server_name" in (params.get("required_fields") or [])


def can_skip(params: dict[str, Any]) -> bool:
    return params.get("optional") is True and params.get("skip_with_reason") is True


def erases_data(params: dict[str, Any]) -> bool:
    return params.get("erases_data") is True


def lookup_of(params: dict[str, Any]) -> dict[str, str] | None:
    found = params.get("lookup")
    if isinstance(found, dict) and found.get("table") and found.get("view"):
        return {"table": str(found["table"]), "view": str(found["view"])}
    return None


def suggested_name(params: dict[str, Any], customer_name: str) -> str:
    """The name used when the engineer types none: the template with the customer's name, trimmed to the limit. Empty
    when the project has no customer name, because the template alone would name nothing."""
    customer = "".join(c for c in customer_name if unicodedata.category(c) not in ("Cc", "Cs", "Zl", "Zp")).strip()
    if not customer:
        return ""
    template = str(params.get("default_template") or "{customer_name} Server")
    return template.replace("{customer_name}", customer).strip()[:SERVER_NAME_MAX].strip()


def settings(params: dict[str, Any], customer_name: str) -> dict[str, Any] | None:
    """What the screens need, or None for an ordinary step."""
    asks = asks_server_name(params)
    sub_points = params.get("sub_points")
    out: dict[str, Any] = {
        "optional": params.get("optional") is True,
        "can_skip": can_skip(params),
        "asks_server_name": asks,
        "server_name_suggestion": suggested_name(params, customer_name) if asks else "",
        "evidence_slots": slots_of(params),
        "sub_points": [str(p) for p in sub_points] if isinstance(sub_points, list) else [],
        "fields": [
            {k: f[k] for k in ("key", "type", "label", "required", "required_if")}
            for f in step_fields.fields_of(params)
        ],
    }
    return out if any(out.values()) else None


def name_problem(name: str) -> str | None:
    """Why an already trimmed server name cannot be saved, or None."""
    if not name:
        return "Give the server a name."
    if len(name) > SERVER_NAME_MAX:
        return f"A server name can have at most {SERVER_NAME_MAX} characters."
    if any(unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") for c in name):
        return "A server name cannot contain line breaks or other control characters."
    return None
