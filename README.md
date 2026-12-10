# elevator-sim

A discrete-time simulator of a destination-dispatch elevator system, written in
standard-library Python 3.11. Passengers enter their destination when they call
a car; a scheduler assigns each request to one car at the moment it is released,
and never changes that assignment. Time advances one tick at a time, and a car
moves at most one floor per tick.

The simulator reads a CSV of requests, writes every car's floor at every tick,
and prints wait and total time statistics. Three schedulers are included: a
cost-based scheduler (the default) and two simple baselines, compared on seeded
traffic in [Scheduler comparison](#scheduler-comparison).

## How to run

Requirements: Python 3.11 or newer. The simulator has no runtime dependencies.

```sh
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e .                 # or: pip install -e ".[dev,plot]" for tests, lint and the plot
```

Simulate the sample file (the default building: 4 elevators, 51 floors,
capacity 10, every car starting at floor 1, stops costing 0 ticks):

```sh
python -m elevator_sim run examples/sample_requests.csv --passenger-log passengers.csv
```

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

The installed console script `elevator-sim` is the same program:

```sh
elevator-sim run examples/sample_requests.csv --scheduler nearest --stop-ticks 1
```

To run without installing, put `src` on the import path from the repository
root. This works because the simulator uses only the standard library:

```sh
PYTHONPATH=src python -m elevator_sim run examples/sample_requests.csv
# Windows PowerShell:
# $env:PYTHONPATH = "src"; python -m elevator_sim run examples/sample_requests.csv
```

The `elevator-sim` command and the `dev` and `plot` extras come only from the
install above.

Options of `run` (defaults shown):

| Option | Meaning |
|--------|---------|
| `--elevators 4` | number of cars, at least 1 |
| `--floors 51` | number of floors, at least 2; floors are numbered from 1 |
| `--capacity 10` | passengers per car, at least 1 |
| `--stop-ticks 0` | ticks a car stays at a floor after anyone boards or alights, at least 0 |
| `--scheduler cost` | `cost`, `nearest` or `round-robin` (see [Design](#design)) |
| `--positions-log positions.csv` | always written; overwrites an existing file |
| `--passenger-log PATH` | per-passenger log; written only when given |

The defaults are defined once, in `SimulationConfig` in
`src/elevator_sim/models.py`; the command line reads them from there.

`python -m elevator_sim run --help` and `python -m elevator_sim compare --help`
describe every option.

**Request file.** UTF-8 (a byte-order mark is allowed), LF, CRLF or CR line
endings, first line exactly `time,id,source,dest`, then one request per line:

```
time,id,source,dest
0,passenger1,1,51
0,passenger2,1,37
10,passenger3,20,1
```

`time` is the tick at which the request is released, and `source` and `dest`
are floors. Cells are stripped of surrounding spaces, blank lines are skipped,
and rows need not be sorted by time. The format has no quoting: every comma
separates cells, so ids cannot contain commas. The whole file is checked
before the simulation starts, and every bad line is reported with its line
number and one reason, for example:

```
error: bad_requests.csv has 2 invalid line(s):
  line 3: source and dest are the same floor: 3
  line 5: duplicate passenger id 'p1' (first used on line 2)
```

**Output files.** Both are UTF-8 CSV with LF line endings on every platform.
The positions log has the header `time,elevator_0,...,elevator_{n-1}` and one
row per tick from 0 to the last tick. The passenger log has the header
`id,car,request_time,board_time,drop_time,wait_time,total_time`, one row per
passenger in release order. Wait time is `board - request`; total time is
`drop - request`. The two logs of the sample run above are committed as
`examples/sample_positions.csv` and `examples/sample_passengers.csv`, written
by:

```sh
python -m elevator_sim run examples/sample_requests.csv --positions-log examples/sample_positions.csv --passenger-log examples/sample_passengers.csv
```

**Exit statuses.** 0 on success; 1 when the request file is invalid or cannot
be read or an output file cannot be written (a message starting with `error:`
goes to stderr, and for a bad request file no output file is created or
changed); 2 for usage errors, including an option value out of range or an
output path that would overwrite the request file or the other log. Logs are
written only after the simulation succeeds; if the passenger log cannot be
written, the positions log already has been.

**Library use.** The simulation is a pure function:

```python
from elevator_sim import Request, SimulationConfig, run_simulation

result = run_simulation([Request(0, "a", 1, 5)], SimulationConfig(elevators=2, floors=5))
print(result.positions[-1], result.passengers[0].total_time)
```

**Comparison, plot, checks.**

```sh
python -m elevator_sim compare
python -m elevator_sim compare --seed 1
python -m elevator_sim run examples/sample_requests.csv
python scripts/plot_positions.py positions.csv --output docs/images/sample_positions.png
pytest
ruff check .
mypy --strict src
```

The plot script needs the optional extra: `pip install -e ".[plot]"`.

**Tests.** `pytest`, `ruff check .` and `mypy --strict src` need the `dev`
extra. Some tests skip rather than fail when a tool is missing: the `ruff` and
`mypy` checks inside the suite skip when that tool is not installed, and the
plot-script tests that draw a PNG skip when matplotlib is absent (without
matplotlib, a test that the script exits with status 1 and names the extra
runs instead). A run with a skip is not a full run; pytest lists the skips
with `-rs`.

## Design

Every tick runs the same five steps, in order:

1. Record every car's floor (row `t` of the positions log).
2. Release the requests whose time is `t`, in release order (ascending time,
   ties in file order), and assign each to the car the scheduler returns.
3. Service: at its floor, each car lets riders alight, chooses its direction,
   and boards waiting passengers.
4. Stop if every request is released and every passenger has arrived.
5. Move: each car moves at most one floor.

Cars follow collective control (also called LOOK). A car keeps its direction
while it has work ahead (a rider's destination, a waiting passenger's source,
or a passenger at this floor travelling the same way) and reverses otherwise.
An idle car heads for its oldest waiting passenger. It boards only passengers
travelling its way, first come first served, up to capacity; anyone left
behind keeps waiting for the same car. After anyone boards or alights, the car
stays `--stop-ticks` ticks before moving on.

The three schedulers:

- **`cost`** (default). For each car, it runs a copy of the car forward until
  it is empty, once without and once with the new passenger, using the same
  car code as the simulation. The cost is the increase in the summed total
  time of everyone assigned to that car: the newcomer's own trip plus the
  delay it imposes on passengers already aboard or waiting. The lowest cost
  wins. It is greedy: it knows nothing about future requests and never
  revisits a decision.
- **`nearest`**. The car whose current floor is closest to the request's
  source floor wins. It considers floor distance only and ignores the car's
  direction of travel and its load (riders and queued passengers), so a car
  heading away, or one already full, can win.
- **`round-robin`**. The k-th released request (counting from 0) goes to car
  `k mod elevators`, whatever the request or the cars' state.

Every tie goes to the lowest car number. `docs/architecture.md` has the
module layout, data flow, the argument that every passenger is served, and a
map from each requirement to the code.

## Assumptions, simplifications and trade-offs

- **Building.** Defaults are 4 elevators, 51 floors, capacity 10. Every car
  starts at floor 1, which is fixed rather than an option. There is no upper
  limit on elevators or floors.
- **Time.** One tick is one floor of travel. A stop costs 0 ticks by default,
  the literal reading of "one tick is one floor"; `--stop-ticks N` makes a car wait N ticks
  after its last boarding or alighting at a floor, and a boarding during the
  wait restarts it. A full car that passes a floor does not stop.
- **Destination dispatch.** A passenger is assigned once, at request time, and
  never reassigned. The scheduler sees only the request released now and
  copies of the cars, so it cannot look ahead and cannot change the
  simulation.
- **Boarding.** First come first served, in the car's direction of travel,
  up to capacity. Riders never move away from their destination. A passenger
  whose car is full when it passes waits for the same car, so under overload
  a wait can last several sweeps; waits are always finite.
- **Idle cars** stay where they stopped; an idle car given several passengers
  heads for the oldest request first. Parking at a chosen floor would be a
  bet on the traffic pattern.
- **Statistics.** Minimum, maximum, mean, median and p95 of wait and total
  time. The p95 is the nearest-rank value, always a time some passenger
  actually experienced.
- **Validation.** The whole request file is validated before the simulation
  starts; bad files produce one reason per bad line, exit status 1, and no
  output. `run_simulation` validates requests too, so a library caller cannot
  send a car outside the building. A file that is not valid UTF-8, or a
  zero-byte file with no header line, is reported the same way. An integer
  cell accepts only ASCII digits with an optional minus sign.
- **Safety limit.** A run that does not finish by tick
  `last request time + 2 x passengers x (floors - 1 + stop ticks) + stop ticks`
  raises `SimulationStalledError`. Each passenger causes one boarding and one
  alighting, and a car travels at most `floors - 1` floors between two such
  events, so reaching the limit can only be a bug.
- **Cost of the tick-by-tick model.** Run time and memory grow linearly with
  the last request time: the loop visits every tick and the positions log
  keeps one row per tick, so a request at tick 10^12 will exhaust memory. No
  ticks are skipped, because the positions log needs every row.
- **Determinism.** Equal inputs give byte-identical output on every platform;
  the comparison draws its traffic from a fixed seed.
- **Dependencies.** Standard library only at runtime; matplotlib is an
  optional extra for the plot script.

## Scheduler comparison

`python -m elevator_sim compare` runs three seeded workloads of 300 passengers
released over 900 ticks in the default building. In `up-peak`, each trip is
with probability 0.9 from floor 1 to a random upper floor, otherwise between
two random floors; `down-peak` is the reverse; in `inter-floor` every ordered
pair of distinct floors is equally likely. Each workload runs at stop ticks 0
and 1 with all three schedulers on the identical request list (18 runs, a few
seconds). It prints a heading line and a table, reproduced verbatim:

```
Comparison: elevators 4, floors 51, capacity 10, passengers 300, window 900, seed 42
```

| workload    | stop_ticks | scheduler   | wait_avg | wait_p95 | wait_max | total_avg | total_p95 | total_max |
| ----------- | ---------- | ----------- | -------: | -------: | -------: | --------: | --------: | --------: |
| up-peak     | 0          | cost        |    26.94 |       48 |       57 |     52.48 |        86 |        97 |
| up-peak     | 0          | nearest     |    57.26 |      122 |      205 |     82.80 |       154 |       219 |
| up-peak     | 0          | round-robin |    44.94 |       87 |       98 |     70.48 |       119 |       134 |
| up-peak     | 1          | cost        |    28.38 |       49 |       66 |     58.95 |        95 |       112 |
| up-peak     | 1          | nearest     |    81.21 |      214 |      224 |    111.46 |       240 |       279 |
| up-peak     | 1          | round-robin |    49.66 |       97 |      111 |     79.25 |       134 |       156 |
| down-peak   | 0          | cost        |    20.44 |       50 |       66 |     45.98 |        93 |       113 |
| down-peak   | 0          | nearest     |   169.17 |      884 |     1136 |    194.71 |       899 |      1149 |
| down-peak   | 0          | round-robin |    45.22 |       87 |       95 |     70.76 |       119 |       139 |
| down-peak   | 1          | cost        |    21.66 |       53 |      102 |     50.72 |       103 |       140 |
| down-peak   | 1          | nearest     |   111.49 |      548 |     1071 |    141.06 |       567 |      1091 |
| down-peak   | 1          | round-robin |    49.52 |      100 |      145 |     79.21 |       136 |       159 |
| inter-floor | 0          | cost        |    14.40 |       36 |       60 |     32.57 |        65 |        77 |
| inter-floor | 0          | nearest     |    33.76 |       88 |       98 |     51.93 |       120 |       135 |
| inter-floor | 0          | round-robin |    43.12 |       86 |       95 |     61.29 |       112 |       135 |
| inter-floor | 1          | cost        |    18.69 |       44 |       75 |     40.42 |        77 |       104 |
| inter-floor | 1          | nearest     |    41.65 |      111 |      124 |     63.53 |       138 |       164 |
| inter-floor | 1          | round-robin |    53.21 |      101 |      112 |     74.75 |       131 |       152 |

Times are in ticks; `_avg` is the mean over all 300 passengers, `_p95` the
nearest-rank 95th percentile and `_max` the worst passenger.

**Reading.**

- The cost-based scheduler has the lowest value in every column of every
  group: on average and in the tail, for wait and for total time. Its
  `total_avg` is 52.48 against 70.48 (round robin) and 82.80 (nearest) in
  up-peak at stop ticks 0, and 32.57 against 51.93 and 61.29 in inter-floor.
  The tail follows: in down-peak at stop ticks 0 its `total_max` is 113
  against 139 and 1149. On this table it shows no trade-off between
  efficiency and fairness. That is an outcome, not a guarantee: its objective
  is the summed total time only, with no term for the worst wait.
- Nearest car is the weakest scheduler under both peak patterns, with a very
  long tail: in down-peak at stop ticks 0 its `wait_max` is 1136 ticks. In
  that run one car took 159 of the 300 passengers (round robin gives each car
  75), and one passenger requested at tick 10 boarded at tick 1146. Because it
  ignores load and assignments are final, a car that keeps being nearest keeps
  collecting passengers.
- The two baselines do diverge between average and tail. In inter-floor
  traffic nearest car has the lower averages (`total_avg` 51.93 against
  61.29 at stop ticks 0, 63.53 against 74.75 at stop ticks 1), while round
  robin has the lower `total_p95` (112 against 120, and 131 against 138).
- A one-tick stop cost raises the cost scheduler's `total_avg` in every
  workload (52.48 to 58.95, 45.98 to 50.72, 32.57 to 40.42) but does not
  change the ranking.

**Seed sensitivity.** Rerunning with `--seed 1` to `--seed 5` (by hand; not in
the table) gives the same ranking by `total_avg` in all six groups for every
seed: cost strictly lowest everywhere, round robin ahead of nearest car in
the four peak groups, and nearest car ahead of round robin in the two
inter-floor groups. The cost-based scheduler again had the lowest value in
every column of every group, and round robin again had the lower
inter-floor `total_p95` at every seed. Nearest car varies most between seeds:
its down-peak `total_avg` at stop ticks 0 ranged from 88.22 (seed 4) to
204.28 (seed 5).

**Sample positions.** The positions log of the sample file, drawn by
`scripts/plot_positions.py`. Elevator 0 carries passengers 1 and 2 up;
elevator 1 fetches passenger 3 from floor 20; elevators 2 and 3 never move,
so their lines overlap at floor 1:

![Floor of each elevator at every tick for the sample requests](docs/images/sample_positions.png)

**A busier run.** `examples/busy_requests.csv` holds 40 requests released over
200 ticks. It was drawn once from the seeded `inter-floor` workload (40
passengers, window 200, seed 42) and saved as a file, so it can be run and
plotted like any other input:

```sh
python -m elevator_sim run examples/busy_requests.csv
python scripts/plot_positions.py positions.csv --output docs/images/busy_positions.png
```

```
Scheduler: cost
Building: elevators 4, floors 51, capacity 10, stop ticks 0
Passengers served: 40
Simulation length: 230 ticks (log rows: 231)
Wait time: min 1, max 52, avg 11.40, median 8.00, p95 28
Total time: min 3, max 69, avg 30.02, median 28.50, p95 52
Served per elevator: elevator_0=14, elevator_1=7, elevator_2=13, elevator_3=6
Positions log: positions.csv
```

All four cars work. A car turns around at the last floor where it has work,
not at the top or bottom of the building, and a flat stretch is an idle car
staying where it stopped. The longest wait, 52 ticks, is the first request
(tick 11, floor 47 going down): its car passes floor 47 on the way up to
floor 50 and boards only passengers travelling its way, so it picks the
passenger up on the way back down.

![Floor of each elevator at every tick for the busier run](docs/images/busy_positions.png)

## Time spent

About 11 hours, including the time the agents were running.

## How it was built

Developed with Claude Code, using a chain of specialised agents that I ran one
stage at a time. A planning agent drafted the plan and I confirmed its worked
examples; a testing agent wrote the acceptance tests from the plan before any
code existed; an engineering agent implemented against them; a separate review
agent reported findings without editing; and the commands in this README were
then run for real. The plans are in `docs/plans/`. The agent setup is at
https://github.com/ssehrawat/claude-code-setup.

## Future improvements

- **Express elevators** that serve only a subset of floors, with sky lobbies
  and transfers for tall buildings.
- **Reassignment** of passengers who have not boarded yet, when a better car
  becomes available.
- **Idle-car parking** at floors chosen from the traffic pattern, for example
  the lobby during up-peak.
- **A cost that penalises long waits**, such as a squared wait term, to bound
  the tail explicitly rather than as a side effect.
- **A door model** with separate opening, dwell and closing times, and
  acceleration.
- **Multi-seed comparison** that reports means with confidence intervals
  instead of one seed.
- **Streaming the positions log** to disk during the run, so very long runs
  use constant memory.
