"""Acceptance test for the seeded invariant sweep (acceptance criterion 9).

Criteria 2 to 7 must hold for all three schedulers on every run of a seeded
sweep over 1 to 4 elevators, 2 to 51 floors, capacity 1 to 10, stop ticks 0 to
2 and the three workloads. Each test case is one building configuration; it
runs every workload under every scheduler. A run that exceeds the tick limit
raises ``SimulationStalledError`` and fails the case, which is how the sweep
also guards the plan's serve-all argument.

The corner cases pin the extremes of every range; the remaining cases are drawn
from a fixed seed so the sweep is identical on every run.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from types import ModuleType

import pytest
from acceptance_support import RecordingScheduler, assert_result_invariants

WORKLOAD_NAMES = ("up-peak", "down-peak", "inter-floor")
SCHEDULER_NAMES = ("cost", "nearest", "round-robin")

MIN_ELEVATORS, MAX_ELEVATORS = 1, 4
MIN_FLOORS, MAX_FLOORS = 2, 51
MIN_CAPACITY, MAX_CAPACITY = 1, 10
MIN_STOP_TICKS, MAX_STOP_TICKS = 0, 2

SWEEP_SEED = 9
RANDOM_CASE_COUNT = 24
MAX_SWEEP_PASSENGERS = 16
MAX_SWEEP_WINDOW = 60


@dataclass(frozen=True)
class SweepCase:
    """One building configuration and traffic size in the sweep."""

    elevators: int
    floors: int
    capacity: int
    stop_ticks: int
    passengers: int
    window: int
    workload_seed: int

    @property
    def label(self) -> str:
        """Short identifier used as the pytest id and in failure messages."""
        return (
            f"e{self.elevators}-f{self.floors}-c{self.capacity}-s{self.stop_ticks}"
            f"-p{self.passengers}-w{self.window}-seed{self.workload_seed}"
        )


CORNER_CASES = [
    SweepCase(MIN_ELEVATORS, MIN_FLOORS, MIN_CAPACITY, MIN_STOP_TICKS, 12, 3, 1),
    SweepCase(MIN_ELEVATORS, MIN_FLOORS, MIN_CAPACITY, MAX_STOP_TICKS, 12, 3, 2),
    SweepCase(MIN_ELEVATORS, MAX_FLOORS, MIN_CAPACITY, MAX_STOP_TICKS, 10, 1, 3),
    SweepCase(MAX_ELEVATORS, MAX_FLOORS, MAX_CAPACITY, MAX_STOP_TICKS, 16, 20, 4),
    SweepCase(MAX_ELEVATORS, MAX_FLOORS, MIN_CAPACITY, MIN_STOP_TICKS, 16, 2, 5),
    SweepCase(MAX_ELEVATORS, MIN_FLOORS, MAX_CAPACITY, MIN_STOP_TICKS, 16, 1, 6),
]


def random_cases(count: int) -> list[SweepCase]:
    """Draw ``count`` sweep cases from the fixed sweep seed."""
    rng = random.Random(SWEEP_SEED)
    return [
        SweepCase(
            elevators=rng.randint(MIN_ELEVATORS, MAX_ELEVATORS),
            floors=rng.randint(MIN_FLOORS, MAX_FLOORS),
            capacity=rng.randint(MIN_CAPACITY, MAX_CAPACITY),
            stop_ticks=rng.randint(MIN_STOP_TICKS, MAX_STOP_TICKS),
            passengers=rng.randint(1, MAX_SWEEP_PASSENGERS),
            window=rng.randint(1, MAX_SWEEP_WINDOW),
            workload_seed=rng.randrange(1_000_000),
        )
        for _ in range(count)
    ]


SWEEP_CASES = CORNER_CASES + random_cases(RANDOM_CASE_COUNT)


@pytest.mark.parametrize("case", SWEEP_CASES, ids=lambda case: case.label)
def test_invariants_hold_for_every_scheduler_and_workload(
    models: ModuleType,
    schedulers: ModuleType,
    engine: ModuleType,
    workloads: ModuleType,
    case: SweepCase,
) -> None:
    """Criterion 9: criteria 2 to 7 (and 8) hold on every run of the sweep."""
    config = models.SimulationConfig(
        elevators=case.elevators,
        floors=case.floors,
        capacity=case.capacity,
        stop_ticks=case.stop_ticks,
    )

    for workload_name in WORKLOAD_NAMES:
        requests = workloads.generate_workload(
            workload_name,
            passengers=case.passengers,
            floors=case.floors,
            window=case.window,
            seed=case.workload_seed,
        )
        for scheduler_name in SCHEDULER_NAMES:
            context = f"{case.label}/{workload_name}/{scheduler_name}"
            recorder = RecordingScheduler(schedulers.make_scheduler(scheduler_name))

            result = engine.run_simulation(requests, config, recorder)

            assert_result_invariants(requests, config, result, context)
            chosen = {call.passenger_id: call.chosen_car for call in recorder.calls}
            observed = {p.passenger_id: p.car for p in result.passengers}
            assert observed == chosen, f"{context}: car differs from scheduler choice"
