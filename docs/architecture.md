# Architecture

`elevator_sim` is a standard-library Python package under `src/`. One module
per concern, one interface (`Scheduler`) where there are several
implementations, no inheritance hierarchy, and no runtime dependencies.

## Components

| Module | Responsibility | Depends on |
|--------|----------------|------------|
| `models.py` | Frozen value types: `Direction`, `Request`, `SimulationConfig`, `PassengerResult`, `SimulationResult`; `request_violation`, the one set of request rules; the range constants | nothing |
| `car.py` | `Car`, the only movement code: service phase (alight, direction, board, dwell) and move phase; `completion_tick_bound`; `SimulationStalledError` | `models` |
| `schedulers.py` | The `Scheduler` protocol, `CostBasedScheduler`, `NearestCarScheduler`, `RoundRobinScheduler`, and `make_scheduler`, which looks a name up among those three classes | `models`, `car` |
| `engine.py` | `run_simulation`: validation, release order, the tick loop, the tick limit | `models`, `car`, `schedulers` |
| `loader.py` | Request file decoding and whole-file validation: `load_requests`, `parse_requests`, `RequestFileError` | `models` |
| `stats.py` | `compute_time_stats`, nearest-rank `percentile`, `summarize` | `models` |
| `output.py` | Positions and passenger log writers; summary text | `models`, `stats` |
| `workloads.py` | Seeded `up-peak`, `down-peak` and `inter-floor` traffic | `models` |
| `compare.py` | The 18-run comparison and its Markdown table | `engine`, `schedulers`, `stats`, `workloads` |
| `cli.py` | `main`: the `run` and `compare` subcommands, exit statuses | everything above |
| `__main__.py` | `python -m elevator_sim` entry point | `cli` |

`scripts/plot_positions.py` is a standalone script: it reads a positions log
and needs matplotlib, and deliberately imports nothing from `elevator_sim`.

Only `loader`, `output` and `cli` touch files. The module graph has no cycles.
`Car` is the only mutable public class; the engine also keeps a private,
mutable journal of board and drop ticks that never leaves `run_simulation`.

## Data flow

```
requests.csv --load_requests--> [Request] --run_simulation--> SimulationResult
                                                 |                 |
                                    Scheduler.assign(request,      +--> write_positions_log --> positions.csv
                                      copies of the cars)          +--> write_passenger_log --> passengers.csv
                                                                   +--> summarize --> format_summary --> stdout
```

`run` validates the whole file first (exit 1 and no output on any bad line),
runs the simulation in memory, then writes the positions log, then the
passenger log if asked for, then prints the summary. Files are written only
after the simulation succeeds. Writing is not transactional: if the passenger
log cannot be written, the positions log has already been written, and the
exit status is 1. Output paths that would overwrite the requests file or each
other are rejected as usage errors (exit 2) before anything runs.

`compare` generates one request list per workload, runs it at stop ticks 0
and 1 with a fresh instance of each scheduler, and prints the table.

## Tick order

At tick `t`, in this order:

1. Record every car's floor: row `t` of the positions log.
2. Release every request whose time is `t`, in release order (ascending time,
   ties in input order). For each, call `scheduler.assign(request, cars)` with
   a copy of every car, check the answer is an `int` in `0..elevators-1`, and
   assign the request to that car. Assignment is final.
3. Service phase on every car, stamped with tick `t`:
   - riders whose destination is this floor alight;
   - direction: no riders and no waiting passengers means idle; a moving car
     keeps its direction if it has work in it (a rider's destination or a
     waiting passenger's source strictly beyond this floor, or a waiting
     passenger at this floor travelling that way) and otherwise reverses; an
     idle car takes its oldest waiting passenger's direction if that
     passenger is at this floor, otherwise the direction toward their source;
   - waiting passengers at this floor travelling the car's way board in
     release order while riders are fewer than capacity;
   - if anyone alighted or boarded, the dwell counter is set to `stop_ticks`.
4. Stop if no request is unreleased and every passenger has been dropped.
   Row `t` is the last row.
5. Move phase: a car with a dwell counter above 0 decrements it and stays;
   otherwise it moves one floor in its direction (an idle car stays).

Consequences: a passenger whose car is already at their floor waits zero
ticks; one tick is exactly one floor; a car that serves a floor at tick `t`
is one floor away at tick `t + stop_ticks + 1`.

## The cost-based scheduler

For each car copy it runs the car forward with the real `Car` code until the
car is empty, once as it is and once with the new request assigned, starting
with a service phase at the current tick (assignment precedes service in a
real tick). Cost = sum of drop ticks with the request - sum without - the
request time, which is the increase in the summed total time of all
passengers on that car. Lowest cost wins; ties go to the lowest car number.
Each projection is guarded by `completion_tick_bound` over the copy's own
passengers and the span of floors its work touches.

## Why every passenger is served

The input is finite, and each passenger causes exactly two events: one
boarding and one alighting. A car only reverses at a floor where an event
happens in the same tick: a moving car with work ahead keeps going, work
ahead is always a destination or source it will reach, and riders only ever
travel in the car's direction. So between two consecutive events a car
travels in one direction for at most `floors - 1` ticks, and each event adds
at most `stop_ticks` ticks of dwell. Once the last request is released, every
car therefore finishes within `2 x passengers x (floors - 1 + stop_ticks) +
stop_ticks` ticks (the last term covers a dwell already under way).

`run_simulation` uses `last request time + completion_tick_bound(...)` as its
default limit and raises `SimulationStalledError` if the finish check of that
tick fails, which can only be a bug. The bound is tight: a lone request from
floor 2 to floor 1 in a two-floor building finishes exactly at it (tick 2).
The tests sweep 1 to 4 cars, 2 to 51 floors, capacity 1 to 10 and stop ticks
0 to 2 under all three schedulers without reaching the limit.

## Request file parsing

`load_requests` reads the file's bytes, drops a UTF-8 byte-order mark,
decodes UTF-8 in one step (an undecodable byte is reported as
`not valid UTF-8 text` on the line that holds it), and passes the text to
`parse_requests`. The format has no quoting: every physical line (ended by
LF, CRLF or CR) is one record, split on commas, so line numbers are always
exact and a stray quote cannot merge lines. Cells are stripped. Line 1 must
be `time,id,source,dest`; a zero-byte file is reported as a header error on
line 1. Blank lines are skipped but counted. Each bad line gets one reason,
the first of these checks it fails: column count; time, source and dest
match `-?[0-9]+` and convert to `int` (a cell too long for `int()` counts as
not an integer); then `request_violation` (empty id, negative time, source
range, dest range, equal floors); then duplicate id against earlier valid
lines.

## Determinism and portability

No clocks, no hash-order iteration, and seeded `random.Random` instances only
in `workloads.py`. Writers use UTF-8, `newline=""` and `lineterminator="\n"`,
so logs are byte-identical on Windows and Linux. The tick loop's cost is
linear in the last request time, in both run time and memory (one positions
row per tick).

## Decisions

| # | Decision | Why |
|---|----------|-----|
| K1 | Plain tick loop; no tick is skipped. | Single-tick advancement is required, and the positions log needs a row per tick anyway. |
| K2 | Fixed order inside a tick: log, release and assign, alight and board, finish check, move. | Row `t` means "where every car was at time `t`", a passenger whose car is at their floor waits zero ticks, and one tick is one floor. |
| K3 | A passenger is assigned once, at request time, and never reassigned. | That is destination dispatch. |
| K4 | Collective control (LOOK): keep direction while there is work ahead; board only passengers going the same way. | It is what real elevators do, it makes the serve-all argument above hold, and a rider never moves away from their destination. |
| K5 | The default scheduler copies each car and runs the same movement code forward. | One source of truth for movement, so the estimate cannot drift from real behaviour; capacity, direction and stop time need no extra formulas. A simplified form of estimated-time-to-destination dispatching. |
| K6 | Cost is the increase in the summed total time of all the car's passengers. | Total time per passenger is the objective, and the delay imposed on riders already assigned counts. |
| K7 | Ties go to the lowest car number. | Deterministic output that can be reproduced by hand. |
| K8 | A stop costs 0 ticks by default; `--stop-ticks` changes that. | Zero is the literal reading of "one tick = one floor"; stop cost can change the best decision. |
| K9 | `assign(request, cars)` receives copies of the cars. | Look-ahead is impossible by construction, and a scheduler bug cannot corrupt the run. |
| K10 | Exactly three schedulers, two deliberately naive; no registry or plugin system. | One interface earned by three implementations; the baselines' weaknesses make the comparison informative. |
| K11 | The whole file is validated before the run; rows out of time order are accepted and stably sorted. | No half-written log and no fix-one-rerun loop; file order is not part of a request's meaning. |
| K12 | Boarding is first-come-first-served up to capacity; passengers left behind stay with the same car. | Fair and predictable, and follows from K3; the cost scheduler sees the overflow in its projection. |
| K13 | Idle cars stay where they stopped. | Any parking floor is a bet on the traffic pattern. |
| K14 | The run is in memory and files are written only after it succeeds. | The library function stays pure; a failed simulation leaves no log. |
| K15 | Standard library only at runtime; matplotlib is an optional extra for one script. | The simulator runs on a bare Python 3.11. |
| K16 | Comparison workloads come from `random.Random(seed)`. | Every README number can be regenerated, and all schedulers face identical traffic. |
| K17 | Requests, configuration and results are immutable; `Car` is the only mutable public class. | Requests are shared between a real car and its projected copies. |
| R1 | Every car starts at floor 1; not an option. | Not required to vary; one less setting. |
| R2 | An idle car given several passengers heads for the oldest first. | Deterministic, and matches first-come-first-served boarding. |
| R3 | A stop of N ticks counts from the last boarding or alighting; a full car passing a floor does not stop. | One rule, no special cases. |
| R4 | Tick limit: last request time + 2 x passengers x (floors - 1 + stop ticks) + stop ticks. | See "Why every passenger is served". |
| R5 | p95 is nearest-rank; the median is the standard one. | Always a time a real passenger experienced; no interpolation rule. |
| R6 | One reason per bad line, fixed check order, exit 1, nothing written. | Every bad line and its reason, one line per problem row. |
| R7 | `run_simulation` validates requests too (`ValueError`). | A library caller cannot send a car to floor 99 of 51. |
| R8 | Comparison defaults: 300 passengers over 900 ticks, seed 42, 90% lobby trips in the peaks. | A busy but not saturated building; all 18 runs take seconds. |
| R9 | CI on Python 3.11 with a `mypy --strict` step and the `plot` extra installed. | 3.11 is the supported minimum, and CI is where the plot script runs with matplotlib. |

## Requirements map

| Requirement | Where |
|-------------|-------|
| Configurable number of elevators, floors and car capacity | `models.SimulationConfig`; `--elevators`, `--floors`, `--capacity` in `cli.py` |
| Requests with a time, a passenger id, a source floor and a destination floor, read from a file | `models.Request`, `loader.load_requests`, `examples/sample_requests.csv` |
| Invalid input reported clearly | `loader.parse_requests`, `models.request_violation`, `cli._run` |
| Destination dispatch: a request is assigned to a car when it is made | `engine.run_simulation` (release and assign), `schedulers.Scheduler` |
| Time advances one tick at a time; a car moves one floor per tick | `engine.run_simulation`, `car.Car.move` |
| Cars pick up and drop off passengers, respecting capacity | `car.Car.serve_floor` |
| Log of every elevator's position at every tick | `output.write_positions_log`, `--positions-log` |
| Wait and total time statistics (minimum, maximum, average) | `stats.compute_time_stats`, `stats.summarize`, `output.format_summary` |
| A scheduling algorithm that minimises passenger total time | `schedulers.CostBasedScheduler` |
| Comparison of scheduling algorithms | `schedulers.NearestCarScheduler`, `schedulers.RoundRobinScheduler`, `workloads.py`, `compare.py`, README "Scheduler comparison" |
| Visualisation of elevator movement | `scripts/plot_positions.py`, `docs/images/sample_positions.png`, `docs/images/busy_positions.png` (from `examples/busy_requests.csv`) |
| Tests | `tests/` (unit tests per module, property sweep, CLI tests) and `tests/acceptance/` |
| How to run, time spent, assumptions, future improvements | `README.md` sections of those names |
| Continuous integration | `.github/workflows/ci.yml` |
