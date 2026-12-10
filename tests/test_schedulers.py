"""Unit tests for elevator_sim.schedulers: each choice rule and its tie-break.

The cost-based scheduler is also checked against brute force: for the last
request of a run, forcing it onto each car in turn and re-running shows which
car really adds the least summed total time.
"""

from __future__ import annotations

import random
from collections.abc import Sequence

import pytest

from elevator_sim.car import Car
from elevator_sim.engine import run_simulation
from elevator_sim.models import Request, SimulationConfig
from elevator_sim.schedulers import (
    SCHEDULER_NAMES,
    CostBasedScheduler,
    NearestCarScheduler,
    RoundRobinScheduler,
    make_scheduler,
)
from elevator_sim.workloads import WORKLOAD_NAMES, generate_workload

ORACLE_SEED = 4242
ORACLE_CASES = 40


def idle_cars(*floors: int, capacity: int = 10, stop_ticks: int = 0) -> list[Car]:
    """Return idle, empty cars at the given floors, numbered from 0."""
    return [
        Car(number, capacity, stop_ticks, floor=floor)
        for number, floor in enumerate(floors)
    ]


def future_floors(car: Car, ticks: int = 6) -> list[int]:
    """Floors a copy of ``car`` visits; reflects its dwell counter too."""
    twin = car.copy()
    floors: list[int] = []
    for _ in range(ticks):
        twin.serve_floor()
        twin.move()
        floors.append(twin.floor)
    return floors


def car_state(car: Car) -> tuple[object, ...]:
    """Everything observable about a car, for before/after comparisons."""
    return (car.floor, car.direction, car.riders, car.waiting, future_floors(car))


def test_round_robin_cycles_through_cars_regardless_of_request() -> None:
    """Five requests on two cars go 0, 1, 0, 1, 0."""
    scheduler = RoundRobinScheduler()
    cars = idle_cars(1, 1)
    request = Request(0, "p", 1, 2)

    assert [scheduler.assign(request, cars) for _ in range(5)] == [0, 1, 0, 1, 0]


def test_round_robin_instances_do_not_share_a_counter() -> None:
    """A fresh scheduler starts at car 0 again."""
    first = RoundRobinScheduler()
    first.assign(Request(0, "p", 1, 2), idle_cars(1, 1))

    assert RoundRobinScheduler().assign(Request(0, "q", 1, 2), idle_cars(1, 1)) == 0


def test_nearest_ignores_direction_and_load() -> None:
    """A full car heading away still wins when it is closest."""
    busy = Car(0, 1, 0, floor=6)
    busy.assign(Request(0, "rider", 6, 9))
    busy.serve_floor()
    cars = [busy, Car(1, 1, 0, floor=1)]

    assert NearestCarScheduler().assign(Request(0, "x", 5, 1), cars) == 0


def test_cost_prefers_idle_car_over_one_that_must_finish_a_long_trip() -> None:
    """A car going up to floor 50 costs more than an idle car further away."""
    loaded = Car(0, 10, 0, floor=10)
    loaded.assign(Request(0, "rider", 10, 50))
    loaded.serve_floor()
    cars = [loaded, Car(1, 10, 0, floor=1)]

    assert CostBasedScheduler().assign(Request(0, "x", 12, 2), cars) == 1


def test_cost_counts_delay_to_existing_riders() -> None:
    """With stops costing ticks, sharing delays the rider, so the idle car wins."""
    cars = idle_cars(1, 1, stop_ticks=1)
    cars[0].assign(Request(0, "first", 1, 51))

    assert CostBasedScheduler().assign(Request(0, "second", 1, 37), cars) == 1


def test_nearest_tie_goes_to_lowest_car_number() -> None:
    """Cars two floors below and above the source tie; car 0 wins."""
    assert NearestCarScheduler().assign(Request(0, "x", 5, 1), idle_cars(3, 7)) == 0


def test_cost_tie_between_cars_on_different_floors() -> None:
    """Cars two floors below and above a 4-to-5 trip both cost 3; car 0 wins."""
    assert CostBasedScheduler().assign(Request(0, "x", 4, 5), idle_cars(2, 6)) == 0


def test_cost_choice_for_a_request_released_later() -> None:
    """At tick 50 the idle car two floors away beats the one seven away."""
    chosen = CostBasedScheduler().assign(Request(50, "x", 3, 1), idle_cars(10, 1))

    assert chosen == 1


def test_cost_sees_that_a_full_car_would_leave_the_passenger_behind() -> None:
    """A one-seat car already promised to someone costs more than a farther car."""
    cars = idle_cars(1, 3, capacity=1)
    cars[0].assign(Request(0, "a", 1, 5))

    assert CostBasedScheduler().assign(Request(0, "c", 1, 4), cars) == 1


def test_cost_scheduler_leaves_the_given_cars_unchanged() -> None:
    """Projection works on its own copies, not on the cars it is handed."""
    cars = idle_cars(3, 8, stop_ticks=2)
    cars[0].assign(Request(0, "waiting", 5, 1))
    before = [car_state(car) for car in cars]

    CostBasedScheduler().assign(Request(4, "x", 2, 7), cars)

    assert [car_state(car) for car in cars] == before


class ReplayThenForce:
    """Repeats recorded choices, but sends one named passenger to a fixed car."""

    def __init__(
        self, choice_by_id: dict[str, int], forced_id: str, forced_car: int
    ) -> None:
        """Remember the recorded choices and the one choice to override."""
        self.choice_by_id = choice_by_id
        self.forced_id = forced_id
        self.forced_car = forced_car

    def assign(self, request: Request, cars: Sequence[Car]) -> int:
        """Return the forced car for the named passenger, else the recorded one."""
        if request.passenger_id == self.forced_id:
            return self.forced_car
        return self.choice_by_id[request.passenger_id]


def last_request_cases() -> list[tuple[SimulationConfig, list[Request], Request]]:
    """Seeded small buildings and traffic, each with one request released last."""
    rng = random.Random(ORACLE_SEED)
    cases = []
    for _ in range(ORACLE_CASES):
        config = SimulationConfig(
            elevators=rng.randint(2, 4),
            floors=rng.randint(2, 20),
            capacity=rng.randint(1, 4),
            stop_ticks=rng.randint(0, 2),
        )
        requests = generate_workload(
            rng.choice(WORKLOAD_NAMES),
            passengers=rng.randint(1, 20),
            floors=config.floors,
            window=rng.randint(1, 30),
            seed=rng.randrange(1_000_000),
        )
        source = rng.randint(1, config.floors)
        dest = rng.choice([f for f in range(1, config.floors + 1) if f != source])
        release = requests[-1].time + rng.randint(0, 4)
        cases.append((config, requests, Request(release, "newcomer", source, dest)))
    return cases


@pytest.mark.parametrize(("config", "requests", "newcomer"), last_request_cases())
def test_cost_choice_for_the_last_request_minimises_real_summed_total_time(
    config: SimulationConfig, requests: list[Request], newcomer: Request
) -> None:
    """Re-running with the last request forced onto each car finds the cheapest.

    No request follows it, so the projection must match the real run exactly:
    the cost-based car is the one with the lowest summed total time over all
    passengers, and a tie goes to the lowest car number.
    """
    everyone = [*requests, newcomer]
    chosen = {
        p.passenger_id: p.car
        for p in run_simulation(everyone, config, CostBasedScheduler()).passengers
    }

    real_totals = [
        sum(
            p.total_time
            for p in run_simulation(
                everyone, config, ReplayThenForce(chosen, "newcomer", car)
            ).passengers
        )
        for car in range(config.elevators)
    ]

    cheapest = min(range(config.elevators), key=real_totals.__getitem__)
    assert chosen["newcomer"] == cheapest


@pytest.mark.parametrize("name", SCHEDULER_NAMES)
def test_make_scheduler_returns_fresh_instances(name: str) -> None:
    """Each call builds a new scheduler, so no state leaks between runs."""
    assert make_scheduler(name) is not make_scheduler(name)


def test_scheduler_names_are_the_three_documented_ones() -> None:
    """The command line offers exactly these names, default first."""
    assert SCHEDULER_NAMES == ("cost", "nearest", "round-robin")


def test_unknown_scheduler_name_lists_the_choices() -> None:
    """The error names every valid scheduler."""
    with pytest.raises(ValueError, match="cost, nearest, round-robin"):
        make_scheduler("zoned")
