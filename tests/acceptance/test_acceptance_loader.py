"""Acceptance tests for request file parsing and validation.

Covers acceptance criteria:

- 20 (library half) via WE-15: ``parse_requests`` raises ``RequestFileError``
  with the eight ``(line, reason)`` pairs of the WE-15 file, in line order.
- 21: a row failing any check is reported with exactly that check's reason
  string, the first failing check wins, and a wrong first line is reported
  with the header reason while the remaining lines are still checked.
- 22: a header-only file is a valid empty list, and a file with a byte-order
  mark, CRLF line endings, padded cells and a trailing blank line parses to
  the same requests as the plain file.

The CLI half of WE-15 is in ``test_acceptance_cli_run.py``.
"""

from __future__ import annotations

from pathlib import Path
from types import ModuleType

import pytest
from acceptance_support import REQUEST_HEADER, WE1_ROWS, build_requests

WE15_FLOORS = 5
WE15_DATA_LINES = (
    "0,p1,1,5",
    "0,p2,3,3",
    "1,p3,0,4",
    "2,p1,2,4",
    "-1,p4,1,2",
    "1.5,p5,1,2",
    "3,p6,1",
    "3,p7,1,2,9",
    "4,,1,2",
)
WE15_ERRORS = [
    (3, "source and dest are the same floor: 3"),
    (4, "source floor 0 is outside 1..5"),
    (5, "duplicate passenger id 'p1' (first used on line 2)"),
    (6, "time is negative: -1"),
    (7, "time is not an integer: '1.5'"),
    (8, "expected 4 columns, found 3"),
    (9, "expected 4 columns, found 5"),
    (10, "passenger id is empty"),
]
HEADER_REASON = "header must be exactly 'time,id,source,dest'"
WE1_FLOORS = 51
UTF8_BOM = b"\xef\xbb\xbf"


def error_pairs(file_error: BaseException) -> list[tuple[int, str]]:
    """Reduce a ``RequestFileError`` to its ``(line, reason)`` pairs."""
    return [(row_error.line, row_error.reason) for row_error in file_error.errors]


def test_we15_parse_requests_reports_every_bad_line_in_order(
    loader: ModuleType,
) -> None:
    """WE-15: parse_requests raises with the eight (line, reason) pairs."""
    lines = [REQUEST_HEADER, *WE15_DATA_LINES]

    with pytest.raises(loader.RequestFileError) as raised:
        loader.parse_requests(lines, WE15_FLOORS)

    assert error_pairs(raised.value) == WE15_ERRORS


def test_we15_request_file_error_is_a_value_error(loader: ModuleType) -> None:
    """Interfaces: RequestFileError derives from ValueError."""
    assert issubclass(loader.RequestFileError, ValueError)


def test_we15_errors_attribute_is_a_tuple(loader: ModuleType) -> None:
    """Interfaces: RequestFileError.errors is a tuple of RowError."""
    lines = [REQUEST_HEADER, *WE15_DATA_LINES]

    with pytest.raises(loader.RequestFileError) as raised:
        loader.parse_requests(lines, WE15_FLOORS)

    assert isinstance(raised.value.errors, tuple)


SINGLE_ROW_REASONS = {
    "five columns": ("1,a,1,2,3", "expected 4 columns, found 5"),
    "three columns": ("1,a,1", "expected 4 columns, found 3"),
    "one column": ("1", "expected 4 columns, found 1"),
    "time not an integer": ("x,a,1,2", "time is not an integer: 'x'"),
    "time with plus sign": ("+5,a,1,2", "time is not an integer: '+5'"),
    "time with underscore": ("1_0,a,1,2", "time is not an integer: '1_0'"),
    "source not an integer": ("1,a,one,2", "source is not an integer: 'one'"),
    "dest not an integer": ("1,a,1,2.0", "dest is not an integer: '2.0'"),
    "blank id": ("1,   ,1,2", "passenger id is empty"),
    "negative time": ("-3,a,1,2", "time is negative: -3"),
    "source above top floor": ("1,a,6,2", "source floor 6 is outside 1..5"),
    "dest below floor 1": ("1,a,2,0", "dest floor 0 is outside 1..5"),
    "same floor": ("1,a,4,4", "source and dest are the same floor: 4"),
    "columns checked first": ("x,,9", "expected 4 columns, found 3"),
    "time integer before id": ("x,,9,9", "time is not an integer: 'x'"),
    "source integer before dest": ("1,a,y,z", "source is not an integer: 'y'"),
    "dest integer before id": ("1,,2,z", "dest is not an integer: 'z'"),
    "id before negative time": ("-1,,1,2", "passenger id is empty"),
    "negative time before floors": ("-1,a,0,9", "time is negative: -1"),
    "source before dest": ("1,a,0,9", "source floor 0 is outside 1..5"),
    "dest range before equality": ("1,a,3,9", "dest floor 9 is outside 1..5"),
}


@pytest.mark.parametrize("case_name", sorted(SINGLE_ROW_REASONS))
def test_bad_row_reports_its_first_failing_check(
    loader: ModuleType, case_name: str
) -> None:
    """Criterion 21: one reason per bad row, the first failing check's text."""
    row, expected_reason = SINGLE_ROW_REASONS[case_name]

    with pytest.raises(loader.RequestFileError) as raised:
        loader.parse_requests([REQUEST_HEADER, row], WE15_FLOORS)

    assert error_pairs(raised.value) == [(2, expected_reason)]


def test_wrong_header_is_reported_and_other_lines_still_checked(
    loader: ModuleType,
) -> None:
    """Criterion 21: a wrong first line gets the header reason; rows still checked."""
    lines = ["time,id,src,dest", "0,a,1,2", "0,b,3,3"]

    with pytest.raises(loader.RequestFileError) as raised:
        loader.parse_requests(lines, WE15_FLOORS)

    assert error_pairs(raised.value) == [
        (1, HEADER_REASON),
        (3, "source and dest are the same floor: 3"),
    ]


def test_duplicate_check_counts_only_earlier_valid_rows(loader: ModuleType) -> None:
    """Files and output: an id first used on an invalid row is not a duplicate."""
    lines = [REQUEST_HEADER, "0,q,3,3", "1,q,1,2"]

    with pytest.raises(loader.RequestFileError) as raised:
        loader.parse_requests(lines, WE15_FLOORS)

    assert error_pairs(raised.value) == [(2, "source and dest are the same floor: 3")]


def test_blank_lines_are_skipped_but_counted(loader: ModuleType) -> None:
    """Files and output: a blank line keeps the line numbers that follow it."""
    lines = [REQUEST_HEADER, "0,a,1,2", "", "1,b,2,2"]

    with pytest.raises(loader.RequestFileError) as raised:
        loader.parse_requests(lines, WE15_FLOORS)

    assert error_pairs(raised.value) == [(4, "source and dest are the same floor: 2")]


def test_valid_lines_parse_to_requests_in_file_order(
    models: ModuleType, loader: ModuleType
) -> None:
    """Interfaces: parse_requests keeps file order and does not sort by time."""
    passenger1, passenger2, passenger3 = WE1_ROWS
    file_order = (passenger3, passenger1, passenger2)
    lines = [REQUEST_HEADER] + [
        f"{time},{passenger_id},{source},{dest}"
        for time, passenger_id, source, dest in file_order
    ]

    parsed = loader.parse_requests(lines, WE1_FLOORS)

    assert list(parsed) == build_requests(models, file_order)


def write_bytes(directory: Path, name: str, content: bytes) -> Path:
    """Write ``content`` to ``directory/name`` and return the path."""
    path = directory / name
    path.write_bytes(content)
    return path


def test_header_only_file_is_a_valid_empty_list(
    loader: ModuleType, tmp_path: Path
) -> None:
    """Criterion 22: a header-only file loads as an empty request list."""
    path = write_bytes(tmp_path, "empty.csv", f"{REQUEST_HEADER}\n".encode())

    assert list(loader.load_requests(path, WE1_FLOORS)) == []


def test_plain_sample_file_loads_we1_requests(
    models: ModuleType, loader: ModuleType, tmp_path: Path
) -> None:
    """Criterion 22: the plain file loads to the WE-1 requests."""
    plain_text = "\n".join(
        [REQUEST_HEADER, "0,passenger1,1,51", "0,passenger2,1,37", "10,passenger3,20,1"]
    )
    path = write_bytes(tmp_path, "plain.csv", f"{plain_text}\n".encode())

    assert list(loader.load_requests(path, WE1_FLOORS)) == build_requests(
        models, WE1_ROWS
    )


def test_bom_crlf_padding_and_trailing_blank_line_parse_like_plain_file(
    loader: ModuleType, tmp_path: Path
) -> None:
    """Criterion 22: BOM, CRLF, padded cells and a blank tail change nothing."""
    plain_lines = [
        REQUEST_HEADER,
        "0,passenger1,1,51",
        "0,passenger2,1,37",
        "10,passenger3,20,1",
    ]
    plain_path = write_bytes(
        tmp_path, "plain.csv", ("\n".join(plain_lines) + "\n").encode()
    )
    awkward_lines = [
        REQUEST_HEADER,
        " 0 , passenger1 , 1 , 51 ",
        "0,  passenger2  ,1,  37",
        "  10,passenger3,20,1",
        "",
    ]
    awkward_path = write_bytes(
        tmp_path,
        "awkward.csv",
        UTF8_BOM + ("\r\n".join(awkward_lines) + "\r\n").encode(),
    )

    awkward = loader.load_requests(awkward_path, WE1_FLOORS)
    plain = loader.load_requests(plain_path, WE1_FLOORS)

    assert list(awkward) == list(plain)
    assert len(plain) == len(WE1_ROWS)


def test_load_requests_raises_request_file_error_for_bad_file(
    loader: ModuleType, tmp_path: Path
) -> None:
    """Interfaces: load_requests raises RequestFileError like parse_requests."""
    content = "\n".join([REQUEST_HEADER, *WE15_DATA_LINES]) + "\n"
    path = write_bytes(tmp_path, "bad_requests.csv", content.encode())

    with pytest.raises(loader.RequestFileError) as raised:
        loader.load_requests(path, WE15_FLOORS)

    assert error_pairs(raised.value) == WE15_ERRORS
