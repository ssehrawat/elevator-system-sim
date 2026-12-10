"""Acceptance tests for seeded workloads and the ``compare`` subcommand.

Covers acceptance criteria:

- 26: ``compare`` prints the header line, an empty line and a Markdown table
  with the nine named columns and 18 data rows in the specified order.
- 27: ``compare`` output is byte-identical for the same seed and differs
  between ``--seed 42`` and ``--seed 43``.
- 28: ``generate_workload`` is deterministic, returns valid requests with
  unique ids and non-decreasing times in ``0..window-1``, and meets the
  up-peak, down-peak and inter-floor proportions at the comparison defaults.
- 29: with default arguments the ``cost`` row has a strictly lower
  ``total_avg`` than ``nearest`` and ``round-robin`` in all six groups.
- 30: every table line printed by ``compare`` with default arguments appears
  verbatim in ``README.md``.

The default comparison (18 runs of 300 passengers) is computed once per module
and shared, because it is the slowest thing the suite runs.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from types import ModuleType
from typing import Any

import pytest
from acceptance_support import REPO_ROOT, run_cli

WORKLOAD_NAMES = ("up-peak", "down-peak", "inter-floor")
STOP_TICK_VALUES = ("0", "1")
SCHEDULER_NAMES = ("cost", "nearest", "round-robin")
TABLE_COLUMNS = [
    "workload",
    "stop_ticks",
    "scheduler",
    "wait_avg",
    "wait_p95",
    "wait_max",
    "total_avg",
    "total_p95",
    "total_max",
]
DATA_ROW_COUNT = 18
DEFAULT_HEADER_LINE = (
    "Comparison: elevators 4, floors 51, capacity 10, passengers 300, window 900, "
    "seed 42"
)

DEFAULT_PASSENGERS = 300
DEFAULT_WINDOW = 900
DEFAULT_SEED = 42
OTHER_SEED = 43
DEFAULT_FLOORS = 51
LOBBY_FLOOR = 1
MIN_PEAK_SHARE = 0.80
MAX_INTER_FLOOR_LOBBY_SHARE = 0.10

SMALL_PASSENGERS = 20
SMALL_WINDOW = 60
SMALL_SEED = 7

TWO_DECIMALS = re.compile(r"\d+\.\d{2}")
WHOLE_NUMBER = re.compile(r"\d+")
SEPARATOR_CELL = re.compile(r":?-+:?")


def split_table_line(line: str) -> list[str]:
    """Split one Markdown pipe-table line into stripped cells."""
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


@dataclass(frozen=True)
class ComparisonOutput:
    """The ``compare`` stdout split into its parts."""

    lines: list[str]

    @property
    def header_line(self) -> str:
        """The ``Comparison:`` line."""
        return self.lines[0]

    @property
    def table_lines(self) -> list[str]:
        """Every line of the Markdown table, column header included."""
        return self.lines[2:]

    @property
    def data_rows(self) -> list[list[str]]:
        """The table's data rows as cell lists (after header and separator)."""
        return [split_table_line(line) for line in self.table_lines[2:]]

    def row_by_key(self) -> dict[tuple[str, str, str], dict[str, str]]:
        """Map (workload, stop_ticks, scheduler) to the row's cells by column."""
        rows: dict[tuple[str, str, str], dict[str, str]] = {}
        for cells in self.data_rows:
            named = dict(zip(TABLE_COLUMNS, cells, strict=True))
            rows[(named["workload"], named["stop_ticks"], named["scheduler"])] = named
        return rows


def compare_stdout(cli: ModuleType, *extra_args: str) -> str:
    """Run ``compare`` in-process and return its stdout, requiring status 0."""
    outcome = run_cli(cli, ["compare", *extra_args])
    assert outcome.status == 0, outcome.stderr
    return outcome.stdout


@pytest.fixture(scope="module")
def default_stdout(cli: ModuleType) -> str:
    """Stdout of ``compare`` with default arguments, computed once."""
    return compare_stdout(cli)


@pytest.fixture(scope="module")
def default_output(default_stdout: str) -> ComparisonOutput:
    """Split the default ``compare`` stdout into lines."""
    return ComparisonOutput(default_stdout.splitlines())


# ---------------------------------------------------------------- criterion 26


def test_compare_prints_header_line_then_empty_line(
    default_output: ComparisonOutput,
) -> None:
    """Criterion 26: the configuration line, then one empty line."""
    assert default_output.header_line == DEFAULT_HEADER_LINE
    assert default_output.lines[1] == ""


def test_compare_prints_exactly_the_table_after_the_header(
    default_output: ComparisonOutput,
) -> None:
    """Criterion 26: column header, separator and 18 data rows, nothing more."""
    assert len(default_output.table_lines) == 2 + DATA_ROW_COUNT


def test_compare_table_has_the_nine_named_columns(
    default_output: ComparisonOutput,
) -> None:
    """Criterion 26: the column header names the nine columns in order."""
    assert split_table_line(default_output.table_lines[0]) == TABLE_COLUMNS


def test_compare_table_has_markdown_separator_row(
    default_output: ComparisonOutput,
) -> None:
    """Criterion 26: the second table line is a Markdown separator row."""
    cells = split_table_line(default_output.table_lines[1])

    assert len(cells) == len(TABLE_COLUMNS)
    assert all(SEPARATOR_CELL.fullmatch(cell) for cell in cells)


def test_compare_rows_are_in_the_specified_order(
    default_output: ComparisonOutput,
) -> None:
    """Criterion 26: by workload, then stop ticks 0 and 1, then scheduler."""
    expected_keys = [
        [workload, stop_ticks, scheduler]
        for workload in WORKLOAD_NAMES
        for stop_ticks in STOP_TICK_VALUES
        for scheduler in SCHEDULER_NAMES
    ]

    observed_keys = [cells[:3] for cells in default_output.data_rows]

    assert observed_keys == expected_keys


def test_compare_cells_are_well_formed_numbers(
    default_output: ComparisonOutput,
) -> None:
    """Criterion 26: averages have two decimals; p95 and max are whole ticks."""
    for cells in default_output.data_rows:
        assert len(cells) == len(TABLE_COLUMNS), cells
        named = dict(zip(TABLE_COLUMNS, cells, strict=True))
        for column in ("wait_avg", "total_avg"):
            assert TWO_DECIMALS.fullmatch(named[column]), (column, cells)
        for column in ("wait_p95", "wait_max", "total_p95", "total_max"):
            assert WHOLE_NUMBER.fullmatch(named[column]), (column, cells)


def test_compare_honours_its_options(cli: ModuleType) -> None:
    """Criterion 26: the header line echoes the options actually used."""
    stdout = compare_stdout(
        cli,
        "--passengers",
        str(SMALL_PASSENGERS),
        "--window",
        str(SMALL_WINDOW),
        "--seed",
        str(SMALL_SEED),
    )

    assert stdout.splitlines()[0] == (
        "Comparison: elevators 4, floors 51, capacity 10, passengers 20, "
        "window 60, seed 7"
    )


def test_format_comparison_is_the_table_printed_by_compare(
    cli: ModuleType, models: ModuleType, compare: ModuleType
) -> None:
    """Interfaces: format_comparison returns the table only, as compare prints it."""
    stdout = compare_stdout(
        cli,
        "--passengers",
        str(SMALL_PASSENGERS),
        "--window",
        str(SMALL_WINDOW),
        "--seed",
        str(SMALL_SEED),
    )
    rows = compare.run_comparison(
        models.SimulationConfig(),
        passengers=SMALL_PASSENGERS,
        window=SMALL_WINDOW,
        seed=SMALL_SEED,
    )

    table_text = compare.format_comparison(rows)

    assert table_text.splitlines() == stdout.splitlines()[2:]


def test_run_comparison_returns_18_rows_in_order(
    models: ModuleType, compare: ModuleType
) -> None:
    """Interfaces: run_comparison covers 3 workloads x 2 stop ticks x 3 schedulers."""
    rows = compare.run_comparison(
        models.SimulationConfig(),
        passengers=SMALL_PASSENGERS,
        window=SMALL_WINDOW,
        seed=SMALL_SEED,
    )

    observed = [(row.workload, str(row.stop_ticks), row.scheduler) for row in rows]

    assert observed == [
        (workload, stop_ticks, scheduler)
        for workload in WORKLOAD_NAMES
        for stop_ticks in STOP_TICK_VALUES
        for scheduler in SCHEDULER_NAMES
    ]


@pytest.mark.parametrize(
    "bad_option",
    [
        ["--passengers", "0"],
        ["--window", "0"],
        ["--elevators", "0"],
        ["--floors", "1"],
        ["--capacity", "0"],
    ],
    ids=["passengers 0", "window 0", "elevators 0", "floors 1", "capacity 0"],
)
def test_compare_usage_error_exits_2(cli: ModuleType, bad_option: list[str]) -> None:
    """Interfaces: out-of-range compare options exit with status 2."""
    assert run_cli(cli, ["compare", *bad_option]).status == 2


# ---------------------------------------------------------------- criterion 27


def test_compare_is_byte_identical_for_the_same_seed(
    cli: ModuleType, default_stdout: str
) -> None:
    """Criterion 27: a second default run prints exactly the same bytes."""
    second_stdout = compare_stdout(cli, "--seed", str(DEFAULT_SEED))

    assert second_stdout.encode("utf-8") == default_stdout.encode("utf-8")


def test_compare_differs_between_seed_42_and_43(
    cli: ModuleType, default_output: ComparisonOutput
) -> None:
    """Criterion 27: --seed 43 changes the table, not only the header line."""
    other = ComparisonOutput(
        compare_stdout(cli, "--seed", str(OTHER_SEED)).splitlines()
    )

    assert other.header_line.endswith(f"seed {OTHER_SEED}")
    assert other.table_lines != default_output.table_lines


# ---------------------------------------------------------------- criterion 29


@pytest.mark.parametrize("stop_ticks", STOP_TICK_VALUES)
@pytest.mark.parametrize("workload", WORKLOAD_NAMES)
def test_cost_has_strictly_lowest_total_avg_in_each_group(
    default_output: ComparisonOutput, workload: str, stop_ticks: str
) -> None:
    """Criterion 29: cost beats nearest and round-robin on total_avg."""
    rows = default_output.row_by_key()

    total_avg = {
        scheduler: float(rows[(workload, stop_ticks, scheduler)]["total_avg"])
        for scheduler in SCHEDULER_NAMES
    }

    assert total_avg["cost"] < total_avg["nearest"]
    assert total_avg["cost"] < total_avg["round-robin"]


# ---------------------------------------------------------------- criterion 30


def test_readme_contains_every_default_comparison_table_line(
    default_output: ComparisonOutput,
) -> None:
    """Criterion 30: each printed table line appears verbatim in README.md."""
    readme_lines = set(
        (REPO_ROOT / "README.md").read_text(encoding="utf-8").splitlines()
    )

    missing = [line for line in default_output.table_lines if line not in readme_lines]

    assert missing == []


# ---------------------------------------------------------------- criterion 28


def generate(workloads: ModuleType, name: str, **overrides: int) -> list[Any]:
    """Generate a workload at the comparison defaults, with overrides."""
    settings = {
        "passengers": DEFAULT_PASSENGERS,
        "floors": DEFAULT_FLOORS,
        "window": DEFAULT_WINDOW,
        "seed": DEFAULT_SEED,
        **overrides,
    }
    return list(workloads.generate_workload(name, **settings))


@pytest.mark.parametrize("workload", WORKLOAD_NAMES)
def test_generate_workload_is_deterministic(
    workloads: ModuleType, workload: str
) -> None:
    """Criterion 28: the same arguments give the same requests."""
    assert generate(workloads, workload) == generate(workloads, workload)


@pytest.mark.parametrize("workload", WORKLOAD_NAMES)
def test_generate_workload_depends_on_the_seed(
    workloads: ModuleType, workload: str
) -> None:
    """Criterion 28: a different seed gives different traffic."""
    assert generate(workloads, workload) != generate(
        workloads, workload, seed=OTHER_SEED
    )


WORKLOAD_SHAPES = {
    "comparison defaults": {},
    "two floors, one-tick window": {"floors": 2, "window": 1, "passengers": 25},
    "small building": {"floors": 6, "window": 15, "passengers": 40, "seed": 3},
}


@pytest.mark.parametrize("shape_name", sorted(WORKLOAD_SHAPES))
@pytest.mark.parametrize("workload", WORKLOAD_NAMES)
def test_generate_workload_returns_valid_requests(
    models: ModuleType, workloads: ModuleType, workload: str, shape_name: str
) -> None:
    """Criterion 28: valid requests, ids p0..pN-1 once each, sorted times."""
    overrides = WORKLOAD_SHAPES[shape_name]
    passengers = overrides.get("passengers", DEFAULT_PASSENGERS)
    floors = overrides.get("floors", DEFAULT_FLOORS)
    window = overrides.get("window", DEFAULT_WINDOW)

    requests = generate(workloads, workload, **overrides)

    assert len(requests) == passengers
    assert sorted(request.passenger_id for request in requests) == sorted(
        f"p{index}" for index in range(passengers)
    )
    for request in requests:
        assert models.request_violation(request, floors) is None, request
        assert 0 <= request.time <= window - 1, request
    times = [request.time for request in requests]
    assert times == sorted(times)


def lobby_share(requests: list[Any], attribute: str) -> float:
    """Fraction of requests whose ``attribute`` is the lobby floor."""
    counts = Counter(getattr(request, attribute) == LOBBY_FLOOR for request in requests)
    return counts[True] / len(requests)


def test_up_peak_has_at_least_80_percent_lobby_departures(
    workloads: ModuleType,
) -> None:
    """Criterion 28: up-peak at the defaults starts >= 80% of trips at floor 1."""
    assert lobby_share(generate(workloads, "up-peak"), "source") >= MIN_PEAK_SHARE


def test_down_peak_has_at_least_80_percent_lobby_arrivals(
    workloads: ModuleType,
) -> None:
    """Criterion 28: down-peak at the defaults ends >= 80% of trips at floor 1."""
    assert lobby_share(generate(workloads, "down-peak"), "dest") >= MIN_PEAK_SHARE


def test_inter_floor_has_at_most_10_percent_lobby_departures(
    workloads: ModuleType,
) -> None:
    """Criterion 28: inter-floor at the defaults starts <= 10% of trips at floor 1."""
    share = lobby_share(generate(workloads, "inter-floor"), "source")

    assert share <= MAX_INTER_FLOOR_LOBBY_SHARE
