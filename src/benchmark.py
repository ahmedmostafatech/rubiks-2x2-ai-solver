"""Run the shared 2x2 solver benchmark and draw the charts with Pygame.

Run from the project root with python -m src.benchmark. Depth counts
scramble moves, which can exceed the shortest solution length.
"""
import csv
import math
from pathlib import Path
import random
from statistics import fmean
import time

from src.cube import apply, is_solved, scramble
from src.solvers import SOLVERS
from src.solvers.heuristics import build_pattern_databases


DEPTHS = range(1, 10)
SCRAMBLES_PER_DEPTH = 20
BFS_MAX_DEPTH = 6
SEED = 2026
REFERENCE = "Bidirectional BFS"
OUTPUT_FILE = Path("data/benchmark_results.csv")
FIELDS = ("depth", "scramble_id", "algorithm", "solved", "optimal",
          "solution_length", "nodes_expanded", "time_ms")


def _scrambles():
    """Use cube.scramble's random walk without changing the caller's RNG."""
    previous = random.getstate()
    try:
        random.seed(SEED)
        return [(depth, i, scramble(depth)[0])
                for depth in DEPTHS for i in range(1, SCRAMBLES_PER_DEPTH + 1)]
    finally:
        random.setstate(previous)


def _measure(depth, scramble_id, state):
    """Time only solve(), then replay each answer on the same input."""
    results = {}
    for name, solve in SOLVERS.items():
        if name == "BFS" and depth > BFS_MAX_DEPTH:
            continue
        start = time.perf_counter_ns()
        moves, nodes = solve(state)
        elapsed = time.perf_counter_ns() - start

        check = state
        for move in moves:
            check = apply(check, move)
        solved = is_solved(check)
        results[name] = {
            "depth": depth, "scramble_id": scramble_id, "algorithm": name,
            "solved": solved, "solution_length": len(moves) if solved else None,
            "nodes_expanded": nodes, "time_ms": elapsed / 1_000_000,
        }

    # Compare each answer with the shortest solution from Bidirectional BFS.
    shortest = results[REFERENCE]["solution_length"]
    for name, row in results.items():
        length = row["solution_length"]
        row["optimal"] = row["solved"] and length == shortest
        if name != "Greedy" and not row["optimal"]:
            raise ValueError(f"Invalid or inconsistent {name} result at {depth}/{scramble_id}")
        if length is not None and length < shortest:
            raise ValueError(f"{name} beat the reference at {depth}/{scramble_id}")
    return results.values()


def run_benchmark():
    # IDA* and Greedy share these tables. Exclude one-time setup from both.
    build_pattern_databases()
    rows = []
    for depth, scramble_id, state in _scrambles():
        rows.extend(_measure(depth, scramble_id, state))
        if scramble_id == SCRAMBLES_PER_DEPTH:
            print(f"Depth {depth} complete ({len(rows)} runs)", flush=True)

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_FILE.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Saved {len(rows)} rows to {OUTPUT_FILE}")
    _charts(rows, Path("docs"))


def _means(rows, metric):
    """Count all attempts for work/time, and compare lengths on solved pairs."""
    groups = {}
    paired = {(r["depth"], r["scramble_id"]) for r in rows
              if r["algorithm"] == "Greedy" and r["solved"]}
    for row in rows:
        name, depth = row["algorithm"], row["depth"]
        if metric == "solution_length":
            if (depth, row["scramble_id"]) not in paired or name not in (REFERENCE, "Greedy"):
                continue
            if name == REFERENCE:
                name = "Optimal"
        groups.setdefault(name, {}).setdefault(depth, []).append(row[metric])
    return {name: {d: fmean(values) for d, values in depths.items()}
            for name, depths in groups.items()}


def _charts(rows, directory):
    """Render off-screen so the CLI also works without a window or display."""
    import pygame

    directory.mkdir(parents=True, exist_ok=True)
    pygame.font.init()
    for metric, filename, title in (
        ("nodes_expanded", "nodes", "Mean nodes expanded"),
        ("time_ms", "time", "Mean solve time (ms)"),
        ("solution_length", "optimality", "Mean solution length (moves)"),
    ):
        data = _means(rows, metric)
        chart = _plot(pygame, title, data, bars=metric == "solution_length")
        pygame.image.save(chart, str(directory / f"benchmark_{filename}.png"))


def _plot(pg, title, data, bars):
    ink, muted, grid = "#102D42", "#445F73", "#D5E1E8"
    colors = {"BFS": "#4058B0", REFERENCE: "#007C72", "Optimal": "#007C72",
              "IDA*": "#973D87", "Greedy": "#C3510F"}
    canvas = pg.Surface((1800, 1050))
    canvas.fill("white")
    left, right, top, bottom = 185, 1715, 245, 875
    step = (right - left) / len(DEPTHS)
    fonts = {}

    def label(value, x, y, size=32, color=muted, anchor="center", bold=False):
        if (size, bold) not in fonts:
            fonts[size, bold] = pg.font.SysFont("calibri,dejavusans,arial", size, bold)
        image = fonts[size, bold].render(str(value), True, color)
        canvas.blit(image, image.get_rect(**{anchor: (x, y)}))

    def marker(name, x, y):
        color = colors[name]
        if name == "BFS":
            pg.draw.rect(canvas, color, (x-11, y-11, 22, 22))
        elif name == "IDA*":
            pg.draw.polygon(canvas, color, [(x, y-15), (x-14, y+11), (x+14, y+11)])
        elif name == "Greedy":
            pg.draw.polygon(canvas, color, [(x, y-15), (x-15, y), (x, y+15), (x+15, y)])
        else:
            pg.draw.circle(canvas, color, (x, y), 12)

    label(title, 82, 71, 58, ink, "midleft", True)
    label("LINEAR SCALE" if bars else "LOG SCALE", 1715, 75, 30, muted, "midright", True)
    for i, name in enumerate(data):
        x = 110 + i * 385
        if bars:
            pg.draw.rect(canvas, colors[name], (x-16, 143, 32, 32))
        else:
            pg.draw.line(canvas, colors[name], (x-31, 159), (x+31, 159), 6)
            marker(name, x, 159)
        label(name, x+49, 159, 34, ink, "midleft", True)

    values = [v for series in data.values() for v in series.values()]
    if bars:
        low, high = 0, max(2, 2 * math.ceil((max(values, default=0) + 1) / 2))
        ticks = range(0, high + 1, 2)
    else:
        low, high = math.floor(math.log10(min(values))), math.ceil(math.log10(max(values)))
        high = max(high, low + 1)
        ticks = range(low, high + 1)

    def y_at(value):
        return round(bottom - (bottom - top) * (value - low) / (high - low))

    for tick in ticks:
        y = y_at(tick)
        pg.draw.line(canvas, grid, (left, y), (right, y), 2)
        label(f"{tick if bars else 10**tick:,}", left-26, y, anchor="midright")

    for i, depth in enumerate(DEPTHS):
        x = round(left + (i + 0.5) * step)
        label(depth, x, bottom+42, 34, ink, bold=True)
        for j, (name, series) in enumerate(data.items()):
            if depth not in series:
                continue
            value = series[depth]
            if bars:
                bx, y = x + (2*j-1)*36, y_at(value)
                pg.draw.rect(canvas, colors[name], (bx-30, y, 60, bottom-y))
                label(f"{value:.2f}", bx, y-26, 26, colors[name], bold=True)
            else:
                y = y_at(math.log10(value))
                if depth-1 in series:
                    prev = (round(x-step), y_at(math.log10(series[depth-1])))
                    pg.draw.line(canvas, colors[name], prev, (x, y), 6)
                marker(name, x, y)

    label("Scramble depth (moves)", 950, 972, 36, ink, bold=True)
    note = ("Paired solutions only. Optimal lengths agree across all exact solvers run."
            if bars else f"{SCRAMBLES_PER_DEPTH} scrambles per depth. BFS stops at depth {BFS_MAX_DEPTH}.")
    label(note, 950, 1020, 28)
    return canvas


if __name__ == "__main__":
    run_benchmark()
