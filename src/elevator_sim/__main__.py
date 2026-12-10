"""Entry point for ``python -m elevator_sim``; see ``elevator_sim.cli``."""

import sys

from elevator_sim.cli import main

if __name__ == "__main__":
    sys.exit(main())
