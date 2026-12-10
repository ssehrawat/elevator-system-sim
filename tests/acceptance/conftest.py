"""Pytest configuration for the PLAN-001 acceptance tests.

Makes the ``elevator_sim`` package under ``src`` and the shared helper module
``acceptance_support`` importable, and exposes each ``elevator_sim`` module as a
session-scoped fixture (``models``, ``car_module``, ``schedulers``, ``engine``,
``loader``, ``stats``, ``output``, ``workloads``, ``compare`` and ``cli``).

The modules are imported inside fixtures rather than at the top of each test
file, so a missing module fails the tests that need it instead of aborting the
collection of the whole suite.
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from types import ModuleType

import pytest

ACCEPTANCE_DIR = Path(__file__).resolve().parent
SOURCE_DIR = ACCEPTANCE_DIR.parent.parent / "src"
PACKAGE_NAME = "elevator_sim"

# WHY: pyproject.toml, which will set pythonpath = ["src"], is the engineer's
# file and does not exist when these tests are written. The acceptance tests
# must import the package without depending on it, under any import mode.
for import_root in (SOURCE_DIR, ACCEPTANCE_DIR):
    if str(import_root) not in sys.path:
        sys.path.insert(0, str(import_root))

pytest.register_assert_rewrite("acceptance_support")


def _import_package_module(module_name: str) -> ModuleType:
    """Import one module of the package under test by its short name."""
    return importlib.import_module(f"{PACKAGE_NAME}.{module_name}")


@pytest.fixture(scope="session")
def models() -> ModuleType:
    """Return ``elevator_sim.models`` (requests, configuration, results)."""
    return _import_package_module("models")


@pytest.fixture(scope="session")
def car_module() -> ModuleType:
    """Return ``elevator_sim.car`` (the car, tick bound and stall error)."""
    return _import_package_module("car")


@pytest.fixture(scope="session")
def schedulers() -> ModuleType:
    """Return ``elevator_sim.schedulers`` (the three schedulers and factory)."""
    return _import_package_module("schedulers")


@pytest.fixture(scope="session")
def engine() -> ModuleType:
    """Return ``elevator_sim.engine`` (``run_simulation``)."""
    return _import_package_module("engine")


@pytest.fixture(scope="session")
def loader() -> ModuleType:
    """Return ``elevator_sim.loader`` (request file parsing and validation)."""
    return _import_package_module("loader")


@pytest.fixture(scope="session")
def stats() -> ModuleType:
    """Return ``elevator_sim.stats`` (time statistics and run summaries)."""
    return _import_package_module("stats")


@pytest.fixture(scope="session")
def output() -> ModuleType:
    """Return ``elevator_sim.output`` (log writers and summary formatting)."""
    return _import_package_module("output")


@pytest.fixture(scope="session")
def workloads() -> ModuleType:
    """Return ``elevator_sim.workloads`` (seeded traffic generation)."""
    return _import_package_module("workloads")


@pytest.fixture(scope="session")
def compare() -> ModuleType:
    """Return ``elevator_sim.compare`` (the scheduler comparison)."""
    return _import_package_module("compare")


@pytest.fixture(scope="session")
def cli() -> ModuleType:
    """Return ``elevator_sim.cli`` (``main``)."""
    return _import_package_module("cli")
