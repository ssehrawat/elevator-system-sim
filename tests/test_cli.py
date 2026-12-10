"""Unit tests for elevator_sim.cli, run in-process plus one subprocess smoke test."""

from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

from elevator_sim.cli import main

REPO_ROOT = Path(__file__).resolve().parent.parent
HEADER = "time,id,source,dest\n"


@dataclass(frozen=True)
class Outcome:
    """Exit status and captured output of one ``main`` call."""

    status: int
    stdout: str
    stderr: str


def invoke(argv: Sequence[str]) -> Outcome:
    """Call ``main`` and fold argparse's SystemExit into the status."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            status = main(list(argv))
        except SystemExit as exit_signal:
            status = exit_status(exit_signal)
    return Outcome(status, out.getvalue(), err.getvalue())


def exit_status(exit_signal: SystemExit) -> int:
    """Translate SystemExit the way the shell would: None is 0, text is 1."""
    if exit_signal.code is None:
        return 0
    return exit_signal.code if isinstance(exit_signal.code, int) else 1


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Run each test inside its own empty directory."""
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_no_subcommand_is_a_usage_error(workdir: Path) -> None:
    """Running with no arguments exits 2 and prints usage."""
    outcome = invoke([])

    assert outcome.status == 2
    assert "usage:" in outcome.stderr


def test_non_integer_option_is_a_usage_error(workdir: Path) -> None:
    """Text where a number belongs is rejected by argparse."""
    assert invoke(["compare", "--seed", "abc"]).status == 2


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (
            ["run", "x.csv", "--floors", "1"],
            "argument --floors: must be at least 2, got 1",
        ),
        (
            ["run", "x.csv", "--stop-ticks", "-1"],
            "argument --stop-ticks: must be at least 0, got -1",
        ),
        (
            ["compare", "--passengers", "0"],
            "argument --passengers: must be at least 1, got 0",
        ),
        (["compare", "--window", "x"], "argument --window: not an integer: 'x'"),
    ],
)
def test_range_error_names_the_option_typed(
    workdir: Path, argv: list[str], message: str
) -> None:
    """Usage errors name the command-line option, not an internal field."""
    outcome = invoke(argv)

    assert outcome.status == 2
    assert message in outcome.stderr


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (["--positions-log", "one.csv"], "--positions-log would overwrite"),
        (["--passenger-log", "./one.csv"], "--passenger-log would overwrite"),
        (
            ["--positions-log", "out.csv", "--passenger-log", "sub/../out.csv"],
            "--positions-log and --passenger-log name the same file",
        ),
    ],
)
def test_clashing_output_paths_are_usage_errors(
    workdir: Path, extra: list[str], message: str
) -> None:
    """No output may overwrite the requests file or the other log."""
    requests_text = HEADER + "0,a,1,2\n"
    (workdir / "one.csv").write_text(requests_text, encoding="utf-8")

    outcome = invoke(["run", "one.csv", *extra])

    assert outcome.status == 2
    assert message in outcome.stderr
    assert (workdir / "one.csv").read_text(encoding="utf-8") == requests_text
    assert not (workdir / "out.csv").exists()


def test_request_outside_a_smaller_building_is_rejected(workdir: Path) -> None:
    """--floors applies to validation: floor 51 is invalid in a 10-floor building."""
    sample = REPO_ROOT / "examples" / "sample_requests.csv"

    outcome = invoke(["run", str(sample), "--floors", "10"])

    assert outcome.status == 1
    assert "  line 2: dest floor 51 is outside 1..10" in outcome.stderr.splitlines()
    assert not (workdir / "positions.csv").exists()


def test_non_utf8_requests_file_exits_1(workdir: Path) -> None:
    """Undecodable bytes are a status-1 input error, not a traceback."""
    (workdir / "bad.csv").write_bytes(HEADER.encode() + b"0,\xff,1,2\n")

    outcome = invoke(["run", "bad.csv"])

    assert outcome.status == 1
    assert outcome.stderr.splitlines() == [
        "error: bad.csv has 1 invalid line(s):",
        "  line 2: not valid UTF-8 text",
    ]


def test_passenger_log_in_missing_directory_exits_1(workdir: Path) -> None:
    """A second unwritable output is reported like the first."""
    (workdir / "one.csv").write_text(HEADER + "0,a,1,2\n", encoding="utf-8")

    outcome = invoke(["run", "one.csv", "--passenger-log", "nowhere/p.csv"])

    assert outcome.status == 1
    assert outcome.stderr.startswith("error: cannot write log file:")
    assert outcome.stdout == ""


def test_stop_ticks_and_scheduler_appear_in_summary(workdir: Path) -> None:
    """The summary echoes the options that shaped the run."""
    (workdir / "one.csv").write_text(HEADER + "0,a,1,3\n", encoding="utf-8")

    outcome = invoke(
        ["run", "one.csv", "--stop-ticks", "2", "--scheduler", "round-robin"]
    )

    assert outcome.stdout.splitlines()[:2] == [
        "Scheduler: round-robin",
        "Building: elevators 4, floors 51, capacity 10, stop ticks 2",
    ]


def test_compare_with_small_settings_prints_eighteen_rows(workdir: Path) -> None:
    """The heading, a blank line, header, separator and 18 rows."""
    outcome = invoke(
        ["compare", "--elevators", "2", "--floors", "8", "--passengers", "5"]
    )

    lines = outcome.stdout.splitlines()
    assert outcome.status == 0
    assert lines[0] == (
        "Comparison: elevators 2, floors 8, capacity 10, passengers 5, "
        "window 900, seed 42"
    )
    assert (lines[1], len(lines)) == ("", 2 + 2 + 18)


def test_help_names_the_documented_metavar(workdir: Path) -> None:
    """``run --help`` exits 0 and shows REQUESTS_CSV."""
    outcome = invoke(["run", "--help"])

    assert outcome.status == 0
    assert "REQUESTS_CSV" in outcome.stdout


def test_python_dash_m_compare_smoke(tmp_path: Path) -> None:
    """The module entry point runs in a fresh interpreter."""
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT / "src")}

    completed = subprocess.run(
        [sys.executable, "-m", "elevator_sim", "compare", "--passengers", "3"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.startswith("Comparison: elevators 4")
