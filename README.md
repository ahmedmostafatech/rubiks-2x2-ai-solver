# Rubik's 2x2 AI Solver

> EELU Artificial Intelligence Project, Fall 2026-2027
> Course instructor: Dr. Mahmoud Bassiouni

A 2x2 Rubik's Cube (Pocket Cube) game and solver built around classic **search algorithms**. Play the cube yourself, scramble it, or let the AI solve it with different algorithms and compare how they perform.

**Project Status: Complete & Integrated.** All four solvers (`IDA*`, `BFS`, `Bidirectional BFS`, and `Greedy Best-First`), the interactive Pygame GUI (`2D Net` & `3D Isometric` views), game features (`MoveCounter`, `GameTimer`, `MoveHistory` Undo/Redo, `Leaderboard`, `Time-Attack` mode), empirical benchmark (660 runs across 180 seeded scrambles), and all **90 unit tests (0 skipped)** are implemented and verified.

---

## 1. Project Idea

The 2x2 cube has **3,674,160** reachable states, which is small enough to run every search algorithm on the same problem and compare them fairly, but still a real challenge (a solution can need up to 11 moves in the half-turn metric).

**Implemented features**

- Scramble the cube with a chosen number of moves
- Play manually with the keyboard (`U, R, F`, `Shift` for inverse, `1/2/3` or `Alt` for half-turns)
- Switch seamlessly between `2D Net` and `3D Isometric` views (`V` key or toggle button) with `DBL` fixed-anchor indicators
- Solve mode: pick any of the 4 algorithms (`IDA*`, `BFS`, `Bidirectional BFS`, `Greedy`) and watch the solution step by step with Pause/Resume and 1x/2x speed
- Hint (`H`): show the next best move
- Move counter, timer, undo/redo (`Ctrl+Z`/`Ctrl+Y`), and Top-5 persistent leaderboard (`data/leaderboard.txt`)
- Time-Attack mode (`T`): 60-second manual solve challenge
- Benchmark: compare all 4 algorithms (wall time, nodes expanded, solution length, optimality) across 180 seeded scrambles

---

## 2. Algorithms Used

| Algorithm | Type | Optimal? | Notes |
|---|---|---|---|
| BFS | Uninformed | Yes | Baseline, slow on deep scrambles |
| Bidirectional BFS | Uninformed | Yes | Searches from the scramble and from the solved state until they meet |
| IDA* | Informed | Yes | Low memory, uses pattern-database heuristics |
| Greedy Best-First | Informed | No | Uses `misplaced_corners + max(h_orient, h_perm)` with a min-heap (`max_nodes=50000`) |

**Heuristic (IDA\*)**: `h(s) = max(h_orientation, h_permutation)`. Each part solves a relaxed version of the problem, so it never overestimates the real cost (admissible), and the max of admissible heuristics is also admissible.

**Greedy heuristic**: `score(s) = misplaced_corners(s) + max(h_orientation(s), h_permutation(s))`. Greedy ranks by `score(s)` alone (ignoring path cost `g`) and therefore does not guarantee a shortest path.

All four solvers respect the **half-turn metric (HTM)**: `R`, `R2`, and `R'` each cost one move, and all prune consecutive turns of the same face. The two pattern databases contain `3**6 = 729` and `7! = 5040` distances; they are built lazily on the first heuristic call and cached.

---

## 3. State Representation

The cube is stored as `(cp, co)`, two immutable 8-tuples holding the corner **permutation** (which cubie is in which slot) and **orientation** (0, 1 or 2). Slots are `URF, UFL, ULB, UBR, DFR, DLF, DBL, DRB`; **DBL at index 6 stays fixed**. Only three faces (U, R, F) are needed. Moves: `U, U2, U', R, R2, R', F, F2, F'` (9 moves).

`scramble(n)` starts at `SOLVED` and avoids consecutive moves on the same face; `scramble(0)` returns `(SOLVED, [])`. The scramble length is not necessarily the shortest solution depth.

Fixing DBL removes whole-cube rotational duplicates. Seven corners can be permuted in `7!` ways, and six twists are independent because the seventh is determined by the twist sum modulo three: `7! × 3**6 = 3,674,160` states.

---

## 4. Project Structure and Ownership

```
rubiks-2x2-ai-solver/
├── README.md
├── README_AR.md
├── requirements.txt
├── .gitignore
├── src/
│   ├── cube.py              # State + moves + scramble           (Member 1)
│   │                        # (src/, game/ and gui/ have empty __init__.py package markers)
│   ├── solvers/
│   │   ├── bfs.py                                                 (Member 1)
│   │   ├── bidirectional.py                                       (Member 1)
│   │   ├── heuristics.py    # Pattern databases                   (Member 1)
│   │   ├── ida_star.py                                            (Member 1)
│   │   └── greedy.py                                              (Member 3)
│   │   # solvers/__init__.py imports the solvers and defines the shared SOLVERS registry
│   ├── game/
│   │   └── features.py      # Timer, counter, undo/redo, leaderboard (Member 3)
│   ├── gui/
│   │   └── main.py          # Pygame interface                    (Member 2)
│   └── benchmark.py         # Runs all solvers, writes CSV        (Member 3)
├── tests/                   # Unit tests                          (Member 3)
├── data/
│   ├── leaderboard.txt
│   └── benchmark_results.csv
└── docs/                    # Final report PDF, member reports, charts, study guides
```

Documentation: [Final Project Report](docs/Final_Project_Report.pdf), [Member 1 Algorithms Report](docs/Member1_Algorithms_Report.md), [Member 2 GUI Report](docs/Member2_GUI_Report.md), and [Member 3 Features & Benchmark Report](docs/Member3_Features_Report.md).

---

## 5. Team and Roles

| Member | Role | Responsibilities |
|---|---|---|
| Member 1: Ahmed Mostafa | Lead Developer / Algorithms | State and moves, BFS, Bidirectional BFS, Pattern DBs, IDA*, final integration |
| Member 2: Andrew | GUI Developer | Pygame interface, animations, keyboard controls, connecting the solvers to the UI |
| Member 3: Ahmed Ali | Game Features & Testing | Greedy solver, timer/counter/undo/leaderboard, unit tests, benchmark script |

Each member writes the documentation section for their own part.

---

## 6. Shared Interface (agreed by all members)

Everyone codes against these names, so we can work in parallel.

| Item | Definition |
|---|---|
| State | A pair `(cp, co)`: corner permutation and corner orientation |
| `SOLVED` | The solved state |
| `MOVES` | Dictionary of the 9 move names to their move tables |
| `apply(state, move)` | Returns the new state after a move |
| `inv(move)` | Returns the inverse move name |
| `scramble(n)` | Returns `(state, list_of_moves)` |
| Solver call | `solve(state)` returns `(moves_list, nodes_expanded)` |
| Facelets (GUI) | A function that converts a state to 24 sticker colors for drawing |

`src.solvers.SOLVERS` maps display names (`IDA*`, `BFS`, `Bidirectional BFS`, `Greedy`) to these solver functions. Both the Pygame GUI and `src/benchmark.py` read directly from this shared registry.

---

## 7. How to Run

Run everything **from the project root folder** (that is why we use `python -m`). First clone the repository and create a virtual environment with Python 3.10+:

```bash
git clone https://github.com/ahmedmostafatech/rubiks-2x2-ai-solver.git
cd rubiks-2x2-ai-solver
python -m venv .venv
```

Activate `.venv` using the command for your terminal. Repeat activation whenever you open a new terminal:

**Windows PowerShell:**

```powershell
.\.venv\Scripts\Activate.ps1
```

**Windows Command Prompt:**

```cmd
.venv\Scripts\activate.bat
```

**Linux / macOS:**

```bash
source .venv/bin/activate
```

After activation, install the requirements and launch the game with the same Python interpreter:

```bash
python -m pip install -r requirements.txt
python -m src.gui.main
```

Run the tests:

```bash
python -m unittest discover -s tests
```

Run the benchmark:

```bash
python -m src.benchmark
```

---

## 8. Libraries

- Python 3.12 (compatible with 3.10+)
- `pygame` 2.6.1 (GUI and benchmark chart rendering)
- Python Standard Library (`collections`, `heapq`, `time`, `csv`, `unittest`, `ctypes`, `functools`, `random`, `threading`, `concurrent.futures`, `os`, `math`)

---

## 9. Input / Output Samples

For the one-move scramble `R`, each optimal solver (`BFS`, `Bidirectional BFS`, `IDA*`) returns `["R'"]` with solution length 1. For the 5-move scramble `U2 F2 R2 F U2`, the three optimal solvers return a 5-move optimal path (`U2 F' R2 F2 U2`), while `Greedy` finds a valid 6-move path (`U2 F U2 R2 F2 R2`). See `docs/Final_Project_Report.pdf` and `data/benchmark_results.csv` for full measured comparisons across 180 seeded scrambles.

---

## 10. Testing Results

The automated suite runs **90 unit tests with 0 skipped** (`python -m unittest discover -s tests`), covering move inverses and invariants, independent 3D sticker rotations, scramble replay, all 4 solver contracts, shallow optimal distances, pattern-database coverage and admissibility, IDA* agreement with Bidirectional BFS, Greedy suboptimality and node-limit behavior, game features (`MoveCounter`, `GameTimer`, `MoveHistory`, `Leaderboard`), and GUI rendering/input/async playback/Time-Attack behavior.

In `data/benchmark_results.csv` (660 runs across 180 seeded scrambles at depths 1–9), all 660 runs solved the cube (`100%`). `BFS`, `Bidirectional BFS`, and `IDA*` achieved `100%` optimality on their tested depths, while `Greedy` achieved optimal length on `104/180` (`57.8%`) scrambles overall (`97/120` at depths 1–6 and `7/60` at depths 7–9). Note that node counts measure different operations across algorithms (queue pops for BFS/Greedy, expanded frontier nodes for Bidirectional BFS, and recursive visits for IDA*), and PDBs are pre-warmed before timing.

---

## 11. Team Workflow

- `main` always contains working code; nobody pushes to it directly
- Each member works on their own branch: `member1-algorithms`, `member2-gui`, `member3-features`
- Merge into `main` with a Pull Request, reviewed by at least one other member
- Weekly meeting to review progress
- Internal deadline: 3-4 days before the official deadline

---

## 12. Academic Integrity

All code and documentation are written by the team. External libraries are listed in section 8. Each member's role is listed in section 5.
