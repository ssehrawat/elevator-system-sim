"""Immutable value types shared by every part of the simulator.

Requests, the building configuration and the results are frozen dataclasses:
a request is shared between a real car and the projected copies the cost-based
scheduler runs forward, so nothing may change it after creation.

Exports: Direction, Request, SimulationConfig, PassengerResult,
SimulationResult, request_violation, and the range constants LOWEST_FLOOR
and MIN_ELEVATORS, MIN_FLOORS, MIN_CAPACITY, MIN_STOP_TICKS.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

LOWEST_FLOOR = 1
MIN_ELEVATORS = 1
MIN_FLOORS = 2
MIN_CAPACITY = 1
MIN_STOP_TICKS = 0


class Direction(Enum):
    """Travel direction of a car or a passenger; the value is floors per tick."""

    UP = 1
    DOWN = -1
    IDLE = 0


@dataclass(frozen=True)
class Request:
    """One passenger's call: released at ``time``, from ``source`` to ``dest``."""

    time: int
    passenger_id: str
    source: int
    dest: int

    @property
    def direction(self) -> Direction:
        """Which way the car must be going for this passenger to board."""
        return Direction.UP if self.dest > self.source else Direction.DOWN


@dataclass(frozen=True)
class SimulationConfig:
    """The building: car count, floor count, car capacity and stop cost.

    Raises ValueError on construction when a value is out of range, so every
    configuration that exists is one the simulation can run.
    """

    elevators: int = 4
    floors: int = 51
    capacity: int = 10
    stop_ticks: int = 0

    def __post_init__(self) -> None:
        """Reject values outside the documented ranges."""
        minimums = (
            ("elevators", self.elevators, MIN_ELEVATORS),
            ("floors", self.floors, MIN_FLOORS),
            ("capacity", self.capacity, MIN_CAPACITY),
            ("stop_ticks", self.stop_ticks, MIN_STOP_TICKS),
        )
        for name, value, minimum in minimums:
            if value < minimum:
                raise ValueError(f"{name} must be at least {minimum}, got {value}")


@dataclass(frozen=True)
class PassengerResult:
    """Where and when one passenger was served; times are tick numbers."""

    passenger_id: str
    car: int
    request_time: int
    board_time: int
    drop_time: int

    @property
    def wait_time(self) -> int:
        """Ticks from the request until boarding."""
        return self.board_time - self.request_time

    @property
    def travel_time(self) -> int:
        """Ticks spent aboard."""
        return self.drop_time - self.board_time

    @property
    def total_time(self) -> int:
        """Ticks from the request until arrival at the destination."""
        return self.drop_time - self.request_time


@dataclass(frozen=True)
class SimulationResult:
    """The outcome of one run.

    ``positions[t][car]`` is the floor of ``car`` at tick ``t``, with exactly
    one row per tick from 0 to the final tick. ``passengers`` is in release
    order: ascending request time, ties in input order.
    """

    positions: tuple[tuple[int, ...], ...]
    passengers: tuple[PassengerResult, ...]

    @property
    def final_tick(self) -> int:
        """The tick of the last positions row."""
        return len(self.positions) - 1


def request_violation(request: Request, floors: int) -> str | None:
    """Return the first rule ``request`` breaks in a building, or None.

    The checks run in a fixed order so the request file loader and
    ``run_simulation`` report the same reason for the same request.
    """
    numbers = (
        ("time", request.time),
        ("source", request.source),
        ("dest", request.dest),
    )
    for label, value in numbers:
        # WHY type() and not isinstance(): bool is an int subclass, and a time
        # like 0.5 would never match a tick and be silently never released.
        if type(value) is not int:
            return f"{label} is not an integer: {value!r}"
    if not request.passenger_id.strip():
        return "passenger id is empty"
    if request.time < 0:
        return f"time is negative: {request.time}"
    for label, floor in (("source", request.source), ("dest", request.dest)):
        if not LOWEST_FLOOR <= floor <= floors:
            return f"{label} floor {floor} is outside {LOWEST_FLOOR}..{floors}"
    if request.source == request.dest:
        return f"source and dest are the same floor: {request.source}"
    return None
