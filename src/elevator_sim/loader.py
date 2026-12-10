"""Request file parsing with fail-fast, whole-file validation.

The whole file is checked before any simulation starts and every bad line is
reported with one reason, so a user fixes all problems in one pass and a bad
file never leaves a half-written log behind.

File format: UTF-8 with an optional byte-order mark, LF, CRLF or CR line
endings, first line ``time,id,source,dest``. The format has no quoting, so
every physical line is one record and line numbers are always exact. Cells
are stripped; blank lines are skipped but keep their line number.

Exports: parse_requests, load_requests, RequestFileError, RowError.
"""

from __future__ import annotations

import codecs
import io
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from elevator_sim.models import Request, request_violation

HEADER_CELLS = ("time", "id", "source", "dest")
HEADER_REASON = "header must be exactly 'time,id,source,dest'"
# WHY [0-9] and not \d or int(): int() also accepts "+5", "1_0" and non-ASCII
# digits, none of which belong in a plain CSV integer column.
INTEGER_CELL = re.compile(r"-?[0-9]+")
HEADER_LINE_NUMBER = 1
LINE_ENDINGS = "\r\n"


@dataclass(frozen=True)
class RowError:
    """One rejected line of a request file and the reason it was rejected."""

    line: int
    reason: str


class RequestFileError(ValueError):
    """A request file has invalid lines; ``errors`` lists them in line order."""

    def __init__(self, errors: Sequence[RowError]) -> None:
        """Keep every row error and summarise their count in the message."""
        self.errors = tuple(errors)
        super().__init__(f"{len(self.errors)} invalid line(s)")


def load_requests(path: Path, floors: int) -> list[Request]:
    """Read and validate the request file at ``path``, in file order.

    The bytes are decoded in one step so a decoding failure can be reported
    with its line number. Raises OSError when the file cannot be read and
    RequestFileError when any line is invalid, including bytes that are not
    UTF-8.
    """
    body = path.read_bytes().removeprefix(codecs.BOM_UTF8)
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as error:
        # WHY count CR as well: a lone CR ends a line here as it does in parsing.
        valid = body[: error.start]
        breaks = valid.count(b"\n") + valid.count(b"\r") - valid.count(b"\r\n")
        raise RequestFileError(
            [RowError(breaks + 1, "not valid UTF-8 text")]
        ) from error
    # WHY newline="": LF, CRLF and lone CR all end a line, and each line keeps
    # its own ending, which parse_requests strips.
    return parse_requests(io.StringIO(text, newline=""), floors)


def parse_requests(lines: Iterable[str], floors: int) -> list[Request]:
    """Validate request file lines for a building with ``floors`` floors.

    Each line is one record, split on commas. The first line must be the
    header. Returns the requests in file order; sorting by time is the
    simulation's job. Raises RequestFileError naming every bad line, each
    with the first check it fails.
    """
    errors: list[RowError] = []
    requests: list[Request] = []
    first_line_by_id: dict[str, int] = {}
    line_count = 0
    for line_count, text in enumerate(lines, start=HEADER_LINE_NUMBER):
        cells = [cell.strip() for cell in text.rstrip(LINE_ENDINGS).split(",")]
        if line_count == HEADER_LINE_NUMBER:
            if tuple(cells) != HEADER_CELLS:
                errors.append(RowError(line_count, HEADER_REASON))
            continue
        if cells == [""]:
            continue
        outcome = _parse_row(cells, floors, first_line_by_id)
        if isinstance(outcome, str):
            errors.append(RowError(line_count, outcome))
            continue
        first_line_by_id[outcome.passenger_id] = line_count
        requests.append(outcome)
    if line_count < HEADER_LINE_NUMBER:
        errors.append(RowError(HEADER_LINE_NUMBER, HEADER_REASON))
    if errors:
        raise RequestFileError(errors)
    return requests


def _parse_row(
    cells: Sequence[str], floors: int, first_line_by_id: dict[str, int]
) -> Request | str:
    """Return the row's request, or the reason of the first check it fails.

    Only earlier valid rows are in ``first_line_by_id``, so an id first seen
    on a rejected row is not reported again as a duplicate.
    """
    if len(cells) != len(HEADER_CELLS):
        return f"expected {len(HEADER_CELLS)} columns, found {len(cells)}"
    time_cell, passenger_id, source_cell, dest_cell = cells
    numbers: list[int] = []
    for label, cell in (
        ("time", time_cell),
        ("source", source_cell),
        ("dest", dest_cell),
    ):
        number = _integer_or_none(cell)
        if number is None:
            return f"{label} is not an integer: '{cell}'"
        numbers.append(number)
    time, source, dest = numbers
    request = Request(time, passenger_id, source, dest)
    violation = request_violation(request, floors)
    if violation is not None:
        return violation
    if passenger_id in first_line_by_id:
        first_line = first_line_by_id[passenger_id]
        return (
            f"duplicate passenger id '{passenger_id}' (first used on line {first_line})"
        )
    return request


def _integer_or_none(cell: str) -> int | None:
    """Parse a plain decimal integer cell, or return None if it is not one.

    WHY catch ValueError after the pattern matched: Python refuses to convert
    integers longer than 4300 digits, and such a cell is no usable integer.
    """
    if not INTEGER_CELL.fullmatch(cell):
        return None
    try:
        return int(cell)
    except ValueError:
        return None
