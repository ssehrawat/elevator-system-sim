"""Unit tests for elevator_sim.car: service rules, dwell counter and copies."""

from __future__ import annotations

from elevator_sim.car import Car, completion_tick_bound
from elevator_sim.models import Direction, Request


def make_car(floor: int = 1, capacity: int = 10, stop_ticks: int = 0) -> Car:
    """Return car 0 with the given state."""
    return Car(0, capacity, stop_ticks, floor=floor)


def ride(passenger_id: str, source: int, dest: int) -> Request:
    """Return a request released at tick 0."""
    return Request(0, passenger_id, source, dest)


def advance(car: Car, ticks: int) -> list[int]:
    """Serve and move ``ticks`` times; return the floor after each move."""
    floors: list[int] = []
    for _ in range(ticks):
        car.serve_floor()
        car.move()
        floors.append(car.floor)
    return floors


def test_new_car_is_idle_and_empty() -> None:
    """A car starts with no direction, riders or waiting passengers."""
    car = make_car()

    assert car.direction is Direction.IDLE
    assert (car.riders, car.waiting, car.has_work) == ((), (), False)


def test_idle_car_without_work_stays_put() -> None:
    """Serving and moving an idle, empty car changes nothing."""
    car = make_car(floor=4)

    assert advance(car, 3) == [4, 4, 4]
    assert car.direction is Direction.IDLE


def test_idle_car_boards_passenger_at_its_floor_in_their_direction() -> None:
    """An idle car takes the direction of the oldest passenger standing there."""
    car = make_car(floor=5)
    car.assign(ride("down", 5, 2))

    service = car.serve_floor()

    assert car.direction is Direction.DOWN
    assert [request.passenger_id for request in service.boarded] == ["down"]


def test_idle_car_heads_toward_oldest_source_elsewhere() -> None:
    """With the oldest passenger below, the idle car goes down."""
    car = make_car(floor=5)
    car.assign(ride("below", 2, 9))
    car.assign(ride("above", 8, 9))

    car.serve_floor()

    assert car.direction is Direction.DOWN


def test_idle_car_follows_oldest_passenger_not_nearest() -> None:
    """The oldest source is 4 floors below, a newer one 2 above: go down."""
    car = make_car(floor=5)
    car.assign(Request(0, "old", 1, 3))
    car.assign(Request(0, "new", 7, 9))

    car.serve_floor()

    assert car.direction is Direction.DOWN


def test_reversal_and_boarding_in_the_same_tick() -> None:
    """At the top of its work the car turns and boards a downward passenger."""
    car = make_car(floor=1)
    car.assign(ride("up", 1, 4))
    car.assign(ride("down", 4, 2))
    advance(car, 3)

    service = car.serve_floor()

    assert car.direction is Direction.DOWN
    assert [r.passenger_id for r in service.alighted] == ["up"]
    assert [r.passenger_id for r in service.boarded] == ["down"]


def test_full_car_passes_waiting_passenger_without_stopping() -> None:
    """No boarding and no alighting means no dwell, even with stop ticks."""
    car = make_car(capacity=1, stop_ticks=3)
    car.assign(ride("rider", 1, 5))
    car.serve_floor()
    advance(car, 3)
    car.assign(ride("left", 2, 4))
    assert car.floor == 1

    floors = advance(car, 3)

    assert floors == [2, 3, 4]
    assert [r.passenger_id for r in car.waiting] == ["left"]


def test_alighting_alone_starts_the_dwell() -> None:
    """A drop-off with nobody boarding still holds the car for stop ticks."""
    car = make_car(stop_ticks=1)
    car.assign(ride("a", 1, 2))
    car.assign(ride("b", 1, 4))

    assert advance(car, 6) == [1, 2, 2, 3, 4, 4]


def test_moving_car_keeps_direction_while_work_lies_ahead() -> None:
    """A rider's destination ahead keeps the car going."""
    car = make_car(floor=1)
    car.assign(ride("a", 1, 4))

    assert advance(car, 3) == [2, 3, 4]


def test_moving_car_reverses_when_nothing_lies_ahead() -> None:
    """After dropping its last rider up top, the car turns for a call below."""
    car = make_car(floor=2)
    car.assign(ride("a", 2, 3))
    car.assign(ride("b", 1, 2))

    floors = advance(car, 3)

    assert floors == [3, 2, 1]
    assert car.direction is Direction.DOWN


def test_waiting_passenger_at_floor_going_the_car_way_is_work_ahead() -> None:
    """At an end of its sweep, a same-way passenger at this floor keeps it going."""
    car = make_car(floor=1)
    car.assign(ride("a", 1, 3))
    advance(car, 2)
    car.assign(ride("b", 3, 5))

    service = car.serve_floor()

    assert car.direction is Direction.UP
    assert [request.passenger_id for request in service.boarded] == ["b"]


def test_car_does_not_board_passenger_going_the_other_way() -> None:
    """A rider going up leaves a downward passenger waiting at the same floor."""
    car = make_car(floor=1)
    car.assign(ride("up", 1, 5))
    car.assign(ride("down", 3, 1))
    advance(car, 2)

    service = car.serve_floor()

    assert service.boarded == ()
    assert [request.passenger_id for request in car.waiting] == ["down"]


def test_boarding_is_first_come_first_served_up_to_capacity() -> None:
    """The two oldest board a two-seat car; the third keeps waiting for it."""
    car = make_car(capacity=2)
    for passenger_id in ("first", "second", "third"):
        car.assign(ride(passenger_id, 1, 5))

    service = car.serve_floor()

    assert [request.passenger_id for request in service.boarded] == ["first", "second"]
    assert [request.passenger_id for request in car.waiting] == ["third"]


def test_alighting_frees_capacity_for_boarding_in_the_same_tick() -> None:
    """A full car drops a rider and boards a waiting passenger at once."""
    car = make_car(capacity=1)
    car.assign(ride("a", 1, 3))
    advance(car, 2)
    car.assign(ride("b", 3, 6))

    service = car.serve_floor()

    assert [request.passenger_id for request in service.alighted] == ["a"]
    assert [request.passenger_id for request in service.boarded] == ["b"]


def test_dwell_holds_car_for_stop_ticks_after_service() -> None:
    """With stop ticks 2, a car that boards at floor 1 leaves on the third move."""
    car = make_car(stop_ticks=2)
    car.assign(ride("a", 1, 3))

    assert advance(car, 4) == [1, 1, 2, 3]


def test_boarding_during_dwell_restarts_the_counter() -> None:
    """A passenger boarding mid-stop gives the car a fresh full stop."""
    car = make_car(stop_ticks=2)
    car.assign(ride("a", 1, 5))
    car.serve_floor()
    car.move()
    car.assign(ride("b", 1, 4))

    assert advance(car, 3) == [1, 1, 2]


def test_copy_is_independent_of_the_original() -> None:
    """Changing a copy leaves the original car exactly as it was."""
    car = make_car(stop_ticks=1)
    car.assign(ride("a", 1, 4))
    twin = car.copy()

    twin.assign(ride("b", 2, 3))
    advance(twin, 3)

    assert (car.floor, car.direction, car.riders) == (1, Direction.IDLE, ())
    assert [request.passenger_id for request in car.waiting] == ["a"]
    assert (twin.index, twin.capacity, twin.stop_ticks) == (0, 10, 1)


def test_copy_preserves_dwell_counter() -> None:
    """A copy taken mid-stop stays put for the rest of that stop."""
    car = make_car(stop_ticks=3)
    car.assign(ride("a", 1, 2))
    car.serve_floor()
    car.move()

    assert advance(car.copy(), 3) == [1, 1, 2]


def test_completion_tick_bound_formula() -> None:
    """Two events per passenger, each at most span plus stop ticks apart."""
    assert completion_tick_bound(0, 50, 0) == 0
    assert completion_tick_bound(3, 50, 0) == 300
    assert completion_tick_bound(2, 9, 1) == 41
