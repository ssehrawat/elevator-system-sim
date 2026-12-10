---
id: PLAN-002
date: 2026-12-06
status: implemented
type: refactoring
mode: lightweight
oracle: machine-derived
summary: Rename two vague local variables and replace repeated literals with named constants; no behaviour change.
---

## Task

Fix the two blockers of the code review of PLAN-001: a local variable named `result` that lives longer than three lines in `cli.py` and `compare.py`, and literals in `workloads.py` and `car.py` that repeat values the package already names. Behaviour, output text and public interfaces stay exactly as they are.

## Approach

- `src/elevator_sim/cli.py` and `src/elevator_sim/compare.py`: rename the local `result = run_simulation(...)` to `simulation`. The parameter `result` of `stats.summarize` is fixed by PLAN-001 Interfaces and is not touched.
- `src/elevator_sim/workloads.py`:
  - Define `UP_PEAK = "up-peak"`, `DOWN_PEAK = "down-peak"`, `INTER_FLOOR = "inter-floor"` and build `WORKLOAD_NAMES = (UP_PEAK, DOWN_PEAK, INTER_FLOOR)` from them, in that order. `_draw_trip` compares against the constants.
  - Define `MIN_WINDOW = 1` here, because `workloads` is the lower module (`compare` imports `workloads`; the reverse would be an import cycle).
  - The range check uses `models.MIN_FLOORS` and `MIN_WINDOW`, and the error message is built from them. Its text does not change.
  - The passenger check stays `passengers < 0`: the generator accepts an empty workload, while the comparison needs at least one passenger, so `compare.MIN_PASSENGERS` is a different rule and stays in `compare`.
- `src/elevator_sim/compare.py`: import `MIN_WINDOW` from `workloads` in place of its own assignment. `compare.MIN_WINDOW` stays importable, so `cli.py` needs no change for it.
- `src/elevator_sim/car.py`: the `Car` constructor default becomes `floor: int = LOWEST_FLOOR`, imported from `models`.
- Module docstrings' `Exports:` lines are updated where a name is added or moved.

Out of scope: the review's should-fix items and nits.

## Acceptance Criteria

1. Every PLAN-001 acceptance test still passes: `python -m pytest tests/acceptance -q` exits 0.
2. `elevator_sim.workloads` exposes `UP_PEAK == "up-peak"`, `DOWN_PEAK == "down-peak"`, `INTER_FLOOR == "inter-floor"` and `MIN_WINDOW == 1`, and `WORKLOAD_NAMES == (UP_PEAK, DOWN_PEAK, INTER_FLOOR)`.
3. `MIN_WINDOW` has one definition: `elevator_sim.compare.MIN_WINDOW == elevator_sim.workloads.MIN_WINDOW`, and `compare.py` contains no assignment to `MIN_WINDOW`.
4. `Car(0, 10, 0).floor == elevator_sim.models.LOWEST_FLOOR`, and `car.py` contains no literal default for the `floor` parameter.
5. No function in `src/elevator_sim/cli.py` or `src/elevator_sim/compare.py` assigns a local variable named `result`.
6. The error message of WE-2 is unchanged.
7. `python -m ruff check .` and `python -m mypy --strict src` report no problems.

## Worked Examples

- WE-1 (behaviour preserved, same as PLAN-001 WE-16): `python -m elevator_sim run examples/sample_requests.csv --passenger-log passengers.csv` exits 0 and prints exactly:

  ```
  Scheduler: cost
  Building: elevators 4, floors 51, capacity 10, stop ticks 0
  Passengers served: 3
  Simulation length: 50 ticks (log rows: 51)
  Wait time: min 0, max 19, avg 6.33, median 0.00, p95 19
  Total time: min 36, max 50, avg 41.33, median 38.00, p95 50
  Served per elevator: elevator_0=2, elevator_1=1, elevator_2=0, elevator_3=0
  Positions log: positions.csv
  Passenger log: passengers.csv
  ```

- WE-2: `generate_workload("up-peak", passengers=1, floors=1, window=1, seed=0)` raises `ValueError` with the message `need passengers >= 0, floors >= 2 and window >= 1; got 1, 1 and 1`.
- WE-3: `python -m elevator_sim compare` prints, as its first data row, `| up-peak     | 0          | cost        |    26.94 |       48 |       57 |     52.48 |        86 |        97 |`.
- WE-4: `from elevator_sim.workloads import WORKLOAD_NAMES` gives `("up-peak", "down-peak", "inter-floor")`.

## Affected Components

- src/elevator_sim/cli.py
- src/elevator_sim/compare.py
- src/elevator_sim/workloads.py
- src/elevator_sim/car.py

## Acceptance Tests

- Run: `python -m pytest tests/acceptance -q`
- Files:
  - tests/acceptance/test_acceptance_plan002_refactor.py
