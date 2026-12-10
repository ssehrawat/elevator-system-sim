"""Log files and the run summary text.

Writers use UTF-8 and LF line endings on every platform, so the same run
produces byte-identical files on Windows and Linux.

Exports: write_positions_log, write_passenger_log, format_summary.
"""

from __future__ import annotations

import csv
from collections.abc import Iterable, Sequence
from pathlib import Path

from elevator_sim.models import PassengerResult, SimulationConfig
from elevator_sim.stats import Summary, TimeStats

LINE_END = "\n"
PASSENGER_LOG_HEADER = (
    "id",
    "car",
    "request_time",
    "board_time",
    "drop_time",
    "wait_time",
    "total_time",
)
NO_PASSENGERS_LINE = (
    "No passengers: the request list is empty, so there are no wait or total "
    "times to report."
)


def write_positions_log(positions: Sequence[Sequence[int]], path: Path) -> None:
    """Write one row per tick: the tick, then each car's floor.

    Raises ValueError for an empty log, because the column count comes from
    the first row, and OSError when the file cannot be written.
    """
    if not positions:
        raise ValueError("a positions log needs at least one row")
    header = ["time", *(f"elevator_{car}" for car in range(len(positions[0])))]
    rows = ([tick, *floors] for tick, floors in enumerate(positions))
    _write_csv(path, header, rows)


def write_passenger_log(passengers: Sequence[PassengerResult], path: Path) -> None:
    """Write one row per passenger with car, event ticks, wait and total time.

    Raises OSError when the file cannot be written.
    """
    rows = (
        [
            passenger.passenger_id,
            passenger.car,
            passenger.request_time,
            passenger.board_time,
            passenger.drop_time,
            passenger.wait_time,
            passenger.total_time,
        ]
        for passenger in passengers
    )
    _write_csv(path, list(PASSENGER_LOG_HEADER), rows)


def format_summary(
    summary: Summary, config: SimulationConfig, scheduler_name: str
) -> str:
    """Return the summary lines that ``run`` prints, without a final newline."""
    lines = [
        f"Scheduler: {scheduler_name}",
        f"Building: elevators {config.elevators}, floors {config.floors}, "
        f"capacity {config.capacity}, stop ticks {config.stop_ticks}",
        f"Passengers served: {summary.passenger_count}",
        f"Simulation length: {summary.final_tick} ticks "
        f"(log rows: {summary.final_tick + 1})",
    ]
    if summary.wait is None or summary.total is None:
        lines.append(NO_PASSENGERS_LINE)
        return LINE_END.join(lines)
    served = ", ".join(
        f"elevator_{car}={count}" for car, count in enumerate(summary.served_per_car)
    )
    lines.extend(
        [
            _time_stats_line("Wait time", summary.wait),
            _time_stats_line("Total time", summary.total),
            f"Served per elevator: {served}",
        ]
    )
    return LINE_END.join(lines)


def _time_stats_line(label: str, time_stats: TimeStats) -> str:
    """Format one statistics line; averages and medians get two decimals."""
    return (
        f"{label}: min {time_stats.minimum}, max {time_stats.maximum}, "
        f"avg {time_stats.average:.2f}, median {time_stats.median:.2f}, "
        f"p95 {time_stats.p95}"
    )


def _write_csv(path: Path, header: list[str], rows: Iterable[Sequence[object]]) -> None:
    """Write a header and rows as UTF-8 CSV with LF line endings."""
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator=LINE_END)
        writer.writerow(header)
        writer.writerows(rows)
