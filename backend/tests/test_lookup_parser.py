"""Reading the lookup sheet: the sample file (dummy data), broken files, warnings and views. No database."""

import csv
import io
import zipfile
from pathlib import Path
from typing import Any

import openpyxl  # type: ignore[import-untyped]
import pytest

from app.domain import lookup

SAMPLE = Path(__file__).parent / "data" / "domain_lookup_sample.xlsx"
CSV_SAMPLE = SAMPLE.with_suffix(".csv")
HEADER = ["SN", "User Name", "Department", "Designation", "Allow Edit"]


def sheet(*rows: list[Any]) -> bytes:
    book = openpyxl.Workbook()
    for row in rows:
        book.active.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def read(name: str, content: bytes) -> dict[str, Any]:
    return lookup.parse(name, content)[1]


def sample() -> dict[str, Any]:
    return read(SAMPLE.name, SAMPLE.read_bytes())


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
    table = read(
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
    table = read("a.xlsx", content)
    assert (table["customer_name"], table["location"], table["sections"]) == ("Acme", "Pune", ["Vashi - HO"])
    assert [(r["user_name"], r["usb_block"], r["designation"]) for r in table["rows"]] == [
        ("Asha K", "Yes", ""),
        ("Ravi", "", ""),
    ]
    assert "similar_departments" in codes(table)


def test_a_numbered_but_empty_row_is_not_a_location() -> None:
    table = read("a.xlsx", sheet(HEADER, [1, "a", "IT"], [2], [3]))
    assert table["sections"] == [] and len(table["rows"]) == 1


def test_missing_values_duplicates_and_no_rows_are_warnings() -> None:
    table = read("a.xlsx", sheet(HEADER, [1, "a", "", "x"], [2, "A", "IT", "x"], [3, "", "IT", "x"]))
    assert {"empty_department", "empty_user_name", "duplicate_user"} <= set(codes(table))
    assert codes(read("a.xlsx", sheet(HEADER))) == ["no_rows"]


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
        ("a.txt", b"User Name,Department", "unsupported_file"),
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


# CSV: the same result as from Excel


def as_csv(table_rows: list[list[str]], delimiter: str = ",", encoding: str = "utf-8") -> bytes:
    out = io.StringIO(newline="")
    csv.writer(out, delimiter=delimiter).writerows(table_rows)
    return out.getvalue().encode(encoding)


def sample_rows() -> list[list[str]]:
    with CSV_SAMPLE.open(newline="", encoding="utf-8") as source:
        return list(csv.reader(source))


def test_the_csv_sample_gives_what_the_excel_sample_gives() -> None:
    kind, table = lookup.parse(CSV_SAMPLE.name, CSV_SAMPLE.read_bytes())
    assert kind == "csv" and lookup.parse(SAMPLE.name, SAMPLE.read_bytes())[0] == "xlsx"
    assert (table["customer_name"], table["location"]) == ("XXXXXX", "XXXXXX")
    assert lookup.counts(table) == {"users": 47, "departments": 20, "locations": 2}
    assert table == sample()
    assert lookup.warnings(table) == lookup.warnings(sample())
    assert lookup.views(table) == lookup.views(sample())


@pytest.mark.parametrize(
    ("delimiter", "encoding"), [(";", "utf-8"), ("\t", "utf-8"), (",", "utf-8-sig"), (";", "cp1252")]
)
def test_other_delimiters_and_encodings(delimiter: str, encoding: str) -> None:
    assert read("a.csv", as_csv(sample_rows(), delimiter, encoding)) == sample()


def test_cp1252_text_quoted_line_breaks_ragged_rows_and_formula_like_cells() -> None:
    rows = [
        ["Customer Name : Café"],
        ["User Name", "Department", "Allow\nEdit"],
        ["Vashi - HO"],
        ["José\nPérez", "=1+1", "yes", "", "a note outside the table"],
        ["+91", "-x"],
        [],
        ["@cmd", "IT"],
    ]
    table = read("a.csv", as_csv(rows, encoding="cp1252"))
    assert table["customer_name"] == "Café" and table["sections"] == ["Vashi - HO"]
    assert [(r["user_name"], r["department"], r["allow_edit"]) for r in table["rows"]] == [
        ("José Pérez", "=1+1", "Yes"),
        ("+91", "-x", ""),
        ("@cmd", "IT", ""),
    ]


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"Name,Team\na,b\n", "header_not_found"),
        (b"", "header_not_found"),
        (b"User Name,Department\na,\x00b\n", "invalid_file"),
        ("User Name,Department\n".encode("utf-16"), "invalid_file"),
        (b"\x89PNG\r\n\x1a\n\x01\x02", "invalid_file"),
        (sheet(HEADER), "unsupported_file"),  # an Excel file renamed to .csv
        (b"PK\x03\x04 any zip", "unsupported_file"),
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"0" * 64, "unsupported_file"),
        (b"0" * (lookup.MAX_BYTES + 1), "file_too_large"),
        (b"User Name,Department\n" + b"a,IT\n" * lookup.MAX_ROWS, "too_many_rows"),
    ],
)
def test_a_csv_that_cannot_be_used_is_refused(content: bytes, code: str) -> None:
    with pytest.raises(lookup.LookupFileError) as refused:
        lookup.parse("a.csv", content)
    assert refused.value.code == code
