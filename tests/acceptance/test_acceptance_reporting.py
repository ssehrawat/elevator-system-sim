"""Acceptance tests for statistics, summaries and log writers.

Covers acceptance criterion 25 (``compute_time_stats`` and ``percentile`` give
the WE-14 values) and the library side of criterion 24: ``summarize``,
``format_summary``, ``write_positions_log`` and ``write_passenger_log`` produce
the WE-16 summary lines and file bytes for the WE-1 run, and the WE-16
header-only summary for the empty run.
"""

from __future__ import annotations

from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from acceptance_support import WE1_ROWS, build_requests, we1_full_positions

P95 = 95

# ---------------------------------------------------------------- criterion 25


def test_we14_stats_of_0_0_19(stats: ModuleType) -> None:
    """WE-14: [0, 0, 19] gives min 0, max 19, avg 6.333..., median 0, p95 19."""
    time_stats = stats.compute_time_stats([0, 0, 19])

    assert time_stats.minimum == 0
    assert time_stats.maximum == 19
    assert time_stats.average == pytest.approx(19 / 3)
    assert time_stats.median == 0
    assert time_stats.p95 == 19


def test_we14_stats_of_single_value(stats: ModuleType) -> None:
    """WE-14: [7] gives 7 for all five statistics."""
    time_stats = stats.compute_time_stats([7])

    assert (
        time_stats.minimum,
        time_stats.maximum,
        time_stats.average,
        time_stats.median,
        time_stats.p95,
    ) == (7, 7, 7, 7, 7)


def test_we14_stats_of_1_to_20(stats: ModuleType) -> None:
    """WE-14: 1..20 gives 1, 20, 10.5, 10.5 and nearest-rank p95 19."""
    time_stats = stats.compute_time_stats(list(range(1, 21)))

    assert time_stats.minimum == 1
    assert time_stats.maximum == 20
    assert time_stats.average == pytest.approx(10.5)
    assert time_stats.median == pytest.approx(10.5)
    assert time_stats.p95 == 19


def test_we14_stats_p95_of_1_to_100(stats: ModuleType) -> None:
    """WE-14: 1..100 gives p95 95."""
    assert stats.compute_time_stats(list(range(1, 101))).p95 == 95


@pytest.mark.parametrize(
    ("values", "expected"),
    [([0, 0, 19], 19), ([7], 7), (list(range(1, 21)), 19), (list(range(1, 101)), 95)],
    ids=["0-0-19", "single 7", "1..20", "1..100"],
)
def test_we14_percentile_95_is_nearest_rank(
    stats: ModuleType, values: list[int], expected: int
) -> None:
    """WE-14: percentile(values, 95) is the nearest-rank value."""
    assert stats.percentile(values, P95) == expected


def test_we14_percentile_does_not_depend_on_input_order(stats: ModuleType) -> None:
    """Interfaces: percentile sorts the values before taking the rank."""
    descending = list(range(20, 0, -1))

    assert stats.percentile(descending, P95) == 19


# ---------------------------------------------------------------- WE-16 library


WE16_SUMMARY_LINES = [
    "Scheduler: cost",
    "Building: elevators 4, floors 51, capacity 10, stop ticks 0",
    "Passengers served: 3",
    "Simulation length: 50 ticks (log rows: 51)",
    "Wait time: min 0, max 19, avg 6.33, median 0.00, p95 19",
    "Total time: min 36, max 50, avg 41.33, median 38.00, p95 50",
    "Served per elevator: elevator_0=2, elevator_1=1, elevator_2=0, elevator_3=0",
]
EMPTY_SUMMARY_LINES = [
    "Scheduler: cost",
    "Building: elevators 4, floors 51, capacity 10, stop ticks 0",
    "Passengers served: 0",
    "Simulation length: 0 ticks (log rows: 1)",
    "No passengers: the request list is empty, so there are no wait or total "
    "times to report.",
]
POSITIONS_HEADER = "time,elevator_0,elevator_1,elevator_2,elevator_3"
PASSENGER_LOG_LINES = [
    "id,car,request_time,board_time,drop_time,wait_time,total_time",
    "passenger1,0,0,0,50,0,50",
    "passenger2,0,0,0,36,0,36",
    "passenger3,1,10,29,48,19,38",
]


def lf_bytes(lines: list[str]) -> bytes:
    """Join lines with LF, end with LF, and encode as UTF-8."""
    return ("\n".join(lines) + "\n").encode("utf-8")


def expected_we1_positions_bytes() -> bytes:
    """Return the WE-16 positions log for the WE-1 run, byte for byte."""
    rows = [
        ",".join(str(value) for value in (tick, *floors))
        for tick, floors in enumerate(we1_full_positions())
    ]
    return lf_bytes([POSITIONS_HEADER, *rows])


@pytest.fixture
def we1_result(models: ModuleType, engine: ModuleType) -> Any:
    """Run WE-1 with the default configuration and scheduler."""
    return engine.run_simulation(
        build_requests(models, WE1_ROWS), models.SimulationConfig()
    )


def test_we16_summarize_counts_passengers_ticks_and_cars(
    stats: ModuleType, we1_result: Any
) -> None:
    """WE-16: 3 passengers, final tick 50, served per car 2, 1, 0, 0."""
    summary = stats.summarize(we1_result)

    assert summary.passenger_count == 3
    assert summary.final_tick == 50
    assert tuple(summary.served_per_car) == (2, 1, 0, 0)


def test_we16_format_summary_returns_lines_before_positions_log(
    models: ModuleType, stats: ModuleType, output: ModuleType, we1_result: Any
) -> None:
    """WE-16: format_summary gives the seven summary lines exactly."""
    summary = stats.summarize(we1_result)

    text = output.format_summary(summary, models.SimulationConfig(), "cost")

    assert text.splitlines() == WE16_SUMMARY_LINES


def test_we16_format_summary_of_empty_run(
    models: ModuleType, engine: ModuleType, stats: ModuleType, output: ModuleType
) -> None:
    """WE-16: the empty run's summary names no wait or total times."""
    config = models.SimulationConfig()
    summary = stats.summarize(engine.run_simulation([], config))

    text = output.format_summary(summary, config, "cost")

    assert text.splitlines() == EMPTY_SUMMARY_LINES


def test_we16_positions_log_bytes(
    output: ModuleType, we1_result: Any, tmp_path: Path
) -> None:
    """WE-16: the positions log is the header and 51 LF-terminated rows."""
    path = tmp_path / "positions.csv"

    output.write_positions_log(we1_result.positions, path)

    assert path.read_bytes() == expected_we1_positions_bytes()


def test_we16_passenger_log_bytes(
    output: ModuleType, we1_result: Any, tmp_path: Path
) -> None:
    """WE-16: the passenger log holds the header and three rows."""
    path = tmp_path / "passengers.csv"

    output.write_passenger_log(we1_result.passengers, path)

    assert path.read_bytes() == lf_bytes(PASSENGER_LOG_LINES)


def test_we16_positions_log_of_empty_run(
    models: ModuleType, engine: ModuleType, output: ModuleType, tmp_path: Path
) -> None:
    """WE-16: the empty run's log holds the header and 0,1,1,1,1."""
    result = engine.run_simulation([], models.SimulationConfig())
    path = tmp_path / "positions.csv"

    output.write_positions_log(result.positions, path)

    assert path.read_bytes() == lf_bytes([POSITIONS_HEADER, "0,1,1,1,1"])
