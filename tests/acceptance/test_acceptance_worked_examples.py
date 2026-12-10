"""Acceptance tests for the plan's simulation worked examples (WE-1 to WE-13).

Covers acceptance criteria 1 (WE-1 through ``run_simulation`` with defaults),
10 (WE-2 to WE-13 reproduce their cars, board and drop times, summaries and
positions exactly) and 12 (the tick limit at ``max_ticks`` 49 and 50 on WE-1,
and the default limit on the lone WE-11 request).

Every expected value is copied verbatim from the ``## Worked Examples`` section
of ``docs/plans/PLAN-001-elevator-system-simulation.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import ModuleType
from typing import Any

import pytest
from acceptance_support import (
    WE1_FINAL_TICK,
    WE1_ROWS,
    Outcome,
    RequestRow,
    build_requests,
    outcome_table,
    positions_as_tuples,
)

SCHEDULER_CLASS_BY_NAME = {
    "cost": "CostBasedScheduler",
    "nearest": "NearestCarScheduler",
    "round-robin": "RoundRobinScheduler",
}

AVERAGE_DECIMALS = 2


def make_named_scheduler(schedulers: ModuleType, name: str) -> Any:
    """Instantiate the scheduler class the plan names for ``name``."""
    return getattr(schedulers, SCHEDULER_CLASS_BY_NAME[name])()


def simulate(
    models: ModuleType,
    schedulers: ModuleType,
    engine: ModuleType,
    rows: tuple[RequestRow, ...],
    config_values: dict[str, int],
    scheduler_name: str,
) -> Any:
    """Run one worked example through ``run_simulation``."""
    config = models.SimulationConfig(**config_values)
    scheduler = make_named_scheduler(schedulers, scheduler_name)
    return engine.run_simulation(build_requests(models, rows), config, scheduler)


@dataclass(frozen=True)
class StatsSummary:
    """Minimum, maximum and two-decimal average of one time measure."""

    minimum: int
    maximum: int
    average: float


def stats_summary(time_stats: Any) -> StatsSummary:
    """Reduce a ``TimeStats`` to the values the worked examples state."""
    return StatsSummary(
        time_stats.minimum,
        time_stats.maximum,
        round(time_stats.average, AVERAGE_DECIMALS),
    )


# ---------------------------------------------------------------- WE-1


WE1_OUTCOMES: list[Outcome] = [
    ("passenger1", 0, 0, 50),
    ("passenger2", 0, 0, 36),
    ("passenger3", 1, 29, 48),
]
WE1_WAIT_AND_TOTAL = {
    "passenger1": (0, 50),
    "passenger2": (0, 36),
    "passenger3": (19, 38),
}
WE1_POSITION_ROWS = {
    0: (1, 1, 1, 1),
    10: (11, 1, 1, 1),
    29: (30, 20, 1, 1),
    48: (49, 1, 1, 1),
    50: (51, 1, 1, 1),
}


@pytest.fixture
def we1_result(models: ModuleType, engine: ModuleType) -> Any:
    """Run WE-1 with the default configuration and no scheduler argument."""
    return engine.run_simulation(
        build_requests(models, WE1_ROWS), models.SimulationConfig()
    )


def test_we1_default_config_matches_confirmed_defaults(models: ModuleType) -> None:
    """The default building is 4 elevators, 51 floors, capacity 10, stop 0."""
    config = models.SimulationConfig()

    assert (config.elevators, config.floors, config.capacity, config.stop_ticks) == (
        4,
        51,
        10,
        0,
    )


def test_we1_cars_board_and_drop_times_match(we1_result: Any) -> None:
    """WE-1: each passenger's car, board tick and drop tick, in release order."""
    assert outcome_table(we1_result) == WE1_OUTCOMES


def test_we1_wait_and_total_times_match(we1_result: Any) -> None:
    """WE-1: each passenger's wait and total time."""
    observed = {
        passenger.passenger_id: (passenger.wait_time, passenger.total_time)
        for passenger in we1_result.passengers
    }

    assert observed == WE1_WAIT_AND_TOTAL


def test_we1_summary_values_match(stats: ModuleType, we1_result: Any) -> None:
    """WE-1: wait min 0 max 19 avg 6.33, total min 36 max 50 avg 41.33."""
    summary = stats.summarize(we1_result)

    assert stats_summary(summary.wait) == StatsSummary(0, 19, 6.33)
    assert stats_summary(summary.total) == StatsSummary(36, 50, 41.33)


def test_we1_listed_positions_rows_match(we1_result: Any) -> None:
    """WE-1: the positions rows at t=0, 10, 29, 48 and 50."""
    positions = positions_as_tuples(we1_result)

    observed = {tick: positions[tick] for tick in WE1_POSITION_ROWS}

    assert observed == WE1_POSITION_ROWS


def test_we1_last_positions_row_is_tick_50(we1_result: Any) -> None:
    """WE-1: t=50 is the last row, so there are 51 rows and final_tick is 50."""
    assert we1_result.final_tick == WE1_FINAL_TICK
    assert len(we1_result.positions) == WE1_FINAL_TICK + 1


# ---------------------------------------------------------------- WE-2 to WE-4


@dataclass(frozen=True)
class We1VariantExample:
    """A WE-1 input example under another setting (WE-2 to WE-4)."""

    example_id: str
    config_values: dict[str, int]
    scheduler_name: str
    outcomes: list[Outcome]
    wait: StatsSummary
    total: StatsSummary
    position_rows: dict[int, tuple[int, int, int, int]]
    final_tick: int


WE1_VARIANT_EXAMPLES = [
    We1VariantExample(
        example_id="WE-2 stop ticks 1",
        config_values={"stop_ticks": 1},
        scheduler_name="cost",
        outcomes=[
            ("passenger1", 0, 0, 51),
            ("passenger2", 1, 0, 37),
            ("passenger3", 2, 29, 49),
        ],
        wait=StatsSummary(0, 19, 6.33),
        total=StatsSummary(37, 51, 42.33),
        position_rows={
            1: (1, 1, 1, 1),
            2: (2, 2, 1, 1),
            10: (10, 10, 1, 1),
            29: (29, 29, 20, 1),
            30: (30, 30, 20, 1),
            31: (31, 31, 19, 1),
            38: (38, 37, 12, 1),
            49: (49, 37, 1, 1),
            51: (51, 37, 1, 1),
        },
        final_tick=51,
    ),
    We1VariantExample(
        example_id="WE-3 nearest car",
        config_values={},
        scheduler_name="nearest",
        outcomes=[
            ("passenger1", 0, 0, 50),
            ("passenger2", 0, 0, 36),
            ("passenger3", 0, 81, 100),
        ],
        wait=StatsSummary(0, 71, 23.67),
        total=StatsSummary(36, 90, 58.67),
        position_rows={
            10: (11, 1, 1, 1),
            50: (51, 1, 1, 1),
            81: (20, 1, 1, 1),
            100: (1, 1, 1, 1),
        },
        final_tick=100,
    ),
    We1VariantExample(
        example_id="WE-4 round robin",
        config_values={},
        scheduler_name="round-robin",
        outcomes=[
            ("passenger1", 0, 0, 50),
            ("passenger2", 1, 0, 36),
            ("passenger3", 2, 29, 48),
        ],
        wait=StatsSummary(0, 19, 6.33),
        total=StatsSummary(36, 50, 41.33),
        position_rows={
            10: (11, 11, 1, 1),
            29: (30, 30, 20, 1),
            37: (38, 37, 12, 1),
            48: (49, 37, 1, 1),
            50: (51, 37, 1, 1),
        },
        final_tick=50,
    ),
]


@pytest.fixture(params=WE1_VARIANT_EXAMPLES, ids=lambda example: example.example_id)
def we1_variant(request: pytest.FixtureRequest) -> We1VariantExample:
    """Provide each of WE-2, WE-3 and WE-4 in turn."""
    example: We1VariantExample = request.param
    return example


@pytest.fixture
def we1_variant_result(
    models: ModuleType,
    schedulers: ModuleType,
    engine: ModuleType,
    we1_variant: We1VariantExample,
) -> Any:
    """Run the WE-1 input under the variant's setting."""
    return simulate(
        models,
        schedulers,
        engine,
        WE1_ROWS,
        we1_variant.config_values,
        we1_variant.scheduler_name,
    )


def test_we1_variant_cars_board_and_drop_times_match(
    we1_variant: We1VariantExample, we1_variant_result: Any
) -> None:
    """WE-2 to WE-4: each passenger's car, board tick and drop tick."""
    assert outcome_table(we1_variant_result) == we1_variant.outcomes


def test_we1_variant_summary_values_match(
    stats: ModuleType, we1_variant: We1VariantExample, we1_variant_result: Any
) -> None:
    """WE-2 to WE-4: wait and total min, max and average."""
    summary = stats.summarize(we1_variant_result)

    assert stats_summary(summary.wait) == we1_variant.wait
    assert stats_summary(summary.total) == we1_variant.total


def test_we1_variant_listed_positions_rows_match(
    we1_variant: We1VariantExample, we1_variant_result: Any
) -> None:
    """WE-2 to WE-4: every positions row the example lists."""
    positions = positions_as_tuples(we1_variant_result)
    assert len(positions) > max(we1_variant.position_rows)

    observed = {tick: positions[tick] for tick in we1_variant.position_rows}

    assert observed == we1_variant.position_rows


def test_we1_variant_last_row_is_the_stated_one(
    we1_variant: We1VariantExample, we1_variant_result: Any
) -> None:
    """WE-2 to WE-4: the row the example marks as last is the final tick."""
    assert we1_variant_result.final_tick == we1_variant.final_tick
    assert len(we1_variant_result.positions) == we1_variant.final_tick + 1


# ---------------------------------------------------------------- WE-5 to WE-11


@dataclass(frozen=True)
class SmallBuildingExample:
    """A one-behaviour example in a small building (WE-5 to WE-11)."""

    example_id: str
    config_values: dict[str, int]
    rows: tuple[RequestRow, ...]
    outcomes: list[Outcome]
    positions: list[tuple[int, ...]]


def single_car_rows(*floors: int) -> list[tuple[int, ...]]:
    """Turn a one-elevator floor sequence into positions rows."""
    return [(floor,) for floor in floors]


SMALL_BUILDING_EXAMPLES = [
    SmallBuildingExample(
        example_id="WE-5 first-come-first-served boarding and overflow",
        config_values={"elevators": 1, "floors": 5, "capacity": 2},
        rows=((0, "a", 1, 5), (0, "b", 1, 3), (0, "c", 1, 4)),
        outcomes=[("a", 0, 0, 4), ("b", 0, 0, 2), ("c", 0, 8, 11)],
        positions=single_car_rows(1, 2, 3, 4, 5, 4, 3, 2, 1, 2, 3, 4),
    ),
    SmallBuildingExample(
        example_id="WE-6 cost-based scheduler sees capacity",
        config_values={"elevators": 2, "floors": 5, "capacity": 2},
        rows=((0, "a", 1, 5), (0, "b", 1, 3), (0, "c", 1, 4)),
        outcomes=[("a", 0, 0, 4), ("b", 0, 0, 2), ("c", 1, 0, 3)],
        positions=[(1, 1), (2, 2), (3, 3), (4, 4), (5, 4)],
    ),
    SmallBuildingExample(
        example_id="WE-7 boarding only in the direction of travel",
        config_values={"elevators": 1, "floors": 10},
        rows=((0, "a", 1, 10), (2, "b", 5, 2), (2, "c", 5, 8)),
        outcomes=[("a", 0, 0, 9), ("b", 0, 14, 17), ("c", 0, 4, 7)],
        positions=single_car_rows(
            1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 9, 8, 7, 6, 5, 4, 3, 2
        ),
    ),
    SmallBuildingExample(
        example_id="WE-8 idle car heads for its oldest request",
        config_values={"elevators": 1, "floors": 5},
        rows=((0, "a", 1, 3), (5, "b", 5, 4), (5, "c", 1, 2)),
        outcomes=[("a", 0, 0, 2), ("b", 0, 7, 8), ("c", 0, 11, 12)],
        positions=single_car_rows(1, 2, 3, 3, 3, 3, 4, 5, 4, 3, 2, 1, 2),
    ),
    SmallBuildingExample(
        example_id="WE-9 requests far apart, idle car stays, no gaps",
        config_values={"elevators": 1, "floors": 5},
        rows=((0, "a", 1, 3), (10, "b", 3, 1)),
        outcomes=[("a", 0, 0, 2), ("b", 0, 10, 12)],
        positions=single_car_rows(1, 2, 3, 3, 3, 3, 3, 3, 3, 3, 3, 2, 1),
    ),
    SmallBuildingExample(
        example_id="WE-10 stop costs ticks, boarding while stopped",
        config_values={"elevators": 1, "floors": 5, "stop_ticks": 2},
        rows=((0, "a", 1, 3), (1, "b", 1, 2)),
        outcomes=[("a", 0, 0, 7), ("b", 0, 1, 4)],
        positions=single_car_rows(1, 1, 1, 1, 2, 2, 2, 3),
    ),
    SmallBuildingExample(
        example_id="WE-11 two-floor building",
        config_values={"elevators": 1, "floors": 2},
        rows=((0, "a", 1, 2), (0, "b", 2, 1)),
        outcomes=[("a", 0, 0, 1), ("b", 0, 1, 2)],
        positions=single_car_rows(1, 2, 1),
    ),
    SmallBuildingExample(
        example_id="WE-11 lone downward request",
        config_values={"elevators": 1, "floors": 2},
        rows=((0, "b", 2, 1),),
        outcomes=[("b", 0, 1, 2)],
        positions=single_car_rows(1, 2, 1),
    ),
]


@pytest.fixture(params=SMALL_BUILDING_EXAMPLES, ids=lambda example: example.example_id)
def small_example(request: pytest.FixtureRequest) -> SmallBuildingExample:
    """Provide each of WE-5 to WE-11 in turn."""
    example: SmallBuildingExample = request.param
    return example


@pytest.fixture
def small_example_result(
    models: ModuleType,
    schedulers: ModuleType,
    engine: ModuleType,
    small_example: SmallBuildingExample,
) -> Any:
    """Run the small-building example with the cost-based scheduler."""
    return simulate(
        models,
        schedulers,
        engine,
        small_example.rows,
        small_example.config_values,
        "cost",
    )


def test_small_building_cars_board_and_drop_times_match(
    small_example: SmallBuildingExample, small_example_result: Any
) -> None:
    """WE-5 to WE-11: each passenger's car, board tick and drop tick."""
    assert outcome_table(small_example_result) == small_example.outcomes


def test_small_building_full_positions_log_matches(
    small_example: SmallBuildingExample, small_example_result: Any
) -> None:
    """WE-5 to WE-11: every positions row from t=0 to the final tick."""
    assert positions_as_tuples(small_example_result) == small_example.positions


def test_small_building_final_tick_is_last_positions_row(
    small_example: SmallBuildingExample, small_example_result: Any
) -> None:
    """WE-5 to WE-11: final_tick is the index of the last stated row."""
    assert small_example_result.final_tick == len(small_example.positions) - 1


def test_we7_waits_and_totals_follow_board_and_drop_times(
    models: ModuleType, schedulers: ModuleType, engine: ModuleType
) -> None:
    """WE-7: wait = board - request and total = drop - request per passenger."""
    result = simulate(
        models,
        schedulers,
        engine,
        ((0, "a", 1, 10), (2, "b", 5, 2), (2, "c", 5, 8)),
        {"elevators": 1, "floors": 10},
        "cost",
    )

    observed = {
        passenger.passenger_id: (passenger.wait_time, passenger.total_time)
        for passenger in result.passengers
    }

    assert observed == {"a": (0, 9), "b": (12, 15), "c": (2, 5)}


# ---------------------------------------------------------------- WE-12


@pytest.fixture
def empty_result(models: ModuleType, engine: ModuleType) -> Any:
    """Run the empty request list in the default building."""
    return engine.run_simulation([], models.SimulationConfig())


def test_we12_empty_request_list_has_no_passengers(empty_result: Any) -> None:
    """WE-12: an empty request list yields no passengers."""
    assert list(empty_result.passengers) == []


def test_we12_empty_request_list_logs_one_row(empty_result: Any) -> None:
    """WE-12: the positions log is the single row 1,1,1,1 at tick 0."""
    assert positions_as_tuples(empty_result) == [(1, 1, 1, 1)]
    assert empty_result.final_tick == 0


def test_we12_summary_of_empty_run_has_no_times(
    stats: ModuleType, empty_result: Any
) -> None:
    """WE-12: summarize gives wait None, total None and zero served per car."""
    summary = stats.summarize(empty_result)

    assert summary.wait is None
    assert summary.total is None
    assert tuple(summary.served_per_car) == (0, 0, 0, 0)
    assert summary.passenger_count == 0
    assert summary.final_tick == 0


# ---------------------------------------------------------------- WE-13


@pytest.fixture
def unsorted_we1_result(models: ModuleType, engine: ModuleType) -> Any:
    """Run the WE-1 rows given in the order passenger3, passenger1, passenger2."""
    passenger1, passenger2, passenger3 = WE1_ROWS
    rows = (passenger3, passenger1, passenger2)
    return engine.run_simulation(
        build_requests(models, rows), models.SimulationConfig()
    )


def test_we13_unsorted_input_lists_passengers_in_release_order(
    unsorted_we1_result: Any,
) -> None:
    """WE-13: result.passengers lists passenger1, passenger2, passenger3."""
    observed = [passenger.passenger_id for passenger in unsorted_we1_result.passengers]

    assert observed == ["passenger1", "passenger2", "passenger3"]


def test_we13_unsorted_input_gives_we1_passenger_values(
    unsorted_we1_result: Any,
) -> None:
    """WE-13: the per-passenger values equal those of WE-1."""
    assert outcome_table(unsorted_we1_result) == WE1_OUTCOMES


def test_we13_unsorted_input_gives_we1_positions(
    unsorted_we1_result: Any, we1_result: Any
) -> None:
    """WE-13: the positions log equals the WE-1 positions log."""
    assert positions_as_tuples(unsorted_we1_result) == positions_as_tuples(we1_result)


# ---------------------------------------------------------------- criterion 12


def test_we1_with_max_ticks_49_raises_simulation_stalled(
    models: ModuleType, engine: ModuleType, car_module: ModuleType
) -> None:
    """Criterion 12: WE-1 cannot finish by tick 49, so max_ticks=49 stalls."""
    requests = build_requests(models, WE1_ROWS)

    with pytest.raises(car_module.SimulationStalledError):
        engine.run_simulation(requests, models.SimulationConfig(), max_ticks=49)


def test_we1_with_max_ticks_50_completes_at_tick_50(
    models: ModuleType, engine: ModuleType
) -> None:
    """Criterion 12: max_ticks=50 lets WE-1 finish with t=50 the last row."""
    requests = build_requests(models, WE1_ROWS)

    result = engine.run_simulation(requests, models.SimulationConfig(), max_ticks=50)

    assert result.final_tick == WE1_FINAL_TICK


def test_simulation_stalled_error_is_a_runtime_error(car_module: ModuleType) -> None:
    """Interfaces: SimulationStalledError derives from RuntimeError."""
    assert issubclass(car_module.SimulationStalledError, RuntimeError)


def test_we11_default_tick_limit_is_2(car_module: ModuleType) -> None:
    """WE-11: one passenger, floor span 1, stop ticks 0 gives a bound of 2."""
    assert car_module.completion_tick_bound(1, 1, 0) == 2


def test_we11_lone_request_finishes_at_default_limit(
    models: ModuleType, engine: ModuleType
) -> None:
    """Criterion 12: the default limit lets the lone WE-11 request end at t=2."""
    requests = build_requests(models, ((0, "b", 2, 1),))
    config = models.SimulationConfig(elevators=1, floors=2)

    result = engine.run_simulation(requests, config)

    assert result.final_tick == 2
    assert outcome_table(result) == [("b", 0, 1, 2)]
