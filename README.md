# Rubik's 2x2 AI Solver

Artificial Intelligence course project, Egyptian E-Learning University (EELU), Fall 2026-2027. Submitted to **Dr. Mahmoud Bassiouni**.

We built a Pocket Cube game to compare four search algorithms on the same puzzle. You can play with the keyboard, apply a hint, watch a solution, or run the benchmark from the terminal. The Pygame interface offers a flat **2D Net** and a **3D Isometric** view.

## Team

| Member | Main responsibilities |
|---|---|
| **Ahmed Mostafa** | Team lead; cube model, moves, BFS, Bidirectional BFS, pattern databases, IDA* and integration |
| **Andrew** | Pygame interface, 2D/3D rendering, controls, background search and solution playback |
| **Ahmed Ali** | Game features, Greedy Best-First Search, unit tests and benchmarking |

## Run the project

Use **Python 3.12**. The project has been tested with Python 3.12.9 and Pygame 2.6.1. Run these commands from the repository root:

```powershell
git clone https://github.com/ahmedmostafatech/rubiks-2x2-ai-solver.git
cd rubiks-2x2-ai-solver
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m src.gui.main
```

Using the virtual environment's Python directly avoids needing to activate it. On Linux or macOS, replace `.venv\Scripts\python` with `.venv/bin/python`.

```powershell
.venv\Scripts\python -m unittest discover -s tests
.venv\Scripts\python -m src.benchmark
```

The benchmark replaces `data/benchmark_results.csv` and redraws the three `docs/benchmark_*.png` charts. Measured times vary with the machine and current system load.

## Playing

| Control | Action |
|---|---|
| `U`, `R`, `F` | Turn the upper, right or front face clockwise, viewed from outside that face |
| `Shift` + face key | Inverse turn |
| `1`, `2`, `3` or `Alt` + face key | Half turn of U, R or F |
| `Space` / `Esc` | Scramble / reset |
| `Ctrl+Z` / `Ctrl+Y` | Undo / redo |
| `Enter` / `H` | Solve / apply one hint move |
| `P` | Pause or resume solution playback |
| `V` / `T` | Switch view / switch normal and Time-Attack modes |
| `F11` / `Q` | Toggle fullscreen / exit |

Use the on-screen controls to choose an algorithm, stop playback, change playback speed, or select an S/M/L window size. Gold markers identify the fixed **DBL** corner. The 3D view has a fixed camera, with small references for its hidden faces.

A normal round starts with Scramble; the timer starts on the first manual action. Time-Attack gives you 60 seconds from the scramble and disables Solve and Hint. Only unassisted manual solves enter the local top-five leaderboard. Results are saved as `name,seconds` in `data/leaderboard.txt`; the current player name is `Player`.

## Cube model and algorithms

The state is `(cp, co)`: two immutable eight-element tuples for corner permutation and orientation. Slots are ordered `URF, UFL, ULB, UBR, DFR, DLF, DBL, DRB`. DBL at index 6 stays fixed because U, R and F never touch it.

Fixing one corner removes whole-cube rotational duplicates. The seven movable corners have `7!` permutations and six independent twists, giving `7! * 3^6 = 3,674,160` states. The maximum shortest distance is **11 moves** in the half-turn metric: `R`, `R2` and `R'` each cost one move. There are nine operators in total.

| Algorithm | Shortest solution guaranteed? | Implementation |
|---|---|---|
| BFS | Yes | FIFO queue, visited states and parent links |
| Bidirectional BFS | Yes | Expand a complete layer from the smaller frontier until the searches meet |
| IDA* | Yes | Depth-first passes bounded by `g + h`, with pattern-database estimates |
| Greedy Best-First | No | Min-heap ranked by heuristic alone; default budget of 50,000 popped nodes |

All solvers omit consecutive turns of the same face, since they can be combined into at most one HTM move. This leaves nine choices at the root and at most six afterward, before removing duplicate states.

IDA* uses `h(s) = max(h_orientation(s), h_permutation(s))`. The orientation table has **729** entries and the permutation table **5,040**. Both hold exact distances in relaxed problems, so their maximum cannot overestimate the full solution distance. Adding them can count one move twice. The tables are built on first use and cached.

Greedy ranks by `misplaced_corners(s) + h(s)` and ignores path cost. It can return a longer solution or exhaust its node budget; an empty path for an unsolved input means the search did not succeed. A scramble is a random walk without adjacent same-face turns, so its length can exceed the shortest solution distance.

## Files and integration

| File | Purpose | Owner |
|---|---|---|
| `src/cube.py` | State, move tables, `apply`, `inv`, `scramble`, `get_facelets` | Ahmed Mostafa |
| `src/solvers/__init__.py` | Shared `SOLVERS` registry | Ahmed Mostafa |
| `src/solvers/bfs.py`, `bidirectional.py` | Uninformed optimal search | Ahmed Mostafa |
| `src/solvers/heuristics.py`, `ida_star.py` | Pattern databases and IDA* | Ahmed Mostafa |
| `src/solvers/greedy.py` | Budgeted Greedy search | Ahmed Ali |
| `src/game/features.py` | `MoveCounter`, `GameTimer`, `MoveHistory`, `Leaderboard` | Ahmed Ali |
| `src/gui/main.py` | Rendering, controls, game session and background solver worker | Andrew |
| `src/benchmark.py` | Seeded scrambles, solver measurements, CSV and charts | Ahmed Ali |
| `tests/test_cube.py` | Cube, solver, game and GUI tests | Ahmed Ali |
| `data/` | Saved leaderboard and benchmark measurements | Ahmed Ali |

Every solver accepts `state` and returns `(moves_list, nodes_expanded)`. The GUI and benchmark select the same solver functions through `SOLVERS`; both replay moves through `cube.apply`.

The GUI currently uses its own `_MoveHistory`, `_PlayTimer` and `_LeaderboardStore` adapters. It does **not** import `game/features.py` directly. These adapters track player/AI moves and Pygame ticks while sharing the cube API and leaderboard file format with the reusable game classes. The test suite checks both implementations and their compatibility.

Search runs in a background thread so the interface keeps responding. Reset and Stop discard a result; they do not interrupt a solver's CPU work. Playback applies moves at timed intervals and records them for Undo/Redo.

## Benchmark and tests

`data/benchmark_results.csv` contains **660 runs** over **180 seeded scrambles**, with 20 scrambles at each length from 1 to 9 and `seed=2026`. BFS runs only at lengths 1-6 (120 runs); the other solvers each run 180 times. All 660 recorded solutions passed replay validation.

| Algorithm | Runs | Optimal answers | Mean solve time (ms) | Median solve time (ms) |
|---|---:|---:|---:|---:|
| BFS | 120 | 120/120 | 868.90 | 37.48 |
| Bidirectional BFS | 180 | 180/180 | 11.62 | 2.31 |
| IDA* | 180 | 180/180 | 18.34 | 0.60 |
| Greedy | 180 | 104/180 (57.8%) | 12.71 | 1.71 |

The BFS row covers a smaller depth range, so these overall means are not a comparison on identical inputs. The final report also compares all four solvers on the common lengths 1-6. PDB construction is excluded from benchmark timing. Node counts represent queue pops for BFS/Greedy, expanded frontier nodes for Bidirectional BFS, and recursive visits for IDA*, so they count different operations.

The suite contains **90 tests**, with no failures or skips in the configured environment. It checks move invariants, independent 3D sticker rotations, scramble replay, solver paths and optimality, PDB coverage, Greedy's cutoff, game features, and GUI input, rendering, background search, playback and Time-Attack rules.

## Documentation

- [Final academic report](docs/Final_Project_Report.pdf)
- [Full project and integration guide - Egyptian Arabic](docs/Full_Project_Master_Guide.pdf)
- Ahmed Mostafa: [algorithms report](docs/Member1_Algorithms_Report.md) and [study guide](docs/Member1_Algorithms_Study_Guide.pdf)
- Andrew: [GUI report](docs/Member2_GUI_Report.md) and [study guide](docs/Member2_GUI_Study_Guide.pdf)
- Ahmed Ali: [features and benchmark report](docs/Member3_Features_Report.md) and [study guide](docs/Member3_Features_Study_Guide.pdf)
- [Arabic README](README_AR.md)

The individual member study-guide PDFs preserve earlier development snapshots; the final report, full project guide and current member Markdown reports describe the integrated version with 90 tests.

## Libraries and academic integrity

Pygame is the only third-party runtime dependency. The remaining code uses Python's standard library, including `collections`, `heapq`, `itertools`, `functools`, `threading`, `concurrent.futures`, `time`, `csv`, `pathlib`, `tempfile`, `random`, `math`, `ctypes`, `os` and `unittest`.

The responsibility table identifies each member's contribution. The report distinguishes the established search algorithms and cube properties from our implementation choices and measured results. Benchmark claims refer to the saved dataset; they are not guarantees for every cube state or computer.
