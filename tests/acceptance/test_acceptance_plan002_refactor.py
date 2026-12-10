"""Acceptance tests for PLAN-002, the review-blocker cleanup refactoring.

Covers acceptance criteria and worked examples of
``docs/plans/PLAN-002-review-blocker-cleanup.md``:

- 2 / WE-4: ``workloads`` names its three workloads and ``MIN_WINDOW``, and
  ``WORKLOAD_NAMES`` is built from those names in order.
- 3: ``MIN_WINDOW`` has one definition, in ``workloads``; ``compare.py`` only
  imports it.
- 4: a ``Car`` built without a floor starts at ``models.LOWEST_FLOOR``, and
  ``car.py`` gives the ``floor`` parameter no literal default.
- 5: no function in ``cli.py`` or ``compare.py`` binds a local named
  ``result``.
- 6 / WE-2: the ``generate_workload`` range error message is unchanged.
- WE-1 and WE-3: the ``run`` and ``compare`` output is unchanged.

Criterion 1 is the run of the whole ``tests/acceptance`` directory, which also
holds the PLAN-001 tests. Criterion 7 (ruff and mypy) is enforced by
``test_acceptance_repository.py``.

The source-text criteria (3, 4 and 5) are checked on the parsed syntax tree,
so comments and docstrings cannot produce a false result.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from types import ModuleType

import pytest
from acceptance_support import PACKAGE_DIR, SAMPLE_REQUESTS_PATH, run_cli

EXIT_OK = 0

CLI_SOURCE = PACKAGE_DIR / "cli.py"
COMPARE_SOURCE = PACKAGE_DIR / "compare.py"
CAR_SOURCE = PACKAGE_DIR / "car.py"

VAGUE_LOCAL_NAME = "result"
WINDOW_CONSTANT_NAME = "MIN_WINDOW"
CAR_CLASS_NAME = "Car"
CAR_CONSTRUCTOR_NAME = "__init__"
FLOOR_PARAMETER_NAME = "floor"

# Criterion 2, in the order WORKLOAD_NAMES must list the workloads.
WORKLOAD_CONSTANTS: tuple[tuple[str, str], ...] = (
    ("UP_PEAK", "up-peak"),
    ("DOWN_PEAK", "down-peak"),
    ("INTER_FLOOR", "inter-floor"),
)
EXPECTED_MIN_WINDOW = 1

# Criterion 4: Car(0, 10, 0).
CAR_INDEX = 0
CAR_CAPACITY = 10
CAR_STOP_TICKS = 0

# WE-2.
WE2_ARGUMENTS: dict[str, int] = {"passengers": 1, "floors": 1, "window": 1, "seed": 0}
WE2_WORKLOAD = "up-peak"
WE2_MESSAGE = "need passengers >= 0, floors >= 2 and window >= 1; got 1, 1 and 1"

# WE-1.
WE1_PASSENGER_LOG = "passengers.csv"
WE1_STDOUT_LINES = [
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

# WE-3.
WE3_FIRST_DATA_ROW = (
    "| up-peak     | 0          | cost        |    26.94 |       48 |       57 |"
    "     52.48 |        86 |        97 |"
)
TABLE_ROW_PREFIX = "|"
TABLE_HEADER_ROW_COUNT = 2


def parse_source(path: Path) -> ast.Module:
    """Parse one package source file into its syntax tree."""
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def names_bound(node: ast.AST, name: str) -> list[int]:
    """Return the line numbers at which ``name`` is bound anywhere under ``node``.

    WHY: a ``Store`` context covers every binding the plan counts as an
    assignment - plain, annotated and augmented assignment, walrus, ``for``,
    ``with`` and comprehension targets, unpacking - while function parameters
    are ``ast.arg`` nodes and so are never reported. ``except ... as`` binds a
    plain string, so it is checked separately.
    """
    lines: list[int] = []
    for child in ast.walk(node):
        if (
            isinstance(child, ast.Name)
            and isinstance(child.ctx, ast.Store)
            and child.id == name
        ) or (isinstance(child, ast.ExceptHandler) and child.name == name):
            lines.append(child.lineno)
    return lines


def function_local_bindings(path: Path, name: str) -> list[str]:
    """Return ``function:line`` for each binding of ``name`` inside a function."""
    found: set[str] = set()
    for node in ast.walk(parse_source(path)):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            label = getattr(node, "name", "<lambda>")
            found.update(f"{label}:{line}" for line in names_bound(node, name))
    return sorted(found)


def car_floor_default(path: Path) -> ast.expr | None:
    """Return the default expression of ``Car.__init__``'s ``floor`` parameter.

    Returns None when the parameter has no default; fails the calling test
    when the class, the constructor or the parameter is missing.
    """
    for node in ast.walk(parse_source(path)):
        if not (isinstance(node, ast.ClassDef) and node.name == CAR_CLASS_NAME):
            continue
        for member in node.body:
            if (
                isinstance(member, ast.FunctionDef)
                and member.name == CAR_CONSTRUCTOR_NAME
            ):
                return parameter_default(member.args, FLOOR_PARAMETER_NAME)
    pytest.fail(f"{path.name} defines no {CAR_CLASS_NAME}.{CAR_CONSTRUCTOR_NAME}")


def parameter_default(arguments: ast.arguments, name: str) -> ast.expr | None:
    """Return the default of the parameter ``name``, or None if it has none."""
    positional = [*arguments.posonlyargs, *arguments.args]
    # WHY: defaults align with the last positional parameters, not the first.
    padded_defaults: list[ast.expr | None] = [None] * (
        len(positional) - len(arguments.defaults)
    ) + list(arguments.defaults)
    for parameter, default in zip(positional, padded_defaults, strict=True):
        if parameter.arg == name:
            return default
    for parameter, keyword_default in zip(
        arguments.kwonlyargs, arguments.kw_defaults, strict=True
    ):
        if parameter.arg == name:
            return keyword_default
    pytest.fail(f"{CAR_CLASS_NAME}.{CAR_CONSTRUCTOR_NAME} has no {name} parameter")


# ----------------------------------------------------------- criterion 2, WE-4


@pytest.mark.parametrize(("constant_name", "expected"), WORKLOAD_CONSTANTS)
def test_workloads_names_each_workload_with_a_constant(
    workloads: ModuleType, constant_name: str, expected: str
) -> None:
    """Criterion 2: UP_PEAK, DOWN_PEAK and INTER_FLOOR hold the workload names."""
    assert getattr(workloads, constant_name) == expected


def test_workloads_defines_min_window_as_1(workloads: ModuleType) -> None:
    """Criterion 2: ``workloads.MIN_WINDOW == 1``."""
    assert workloads.MIN_WINDOW == EXPECTED_MIN_WINDOW


def test_workload_names_is_built_from_the_constants_in_order(
    workloads: ModuleType,
) -> None:
    """Criterion 2: WORKLOAD_NAMES == (UP_PEAK, DOWN_PEAK, INTER_FLOOR)."""
    constant_values = tuple(getattr(workloads, name) for name, _ in WORKLOAD_CONSTANTS)

    assert constant_values == workloads.WORKLOAD_NAMES


def test_workload_names_lists_the_three_workloads() -> None:
    """WE-4: importing WORKLOAD_NAMES gives the three names in order."""
    from elevator_sim.workloads import WORKLOAD_NAMES

    assert WORKLOAD_NAMES == ("up-peak", "down-peak", "inter-floor")


# ------------------------------------------------------------------ criterion 3


def test_compare_min_window_is_the_workloads_min_window(
    compare: ModuleType, workloads: ModuleType
) -> None:
    """Criterion 3: compare.MIN_WINDOW stays importable and equals workloads'."""
    assert compare.MIN_WINDOW == workloads.MIN_WINDOW


def test_compare_source_does_not_assign_min_window() -> None:
    """Criterion 3: compare.py binds MIN_WINDOW only by importing it."""
    bindings = names_bound(parse_source(COMPARE_SOURCE), WINDOW_CONSTANT_NAME)

    assert bindings == [], f"compare.py assigns MIN_WINDOW on lines {bindings}"


# ------------------------------------------------------------------ criterion 4


def test_car_without_a_floor_starts_at_lowest_floor(
    car_module: ModuleType, models: ModuleType
) -> None:
    """Criterion 4: ``Car(0, 10, 0).floor == models.LOWEST_FLOOR``."""
    car = car_module.Car(CAR_INDEX, CAR_CAPACITY, CAR_STOP_TICKS)

    assert car.floor == models.LOWEST_FLOOR


def test_car_floor_parameter_has_no_literal_default() -> None:
    """Criterion 4: the ``floor`` default in car.py contains no literal."""
    default = car_floor_default(CAR_SOURCE)
    assert default is not None, "Car.__init__'s floor parameter lost its default"

    literals = [node for node in ast.walk(default) if isinstance(node, ast.Constant)]

    assert literals == [], f"literal default: {ast.unparse(default)}"


# ------------------------------------------------------------------ criterion 5


@pytest.mark.parametrize(
    "source_path", [CLI_SOURCE, COMPARE_SOURCE], ids=["cli", "compare"]
)
def test_no_function_assigns_a_local_named_result(source_path: Path) -> None:
    """Criterion 5: no function in cli.py or compare.py binds ``result``."""
    bindings = function_local_bindings(source_path, VAGUE_LOCAL_NAME)

    assert bindings == [], f"{source_path.name} binds result at {bindings}"


# ------------------------------------------------------------- criterion 6, WE-2


def test_generate_workload_range_error_message_is_unchanged(
    workloads: ModuleType,
) -> None:
    """Criterion 6 / WE-2: one floor raises ValueError with the WE-2 text."""
    with pytest.raises(ValueError, match=f"^{re.escape(WE2_MESSAGE)}$") as raised:
        workloads.generate_workload(WE2_WORKLOAD, **WE2_ARGUMENTS)

    assert str(raised.value) == WE2_MESSAGE


# ------------------------------------------------------------------- WE-1, WE-3


def test_run_on_the_sample_prints_the_we1_summary(
    cli: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """WE-1: ``run`` on the sample file exits 0 and prints the WE-1 text."""
    monkeypatch.chdir(tmp_path)

    outcome = run_cli(
        cli, ["run", str(SAMPLE_REQUESTS_PATH), "--passenger-log", WE1_PASSENGER_LOG]
    )

    assert outcome.status == EXIT_OK, outcome.stderr
    assert outcome.stdout.splitlines() == WE1_STDOUT_LINES


def test_compare_first_data_row_is_unchanged(cli: ModuleType) -> None:
    """WE-3: the first data row of ``compare`` is the WE-3 up-peak/cost row."""
    outcome = run_cli(cli, ["compare"])
    assert outcome.status == EXIT_OK, outcome.stderr

    table_rows = [
        line
        for line in outcome.stdout.splitlines()
        if line.startswith(TABLE_ROW_PREFIX)
    ]

    assert table_rows[TABLE_HEADER_ROW_COUNT] == WE3_FIRST_DATA_ROW
