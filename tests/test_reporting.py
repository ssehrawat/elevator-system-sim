"""Unit tests for elevator_sim.stats and elevator_sim.output."""

from __future__ import annotations

from pathlib import Path

import pytest

from elevator_sim.models import PassengerResult, SimulationConfig, SimulationResult
from elevator_sim.output import format_summary, write_passenger_log, write_positions_log
from elevator_sim.stats import (
    Summary,
    TimeStats,
    compute_time_stats,
    percentile,
    summarize,
)


def test_median_of_even_count_is_mean_of_middle_pair() -> None:
    """[1, 2, 4, 10] has median 3.0."""
    assert compute_time_stats([10, 1, 4, 2]).median == 3.0


@pytest.mark.parametrize(
    ("percent", "expected"), [(1, 10), (50, 20), (51, 30), (100, 40)]
)
def test_percentile_nearest_rank_boundaries(percent: int, expected: int) -> None:
    """Rank is ceil(percent * n / 100); 100 is the maximum."""
    assert percentile([40, 10, 30, 20], percent) == expected


@pytest.mark.parametrize("percent", [0, 101, -5])
def test_percentile_rejects_percent_outside_1_to_100(percent: int) -> None:
    """Percent 0 has no nearest rank, so it is refused like 101."""
    with pytest.raises(ValueError, match=r"percent must be in 1\.\.100"):
        percentile([1, 2], percent)


def test_empty_values_are_rejected() -> None:
    """Statistics of nothing are undefined, not zero."""
    with pytest.raises(ValueError, match="empty"):
        percentile([], 95)
    with pytest.raises(ValueError, match="empty"):
        compute_time_stats([])


def test_summarize_counts_passengers_per_car() -> None:
    """Cars with no passengers still appear with 0."""
    passengers = (
        PassengerResult("a", 2, 0, 1, 3),
        PassengerResult("b", 2, 0, 0, 4),
    )
    result = SimulationResult(((1, 1, 1),) * 5, passengers)

    summary = summarize(result)

    assert summary.served_per_car == (0, 0, 2)
    assert summary.wait == TimeStats(0, 1, 0.5, 0.5, 1)


def test_format_summary_prints_two_decimals() -> None:
    """Averages and medians print with exactly two decimals."""
    stats = TimeStats(minimum=1, maximum=2, average=4 / 3, median=1.5, p95=2)
    summary = Summary(2, 9, stats, stats, (2,))

    text = format_summary(summary, SimulationConfig(elevators=1), "nearest")

    assert "avg 1.33, median 1.50, p95 2" in text
    assert text.splitlines()[-1] == "Served per elevator: elevator_0=2"
    assert not text.endswith("\n")


def test_positions_log_has_one_column_per_car(tmp_path: Path) -> None:
    """Two cars give two elevator columns and LF-only endings."""
    path = tmp_path / "positions.csv"

    write_positions_log([(1, 1), (2, 1)], path)

    assert path.read_bytes() == b"time,elevator_0,elevator_1\n0,1,1\n1,2,1\n"


def test_positions_log_refuses_empty_input(tmp_path: Path) -> None:
    """Without a row there is no way to know the car count."""
    with pytest.raises(ValueError, match="at least one row"):
        write_positions_log([], tmp_path / "positions.csv")


def test_passenger_log_quotes_ids_with_commas(tmp_path: Path) -> None:
    """An id containing a comma stays one CSV cell."""
    path = tmp_path / "passengers.csv"

    write_passenger_log([PassengerResult("a,b", 0, 1, 2, 5)], path)

    assert path.read_bytes() == (
        b"id,car,request_time,board_time,drop_time,wait_time,total_time\n"
        b'"a,b",0,1,2,5,1,4\n'
    )


def test_format_summary_rounds_exact_halves_to_even() -> None:
    """0.125 and 0.375 are exact in binary; ``.2f`` rounds them half to even."""
    stats = TimeStats(minimum=0, maximum=1, average=0.125, median=0.375, p95=1)
    summary = Summary(8, 3, stats, stats, (8,))

    text = format_summary(summary, SimulationConfig(elevators=1), "cost")

    assert "avg 0.12, median 0.38," in text


def test_format_summary_without_passengers_has_no_statistics_lines() -> None:
    """An empty run prints an explanation instead of statistics lines."""
    summary = Summary(0, 0, None, None, (0, 0))

    lines = format_summary(summary, SimulationConfig(elevators=2), "cost").splitlines()

    assert lines[2:] == [
        "Passengers served: 0",
        "Simulation length: 0 ticks (log rows: 1)",
        "No passengers: the request list is empty, so there are no wait or total "
        "times to report.",
    ]


def test_passenger_log_of_no_passengers_is_header_only(tmp_path: Path) -> None:
    """An empty run still produces a well-formed file."""
    path = tmp_path / "passengers.csv"

    write_passenger_log([], path)

    assert path.read_bytes() == (
        b"id,car,request_time,board_time,drop_time,wait_time,total_time\n"
    )


def test_writer_raises_os_error_for_missing_directory(tmp_path: Path) -> None:
    """The caller decides how to report an unwritable path."""
    with pytest.raises(OSError):
        write_positions_log([(1,)], tmp_path / "missing" / "positions.csv")
