"""The customer's "Firewall / Internet Security Policy Adoption Sheet" (lookup kind "firewall_policy"): reading the
filled .xlsx or .csv, and the views of it that steps show. Pure functions, no database, nothing is logged because the
content is customer data.

The header row is found by scanning: it must have "User Name" and a department heading. Every other column is read by
its heading, so the order does not matter, and headings are matched without regard to case, spaces, punctuation and
small spelling differences. A heading that starts with "Allow" and is not known is kept as an extra category.

A category value is Yes or No (Y, N, yes, no in any case), empty (not specified), or anything else. Anything else is
never read as yes or no: it is "to be confirmed with the customer" and the text is kept as written. Bandwidth is text.
The file limits and types are those of the domain lookup.
"""

from collections.abc import Iterable
from difflib import SequenceMatcher
from typing import Any

from app.domain.lookup import (
    _SCAN_ROWS,
    MAX_ROWS,
    LookupFileError,
    _check_file,
    _key,
    _labelled,
    _parse_csv,
    _parse_xlsx,
    _text,
)

KIND = "firewall_policy"
FORMAT_VERSION = 1
VIEWS = ("summary", "policy_groups", "vpn", "full")

YES, NO, UNSPECIFIED, CONFIRM = "yes", "no", "unspecified", "confirm"
SHOWN = {YES: "Yes", NO: "No", UNSPECIFIED: "Not specified", CONFIRM: "To be confirmed"}
_YES_WORDS = {"y": YES, "yes": YES, "n": NO, "no": NO}
_SIMILAR = 0.88
_SERIAL = {"sn", "srn", "srno", "sno", "slno", "serialno", "serial", "no"}
_EXAMPLES = 3
_EXAMPLE_LENGTH = 40

USER, DEPARTMENT, BANDWIDTH, VPN = "user_name", "department", "bandwidth", "allow_ssl_vpn"
# key of the field, the label shown, the heading keys it is also known by
_KNOWN: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (USER, "User Name", ("username",)),
    (DEPARTMENT, "Department", ("department", "departmt", "dept", "departement")),
    ("allow_internet", "Allow Internet", ()),
    ("allow_official_emails", "Allow Official Emails", ("allowofficialemail",)),
    ("allow_personal_emails", "Allow Personal Emails", ("allowpersonalemail",)),
    ("allow_teams", "Allow Teams", ()),
    ("allow_youtube", "Allow YouTube", ()),
    ("allow_social_sites", "Allow Social Sites", ("allowsocialsite", "allowsocialmedia")),
    ("allow_fin_bank", "Allow Fin & Bank", ("allowfinancebank", "allowfinancial")),
    ("allow_govt_sites", "Allow Govt Sites", ("allowgovernmentsites", "allowgovsites")),
    ("allow_sports", "Allow Sports", ()),
    ("allow_sw_downloads", "Allow S/W Downloads", ("allowsoftwaredownloads", "allowswdownload")),
    (VPN, "Allow SSL VPN / WFH", ("allowsslvpn", "allowvpnwfh", "allowwfh")),
)
_LABELS = {field: label for field, label, _ in _KNOWN}
_BY_KEY = {_key(label): field for field, label, _ in _KNOWN} | {
    alias: field for field, _, aliases in _KNOWN for alias in aliases
}
_REQUIRED = (USER, DEPARTMENT)
BANDWIDTH_LABEL = "Bandwidth Allocation"


def _field_of(heading: str) -> tuple[str, str] | None:
    """(field key, label) of a heading in the header row, or None when it is not one. Serial number columns are not
    fields. An unknown "Allow ..." heading is an extra category named as written."""
    key = _key(heading)
    if not key or key in _SERIAL:
        return None
    if key.startswith("bandwidth"):
        return BANDWIDTH, BANDWIDTH_LABEL
    field = _BY_KEY.get(key)
    if field is None and len(key) >= 6:  # a short word is not guessed at: "Dept A" is a department's name
        best = max(_BY_KEY, key=lambda known: SequenceMatcher(None, key, known).ratio())
        if SequenceMatcher(None, key, best).ratio() >= _SIMILAR:
            field = _BY_KEY[best]
    if field is not None:
        return field, _LABELS[field]
    if key.startswith("allow"):
        return key, " ".join(heading.split())
    return None


def _header_of(cells: list[str]) -> dict[str, tuple[int, str]] | None:
    """The column and label of each field, when this row is the header row."""
    found: dict[str, tuple[int, str]] = {}
    for column, cell in enumerate(cells):
        match = _field_of(cell)
        if match is not None and match[0] not in found:
            found[match[0]] = (column, match[1])
    return found if all(f in found for f in _REQUIRED) else None


def _value(text: str) -> dict[str, str]:
    """One category cell: yes, no, not specified, or to be confirmed with the original text kept."""
    if not text:
        return {"v": UNSPECIFIED, "raw": ""}
    return {"v": _YES_WORDS.get(text.casefold(), CONFIRM), "raw": text}


def _read_sheet(rows: Iterable[tuple[object, ...]]) -> dict[str, Any] | None:
    """The parsed table of one sheet, or None when it has no header row."""
    above: list[list[str]] = []
    columns: dict[str, tuple[int, str]] | None = None
    first = last = remark_column = 0
    sn_column = -1
    locations: list[str] = []
    data: list[dict[str, Any]] = []
    for number, values in enumerate(rows, start=1):
        if number > _SCAN_ROWS:
            break
        cells = [_text(v) for v in values]
        if number > MAX_ROWS and any(cells):
            raise LookupFileError("too_many_rows", f"The sheet has more than {MAX_ROWS} rows.", status=413)
        if columns is None:
            columns = _header_of(cells)
            if columns is None:
                above.append(cells)
                continue
            used = [i for i, c in enumerate(cells) if c]
            first, last = used[0], used[-1]
            remark_column = last + 1  # the column after the last heading has none: the customer's free remark
            sn_column = next((i for i in used if _key(cells[i]) in _SERIAL), -1)
            continue
        filled = [i for i in range(first, min(last + 1, len(cells))) if cells[i]]
        if not filled or _header_of(cells) is not None:  # blank, or the header repeated for printing
            continue
        if len(filled) == 1:
            column = filled[0]
            # a numbered but otherwise empty row of a template is blank, not a location
            if not (column == sn_column and cells[column].isdigit()):
                locations.append(cells[column])
            continue

        def at(column: int, cells: list[str] = cells) -> str:
            return cells[column] if 0 <= column < len(cells) else ""

        row: dict[str, Any] = {
            "line": number,
            "location": len(locations) - 1 if locations else None,
            "user_name": at(columns[USER][0]),
            "department": at(columns[DEPARTMENT][0]),
            "bandwidth": at(columns[BANDWIDTH][0]) if BANDWIDTH in columns else "",
            "values": {f: _value(at(c)) for f, (c, _) in columns.items() if f not in (USER, DEPARTMENT, BANDWIDTH)},
            "remark": at(remark_column),
        }
        data.append(row)
    if columns is None:
        return None
    return {
        "format": FORMAT_VERSION,
        "customer_name": _labelled(above, "customer name"),
        "location": _labelled(above, "location"),
        "has_bandwidth": BANDWIDTH in columns,
        "categories": [
            {"key": f, "label": label} for f, (_, label) in columns.items() if f not in (USER, DEPARTMENT, BANDWIDTH)
        ],
        "locations": locations,
        "rows": data,
    }


def parse(name: str, content: bytes) -> tuple[str, dict[str, Any]]:
    """The kind of file ("xlsx" or "csv") and its table. Raises LookupFileError with a message the Admin can act on."""
    kind = _check_file(name, content)
    table = _parse_csv(content, _read_sheet) if kind == "csv" else _parse_xlsx(content, _read_sheet)
    if table is None:
        raise LookupFileError(
            "header_not_found",
            "Could not find the header row of the firewall policy sheet (User Name, Department).",
            status=400,
        )
    return kind, table


# ---- what the Admin and the engineer see ----


def _location(table: dict[str, Any], row: dict[str, Any]) -> str:
    return "" if row["location"] is None else str(table["locations"][row["location"]])


def _confirm(table: dict[str, Any], row: dict[str, Any]) -> list[dict[str, str]]:
    labels = {c["key"]: c["label"] for c in table["categories"]}
    return [{"label": labels[k], "text": v["raw"]} for k, v in row["values"].items() if v["v"] == CONFIRM]


def departments_of(table: dict[str, Any]) -> list[str]:
    return list(dict.fromkeys(r["department"] for r in table["rows"] if r["department"]))


def counts(table: dict[str, Any]) -> dict[str, int]:
    return {
        "users": len(table["rows"]),
        "departments": len(departments_of(table)),
        "locations": len(table["locations"]),
    }


def _clip(text: str) -> str:
    return text if len(text) <= _EXAMPLE_LENGTH else text[: _EXAMPLE_LENGTH - 3] + "..."


def warnings(table: dict[str, Any]) -> list[dict[str, str]]:
    """What the Admin should look at before saving. None of these stops the upload."""
    found: list[dict[str, str]] = []

    def warn(code: str, message: str) -> None:
        found.append({"code": code, "message": message})

    rows = table["rows"]
    if not rows:
        warn("no_rows", "The sheet has no user rows.")
        return found
    empty = [str(r["line"]) for r in rows if not r["user_name"]]
    if empty:
        warn("empty_user_name", f"User Name is empty on row {', '.join(empty[:20])}.")
    seen: dict[str, list[str]] = {}
    for row in rows:
        if row["user_name"]:
            seen.setdefault(row["user_name"].casefold(), []).append(str(row["line"]))
    for lines in seen.values():
        if len(lines) > 1:
            warn("duplicate_user", f"A user name appears on rows {', '.join(lines[:20])}.")
    labels = {c["key"]: c["label"] for c in table["categories"]}
    cells = [(r["line"], labels[k], v["raw"]) for r in rows for k, v in r["values"].items() if v["v"] == CONFIRM]
    if cells:
        shown = "; ".join(f'row {line}, {label}: "{_clip(text)}"' for line, label, text in cells[:_EXAMPLES])
        more = f" and {len(cells) - _EXAMPLES} more" if len(cells) > _EXAMPLES else ""
        warn(
            "to_be_confirmed",
            f"{len(cells)} cell{'s' if len(cells) != 1 else ''} hold something other than Yes or No, so they are "
            f"left to be confirmed with the customer. For example {shown}{more}.",
        )
    return found


def _pattern(table: dict[str, Any], row: dict[str, Any]) -> tuple[str, ...]:
    values = tuple(row["values"][c["key"]]["v"] for c in table["categories"])
    return (*values, row["bandwidth"].casefold()) if table["has_bandwidth"] else values


def summary(table: dict[str, Any]) -> dict[str, Any]:
    rows = table["rows"]
    per = [sum(1 for r in rows if r["location"] == i) for i in range(len(table["locations"]))]
    return {
        "users": len(rows),
        "departments": len(departments_of(table)),
        "locations": [{"name": n, "users": c} for n, c in zip(table["locations"], per, strict=True)],
        "users_without_location": sum(1 for r in rows if r["location"] is None),
        "policy_groups": len(policy_groups(table)),
        "users_to_confirm": sum(1 for r in rows if _confirm(table, r)),
    }


def policy_groups(table: dict[str, Any]) -> list[dict[str, Any]]:
    """Users with the same value in every category (bandwidth included) as numbered groups, the largest first; groups
    of the same size keep the order in which they first appear in the file, so the numbers do not move."""
    members: dict[tuple[str, ...], list[dict[str, Any]]] = {}
    for row in table["rows"]:
        members.setdefault(_pattern(table, row), []).append(row)
    ordered = sorted(members.values(), key=len, reverse=True)  # stable: ties stay in file order
    out: list[dict[str, Any]] = []
    for number, rows in enumerate(ordered, start=1):
        first = rows[0]
        pattern = [
            {"key": c["key"], "label": c["label"], "value": SHOWN[first["values"][c["key"]]["v"]]}
            for c in table["categories"]
        ]
        if table["has_bandwidth"]:
            pattern.append(
                {"key": BANDWIDTH, "label": BANDWIDTH_LABEL, "value": first["bandwidth"] or SHOWN[UNSPECIFIED]}
            )
        out.append(
            {
                "name": f"Group {number}",
                "users": len(rows),
                "pattern": pattern,
                "members": [
                    {
                        "user_name": r["user_name"],
                        "department": r["department"],
                        "location": _location(table, r),
                        "to_confirm": _confirm(table, r),
                    }
                    for r in rows
                ],
                "departments": list(dict.fromkeys(r["department"] for r in rows if r["department"])),
                "locations": list(dict.fromkeys(_location(table, r) for r in rows if _location(table, r))),
            }
        )
    return out


def vpn(table: dict[str, Any]) -> dict[str, Any]:
    """Who may use SSL VPN / WFH (Y), and who is to be confirmed (anything but Y, N or empty)."""
    has_column = any(c["key"] == VPN for c in table["categories"])

    def listed(state: str) -> list[dict[str, str]]:
        return [
            {
                "user_name": r["user_name"],
                "department": r["department"],
                "location": _location(table, r),
                "value": r["values"][VPN]["raw"],
                "remark": r["remark"],
            }
            for r in table["rows"]
            if has_column and r["values"][VPN]["v"] == state
        ]

    return {"has_column": has_column, "allowed": listed(YES), "to_confirm": listed(CONFIRM)}


def _pattern_text(group: dict[str, Any]) -> str:
    return "; ".join(f"{p['label']}: {p['value']}" for p in group["pattern"])


def view(table: dict[str, Any], name: str) -> dict[str, Any]:
    """One view as a plain table (columns, rows of text), the form steps and the lookup panel show. `empty` is what to
    say when it has no rows."""
    if name == "summary":
        s = summary(table)
        rows = [
            ["Users", str(s["users"])],
            ["Departments", str(s["departments"])],
            ["Locations", str(len(s["locations"]))],
            *[[f"  {loc['name']}", str(loc["users"])] for loc in s["locations"]],
        ]
        if s["users_without_location"] and s["locations"]:
            rows.append(["  Before the first location", str(s["users_without_location"])])
        rows += [
            ["Policy groups", str(s["policy_groups"])],
            ["Users with a value to be confirmed", str(s["users_to_confirm"])],
        ]
        return {"columns": ["Item", "Count"], "rows": rows, "empty": None}
    if name == "policy_groups":
        groups = policy_groups(table)
        return {
            "columns": ["Group", "Users", "Policy", "User names", "Departments", "Locations"],
            "rows": [
                [
                    g["name"],
                    str(g["users"]),
                    _pattern_text(g),
                    ", ".join(m["user_name"] for m in g["members"]),
                    ", ".join(g["departments"]),
                    ", ".join(g["locations"]),
                ]
                for g in groups
            ],
            "empty": "The sheet has no users, so there are no policy groups.",
        }
    if name == "vpn":
        v = vpn(table)
        label = _LABELS[VPN]
        rows = [
            [title, u["user_name"], u["department"], u["location"], u["value"], u["remark"]]
            for title, key in (("Allowed", "allowed"), ("To be confirmed", "to_confirm"))
            for u in v[key]
        ]
        empty = (
            f"This sheet has no {label} column."
            if not v["has_column"]
            else f"No user is allowed {label} and none is waiting to be confirmed."
        )
        return {
            "columns": ["List", "User", "Department", "Location", "Value as written", "Remark"],
            "rows": rows,
            "empty": empty,
        }
    return {  # "full"
        "columns": [
            "Location",
            "User Name",
            "Department",
            *[c["label"] for c in table["categories"]],
            *([BANDWIDTH_LABEL] if table["has_bandwidth"] else []),
            "Remark",
        ],
        "rows": [
            [
                _location(table, r),
                r["user_name"],
                r["department"],
                *[
                    r["values"][c["key"]]["raw"]
                    if r["values"][c["key"]]["v"] == CONFIRM
                    else SHOWN[r["values"][c["key"]]["v"]]
                    for c in table["categories"]
                ],
                *([r["bandwidth"] or SHOWN[UNSPECIFIED]] if table["has_bandwidth"] else []),
                r["remark"],
            ]
            for r in table["rows"]
        ],
        "empty": "The sheet has no users.",
    }


def views(table: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {name: view(table, name) for name in VIEWS}


def details(table: dict[str, Any]) -> dict[str, Any]:
    """The same three views with their values kept apart, for a screen or a test that needs more than text."""
    return {"summary": summary(table), "policy_groups": policy_groups(table), "vpn": vpn(table)}
