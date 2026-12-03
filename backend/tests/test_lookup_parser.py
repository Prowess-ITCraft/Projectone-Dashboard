"""Reading the lookup sheet: the sample file (dummy data), broken files, warnings and views. No database."""

import io
import zipfile
from pathlib import Path
from typing import Any

import openpyxl  # type: ignore[import-untyped]
import pytest

from app.domain import lookup

SAMPLE = Path(__file__).parent / "data" / "domain_lookup_sample.xlsx"
HEADER = ["SN", "User Name", "Department", "Designation", "Allow Edit"]


def sheet(*rows: list[Any]) -> bytes:
    book = openpyxl.Workbook()
    for row in rows:
        book.active.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def sample() -> dict[str, Any]:
    return lookup.parse(SAMPLE.name, SAMPLE.read_bytes())


def codes(table: dict[str, Any]) -> list[str]:
    return [w["code"] for w in lookup.warnings(table)]


def test_the_sample_sheet_is_read() -> None:
    table = sample()
    assert (table["customer_name"], table["location"]) == ("XXXXXX", "XXXXXX")
    assert table["sections"] == ["XXXXX", "XXXXX"]
    assert lookup.counts(table) == {"users": 47, "departments": 20, "locations": 2}
    first, last = table["rows"][0], table["rows"][-1]
    assert (first["user_name"], first["department"], first["section"], first["line"]) == ("User1", "Accounts", 0, 9)
    assert first["folder_access"] == "Will Disscuss"  # spelling is never fixed
    assert (last["user_name"], last["section"]) == ("User47", 1)


def test_the_sample_sheet_warnings() -> None:
    found = {w["code"]: w["message"] for w in lookup.warnings(sample())}
    assert "row 24" in found["error_value"] and "Designation" in found["error_value"]
    assert found["empty_designation"].startswith("Designation is empty on row 32, 33")
    assert "may be the same" in found["similar_departments"]


def test_yes_and_no_are_shown_in_one_style_and_the_raw_text_is_kept() -> None:
    rows = {r["user_name"]: r for r in sample()["rows"]}
    assert (rows["User12"]["raw"]["allow_edit"], rows["User12"]["allow_edit"]) == ("NO", "No")
    assert (rows["User32"]["raw"]["allow_edit"], rows["User32"]["allow_edit"]) == ("yes", "Yes")
    table = lookup.parse(
        "a.xlsx",
        sheet(HEADER, [1, "a", "IT", "x", " yes "], [2, "b", "IT", "x", "NO"], [3, "c", "IT", "x", "Maybe"]),
    )
    assert [r["allow_edit"] for r in table["rows"]] == ["Yes", "No", "Maybe"]
    assert [r["raw"]["allow_edit"] for r in table["rows"]] == [" yes ", "NO", "Maybe"]
    assert codes(table) == ["not_yes_no"]


def test_the_header_is_found_by_its_labels_wherever_it_is() -> None:
    content = sheet(
        [],
        ["Customer  Name :", "Acme"],
        ["location : Pune"],
        [],
        ["  user\nNAME ", "DEPARTMENT", "usb block ?"],
        ["Vashi - HO"],
        ["  Asha   K ", "Accounts", "yes"],
        [],
        ["user name", "department"],
        ["Ravi", "Acounts", None],
    )
    table = lookup.parse("a.xlsx", content)
    assert (table["customer_name"], table["location"], table["sections"]) == ("Acme", "Pune", ["Vashi - HO"])
    assert [(r["user_name"], r["usb_block"], r["designation"]) for r in table["rows"]] == [
        ("Asha K", "Yes", ""),
        ("Ravi", "", ""),
    ]
    assert "similar_departments" in codes(table)


def test_a_numbered_but_empty_row_is_not_a_location() -> None:
    table = lookup.parse("a.xlsx", sheet(HEADER, [1, "a", "IT"], [2], [3]))
    assert table["sections"] == [] and len(table["rows"]) == 1


def test_missing_values_duplicates_and_no_rows_are_warnings() -> None:
    table = lookup.parse("a.xlsx", sheet(HEADER, [1, "a", "", "x"], [2, "A", "IT", "x"], [3, "", "IT", "x"]))
    assert {"empty_department", "empty_user_name", "duplicate_user"} <= set(codes(table))
    assert codes(lookup.parse("a.xlsx", sheet(HEADER))) == ["no_rows"]


def test_the_views() -> None:
    views = lookup.views(sample())
    assert set(views) == set(lookup.VIEWS)
    assert views["departments"]["columns"] == ["Location", "Department", "Users"]
    assert sum(int(r[2]) for r in views["departments"]["rows"]) == 47
    assert len(views["groups"]["rows"]) == 20 and sum(int(r[1]) for r in views["groups"]["rows"]) == 47
    assert views["users"]["columns"] == ["Location", "User Name", "Department", "Designation"]
    assert len(views["users"]["rows"]) == len(views["full"]["rows"]) == 47
    assert len(views["full"]["columns"]) == 12
    assert views["rights"]["columns"][2:] == ["Allow Edit", "Allow Read only", "Map Drive", "Map Printer"]
    assert views["policies"]["columns"][2:] == [
        "Allow MS Office Application",
        "Allow Other Application",
        "USB Block",
    ]
    assert ["Accounts", "Will Disscuss"] in views["folders"]["rows"]


def _with_part(name: str) -> bytes:
    out = io.BytesIO(sheet(HEADER))
    with zipfile.ZipFile(out, "a") as archive:
        archive.writestr(name, b"x")
    return out.getvalue()


@pytest.mark.parametrize(
    ("name", "content", "code"),
    [
        ("a.xlsx", sheet(["Name", "Team"], ["a", "b"]), "header_not_found"),
        ("a.csv", b"User Name,Department", "unsupported_file"),
        ("a.xlsx", b"not a workbook", "unsupported_file"),
        ("a.xls", sheet(HEADER), "unsupported_file"),
        ("a.xlsx", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"0" * 64, "unsupported_file"),
        ("a.xlsm", sheet(HEADER), "macros_not_allowed"),
        ("a.xlsx", _with_part("xl/vbaProject.bin"), "macros_not_allowed"),
        ("a.xlsx", b"0" * (lookup.MAX_BYTES + 1), "file_too_large"),
        ("a.xlsx", sheet(HEADER, *[[i, f"u{i}", "IT"] for i in range(lookup.MAX_ROWS)]), "too_many_rows"),
    ],
)
def test_a_file_that_cannot_be_used_is_refused(name: str, content: bytes, code: str) -> None:
    with pytest.raises(lookup.LookupFileError) as refused:
        lookup.parse(name, content)
    assert refused.value.code == code


def test_the_missing_header_message() -> None:
    with pytest.raises(lookup.LookupFileError) as refused:
        lookup.parse("a.xlsx", sheet(["nothing"]))
    assert refused.value.message == "Could not find the header row (User Name, Department)"
