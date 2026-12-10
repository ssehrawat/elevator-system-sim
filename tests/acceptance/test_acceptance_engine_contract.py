"""Acceptance tests for the ``run_simulation`` contract and the schedulers.

Covers acceptance criteria:

- 2 to 7: positions log shape, one-floor steps, capacity, correct boarding and
  alighting, riders never moving away from their destination, every request
  served once (on the worked-example inputs; the seeded sweep of criterion 9
  is in ``test_acceptance_invariant_sweep.py``).
- 8: each passenger's car is the number the scheduler returned.
- 11 (library half): equal inputs give equal results.
- 13: invalid requests raise ``ValueError`` starting with ``invalid requests:``.
- 14: ``SimulationConfig`` rejects out-of-range values.
- 15: out-of-range scheduler answers raise; schedulers only see copies.
- 16: ``assign(request, cars)`` is called once per request in release order
  with one car per elevator.
- 17: a later request leaves the earlier run untouched.
- 18: each scheduler's choice rule and the lowest-car tie-break.
- 19: with one elevator the three schedulers agree.

It also checks ``request_violation`` and ``make_scheduler`` as fixed in the
plan's Interfaces section.
"""

from __future__ import annotations

import inspect
from collections.abc import Sequence
from types import ModuleType
from typing import Any

import pytest
from acceptance_support import (
    WE1_ROWS,
    RecordingScheduler,
    RequestRow,
    assert_result_invariants,
    build_requests,
    outcome_table,
    positions_as_tuples,
)

SCHEDULER_NAMES = ("cost", "nearest", "round-robin")
SCHEDULER_CLASS_BY_NAME = {
    "cost": "CostBasedScheduler",
    "nearest": "NearestCarScheduler",
    "round-robin": "RoundRobinScheduler",
}
INVALID_REQUESTS_PATTERN = r"^invalid requests:"
VALIDATION_FLOORS = 5

# Inputs whose behaviour the plan fixes, reused for the invariant checks.
INVARIANT_CASES: dict[str, tuple[dict[str, int], tuple[RequestRow, ...]]] = {
    "WE-1": ({}, WE1_ROWS),
    "WE-5": (
        {"elevators": 1, "floors": 5, "capacity": 2},
        ((0, "a", 1, 5), (0, "b", 1, 3), (0, "c", 1, 4)),
    ),
    "WE-7": (
        {"elevators": 1, "floors": 10},
        ((0, "a", 1, 10), (2, "b", 5, 2), (2, "c", 5, 8)),
    ),
    "WE-9 far apart": (
        {"elevators": 1, "floors": 5},
        ((0, "a", 1, 3), (10, "b", 3, 1)),
    ),
    "WE-10 stop ticks 2": (
        {"elevators": 1, "floors": 5, "stop_ticks": 2},
        ((0, "a", 1, 3), (1, "b", 1, 2)),
    ),
    "mixed traffic": (
        {"elevators": 3, "floors": 12, "capacity": 2, "stop_ticks": 1},
        (
            (0, "m1", 1, 12),
            (0, "m2", 1, 7),
            (0, "m3", 1, 9),
            (3, "m4", 12, 1),
            (3, "m5", 6, 2),
            (4, "m6", 2, 11),
            (9, "m7", 8, 3),
            (9, "m8", 3, 8),
            (30, "m9", 5, 4),
        ),
    ),
}

# Unsorted input with equal times: release order is a, b, m, x, y.
UNSORTED_ROWS: tuple[RequestRow, ...] = (
    (5, "x", 1, 3),
    (0, "a", 2, 4),
    (0, "b", 3, 1),
    (5, "y", 4, 2),
    (2, "m", 1, 5),
)
UNSORTED_RELEASE_ORDER = ["a", "b", "m", "x", "y"]


def make_named_scheduler(schedulers: ModuleType, name: str) -> Any:
    """Instantiate the scheduler class the plan names for ``name``."""
    return getattr(schedulers, SCHEDULER_CLASS_BY_NAME[name])()


def run_rows(
    models: ModuleType,
    engine: ModuleType,
    rows: Sequence[RequestRow],
    config_values: dict[str, int],
    scheduler: Any,
) -> Any:
    """Build the requests and configuration, then run the simulation."""
    config = models.SimulationConfig(**config_values)
    return engine.run_simulation(build_requests(models, rows), config, scheduler)


# ---------------------------------------------------------------- criteria 2 to 8


@pytest.mark.parametrize("scheduler_name", SCHEDULER_NAMES)
@pytest.mark.parametrize("case_name", sorted(INVARIANT_CASES))
def test_invariants_hold_on_plan_inputs_for_every_scheduler(
    models: ModuleType,
    schedulers: ModuleType,
    engine: ModuleType,
    case_name: str,
    scheduler_name: str,
) -> None:
    """Criteria 2 to 7 hold on the worked-example inputs for all schedulers."""
    config_values, rows = INVARIANT_CASES[case_name]
    config = models.SimulationConfig(**config_values)
    requests = build_requests(models, rows)

    result = engine.run_simulation(
        requests, config, make_named_scheduler(schedulers, scheduler_name)
    )

    assert_result_invariants(requests, config, result, f"{case_name}/{scheduler_name}")


def test_positions_have_no_gap_when_request_times_skip_ahead(
    models: ModuleType, engine: ModuleType
) -> None:
    """Criterion 2: one row per tick even across a long quiet period."""
    rows = ((0, "early", 1, 2), (40, "late", 2, 1))

    result = run_rows(models, engine, rows, {"elevators": 1, "floors": 3}, None)

    assert len(result.positions) == result.final_tick + 1
    assert result.final_tick >= 40


@pytest.mark.parametrize("scheduler_name", SCHEDULER_NAMES)
def test_passenger_car_is_the_number_the_scheduler_returned(
    models: ModuleType,
    schedulers: ModuleType,
    engine: ModuleType,
    scheduler_name: str,
) -> None:
    """Criterion 8: each passenger rides the car the scheduler chose."""
    config_values, rows = INVARIANT_CASES["mixed traffic"]
    recorder = RecordingScheduler(make_named_scheduler(schedulers, scheduler_name))

    result = run_rows(models, engine, rows, config_values, recorder)

    chosen = {call.passenger_id: call.chosen_car for call in recorder.calls}
    observed = {
        passenger.passenger_id: passenger.car for passenger in result.passengers
    }
    assert observed == chosen


# ---------------------------------------------------------------- criterion 11


@pytest.mark.parametrize("scheduler_name", SCHEDULER_NAMES)
def test_equal_inputs_give_equal_results(
    models: ModuleType,
    schedulers: ModuleType,
    engine: ModuleType,
    scheduler_name: str,
) -> None:
    """Criterion 11: two runs with equal inputs return equal results."""
    config_values, rows = INVARIANT_CASES["mixed traffic"]

    first = run_rows(
        models,
        engine,
        rows,
        config_values,
        make_named_scheduler(schedulers, scheduler_name),
    )
    second = run_rows(
        models,
        engine,
        rows,
        config_values,
        make_named_scheduler(schedulers, scheduler_name),
    )

    assert first == second


def test_default_scheduler_is_cost_based(
    models: ModuleType, schedulers: ModuleType, engine: ModuleType
) -> None:
    """Interfaces: scheduler=None selects a new CostBasedScheduler."""
    config_values, rows = INVARIANT_CASES["mixed traffic"]

    implicit = run_rows(models, engine, rows, config_values, None)
    explicit = run_rows(
        models, engine, rows, config_values, schedulers.CostBasedScheduler()
    )

    assert implicit == explicit


# ---------------------------------------------------------------- criterion 13


INVALID_REQUEST_CASES: dict[str, tuple[RequestRow, str]] = {
    "equal source and dest": (
        (0, "same", 3, 3),
        "same: source and dest are the same floor: 3",
    ),
    "source below floor 1": ((0, "low", 0, 4), "low: source floor 0 is outside 1..5"),
    "dest above top floor": ((0, "high", 2, 6), "high: dest floor 6 is outside 1..5"),
    "negative time": ((-1, "early", 1, 2), "early: time is negative: -1"),
    "empty id": ((0, "", 1, 2), ": passenger id is empty"),
}


@pytest.mark.parametrize("case_name", sorted(INVALID_REQUEST_CASES))
def test_run_simulation_rejects_invalid_request(
    models: ModuleType, engine: ModuleType, case_name: str
) -> None:
    """Criterion 13: each invalid request kind raises with its reason."""
    bad_row, expected_fragment = INVALID_REQUEST_CASES[case_name]
    rows = ((0, "fine", 1, 2), bad_row)

    with pytest.raises(ValueError, match=INVALID_REQUESTS_PATTERN) as raised:
        run_rows(models, engine, rows, {"floors": VALIDATION_FLOORS}, None)

    message = str(raised.value)
    assert expected_fragment in message


def test_run_simulation_rejects_duplicate_passenger_id(
    models: ModuleType, engine: ModuleType
) -> None:
    """Criterion 13: a repeated id is named as a duplicate passenger id."""
    rows = ((0, "dup", 1, 2), (1, "dup", 2, 3))

    with pytest.raises(ValueError, match=INVALID_REQUESTS_PATTERN) as raised:
        run_rows(models, engine, rows, {"floors": VALIDATION_FLOORS}, None)

    message = str(raised.value)
    assert "dup: duplicate passenger id" in message


def test_run_simulation_names_every_offending_passenger(
    models: ModuleType, engine: ModuleType
) -> None:
    """Criterion 13: one error names every bad request, not just the first."""
    rows = (
        *(row for row, _ in INVALID_REQUEST_CASES.values()),
        (0, "dup", 1, 2),
        (1, "dup", 2, 3),
    )

    with pytest.raises(ValueError, match=INVALID_REQUESTS_PATTERN) as raised:
        run_rows(models, engine, rows, {"floors": VALIDATION_FLOORS}, None)

    message = str(raised.value)
    for _, expected_fragment in INVALID_REQUEST_CASES.values():
        assert expected_fragment in message
    assert "dup: duplicate passenger id" in message


REQUEST_VIOLATION_CASES: dict[str, tuple[RequestRow, str | None]] = {
    "valid": ((0, "ok", 1, 5), None),
    "empty id": ((0, "", 1, 2), "passenger id is empty"),
    "negative time": ((-1, "p", 1, 2), "time is negative: -1"),
    "source outside": ((0, "p", 6, 2), "source floor 6 is outside 1..5"),
    "dest outside": ((0, "p", 2, 0), "dest floor 0 is outside 1..5"),
    "same floor": ((0, "p", 4, 4), "source and dest are the same floor: 4"),
    "id checked before time": ((-1, "", 0, 0), "passenger id is empty"),
    "time checked before floors": ((-2, "p", 0, 9), "time is negative: -2"),
    "source checked before dest": ((0, "p", 0, 9), "source floor 0 is outside 1..5"),
    "floor range checked before equality": (
        (0, "p", 9, 9),
        "source floor 9 is outside 1..5",
    ),
    "dest range checked after source": ((0, "p", 3, 7), "dest floor 7 is outside 1..5"),
}


@pytest.mark.parametrize("case_name", sorted(REQUEST_VIOLATION_CASES))
def test_request_violation_returns_first_broken_rule(
    models: ModuleType, case_name: str
) -> None:
    """Interfaces: request_violation returns the first failing reason or None."""
    row, expected_reason = REQUEST_VIOLATION_CASES[case_name]
    (request,) = build_requests(models, (row,))

    assert models.request_violation(request, VALIDATION_FLOORS) == expected_reason


# ---------------------------------------------------------------- criterion 14


@pytest.mark.parametrize(
    "invalid_setting",
    [{"elevators": 0}, {"floors": 1}, {"capacity": 0}, {"stop_ticks": -1}],
    ids=["elevators=0", "floors=1", "capacity=0", "stop_ticks=-1"],
)
def test_simulation_config_rejects_out_of_range_value(
    models: ModuleType, invalid_setting: dict[str, int]
) -> None:
    """Criterion 14: SimulationConfig raises ValueError for each bad value."""
    with pytest.raises(ValueError):
        models.SimulationConfig(**invalid_setting)


def test_simulation_config_accepts_smallest_valid_building(models: ModuleType) -> None:
    """Interfaces: 1 elevator, 2 floors, capacity 1, stop ticks 0 is valid."""
    config = models.SimulationConfig(elevators=1, floors=2, capacity=1, stop_ticks=0)

    assert (config.elevators, config.floors, config.capacity, config.stop_ticks) == (
        1,
        2,
        1,
        0,
    )


# ---------------------------------------------------------------- criterion 15


class FixedCarScheduler:
    """Scheduler that always returns one fixed car number."""

    def __init__(self, car_number: int) -> None:
        """Remember the car number to return."""
        self.car_number = car_number

    def assign(self, request: Any, cars: Sequence[Any]) -> int:
        """Return the fixed car number regardless of the request."""
        return self.car_number


class MutatingScheduler:
    """Scheduler that tampers with every car it is given, then returns 0."""

    def assign(self, request: Any, cars: Sequence[Any]) -> int:
        """Assign, serve and move every received car before answering 0."""
        for car in cars:
            car.assign(request)
            car.serve_floor()
            car.move()
        return 0


@pytest.mark.parametrize("returned_car", [-1, 4], ids=["below 0", "equal to elevators"])
def test_out_of_range_scheduler_answer_raises_value_error(
    models: ModuleType, engine: ModuleType, returned_car: int
) -> None:
    """Criterion 15: a car number outside 0..elevators-1 raises ValueError."""
    with pytest.raises(ValueError):
        run_rows(models, engine, WE1_ROWS, {}, FixedCarScheduler(returned_car))


def test_scheduler_mutating_its_cars_cannot_change_the_run(
    models: ModuleType, engine: ModuleType
) -> None:
    """Criterion 15: mutating the received cars has no effect on the result."""
    config_values, rows = INVARIANT_CASES["mixed traffic"]

    honest = run_rows(models, engine, rows, config_values, FixedCarScheduler(0))
    tampering = run_rows(models, engine, rows, config_values, MutatingScheduler())

    assert tampering == honest


# ---------------------------------------------------------------- criterion 16


@pytest.mark.parametrize("scheduler_name", SCHEDULER_NAMES)
def test_scheduler_assign_takes_exactly_request_and_cars(
    schedulers: ModuleType, scheduler_name: str
) -> None:
    """Criterion 16: assign's parameters are exactly (request, cars)."""
    scheduler = make_named_scheduler(schedulers, scheduler_name)

    parameter_names = list(inspect.signature(scheduler.assign).parameters)

    assert parameter_names == ["request", "cars"]


@pytest.fixture
def unsorted_recorded_run(
    models: ModuleType, schedulers: ModuleType, engine: ModuleType
) -> tuple[RecordingScheduler, Any]:
    """Run the unsorted input on 3 elevators through a recording scheduler."""
    recorder = RecordingScheduler(schedulers.RoundRobinScheduler())
    result = run_rows(
        models, engine, UNSORTED_ROWS, {"elevators": 3, "floors": 5}, recorder
    )
    return recorder, result


def test_assign_is_called_once_per_request_in_release_order(
    unsorted_recorded_run: tuple[RecordingScheduler, Any],
) -> None:
    """Criterion 16: one call per request, ascending time, ties in input order."""
    recorder, _ = unsorted_recorded_run

    observed = [call.passenger_id for call in recorder.calls]

    assert observed == UNSORTED_RELEASE_ORDER


def test_assign_receives_one_car_per_elevator_indexed_by_number(
    unsorted_recorded_run: tuple[RecordingScheduler, Any],
) -> None:
    """Criterion 16: each call receives cars 0, 1 and 2, in that order."""
    recorder, _ = unsorted_recorded_run

    for call in recorder.calls:
        assert call.car_indices == (0, 1, 2)


def test_result_passengers_are_in_release_order(
    unsorted_recorded_run: tuple[RecordingScheduler, Any],
) -> None:
    """Interfaces: result.passengers is in release order, not input order."""
    _, result = unsorted_recorded_run

    observed = [passenger.passenger_id for passenger in result.passengers]

    assert observed == UNSORTED_RELEASE_ORDER


# ---------------------------------------------------------------- criterion 17


@pytest.mark.parametrize("ticks_after_final", [1, 10])
@pytest.mark.parametrize("scheduler_name", SCHEDULER_NAMES)
def test_later_request_leaves_the_earlier_run_unchanged(
    models: ModuleType,
    schedulers: ModuleType,
    engine: ModuleType,
    scheduler_name: str,
    ticks_after_final: int,
) -> None:
    """Criterion 17: a request after the final tick leaves earlier rows alone."""
    original = run_rows(
        models, engine, WE1_ROWS, {}, make_named_scheduler(schedulers, scheduler_name)
    )
    late_time = original.final_tick + ticks_after_final
    extended_rows = (*WE1_ROWS, (late_time, "late", 5, 2))

    extended = run_rows(
        models,
        engine,
        extended_rows,
        {},
        make_named_scheduler(schedulers, scheduler_name),
    )

    original_positions = positions_as_tuples(original)
    extended_positions = positions_as_tuples(extended)
    last_row = original_positions[-1]
    assert extended_positions[: len(original_positions)] == original_positions
    for tick in range(original.final_tick, late_time + 1):
        assert extended_positions[tick] == last_row, f"t={tick}"
    assert list(extended.passengers)[: len(original.passengers)] == list(
        original.passengers
    )


# ---------------------------------------------------------------- criterion 18


def test_round_robin_gives_kth_request_to_car_k_mod_elevators(
    models: ModuleType, schedulers: ModuleType, engine: ModuleType
) -> None:
    """Criterion 18: the k-th released request goes to car k mod elevators."""
    rows = (
        (4, "r4", 2, 6),
        (0, "r0", 1, 3),
        (1, "r1", 5, 2),
        (2, "r2", 3, 4),
        (3, "r3", 6, 1),
        (5, "r5", 1, 6),
        (6, "r6", 4, 2),
    )

    result = run_rows(
        models,
        engine,
        rows,
        {"elevators": 3, "floors": 6},
        schedulers.RoundRobinScheduler(),
    )

    observed = [
        (passenger.passenger_id, passenger.car) for passenger in result.passengers
    ]
    expected = [(f"r{index}", index % 3) for index in range(len(rows))]
    assert observed == expected


def make_cars(car_module: ModuleType, floors: Sequence[int]) -> tuple[Any, ...]:
    """Build idle cars with capacity 10 and no stop cost at the given floors."""
    return tuple(
        car_module.Car(index, 10, 0, floor=floor) for index, floor in enumerate(floors)
    )


def test_nearest_car_picks_smallest_floor_distance(
    models: ModuleType, schedulers: ModuleType, car_module: ModuleType
) -> None:
    """Criterion 18: nearest car picks the car closest to the source floor."""
    (request,) = build_requests(models, ((0, "x", 10, 2),))
    cars = make_cars(car_module, (1, 12, 20))

    chosen = schedulers.NearestCarScheduler().assign(request, cars)

    assert chosen == 1


def test_nearest_car_tie_goes_to_lowest_car_number(
    models: ModuleType, schedulers: ModuleType, car_module: ModuleType
) -> None:
    """Criterion 18: equal distances go to the lowest car number."""
    (request,) = build_requests(models, ((0, "x", 10, 2),))
    cars = make_cars(car_module, (3, 12, 8))

    chosen = schedulers.NearestCarScheduler().assign(request, cars)

    assert chosen == 1


def test_cost_based_picks_idle_car_waiting_at_the_source(
    models: ModuleType, schedulers: ModuleType, car_module: ModuleType
) -> None:
    """Criterion 18: the car already at the source floor has the lowest cost."""
    (request,) = build_requests(models, ((0, "x", 1, 5),))
    cars = make_cars(car_module, (40, 1))

    chosen = schedulers.CostBasedScheduler().assign(request, cars)

    assert chosen == 1


def test_cost_based_tie_goes_to_lowest_car_number(
    models: ModuleType, schedulers: ModuleType, car_module: ModuleType
) -> None:
    """Criterion 18: identical idle cars tie, and the lowest number wins."""
    (request,) = build_requests(models, ((0, "x", 1, 51),))
    cars = make_cars(car_module, (1, 1, 1, 1))

    chosen = schedulers.CostBasedScheduler().assign(request, cars)

    assert chosen == 0


@pytest.mark.parametrize(
    ("name", "class_name"), sorted(SCHEDULER_CLASS_BY_NAME.items())
)
def test_make_scheduler_returns_the_named_scheduler(
    schedulers: ModuleType, name: str, class_name: str
) -> None:
    """Interfaces: make_scheduler maps each plan name to its class."""
    assert isinstance(schedulers.make_scheduler(name), getattr(schedulers, class_name))


def test_make_scheduler_rejects_unknown_name(schedulers: ModuleType) -> None:
    """Interfaces: an unknown scheduler name raises ValueError."""
    with pytest.raises(ValueError):
        schedulers.make_scheduler("fastest")


# ---------------------------------------------------------------- criterion 19


@pytest.mark.parametrize("case_name", ["WE-5", "WE-7", "WE-10 stop ticks 2"])
def test_one_elevator_makes_all_schedulers_agree(
    models: ModuleType, schedulers: ModuleType, engine: ModuleType, case_name: str
) -> None:
    """Criterion 19: with one elevator every scheduler gives the same result."""
    config_values, rows = INVARIANT_CASES[case_name]

    results = [
        run_rows(
            models, engine, rows, config_values, make_named_scheduler(schedulers, name)
        )
        for name in SCHEDULER_NAMES
    ]

    assert outcome_table(results[1]) == outcome_table(results[0])
    assert outcome_table(results[2]) == outcome_table(results[0])
    assert results[1] == results[0]
    assert results[2] == results[0]
