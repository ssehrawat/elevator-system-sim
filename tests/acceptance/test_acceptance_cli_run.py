"""Acceptance tests for the ``run`` subcommand of ``python -m elevator_sim``.

Covers acceptance criteria:

- 11 (command-line half): two ``run`` invocations with equal inputs give
  byte-identical positions log, passenger log and stdout.
- 20 / WE-15: the invalid file exits with status 1, prints every bad line with
  its number and exact reason, and creates or changes no log file.
- 22 (command-line half) / WE-16: a header-only file runs as the empty case.
- 23: a missing requests file exits 1 with an ``error:`` line; out-of-range
  options and an unknown scheduler exit 2.
- 24 / WE-16: ``run`` on ``examples/sample_requests.csv`` prints the WE-16 text
  exactly and writes both logs byte for byte.

Each test runs in its own temporary working directory, so default output
paths such as ``positions.csv`` never land in the repository.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest
from acceptance_support import (
    REQUEST_HEADER,
    SAMPLE_REQUESTS_PATH,
    CliOutcome,
    run_cli,
    subprocess_env,
    we1_full_positions,
)

EXIT_OK = 0
EXIT_INVALID_INPUT = 1
EXIT_USAGE = 2
SUBPROCESS_TIMEOUT_SECONDS = 120

POSITIONS_LOG = "positions.csv"
PASSENGER_LOG = "passengers.csv"
POSITIONS_HEADER = "time,elevator_0,elevator_1,elevator_2,elevator_3"

WE16_STDOUT_LINES = [
    "Scheduler: cost",
    "Building: elevators 4, floors 51, capacity 10, stop ticks 0",
    "Passengers served: 3",
    "Simulation length: 50 ticks (log rows: 51)",
    "Wait time: min 0, max 19, avg 6.33, median 0.00, p95 19",
    "Total time: min 36, max 50, avg 41.33, median 38.00, p95 50",
    "Served per elevator: elevator_0=2, elevator_1=1, elevator_2=0, elevator_3=0",
    "Positions log: positions.csv",
    "Passenger log: passengers.csv",
]
WE16_EMPTY_STDOUT_LINES = [
    "Scheduler: cost",
    "Building: elevators 4, floors 51, capacity 10, stop ticks 0",
    "Passengers served: 0",
    "Simulation length: 0 ticks (log rows: 1)",
    "No passengers: the request list is empty, so there are no wait or total "
    "times to report.",
    "Positions log: positions.csv",
]
WE16_PASSENGER_LOG_LINES = [
    "id,car,request_time,board_time,drop_time,wait_time,total_time",
    "passenger1,0,0,0,50,0,50",
    "passenger2,0,0,0,36,0,36",
    "passenger3,1,10,29,48,19,38",
]

WE15_FILE_NAME = "bad_requests.csv"
WE15_FILE_LINES = [
    REQUEST_HEADER,
    "0,p1,1,5",
    "0,p2,3,3",
    "1,p3,0,4",
    "2,p1,2,4",
    "-1,p4,1,2",
    "1.5,p5,1,2",
    "3,p6,1",
    "3,p7,1,2,9",
    "4,,1,2",
]
WE15_STDERR_LINES = [
    "error: bad_requests.csv has 8 invalid line(s):",
    "  line 3: source and dest are the same floor: 3",
    "  line 4: source floor 0 is outside 1..5",
    "  line 5: duplicate passenger id 'p1' (first used on line 2)",
    "  line 6: time is negative: -1",
    "  line 7: time is not an integer: '1.5'",
    "  line 8: expected 4 columns, found 3",
    "  line 9: expected 4 columns, found 5",
    "  line 10: passenger id is empty",
]


def text_of(lines: list[str]) -> str:
    """Join lines as printed: each one followed by a newline."""
    return "".join(f"{line}\n" for line in lines)


def lf_bytes(lines: list[str]) -> bytes:
    """Encode lines as a UTF-8 file with LF line endings."""
    return text_of(lines).encode("utf-8")


def expected_we1_positions_bytes() -> bytes:
    """Return the WE-16 positions log, byte for byte."""
    rows = [
        ",".join(str(value) for value in (tick, *floors))
        for tick, floors in enumerate(we1_full_positions())
    ]
    return lf_bytes([POSITIONS_HEADER, *rows])


def run_sample(cli: ModuleType, *extra_args: str) -> CliOutcome:
    """Run ``run`` on the repository's sample file with extra arguments."""
    return run_cli(cli, ["run", str(SAMPLE_REQUESTS_PATH), *extra_args])


# ---------------------------------------------------------------- criterion 24


@pytest.fixture
def sample_run(
    cli: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> CliOutcome:
    """Run the WE-16 command inside an empty temporary working directory."""
    monkeypatch.chdir(tmp_path)
    return run_sample(cli, "--passenger-log", PASSENGER_LOG)


def test_we16_run_exits_with_status_0(sample_run: CliOutcome) -> None:
    """Criterion 24: the WE-16 command succeeds."""
    assert sample_run.status == EXIT_OK, sample_run.stderr


def test_we16_run_prints_summary_exactly(sample_run: CliOutcome) -> None:
    """Criterion 24: stdout is exactly the nine WE-16 lines."""
    assert sample_run.stdout == text_of(WE16_STDOUT_LINES)


def test_we16_run_writes_positions_log_byte_for_byte(
    sample_run: CliOutcome, tmp_path: Path
) -> None:
    """Criterion 24: positions.csv has the header and rows 0,1,1,1,1..50,51,1,1,1."""
    assert (tmp_path / POSITIONS_LOG).read_bytes() == expected_we1_positions_bytes()


def test_we16_run_writes_passenger_log_byte_for_byte(
    sample_run: CliOutcome, tmp_path: Path
) -> None:
    """Criterion 24: passengers.csv has the header and the three WE-16 rows."""
    assert (tmp_path / PASSENGER_LOG).read_bytes() == lf_bytes(WE16_PASSENGER_LOG_LINES)


def test_run_without_passenger_log_option_writes_no_passenger_log(
    cli: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Interfaces: the passenger log line and file appear only when asked for."""
    monkeypatch.chdir(tmp_path)

    outcome = run_sample(cli)

    assert outcome.status == EXIT_OK, outcome.stderr
    assert outcome.stdout == text_of(WE16_STDOUT_LINES[:-1])
    assert not (tmp_path / PASSENGER_LOG).exists()


def test_run_writes_positions_log_to_the_requested_path(
    cli: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Interfaces: --positions-log chooses where the positions log goes."""
    monkeypatch.chdir(tmp_path)

    outcome = run_sample(cli, "--positions-log", "custom_positions.csv")

    assert outcome.status == EXIT_OK, outcome.stderr
    assert outcome.stdout.splitlines()[-1] == "Positions log: custom_positions.csv"
    custom_log = tmp_path / "custom_positions.csv"
    assert custom_log.read_bytes() == expected_we1_positions_bytes()
    assert not (tmp_path / POSITIONS_LOG).exists()


def test_we16_through_python_dash_m(tmp_path: Path) -> None:
    """Criterion 24: ``python -m elevator_sim run`` prints the WE-16 text."""
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "elevator_sim",
            "run",
            str(SAMPLE_REQUESTS_PATH),
            "--passenger-log",
            PASSENGER_LOG,
        ],
        cwd=tmp_path,
        env=subprocess_env(),
        capture_output=True,
        text=True,
        timeout=SUBPROCESS_TIMEOUT_SECONDS,
        check=False,
    )

    assert completed.returncode == EXIT_OK, completed.stderr
    assert completed.stdout == text_of(WE16_STDOUT_LINES)
    assert (tmp_path / POSITIONS_LOG).read_bytes() == expected_we1_positions_bytes()


# ---------------------------------------------------------------- criterion 11


def test_two_runs_give_byte_identical_stdout_and_logs(
    cli: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Criterion 11: equal inputs give byte-identical stdout and both logs."""
    outcomes: list[CliOutcome] = []
    for run_dir_name in ("first", "second"):
        run_dir = tmp_path / run_dir_name
        run_dir.mkdir()
        monkeypatch.chdir(run_dir)
        outcomes.append(run_sample(cli, "--passenger-log", PASSENGER_LOG))

    first_dir, second_dir = tmp_path / "first", tmp_path / "second"
    assert [outcome.status for outcome in outcomes] == [EXIT_OK, EXIT_OK]
    assert outcomes[0].stdout.encode() == outcomes[1].stdout.encode()
    for log_name in (POSITIONS_LOG, PASSENGER_LOG):
        assert (first_dir / log_name).read_bytes() == (
            second_dir / log_name
        ).read_bytes()


# ---------------------------------------------------------------- criterion 22


@pytest.fixture
def header_only_run(
    cli: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> CliOutcome:
    """Run ``run`` on a header-only requests file in a temporary directory."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "empty.csv").write_bytes(lf_bytes([REQUEST_HEADER]))
    return run_cli(cli, ["run", "empty.csv"])


def test_header_only_file_prints_the_empty_case(header_only_run: CliOutcome) -> None:
    """Criterion 22 / WE-16: the header-only output is the six stated lines."""
    assert header_only_run.status == EXIT_OK, header_only_run.stderr
    assert header_only_run.stdout == text_of(WE16_EMPTY_STDOUT_LINES)


def test_header_only_file_logs_one_row(
    header_only_run: CliOutcome, tmp_path: Path
) -> None:
    """Criterion 22 / WE-16: the log holds the header and 0,1,1,1,1."""
    expected = lf_bytes([POSITIONS_HEADER, "0,1,1,1,1"])

    assert (tmp_path / POSITIONS_LOG).read_bytes() == expected


# ---------------------------------------------------------------- criterion 20


def write_we15_file(directory: Path) -> None:
    """Write the WE-15 invalid requests file into ``directory``."""
    (directory / WE15_FILE_NAME).write_bytes(lf_bytes(WE15_FILE_LINES))


def test_we15_invalid_file_exits_1_and_lists_every_bad_line(
    cli: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Criterion 20 / WE-15: status 1 and the exact nine stderr lines."""
    monkeypatch.chdir(tmp_path)
    write_we15_file(tmp_path)

    outcome = run_cli(cli, ["run", WE15_FILE_NAME, "--floors", "5"])

    assert outcome.status == EXIT_INVALID_INPUT
    assert outcome.stderr.splitlines() == WE15_STDERR_LINES
    assert outcome.stdout == ""


def test_we15_invalid_file_creates_neither_log(
    cli: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Criterion 20: no positions log and no passenger log are created."""
    monkeypatch.chdir(tmp_path)
    write_we15_file(tmp_path)

    outcome = run_cli(
        cli,
        ["run", WE15_FILE_NAME, "--floors", "5", "--passenger-log", PASSENGER_LOG],
    )

    assert outcome.status == EXIT_INVALID_INPUT
    assert not (tmp_path / POSITIONS_LOG).exists()
    assert not (tmp_path / PASSENGER_LOG).exists()


def test_we15_invalid_file_leaves_existing_logs_unchanged(
    cli: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Interfaces: for a bad requests file no output file is changed."""
    monkeypatch.chdir(tmp_path)
    write_we15_file(tmp_path)
    previous_content = b"previous run\n"
    for log_name in (POSITIONS_LOG, PASSENGER_LOG):
        (tmp_path / log_name).write_bytes(previous_content)

    outcome = run_cli(
        cli,
        ["run", WE15_FILE_NAME, "--floors", "5", "--passenger-log", PASSENGER_LOG],
    )

    assert outcome.status == EXIT_INVALID_INPUT
    for log_name in (POSITIONS_LOG, PASSENGER_LOG):
        assert (tmp_path / log_name).read_bytes() == previous_content


# ---------------------------------------------------------------- criterion 23


def test_missing_requests_file_exits_1_with_error_line(
    cli: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Criterion 23: a missing file exits 1 with a stderr line ``error:...``."""
    monkeypatch.chdir(tmp_path)

    outcome = run_cli(cli, ["run", "no_such_requests.csv"])

    assert outcome.status == EXIT_INVALID_INPUT
    assert any(line.startswith("error:") for line in outcome.stderr.splitlines())
    assert not (tmp_path / POSITIONS_LOG).exists()


def test_unwritable_positions_log_exits_1_with_error_line(
    cli: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Interfaces: an output file that cannot be written exits 1 with error:."""
    monkeypatch.chdir(tmp_path)
    directory_in_the_way = tmp_path / "occupied"
    directory_in_the_way.mkdir()

    outcome = run_sample(cli, "--positions-log", str(directory_in_the_way))

    assert outcome.status == EXIT_INVALID_INPUT
    assert any(line.startswith("error:") for line in outcome.stderr.splitlines())


@pytest.mark.parametrize(
    "bad_option",
    [
        ["--elevators", "0"],
        ["--floors", "1"],
        ["--capacity", "0"],
        ["--stop-ticks", "-1"],
        ["--scheduler", "fastest"],
    ],
    ids=["elevators 0", "floors 1", "capacity 0", "stop-ticks -1", "unknown scheduler"],
)
def test_run_usage_error_exits_2(
    cli: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    bad_option: list[str],
) -> None:
    """Criterion 23: each out-of-range option exits with status 2."""
    monkeypatch.chdir(tmp_path)

    outcome = run_sample(cli, *bad_option)

    assert outcome.status == EXIT_USAGE
    assert not (tmp_path / POSITIONS_LOG).exists()


@pytest.mark.parametrize("scheduler_name", ["cost", "nearest", "round-robin"])
def test_run_accepts_each_scheduler_name(
    cli: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    scheduler_name: str,
) -> None:
    """Interfaces: --scheduler accepts cost, nearest and round-robin."""
    monkeypatch.chdir(tmp_path)

    outcome = run_sample(cli, "--scheduler", scheduler_name)

    assert outcome.status == EXIT_OK, outcome.stderr
    assert outcome.stdout.splitlines()[0] == f"Scheduler: {scheduler_name}"
