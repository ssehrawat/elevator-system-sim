"""Unit tests for elevator_sim.engine: tick order, limits and bad input."""

from __future__ import annotations

import itertools
from collections.abc import Sequence

import pytest

from elevator_sim.car import Car, SimulationStalledError
from elevator_sim.engine import run_simulation
from elevator_sim.models import Request, SimulationConfig, SimulationResult
from elevator_sim.schedulers import RoundRobinScheduler

ONE_CAR = SimulationConfig(elevators=1, floors=5)


class CallLog:
    """Scheduler that always picks car 0 and remembers what it was shown."""

    def __init__(self) -> None:
        """Start with no calls."""
        self.seen: list[tuple[str, tuple[int, ...]]] = []

    def assign(self, request: Request, cars: Sequence[Car]) -> int:
        """Record the request id and the car floors, then choose car 0."""
        self.seen.append((request.passenger_id, tuple(car.floor for car in cars)))
        return 0


def test_passenger_whose_car_is_at_their_floor_waits_zero_ticks() -> None:
    """Assignment happens before service in the same tick."""
    result = run_simulation([Request(3, "p", 1, 2)], ONE_CAR)

    assert result.passengers[0].wait_time == 0
    assert result.passengers[0].board_time == 3


def test_scheduler_sees_cars_where_they_are_at_release() -> None:
    """At tick 2 the car serving the first passenger has moved two floors."""
    log = CallLog()

    run_simulation([Request(0, "a", 1, 5), Request(2, "b", 4, 1)], ONE_CAR, log)

    assert log.seen == [("a", (1,)), ("b", (3,))]


def test_stable_release_order_for_equal_times() -> None:
    """Equal times keep input order, both for the scheduler and the result."""
    log = CallLog()
    requests = [Request(1, "z", 1, 2), Request(0, "y", 2, 1), Request(1, "x", 3, 1)]

    result = run_simulation(requests, ONE_CAR, log)

    assert [passenger_id for passenger_id, _ in log.seen] == ["y", "z", "x"]
    assert [p.passenger_id for p in result.passengers] == ["y", "z", "x"]


def test_default_limit_counts_from_the_last_request_time() -> None:
    """A request at tick 100 is served even though 100 exceeds the bare bound."""
    result = run_simulation([Request(100, "late", 1, 3)], ONE_CAR)

    assert result.final_tick == 102


def test_max_ticks_zero_allows_only_an_empty_run() -> None:
    """Tick 0 is processed; any work beyond it stalls."""
    assert run_simulation([], ONE_CAR, max_ticks=0).final_tick == 0
    with pytest.raises(SimulationStalledError, match="tick 0"):
        run_simulation([Request(0, "a", 1, 2)], ONE_CAR, max_ticks=0)


def test_input_sequence_is_not_modified() -> None:
    """Sorting by time happens on a copy of the caller's list."""
    requests = [Request(5, "b", 2, 1), Request(0, "a", 1, 2)]

    run_simulation(requests, ONE_CAR)

    assert [request.passenger_id for request in requests] == ["b", "a"]


def test_top_and_bottom_floor_trips() -> None:
    """A full-height trip in each direction stays inside the building."""
    config = SimulationConfig(elevators=1, floors=3)
    result = run_simulation([Request(0, "up", 1, 3), Request(0, "down", 3, 1)], config)

    assert [row[0] for row in result.positions] == [1, 2, 3, 2, 1]


def test_round_robin_with_more_cars_than_requests_leaves_cars_idle() -> None:
    """Unused cars stay at floor 1 for the whole run."""
    config = SimulationConfig(elevators=3, floors=4)

    result = run_simulation([Request(0, "a", 1, 4)], config, RoundRobinScheduler())

    assert {row[1:] for row in result.positions} == {(1, 1)}


def test_invalid_request_error_lists_problems_in_input_order() -> None:
    """Both problems appear, separated, after the fixed prefix."""
    requests = [Request(0, "b", 9, 1), Request(0, "a", 2, 2)]

    with pytest.raises(ValueError, match=r"^invalid requests: ") as raised:
        run_simulation(requests, ONE_CAR)

    assert str(raised.value) == (
        "invalid requests: b: source floor 9 is outside 1..5; "
        "a: source and dest are the same floor: 2"
    )


def test_duplicate_of_an_invalid_request_is_not_reported_twice() -> None:
    """Only earlier valid requests count when looking for duplicate ids."""
    requests = [Request(-1, "a", 1, 2), Request(0, "a", 1, 2)]

    with pytest.raises(ValueError, match="time is negative") as raised:
        run_simulation(requests, ONE_CAR)

    assert "duplicate" not in str(raised.value)


class FixedAnswer:
    """Scheduler that returns one preset value, whatever its type."""

    def __init__(self, answer: object) -> None:
        """Remember the value to return."""
        self.answer = answer

    def assign(self, request: Request, cars: Sequence[Car]) -> int:
        """Return the preset value unchecked."""
        return self.answer  # type: ignore[return-value]


@pytest.mark.parametrize(
    ("answer", "shown"),
    [(1, "1"), (-1, "-1"), (True, "True"), (0.0, "0.0"), ("0", "'0'")],
)
def test_scheduler_answer_must_be_an_int_car_number(answer: object, shown: str) -> None:
    """Out-of-range numbers, booleans, floats and strings are all refused."""
    expected = rf"car {shown} for a; valid cars are 0\.\.0"

    with pytest.raises(ValueError, match=expected):
        run_simulation([Request(0, "a", 1, 2)], ONE_CAR, FixedAnswer(answer))


def test_non_integer_request_time_is_invalid_not_a_stall() -> None:
    """A fractional time is rejected up front instead of never being released."""
    with pytest.raises(ValueError, match=r"a: time is not an integer: 0\.5"):
        run_simulation([Request(0.5, "a", 1, 2)], ONE_CAR)  # type: ignore[arg-type]


class TamperingScheduler:
    """Moves and loads every car it is shown, then answers car 0."""

    def assign(self, request: Request, cars: Sequence[Car]) -> int:
        """Corrupt the received cars before answering."""
        for car in cars:
            car.assign(Request(0, "ghost", 1, 5))
            car.serve_floor()
            car.move()
        return 0


def test_scheduler_tampering_with_its_cars_changes_nothing() -> None:
    """The engine hands out copies, so the run equals a plain car-0 run."""
    config = SimulationConfig(elevators=2, floors=6, stop_ticks=1)
    requests = [Request(0, "a", 2, 6), Request(3, "b", 5, 1), Request(4, "c", 1, 3)]

    tampered = run_simulation(requests, config, TamperingScheduler())

    assert tampered == run_simulation(requests, config, FixedAnswer(0))


@pytest.mark.parametrize("answer", [True, False])
def test_boolean_answer_is_refused_even_when_its_number_is_a_car(answer: bool) -> None:
    """With two cars, True and False equal 1 and 0 but are still not car numbers."""
    two_cars = SimulationConfig(elevators=2, floors=5)

    with pytest.raises(ValueError, match=rf"car {answer} for a; valid cars are 0\.\.1"):
        run_simulation([Request(0, "a", 1, 2)], two_cars, FixedAnswer(answer))


def test_max_ticks_boundary_on_a_later_finish() -> None:
    """A run finishing at tick 4 needs max_ticks 4; 3 stalls."""
    requests = [Request(2, "a", 1, 3)]

    assert run_simulation(requests, ONE_CAR, max_ticks=4).final_tick == 4
    with pytest.raises(SimulationStalledError, match="tick 3"):
        run_simulation(requests, ONE_CAR, max_ticks=3)


def test_duplicate_id_message_names_the_passenger() -> None:
    """The second use of an id is reported as ``{id}: duplicate passenger id``."""
    requests = [Request(0, "twin", 1, 2), Request(1, "twin", 2, 3)]

    with pytest.raises(
        ValueError, match=r"^invalid requests: twin: duplicate passenger id$"
    ):
        run_simulation(requests, ONE_CAR)


def trips(result: SimulationResult) -> list[tuple[str, int, int]]:
    """Each passenger's id, board tick and drop tick, in release order."""
    return [(p.passenger_id, p.board_time, p.drop_time) for p in result.passengers]


def test_opposite_calls_at_one_floor_go_oldest_first() -> None:
    """An idle car at floor 5 gets an up and a down call in the same tick.

    It takes the direction of the one released first, carries them, and only
    then returns for the other. Hand-worked from the service rules.
    """
    warm_up = Request(0, "warm", 1, 5)
    up_call, down_call = Request(6, "up", 5, 9), Request(6, "down", 5, 1)
    ten_floors = SimulationConfig(elevators=1, floors=10)

    up_first = run_simulation([warm_up, up_call, down_call], ten_floors)
    down_first = run_simulation([warm_up, down_call, up_call], ten_floors)

    assert trips(up_first) == [("warm", 0, 4), ("up", 6, 10), ("down", 14, 18)]
    assert trips(down_first) == [("warm", 0, 4), ("down", 6, 10), ("up", 14, 18)]


def test_two_floor_building_with_two_stop_ticks() -> None:
    """Each event holds the car two extra ticks; it reverses and boards at floor 2.

    a boards at tick 0 and the car leaves floor 1 during tick 2; at floor 2
    (tick 3) a alights and b boards; the car leaves during tick 5.
    """
    config = SimulationConfig(elevators=1, floors=2, stop_ticks=2)

    result = run_simulation([Request(0, "a", 1, 2), Request(0, "b", 2, 1)], config)

    assert trips(result) == [("a", 0, 3), ("b", 3, 6)]
    assert [row[0] for row in result.positions] == [1, 1, 1, 2, 2, 2, 1]


def test_capacity_one_car_boards_a_crowd_in_release_order() -> None:
    """Twelve riders released together at floor 1 board one at a time, oldest first.

    Each later rider boards no earlier than the previous one is dropped, so
    the one seat is never shared and nobody jumps the queue.
    """
    crowd_size = 12
    config = SimulationConfig(elevators=1, floors=8, capacity=1)
    crowd = [
        Request(0, f"p{number}", 1, 2 + number % 7) for number in range(crowd_size)
    ]

    result = run_simulation(crowd, config)

    board_order = sorted(result.passengers, key=lambda p: p.board_time)
    assert [p.passenger_id for p in board_order] == [r.passenger_id for r in crowd]
    for earlier, later in itertools.pairwise(board_order):
        assert later.board_time >= earlier.drop_time
