"""Member 2's Pygame cube studio: 2D-net and isometric cube play.

U/R/F turn clockwise, Shift reverses a turn, and 1/2/3 (or Alt+U/R/F)
make half turns. Ctrl+Z/Ctrl+Y undo/redo; Space scrambles; Esc resets.
V switches views, Q exits, and Enter solves with the selected algorithm.
Drag the window edges, pick a size in the header, or press F11 for fullscreen.
Request a hint or play a solution without blocking the UI.

Run from the project root: python -m src.gui.main
"""

from concurrent.futures import Future
import ctypes
import csv
from dataclasses import dataclass, field
from math import isfinite
import os
from pathlib import Path
import tempfile
from threading import Thread
from time import perf_counter
from functools import lru_cache

import pygame

from src.cube import (
    SOLVED, FACE_ORDER, MOVE_NAMES, apply, get_facelets, inv, is_solved, scramble,
)

from src.solvers import SOLVERS


WINDOW_SIZE = (1120, 700)  # Logical coordinates shared by rendering and input.
_WINDOW_PRESETS = {"S": (1060, 680), "M": (1240, 780), "L": (1440, 900)}
BACKGROUND = (243, 245, 249)
STICKER_SIZE = 52
GAP = 6

# Sticker letter -> color; white stickers retain a visible outline.
COLORS = {
    "W": (251, 252, 255),
    "R": (235, 85, 98),
    "G": (39, 170, 124),
    "Y": (249, 205, 68),
    "O": (245, 153, 62),
    "B": (65, 127, 228),
}

# Public net coordinates, in sticker units. Separate faces get extra gutters.
FACE_POSITION = {
    "U": (2, 0),
    "L": (0, 2),
    "F": (2, 2),
    "R": (4, 2),
    "B": (6, 2),
    "D": (2, 4),
}

KEY_TO_MOVE = {
    pygame.K_u: "U",
    pygame.K_r: "R",
    pygame.K_f: "F",
}

_HALF_TURN_KEYS = {pygame.K_1: "U2", pygame.K_2: "R2", pygame.K_3: "F2"}
_FACE_NAMES = {"U": "UP", "L": "LEFT", "F": "FRONT",
               "R": "RIGHT", "B": "BACK", "D": "DOWN"}
_INK = (35, 46, 68)
_MUTED = (111, 123, 144)
_ACCENT = (91, 91, 218)
_LINE = (229, 233, 241)
_SUCCESS = (29, 136, 101)
_ANCHOR = (211, 159, 53)
_STUB_GREEDY_SOLVER = SOLVERS.get("Greedy")
_SCRAMBLE_LENGTH = 8
_STEP_INTERVAL_MS = 450
_ATTACK_DURATION_MS = 60_000
_LEADERBOARD_PATH = Path(__file__).resolve().parents[2] / "data" / "leaderboard.txt"

_ARENA = pygame.Rect(28, 96, 700, 408)
_CONTROLS = pygame.Rect(744, 96, 348, 302)
_TELEMETRY = pygame.Rect(744, 408, 348, 132)
_SHORTCUTS = pygame.Rect(28, 604, 700, 70)
_LEADERBOARD = pygame.Rect(744, 550, 348, 124)
_JOURNAL = pygame.Rect(28, 514, 700, 80)
_CUBE_ORIGIN = (203, 199)


def _solver_names():
    """List supported selectors first and omit the shipped demo solver."""
    preferred = ("IDA*", "BFS", "Bidirectional BFS")
    names = [name for name in preferred if name in SOLVERS]
    names.extend(name for name in SOLVERS
                 if name not in preferred and
                 not (name == "Greedy" and SOLVERS[name] is _STUB_GREEDY_SOLVER))
    return names


def _viewport_size(display_info, requested_size=_WINDOW_PRESETS["M"]):
    """Cap presets at 92% of the desktop. User-driven resizes have no cap."""
    width, height = requested_size
    max_w = max(1, int((display_info.current_w or width) * 0.92))
    max_h = max(1, int((display_info.current_h or height) * 0.92))
    scale = min(1.0, max_w / width, max_h / height)
    return max(1, round(width * scale)), max(1, round(height * scale))


def _canvas_rect(window_size):
    """Fit the entire scene in the window and center any unused space."""
    width, height = window_size
    scale = min(width / WINDOW_SIZE[0], height / WINDOW_SIZE[1])
    rect = pygame.Rect(0, 0, max(1, round(WINDOW_SIZE[0] * scale)),
                       max(1, round(WINDOW_SIZE[1] * scale)))
    rect.center = width // 2, height // 2
    return rect


def _map_display_point(position, window_size):
    """Undo both the centering offset and the scale for hover and clicks."""
    rect = _canvas_rect(window_size)
    if not rect.collidepoint(position):
        return -1, -1
    return ((position[0] - rect.x) * WINDOW_SIZE[0] // rect.width,
            (position[1] - rect.y) * WINDOW_SIZE[1] // rect.height)


def _enable_windows_dpi_awareness():
    """Request per-monitor Windows DPI scaling before SDL creates its window."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


@dataclass
class _MoveHistory:
    """GUI-local adapter for the MoveHistory contract while features is a stub.

    Undo returns the inverse to apply; redo returns the original turn.
    Later the GUI can substitute Member 3's history without changing the cube.
    """

    done: list = field(default_factory=list)
    undone: list = field(default_factory=list)
    done_players: list = field(default_factory=list)
    undone_players: list = field(default_factory=list)

    @property
    def player_count(self):
        return sum(self.done_players)

    def push(self, move, player=True):
        self.done.append(move)
        self.done_players.append(player)
        self.undone.clear()
        self.undone_players.clear()

    def undo(self):
        if not self.can_undo():
            return None
        move = self.done.pop()
        self.undone.append(move)
        self.undone_players.append(self.done_players.pop())
        return inv(move)

    def redo(self):
        if not self.can_redo():
            return None
        move = self.undone.pop()
        self.done.append(move)
        self.done_players.append(self.undone_players.pop())
        return move

    def can_undo(self):
        return bool(self.done)

    def can_redo(self):
        return bool(self.undone)


@dataclass
class _PlayTimer:
    """Tick-based player stopwatch; pausing never consumes wall-clock waits."""

    accumulated_ms: int = 0
    started_at: int | None = None

    def start(self, now):
        if self.started_at is None:
            self.started_at = now

    def elapsed_ms(self, now):
        return self.accumulated_ms + (max(0, now - self.started_at)
                                      if self.started_at is not None else 0)

    def pause(self, now):
        self.accumulated_ms = self.elapsed_ms(now)
        self.started_at = None

    def reset(self):
        self.accumulated_ms = 0
        self.started_at = None


def _format_play_time(milliseconds):
    if not isfinite(milliseconds) or milliseconds >= 6_000_000:
        return "99:59.9+"
    tenths = max(0, int(milliseconds)) // 100
    minutes, rest = divmod(tenths, 600)
    seconds, decimal = divmod(rest, 10)
    return f"{minutes:02d}:{seconds:02d}.{decimal}"


class _LeaderboardStore:
    """Fallback for Member 3's unfinished Leaderboard, with its top/add_score API.

    Read real records instead of the scaffold's demonstration rows. A future
    shared implementation can replace this adapter; no features.py edits here.
    Canonical output is CSV: name,seconds. Legacy tab/space/semicolon rows work.
    """

    def __init__(self, path=None):
        self.path = Path(path) if path is not None else _LEADERBOARD_PATH
        self.error = None

    def top(self):
        self.error = None
        try:
            lines = self.path.read_text(encoding="utf-8-sig").splitlines()
        except FileNotFoundError:
            return []
        except (OSError, UnicodeError):
            self.error = "Records could not be read."
            return []
        rows = []
        for line in lines:
            try:
                delimiter = next((char for char in (",", ";", "\t") if char in line), None)
                parts = next(csv.reader([line], delimiter=delimiter)) if delimiter else line.rsplit(None, 1)
                if len(parts) != 2:
                    continue
                name, raw_seconds = parts
                seconds = float(raw_seconds)
                name = " ".join(name.split())[:32]
                if name and isfinite(seconds) and seconds >= 0:
                    rows.append((name, seconds))
            except (ValueError, csv.Error):
                continue
        return sorted(rows, key=lambda row: row[1])[:5]

    def add_score(self, name, seconds):
        if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not isfinite(seconds) or seconds < 0:
            return False
        name = " ".join(str(name).split())[:32] or "Player"
        rows = self.top()
        if self.error:
            return False  # Preserve an unreadable file instead of overwriting it.
        rows = sorted(rows + [(name, seconds)], key=lambda row: row[1])[:5]
        temporary_path = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="",
                                             dir=self.path.parent, prefix=".leaderboard-",
                                             suffix=".tmp", delete=False) as output:
                temporary_path = Path(output.name)
                writer = csv.writer(output)
                writer.writerows((player, f"{value:.3f}") for player, value in rows)
            os.replace(temporary_path, self.path)
            self.error = None
            return True
        except OSError:
            self.error = "Score could not be saved."
            return False
        finally:
            if temporary_path is not None:
                try:
                    temporary_path.unlink(missing_ok=True)
                except OSError:
                    pass


def _move_for_key(event):
    """Translate KEYDOWN; Alt half turns take precedence over Shift.

    Use event.mod so queued input uses modifiers at keydown. Ctrl/Meta
    combinations are reserved for shortcuts, never face turns.
    """
    modifiers = getattr(event, "mod", 0)
    if modifiers & (pygame.KMOD_CTRL | pygame.KMOD_META):
        return None
    if event.key in _HALF_TURN_KEYS:
        return _HALF_TURN_KEYS[event.key]
    move = KEY_TO_MOVE.get(event.key)
    if move is None:
        return None
    if modifiers & pygame.KMOD_ALT:
        return move + "2"
    if modifiers & pygame.KMOD_SHIFT:
        return move + "'"
    return move


@dataclass(frozen=True)
class _SearchResult:
    solver: str
    moves: tuple
    nodes: int
    elapsed_ms: float


@dataclass
class _SearchJob:
    future: Future
    state: tuple
    mode: str
    discarded: bool = False


def _start_search(solver_name, state):
    """Run only cube/search code in a daemon worker; never call Pygame here.

    A Future is polled from the event loop. No join on reset or window close:
    cancellation discards results, since existing solvers have no cancel API.
    """
    solve = SOLVERS[solver_name]
    future = Future()

    def run():
        if not future.set_running_or_notify_cancel():
            return
        try:
            started = perf_counter()
            moves, nodes = solve(state)
            elapsed_ms = (perf_counter() - started) * 1000
            if (not isinstance(moves, (list, tuple)) or
                    not isinstance(nodes, int) or isinstance(nodes, bool) or nodes < 0):
                raise ValueError("Invalid solver result")
            check = state
            for move in moves:
                if not isinstance(move, str) or move not in MOVE_NAMES:
                    raise ValueError("Unknown move in solver result")
                check = apply(check, move)
            if not is_solved(check):
                raise ValueError("The returned path does not solve this cube")
            future.set_result(_SearchResult(solver_name, tuple(moves), nodes, elapsed_ms))
        except BaseException as error:
            future.set_exception(error)

    Thread(target=run, name="cube-solver", daemon=True).start()
    return future


def _default_solver():
    names = _solver_names()
    return names[0] if names else ""


@dataclass
class _GuiSession:
    """Main-thread state, independent of Member 3's unfinished game classes."""

    state: tuple = SOLVED
    history: _MoveHistory = field(default_factory=_MoveHistory)
    message: str = "Ready when you are. Press Space for a fresh scramble."
    active_solver: str = field(default_factory=_default_solver)
    result: _SearchResult | None = None
    solution_moves: tuple = ()
    solution_index: int = 0
    playing: bool = False
    paused: bool = False
    speed: int = 1
    last_step_tick: int = 0
    hint_move: str | None = None
    error: bool = False
    timer: _PlayTimer = field(default_factory=_PlayTimer)
    leaderboard: _LeaderboardStore = field(default_factory=_LeaderboardStore)
    leaderboard_rows: list = field(default_factory=list)
    leaderboard_notice: str = ""
    time_attack: bool = False
    attack_status: str = "ready"
    attack_started_at: int | None = None
    attack_finished_at: int | None = None
    round_started: bool = False
    assisted: bool = False
    round_finished: bool = False
    now_tick: int = 0
    view_mode: str = "2D Net"
    anchor_hint_pinned: bool = False
    exit_requested: bool = False
    _job: _SearchJob | None = field(default=None, repr=False)

    def __post_init__(self):
        self.refresh_leaderboard()

    def refresh_leaderboard(self):
        self.leaderboard_rows = self.leaderboard.top()
        self.leaderboard_notice = self.leaderboard.error or ""

    @property
    def player_move_count(self):
        return self.history.player_count

    @property
    def attack_locked(self):
        return self.time_attack and self.attack_status != "running"

    def attack_remaining_ms(self, now):
        if self.attack_started_at is None:
            return _ATTACK_DURATION_MS
        end = self.attack_finished_at if self.attack_finished_at is not None else now
        return max(0, _ATTACK_DURATION_MS - max(0, end - self.attack_started_at))

    def _check_deadline(self, now):
        self.now_tick = now
        if (self.time_attack and self.attack_status == "running" and
                self.attack_remaining_ms(now) == 0):
            self.attack_status = "timeout"
            self.attack_finished_at = self.attack_started_at + _ATTACK_DURATION_MS
            self.round_finished = True
            self.timer.pause(self.attack_finished_at)
            self.message = "TIME'S UP! Scramble to try again."

    def _reset_round(self):
        self.timer.reset()
        self.round_started = self.assisted = self.round_finished = False
        self.attack_status = "ready"
        self.attack_started_at = self.attack_finished_at = None

    def _begin_player_action(self, now):
        if self.round_started and not self.round_finished and not is_solved(self.state):
            self.timer.start(now)

    def _finish_player_action(self, now):
        if not is_solved(self.state):
            return
        self.timer.pause(now)
        if not self.round_started or self.round_finished:
            return
        self.round_finished = True  # A round can be scored only once, even after Undo/Redo.
        if self.assisted:
            self.message = "Solved with AI assistance. Scramble for a ranked round."
            return
        seconds = self.timer.elapsed_ms(now) / 1000
        if self.time_attack:
            self.attack_status = "won"
            self.attack_finished_at = now
            seconds = max(0, now - self.attack_started_at) / 1000
            self.message = f"TIME ATTACK WIN! Solved in {seconds:.1f}s"
        else:
            self.message = f"MANUAL SOLVE! Finished in {seconds:.1f}s"
        saved = self.leaderboard.add_score("Player", seconds)
        self.refresh_leaderboard()
        if not saved:
            self.leaderboard_notice = "Solved! Score could not be saved."

    @property
    def searching(self):
        return self._job is not None and not self._job.discarded

    @property
    def busy(self):
        return self.searching or self.playing

    def _clear_solution(self):
        self.result = None
        self.solution_moves = ()
        self.solution_index = 0
        self.hint_move = None
        self.error = False

    def _discard_search(self):
        if self._job is not None:
            self._job.discarded = True

    def close(self):
        self._discard_search()
        self.playing = self.paused = False

    def action_enabled(self, action):
        if action in ("reset", "mode", "view", "anchor", "exit"):
            return True
        if action == "stop":
            return self.busy
        if action == "pause":
            return self.playing
        if action == "speed":
            return True
        if action in ("solve", "hint"):
            return not self.time_attack and not self.busy and self._job is None and bool(SOLVERS)
        if self.busy:
            return False
        if self.attack_locked and action in ("undo", "redo"):
            return False
        if action == "undo":
            return self.history.can_undo()
        if action == "redo":
            return self.history.can_redo()
        return action in ("scramble", "solver")

    def perform_action(self, action, now=None):
        """Shared mouse/keyboard dispatch; disabled actions have no effect."""
        if action == "exit":
            self.exit_requested = True
            return
        if action == "view":
            self.view_mode = "3D Isometric" if self.view_mode == "2D Net" else "2D Net"
            return
        if action == "anchor":
            self.anchor_hint_pinned = not self.anchor_hint_pinned
            return
        if now is None:
            now = pygame.time.get_ticks()
        self._check_deadline(now)
        if not self.action_enabled(action):
            return
        if action in ("reset", "mode"):
            if action == "mode":
                self.time_attack = not self.time_attack
            self._discard_search()
            self.playing = self.paused = False
            self.state = SOLVED
            self.history = _MoveHistory()
            self._clear_solution()
            self._reset_round()
            self.message = ("Time-Attack ready. Scramble starts your 60 seconds!"
                            if self.time_attack else "Fresh start. Cube and move history reset.")
        elif action == "scramble":
            self.state, _ = scramble(_SCRAMBLE_LENGTH)
            if is_solved(self.state):
                self.state = apply(self.state, "R")  # Avoid an already-solved ranked round.
            self.history = _MoveHistory()
            self._clear_solution()
            self._reset_round()
            self.round_started = True
            if self.time_attack:
                self.attack_status = "running"
                self.attack_started_at = now
            self.message = ("60 seconds. Manual turns only. You've got this!" if self.time_attack else
                            "Scrambled. Timer starts on your first manual action.")
            self.refresh_leaderboard()
        elif action == "solver":
            names = _solver_names()
            if names:
                index = names.index(self.active_solver) if self.active_solver in names else -1
                self.active_solver = names[(index + 1) % len(names)]
        elif action in ("solve", "hint"):
            if is_solved(self.state):
                self._clear_solution()
                self.message = "Already solved. Try a scramble first."
                return
            if self.active_solver not in SOLVERS:
                self.active_solver = _default_solver()
            solver = "IDA*" if action == "hint" and "IDA*" in SOLVERS else self.active_solver
            self._clear_solution()
            self.timer.pause(now)
            self.assisted = True
            self._job = _SearchJob(_start_search(solver, self.state), self.state, action)
            self.message = f"Finding {'a hint' if action == 'hint' else 'a solution'} with {solver}..."
        elif action in ("undo", "redo"):
            self._begin_player_action(now)
            move = self.history.undo() if action == "undo" else self.history.redo()
            if move is not None:
                self.state = apply(self.state, move)
                self._clear_solution()
                self.message = "Undo applied." if action == "undo" else "Turn restored."
                self._finish_player_action(now)
        elif action == "pause":
            self.paused = not self.paused
            self.last_step_tick = now
            self.message = "Playback paused. Resume or stop to keep playing." if self.paused else "Playback resumed."
        elif action == "stop":
            was_searching = self.searching
            self._discard_search()
            self.playing = self.paused = False
            self.message = ("Search dismissed. You can keep playing." if was_searching else
                            "Playback stopped. Applied turns can be undone.")
        elif action == "speed":
            self.speed = 2 if self.speed == 1 else 1
            self.last_step_tick = now

    def handle_key(self, event, now=None):
        if now is None:
            now = pygame.time.get_ticks()
        self._check_deadline(now)
        if getattr(event, "repeat", False):
            return
        modifiers = getattr(event, "mod", 0)
        if modifiers & pygame.KMOD_CTRL:
            if event.key in (pygame.K_z, pygame.K_y):
                self.perform_action("undo" if event.key == pygame.K_z else "redo", now)
            return
        if modifiers & pygame.KMOD_META:
            return
        actions = {pygame.K_SPACE: "scramble", pygame.K_ESCAPE: "reset",
                   pygame.K_RETURN: "solve", pygame.K_KP_ENTER: "solve",
                   pygame.K_h: "hint", pygame.K_p: "pause", pygame.K_t: "mode",
                   pygame.K_v: "view", pygame.K_q: "exit"}
        if event.key in actions:
            self.perform_action(actions[event.key], now)
            return
        move = _move_for_key(event)
        if move is not None and not self.busy and not self.attack_locked:
            self._begin_player_action(now)
            self._clear_solution()
            self.state = apply(self.state, move)
            self.history.push(move)
            self.message = ("All six faces aligned. Nicely done!"
                            if is_solved(self.state) else f"Turn {move} applied.")
            self._finish_player_action(now)

    def handle_click(self, position, now=None):
        action = _hit_test(position)
        if action is not None:
            self.perform_action(action, now)

    def update(self, now):
        """Poll a completed search and apply at most one due move per frame."""
        self._check_deadline(now)
        if self._job is not None and self._job.future.done():
            job, self._job = self._job, None
            if not job.discarded and self.state == job.state:
                try:
                    self.result = job.future.result()
                except BaseException:
                    self.error = True
                    self.message = "No valid solution returned. Try another solver."
                else:
                    if job.mode == "hint":
                        self.hint_move = self.result.moves[0]
                        self.state = apply(self.state, self.hint_move)
                        self.history.push(self.hint_move, player=False)
                        self.message = f"Hint applied: {self.hint_move}"
                    else:
                        self.solution_moves = self.result.moves
                        self.solution_index = 0
                        self.playing = bool(self.solution_moves)
                        self.paused = False
                        self.last_step_tick = now
                        self.message = "Solution ready. Follow the highlighted turns."
        if self.playing and not self.paused and now - self.last_step_tick >= _STEP_INTERVAL_MS // self.speed:
            move = self.solution_moves[self.solution_index]
            self.state = apply(self.state, move)
            self.history.push(move, player=False)
            self.solution_index += 1
            self.last_step_tick = now
            self.message = f"Step {self.solution_index}/{len(self.solution_moves)}: {move}"
            if self.solution_index == len(self.solution_moves):
                self.playing = False
                self.message = "Solved! Every solution turn is in your move history."


# The same rectangles drive both rendering and click hit-testing.
def _button_rects():
    return {
        "exit": pygame.Rect(1010, 20, 82, 36),
        "view": pygame.Rect(414, 108, 204, 34),
        "anchor": pygame.Rect(48, 464, 194, 24),
        "solver": pygame.Rect(764, 153, 308, 32),
        "scramble": pygame.Rect(764, 195, 148, 38),
        "solve": pygame.Rect(924, 195, 148, 38),
        "hint": pygame.Rect(764, 240, 148, 34),
        "reset": pygame.Rect(924, 240, 148, 34),
        "undo": pygame.Rect(764, 280, 148, 31),
        "redo": pygame.Rect(924, 280, 148, 31),
        "pause": pygame.Rect(764, 318, 96, 28),
        "stop": pygame.Rect(868, 318, 96, 28),
        "speed": pygame.Rect(972, 318, 100, 28),
        "mode": pygame.Rect(764, 356, 308, 28),
    }


def _hit_test(position):
    return next((action for action, rect in _button_rects().items()
                 if rect.collidepoint(position)), None)


def _font(size, bold=False):
    if not pygame.font.get_init():
        _cached_font.cache_clear()
        pygame.font.init()
    return _cached_font(size, bold)


@lru_cache(maxsize=24)
def _cached_font(size, bold=False):
    return pygame.font.SysFont(["segoeui", "dejavusans", "arial"], size, bold=bold)


def _text(screen, text, position, size=16, color=_INK, bold=False):
    rendered = _font(size, bold).render(text, True, color)
    rect = rendered.get_rect(topleft=position)
    screen.blit(rendered, rect)
    return rect


def _card(screen, rect):
    pygame.draw.rect(screen, (231, 234, 242), rect.move(0, 4), border_radius=20)
    pygame.draw.rect(screen, (255, 255, 255), rect, border_radius=20)
    pygame.draw.rect(screen, _LINE, rect, width=1, border_radius=20)


def _pill(screen, label, position, background, color, size=12):
    rendered = _font(size, True).render(label, True, color)
    rect = pygame.Rect(position, (rendered.get_width() + 24, 28))
    pygame.draw.rect(screen, background, rect, border_radius=14)
    screen.blit(rendered, rendered.get_rect(center=rect.center))
    return rect


def _keycap(screen, label, position, width=None):
    rendered = _font(13, True).render(label, True, (83, 94, 117))
    rect = pygame.Rect(position, (width or rendered.get_width() + 18, 26))
    pygame.draw.rect(screen, (245, 247, 251), rect, border_radius=6)
    pygame.draw.rect(screen, (223, 228, 237), rect, width=1, border_radius=6)
    screen.blit(rendered, rendered.get_rect(center=rect.center))
    return rect


def draw_cube(screen, state, origin=(120, 80), sticker_size=STICKER_SIZE,
              mark_anchor=True):
    """Draw the state's 24 stickers as a labeled U / L-F-R-B / D net.

    origin remains the top-left of the sticker grid. Face gutters make room
    for labels while FACE_POSITION retains its public net coordinates.
    """
    facelets = get_facelets(state)
    face_size = 2 * sticker_size + GAP
    face_pitch = face_size + 26
    anchor_stickers = {("D", 2), ("B", 3), ("L", 2)}
    for face_index, face in enumerate(FACE_ORDER):
        col0, row0 = FACE_POSITION[face]
        x = origin[0] + (col0 // 2) * face_pitch
        y = origin[1] + (row0 // 2) * face_pitch
        _text(screen, f"{face}  /  {_FACE_NAMES[face]}", (x + 1, y - 18),
              size=11, color=_MUTED, bold=True)
        base = pygame.Rect(x - 5, y - 5, face_size + 10, face_size + 10)
        pygame.draw.rect(screen, (222, 227, 237), base.move(0, 3), border_radius=13)
        pygame.draw.rect(screen, (236, 239, 245), base, border_radius=13)
        for pos in range(4):
            tile = pygame.Rect(x + (pos % 2) * (sticker_size + GAP),
                               y + (pos // 2) * (sticker_size + GAP),
                               sticker_size, sticker_size)
            color = COLORS[facelets[face_index * 4 + pos]]
            pygame.draw.rect(screen, (212, 219, 231), tile.move(0, 2),
                             border_radius=9)
            pygame.draw.rect(screen, color, tile, border_radius=9)
            border = ((207, 216, 230) if color == COLORS["W"] else
                      tuple(int(channel * 0.88) for channel in color))
            pygame.draw.rect(screen, border, tile, width=1, border_radius=9)
            if mark_anchor and (face, pos) in anchor_stickers:
                marker = (tile.right - 8, tile.y + 8)
                pygame.draw.circle(screen, (255, 255, 255), marker, 6)
                pygame.draw.circle(screen, _ANCHOR, marker, 4)
                pygame.draw.circle(screen, (96, 72, 28), marker, 4, width=1)


def _draw_iso_face(screen, facelets, face, origin, axis_u, axis_v):
    """Draw one 2x2 face as four inset, perspective-correct parallelograms."""
    def point(u, v):
        return (round(origin[0] + axis_u[0] * u + axis_v[0] * v),
                round(origin[1] + axis_u[1] * u + axis_v[1] * v))

    corners = [point(0, 0), point(2, 0), point(2, 2), point(0, 2)]
    pygame.draw.polygon(screen, (23, 29, 41), corners)
    face_index = FACE_ORDER.index(face)
    for row in range(2):
        for col in range(2):
            margin = 0.075
            sticker = [point(col + margin, row + margin),
                       point(col + 1 - margin, row + margin),
                       point(col + 1 - margin, row + 1 - margin),
                       point(col + margin, row + 1 - margin)]
            color = COLORS[facelets[face_index * 4 + row * 2 + col]]
            pygame.draw.polygon(screen, color, sticker)
            pygame.draw.polygon(screen, (14, 20, 31), sticker, width=2)
            pygame.draw.line(screen, tuple(min(255, channel + 28) for channel in color),
                             sticker[0], sticker[1], width=1)
    pygame.draw.polygon(screen, (14, 20, 31), corners, width=3)


def _draw_mini_reference(screen, facelets, face, center_x, top):
    """Show a compact, readable 2x2 reference for an occluded cube face."""
    label = f"{face} / {_FACE_NAMES[face].title()}"
    rendered = _font(10, True).render(label, True, _MUTED)
    screen.blit(rendered, rendered.get_rect(midtop=(center_x, top)))
    face_index = FACE_ORDER.index(face)
    tile_size, gap = 12, 2
    start_x = center_x - (2 * tile_size + gap) // 2
    start_y = top + 14
    anchor_pos = {"D": 2, "B": 3, "L": 2}.get(face)
    for pos in range(4):
        tile = pygame.Rect(start_x + (pos % 2) * (tile_size + gap),
                           start_y + (pos // 2) * (tile_size + gap),
                           tile_size, tile_size)
        color = COLORS[facelets[face_index * 4 + pos]]
        pygame.draw.rect(screen, color, tile, border_radius=3)
        pygame.draw.rect(screen, (64, 72, 86), tile, width=1, border_radius=3)
        if pos == anchor_pos:
            marker = (tile.right - 3, tile.y + 3)
            pygame.draw.circle(screen, (255, 255, 255), marker, 3)
            pygame.draw.circle(screen, _ANCHOR, marker, 2)


def _draw_isometric_cube(screen, state):
    """Project the U, F, and R faces and retain L, B, and D references."""
    facelets = get_facelets(state)
    back_top = (378, 210)
    axis_u = (47, 22)
    axis_v = (-47, 22)
    down = (0, 45)
    _draw_iso_face(screen, facelets, "U", back_top, axis_u, axis_v)
    front_top = (back_top[0] + 2 * axis_v[0], back_top[1] + 2 * axis_v[1])
    _draw_iso_face(screen, facelets, "F", front_top, axis_u, down)
    right_front_top = (back_top[0] + 2 * axis_u[0] + 2 * axis_v[0],
                       back_top[1] + 2 * axis_u[1] + 2 * axis_v[1])
    _draw_iso_face(screen, facelets, "R", right_front_top,
                   (-axis_v[0], -axis_v[1]), down)
    for label, center in (("U / Up", (378, 188)),
                          ("F / Front", (331, 389)),
                          ("R / Right", (425, 389))):
        label_width = _font(10, True).size(label)[0]
        _text(screen, label, (center[0] - label_width // 2, center[1]),
              size=10, color=_MUTED, bold=True)
    for face, center_x in zip(("L", "B", "D"), (262, 378, 494)):
        _draw_mini_reference(screen, facelets, face, center_x, 407)


_SIZE_PILL = pygame.Rect(820, 20, 176, 36)
_FULLSCREEN_BUTTON = pygame.Rect(670, 20, 136, 36)


def _size_rects():
    return {label: pygame.Rect(_SIZE_PILL.x + 54 + 39 * i, _SIZE_PILL.y, 39, 36)
            for i, label in enumerate(_WINDOW_PRESETS)}


def _draw_header(screen, mouse_position, preset="M", fullscreen=False):
    for row in range(2):
        for col in range(2):
            color = _ACCENT if row == col else (160, 162, 238)
            pygame.draw.rect(screen, color, (32 + col * 15, 21 + row * 15, 12, 12),
                             border_radius=3)
    _text(screen, "Pocket Cube", (72, 12), size=27, bold=True)
    _text(screen, "2 x 2  /  CUBE STUDIO", (74, 48), size=10,
          color=_MUTED, bold=True)
    _draw_button(screen, "Windowed" if fullscreen else "Fullscreen", "F11",
                 _FULLSCREEN_BUTTON, True, _FULLSCREEN_BUTTON.collidepoint(mouse_position))
    pygame.draw.rect(screen, (249, 250, 253), _SIZE_PILL, border_radius=18)
    pygame.draw.rect(screen, (217, 217, 244), _SIZE_PILL, width=1, border_radius=18)
    _text(screen, "Size:", (_SIZE_PILL.x + 14, 27), size=13, bold=True)
    for label, segment in _size_rects().items():
        selected = label == preset and not fullscreen
        if selected or segment.collidepoint(mouse_position):
            pygame.draw.rect(screen, _ACCENT if selected else (235, 234, 254),
                             segment.inflate(-5, -6), border_radius=15)
        if label != "S":
            pygame.draw.line(screen, (217, 217, 244), (segment.x, 31), (segment.x, 45))
        glyph = _font(13, True).render(label, True, (255, 255, 255) if selected else _INK)
        screen.blit(glyph, glyph.get_rect(center=segment.center))
    rect = _button_rects()["exit"]
    _draw_button(screen, "Exit", "Q", rect, True, rect.collidepoint(mouse_position))
    pygame.draw.line(screen, _LINE, (28, 80), (1092, 80), width=1)


def _draw_view_toggle(screen, session, mouse_position):
    rect = _button_rects()["view"]
    hovered = rect.collidepoint(mouse_position)
    background = (235, 234, 254) if hovered else (249, 250, 253)
    pygame.draw.rect(screen, background, rect, border_radius=16)
    pygame.draw.rect(screen, (195, 191, 241), rect, width=1, border_radius=16)
    label = "View: 2D Net | 3D Cube"
    _text(screen, _fit_text(label, 11, rect.width - 45, True),
          (rect.x + 10, rect.centery - 8), size=11, color=_ACCENT, bold=True)
    _keycap(screen, "V", (rect.right - 34, rect.y + 4), width=25)


def _draw_anchor_badge(screen, mouse_position, session):
    rect = _button_rects()["anchor"]
    hovered = rect.collidepoint(mouse_position)
    background = (255, 247, 224) if hovered or session.anchor_hint_pinned else (249, 250, 253)
    pygame.draw.rect(screen, background, rect, border_radius=9)
    pygame.draw.rect(screen, (226, 196, 123), rect, width=1, border_radius=9)
    pygame.draw.circle(screen, _ANCHOR, (rect.x + 13, rect.centery), 5)
    pygame.draw.circle(screen, (255, 255, 255), (rect.x + 13, rect.centery), 2)
    _text(screen, "Anchor: DBL (Fixed)", (rect.x + 24, rect.y + 4),
          size=12, color=_INK, bold=True)
    _pill(screen, "i", (rect.right - 28, rect.y - 2), (239, 233, 210), _INK, size=10)
    return hovered or session.anchor_hint_pinned


_ANCHOR_EXPLANATION = (
    "Fixed Anchor Cubie (DBL): Locked to prevent 24x cube rotations — "
    "only U, R, F moves are used"
)


def _draw_arena(screen, session, mouse_position):
    _card(screen, _ARENA)
    _text(screen, "Cube arena", (48, 105), size=19, bold=True)
    _text(screen, "Six faces. Every turn in view.", (49, 135), size=12, color=_MUTED)
    _draw_view_toggle(screen, session, mouse_position)
    if session.time_attack:
        remaining = session.attack_remaining_ms(session.now_tick) / 1000
        _pill(screen, f"TIME ATTACK / {remaining:04.1f}s", (252, 111),
              (255, 241, 229) if remaining <= 10 else (238, 238, 253), _ACCENT,
              size=10)
    solved = is_solved(session.state)
    status = ("SEARCHING" if session.searching else "PAUSED" if session.paused else
              "PLAYING" if session.playing else "SOLVED!" if solved else "IN PLAY")
    _pill(screen, status, (628, 108),
          (231, 246, 239) if solved else (238, 238, 253),
          _SUCCESS if solved else _ACCENT, size=10)
    if solved:
        banner = pygame.Rect(48, 153, 660, 26)
        pygame.draw.rect(screen, (231, 246, 239), banner, border_radius=8)
        pygame.draw.rect(screen, (197, 229, 211), banner, width=1, border_radius=8)
        _text(screen,
              "Cube is solved — press Scramble (Space) first, then click Solve (Enter) for AI solution",
              (56, 157), size=12, color=_SUCCESS, bold=True)
    if session.view_mode == "2D Net":
        for x in range(82, 676, 24):
            for y in range(200, 456, 24):
                pygame.draw.circle(screen, (240, 243, 248), (x, y), 1)
        draw_cube(screen, session.state, _CUBE_ORIGIN, sticker_size=32)
    else:
        _draw_isometric_cube(screen, session.state)
    pygame.draw.line(screen, _LINE, (48, 459), (708, 459))
    hint_visible = _draw_anchor_badge(screen, mouse_position, session)
    pygame.draw.circle(screen, (196, 83, 70) if session.error else
                       _SUCCESS if solved else _ACCENT, (256, 476), 4)
    footer = (session.message if not hint_visible else "")
    _text(screen, _fit_text(footer, 11, 435), (268, 469), size=11,
          color=_ACCENT if session.hint_move else _MUTED)
    if hint_visible:
        banner = pygame.Rect(48, 486, 660, 17)
        pygame.draw.rect(screen, (255, 249, 231), banner, border_radius=6)
        _text(screen, _fit_text(_ANCHOR_EXPLANATION, 10, 644), (54, 488),
              size=10, color=(112, 84, 31), bold=True)


def _fit_text(text, size, max_width, bold=False):
    """Keep registry names and unusually large measurements inside a card."""
    font = _font(size, bold)
    if font.size(text)[0] <= max_width:
        return text
    while text and font.size(text + "…")[0] > max_width:
        text = text[:-1]
    return text + "…"


def _draw_button(screen, label, shortcut, rect, enabled, hovered, primary=False,
                 suggested=False):
    if not enabled:
        background, color, border = (245, 246, 249), (166, 174, 190), (237, 239, 244)
    elif primary:
        background = (77, 77, 199) if hovered else _ACCENT
        color, border = (255, 255, 255), background
    elif suggested:
        background = (255, 247, 224) if hovered else (255, 250, 236)
        color, border = _INK, _ANCHOR
    else:
        background = (235, 234, 254) if hovered else (249, 250, 253)
        color, border = _INK, (217, 217, 244) if hovered else _LINE
    pygame.draw.rect(screen, background, rect, border_radius=9)
    pygame.draw.rect(screen, border, rect, width=1, border_radius=9)
    _text(screen, label, (rect.x + 12, rect.centery - 11), size=13,
          color=color, bold=True)
    if shortcut:
        rendered = _font(10).render(shortcut, True, color)
        screen.blit(rendered, rendered.get_rect(midright=(rect.right - 10, rect.centery)))


def _draw_controls(screen, session, mouse_position):
    _card(screen, _CONTROLS)
    _text(screen, "Session controls", (764, 108), size=17, bold=True)
    _text(screen, "ALGORITHM  /  CLICK TO CYCLE", (764, 137), size=9,
          color=_MUTED, bold=True)
    rects = _button_rects()
    enabled = session.action_enabled("solver")
    selected = session.active_solver or "No solvers available"
    _draw_button(screen, _fit_text(selected, 12, 267, True), ">",
                 rects["solver"], enabled,
                 enabled and rects["solver"].collidepoint(mouse_position))
    solved = is_solved(session.state)
    labels = {"scramble": ("Scramble", "Space"), "solve": ("Solve", "Enter"),
              "hint": ("Hint", "H"), "reset": ("Reset", "Esc"),
              "undo": ("Undo", "Ctrl+Z"), "redo": ("Redo", "Ctrl+Y"),
              "pause": ("Resume" if session.paused else "Pause", "P"),
              "stop": ("Stop", ""), "speed": (f"Speed {session.speed}x", ""),
              "mode": ("Time-Attack 60s" if session.time_attack else "Normal Mode", "T / Switch")}
    for action, (label, shortcut) in labels.items():
        enabled = session.action_enabled(action)
        _draw_button(screen, label, shortcut, rects[action], enabled,
                     enabled and rects[action].collidepoint(mouse_position),
                     primary=action == "solve" and not solved,
                     suggested=action == "scramble" and solved)


def _draw_telemetry(screen, session):
    _card(screen, _TELEMETRY)
    _text(screen, "Player telemetry", (764, 419), size=16, bold=True)
    _text(screen, "PLAYER MOVES", (764, 444), size=9, color=_MUTED, bold=True)
    _text(screen, "PLAY TIME", (929, 444), size=9, color=_MUTED, bold=True)
    _text(screen, _fit_text(str(session.player_move_count).zfill(2), 26, 150, True),
          (764, 453), size=22, color=_ACCENT, bold=True)
    _text(screen, _fit_text(_format_play_time(session.timer.elapsed_ms(session.now_tick)), 20, 145, True),
          (929, 455), size=20, bold=True)
    timer_note = ("Manual only / 60s from scramble" if session.time_attack else
                  "AI-assisted / unranked" if session.assisted else "Manual rounds / AI time excluded")
    _text(screen, _fit_text(timer_note, 9, 320), (764, 482), size=9, color=_MUTED)
    pygame.draw.line(screen, _LINE, (764, 499), (1072, 499))
    result = session.result
    solver_label = ("Previous search finishing; play is available."
                    if session._job is not None and session._job.discarded else
                    f"{'Hint' if session.hint_move else 'Solution'} / {result.solver}"
                    if result else "Finding a solution..." if session.searching else
                    "Solver statistics appear after a search.")
    _text(screen, _fit_text(solver_label, 10, 308), (764, 503), size=10, color=_MUTED)
    time_label = f"{result.elapsed_ms:,.1f} ms" if result else "— ms"
    nodes_label = f"{result.nodes:,} nodes" if result else "— nodes"
    _text(screen, _fit_text(time_label, 11, 145, True), (764, 518),
          size=11, color=_ACCENT, bold=True)
    _text(screen, _fit_text(nodes_label, 11, 145, True), (927, 518),
          size=11, color=_INK, bold=True)


def _draw_shortcuts(screen):
    _card(screen, _SHORTCUTS)
    _text(screen, "Keyboard guide", (48, 611), size=14, bold=True)
    for i, face in enumerate(("U", "R", "F")):
        x = 48 + i * 116
        _keycap(screen, face, (x, 635), width=26)
        _text(screen, "/", (x + 29, 640), size=10, color=_MUTED)
        _keycap(screen, "Shift+" + face, (x + 38, 635), width=64)
    _text(screen, "1/2/3 = half-turns  ·  V = view  ·  Q = Exit",
          (396, 638), size=11, bold=True)
    _text(screen, "Alt + face = half-turn  ·  Ctrl+Z/Y = Undo/Redo  ·  T Mode  ·  P Pause  ·  Esc Reset",
          (48, 658), size=10, color=_MUTED)


def _draw_leaderboard(screen, session):
    _card(screen, _LEADERBOARD)
    _text(screen, "Top 5 / Manual solves", (764, 558), size=15, bold=True)
    _text(screen, "Local records / Normal + Time-Attack", (764, 579), size=9, color=_MUTED)
    if not session.leaderboard_rows:
        _text(screen, "No records yet — solve manually to rank!", (764, 608),
              size=11, color=_MUTED)
    for index, (name, seconds) in enumerate(session.leaderboard_rows[:5], 1):
        y = 594 + (index - 1) * 14
        _text(screen, str(index).zfill(2), (764, y), size=11, color=_ACCENT, bold=True)
        _text(screen, _fit_text(name, 11, 165), (796, y), size=11)
        _text(screen, _fit_text(_format_play_time(seconds * 1000), 11, 100),
              (963, y), size=11, color=_MUTED)


def _draw_journal(screen, session):
    _card(screen, _JOURNAL)
    has_solution = bool(session.solution_moves)
    _text(screen, "Solution sequence" if has_solution else "Move journal",
          (48, 521), size=14, bold=True)
    if has_solution:
        total, index = len(session.solution_moves), session.solution_index
        if index:
            summary = f"Step {index}/{total}: {session.solution_moves[index - 1]}"
        else:
            summary = f"Ready / {total} turns"
        summary += "  / Paused" if session.paused else ""
        if not session.playing and index < total:
            summary += "  / Stopped"
        _text(screen, _fit_text(summary, 10, 214, True), (500, 523),
              size=10, color=_ACCENT, bold=True)
        # Window long paths around the current move; nothing overflows the card.
        current = max(0, index - 1)
        start = max(0, current - 5)
        visible = session.solution_moves[start:start + 12]
        x = 48
        for i, move in enumerate(visible, start):
            active = i == current
            completed = i < index
            background = _ACCENT if active else (231, 246, 239) if completed else (245, 247, 251)
            color = (255, 255, 255) if active else _SUCCESS if completed else _MUTED
            _pill(screen, move, (x, 551), background, color, size=10)
            x += 48
        if start + len(visible) < total:
            _text(screen, "…", (x, 551), size=18, color=_MUTED)
        return
    summary = (f"Undo {len(session.history.done):02d}  /  "
               f"Redo {len(session.history.undone):02d}")
    _text(screen, _fit_text(summary, 10, 145), (583, 523), size=10, color=_MUTED)
    if not session.history.done:
        _text(screen, "Your turns will appear here. Scrambles start a new history.",
              (48, 553), size=12, color=_MUTED)
        return
    recent = session.history.done[-13:]
    x = 48
    if len(session.history.done) > len(recent):
        _text(screen, "…", (x, 551), size=18, color=_MUTED)
        x += 28
    for i, move in enumerate(recent):
        latest = i == len(recent) - 1
        _pill(screen, move, (x, 551),
              (235, 235, 253) if latest else (245, 247, 251),
              _ACCENT if latest else _MUTED)
        x += 48


def _draw_scene(screen, session, mouse_position=None, preset="M", fullscreen=False):
    if mouse_position is None:
        mouse_position = pygame.mouse.get_pos()
    screen.fill(BACKGROUND)
    _draw_header(screen, mouse_position, preset, fullscreen)
    _draw_arena(screen, session, mouse_position)
    _draw_controls(screen, session, mouse_position)
    _draw_telemetry(screen, session)
    _draw_shortcuts(screen)
    _draw_journal(screen, session)
    _draw_leaderboard(screen, session)


class _Window:
    """Keep display changes separate from the active cube session."""

    def __init__(self):
        desktop = pygame.display.Info()
        self.presets = {key: _viewport_size(desktop, size)
                        for key, size in _WINDOW_PRESETS.items()}
        self.fullscreen = False
        self.set_windowed(self.presets["M"])

    def set_windowed(self, size):
        self.surface = pygame.display.set_mode(size, pygame.RESIZABLE)
        # Some SDL drivers exit fullscreen at desktop size on the first call.
        if self.fullscreen and self.surface.get_size() != size:
            self.surface = pygame.display.set_mode(size, pygame.RESIZABLE)
        self.fullscreen = False
        self.size = size

    def toggle_fullscreen(self):
        if self.fullscreen:
            self.set_windowed(self.restore_size)
        else:
            self.restore_size = self.size
            self.surface = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
            self.fullscreen = True
            self.size = self.surface.get_size()

    def handle_click(self, position, session):
        logical = _map_display_point(position, self.size)
        if _FULLSCREEN_BUTTON.collidepoint(logical):
            self.toggle_fullscreen()
            return
        for key, rect in _size_rects().items():
            if rect.collidepoint(logical):
                self.set_windowed(self.presets[key])
                return
        if logical != (-1, -1):
            session.handle_click(logical)

    def draw(self, screen, session):
        # Pygame 2 resizes the display surface automatically, including maximize.
        self.size = self.surface.get_size()
        if min(self.size) <= 0:
            return
        preset = next((key for key, size in self.presets.items() if size == self.size), None)
        mouse = _map_display_point(pygame.mouse.get_pos(), self.size)
        _draw_scene(screen, session, mouse, preset, self.fullscreen)
        target = _canvas_rect(self.size)
        if target.size != self.size:
            self.surface.fill(BACKGROUND)
        if target.size == WINDOW_SIZE:
            self.surface.blit(screen, target)
        else:
            pygame.transform.smoothscale(screen, target.size, self.surface.subsurface(target))
        pygame.display.flip()


def main():
    """Run a resizable, DPI-aware window while drawing on the logical canvas."""
    _enable_windows_dpi_awareness()
    pygame.init()
    session = _GuiSession()
    try:
        window = _Window()
        screen = pygame.Surface(WINDOW_SIZE)
        pygame.display.set_caption("Pocket Cube | 2x2 AI Solver")
        clock = pygame.time.Clock()
        running = True
        while running:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                    break
                if event.type == pygame.VIDEORESIZE:
                    if not window.fullscreen and min(event.size) > 0:
                        window.size = event.size
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_F11:
                        if not getattr(event, "repeat", False):
                            window.toggle_fullscreen()
                    else:
                        session.handle_key(event)
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    window.handle_click(event.pos, session)
                if getattr(session, "exit_requested", False) is True:
                    running = False
                    break
            if not running:
                break
            session.update(pygame.time.get_ticks())
            window.draw(screen, session)
            clock.tick(60)
    finally:
        session.close()
        _cached_font.cache_clear()
        pygame.quit()


if __name__ == "__main__":
    main()
