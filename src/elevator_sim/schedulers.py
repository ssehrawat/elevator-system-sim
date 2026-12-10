"""Schedulers: which car serves a newly released request.

A scheduler sees only the request released now and copies of the cars, so it
cannot look ahead in the request list and cannot corrupt the simulation.
Every tie goes to the lowest car number.

- ``CostBasedScheduler`` (default) runs each car forward with and without the
  new passenger and picks the smallest increase in summed total time.
- ``NearestCarScheduler`` picks the smallest floor distance to the source.
- ``RoundRobinScheduler`` deals requests to cars in turn.

Exports: Scheduler, CostBasedScheduler, NearestCarScheduler,
RoundRobinScheduler, make_scheduler, SCHEDULER_NAMES.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Protocol

from elevator_sim.car import Car, SimulationStalledError, completion_tick_bound
from elevator_sim.models import Request


class Scheduler(Protocol):
    """Chooses the car for a request at the moment it is released."""

    def assign(self, request: Request, cars: Sequence[Car]) -> int:
        """Return the number of the car that will serve ``request``.

        ``cars`` holds one copy per car, indexed by car number; changing them
        has no effect on the simulation.
        """
        ...


class CostBasedScheduler:
    """Assigns the car whose projected summed total time grows the least.

    The cost counts the newcomer's own total time plus the delay imposed on
    passengers the car already carries or has been promised. Projection reuses
    ``Car``, so capacity, direction rules and stop time are all priced in.
    """

    def assign(self, request: Request, cars: Sequence[Car]) -> int:
        """Return the lowest-cost car; ``min`` keeps the lowest number on ties."""
        costs = [_insertion_cost(car, request) for car in cars]
        return min(range(len(cars)), key=costs.__getitem__)


class NearestCarScheduler:
    """Assigns the car closest to the request's source floor.

    Only floor distance counts: the car's direction and load are ignored.
    """

    def assign(self, request: Request, cars: Sequence[Car]) -> int:
        """Return the car with the smallest floor distance, lowest number first."""
        nearest = min(
            cars, key=lambda car: (abs(car.floor - request.source), car.index)
        )
        return nearest.index


class RoundRobinScheduler:
    """Gives the k-th released request (k from 0) to car ``k mod elevators``."""

    def __init__(self) -> None:
        """Start dealing at car 0."""
        self._released_count = 0

    def assign(self, request: Request, cars: Sequence[Car]) -> int:
        """Return the next car in turn, whatever the request."""
        car_number = self._released_count % len(cars)
        self._released_count += 1
        return car_number


# Name-to-class lookup for the command line; the three classes are all there is.
_SCHEDULER_CLASSES: dict[str, Callable[[], Scheduler]] = {
    "cost": CostBasedScheduler,
    "nearest": NearestCarScheduler,
    "round-robin": RoundRobinScheduler,
}
SCHEDULER_NAMES: tuple[str, ...] = tuple(_SCHEDULER_CLASSES)


def make_scheduler(name: str) -> Scheduler:
    """Return a new scheduler for a name in ``SCHEDULER_NAMES``.

    Raises ValueError for any other name.
    """
    if name not in _SCHEDULER_CLASSES:
        known = ", ".join(SCHEDULER_NAMES)
        raise ValueError(f"unknown scheduler {name!r}; choose one of {known}")
    return _SCHEDULER_CLASSES[name]()


def _insertion_cost(car: Car, request: Request) -> int:
    """Ticks of summed total time that adding ``request`` to ``car`` costs.

    Request times cancel in the difference, so summed drop ticks suffice for
    the passengers already assigned; the newcomer's request time is subtracted.
    """
    with_request = car.copy()
    with_request.assign(request)
    baseline = _projected_drop_tick_sum(car.copy(), request.time)
    return (
        _projected_drop_tick_sum(with_request, request.time) - baseline - request.time
    )


def _projected_drop_tick_sum(car: Car, now: int) -> int:
    """Run ``car`` forward from tick ``now`` until empty; sum its drop ticks.

    WHY the loop starts with a service phase: in a real tick, assignment
    happens before the service phase, so the car has not yet served ``now``.
    """
    limit = now + completion_tick_bound(
        len(car.riders) + len(car.waiting), _floor_span(car), car.stop_ticks
    )
    drop_tick_sum = 0
    tick = now
    while True:
        drop_tick_sum += tick * len(car.serve_floor().alighted)
        if not car.has_work:
            return drop_tick_sum
        if tick >= limit:
            raise SimulationStalledError(
                f"projection of car {car.index} passed tick {limit}"
            )
        car.move()
        tick += 1


def _floor_span(car: Car) -> int:
    """Distance between the lowest and highest floor the car's work touches."""
    floors = [car.floor]
    floors.extend(rider.dest for rider in car.riders)
    for waiting in car.waiting:
        floors.extend((waiting.source, waiting.dest))
    return max(floors) - min(floors)
