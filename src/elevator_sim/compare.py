"""Seeded comparison of the three schedulers under three traffic patterns.

Design: 3 workloads x stop ticks 0 and 1 x 3 schedulers = 18 runs. One
request list per workload is reused for its six runs, so the schedulers face
identical traffic, and each run gets a fresh scheduler.

Exports: ComparisonRow, run_comparison, format_comparison, COMPARED_STOP_TICKS,
MIN_PASSENGERS, and MIN_WINDOW (re-exported from workloads).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from elevator_sim.engine import run_simulation
from elevator_sim.models import SimulationConfig
from elevator_sim.schedulers import SCHEDULER_NAMES, make_scheduler
from elevator_sim.stats import TimeStats, compute_time_stats
from elevator_sim.workloads import MIN_WINDOW, WORKLOAD_NAMES, generate_workload

# WHY __all__: it marks MIN_WINDOW as re-exported, so the CLI can take both
# comparison minimums from here under mypy's strict no-implicit-reexport rule.
__all__ = [
    "COMPARED_STOP_TICKS",
    "MIN_PASSENGERS",
    "MIN_WINDOW",
    "ComparisonRow",
    "format_comparison",
    "run_comparison",
]

COMPARED_STOP_TICKS = (0, 1)
# WHY 1: statistics need at least one passenger; the generator alone accepts 0.
MIN_PASSENGERS = 1
TEXT_COLUMNS = ("workload", "stop_ticks", "scheduler")
NUMBER_COLUMNS = (
    "wait_avg",
    "wait_p95",
    "wait_max",
    "total_avg",
    "total_p95",
    "total_max",
)


@dataclass(frozen=True)
class ComparisonRow:
    """Wait and total time statistics of one scheduler on one workload."""

    workload: str
    stop_ticks: int
    scheduler: str
    wait: TimeStats
    total: TimeStats


def run_comparison(
    config: SimulationConfig, *, passengers: int, window: int, seed: int
) -> list[ComparisonRow]:
    """Run all 18 combinations in the ``config`` building; return them in order.

    Rows are ordered by workload, then stop ticks, then scheduler. The
    ``stop_ticks`` of ``config`` is ignored, because the comparison sets it.
    Raises ValueError when ``passengers`` or ``window`` is below its minimum.
    """
    for name, value, minimum in (
        ("passengers", passengers, MIN_PASSENGERS),
        ("window", window, MIN_WINDOW),
    ):
        if value < minimum:
            raise ValueError(f"{name} must be at least {minimum}, got {value}")
    rows: list[ComparisonRow] = []
    for workload in WORKLOAD_NAMES:
        requests = generate_workload(
            workload,
            passengers=passengers,
            floors=config.floors,
            window=window,
            seed=seed,
        )
        for stop_ticks in COMPARED_STOP_TICKS:
            run_config = replace(config, stop_ticks=stop_ticks)
            for scheduler in SCHEDULER_NAMES:
                simulation = run_simulation(
                    requests, run_config, make_scheduler(scheduler)
                )
                rows.append(
                    ComparisonRow(
                        workload=workload,
                        stop_ticks=stop_ticks,
                        scheduler=scheduler,
                        wait=compute_time_stats(
                            [p.wait_time for p in simulation.passengers]
                        ),
                        total=compute_time_stats(
                            [p.total_time for p in simulation.passengers]
                        ),
                    )
                )
    return rows


def format_comparison(rows: Sequence[ComparisonRow]) -> str:
    """Return the rows as an aligned Markdown pipe table, without a final newline.

    Text columns are left-aligned and number columns right-aligned, so the
    same text reads well in a terminal and renders as a table in Markdown.
    """
    header = [*TEXT_COLUMNS, *NUMBER_COLUMNS]
    body = [_row_cells(row) for row in rows]
    widths = [
        max(len(line[column]) for line in [header, *body])
        for column in range(len(header))
    ]
    right_aligned = [column >= len(TEXT_COLUMNS) for column in range(len(header))]
    separator = [
        "-" * (width - 1) + ":" if right else "-" * width
        for width, right in zip(widths, right_aligned, strict=True)
    ]
    lines = [header, separator, *body]
    return "\n".join(_table_line(cells, widths, right_aligned) for cells in lines)


def _row_cells(row: ComparisonRow) -> list[str]:
    """Format one row's cells; averages get two decimals."""
    return [
        row.workload,
        str(row.stop_ticks),
        row.scheduler,
        f"{row.wait.average:.2f}",
        str(row.wait.p95),
        str(row.wait.maximum),
        f"{row.total.average:.2f}",
        str(row.total.p95),
        str(row.total.maximum),
    ]


def _table_line(
    cells: Sequence[str], widths: Sequence[int], right_aligned: Sequence[bool]
) -> str:
    """Pad each cell to its column width and join them with pipes."""
    padded = [
        cell.rjust(width) if right else cell.ljust(width)
        for cell, width, right in zip(cells, widths, right_aligned, strict=True)
    ]
    return "| " + " | ".join(padded) + " |"
