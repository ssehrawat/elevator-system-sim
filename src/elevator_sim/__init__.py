"""Discrete-time destination-dispatch elevator simulator.

Passengers request a trip from one floor to another; a scheduler assigns each
request to one car at the moment it is released, and the cars move one floor
per tick. ``run_simulation`` returns every car's floor at every tick and each
passenger's car, board time and drop time.

Exports the library entry points: Request, SimulationConfig, SimulationResult,
PassengerResult, run_simulation, make_scheduler, load_requests, and the two
errors callers catch: RequestFileError (from load_requests) and
SimulationStalledError (from run_simulation).
"""

from elevator_sim.car import SimulationStalledError
from elevator_sim.engine import run_simulation
from elevator_sim.loader import RequestFileError, load_requests
from elevator_sim.models import (
    PassengerResult,
    Request,
    SimulationConfig,
    SimulationResult,
)
from elevator_sim.schedulers import make_scheduler

__all__ = [
    "PassengerResult",
    "Request",
    "RequestFileError",
    "SimulationConfig",
    "SimulationResult",
    "SimulationStalledError",
    "load_requests",
    "make_scheduler",
    "run_simulation",
]
