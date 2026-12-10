"""Command line: ``run`` simulates a request file, ``compare`` the schedulers.

Exit statuses: 0 on success, 1 when the request file is invalid or unreadable
or an output file cannot be written (an ``error:`` message goes to stderr),
2 for usage errors including out-of-range option values and output paths
that would overwrite the request file or each other. A simulation that
stalls is a bug and is deliberately not caught.

Exports: main.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from elevator_sim.compare import (
    MIN_PASSENGERS,
    MIN_WINDOW,
    format_comparison,
    run_comparison,
)
from elevator_sim.engine import run_simulation
from elevator_sim.loader import RequestFileError, load_requests
from elevator_sim.models import (
    MIN_CAPACITY,
    MIN_ELEVATORS,
    MIN_FLOORS,
    MIN_STOP_TICKS,
    SimulationConfig,
)
from elevator_sim.output import format_summary, write_passenger_log, write_positions_log
from elevator_sim.schedulers import SCHEDULER_NAMES, make_scheduler
from elevator_sim.stats import summarize

EXIT_OK = 0
EXIT_FAILURE = 1
RUN_COMMAND = "run"
COMPARE_COMMAND = "compare"
DEFAULT_CONFIG = SimulationConfig()
DEFAULT_SCHEDULER = "cost"
DEFAULT_POSITIONS_LOG = "positions.csv"
DEFAULT_PASSENGERS = 300
DEFAULT_WINDOW = 900
DEFAULT_SEED = 42


def main(argv: Sequence[str] | None = None) -> int:
    """Parse ``argv`` (default: the process arguments), run, return the status.

    Usage errors leave through argparse as ``SystemExit(2)``.
    """
    parser = _build_parser()
    args = parser.parse_args(argv)
    config = SimulationConfig(
        elevators=args.elevators,
        floors=args.floors,
        capacity=args.capacity,
        stop_ticks=args.stop_ticks,
    )
    if args.command == COMPARE_COMMAND:
        return _compare(args, config)
    clash = _output_path_clash(args.requests, args.positions_log, args.passenger_log)
    if clash is not None:
        parser.error(clash)
    return _run(args, config)


def _integer_at_least(minimum: int) -> Callable[[str], int]:
    """Return an argparse ``type`` that accepts integers of at least ``minimum``.

    WHY validate in argparse: its message names the option the user typed,
    such as ``argument --stop-ticks: must be at least 0, got -1``.
    """

    def parse(text: str) -> int:
        try:
            value = int(text)
        except ValueError as error:
            raise argparse.ArgumentTypeError(f"not an integer: {text!r}") from error
        if value < minimum:
            raise argparse.ArgumentTypeError(f"must be at least {minimum}, got {value}")
        return value

    return parse


def _add_bounded_option(
    parser: argparse.ArgumentParser, flag: str, meaning: str, minimum: int, default: int
) -> None:
    """Add an integer option whose help states its meaning, minimum and default."""
    parser.add_argument(
        flag,
        type=_integer_at_least(minimum),
        default=default,
        help=f"{meaning}, at least {minimum} (default: %(default)s)",
    )


def _build_parser() -> argparse.ArgumentParser:
    """Build the parser with its ``run`` and ``compare`` subcommands."""
    building = argparse.ArgumentParser(add_help=False)
    for flag, meaning, minimum, default in (
        ("--elevators", "number of cars", MIN_ELEVATORS, DEFAULT_CONFIG.elevators),
        ("--floors", "number of floors", MIN_FLOORS, DEFAULT_CONFIG.floors),
        ("--capacity", "passengers per car", MIN_CAPACITY, DEFAULT_CONFIG.capacity),
    ):
        _add_bounded_option(building, flag, meaning, minimum, default)
    parser = argparse.ArgumentParser(
        prog=_program_name(), description="Destination-dispatch elevator simulator."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser(
        RUN_COMMAND,
        parents=[building],
        help="simulate a request file and print statistics",
        description="Simulate a request file, write the positions log and print "
        "wait and total time statistics.",
    )
    _add_run_options(run)
    compare = commands.add_parser(
        COMPARE_COMMAND,
        parents=[building],
        help="compare the schedulers on seeded traffic",
        description="Run three workloads at stop ticks 0 and 1 with all three "
        "schedulers (18 runs) and print a Markdown table. There is no "
        "--stop-ticks option because the comparison sets it itself.",
    )
    _add_compare_options(compare)
    return parser


def _add_run_options(run: argparse.ArgumentParser) -> None:
    """Add the request file, stop cost, scheduler and log options of ``run``."""
    run.add_argument(
        "requests",
        metavar="REQUESTS_CSV",
        help="CSV file with the header time,id,source,dest",
    )
    _add_bounded_option(
        run,
        "--stop-ticks",
        "ticks a car stays at a floor after anyone boards or alights",
        MIN_STOP_TICKS,
        DEFAULT_CONFIG.stop_ticks,
    )
    run.add_argument(
        "--scheduler",
        choices=SCHEDULER_NAMES,
        default=DEFAULT_SCHEDULER,
        help="cost: lowest added total passenger time; nearest: smallest floor "
        "distance, ignores direction and load; round-robin: next car in turn "
        "(default: %(default)s)",
    )
    run.add_argument(
        "--positions-log",
        default=DEFAULT_POSITIONS_LOG,
        help="CSV of each car's floor at every tick; always written, "
        "overwriting any existing file (default: %(default)s)",
    )
    run.add_argument(
        "--passenger-log",
        help="also write each passenger's request, board, drop, wait and total "
        "times to this CSV (off unless given)",
    )


def _add_compare_options(compare: argparse.ArgumentParser) -> None:
    """Add the traffic size and seed options of ``compare``."""
    _add_bounded_option(
        compare,
        "--passengers",
        "passengers per workload",
        MIN_PASSENGERS,
        DEFAULT_PASSENGERS,
    )
    _add_bounded_option(
        compare, "--window", "arrival window in ticks", MIN_WINDOW, DEFAULT_WINDOW
    )
    compare.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help="random seed (default: %(default)s)",
    )
    # WHY: the comparison sets stop ticks itself; a default keeps one config path.
    compare.set_defaults(stop_ticks=DEFAULT_CONFIG.stop_ticks)


def _program_name() -> str:
    """Name for usage lines: the console script, or the ``python -m`` form.

    WHY: under ``python -m`` Python 3.11 reports the program as ``__main__.py``;
    the stem drops the ``.exe`` of a Windows console-script launcher.
    """
    launched_as = Path(sys.argv[0]).stem
    if launched_as in ("", "__main__"):
        return "python -m elevator_sim"
    return launched_as


def _output_path_clash(
    requests: str, positions_log: str, passenger_log: str | None
) -> str | None:
    """Describe an output path that would overwrite another file of the run.

    Returns None when the request file and both logs are distinct files.
    """

    def same_file(first: str, second: str) -> bool:
        return os.path.normcase(Path(first).resolve()) == os.path.normcase(
            Path(second).resolve()
        )

    if same_file(positions_log, requests):
        return "--positions-log would overwrite the requests file"
    if passenger_log is None:
        return None
    if same_file(passenger_log, requests):
        return "--passenger-log would overwrite the requests file"
    if same_file(passenger_log, positions_log):
        return "--positions-log and --passenger-log name the same file"
    return None


def _run(args: argparse.Namespace, config: SimulationConfig) -> int:
    """Simulate the request file, write the logs, then print the summary."""
    try:
        requests = load_requests(Path(args.requests), config.floors)
    except RequestFileError as error:
        _print_error(f"{args.requests} has {len(error.errors)} invalid line(s):")
        for row_error in error.errors:
            print(f"  line {row_error.line}: {row_error.reason}", file=sys.stderr)
        return EXIT_FAILURE
    except OSError as error:
        _print_error(f"cannot read requests file: {error}")
        return EXIT_FAILURE
    simulation = run_simulation(requests, config, make_scheduler(args.scheduler))
    try:
        write_positions_log(simulation.positions, Path(args.positions_log))
        if args.passenger_log is not None:
            write_passenger_log(simulation.passengers, Path(args.passenger_log))
    except OSError as error:
        _print_error(f"cannot write log file: {error}")
        return EXIT_FAILURE
    print(format_summary(summarize(simulation), config, args.scheduler))
    print(f"Positions log: {args.positions_log}")
    if args.passenger_log is not None:
        print(f"Passenger log: {args.passenger_log}")
    return EXIT_OK


def _compare(args: argparse.Namespace, config: SimulationConfig) -> int:
    """Run the 18-run comparison and print its heading line and table."""
    rows = run_comparison(
        config, passengers=args.passengers, window=args.window, seed=args.seed
    )
    print(
        f"Comparison: elevators {config.elevators}, floors {config.floors}, "
        f"capacity {config.capacity}, passengers {args.passengers}, "
        f"window {args.window}, seed {args.seed}"
    )
    print()
    print(format_comparison(rows))
    return EXIT_OK


def _print_error(message: str) -> None:
    """Report a status-1 failure in the ``error:`` form scripts can grep for."""
    print(f"error: {message}", file=sys.stderr)
