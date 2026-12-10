"""One elevator car: the single implementation of car movement and boarding.

The engine drives real cars with it and the cost-based scheduler drives
copies of them forward to price a decision, so the estimate and the real run
can never disagree about how a car behaves.

A car follows collective control: it keeps its direction while it has work
ahead, reverses otherwise, and boards only passengers travelling its way.

Exports: Car, FloorService, completion_tick_bound, SimulationStalledError.
"""

from __future__ import annotations

from dataclasses import dataclass

from elevator_sim.models import LOWEST_FLOOR, Direction, Request


class SimulationStalledError(RuntimeError):
    """A run exceeded its tick limit, which only a bug can cause."""


@dataclass(frozen=True)
class FloorService:
    """The passengers who left and entered a car during one service phase."""

    alighted: tuple[Request, ...]
    boarded: tuple[Request, ...]


def completion_tick_bound(
    passenger_count: int, floor_span: int, stop_ticks: int
) -> int:
    """Return the most ticks a car can need to serve ``passenger_count`` people.

    Each passenger causes one boarding and one alighting. A car only reverses
    at a floor where such an event happens, so between two events it travels
    at most ``floor_span`` floors and dwells at most ``stop_ticks`` ticks. The
    trailing ``stop_ticks`` covers a dwell already under way.
    """
    return 2 * passenger_count * (floor_span + stop_ticks) + stop_ticks


class Car:
    """A car's floor, direction, riders, waiting passengers and dwell counter.

    Waiting passengers are those assigned to this car and not yet aboard. They
    are kept in release order, so the oldest is first and boarding by list
    order is first-come-first-served. The car needs no floor count: a valid
    request never creates work outside the building.
    """

    def __init__(
        self, index: int, capacity: int, stop_ticks: int, floor: int = LOWEST_FLOOR
    ) -> None:
        """Create an empty, idle car at ``floor``."""
        self._index = index
        self._capacity = capacity
        self._stop_ticks = stop_ticks
        self._floor = floor
        self._direction = Direction.IDLE
        self._riders: list[Request] = []
        self._waiting: list[Request] = []
        self._dwell_ticks_left = 0

    @property
    def index(self) -> int:
        """The car number, which is also its position in the positions log."""
        return self._index

    @property
    def capacity(self) -> int:
        """Rider limit; passengers beyond it keep waiting for this same car."""
        return self._capacity

    @property
    def stop_ticks(self) -> int:
        """Ticks the car stays at a floor after the last boarding or alighting."""
        return self._stop_ticks

    @property
    def floor(self) -> int:
        """Current floor; what the positions log records each tick."""
        return self._floor

    @property
    def direction(self) -> Direction:
        """The direction the car travels, or IDLE when it has nothing to do."""
        return self._direction

    @property
    def riders(self) -> tuple[Request, ...]:
        """Passengers aboard, in boarding order."""
        return tuple(self._riders)

    @property
    def waiting(self) -> tuple[Request, ...]:
        """Passengers assigned to this car and not yet aboard, oldest first."""
        return tuple(self._waiting)

    @property
    def has_work(self) -> bool:
        """Whether anyone is aboard or waiting for this car."""
        return bool(self._riders or self._waiting)

    def assign(self, request: Request) -> None:
        """Make ``request`` this car's responsibility until it is dropped off."""
        self._waiting.append(request)

    def copy(self) -> Car:
        """Return an independent car in the same state.

        Requests are immutable, so copying the lists is a complete copy.
        """
        twin = Car(self._index, self._capacity, self._stop_ticks, self._floor)
        twin._direction = self._direction
        twin._riders = list(self._riders)
        twin._waiting = list(self._waiting)
        twin._dwell_ticks_left = self._dwell_ticks_left
        return twin

    def serve_floor(self) -> FloorService:
        """Run the service phase at the current floor.

        In order: riders for this floor alight, the direction is updated,
        waiting passengers travelling that way board up to capacity, and any
        boarding or alighting (re)starts the dwell counter.
        """
        alighted = tuple(rider for rider in self._riders if rider.dest == self._floor)
        self._riders = [rider for rider in self._riders if rider.dest != self._floor]
        self._direction = self._next_direction()
        boarded = self._board()
        if alighted or boarded:
            self._dwell_ticks_left = self._stop_ticks
        return FloorService(alighted, boarded)

    def move(self) -> None:
        """Run the move phase: finish one dwell tick, or travel one floor."""
        if self._dwell_ticks_left > 0:
            self._dwell_ticks_left -= 1
            return
        self._floor += self._direction.value

    def _next_direction(self) -> Direction:
        """Choose the direction for this tick from the work the car holds."""
        if not self.has_work:
            return Direction.IDLE
        if self._direction is Direction.IDLE:
            oldest = self._waiting[0]
            if oldest.source == self._floor:
                return oldest.direction
            return Direction.UP if oldest.source > self._floor else Direction.DOWN
        if self._has_work_toward(self._direction):
            return self._direction
        return Direction.DOWN if self._direction is Direction.UP else Direction.UP

    def _has_work_toward(self, direction: Direction) -> bool:
        """Whether a destination, source or boarding lies ahead in ``direction``."""
        step = direction.value
        if any((rider.dest - self._floor) * step > 0 for rider in self._riders):
            return True
        return any(
            (waiting.source - self._floor) * step > 0
            or (waiting.source == self._floor and waiting.direction is direction)
            for waiting in self._waiting
        )

    def _board(self) -> tuple[Request, ...]:
        """Board waiting passengers at this floor going the car's way, oldest first."""
        boarded: list[Request] = []
        still_waiting: list[Request] = []
        for waiting in self._waiting:
            boards = (
                waiting.source == self._floor
                and waiting.direction is self._direction
                and len(self._riders) < self._capacity
            )
            if boards:
                self._riders.append(waiting)
                boarded.append(waiting)
            else:
                still_waiting.append(waiting)
        self._waiting = still_waiting
        return tuple(boarded)
