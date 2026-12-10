"""Wait and total time statistics for a finished run.

The p95 is the nearest-rank value: always a time some passenger actually
experienced, with no interpolation rule to argue about.

Exports: TimeStats, Summary, compute_time_stats, percentile, summarize.
"""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from dataclasses import dataclass

from elevator_sim.models import SimulationResult

TAIL_PERCENT = 95
FULL_PERCENT = 100


@dataclass(frozen=True)
class TimeStats:
    """Five statistics of one time measure, in ticks."""

    minimum: int
    maximum: int
    average: float
    median: float
    p95: int


@dataclass(frozen=True)
class Summary:
    """The headline numbers of one run.

    ``wait`` and ``total`` are None when there were no passengers, because
    an empty list has no minimum, average or percentile.
    """

    passenger_count: int
    final_tick: int
    wait: TimeStats | None
    total: TimeStats | None
    served_per_car: tuple[int, ...]


def percentile(values: Sequence[int], percent: int) -> int:
    """Return the nearest-rank ``percent`` percentile of ``values``.

    That is ``sorted(values)[ceil(percent * n / 100) - 1]``, computed in
    integers. Raises ValueError for an empty list or a percent outside 1..100.
    """
    if not values:
        raise ValueError("percentile of an empty list is undefined")
    if not 0 < percent <= FULL_PERCENT:
        raise ValueError(f"percent must be in 1..{FULL_PERCENT}, got {percent}")
    rank = -(-percent * len(values) // FULL_PERCENT)
    return sorted(values)[rank - 1]


def compute_time_stats(values: Sequence[int]) -> TimeStats:
    """Return minimum, maximum, mean, median and p95 of ``values``.

    Raises ValueError for an empty list.
    """
    if not values:
        raise ValueError("statistics of an empty list are undefined")
    return TimeStats(
        minimum=min(values),
        maximum=max(values),
        average=statistics.fmean(values),
        median=float(statistics.median(values)),
        p95=percentile(values, TAIL_PERCENT),
    )


def summarize(result: SimulationResult) -> Summary:
    """Reduce a run to passenger count, length, time statistics and car load."""
    car_count = len(result.positions[0])
    served_per_car = [0] * car_count
    for passenger in result.passengers:
        served_per_car[passenger.car] += 1
    has_passengers = bool(result.passengers)
    waits = [passenger.wait_time for passenger in result.passengers]
    totals = [passenger.total_time for passenger in result.passengers]
    return Summary(
        passenger_count=len(result.passengers),
        final_tick=result.final_tick,
        wait=compute_time_stats(waits) if has_passengers else None,
        total=compute_time_stats(totals) if has_passengers else None,
        served_per_car=tuple(served_per_car),
    )
