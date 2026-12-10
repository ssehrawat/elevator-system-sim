"""Unit tests for elevator_sim.workloads and elevator_sim.compare."""

from __future__ import annotations

import random

import pytest

from elevator_sim.compare import ComparisonRow, format_comparison, run_comparison
from elevator_sim.engine import run_simulation
from elevator_sim.models import Request, SimulationConfig
from elevator_sim.schedulers import make_scheduler
from elevator_sim.stats import TimeStats, summarize
from elevator_sim.workloads import WORKLOAD_NAMES, generate_workload

SMALL = {"passengers": 30, "window": 50, "seed": 11}


def reference_workload(
    name: str, passengers: int, floors: int, window: int, seed: int
) -> list[Request]:
    """Re-implement the documented draw order, independently of the package."""
    rng = random.Random(seed)
    drawn = []
    for index in range(passengers):
        time = rng.randrange(window)
        peak = name != "inter-floor" and rng.random() < 0.9
        if peak and name == "up-peak":
            source, dest = 1, rng.randint(2, floors)
        elif peak:
            source, dest = rng.randint(2, floors), 1
        else:
            source = rng.randint(1, floors)
            dest = rng.randint(1, floors - 1)
            dest = dest + 1 if dest >= source else dest
        drawn.append(Request(time, f"p{index}", source, dest))
    drawn.sort(key=lambda request: request.time)
    return drawn


@pytest.mark.parametrize("name", WORKLOAD_NAMES)
@pytest.mark.parametrize(("floors", "seed"), [(51, 42), (3, 1), (2, 7)])
def test_workload_follows_the_documented_draw_order(
    name: str, floors: int, seed: int
) -> None:
    """Every request equals the one the stated algorithm produces."""
    expected = reference_workload(name, 120, floors, 200, seed)

    actual = generate_workload(
        name, passengers=120, floors=floors, window=200, seed=seed
    )

    assert actual == expected


def test_zero_passengers_gives_empty_workload() -> None:
    """A workload may be empty; the comparison is what requires passengers."""
    assert generate_workload("up-peak", passengers=0, floors=5, window=1, seed=1) == []


RANGE_MESSAGE = "need passengers >= 0, floors >= 2 and window >= 1; got {}, {} and {}"


# WHY distinct values per case: they prove the message reports each argument
# in its own slot, which equal values such as 1, 1 and 1 cannot show.
@pytest.mark.parametrize(
    ("name", "settings", "message"),
    [
        (
            "lunch",
            {"passengers": 1, "floors": 5, "window": 1},
            "unknown workload 'lunch'; choose one of up-peak, down-peak, inter-floor",
        ),
        (
            "up-peak",
            {"passengers": -1, "floors": 5, "window": 3},
            RANGE_MESSAGE.format(-1, 5, 3),
        ),
        (
            "down-peak",
            {"passengers": 4, "floors": 1, "window": 2},
            RANGE_MESSAGE.format(4, 1, 2),
        ),
        (
            "inter-floor",
            {"passengers": 1, "floors": 5, "window": 0},
            RANGE_MESSAGE.format(1, 5, 0),
        ),
    ],
)
def test_workload_rejects_bad_arguments(
    name: str, settings: dict[str, int], message: str
) -> None:
    """Unknown names and impossible sizes raise ValueError with a fixed message."""
    with pytest.raises(ValueError) as raised:
        generate_workload(name, seed=1, **settings)

    assert str(raised.value) == message


def test_each_row_matches_a_direct_run() -> None:
    """A row's statistics equal summarising the same run done by hand."""
    config = SimulationConfig(elevators=2, floors=10, capacity=4)
    rows = run_comparison(config, **SMALL)

    assert [(row.workload, row.stop_ticks, row.scheduler) for row in rows] == [
        (workload, stop_ticks, scheduler)
        for workload in ("up-peak", "down-peak", "inter-floor")
        for stop_ticks in (0, 1)
        for scheduler in ("cost", "nearest", "round-robin")
    ]
    for row in rows:
        requests = generate_workload(
            row.workload,
            passengers=SMALL["passengers"],
            floors=10,
            window=SMALL["window"],
            seed=SMALL["seed"],
        )
        run_config = SimulationConfig(2, 10, 4, row.stop_ticks)
        result = run_simulation(requests, run_config, make_scheduler(row.scheduler))
        summary = summarize(result)
        assert (row.wait, row.total) == (summary.wait, summary.total)


def test_one_elevator_gives_identical_rows_within_each_group() -> None:
    """With one car the three schedulers cannot differ."""
    rows = run_comparison(SimulationConfig(elevators=1, floors=12), **SMALL)

    for group_start in range(0, len(rows), 3):
        group = rows[group_start : group_start + 3]
        assert {(row.wait, row.total) for row in group} == {
            (group[0].wait, group[0].total)
        }


@pytest.mark.parametrize(("passengers", "window"), [(0, 10), (10, 0)])
def test_comparison_requires_passengers_and_window(
    passengers: int, window: int
) -> None:
    """Statistics need at least one passenger and times need a window."""
    with pytest.raises(ValueError, match="at least 1"):
        run_comparison(SimulationConfig(), passengers=passengers, window=window, seed=1)


def test_format_comparison_aligns_columns() -> None:
    """Every line has the same length and numbers are right-aligned."""
    stats = TimeStats(minimum=0, maximum=120, average=7.5, median=3.0, p95=99)
    rows = [
        ComparisonRow("up-peak", 0, "cost", stats, stats),
        ComparisonRow("inter-floor", 1, "round-robin", stats, stats),
    ]

    lines = format_comparison(rows).splitlines()

    assert len({len(line) for line in lines}) == 1
    assert lines[1] == (
        "| ----------- | ---------- | ----------- | -------: | -------: "
        "| -------: | --------: | --------: | --------: |"
    )
    assert lines[3] == (
        "| inter-floor | 1          | round-robin |     7.50 |       99 "
        "|      120 |      7.50 |        99 |       120 |"
    )
