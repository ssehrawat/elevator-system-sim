"""Property checks over seeded random runs, using only ``SimulationResult``.

Checks one-floor steps and bounds, capacity, boarding at the source and
alighting at the destination, riders never moving away from their
destination, every request served once, the scheduler's choice being the car
used, a late request leaving the earlier run untouched, and one-car runs being
scheduler-independent. The engine needs no test hooks for any of it.
"""

from __future__ import annotations

import itertools
import random
from collections.abc import Sequence

import pytest

from elevator_sim.car import Car
from elevator_sim.compare import COMPARED_STOP_TICKS
from elevator_sim.engine import run_simulation
from elevator_sim.models import Request, SimulationConfig, SimulationResult
from elevator_sim.schedulers import SCHEDULER_NAMES, Scheduler, make_scheduler
from elevator_sim.workloads import WORKLOAD_NAMES, generate_workload

SWEEP_SEED = 2024
SWEEP_CASES = 20
# Each extreme of criterion 9's ranges (1-4 cars, 2-51 floors, capacity 1-10,
# stop ticks 0-2) appears in at least one pinned building.
CORNER_CONFIGS = [
    SimulationConfig(elevators=1, floors=2, capacity=1, stop_ticks=0),
    SimulationConfig(elevators=1, floors=2, capacity=1, stop_ticks=2),
    SimulationConfig(elevators=4, floors=2, capacity=10, stop_ticks=2),
    SimulationConfig(elevators=1, floors=51, capacity=1, stop_ticks=2),
    SimulationConfig(elevators=4, floors=51, capacity=1, stop_ticks=0),
    SimulationConfig(elevators=4, floors=51, capacity=10, stop_ticks=2),
]


class ChoiceRecorder:
    """Wraps a scheduler and keeps the car it chose for each passenger."""

    def __init__(self, inner: Scheduler) -> None:
        """Wrap ``inner``."""
        self.inner = inner
        self.choice_by_id: dict[str, int] = {}

    def assign(self, request: Request, cars: Sequence[Car]) -> int:
        """Delegate, then remember the answer."""
        car_number = self.inner.assign(request, cars)
        self.choice_by_id[request.passenger_id] = car_number
        return car_number


def check_run(
    requests: Sequence[Request], config: SimulationConfig, result: SimulationResult
) -> None:
    """Assert every per-run property on one result."""
    rows = result.positions
    assert len(rows) == result.final_tick + 1
    last_event = max(
        [p.drop_time for p in result.passengers] + [r.time for r in requests],
        default=0,
    )
    assert result.final_tick == last_event
    for earlier, later in itertools.pairwise(rows):
        assert all(abs(b - a) <= 1 for a, b in zip(earlier, later, strict=True))
    assert all(1 <= floor <= config.floors for row in rows for floor in row)
    by_id = {request.passenger_id: request for request in requests}
    assert sorted(p.passenger_id for p in result.passengers) == sorted(by_id)
    aboard = [[0] * config.elevators for _ in rows]
    for passenger in result.passengers:
        request = by_id[passenger.passenger_id]
        car = passenger.car
        assert request.time <= passenger.board_time < passenger.drop_time
        assert rows[passenger.board_time][car] == request.source
        assert rows[passenger.drop_time][car] == request.dest
        distances = [
            abs(rows[tick][car] - request.dest)
            for tick in range(passenger.board_time, passenger.drop_time + 1)
        ]
        assert distances == sorted(distances, reverse=True)
        assert passenger.total_time >= abs(request.dest - request.source)
        for tick in range(passenger.board_time, passenger.drop_time):
            aboard[tick][car] += 1
    assert max(max(row) for row in aboard) <= config.capacity


def random_config(rng: random.Random) -> SimulationConfig:
    """Draw a building: 1-4 cars, 2-51 floors, capacity 1-10, stop 0-2."""
    return SimulationConfig(
        elevators=rng.randint(1, 4),
        floors=rng.randint(2, 51),
        capacity=rng.randint(1, 10),
        stop_ticks=rng.randint(0, 2),
    )


def sweep_cases() -> list[tuple[SimulationConfig, str, int]]:
    """Seeded (building, workload, workload seed) triples."""
    rng = random.Random(SWEEP_SEED)
    return [
        (random_config(rng), rng.choice(WORKLOAD_NAMES), rng.randrange(10_000))
        for _ in range(SWEEP_CASES)
    ]


@pytest.mark.parametrize(("config", "workload", "seed"), sweep_cases())
@pytest.mark.parametrize("scheduler_name", SCHEDULER_NAMES)
def test_properties_hold_on_seeded_runs(
    config: SimulationConfig, workload: str, seed: int, scheduler_name: str
) -> None:
    """Every property holds and each passenger rides the chosen car."""
    requests = generate_workload(
        workload, passengers=25, floors=config.floors, window=40, seed=seed
    )
    recorder = ChoiceRecorder(make_scheduler(scheduler_name))

    result = run_simulation(requests, config, recorder)

    check_run(requests, config, result)
    assert {p.passenger_id: p.car for p in result.passengers} == recorder.choice_by_id


@pytest.mark.parametrize("config", CORNER_CONFIGS)
@pytest.mark.parametrize("workload", WORKLOAD_NAMES)
@pytest.mark.parametrize("scheduler_name", SCHEDULER_NAMES)
def test_properties_hold_at_the_corners_of_the_sweep(
    config: SimulationConfig, workload: str, scheduler_name: str
) -> None:
    """The smallest and largest building, capacity and stop cost, pinned.

    WHY a short window: 25 passengers in 5 ticks crowd the cars, which is where
    one-seat cars and two-floor buildings are hardest to get right.
    """
    requests = generate_workload(
        workload, passengers=25, floors=config.floors, window=5, seed=SWEEP_SEED
    )
    recorder = ChoiceRecorder(make_scheduler(scheduler_name))

    result = run_simulation(requests, config, recorder)

    check_run(requests, config, result)
    assert {p.passenger_id: p.car for p in result.passengers} == recorder.choice_by_id


@pytest.mark.parametrize("scheduler_name", SCHEDULER_NAMES)
def test_late_request_leaves_earlier_run_untouched(scheduler_name: str) -> None:
    """A request after the final tick only appends rows and one passenger."""
    config = SimulationConfig(elevators=3, floors=12, capacity=3, stop_ticks=1)
    requests = generate_workload(
        "inter-floor", passengers=15, floors=12, window=20, seed=5
    )
    original = run_simulation(requests, config, make_scheduler(scheduler_name))
    late = Request(original.final_tick + 7, "late", 12, 1)

    extended = run_simulation([*requests, late], config, make_scheduler(scheduler_name))

    assert extended.positions[: len(original.positions)] == original.positions
    idle_rows = extended.positions[original.final_tick : late.time + 1]
    assert set(idle_rows) == {original.positions[-1]}
    assert extended.passengers[:-1] == original.passengers


@pytest.mark.parametrize("workload", WORKLOAD_NAMES)
def test_one_car_makes_every_scheduler_agree(workload: str) -> None:
    """With one elevator there is no choice to make."""
    config = SimulationConfig(elevators=1, floors=9, capacity=2, stop_ticks=1)
    requests = generate_workload(workload, passengers=20, floors=9, window=30, seed=8)

    results = [
        run_simulation(requests, config, make_scheduler(name))
        for name in SCHEDULER_NAMES
    ]

    assert results[1] == results[0]
    assert results[2] == results[0]


@pytest.mark.parametrize("stop_ticks", COMPARED_STOP_TICKS)
@pytest.mark.parametrize("workload", WORKLOAD_NAMES)
def test_default_scale_comparison_runs_hold_every_property(
    workload: str, stop_ticks: int
) -> None:
    """The 18 runs behind the README table deliver all 300 passengers correctly."""
    config = SimulationConfig(stop_ticks=stop_ticks)
    requests = generate_workload(
        workload, passengers=300, floors=config.floors, window=900, seed=42
    )
    for scheduler_name in SCHEDULER_NAMES:
        result = run_simulation(requests, config, make_scheduler(scheduler_name))

        assert len(result.passengers) == 300
        check_run(requests, config, result)
