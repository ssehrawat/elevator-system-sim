"""Shared helpers and plan data for the PLAN-001 acceptance tests.

Key exports:

- ``REPO_ROOT``, ``SOURCE_DIR``, ``SAMPLE_REQUESTS_PATH``: repository locations.
- ``WE1_ROWS`` and ``we1_full_positions``: the WE-1 input and the complete
  positions log that WE-16 describes for it.
- ``build_requests``: turns ``(time, id, source, dest)`` rows into requests.
- ``outcome_table``: reduces a result to ``(id, car, board, drop)`` tuples.
- ``positions_as_tuples``: the positions log as a list of tuples.
- ``assert_result_invariants``: checks acceptance criteria 2 to 7 on one run.
- ``RecordingScheduler``: wraps a scheduler and records every ``assign`` call.
- ``run_cli``: runs ``cli.main`` in-process and captures status and output.
- ``subprocess_env``: an environment in which ``python -m elevator_sim`` works.

Every expected value in this module is copied from the plan
``docs/plans/PLAN-001-elevator-system-simulation.md``.
"""

from __future__ import annotations

import contextlib
import io
import itertools
import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SOURCE_DIR = REPO_ROOT / "src"
PACKAGE_DIR = SOURCE_DIR / "elevator_sim"
SAMPLE_REQUESTS_PATH = REPO_ROOT / "examples" / "sample_requests.csv"

REQUEST_HEADER = "time,id,source,dest"

RequestRow = tuple[int, str, int, int]
Outcome = tuple[str, int, int, int]

# WE-1 input, in the order the plan lists it.
WE1_ROWS: tuple[RequestRow, ...] = (
    (0, "passenger1", 1, 51),
    (0, "passenger2", 1, 37),
    (10, "passenger3", 20, 1),
)
WE1_FINAL_TICK = 50


def we1_car1_floor(tick: int) -> int:
    """Return car 1's floor at ``tick`` in the WE-1 run, as WE-16 states it."""
    if tick <= 10:
        return 1
    if tick <= 29:
        return tick - 9
    if tick <= 48:
        return 49 - tick
    return 1


def we1_full_positions() -> list[tuple[int, int, int, int]]:
    """Return all 51 positions rows of the WE-1 run, as described in WE-16."""
    return [
        (tick + 1, we1_car1_floor(tick), 1, 1) for tick in range(WE1_FINAL_TICK + 1)
    ]


def build_requests(models: ModuleType, rows: Sequence[RequestRow]) -> list[Any]:
    """Build ``Request`` objects from ``(time, id, source, dest)`` rows."""
    return [
        models.Request(time=time, passenger_id=passenger_id, source=source, dest=dest)
        for time, passenger_id, source, dest in rows
    ]


def outcome_table(result: Any) -> list[Outcome]:
    """Reduce a result to ``(id, car, board_time, drop_time)`` in result order."""
    return [
        (
            passenger.passenger_id,
            passenger.car,
            passenger.board_time,
            passenger.drop_time,
        )
        for passenger in result.passengers
    ]


def positions_as_tuples(result: Any) -> list[tuple[int, ...]]:
    """Return the positions log of a result as a list of tuples of floors."""
    return [tuple(row) for row in result.positions]


def _assert_positions_shape(config: Any, result: Any, context: str) -> None:
    """Criteria 2 and 3: one row per tick, one-floor steps, floors in range."""
    positions = positions_as_tuples(result)
    assert len(positions) == result.final_tick + 1, f"{context}: row count"
    for tick, row in enumerate(positions):
        assert len(row) == config.elevators, f"{context}: row {tick} width"
        for car, floor in enumerate(row):
            assert 1 <= floor <= config.floors, f"{context}: car {car} at t={tick}"
    for tick in range(1, len(positions)):
        for car in range(config.elevators):
            step = abs(positions[tick][car] - positions[tick - 1][car])
            assert step <= 1, f"{context}: car {car} jumped at t={tick}"


def _assert_capacity_respected(config: Any, result: Any, context: str) -> None:
    """Criterion 4: riders aboard a car never exceed capacity at any tick."""
    tick_count = result.final_tick + 1
    for car in range(config.elevators):
        occupancy_change = [0] * (tick_count + 1)
        for passenger in result.passengers:
            if passenger.car == car:
                occupancy_change[passenger.board_time] += 1
                occupancy_change[passenger.drop_time] -= 1
        aboard = 0
        for tick in range(tick_count):
            aboard += occupancy_change[tick]
            assert aboard <= config.capacity, f"{context}: car {car} at t={tick}"


def _assert_passenger_journeys(
    requests: Sequence[Any], config: Any, result: Any, context: str
) -> None:
    """Criteria 5, 6 and 7 for every passenger of one run."""
    positions = positions_as_tuples(result)
    requests_by_id = {request.passenger_id: request for request in requests}
    reported_ids = [passenger.passenger_id for passenger in result.passengers]
    assert sorted(reported_ids) == sorted(requests_by_id), f"{context}: passengers"
    for passenger in result.passengers:
        request = requests_by_id[passenger.passenger_id]
        label = f"{context}: {passenger.passenger_id}"
        assert passenger.request_time == request.time, label
        assert 0 <= passenger.car < config.elevators, label
        assert passenger.board_time >= passenger.request_time, label
        assert passenger.drop_time > passenger.board_time, label
        assert passenger.drop_time <= result.final_tick, label
        assert positions[passenger.board_time][passenger.car] == request.source, label
        assert positions[passenger.drop_time][passenger.car] == request.dest, label
        distances = [
            abs(positions[tick][passenger.car] - request.dest)
            for tick in range(passenger.board_time, passenger.drop_time + 1)
        ]
        for earlier, later in itertools.pairwise(distances):
            assert later <= earlier, f"{label}: moved away from destination"
        assert passenger.total_time >= abs(request.dest - request.source), label


def assert_result_invariants(
    requests: Sequence[Any], config: Any, result: Any, context: str = "run"
) -> None:
    """Assert acceptance criteria 2 to 7 on one simulation result.

    ``context`` is prefixed to every failure message so a failing sweep case
    names its configuration, workload and scheduler.
    """
    _assert_positions_shape(config, result, context)
    _assert_capacity_respected(config, result, context)
    _assert_passenger_journeys(requests, config, result, context)


@dataclass(frozen=True)
class AssignCall:
    """One observed ``Scheduler.assign`` call."""

    passenger_id: str
    car_indices: tuple[int, ...]
    chosen_car: int


@dataclass
class RecordingScheduler:
    """Scheduler wrapper that records each call and the car it returned."""

    inner: Any
    calls: list[AssignCall] = field(default_factory=list)

    def assign(self, request: Any, cars: Sequence[Any]) -> int:
        """Delegate to the wrapped scheduler and record the call."""
        car_indices = tuple(car.index for car in cars)
        chosen_car = self.inner.assign(request, cars)
        self.calls.append(AssignCall(request.passenger_id, car_indices, chosen_car))
        return int(chosen_car)


@dataclass(frozen=True)
class CliOutcome:
    """Exit status and captured text of one in-process ``main`` call."""

    status: int
    stdout: str
    stderr: str


def _status_from_exit(exit_signal: SystemExit) -> int:
    """Translate a ``SystemExit`` into the process exit status it stands for."""
    if exit_signal.code is None:
        return 0
    if isinstance(exit_signal.code, int):
        return exit_signal.code
    return 1


def run_cli(cli: ModuleType, argv: Sequence[str]) -> CliOutcome:
    """Run ``cli.main(argv)`` in-process and capture its status and output.

    WHY: the plan lets usage errors leave ``main`` as ``SystemExit(2)`` raised
    by argparse while other outcomes are returned, so both paths are folded
    into one exit status, exactly as the shell would see it.
    """
    stdout_buffer = io.StringIO()
    stderr_buffer = io.StringIO()
    with (
        contextlib.redirect_stdout(stdout_buffer),
        contextlib.redirect_stderr(stderr_buffer),
    ):
        try:
            status = cli.main(list(argv))
        except SystemExit as exit_signal:
            status = _status_from_exit(exit_signal)
    return CliOutcome(status, stdout_buffer.getvalue(), stderr_buffer.getvalue())


def subprocess_env() -> dict[str, str]:
    """Return an environment where ``python -m elevator_sim`` imports ``src``."""
    env = dict(os.environ)
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = (
        str(SOURCE_DIR) if not existing else f"{SOURCE_DIR}{os.pathsep}{existing}"
    )
    return env
