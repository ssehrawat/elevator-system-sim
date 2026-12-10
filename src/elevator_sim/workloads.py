"""Seeded synthetic traffic for comparing schedulers.

Each workload draws from its own ``random.Random(seed)``, so every number the
comparison prints can be regenerated, and every scheduler faces identical
traffic.

- ``up-peak``: each trip is, with probability 0.9, from floor 1 to a random
  upper floor (morning arrivals), otherwise an inter-floor trip.
- ``down-peak``: each trip is, with probability 0.9, from a random upper
  floor to floor 1 (evening departures), otherwise an inter-floor trip.
- ``inter-floor``: every ordered pair of distinct floors is equally likely.

Exports: generate_workload, WORKLOAD_NAMES, UP_PEAK, DOWN_PEAK, INTER_FLOOR,
MIN_WINDOW.
"""

from __future__ import annotations

import random

from elevator_sim.models import LOWEST_FLOOR, MIN_FLOORS, Request

UP_PEAK = "up-peak"
DOWN_PEAK = "down-peak"
INTER_FLOOR = "inter-floor"
WORKLOAD_NAMES = (UP_PEAK, DOWN_PEAK, INTER_FLOOR)
PEAK_SHARE = 0.9
# WHY 1: a release time is drawn from 0..window-1, which needs one tick.
MIN_WINDOW = 1


def generate_workload(
    name: str, *, passengers: int, floors: int, window: int, seed: int
) -> list[Request]:
    """Return ``passengers`` valid requests with ids p0, p1, ..., sorted by time.

    Passenger ``i`` draws a release time in ``0..window-1``, then a trip.
    Raises ValueError for an unknown name, a negative passenger count, fewer
    than 2 floors or a window under 1.
    """
    if name not in WORKLOAD_NAMES:
        raise ValueError(
            f"unknown workload {name!r}; choose one of {', '.join(WORKLOAD_NAMES)}"
        )
    if passengers < 0 or floors < MIN_FLOORS or window < MIN_WINDOW:
        raise ValueError(
            f"need passengers >= 0, floors >= {MIN_FLOORS} and "
            f"window >= {MIN_WINDOW}; got {passengers}, {floors} and {window}"
        )
    rng = random.Random(seed)
    requests: list[Request] = []
    for index in range(passengers):
        time = rng.randrange(window)
        source, dest = _draw_trip(name, rng, floors)
        requests.append(Request(time, f"p{index}", source, dest))
    # WHY a stable sort: equal times keep their draw order, so ids stay readable.
    return sorted(requests, key=lambda request: request.time)


def _draw_trip(name: str, rng: random.Random, floors: int) -> tuple[int, int]:
    """Draw one (source, dest) pair for the named workload.

    Peak workloads draw one extra number first to decide between a lobby trip
    and an inter-floor trip.
    """
    if name == INTER_FLOOR or rng.random() >= PEAK_SHARE:
        return _draw_inter_floor_trip(rng, floors)
    upper_floor = rng.randint(LOWEST_FLOOR + 1, floors)
    if name == UP_PEAK:
        return LOWEST_FLOOR, upper_floor
    return upper_floor, LOWEST_FLOOR


def _draw_inter_floor_trip(rng: random.Random, floors: int) -> tuple[int, int]:
    """Draw a uniformly random pair of distinct floors.

    WHY shift instead of redraw: drawing the destination from ``floors - 1``
    values and skipping the source keeps every other floor equally likely
    with a fixed number of draws, so the random stream stays aligned.
    """
    source = rng.randint(LOWEST_FLOOR, floors)
    dest = rng.randint(LOWEST_FLOOR, floors - 1)
    if dest >= source:
        dest += 1
    return source, dest
