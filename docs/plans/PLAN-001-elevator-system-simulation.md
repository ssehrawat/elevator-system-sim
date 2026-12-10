---
id: PLAN-001
date: 2026-12-06
status: implemented
type: feature
mode: manual
oracle: human-verified
summary: Discrete-time destination-dispatch elevator simulator in standard-library Python with a simulate-forward cost-based scheduler, two baseline schedulers, fail-fast CSV validation, and a seeded scheduler comparison.
---

## Review in 5 minutes

**What gets built.** A standard-library Python package, `elevator_sim`, that simulates elevator cars one tick at a time: a typed function takes the requests and a building configuration and returns every car's floor at every tick plus each passenger's car, board time and drop time. A command line wraps it: `run` reads the request CSV, writes the positions log and prints wait and total time statistics; `compare` runs three schedulers over seeded traffic and prints the table the README discusses. The three schedulers (cost-based by default, nearest car, round robin) share one car-movement implementation. Tests, CI, `README.md`, `CLAUDE.md` and `docs/architecture.md` are included; express elevators are not.

**Confirmed defaults.** 4 elevators, 51 floors, capacity 10, every car starts at floor 1, a stop costs 0 ticks.

**Decisions you are approving.** Everything agreed in the Q&A is carried over unchanged and listed with its reason in Key Decisions and Rationale. The rows below are the calls the planner made where the Q&A was silent.

| # | Decision | Choice | Why |
|---|----------|--------|-----|
| R1 | Start floor | Fixed at floor 1, not an option. | The specification does not ask for it to vary, and it is one less setting to maintain. |
| R2 | Idle car given several passengers at once | It heads for the oldest request first. | A deterministic rule is needed, and oldest-first matches the boarding rule. |
| R3 | A stop that costs N ticks | N ticks are counted from the last boarding or alighting at that floor; a full car that passes a floor does not stop. | One rule with no special cases. |
| R4 | Safety limit on ticks | Last request time + 2 x passengers x (floors - 1 + stop ticks) + stop ticks. | Each passenger causes one boarding and one alighting, and a car travels at most floors - 1 ticks between two such events, so exceeding the limit can only be a bug. |
| R5 | Statistics | p95 is the nearest-rank value; the median is the standard one. | Nearest rank is always a time a real passenger experienced and needs no interpolation rule. |
| R6 | Bad input lines | One reason per line, checks in a fixed order, exit status 1, nothing written. | "Every bad line and its reason" stays one line per problem row. |
| R7 | Library function | It validates requests too and raises `ValueError`. | A caller who skips the CSV loader must not be able to send a car to floor 99 of 51. |
| R8 | Comparison defaults | 300 passengers per workload over 900 ticks, seed 42, 90% of peak trips start or end at floor 1. | The planner's test model shows a busy but not saturated building at this load, and all 18 runs take seconds. |
| R9 | CI | GitHub Actions on Python 3.11: `ruff`, `mypy --strict`, `pytest` with the `plot` extra installed. | 3.11 is the supported minimum; a separate type-check step names type failures; CI is the one place the plot script can be tested. |

**Owner input still needed.** The real time spent, for the README. The owner adds it before publication; nobody else may invent it.

**Owner decisions recorded at approval (2026-12-06).**
1. matplotlib may be installed in the project's development environment to generate the README plot.
2. `docs/plans/` is published with the code. `CLAUDE.md` is not: it stays local and is listed in `.gitignore`.

## Worked Examples

### WE-1 Owner-accepted example (human-verified, verbatim)

```
Input
  time,id,source,dest
  0,passenger1,1,51
  0,passenger2,1,37
  10,passenger3,20,1

Config
  elevators=4  floors=51  capacity=10
  start floor=1  stop ticks=0

Expected per passenger
  id          car  board  drop  wait  total
  passenger1   0     0     50     0    50
  passenger2   0     0     36     0    36
  passenger3   1    29     48    19    38

Expected summary
  wait   min 0   max 19  avg 6.33
  total  min 36  max 50  avg 41.33

Positions log (one row per tick, from t=0)
  t=0   -> 1,1,1,1
  t=10  -> 11,1,1,1
  t=29  -> 30,20,1,1
  t=48  -> 49,1,1,1
  t=50  -> 51,1,1,1   (last row)
```

Scheduler for this example: the default cost-based scheduler. Ties between equally good cars go to the lowest car number (that is why passenger2 shares car 0 with passenger1 when stops are free, and why passenger3 gets car 1 rather than car 2 or 3).

Planner check: the rules in Interfaces reproduce every value above. The costs at tick 0 are 50 on every car, then 36 on car 0 and on car 1; at tick 10 they are 90 on car 0 and 38 on each idle car.

### Derived by the planner, confirmed by the owner in review (WE-2 to WE-16)

Each example below was worked by hand against the rules in Interfaces, cross-checked with a throwaway model that is not in this repository, and confirmed by the owner on 2026-12-06. Results are written `id: car, board, drop`. Positions are the floors of car 0, car 1 and so on. Unless stated: capacity 10, stop ticks 0, cost-based scheduler.

**The WE-1 input under other settings (default building).** Summary is wait min/max/avg, then total min/max/avg.

| ID | Setting | Result | Summary | Positions rows | Working |
|----|---------|--------|---------|----------------|---------|
| WE-2 | stop ticks 1 | passenger1: 0, 0, 51; passenger2: 1, 0, 37; passenger3: 2, 29, 49 | 0/19/6.33; 37/51/42.33 | t=1: 1,1,1,1; t=2: 2,2,1,1; t=10: 10,10,1,1; t=29: 29,29,20,1; t=30: 30,30,20,1; t=31: 31,31,19,1; t=38: 38,37,12,1; t=49: 49,37,1,1; t=51: 51,37,1,1 (last) | Boarding at tick 0 holds a car one tick, so it reaches floor f at tick f. Sharing car 0 would delay passenger1 one tick at floor 37 (cost 37 + 1 = 38); an idle car costs 37, so passenger2 takes car 1. For passenger3 the costs are 93 (car 0), 65 (car 1) and 39 (cars 2 and 3). |
| WE-3 | nearest car | passenger1: 0, 0, 50; passenger2: 0, 0, 36; passenger3: 0, 81, 100 | 0/71/23.67; 36/90/58.67 | t=10: 11,1,1,1; t=50: 51,1,1,1; t=81: 20,1,1,1; t=100: 1,1,1,1 (last) | At tick 10 car 0 is 9 floors from floor 20 and the idle cars are 19 away. Car 0 first carries its riders up to floor 51 (tick 50), then comes down 31 floors. |
| WE-4 | round robin | passenger1: 0, 0, 50; passenger2: 1, 0, 36; passenger3: 2, 29, 48 | 0/19/6.33; 36/50/41.33 | t=10: 11,11,1,1; t=29: 30,30,20,1; t=37: 38,37,12,1; t=48: 49,37,1,1; t=50: 51,37,1,1 (last) | Requests go to cars 0, 1 and 2 in turn. Car 2 is idle at floor 1, as car 1 was in WE-1. |

**Small buildings, one behaviour each.** Requests are CSV rows `time,id,source,dest`.

| ID | Behaviour | Building | Requests | Result | Positions from t=0 | Working |
|----|-----------|----------|----------|--------|--------------------|---------|
| WE-5 | First-come-first-served boarding and overflow | 1 elevator, 5 floors, capacity 2 | `0,a,1,5` `0,b,1,3` `0,c,1,4` | a: 0, 0, 4; b: 0, 0, 2; c: 0, 8, 11 | 1,2,3,4,5,4,3,2,1,2,3,4 | a and b fill the car. It drops them, returns to floor 1 at tick 8 and takes c. |
| WE-6 | The cost-based scheduler sees capacity | 2 elevators, 5 floors, capacity 2 | as WE-5 | a: 0, 0, 4; b: 0, 0, 2; c: 1, 0, 3 | (1,1) (2,2) (3,3) (4,4) (5,4) | On car 0, c would be left behind and dropped at tick 11 (cost 11). On car 1 the cost is 3. |
| WE-7 | Boarding only in the direction of travel | 1 elevator, 10 floors | `0,a,1,10` `2,b,5,2` `2,c,5,8` | a: 0, 0, 9; b: 0, 14, 17; c: 0, 4, 7 | 1,2,3,4,5,6,7,8,9,10,9,8,7,6,5,4,3,2 | At floor 5 (tick 4) the car is going up: c boards, and b waits until the car comes back at tick 14. |
| WE-8 | An idle car heads for its oldest request | 1 elevator, 5 floors | `0,a,1,3` `5,b,5,4` `5,c,1,2` | a: 0, 0, 2; b: 0, 7, 8; c: 0, 11, 12 | 1,2,3,3,3,3,4,5,4,3,2,1,2 | At tick 5 the idle car at floor 3 has b above and c below, and b was released first. |
| WE-9 | Requests far apart; idle cars stay; no gaps | 1 elevator, 5 floors | `0,a,1,3` `10,b,3,1` | a: 0, 0, 2; b: 0, 10, 12 | 1,2,3,3,3,3,3,3,3,3,3,2,1 | The car waits at floor 3 from tick 2 until b arrives at tick 10. |
| WE-10 | A stop costs ticks; boarding while stopped | 1 elevator, 5 floors, stop ticks 2 | `0,a,1,3` `1,b,1,2` | a: 0, 0, 7; b: 0, 1, 4 | 1,1,1,1,2,2,2,3 | b boards at tick 1 and restarts the two-tick stop. The car leaves floor 1 during tick 3 and floor 2 during tick 6. With stop ticks 0, a would be dropped at tick 2. |
| WE-11 | Two-floor building | 1 elevator, 2 floors | `0,a,1,2` `0,b,2,1` | a: 0, 0, 1; b: 0, 1, 2 | 1,2,1 | The car reverses at floor 2 and boards b there. The request `0,b,2,1` alone gives b: 0, 1, 2 and the same positions, ending exactly at the default tick limit of 2. |
| WE-12 | Empty request list | default | none | no passengers | 1,1,1,1 (one row) | The finish check passes at tick 0. `summarize` gives `wait=None`, `total=None`, `served_per_car=(0, 0, 0, 0)`. |

- **WE-13 Unsorted input.** The WE-1 rows given in the order passenger3, passenger1, passenger2 produce the same positions and per-passenger values as WE-1, and `result.passengers` lists passenger1, passenger2, passenger3.
- **WE-14 Statistics.** `compute_time_stats([0, 0, 19])` gives minimum 0, maximum 19, average 6.333..., median 0 and p95 19. `[7]` gives 7 for all five. `list(range(1, 21))` gives 1, 20, 10.5, 10.5 and p95 19, because the rank is `ceil(95 x 20 / 100) = 19`. `list(range(1, 101))` gives p95 95.
- **WE-15 Invalid file.** `python -m elevator_sim run bad_requests.csv --floors 5` on a file whose line 1 is the header and whose other lines are in the table below exits with status 1 and creates no log file. Stderr is `error: bad_requests.csv has 8 invalid line(s):` followed by eight lines of the form `  line 3: source and dest are the same floor: 3`, in line order. `parse_requests` raises `RequestFileError` with the same eight `(line, reason)` pairs.

| Line | Content | Reported reason |
|------|---------|-----------------|
| 2 | `0,p1,1,5` | valid |
| 3 | `0,p2,3,3` | `source and dest are the same floor: 3` |
| 4 | `1,p3,0,4` | `source floor 0 is outside 1..5` |
| 5 | `2,p1,2,4` | `duplicate passenger id 'p1' (first used on line 2)` |
| 6 | `-1,p4,1,2` | `time is negative: -1` |
| 7 | `1.5,p5,1,2` | `time is not an integer: '1.5'` |
| 8 | `3,p6,1` | `expected 4 columns, found 3` |
| 9 | `3,p7,1,2,9` | `expected 4 columns, found 5` |
| 10 | `4,,1,2` | `passenger id is empty` |

**WE-16 Output of `run`.** `python -m elevator_sim run examples/sample_requests.csv --passenger-log passengers.csv` prints exactly:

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

- `positions.csv` has the header `time,elevator_0,elevator_1,elevator_2,elevator_3` and 51 rows from `0,1,1,1,1` to `50,51,1,1,1`. In row t, car 0 is at `t + 1`; car 1 is at 1 up to t=10, at `t - 9` up to t=29, at `49 - t` up to t=48 and at 1 after; cars 2 and 3 are at 1.
- `passengers.csv` has the header `id,car,request_time,board_time,drop_time,wait_time,total_time` and the rows `passenger1,0,0,0,50,0,50`, `passenger2,0,0,0,36,0,36` and `passenger3,1,10,29,48,19,38`.
- On a header-only file the output is the first two lines, `Passengers served: 0`, `Simulation length: 0 ticks (log rows: 1)`, `No passengers: the request list is empty, so there are no wait or total times to report.` and the `Positions log:` line. The log holds the header and `0,1,1,1,1`.

## Context & Motivation

The repository holds only `.gitignore`. It will contain a discrete-time simulation of a destination-dispatch elevator system, built to a written specification that stays outside the repository. Out of Scope and Success Metrics set the boundaries of the build.

## Goals & Non-Goals

- Goal: deliver the build described in the review section, with WE-1 reproduced exactly and every requirement of the specification covered.
- Goal: keep it small and simple, which Success Metrics makes measurable.
- Non-goals are listed once, in Out of Scope.

## Key Decisions and Rationale

These are the design choices and the reason for each. Rows R1 to R9 of the review table belong to this list and are not repeated.

| # | Decision | Why |
|---|----------|-----|
| K1 | Plain tick loop; no tick is skipped. | The specification requires single-tick advancement, and the positions log needs a row per tick anyway. |
| K2 | Fixed order inside a tick: log, release and assign, alight and board, finish check, move. | Row t then means "where every car was at time t", a passenger whose car is already at their floor waits zero ticks, and one tick is exactly one floor. |
| K3 | A passenger is assigned once, at request time, and never reassigned. | That is destination dispatch as the specification defines it. |
| K4 | Cars keep their direction while there is work ahead and board only passengers going the same way (collective control, also called LOOK). | It is what real elevators do, it makes the serve-all guarantee provable, and a rider never moves away from their destination. |
| K5 | The default scheduler copies each car and runs the same movement code forward. | One source of truth for movement, so the estimate cannot drift from real behaviour; capacity, direction and stop time are covered with no extra formulas. It is a simplified form of the Estimated-Time-to-Destination dispatching real systems use. |
| K6 | Cost of a car is the increase in the summed total time of all its passengers. | Total time per passenger is the stated objective, and the increase includes the delay imposed on riders already assigned, not only the newcomer's trip. |
| K7 | Ties go to the lowest car number. | Output is deterministic and worked examples can be reproduced by hand. |
| K8 | A stop costs 0 ticks by default and `--stop-ticks` changes that. | Zero is the literal reading of "one tick = one floor"; the option exists because stop cost changes the best decision (WE-2). |
| K9 | The scheduler interface is `assign(request, cars)` and receives copies of the cars. | It is handed only the request released now and current car state, so look-ahead is impossible by construction, and a scheduler bug cannot corrupt the simulation. |
| K10 | Exactly three schedulers, two of them deliberately naive, and no registry or plugin system. | An interface is earned by three implementations; the baselines' weaknesses are what make the comparison informative. |
| K11 | The whole file is validated before the simulation starts; rows out of time order are accepted and stably sorted. | Failing fast avoids a half-written log and a fix-and-rerun loop per error; file order is not part of a request's meaning. |
| K12 | Boarding is first-come-first-served up to capacity, and passengers left behind stay with the same car. | It is the fair, predictable rule and follows from K3; the cost-based scheduler sees the overflow in its projection (WE-6). |
| K13 | Idle cars stay where they stopped. | Any parking floor is a bet on the traffic pattern; it is listed as an improvement. |
| K14 | The simulation runs in memory and files are written only after it succeeds. | The library function stays pure and testable, and a failed run leaves no partial log. |
| K15 | Standard library only at runtime; matplotlib is an optional extra for one script. | Anyone can run the simulator with a bare Python 3.11. |
| K16 | Comparison workloads come from `random.Random(seed)`. | Every number in the README can be regenerated, and all schedulers face identical traffic. |
| K17 | Requests, configuration and results are immutable dataclasses; `Car` is the only mutable class. | Requests are shared between a real car and its projected copies, so they must not change. |

## Interfaces

Python 3.11 or newer, package `elevator_sim` under `src/`, no runtime dependencies. Tests import it through `pythonpath = ["src"]`; a subprocess needs `PYTHONPATH=src` or `pip install -e .`.

### Simulation rules (normative)

Floors are numbered `1..floors` and cars from 0. Every car starts at floor 1, empty and idle. **Release order** means ascending request time, with ties in input order. At tick `t`:

1. Record every car's floor. This is row `t` of the positions log.
2. Release each request whose time is `t`, in release order, and assign it to the car the scheduler returns before releasing the next.
3. Service phase: each car lets passengers alight and board at its floor, stamped with tick `t`.
4. If no request is unreleased and every passenger has been dropped, stop. Row `t` is the last row.
5. Move phase: each car moves at most one floor, then `t` increases by exactly 1.

The service phase of one car applies four rules in order. A car's **waiting passengers** are those assigned to it and not yet aboard.

- Alight: every rider whose destination is this floor leaves.
- Direction: a car with no riders and no waiting passengers is idle. **Work in a direction** means a rider's destination or a waiting passenger's source strictly beyond this floor in that direction, or a waiting passenger at this floor travelling that way. A moving car keeps its direction if it has work in it and otherwise reverses. An idle car takes its oldest waiting passenger: their travel direction if they are at this floor, otherwise the direction toward their source.
- Board: waiting passengers at this floor who travel in the car's direction board in release order while riders are fewer than capacity. The rest keep waiting for the same car.
- Dwell: if anyone alighted or boarded, the car's **dwell counter** is set to `stop_ticks`.

In the move phase a car with a dwell counter above 0 decrements it and stays; otherwise it moves one floor in its direction. A car that serves a floor at tick `t` is therefore one floor away at tick `t + stop_ticks + 1`. The service phase still runs on every tick of a dwell, so a boarding then restarts the counter (WE-10). Times: `wait = board - request`, `travel = drop - board`, `total = drop - request`.

- `cost` scheduler: for each car, run a copy forward until it is empty, once without and once with the new passenger. The cost is the sum of drop ticks with the passenger, minus the sum without, minus the request time. The lowest cost wins, and ties go to the lowest car number.
- `nearest` scheduler: the smallest `abs(car floor - request source)` at release wins, and ties go to the lowest car number.
- `round-robin` scheduler: the k-th released request (k from 0) goes to car `k mod elevators`.

### Library and command line

```python
class Direction(Enum): UP = 1; DOWN = -1; IDLE = 0                        # models: the value is the floor change per tick
Request(time: int, passenger_id: str, source: int, dest: int)            # models: frozen; .direction is Direction.UP when dest > source, else DOWN
SimulationConfig(elevators=4, floors=51, capacity=10, stop_ticks=0)      # models: frozen; ValueError if elevators < 1, floors < 2, capacity < 1, stop_ticks < 0
PassengerResult(passenger_id, car, request_time, board_time, drop_time)  # models: frozen; .wait_time .travel_time .total_time
SimulationResult(positions, passengers)                                   # models: positions[t][car] in tuples; passengers in release order; .final_tick
request_violation(request: Request, floors: int) -> str | None            # models: first broken rule as a reason string, or None
run_simulation(requests: Sequence[Request], config: SimulationConfig, scheduler: Scheduler | None = None, *, max_ticks: int | None = None) -> SimulationResult   # engine
class Scheduler(Protocol): def assign(self, request: Request, cars: Sequence[Car]) -> int   # schedulers: cars are copies indexed by car number; returns a car number
CostBasedScheduler()  NearestCarScheduler()  RoundRobinScheduler()  make_scheduler(name: str) -> Scheduler   # schedulers: names "cost", "nearest", "round-robin"; ValueError if unknown
Car(index: int, capacity: int, stop_ticks: int, floor: int = 1)           # car: the only movement code; read-only .index .capacity .floor .direction .riders .waiting .has_work
Car.assign(request) -> None  Car.serve_floor() -> FloorService  Car.move() -> None  Car.copy() -> Car   # car: FloorService(alighted, boarded) holds tuples of Request
completion_tick_bound(passenger_count: int, floor_span: int, stop_ticks: int) -> int   # car: 2 * passenger_count * (floor_span + stop_ticks) + stop_ticks
class SimulationStalledError(RuntimeError)                                # car: the tick limit was exceeded
parse_requests(lines: Iterable[str], floors: int) -> list[Request]  load_requests(path: Path, floors: int) -> list[Request]   # loader: file order; raise RequestFileError
class RequestFileError(ValueError)                                        # loader: .errors is a tuple of RowError(line: int, reason: str) in line order
compute_time_stats(values: Sequence[int]) -> TimeStats                    # stats: TimeStats(minimum, maximum, average, median, p95); unrounded mean, statistics.median, nearest-rank p95
percentile(values: Sequence[int], percent: int) -> int                    # stats: sorted(values)[ceil(percent * n / 100) - 1], integer arithmetic
summarize(result: SimulationResult) -> Summary                            # stats: Summary(passenger_count, final_tick, wait, total, served_per_car)
write_positions_log(positions, path)  write_passenger_log(passengers, path)  format_summary(summary, config, scheduler_name) -> str   # output
generate_workload(name: str, *, passengers: int, floors: int, window: int, seed: int) -> list[Request]   # workloads: "up-peak", "down-peak", "inter-floor"; ids p0, p1, ...
run_comparison(config: SimulationConfig, *, passengers: int, window: int, seed: int) -> list[ComparisonRow]   # compare: stop ticks 0 and 1; ComparisonRow(workload, stop_ticks, scheduler, wait, total)
format_comparison(rows: Sequence[ComparisonRow]) -> str   main(argv: Sequence[str] | None = None) -> int   # compare: the table only; cli: returns the exit status
```

- `run_simulation` sorts requests stably by time, and `scheduler=None` selects a new `CostBasedScheduler`.
- It raises `ValueError` starting with `invalid requests:` that contains `{passenger_id}: {reason}` for every bad request and `{passenger_id}: duplicate passenger id` for every repeated id.
- It raises `ValueError` when the scheduler returns a number outside `0..elevators-1`.
- Ticks `0..limit` may be processed; if the finish check of tick `limit` fails it raises `SimulationStalledError`. The default limit is the last request time plus `completion_tick_bound(len(requests), floors - 1, stop_ticks)`.

```
python -m elevator_sim run REQUESTS_CSV [--elevators 4] [--floors 51] [--capacity 10] [--stop-ticks 0] [--scheduler cost|nearest|round-robin] [--positions-log positions.csv] [--passenger-log PATH]
python -m elevator_sim compare [--elevators 4] [--floors 51] [--capacity 10] [--passengers 300] [--window 900] [--seed 42]
python scripts/plot_positions.py POSITIONS_CSV [--output PNG_PATH]
```

- The values shown are the defaults. Elevators, capacity, passengers and window must be at least 1, floors at least 2, and stop ticks at least 0. The passenger log is written only when asked for.
- Exit status 0 means success. Exit status 2 means a usage error, including an option value outside those ranges (argparse raises `SystemExit(2)` from `main`).
- Exit status 1 means the requests file is invalid or unreadable, or an output file cannot be written. A message starting with `error:` goes to stderr, and for a bad requests file no output file is created or changed.
- The plot script draws one step line per elevator. Without matplotlib it prints a message naming `pip install -e ".[plot]"` and exits with status 1.

### Files and output

- Request file: UTF-8 with an optional byte-order mark, LF or CRLF line endings, first line `time,id,source,dest`. Cells are stripped. Blank lines are skipped but counted. An integer cell matches `-?[0-9]+`. A header-only file is a valid empty list.
- Each bad line is reported once, with the first failing check in this order: `expected 4 columns, found {n}`; `time is not an integer: '{cell}'`; `source is not an integer: '{cell}'`; `dest is not an integer: '{cell}'`; `passenger id is empty`; `time is negative: {time}`; `source floor {n} is outside 1..{floors}`; `dest floor {n} is outside 1..{floors}`; `source and dest are the same floor: {n}`; `duplicate passenger id '{id}' (first used on line {n})`. Only earlier valid rows count for the duplicate check.
- A wrong first line is reported as `header must be exactly 'time,id,source,dest'`, and the remaining lines are still checked. `request_violation` returns the fifth to ninth reason strings.
- Positions log: CSV, UTF-8, `\n` line endings on every platform, header `time,elevator_0,...,elevator_{n-1}`, one row per tick from 0 to the final tick.
- Passenger log: same encoding, header `id,car,request_time,board_time,drop_time,wait_time,total_time`, one row per passenger in release order.
- Summary on stdout: the lines shown in WE-16, with averages and medians to two decimals. The `Passenger log:` line appears only with `--passenger-log`. `format_summary` returns the lines before `Positions log:`.
- Comparison on stdout: the line `Comparison: elevators {e}, floors {f}, capacity {c}, passengers {p}, window {w}, seed {s}`, an empty line, then a Markdown pipe table with the columns `workload`, `stop_ticks`, `scheduler`, `wait_avg`, `wait_p95`, `wait_max`, `total_avg`, `total_p95`, `total_max`. Its 18 rows are ordered by workload (`up-peak`, `down-peak`, `inter-floor`), then stop ticks (0, 1), then scheduler (`cost`, `nearest`, `round-robin`). Averages have two decimals. Cells may be padded, so readers split on the pipe character and strip.

## Acceptance Criteria

1. With the default configuration and scheduler, `run_simulation` on the WE-1 input returns exactly the per-passenger values, summary values and positions rows of WE-1, with t=50 the last row.
2. `positions` has exactly one row per tick from 0 to `final_tick`, with no gaps even when request times skip ahead.
3. Every car's floor changes by at most 1 between consecutive rows and stays within `1..floors`.
4. For every car and tick, the number of passengers with `board_time <= t < drop_time` on that car never exceeds `capacity`.
5. Every passenger boards at their source and leaves at their destination on their assigned car, with `board_time >= request_time` and `drop_time > board_time`.
6. While a passenger is aboard, their car's distance to their destination never increases from one tick to the next.
7. Every request appears exactly once in `result.passengers` and has `total_time >= abs(dest - source)`.
8. Each passenger's `car` equals the number the scheduler returned when the request was released.
9. Criteria 2 to 7 hold for all three schedulers on every run of a seeded sweep over 1 to 4 elevators, 2 to 51 floors, capacity 1 to 10, stop ticks 0 to 2 and the three workloads.
10. Each derived example WE-2 to WE-13 reproduces its stated cars, board times, drop times, summary values and positions exactly.
11. Two runs with equal inputs return equal results from `run_simulation` and byte-identical positions log, passenger log and stdout from `run`.
12. On the WE-1 input `max_ticks=49` raises `SimulationStalledError` and `max_ticks=50` completes, and the default limit lets the lone request of WE-11 finish at tick 2.
13. `run_simulation` raises `ValueError` starting with `invalid requests:` and naming every offending passenger for equal source and dest, a floor outside `1..floors`, a negative time, an empty id or a duplicate id.
14. `SimulationConfig` raises `ValueError` for `elevators=0`, `floors=1`, `capacity=0` and `stop_ticks=-1`.
15. A scheduler that returns an out-of-range car number causes `ValueError`, and a scheduler that mutates the cars it receives and returns 0 gives the same result as one that only returns 0.
16. `Scheduler.assign` takes exactly `(request, cars)`, is called exactly once per request in release order, and receives one car per elevator.
17. Appending a request with a time `T` later than the original final tick leaves every original positions row and passenger result unchanged and repeats the original last row up to `T`, for all three schedulers.
18. Round robin gives the k-th released request to car `k mod elevators`, nearest car picks the smallest floor distance, cost-based picks the lowest cost, and every tie goes to the lowest car number.
19. With one elevator, all three schedulers return identical results for the same input.
20. The invalid file of WE-15 exits with status 1, prints every bad line with its line number and exact reason, and creates neither log file.
21. A row that fails any check listed under Files and output is reported with exactly that check's reason string, and a wrong first line is reported with the header reason.
22. A header-only file runs as the empty case, and a file with a byte-order mark, CRLF line endings, padded cells and a trailing blank line parses to the same requests as the plain file.
23. A missing requests file exits with status 1 and a stderr line starting with `error:`, and `--elevators 0`, `--floors 1`, `--capacity 0`, `--stop-ticks -1` and an unknown `--scheduler` each exit with status 2.
24. `run` on `examples/sample_requests.csv` prints the WE-16 text exactly and writes the positions log and passenger log described there, byte for byte.
25. `compute_time_stats` and `percentile` return the values in WE-14.
26. `compare` prints the header line, an empty line, and a table with the nine named columns and 18 data rows in the specified order.
27. `compare` output is byte-identical for the same seed and differs between `--seed 42` and `--seed 43`.
28. `generate_workload` is deterministic, returns only valid requests with unique ids and non-decreasing times within `0..window-1`, and at the comparison defaults gives at least 80% source-1 trips for `up-peak`, at least 80% dest-1 trips for `down-peak` and at most 10% source-1 trips for `inter-floor`.
29. With default arguments the `cost` row has a strictly lower `total_avg` than the `nearest` and `round-robin` rows in each of the six workload and stop-ticks groups.
30. Every table line printed by `compare` with default arguments appears verbatim in `README.md`.
31. Every import under `src/elevator_sim` is the standard library or `elevator_sim` itself, and `pyproject.toml` declares no runtime dependencies.
32. `ruff check .`, `mypy` (strict over `src`) and `pytest` all pass.
33. `examples/sample_requests.csv` contains exactly the header and the three request rows of WE-1.
34. `scripts/plot_positions.py` exits with status 1 naming `pip install -e ".[plot]"` when matplotlib is missing, and writes a non-empty PNG when it is installed.
35. `README.md` has the headings `## How to run`, `## Time spent`, `## Assumptions, simplifications and trade-offs`, `## Future improvements` and `## Scheduler comparison`, names express elevators under improvements, and its time-spent section holds either the owner's figure or the marker `OWNER INPUT REQUIRED`.
36. `.github/workflows/ci.yml` exists.

## Eval Design

- Question: how do the three schedulers rank on efficiency (average) and fairness (p95 and maximum) under three traffic patterns, and does a per-stop cost change the ranking?
- Metrics: `wait_avg`, `wait_p95`, `wait_max`, `total_avg`, `total_p95`, `total_max` over all passengers of a run, as defined in `stats.py`.
- Workload `up-peak`: when `rng.random() < 0.9`, a trip from floor 1 to `rng.randint(2, floors)`; otherwise an inter-floor trip.
- Workload `down-peak`: when `rng.random() < 0.9`, a trip from `rng.randint(2, floors)` to floor 1; otherwise an inter-floor trip.
- Workload `inter-floor`: source `rng.randint(1, floors)` and destination `rng.randint(1, floors - 1)`, increased by 1 when it is not below the source, so every other floor is equally likely.
- Draw order: one `rng = random.Random(seed)` per workload; passenger `i` draws `rng.randrange(window)` for the time, then the trip, and gets the id `f"p{i}"`; the list is then sorted stably by time. Defaults: 300 passengers, window 900, seed 42, the default building.
- Design: 3 workloads x stop ticks 0 and 1 x 3 schedulers = 18 runs. One request list per workload is reused for its six runs, so every scheduler faces identical traffic. Each run gets a fresh scheduler.
- Baselines: `round-robin` and `nearest`. The candidate is `cost`.
- Seed sensitivity: rerun with seeds 1 to 5 by hand and state in the README whether the ranking by `total_avg` holds, naming any group where it does not.
- Reading: the README text is written from the generated table, cites specific cells, and says plainly whether one scheduler wins both average and tail or whether they diverge. It claims no trade-off the table does not show.

Sanity checks; a failure indicates a bug, not a finding:

1. Every run delivers exactly `passengers` passengers, never raises `SimulationStalledError`, and satisfies acceptance criteria 2 to 7.
2. The same seed gives the same output byte for byte, and a different seed changes it.
3. With `--elevators 1` the three scheduler rows of each group are identical.
4. `cost` has the lowest `total_avg` in all six groups at the defaults, because it greedily minimises exactly that quantity.

## Out of Scope

- The quality bar is validated input with useful errors, typed code, deterministic output, tests for invariants and edge cases, CI, and documentation that matches behaviour.
- The quality bar does not include a PyPI release, Docker, a logging or configuration framework, environment variables, persistence, a web API, concurrency, or performance work such as skipping idle ticks.
- The architecture is one module per concern and one interface where there are several implementations, not layers, registries, factories or event buses.
- Excluded features: express elevators, zone-based scheduling, sky lobbies and transfers, reassignment after assignment, idle-car parking, acceleration and door models, per-car capacities or speeds, real-time clock syncing, GUI and animation.
- Multi-seed aggregation in `compare`, and streaming the positions log for very long runs.
- Creating or pushing the public GitHub repository, which is a separate step needing the owner's go-ahead.
- `.env.example`, `docs/api.md`, `docs/frontend.md` and `docs/backend.md`, because the project reads no environment variables and has no server or frontend.

## Success Metrics

1. `python -m elevator_sim run examples/sample_requests.csv` prints the WE-16 summary on a machine with only Python 3.11 installed, and CI is green.
2. Every requirement, output and README item in the specification maps to a named place in the repository, in a table in `docs/architecture.md`.
3. Small, measured: `src/elevator_sim` is at most about 1,200 lines including docstrings, no module exceeds about 250 lines, there is one protocol and no inheritance hierarchy, and there are zero runtime dependencies.
4. Documented: every row of the review table and of Key Decisions appears in the README's assumptions section or in `docs/architecture.md`.
5. The README comparison table is regenerated byte for byte by `python -m elevator_sim compare`, in well under a minute.

## Assumptions & Decisions

- Decisions from the Q&A are recorded in Key Decisions and Rationale and in the rules under Interfaces; none was reopened. The planner's substantive calls and the open owner inputs are in the review section. The smaller calls follow.
- Exact text (stdout lines, reason strings, column names, exit statuses) is fixed in Interfaces because acceptance tests are written before the code. Labels such as `elevators 4` avoid singular and plural cases.
- `max_ticks` is a keyword-only argument so the limit can be tested without planting a bug.
- There is no upper limit on elevators or floors, because the specification's "1-10" is an example.
- Passengers are reported in release order, and the comparison is a Markdown pipe table so the same output pastes into the README unchanged.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|--------------|
| Event-driven engine that jumps between events | The specification requires single-tick advancement and a row per tick. |
| Closed-form cost estimate | A second model of movement that would have to grow into a simulator to get capacity and reversals right. |
| Cost equal to the newcomer's own total time | It ignores the delay to riders already assigned; WE-2 shows the full cost choosing a different car. |
| Giving the scheduler the engine, the request queue or a frozen car view | The first two prevent look-ahead only by convention; a frozen view forces the cost-based scheduler to rebuild a car, and a copy is less code. |
| Always travelling to the end floors, or serving requests strictly in order | The first wastes ticks on empty floors; the second ignores passengers the car passes. |
| Zone-based scheduling as the third algorithm, or pandas, numpy and `hypothesis` as dependencies | Zones need configuration and a parking strategy to be meaningful; the standard library already covers five statistics, two CSV files and seeded sweeps. |

## Technical Design

- Module order with no cycles: `models`, then `car`, then `schedulers`, then `engine`. `loader`, `stats`, `output` and `workloads` depend only on `models`. `compare` and `cli` sit on top. Only `loader`, `output` and `cli` touch files.
- `Car` holds its floor, direction, riders, waiting list and dwell counter. The waiting list is appended in release order, so the oldest passenger is its first element and first-come-first-served is list order. The car needs no floor count, because no valid request has work outside the building.
- The engine keeps unreleased requests in a queue that never leaves it, passes `tuple(car.copy() for car in cars)` to the scheduler, and records board and drop ticks from each `FloorService`.
- The cost projection starts with a service phase at the current tick, because assignment happens before service in the real tick. Request times cancel in the difference, so sums of drop ticks suffice. It is guarded by `completion_tick_bound` over the copy's own passengers and floor span.
- Serve-all argument: the input is finite, and each passenger causes two events, one boarding and one alighting. A car only reverses at a floor where an event happens in the same tick, so between two events it travels in one direction for at most `floors - 1` ticks, and each event adds at most `stop_ticks` of dwell. That gives the limit in R4. The limit is tight (WE-11 reaches it), so the comparison must be exactly as specified in Interfaces.
- Loader: `csv.reader` on files opened with `encoding="utf-8-sig"` and `newline=""`. Column-count and integer checks are local; the other rules come from `request_violation`, so the loader and `run_simulation` cannot disagree. Writers use `lineterminator="\n"`, `newline=""` and UTF-8, so output is byte-identical on Windows and Linux.
- CLI: one argparse parser with two subcommands. Option values are validated by building `SimulationConfig` and passing its `ValueError` to `parser.error`. `RequestFileError` and `OSError` become `error:` messages with status 1. `SimulationStalledError` is not caught, because it signals a bug.
- `pyproject.toml`: setuptools, `requires-python = ">=3.11"`, `dependencies = []`, extras `dev` (pytest, ruff, mypy) and `plot` (matplotlib), console script `elevator-sim`, pytest `pythonpath = ["src"]`, mypy strict over `src`, ruff including docstring rules. `.gitignore` gains `.venv/`, `*.egg-info/`, the tool caches, `/positions.csv`, `/passengers.csv` and `/CLAUDE.md` (the owner keeps `CLAUDE.md` local and unpublished).
- CI: `.github/workflows/ci.yml` runs lint, type check and tests on Python 3.11 with the `plot` extra, each non-obvious choice carrying a `# WHY:` comment. A docs-freshness gate for pull requests was part of the first implementation and was removed afterwards as out of scope for a single-author project. Commits carry no AI-attribution trailer.
- README content: how to run; a short design section; assumptions and trade-offs drawn from the decision tables; the comparison table, seed-sensitivity statement and reading; the plot of the sample file; time spent; improvements (express elevators, reassignment, parking, a cost that penalises long waits, door model, multi-seed intervals, streamed logs). `CLAUDE.md` holds the overview, commands, structure and conventions. `docs/architecture.md` holds components, data flow, tick order, the serve-all argument and the requirement-to-code table.

## Implementation Steps

Acceptance tests are written from this plan before step 1 and must fail then. Every step ends with the unit tests written so far, lint and type check passing.

1. The scaffold exists: `pyproject.toml`, package skeleton, `.gitignore` additions, `examples/sample_requests.csv`, CI workflow, and starter `README.md` and `CLAUDE.md`. (45 min)
2. `models.py` exists with configuration validation and `request_violation`, with unit tests. Needs 1. (45 min)
3. `car.py` exists and passes unit tests for the four service rules, the dwell counter and copy independence. Needs 2. (2 h)
4. `schedulers.py` (round robin, nearest car) and `engine.py` exist, and WE-3, WE-4, WE-5 and WE-7 to WE-12 pass through `run_simulation` with the baseline schedulers. Needs 3. (2 h)
5. `CostBasedScheduler` exists, and WE-1, WE-2, WE-6, WE-13 and the look-ahead and isolation tests pass. Needs 4. (1.5 h)
6. `stats.py`, `output.py` and `loader.py` exist with unit tests covering WE-14, WE-15 and exact file bytes. Needs 2 for the loader and 4 for the rest. (2 h)
7. The `run` subcommand works end to end: the sample file prints WE-16, and bad input exits with status 1 and writes nothing. Needs 5 and 6. (1.5 h)
8. `workloads.py`, `compare.py` and the `compare` subcommand exist, and the seeded invariant sweep and the comparison sanity checks pass. Needs 7. (2.5 h)
9. `scripts/plot_positions.py` and the `plot` extra exist with their test, and `docs/images/sample_positions.png` is generated from the sample file. Needs 7. (45 min)
10. `README.md`, `CLAUDE.md` and `docs/architecture.md` are complete, the README table is pasted from real `compare` output, every README command has been run verbatim, and all checks pass. Needs 8 and 9. (2 h)

Total: about 16 hours of focused effort for one person working unaided. This is a planning estimate, not the figure for the README.

## Affected Components

#### Source code
- src/elevator_sim/__init__.py
- src/elevator_sim/__main__.py
- src/elevator_sim/models.py
- src/elevator_sim/car.py
- src/elevator_sim/schedulers.py
- src/elevator_sim/engine.py
- src/elevator_sim/loader.py
- src/elevator_sim/stats.py
- src/elevator_sim/output.py
- src/elevator_sim/workloads.py
- src/elevator_sim/compare.py
- src/elevator_sim/cli.py
- scripts/plot_positions.py
#### Tests (acceptance tests live under the tests/acceptance directory and are recorded at the end of this plan)
- tests/test_models.py
- tests/test_car.py
- tests/test_schedulers.py
- tests/test_engine.py
- tests/test_invariants.py
- tests/test_loader.py
- tests/test_reporting.py
- tests/test_compare.py
- tests/test_cli.py
- tests/test_plot_script.py
#### Configuration and data
- pyproject.toml
- .gitignore
- examples/sample_requests.csv
#### Documentation
- README.md
- CLAUDE.md
- docs/architecture.md
- docs/images/sample_positions.png
- docs/plans/PLAN-001-elevator-system-simulation.md
#### Infrastructure
- .github/workflows/ci.yml

## Risks & Mitigations

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| A planner-derived example is wrong and the acceptance tests lock it in. | Low | High | Each was worked by hand, cross-checked against an independent throwaway model, re-derived in review and confirmed by the owner. |
| The tick limit fires on a valid run. | Low | High | The limit is derived; the throwaway model ran over 18,000 small adversarial cases without a stall; WE-11 tests the boundary; criterion 9 sweeps one-car and capacity-1 cases. |
| Long waits under overload look like a broken serve-all guarantee, because a full car can pass a waiting passenger for several sweeps. | Medium | Medium | The guarantee is that waits are finite; the README explains the full-car effect, and the comparison shows the cost-based scheduler avoiding it. |
| Output differs between Windows and Linux. | Medium | Medium | Explicit line endings and encoding on every writer, byte-level tests, CI on Linux and development on Windows. |
| The cost projection is slow on large inputs, or a huge request time makes the run long. | Low | Low | Measured under half a second per 300-passenger run; both limits are documented as linear costs of the tick-by-tick model. |
| matplotlib cannot be installed locally. | Medium | Low | The plot is optional, CI tests the script, and the README can show the command without the image. |
| The README table goes stale, or the time-spent figure is invented or forgotten. | Medium | High | Criterion 30 fails the suite when the table diverges; criterion 35 allows only the owner's figure or the marker, and the marker blocks publication. |

## Rollback Strategy

The repository is new and has no data or deployed service. Each step is one commit on a feature branch that leaves the project working, so any step can be reverted with `git revert`, and abandoning the work means deleting the branch. Nothing is pushed by this plan.

## Testing Strategy

- Acceptance tests, written before implementation, assert the worked examples and criteria through `run_simulation`, `cli.main` and the files written.
- Unit tests per module cover each branch of the direction rule, boarding order, the capacity limit, the dwell counter, copy independence, each scheduler's choice and tie-break, statistics, writers, every loader check and configuration validation.
- `tests/test_invariants.py` runs the seeded sweep of criterion 9 and checks criteria 2 to 8, 17 and 19 using only `SimulationResult`, so the engine needs no test hooks.
- Edge cases with their own tests: capacity overflow, one elevator, two floors, top and bottom floors, requests far apart, empty input, every invalid-row type, unsorted input, stop ticks 0 and 1, boarding during a stop, determinism, the tick limit, and a misbehaving scheduler.
- Command-line tests run in-process through `main(argv)` with temporary directories, plus one subprocess smoke test. Manual checks: run each README command on a clean checkout, open the plot, and rerun `compare` with seeds 1 to 5.

## Success Criteria

1. Acceptance criteria 1 to 36 pass with the acceptance tests unmodified, the three documents hold the content listed in Technical Design, and the Success Metrics are met.
2. Before publication, outside this plan: the owner has replaced the `OWNER INPUT REQUIRED` marker with the real time spent and approved the separate step that publishes the repository.

## Acceptance Tests

- Run: `python -m pytest tests/acceptance -q`
- Files:
  - tests/acceptance/conftest.py
  - tests/acceptance/acceptance_support.py
  - tests/acceptance/test_acceptance_worked_examples.py
  - tests/acceptance/test_acceptance_engine_contract.py
  - tests/acceptance/test_acceptance_invariant_sweep.py
  - tests/acceptance/test_acceptance_loader.py
  - tests/acceptance/test_acceptance_reporting.py
  - tests/acceptance/test_acceptance_cli_run.py
  - tests/acceptance/test_acceptance_compare.py
  - tests/acceptance/test_acceptance_repository.py
