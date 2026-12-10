"""Unit tests for elevator_sim.models: value types, validation and reasons."""

from __future__ import annotations

import dataclasses

import pytest

from elevator_sim.models import (
    Direction,
    PassengerResult,
    Request,
    SimulationConfig,
    SimulationResult,
    request_violation,
)

FLOORS = 10


def test_direction_values_are_floor_changes_per_tick() -> None:
    """UP adds a floor, DOWN removes one, IDLE stays."""
    assert [member.value for member in Direction] == [1, -1, 0]


@pytest.mark.parametrize(
    ("source", "dest", "expected"),
    [(1, 2, Direction.UP), (9, 10, Direction.UP), (2, 1, Direction.DOWN)],
)
def test_request_direction_follows_dest(
    source: int, dest: int, expected: Direction
) -> None:
    """A request travels up exactly when its destination is higher."""
    assert Request(0, "p", source, dest).direction is expected


def test_models_are_frozen() -> None:
    """Requests, configuration and results cannot be changed after creation."""
    frozen_values = [
        Request(0, "p", 1, 2),
        SimulationConfig(),
        PassengerResult("p", 0, 3, 5, 9),
        SimulationResult(((1,),), ()),
    ]
    for value in frozen_values:
        field_name = dataclasses.fields(value)[0].name
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(value, field_name, None)


def test_passenger_result_derives_its_times() -> None:
    """Wait, travel and total time come from the three event ticks."""
    passenger = PassengerResult("p", 0, request_time=3, board_time=5, drop_time=9)

    assert (passenger.wait_time, passenger.travel_time, passenger.total_time) == (
        2,
        4,
        6,
    )


def test_final_tick_is_index_of_last_row() -> None:
    """A result with three rows ends at tick 2."""
    assert SimulationResult(((1,), (2,), (3,)), ()).final_tick == 2


@pytest.mark.parametrize(
    ("setting", "message"),
    [
        ({"elevators": 0}, "elevators must be at least 1, got 0"),
        ({"floors": 1}, "floors must be at least 2, got 1"),
        ({"capacity": -3}, "capacity must be at least 1, got -3"),
        ({"stop_ticks": -1}, "stop_ticks must be at least 0, got -1"),
    ],
)
def test_config_error_names_the_setting(setting: dict[str, int], message: str) -> None:
    """The error says which value is wrong and what the limit is."""
    with pytest.raises(ValueError, match=message):
        SimulationConfig(**setting)


def test_config_accepts_each_minimum() -> None:
    """The smallest legal value of every setting is accepted."""
    config = SimulationConfig(elevators=1, floors=2, capacity=1, stop_ticks=0)

    assert dataclasses.astuple(config) == (1, 2, 1, 0)


def test_config_has_no_upper_limit() -> None:
    """Large buildings are allowed; the requirements give no maximum."""
    config = SimulationConfig(elevators=40, floors=500, capacity=100, stop_ticks=9)

    assert config.floors == 500


@pytest.mark.parametrize(
    ("request_", "expected"),
    [
        (Request(0, "ok", 1, FLOORS), None),
        (Request(0, "", 1, 2), "passenger id is empty"),
        (Request(0, "   ", 1, 2), "passenger id is empty"),
        (Request(-5, "p", 1, 2), "time is negative: -5"),
        (Request(0, "p", FLOORS + 1, 2), "source floor 11 is outside 1..10"),
        (Request(0, "p", 2, -1), "dest floor -1 is outside 1..10"),
        (Request(0, "p", 7, 7), "source and dest are the same floor: 7"),
        (Request(0.5, "p", 1, 2), "time is not an integer: 0.5"),  # type: ignore[arg-type]
        (Request(0, "p", True, 2), "source is not an integer: True"),
        (Request(0, "p", 1, "2"), "dest is not an integer: '2'"),  # type: ignore[arg-type]
    ],
)
def test_request_violation_reasons(request_: Request, expected: str | None) -> None:
    """Each rule has its own reason; top and bottom floors are inside."""
    assert request_violation(request_, FLOORS) == expected
