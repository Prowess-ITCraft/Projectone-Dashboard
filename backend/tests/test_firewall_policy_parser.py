"""Reading the firewall policy sheet: generated CSV and XLSX files with invented data (customer XXXXXX, users like
User 01, departments like Dept A). No database."""

import csv
import io
from typing import Any

import openpyxl  # type: ignore[import-untyped]
import pytest

from app.domain import firewall_policy as fp
from app.domain.lookup import LookupFileError

HEADER = [
    "Sr N",
    "User Name",
    "Departmt",
    "Allow Internet",
    "Bandwidth Allocation H, Med, Normal",
    "Allow Official Emails",
    "Allow Personal Emails",
    "Allow Teams",
    "Allow You Tube",
    "Allow Social Sites",
    "Allow Fin & Bank",
    "Allow Govt Sites",
    "Allow Sports",
    "Allow S/W Downloads",
    "Allow SSL VPN / WFH",
]


ORDER = [
    "allow_internet", "bandwidth", "allow_official_emails", "allow_personal_emails", "allow_teams", "allow_youtube",
    "allow_social_sites", "allow_fin_bank", "allow_govt_sites", "allow_sports", "allow_sw_downloads", "allow_ssl_vpn",
]  # fmt: skip


def cells(bandwidth: str = "High", **by_key: str) -> list[str]:
    """The twelve value cells of a user row, in the order of HEADER: Y everywhere except what is given."""
    return [bandwidth if k == "bandwidth" else by_key.get(k, "Y") for k in ORDER]


def user(n: int, dept: str = "Dept A", *, values: list[str] | None = None, remark: str = "") -> list[str]:
    cells = values if values is not None else ["Y", "High", *["Y"] * 5, *["N"] * 4, "N"]
    return [str(n), f"User {n:02d}", dept, *cells, remark]


def preface(*, header: list[str] | None = None, top: int = 4) -> list[list[Any]]:
    labels: list[list[Any]] = [["Customer Name : XXXXXX"], ["Location : Site A"], [], ["Firewall policy"]]
    return [*labels[:top], header or HEADER]


def as_csv(rows: list[list[Any]]) -> bytes:
    out = io.StringIO()
    csv.writer(out).writerows(rows)
    return out.getvalue().encode()


def as_xlsx(rows: list[list[Any]]) -> bytes:
    book = openpyxl.Workbook()
    for row in rows:
        book.active.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def read(rows: list[list[Any]], how: str = "csv") -> dict[str, Any]:
    content = as_csv(rows) if how == "csv" else as_xlsx(rows)
    return fp.parse(f"policy.{how}", content)[1]


def value(table: dict[str, Any], index: int, key: str) -> tuple[str, str]:
    cell = table["rows"][index]["values"][key]
    return cell["v"], cell["raw"]


@pytest.mark.parametrize("how", ["csv", "xlsx"])
def test_the_header_is_found_on_row_5_and_the_labels_above_are_read(how: str) -> None:
    table = read([*preface(), user(1), user(2, "Dept B")], how)
    assert (table["customer_name"], table["location"]) == ("XXXXXX", "Site A")
    assert [r["line"] for r in table["rows"]] == [6, 7]
    assert fp.counts(table) == {"users": 2, "departments": 2, "locations": 0}
    assert [c["label"] for c in table["categories"]][:3] == [
        "Allow Internet",
        "Allow Official Emails",
        "Allow Personal Emails",
    ]
    assert len(table["categories"]) == 11  # bandwidth is kept apart from the Allow columns


@pytest.mark.parametrize("heading", ["Departmt", "Department", "DEPARTMENT", " Depart  ment ", "Dept"])
def test_department_headings_are_matched_loosely(heading: str) -> None:
    header = [heading if h == "Departmt" else h for h in HEADER]
    table = read([*preface(header=header), user(1)])
    assert table["rows"][0]["department"] == "Dept A"


def test_the_header_may_start_anywhere_and_is_not_found_without_the_two_headings() -> None:
    table = read([["x"], ["y"], ["z"], ["a"], ["b"], ["c"], HEADER, user(1)])
    assert table["rows"][0]["line"] == 8
    without = [h for h in HEADER if h != "User Name"]
    with pytest.raises(LookupFileError) as error:
        fp.parse("policy.csv", as_csv([*preface(header=without), user(1)]))
    assert error.value.code == "header_not_found" and error.value.status == 400
    assert "User Name, Department" in error.value.message


def test_columns_are_read_by_heading_and_not_by_position() -> None:
    header = ["User Name", "Allow Teams", "Departmt", "Allow Internet", "Bandwidth Allocation"]
    table = read([*preface(header=header), ["User 01", "N", "Dept A", "Y", "Normal"]])
    row = table["rows"][0]
    assert (row["user_name"], row["department"], row["bandwidth"]) == ("User 01", "Dept A", "Normal")
    assert value(table, 0, "allow_teams") == ("no", "N") and value(table, 0, "allow_internet") == ("yes", "Y")
    assert [c["key"] for c in table["categories"]] == ["allow_teams", "allow_internet"]


def test_an_unknown_allow_column_is_kept_as_an_extra_category_named_as_written() -> None:
    header = [*HEADER, "Allow  Gaming Sites"]
    table = read([*preface(header=header), [*user(1)[:-1], "Y", "after"]])
    extra = table["categories"][-1]
    assert extra["label"] == "Allow Gaming Sites"
    assert value(table, 0, extra["key"]) == ("yes", "Y")
    assert table["rows"][0]["remark"] == "after"  # the remark column comes after the last heading


@pytest.mark.parametrize("how", ["csv", "xlsx"])
@pytest.mark.parametrize("column", [1, 2])
def test_a_row_with_one_filled_cell_starts_a_location_in_column_b_or_c(how: str, column: int) -> None:
    def place(text: str) -> list[Any]:
        return [*[""] * column, text]

    rows = [*preface(), user(1), place("Vashi - HO"), user(2), user(3), place("Khopoli -Factory"), user(4)]
    table = read(rows, how)
    assert table["locations"] == ["Vashi - HO", "Khopoli -Factory"]
    assert [r["location"] for r in table["rows"]] == [None, 0, 0, 1]


def test_a_numbered_row_with_nothing_else_is_blank_and_not_a_location() -> None:
    table = read([*preface(), user(1), ["2"], user(3)])
    assert table["locations"] == [] and len(table["rows"]) == 2


@pytest.mark.parametrize(
    ("text", "state"),
    [("Y", "yes"), ("y", "yes"), ("yes", "yes"), ("YES", "yes"), ("N", "no"), ("n", "no"), ("no", "no"), ("No", "no")],
)
def test_yes_and_no_in_any_case(text: str, state: str) -> None:
    table = read([*preface(), user(1, values=cells(allow_official_emails=text))])
    assert value(table, 0, "allow_official_emails") == (state, text)
    assert fp.warnings(table) == []  # no "not Yes or No" warning for these


@pytest.mark.parametrize("how", ["csv", "xlsx"])
@pytest.mark.parametrize("text", ["}", "as per requirement", "?"])
def test_anything_else_is_to_be_confirmed_with_the_text_kept_in_every_category(how: str, text: str) -> None:
    for key in ORDER:
        if key == "bandwidth":  # bandwidth is text
            continue
        table = read([*preface(), user(1, values=cells(**{key: text}))], how)
        assert value(table, 0, key) == ("confirm", text)
        assert [v["v"] for k, v in table["rows"][0]["values"].items() if k != key].count("confirm") == 0


def test_empty_is_not_specified_and_bandwidth_is_text() -> None:
    table = read([*preface(), user(1, values=cells("", allow_internet="")), user(2, values=cells("Med"))])
    assert value(table, 0, "allow_internet") == ("unspecified", "")
    assert table["rows"][0]["bandwidth"] == "" and table["rows"][1]["bandwidth"] == "Med"
    group = fp.policy_groups(table)[0]
    assert {p["label"]: p["value"] for p in group["pattern"]}["Bandwidth Allocation"] == "Not specified"


def test_the_remark_column_after_the_last_heading_is_kept() -> None:
    table = read([*preface(), user(1, remark="As per requirement"), user(2)])
    assert [r["remark"] for r in table["rows"]] == ["As per requirement", ""]


def test_the_to_be_confirmed_warning_gives_count_and_examples_and_invents_nothing() -> None:
    bad = cells(allow_official_emails="}", allow_ssl_vpn="as per requirement")
    table = read([*preface(), user(1, values=bad), user(2)])
    (warning,) = fp.warnings(table)
    assert warning["code"] == "to_be_confirmed"
    assert "2 cells" in warning["message"]
    assert 'row 6, Allow Official Emails: "}"' in warning["message"]
    assert 'Allow SSL VPN / WFH: "as per requirement"' in warning["message"]


def pattern_cells(first: str, second: str = "Y") -> list[str]:
    return cells(first, allow_official_emails=second)


def test_groups_are_numbered_by_size_with_ties_in_file_order() -> None:
    rows = [
        user(1, values=pattern_cells("Normal")),  # pattern P
        user(2, values=pattern_cells("High")),  # pattern Q
        user(3, values=pattern_cells("Normal")),
        user(4, values=pattern_cells("Med")),  # pattern R
        user(5, values=pattern_cells("High")),
        user(6, "Dept B", values=pattern_cells("Normal")),
        user(7, values=pattern_cells("Normal", "N")),  # pattern S
    ]
    table = read([*preface(), *rows])
    groups = fp.policy_groups(table)
    names = [[m["user_name"] for m in g["members"]] for g in groups]
    # P has 3 users, Q has 2, then R and S have one each: R first because it comes first in the file
    assert [g["name"] for g in groups] == ["Group 1", "Group 2", "Group 3", "Group 4"]
    assert names == [["User 01", "User 03", "User 06"], ["User 02", "User 05"], ["User 04"], ["User 07"]]
    assert groups[0]["departments"] == ["Dept A", "Dept B"]
    assert read([*preface(), *rows]) == table and fp.policy_groups(read([*preface(), *rows])) == groups  # stable
    assert fp.summary(table)["policy_groups"] == 4


def test_a_to_be_confirmed_value_is_its_own_pattern_value() -> None:
    table = read(
        [
            *preface(),
            user(1, values=pattern_cells("High", "}")),
            user(2, values=pattern_cells("High", "as per x")),
            user(3, values=pattern_cells("High", "Y")),
        ]
    )
    groups = fp.policy_groups(table)
    assert [g["users"] for g in groups] == [2, 1]
    pattern = {p["label"]: p["value"] for p in groups[0]["pattern"]}
    assert pattern["Allow Official Emails"] == "To be confirmed" and pattern["Bandwidth Allocation"] == "High"
    assert groups[0]["members"][0]["to_confirm"] == [{"label": "Allow Official Emails", "text": "}"}]


def test_fourteen_style_grouping_of_many_users() -> None:
    rows = []
    for n in range(1, 43):
        group = n % 14
        flags = {k: "Y" if group >> b & 1 else "N" for b, k in enumerate(k for k in ORDER if k != "bandwidth")}
        rows.append(user(n, f"Dept {n % 4}", values=cells("Normal", **flags)))
    table = read([*preface(), *rows])
    groups = fp.policy_groups(table)
    assert len(groups) == 14 and [g["users"] for g in groups] == [3] * 14
    assert [g["name"] for g in groups][:3] == ["Group 1", "Group 2", "Group 3"]
    assert (
        groups[0]["members"][0]["user_name"] == "User 01"
    )  # ties keep the file order, so the first pattern of the file is Group 1


def test_the_summary_counts_locations_users_and_users_to_confirm() -> None:
    bad = cells(allow_official_emails="}")
    rows = [user(1), ["Vashi - HO"], user(2, "Dept B", values=bad), user(3), ["", "Khopoli"], user(4)]
    table = read([*preface(), *rows])
    assert fp.summary(table) == {
        "users": 4,
        "departments": 2,
        "locations": [{"name": "Vashi - HO", "users": 2}, {"name": "Khopoli", "users": 1}],
        "users_without_location": 1,
        "policy_groups": 2,
        "users_to_confirm": 1,
    }


def test_the_vpn_view_lists_allowed_and_to_be_confirmed_users_with_the_remark() -> None:
    def vpn(text: str) -> list[str]:
        return cells(allow_ssl_vpn=text)

    rows = [
        user(1, values=vpn("Y"), remark="Home office"),
        user(2, values=vpn("N")),
        user(3, "Dept B", values=vpn("}"), remark="As per requirement"),
        user(4, values=vpn("")),
        ["Vashi - HO"],
        user(5, values=vpn("yes")),
    ]
    found = fp.vpn(read([*preface(), *rows]))
    assert [(u["user_name"], u["remark"]) for u in found["allowed"]] == [("User 01", "Home office"), ("User 05", "")]
    assert found["allowed"][1]["location"] == "Vashi - HO"
    (waiting,) = found["to_confirm"]
    assert (waiting["user_name"], waiting["department"], waiting["value"], waiting["remark"]) == (
        "User 03",
        "Dept B",
        "}",
        "As per requirement",
    )


def test_a_view_with_nothing_says_so_in_plain_words() -> None:
    no_vpn = [h for h in HEADER if "VPN" not in h]
    table = read([*preface(header=no_vpn), user(1)[:-2]])
    assert fp.view(table, "vpn")["rows"] == []
    assert fp.view(table, "vpn")["empty"] == "This sheet has no Allow SSL VPN / WFH column."
    none = read([*preface(), user(1)])
    assert (
        fp.view(none, "vpn")["empty"] == "No user is allowed Allow SSL VPN / WFH and none is waiting to be confirmed."
    )


def test_every_view_is_a_table_of_text() -> None:
    table = read([*preface(), user(1), ["Vashi - HO"], user(2)])
    for name, one in fp.views(table).items():
        assert name in fp.VIEWS
        assert all(len(row) == len(one["columns"]) for row in one["rows"])
        assert all(isinstance(cell, str) for row in one["rows"] for cell in row)


@pytest.mark.parametrize("name", ["policy.xls", "policy.xlsm", "policy.txt"])
def test_the_file_types_and_limits_are_those_of_the_domain_lookup(name: str) -> None:
    with pytest.raises(LookupFileError):
        fp.parse(name, b"x")
    with pytest.raises(LookupFileError) as error:
        fp.parse("policy.csv", b"a" * (5 * 1024 * 1024 + 1))
    assert error.value.code == "file_too_large"


def test_more_than_5000_rows_is_refused() -> None:
    rows = [*preface(), *[user(n) for n in range(1, 5100)]]
    with pytest.raises(LookupFileError) as error:
        fp.parse("policy.csv", as_csv(rows))
    assert error.value.code == "too_many_rows"
