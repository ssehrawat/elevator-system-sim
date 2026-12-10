"""Unit tests for elevator_sim.loader: format edge cases and every reason."""

from __future__ import annotations

from pathlib import Path

import pytest

from elevator_sim.loader import (
    RequestFileError,
    RowError,
    load_requests,
    parse_requests,
)
from elevator_sim.models import Request

HEADER = "time,id,source,dest"
FLOORS = 5
HEADER_REASON = "header must be exactly 'time,id,source,dest'"
ARABIC_ONE = "\N{ARABIC-INDIC DIGIT ONE}"
ARABIC_TWO = "\N{ARABIC-INDIC DIGIT TWO}"
TOO_LONG_FOR_INT = "9" * 5000


def errors_of(lines: list[str]) -> list[tuple[int, str]]:
    """Parse lines that must fail; return their (line, reason) pairs."""
    with pytest.raises(RequestFileError) as raised:
        parse_requests(lines, FLOORS)
    return [(error.line, error.reason) for error in raised.value.errors]


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        ("-0,a,1,2", Request(0, "a", 1, 2)),
        ("007,a,01,002", Request(7, "a", 1, 2)),
        ('3,"quoted",5,1', Request(3, '"quoted"', 5, 1)),
        ("1,ünïcode,2,3\r\n", Request(1, "ünïcode", 2, 3)),
    ],
)
def test_accepted_rows(row: str, expected: Request) -> None:
    """Negative zero, leading zeros, literal quotes and non-ASCII ids parse."""
    assert parse_requests([HEADER, row], FLOORS) == [expected]


@pytest.mark.parametrize(
    ("row", "reason"),
    [
        ("1,a,2,3,", "expected 4 columns, found 5"),
        ('3,"a,b",5,1', "expected 4 columns, found 5"),
        (f"{ARABIC_ONE},a,2,3", f"time is not an integer: '{ARABIC_ONE}'"),
        (f"1,a,{ARABIC_TWO},3", f"source is not an integer: '{ARABIC_TWO}'"),
        ("1,a,2,3e0", "dest is not an integer: '3e0'"),
        ("+1,a,2,3", "time is not an integer: '+1'"),
        ("1_0,a,2,3", "time is not an integer: '1_0'"),
        ("1,a,2,", "dest is not an integer: ''"),
        (",,,", "time is not an integer: ''"),
    ],
)
def test_rejected_rows(row: str, reason: str) -> None:
    """A comma always separates cells; only ASCII digits make an integer."""
    assert errors_of([HEADER, row]) == [(2, reason)]


def test_integer_too_long_to_convert_is_not_an_integer() -> None:
    """A 5000-digit cell is reported, and later lines are still checked."""
    lines = [HEADER, f"{TOO_LONG_FOR_INT},p,1,2", "0,q,9,1"]

    assert errors_of(lines) == [
        (2, f"time is not an integer: '{TOO_LONG_FOR_INT}'"),
        (3, "source floor 9 is outside 1..5"),
    ]


def test_stray_quote_in_header_does_not_swallow_lines() -> None:
    """Every physical line stays one record, so later errors keep their line."""
    lines = ['"time,id,source,dest\n', "0,a,1,2\n", "0,b,9,2\n"]

    assert errors_of(lines) == [
        (1, HEADER_REASON),
        (3, "source floor 9 is outside 1..5"),
    ]


def test_stray_quote_in_row_does_not_hide_later_errors() -> None:
    """An unmatched quote is just a character in the id cell."""
    lines = [f"{HEADER}\n", '0,"a,1,2\n', "0,b,1,3\n", "0,c,1,9\n"]

    assert errors_of(lines) == [(4, "dest floor 9 is outside 1..5")]


def test_whitespace_only_line_is_blank() -> None:
    """A line of spaces is skipped like an empty line."""
    assert parse_requests([HEADER, "   ", "0,a,1,2"], FLOORS) == [Request(0, "a", 1, 2)]


def test_blank_lines_keep_later_line_numbers() -> None:
    """Two skipped blank lines still count toward the reported line."""
    assert errors_of([HEADER, "", "  ", "0,a,4,4"]) == [
        (4, "source and dest are the same floor: 4")
    ]


def test_padded_header_cells_are_accepted() -> None:
    """Header cells are stripped like every other cell."""
    assert parse_requests([" time , id,source ,dest"], FLOORS) == []


def test_header_with_extra_column_is_rejected() -> None:
    """The header must name exactly the four columns."""
    assert errors_of([f"{HEADER},note"]) == [(1, HEADER_REASON)]


def test_no_lines_at_all_is_a_missing_header() -> None:
    """A file without even a header line is reported on line 1."""
    assert errors_of([]) == [(1, HEADER_REASON)]


def test_duplicate_reports_the_first_valid_line() -> None:
    """Every repeat points back to the first valid use of the id."""
    lines = [HEADER, "0,a,1,2", "1,a,2,3", "2,a,3,4"]

    assert errors_of(lines) == [
        (3, "duplicate passenger id 'a' (first used on line 2)"),
        (4, "duplicate passenger id 'a' (first used on line 2)"),
    ]


def test_request_file_error_message_counts_lines() -> None:
    """The exception text says how many lines are bad."""
    error = RequestFileError([RowError(2, "x"), RowError(5, "y")])

    assert str(error) == "2 invalid line(s)"
    assert error.errors == (RowError(2, "x"), RowError(5, "y"))


def test_very_long_cell_is_an_ordinary_bad_row() -> None:
    """Long text has no size limit of its own; the row is judged on its cells."""
    long_id = "x" * 200_000

    assert (
        parse_requests([HEADER, f"0,{long_id},1,2"], FLOORS)[0].passenger_id == long_id
    )


def test_invalid_utf8_after_byte_order_mark_reports_the_right_line(
    tmp_path: Path,
) -> None:
    """The mark is not counted when locating the undecodable byte."""
    path = tmp_path / "bom.csv"
    path.write_bytes(b"\xef\xbb\xbft\n\xff\n")

    with pytest.raises(RequestFileError) as raised:
        load_requests(path, FLOORS)

    assert raised.value.errors == (RowError(2, "not valid UTF-8 text"),)


def test_load_requests_reports_invalid_utf8_with_its_line(tmp_path: Path) -> None:
    """Bytes that are not UTF-8 give a row error on the line holding them."""
    path = tmp_path / "latin1.csv"
    path.write_bytes(f"{HEADER}\n0,a,1,2\n0,caf\xe9,1,2\n".encode("latin-1"))

    with pytest.raises(RequestFileError) as raised:
        load_requests(path, FLOORS)

    assert raised.value.errors == (RowError(3, "not valid UTF-8 text"),)


@pytest.mark.parametrize("ending", [b"\n", b"\r\n", b"\r"])
def test_invalid_utf8_line_number_for_every_line_ending(
    tmp_path: Path, ending: bytes
) -> None:
    """LF, CRLF and lone CR all count as line breaks when locating the byte."""
    path = tmp_path / "endings.csv"
    lines = [HEADER.encode(), b"0,a,1,2", b"0,\xff,1,2"]
    path.write_bytes(ending.join(lines) + ending)

    with pytest.raises(RequestFileError) as raised:
        load_requests(path, FLOORS)

    assert raised.value.errors == (RowError(3, "not valid UTF-8 text"),)


def test_load_requests_on_empty_file_reports_missing_header(tmp_path: Path) -> None:
    """A zero-byte file is not a valid empty request list."""
    path = tmp_path / "empty.csv"
    path.write_bytes(b"")

    with pytest.raises(RequestFileError) as raised:
        load_requests(path, FLOORS)

    assert raised.value.errors == (RowError(1, HEADER_REASON),)


def test_load_requests_handles_old_mac_line_endings(tmp_path: Path) -> None:
    """Bare CR line endings still separate rows."""
    path = tmp_path / "cr.csv"
    path.write_bytes(f"{HEADER}\r0,a,1,2\r1,b,2,1\r".encode())

    assert [r.passenger_id for r in load_requests(path, FLOORS)] == ["a", "b"]


def test_load_requests_missing_file_raises_os_error(tmp_path: Path) -> None:
    """A missing file is an OSError for the caller to report."""
    with pytest.raises(FileNotFoundError):
        load_requests(tmp_path / "absent.csv", FLOORS)
