"""Acceptance tests on the finished repository's files and tooling.

Covers acceptance criteria:

- 31: every import under ``src/elevator_sim`` is the standard library or
  ``elevator_sim`` itself, and ``pyproject.toml`` declares no runtime
  dependencies.
- 32 (partly): ``ruff check .`` and ``mypy --strict src`` pass. They run only
  where the tool is installed. The ``pytest`` leg of this criterion is the run
  of the whole suite itself and is not invoked from inside it.
- 33: ``examples/sample_requests.csv`` holds exactly the WE-1 header and rows.
- 34: ``scripts/plot_positions.py`` exits 1 naming ``pip install -e ".[plot]"``
  without matplotlib, and writes a non-empty PNG with it. Only the branch that
  matches the current environment runs; the other is skipped.
- 35: ``README.md`` has the five required headings, names express elevators
  under future improvements, and records the time spent or the owner marker.
- 36: the CI workflow exists.
"""

from __future__ import annotations

import ast
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest
import tomllib
from acceptance_support import PACKAGE_DIR, REPO_ROOT, SAMPLE_REQUESTS_PATH

PACKAGE_NAME = "elevator_sim"
TOOL_TIMEOUT_SECONDS = 600
PLOT_TIMEOUT_SECONDS = 300
PLOT_SCRIPT = REPO_ROOT / "scripts" / "plot_positions.py"
PLOT_INSTALL_HINT = 'pip install -e ".[plot]"'
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
README_PATH = REPO_ROOT / "README.md"
OWNER_MARKER = "OWNER INPUT REQUIRED"
REQUIRED_README_HEADINGS = [
    "## How to run",
    "## Time spent",
    "## Assumptions, simplifications and trade-offs",
    "## Future improvements",
    "## Scheduler comparison",
]
CI_FILES = [
    ".github/workflows/ci.yml",
]
MATPLOTLIB_INSTALLED = importlib.util.find_spec("matplotlib") is not None


# ---------------------------------------------------------------- criterion 31


def package_source_files() -> list[Path]:
    """Return every Python file of the package under ``src``."""
    return sorted(PACKAGE_DIR.rglob("*.py"))


def absolute_import_roots(source_path: Path) -> set[str]:
    """Return the top-level module names a file imports absolutely."""
    tree = ast.parse(source_path.read_text(encoding="utf-8"), filename=str(source_path))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots.add(node.module.split(".")[0])
    return roots


def test_package_imports_only_standard_library_and_itself() -> None:
    """Criterion 31: no third-party import anywhere under src/elevator_sim."""
    source_files = package_source_files()
    assert source_files, f"no Python files under {PACKAGE_DIR}"

    foreign = {
        f"{path.relative_to(REPO_ROOT).as_posix()}: {root}"
        for path in source_files
        for root in absolute_import_roots(path)
        if root != PACKAGE_NAME and root not in sys.stdlib_module_names
    }

    assert foreign == set()


def test_pyproject_declares_no_runtime_dependencies() -> None:
    """Criterion 31: [project] dependencies is empty."""
    pyproject = tomllib.loads(
        (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    )
    project = pyproject["project"]

    assert project.get("dependencies", []) == []
    assert "dependencies" not in project.get("dynamic", [])


# ---------------------------------------------------------------- criterion 32


def run_tool(arguments: list[str]) -> subprocess.CompletedProcess[str]:
    """Run ``python -m <tool> ...`` from the repository root."""
    return subprocess.run(
        [sys.executable, "-m", *arguments],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=TOOL_TIMEOUT_SECONDS,
        check=False,
    )


@pytest.mark.skipif(
    importlib.util.find_spec("ruff") is None, reason="ruff is not installed here"
)
def test_ruff_check_passes_on_the_repository() -> None:
    """Criterion 32: ``ruff check .`` reports nothing on the finished repo."""
    assert package_source_files(), f"no Python files under {PACKAGE_DIR}"

    completed = run_tool(["ruff", "check", "--no-cache", "."])

    assert completed.returncode == 0, completed.stdout + completed.stderr


@pytest.mark.skipif(
    importlib.util.find_spec("mypy") is None, reason="mypy is not installed here"
)
def test_mypy_strict_passes_on_src() -> None:
    """Criterion 32: ``mypy --strict src`` reports no errors."""
    assert package_source_files(), f"no Python files under {PACKAGE_DIR}"

    completed = run_tool(["mypy", "--strict", "src"])

    assert completed.returncode == 0, completed.stdout + completed.stderr


# ---------------------------------------------------------------- criterion 33


def test_sample_requests_file_is_exactly_the_we1_input() -> None:
    """Criterion 33: the header and the three WE-1 rows, nothing else."""
    lines = SAMPLE_REQUESTS_PATH.read_text(encoding="utf-8-sig").splitlines()

    assert lines == [
        "time,id,source,dest",
        "0,passenger1,1,51",
        "0,passenger2,1,37",
        "10,passenger3,20,1",
    ]


# ---------------------------------------------------------------- criterion 34


def write_small_positions_log(directory: Path) -> Path:
    """Write a three-tick, two-elevator positions log for the plot script."""
    path = directory / "positions.csv"
    path.write_bytes(b"time,elevator_0,elevator_1\n0,1,1\n1,2,1\n2,3,2\n")
    return path


def run_plot_script(directory: Path) -> tuple[subprocess.CompletedProcess[str], Path]:
    """Run the plot script on a small log and return its outcome and PNG path."""
    positions_path = write_small_positions_log(directory)
    png_path = directory / "positions.png"
    completed = subprocess.run(
        [
            sys.executable,
            str(PLOT_SCRIPT),
            str(positions_path),
            "--output",
            str(png_path),
        ],
        cwd=directory,
        capture_output=True,
        text=True,
        timeout=PLOT_TIMEOUT_SECONDS,
        check=False,
    )
    return completed, png_path


@pytest.mark.skipif(MATPLOTLIB_INSTALLED, reason="matplotlib is installed here")
def test_plot_script_without_matplotlib_exits_1_naming_the_extra(
    tmp_path: Path,
) -> None:
    """Criterion 34: without matplotlib, status 1 and the install hint."""
    assert PLOT_SCRIPT.is_file(), f"missing {PLOT_SCRIPT}"

    completed, png_path = run_plot_script(tmp_path)

    assert completed.returncode == 1
    assert PLOT_INSTALL_HINT in completed.stdout + completed.stderr
    assert not png_path.exists()


@pytest.mark.skipif(not MATPLOTLIB_INSTALLED, reason="matplotlib is not installed")
def test_plot_script_with_matplotlib_writes_a_png(tmp_path: Path) -> None:
    """Criterion 34: with matplotlib, a non-empty PNG file is written."""
    completed, png_path = run_plot_script(tmp_path)

    assert completed.returncode == 0, completed.stdout + completed.stderr
    content = png_path.read_bytes()
    assert content.startswith(PNG_SIGNATURE)
    assert len(content) > len(PNG_SIGNATURE)


# ---------------------------------------------------------------- criterion 35


def readme_sections() -> dict[str, str]:
    """Split README.md into ``## `` sections keyed by their heading line."""
    sections: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in README_PATH.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            current = sections.setdefault(line.rstrip(), [])
        elif current is not None:
            current.append(line)
    return {heading: "\n".join(body) for heading, body in sections.items()}


@pytest.mark.parametrize("heading", REQUIRED_README_HEADINGS)
def test_readme_has_required_heading(heading: str) -> None:
    """Criterion 35: each required heading is a line of README.md."""
    assert heading in readme_sections()


def test_readme_future_improvements_names_express_elevators() -> None:
    """Criterion 35: express elevators are listed under future improvements."""
    improvements = readme_sections()["## Future improvements"]

    assert re.search(r"express elevators?", improvements, re.IGNORECASE)


def test_readme_time_spent_holds_a_figure_or_the_owner_marker() -> None:
    """Criterion 35: the owner's figure, or the OWNER INPUT REQUIRED marker."""
    time_spent = readme_sections()["## Time spent"]

    assert OWNER_MARKER in time_spent or re.search(r"\d", time_spent)


# ---------------------------------------------------------------- criterion 36


@pytest.mark.parametrize("relative_path", CI_FILES)
def test_ci_file_exists(relative_path: str) -> None:
    """Criterion 36: the CI workflow is present."""
    assert (REPO_ROOT / relative_path).is_file()
