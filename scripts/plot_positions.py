"""Plot a positions log as one step line per elevator.

Reads a CSV written by ``python -m elevator_sim run`` (header
``time,elevator_0,...,elevator_{n-1}``) and saves a PNG. matplotlib is an
optional extra: without it the script exits with status 1 and names the
install command. The script deliberately does not import ``elevator_sim``, so
it runs on any positions log without the package on the import path.

Usage: python scripts/plot_positions.py POSITIONS_CSV [--output PNG_PATH]

Exports: main, read_positions_log.
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections.abc import Sequence
from pathlib import Path

EXIT_OK = 0
EXIT_FAILURE = 1
INSTALL_HINT = 'matplotlib is not installed; run: pip install -e ".[plot]"'
TIME_COLUMN = "time"
CAR_COLUMN_PREFIX = "elevator_"
FIGURE_SIZE_INCHES = (10.0, 5.0)
FIGURE_DPI = 120
LOWEST_FLOOR = 1
# WHY half a floor of padding: a car resting on the lowest or highest floor
# would otherwise be drawn on top of the axis frame and disappear.
FLOOR_PADDING = 0.5


class PositionsLogError(ValueError):
    """The positions log is not in the format the simulator writes."""


def read_positions_log(path: Path) -> tuple[list[int], list[list[int]]]:
    """Return the ticks and, per elevator, its floor at each tick.

    Raises OSError when the file cannot be read and PositionsLogError when
    the header or a row does not match the simulator's format.
    """
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, [])
        car_count = len(header) - 1
        expected = [
            TIME_COLUMN,
            *(f"{CAR_COLUMN_PREFIX}{car}" for car in range(car_count)),
        ]
        if car_count < 1 or header != expected:
            raise PositionsLogError(f"{path}: header must be time,elevator_0,...")
        ticks: list[int] = []
        floors_by_car: list[list[int]] = [[] for _ in range(car_count)]
        for cells in reader:
            if len(cells) != len(header):
                raise PositionsLogError(
                    f"{path} line {reader.line_num}: wrong column count"
                )
            try:
                values = [int(cell) for cell in cells]
            except ValueError as error:
                raise PositionsLogError(
                    f"{path} line {reader.line_num}: cells must be integers"
                ) from error
            ticks.append(values[0])
            for car, floor in enumerate(values[1:]):
                floors_by_car[car].append(floor)
    return ticks, floors_by_car


def save_plot(ticks: list[int], floors_by_car: list[list[int]], output: Path) -> None:
    """Draw each elevator's floor over time and save the figure as a PNG.

    Raises ImportError when matplotlib is missing.
    """
    import matplotlib

    # WHY Agg: a file-only backend works on headless CI runners with no display.
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    figure, axes = plt.subplots(figsize=FIGURE_SIZE_INCHES)
    try:
        for car, floors in enumerate(floors_by_car):
            axes.step(ticks, floors, where="post", label=f"{CAR_COLUMN_PREFIX}{car}")
        axes.set_xlabel("tick")
        axes.set_ylabel("floor")
        top_floor = max(
            (max(floors) for floors in floors_by_car if floors), default=LOWEST_FLOOR
        )
        axes.set_ylim(LOWEST_FLOOR - FLOOR_PADDING, top_floor + FLOOR_PADDING)
        axes.set_title("Elevator positions")
        axes.grid(visible=True, alpha=0.3)
        axes.legend()
        figure.savefig(output, dpi=FIGURE_DPI)
    finally:
        plt.close(figure)


def main(argv: Sequence[str] | None = None) -> int:
    """Plot the positions log named in ``argv``; return the exit status."""
    parser = argparse.ArgumentParser(
        description="Plot an elevator positions log as one step line per elevator. "
        'Requires matplotlib: pip install -e ".[plot]"'
    )
    parser.add_argument(
        "positions",
        type=Path,
        metavar="POSITIONS_CSV",
        help="the file written by `python -m elevator_sim run --positions-log`",
    )
    parser.add_argument(
        "--output",
        type=Path,
        metavar="PNG_PATH",
        help="where to save the plot (default: POSITIONS_CSV with a .png suffix)",
    )
    args = parser.parse_args(argv)
    output: Path = args.output or args.positions.with_suffix(".png")
    try:
        ticks, floors_by_car = read_positions_log(args.positions)
    except (OSError, PositionsLogError) as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_FAILURE
    try:
        save_plot(ticks, floors_by_car, output)
    except ImportError as error:
        print(f"error: {INSTALL_HINT} ({error})", file=sys.stderr)
        return EXIT_FAILURE
    except OSError as error:
        print(f"error: cannot write plot: {error}", file=sys.stderr)
        return EXIT_FAILURE
    print(f"Plot: {output}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
