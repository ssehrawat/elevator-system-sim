"""Unit tests for scripts/plot_positions.py, loaded in-process from its path.

The missing-matplotlib branch is simulated by blocking the import, so both
branches run on a machine that has matplotlib installed.
"""

from __future__ import annotations

import ast
import contextlib
import importlib.util
import io
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "plot_positions.py"
HAS_MATPLOTLIB = importlib.util.find_spec("matplotlib") is not None
PNG_MAGIC = b"\x89PNG"


def load_script() -> ModuleType:
    """Execute the script file as a new module, without running its entry point."""
    spec = importlib.util.spec_from_file_location("plot_positions", SCRIPT_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def plot_script() -> ModuleType:
    """Load the script once for the tests that only call its functions."""
    return load_script()


def run_script(plot_script: ModuleType, *argv: str) -> tuple[int, str]:
    """Call the script's ``main``; return its status and stderr."""
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        status = plot_script.main(list(argv))
    return status, err.getvalue()


def write_log(directory: Path, text: str) -> Path:
    """Write a positions log and return its path."""
    path = directory / "log.csv"
    path.write_text(text, encoding="utf-8")
    return path


def test_reads_ticks_and_floors_per_car(
    plot_script: ModuleType, tmp_path: Path
) -> None:
    """Columns after ``time`` become one floor series per elevator."""
    path = write_log(tmp_path, "time,elevator_0,elevator_1\n0,1,1\n1,2,1\n")

    assert plot_script.read_positions_log(path) == ([0, 1], [[1, 2], [1, 1]])


@pytest.mark.parametrize(
    ("text", "fragment"),
    [
        ("tick,elevator_0\n0,1\n", "header must be"),
        ("time\n0\n", "header must be"),
        ("time,elevator_0\n0,1,1\n", "wrong column count"),
        ("time,elevator_0\n0,up\n", "line 2: cells must be integers"),
    ],
)
def test_malformed_log_exits_1(
    plot_script: ModuleType, tmp_path: Path, text: str, fragment: str
) -> None:
    """A file not written by the simulator is refused with a reason."""
    status, stderr = run_script(plot_script, str(write_log(tmp_path, text)))

    assert status == 1
    assert stderr.startswith("error:")
    assert fragment in stderr


def test_script_does_not_import_the_package() -> None:
    """It must run without ``src`` on the import path, so no elevator_sim import."""
    tree = ast.parse(SCRIPT_PATH.read_text(encoding="utf-8"))
    imported = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {
        node.module.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    }

    assert "elevator_sim" not in imported
    assert imported - {"matplotlib"} <= set(sys.stdlib_module_names)


def test_script_loads_and_runs_with_the_package_unimportable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Blocking ``elevator_sim`` at runtime also catches imports the AST check misses.

    With matplotlib blocked as well, the only acceptable failure is the
    install hint; an ``elevator_sim`` import would name the package instead.
    """
    for module_name in list(sys.modules):
        if module_name.partition(".")[0] == "elevator_sim":
            monkeypatch.delitem(sys.modules, module_name)
    monkeypatch.setitem(sys.modules, "elevator_sim", None)
    monkeypatch.setitem(sys.modules, "matplotlib", None)
    path = write_log(tmp_path, "time,elevator_0\n0,1\n1,2\n")

    status, stderr = run_script(load_script(), str(path))

    assert status == 1
    assert 'pip install -e ".[plot]"' in stderr
    assert "elevator_sim" not in stderr


def test_missing_log_exits_1(plot_script: ModuleType, tmp_path: Path) -> None:
    """A path that does not exist is an error, not a traceback."""
    status, stderr = run_script(plot_script, str(tmp_path / "absent.csv"))

    assert status == 1
    assert stderr.startswith("error:")


def test_blocked_matplotlib_prints_install_hint(
    plot_script: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without matplotlib the script names the extra and writes nothing."""
    monkeypatch.setitem(sys.modules, "matplotlib", None)
    path = write_log(tmp_path, "time,elevator_0\n0,1\n1,2\n")

    status, stderr = run_script(plot_script, str(path))

    assert status == 1
    assert 'pip install -e ".[plot]"' in stderr
    assert not path.with_suffix(".png").exists()


@pytest.mark.skipif(not HAS_MATPLOTLIB, reason="matplotlib is not installed")
def test_default_output_is_beside_the_log(
    plot_script: ModuleType, tmp_path: Path
) -> None:
    """Without --output the PNG takes the log's name with a .png suffix."""
    path = write_log(tmp_path, "time,elevator_0\n0,1\n1,2\n2,2\n")

    status, stderr = run_script(plot_script, str(path))

    assert status == 0, stderr
    assert path.with_suffix(".png").read_bytes().startswith(PNG_MAGIC)
