"""The customer's lookup sheet ("domain"): reading the filled .xlsx as it is, and the views of it that steps show.

Pure functions, no database. The header row is found by its labels, so the sheet may start anywhere. Values are kept
as written: only spaces are tidied and Yes/No is shown in one style (the original text is kept in `raw`). Nothing is
spell-corrected, and a doubtful value is a warning, never a refusal. Formulas are never evaluated: the value saved in
the file is read. Nothing here logs, because the content is customer data.
"""

import io
import re
import zipfile
from collections.abc import Iterable
from datetime import date, datetime
from difflib import SequenceMatcher
from typing import Any

import openpyxl  # type: ignore[import-untyped]

MAX_BYTES = 5 * 1024 * 1024
MAX_UNPACKED_BYTES = 50 * 1024 * 1024  # an .xlsx is a zip: what it unpacks to is limited too
MAX_ROWS = 5000
_SCAN_ROWS = 100_000  # formatting alone can reach the last row of a sheet; reading stops here
_MAX_COLUMNS = 64
SIMILAR = 0.85

# key, the header label in the sheet
FIELDS: tuple[tuple[str, str], ...] = (
    ("user_name", "User Name"),
    ("department", "Department"),
    ("designation", "Designation"),
    ("office_apps", "Allow MS Office Application"),
    ("other_apps", "Allow Other Application"),
    ("usb_block", "USB Block"),
    ("folder_access", "Access to Folders in the Department"),
    ("allow_edit", "Allow Edit"),
    ("allow_read", "Allow Read only"),
    ("map_drive", "Map Drive"),
    ("map_printer", "Map Printer"),
)
LABELS = dict(FIELDS)
REQUIRED = ("user_name", "department")
YES_NO = ("office_apps", "other_apps", "usb_block", "allow_edit", "allow_read")
ERROR_VALUES = {"#N/A", "#REF!", "#VALUE!", "#DIV/0!", "#NAME?", "#NUM!", "#NULL!"}

VIEWS = ("departments", "users", "groups", "folders", "rights", "policies", "full")


class LookupFileError(Exception):
    def __init__(self, code: str, message: str, status: int = 415) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def _text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return " ".join(str(value).split())


def _key(text: str) -> str:
    """Letters and digits only, lower case: how labels and department names are compared."""
    return "".join(c for c in text.casefold() if c.isalnum())


_HEADERS = {_key(label): field for field, label in FIELDS}


def _check_file(name: str, content: bytes) -> None:
    lower = name.strip().lower()
    if lower.endswith(".xls") or content[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise LookupFileError(
            "unsupported_file",
            "Old .xls and password-protected files are not accepted. Save the sheet as .xlsx without a password.",
        )
    if lower.endswith((".xlsm", ".xltm", ".xlam", ".xlsb")):
        raise LookupFileError("macros_not_allowed", "Files with macros are not accepted. Save the sheet as .xlsx.")
    if not lower.endswith(".xlsx"):
        raise LookupFileError("unsupported_file", "Only an .xlsx file is accepted.")
    if len(content) > MAX_BYTES:
        raise LookupFileError("file_too_large", "This file is larger than 5 MB.", status=413)
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            parts = archive.infolist()
            names = {p.filename for p in parts}
            if "[Content_Types].xml" not in names or "xl/workbook.xml" not in names:
                raise LookupFileError("unsupported_file", "This is not an .xlsx file.")
            if sum(p.file_size for p in parts) > MAX_UNPACKED_BYTES:
                raise LookupFileError("file_too_large", "This file holds too much data.", status=413)
            if any(n.lower().endswith("vbaproject.bin") for n in names) or b"macroEnabled" in archive.read(
                "[Content_Types].xml"
            ):
                raise LookupFileError(
                    "macros_not_allowed", "Files with macros are not accepted. Save the sheet as .xlsx."
                )
    except zipfile.BadZipFile as exc:
        raise LookupFileError("unsupported_file", "This is not an .xlsx file.") from exc


def _header_of(cells: list[str]) -> dict[str, int] | None:
    """The column of each field, when this row is the header row."""
    found: dict[str, int] = {}
    for column, cell in enumerate(cells):
        field = _HEADERS.get(_key(cell))
        if field is not None and field not in found:
            found[field] = column
    return found if all(f in found for f in REQUIRED) else None


def _labelled(above: list[list[str]], label: str) -> str:
    """The value of "Label : value" above the header, written in one cell or with the value in a following cell."""
    pattern = re.compile(rf"^{label}\s*:\s*(.*)$", re.IGNORECASE)
    for cells in above:
        for column, cell in enumerate(cells):
            match = pattern.match(cell)
            if match:
                return match.group(1).strip() or next((c for c in cells[column + 1 :] if c), "")
    return ""


def _yes_no(text: str) -> str:
    return {"yes": "Yes", "no": "No"}.get(text.casefold(), text)


def _read_sheet(rows: Iterable[tuple[object, ...]]) -> dict[str, Any] | None:
    """The parsed table of one sheet, or None when it has no header row."""
    above: list[list[str]] = []
    columns: dict[str, int] | None = None
    first = last = 0
    sn_column = -1
    sections: list[str] = []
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
            sn_column = next((i for i in used if _key(cells[i]) in ("sn", "srno", "sno", "no")), -1)
            continue
        filled = [i for i in range(first, min(last + 1, len(cells))) if cells[i]]
        if not filled or _header_of(cells) is not None:  # blank, or the header repeated for printing
            continue
        if len(filled) == 1:
            column = filled[0]
            # a numbered but otherwise empty row of a template is blank, not a location
            if not (column == sn_column and cells[column].isdigit()):
                sections.append(cells[column])
            continue
        row: dict[str, Any] = {"line": number, "section": len(sections) - 1 if sections else None, "raw": {}}
        for field, _ in FIELDS:
            column = columns.get(field, -1)
            text = cells[column] if 0 <= column < len(cells) else ""
            if field in YES_NO:
                original = values[column] if 0 <= column < len(values) else None
                row["raw"][field] = "" if original is None else str(original)
            row[field] = _yes_no(text) if field in (*YES_NO, "map_drive", "map_printer") else text
        data.append(row)
    if columns is None:
        return None
    return {
        "customer_name": _labelled(above, "customer name"),
        "location": _labelled(above, "location"),
        "sections": sections,
        "rows": data,
    }


def parse(name: str, content: bytes) -> dict[str, Any]:
    """The table of an uploaded sheet. Raises LookupFileError with a message the Admin can act on."""
    _check_file(name, content)
    try:
        book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        try:
            for sheet in book.worksheets:
                sheet.reset_dimensions()  # the size a file declares is not trusted
                table = _read_sheet(sheet.iter_rows(max_col=_MAX_COLUMNS, values_only=True))
                if table is not None:
                    return table
        finally:
            book.close()
    except LookupFileError:
        raise
    except Exception:  # a damaged file fails in many ways; the cause can quote content, so it is dropped
        raise LookupFileError("invalid_file", "The file could not be read. It may be damaged.") from None
    raise LookupFileError("header_not_found", "Could not find the header row (User Name, Department)", status=400)


def departments_of(table: dict[str, Any]) -> list[str]:
    """The distinct departments as written, in the order they first appear."""
    return list(dict.fromkeys(r["department"] for r in table["rows"] if r["department"]))


def counts(table: dict[str, Any]) -> dict[str, int]:
    return {
        "users": len(table["rows"]),
        "departments": len(departments_of(table)),
        "locations": len(table["sections"]),
    }


def _lines(rows: list[dict[str, Any]]) -> str:
    numbers = [str(r["line"]) for r in rows]
    shown = ", ".join(numbers[:20])
    return f"{shown} and {len(numbers) - 20} more" if len(numbers) > 20 else shown


def warnings(table: dict[str, Any]) -> list[dict[str, str]]:
    """What the Admin should look at before saving. None of these stops the upload."""
    found: list[dict[str, str]] = []

    def warn(code: str, message: str) -> None:
        found.append({"code": code, "message": message})

    rows = table["rows"]
    if not rows:
        warn("no_rows", "The sheet has no user rows.")
        return found
    for field, label in FIELDS:
        bad = [r for r in rows if r[field].upper() in ERROR_VALUES]
        if bad:
            warn("error_value", f"{label} shows an Excel error such as #N/A on row {_lines(bad)}.")
    for field in (*REQUIRED, "designation"):
        empty = [r for r in rows if not r[field]]
        if empty:
            warn(f"empty_{field}", f"{LABELS[field]} is empty on row {_lines(empty)}.")
    users: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if row["user_name"]:
            users.setdefault(row["user_name"].casefold(), []).append(row)
    for same in users.values():
        if len(same) > 1:
            warn("duplicate_user", f"The user name {same[0]['user_name']} appears on rows {_lines(same)}.")
    for field in YES_NO:
        other = [r for r in rows if r[field] and r[field] not in ("Yes", "No") and r[field].upper() not in ERROR_VALUES]
        if other:
            warn("not_yes_no", f"{LABELS[field]} has something other than Yes or No on row {_lines(other)}.")
    names = [d for d in departments_of(table) if d.upper() not in ERROR_VALUES]
    for i, one in enumerate(names):
        for two in names[i + 1 :]:
            a, b = _key(one), _key(two)
            if a and b and (a == b or SequenceMatcher(None, a, b).ratio() >= SIMILAR):
                warn("similar_departments", f"These departments may be the same: {one} / {two}")
    return found


def _location(table: dict[str, Any], row: dict[str, Any]) -> str:
    return "" if row["section"] is None else str(table["sections"][row["section"]])


def view(table: dict[str, Any], name: str) -> dict[str, list[Any]]:
    """One view as a plain table: column headings and rows of text."""
    rows = table["rows"]

    def pick(*fields: str) -> dict[str, list[Any]]:
        return {"columns": [LABELS[f] for f in fields], "rows": [[r[f] for f in fields] for r in rows]}

    if name == "departments":
        per: dict[tuple[int, str], int] = {}
        for r in rows:
            if r["department"]:
                key = (-1 if r["section"] is None else r["section"], r["department"])
                per[key] = per.get(key, 0) + 1
        return {
            "columns": ["Location", "Department", "Users"],
            "rows": [
                ["" if section < 0 else table["sections"][section], department, str(n)]
                for (section, department), n in per.items()
            ],
        }
    if name == "groups":
        return {
            "columns": ["Group", "Users"],
            "rows": [[d, str(sum(1 for r in rows if r["department"] == d))] for d in departments_of(table)],
        }
    if name == "folders":
        pairs = dict.fromkeys((r["department"], r["folder_access"]) for r in rows if r["department"])
        return {"columns": ["Department", LABELS["folder_access"]], "rows": [list(p) for p in pairs]}
    if name == "users":
        out = pick("user_name", "department", "designation")
    elif name == "rights":
        return pick("user_name", "department", "allow_edit", "allow_read", "map_drive", "map_printer")
    elif name == "policies":
        return pick("user_name", "department", "office_apps", "other_apps", "usb_block")
    else:
        out = pick(*(f for f, _ in FIELDS))
    return {
        "columns": ["Location", *out["columns"]],
        "rows": [[_location(table, r), *cells] for r, cells in zip(rows, out["rows"], strict=True)],
    }


def views(table: dict[str, Any]) -> dict[str, dict[str, list[Any]]]:
    return {name: view(table, name) for name in VIEWS}
