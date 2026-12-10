"""The tick loop: requests and a building in, positions and passenger times out.

Every tick runs the same fixed order: record each car's floor, release and
assign due requests, let every car serve its floor, stop when all work is
done, then move every car at most one floor. No tick is ever skipped, so the
positions log has one row per tick.

The run is pure: it reads no files and writes none.

Exports: run_simulation.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field

from elevator_sim.car import (
    Car,
    FloorService,
    SimulationStalledError,
    completion_tick_bound,
)
from elevator_sim.models import (
    PassengerResult,
    Request,
    SimulationConfig,
    SimulationResult,
    request_violation,
)
from elevator_sim.schedulers import CostBasedScheduler, Scheduler


def run_simulation(
    requests: Sequence[Request],
    config: SimulationConfig,
    scheduler: Scheduler | None = None,
    *,
    max_ticks: int | None = None,
) -> SimulationResult:
    """Simulate ``requests`` in the ``config`` building until everyone arrives.

    Requests are released in ascending time, ties in input order; the order of
    ``requests`` is otherwise irrelevant. ``scheduler=None`` uses a new
    ``CostBasedScheduler``. Ticks 0 to ``max_ticks`` may run; the default limit
    is the last request time plus ``completion_tick_bound``, which no correct
    run reaches past.

    Raises ValueError for invalid requests or a car number outside the
    building, and SimulationStalledError when the tick limit is exceeded.
    """
    _reject_invalid_requests(requests, config.floors)
    release_order = sorted(requests, key=lambda request: request.time)
    chooser = CostBasedScheduler() if scheduler is None else scheduler
    limit = (
        _default_tick_limit(release_order, config) if max_ticks is None else max_ticks
    )
    cars = [
        Car(number, config.capacity, config.stop_ticks)
        for number in range(config.elevators)
    ]
    pending = deque(release_order)
    journal = _TripJournal()
    positions: list[tuple[int, ...]] = []
    tick = 0
    while True:
        positions.append(tuple(car.floor for car in cars))
        while pending and pending[0].time == tick:
            request = pending.popleft()
            car_number = _choose_car(chooser, request, cars)
            cars[car_number].assign(request)
            journal.record_assignment(request, car_number)
        for car in cars:
            journal.record_service(car.serve_floor(), tick)
        if not pending and journal.dropped_count == len(release_order):
            return SimulationResult(tuple(positions), journal.results(release_order))
        if tick >= limit:
            raise SimulationStalledError(f"simulation did not finish by tick {limit}")
        for car in cars:
            car.move()
        tick += 1


def _choose_car(scheduler: Scheduler, request: Request, cars: list[Car]) -> int:
    """Ask the scheduler which car serves ``request``; reject impossible answers.

    WHY copies: the scheduler may run or even mutate what it receives; the
    real cars must only change through the engine.
    """
    car_number = scheduler.assign(request, tuple(car.copy() for car in cars))
    if type(car_number) is not int or not 0 <= car_number < len(cars):
        raise ValueError(
            f"scheduler returned car {car_number!r} for {request.passenger_id}; "
            f"valid cars are 0..{len(cars) - 1}"
        )
    return car_number


@dataclass
class _TripJournal:
    """Car, board tick and drop tick of every passenger seen so far.

    Private bookkeeping of one run; it never leaves ``run_simulation``.
    """

    car_by_id: dict[str, int] = field(default_factory=dict)
    board_tick_by_id: dict[str, int] = field(default_factory=dict)
    drop_tick_by_id: dict[str, int] = field(default_factory=dict)

    @property
    def dropped_count(self) -> int:
        """How many passengers have reached their destination."""
        return len(self.drop_tick_by_id)

    def record_assignment(self, request: Request, car_number: int) -> None:
        """Record the scheduler's choice, which is final: nobody is reassigned."""
        self.car_by_id[request.passenger_id] = car_number

    def record_service(self, service: FloorService, tick: int) -> None:
        """Stamp boardings and alightings of one service phase with ``tick``."""
        for request in service.boarded:
            self.board_tick_by_id[request.passenger_id] = tick
        for request in service.alighted:
            self.drop_tick_by_id[request.passenger_id] = tick

    def results(self, release_order: Sequence[Request]) -> tuple[PassengerResult, ...]:
        """Build one result per passenger, in release order."""
        return tuple(
            PassengerResult(
                passenger_id=request.passenger_id,
                car=self.car_by_id[request.passenger_id],
                request_time=request.time,
                board_time=self.board_tick_by_id[request.passenger_id],
                drop_time=self.drop_tick_by_id[request.passenger_id],
            )
            for request in release_order
        )


def _reject_invalid_requests(requests: Sequence[Request], floors: int) -> None:
    """Raise one ValueError naming every invalid or repeated request.

    WHY validate here as well as in the loader: a library caller who skips the
    loader must not be able to send a car outside the building.
    """
    problems: list[str] = []
    valid_ids: set[str] = set()
    for request in requests:
        violation = request_violation(request, floors)
        if violation is not None:
            problems.append(f"{request.passenger_id}: {violation}")
        elif request.passenger_id in valid_ids:
            problems.append(f"{request.passenger_id}: duplicate passenger id")
        else:
            valid_ids.add(request.passenger_id)
    if problems:
        raise ValueError("invalid requests: " + "; ".join(problems))


def _default_tick_limit(
    release_order: Sequence[Request], config: SimulationConfig
) -> int:
    """Last request time plus the most ticks serving everyone can take."""
    last_release = release_order[-1].time if release_order else 0
    return last_release + completion_tick_bound(
        len(release_order), config.floors - 1, config.stop_ticks
    )
