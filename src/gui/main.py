"""Member 2's Pygame cube studio: a 2D net and keyboard play.

U/R/F turn clockwise, Shift reverses a turn, and 1/2/3 (or Alt+U/R/F)
make half turns. Ctrl+Z/Ctrl+Y undo/redo; Space scrambles; Esc resets.
Choose a solver, request a hint, or play a solution without blocking the UI.

Run from the project root: python -m src.gui.main
"""

from concurrent.futures import Future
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


WINDOW_SIZE = (1200, 960)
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
_FACE_SIZE = 2 * STICKER_SIZE + GAP
_FACE_PITCH = _FACE_SIZE + 28
_SCRAMBLE_LENGTH = 8
_STEP_INTERVAL_MS = 450
_ATTACK_DURATION_MS = 60_000
_LEADERBOARD_PATH = Path(__file__).resolve().parents[2] / "data" / "leaderboard.txt"

_ARENA = pygame.Rect(32, 116, 744, 568)
_CONTROLS = pygame.Rect(800, 116, 368, 354)
_TELEMETRY = pygame.Rect(800, 488, 368, 190)
_SHORTCUTS = pygame.Rect(32, 820, 744, 112)
_LEADERBOARD = pygame.Rect(800, 696, 368, 236)
_JOURNAL = pygame.Rect(32, 704, 744, 98)
_CUBE_ORIGIN = (141, 228)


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
    return "IDA*" if "IDA*" in SOLVERS else next(iter(SOLVERS), "")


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
        if action in ("reset", "mode"):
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
            names = list(SOLVERS.keys())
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
                   pygame.K_h: "hint", pygame.K_p: "pause", pygame.K_t: "mode"}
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
        "solver": pygame.Rect(824, 182, 320, 38),
        "scramble": pygame.Rect(824, 234, 154, 40),
        "solve": pygame.Rect(990, 234, 154, 40),
        "hint": pygame.Rect(824, 284, 154, 36),
        "reset": pygame.Rect(990, 284, 154, 36),
        "undo": pygame.Rect(824, 330, 154, 34),
        "redo": pygame.Rect(990, 330, 154, 34),
        "pause": pygame.Rect(824, 378, 103, 32),
        "stop": pygame.Rect(935, 378, 98, 32),
        "speed": pygame.Rect(1041, 378, 103, 32),
        "mode": pygame.Rect(824, 424, 320, 30),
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


def draw_cube(screen, state, origin=(120, 80)):
    """Draw the state's 24 stickers as a labeled U / L-F-R-B / D net.

    origin remains the top-left of the sticker grid. Face gutters make room
    for labels while FACE_POSITION retains its public net coordinates.
    """
    facelets = get_facelets(state)
    for face_index, face in enumerate(FACE_ORDER):
        col0, row0 = FACE_POSITION[face]
        x = origin[0] + (col0 // 2) * _FACE_PITCH
        y = origin[1] + (row0 // 2) * _FACE_PITCH
        _text(screen, f"{face}  /  {_FACE_NAMES[face]}", (x + 1, y - 23),
              size=11, color=_MUTED, bold=True)
        base = pygame.Rect(x - 5, y - 5, _FACE_SIZE + 10, _FACE_SIZE + 10)
        pygame.draw.rect(screen, (222, 227, 237), base.move(0, 3), border_radius=13)
        pygame.draw.rect(screen, (236, 239, 245), base, border_radius=13)
        for pos in range(4):
            tile = pygame.Rect(x + (pos % 2) * (STICKER_SIZE + GAP),
                               y + (pos // 2) * (STICKER_SIZE + GAP),
                               STICKER_SIZE, STICKER_SIZE)
            color = COLORS[facelets[face_index * 4 + pos]]
            pygame.draw.rect(screen, (212, 219, 231), tile.move(0, 2),
                             border_radius=9)
            pygame.draw.rect(screen, color, tile, border_radius=9)
            border = ((207, 216, 230) if color == COLORS["W"] else
                      tuple(int(channel * 0.88) for channel in color))
            pygame.draw.rect(screen, border, tile, width=1, border_radius=9)


def _draw_header(screen):
    for row in range(2):
        for col in range(2):
            color = _ACCENT if row == col else (160, 162, 238)
            pygame.draw.rect(screen, color, (34 + col * 18, 37 + row * 18, 14, 14),
                             border_radius=4)
    _text(screen, "Pocket Cube", (86, 25), size=31, bold=True)
    _text(screen, "2 x 2  /  CUBE STUDIO", (88, 70), size=11,
          color=_MUTED, bold=True)
    _pill(screen, "PLAY + SOLVE", (1021, 40), (233, 233, 252), _ACCENT)


def _draw_arena(screen, session):
    _card(screen, _ARENA)
    _text(screen, "Cube arena", (56, 137), size=20, bold=True)
    _text(screen, "Six faces. Every turn in view.", (56, 168), size=13, color=_MUTED)
    if session.time_attack:
        remaining = session.attack_remaining_ms(session.now_tick) / 1000
        _pill(screen, f"TIME ATTACK  /  {remaining:04.1f}s", (414, 139),
              (255, 241, 229) if remaining <= 10 else (238, 238, 253), _ACCENT)
    solved = is_solved(session.state)
    status = ("SEARCHING" if session.searching else "PAUSED" if session.paused else
              "PLAYING" if session.playing else "SOLVED!" if solved else "IN PLAY")
    _pill(screen, status, (632, 139),
          (231, 246, 239) if solved else (238, 238, 253),
          _SUCCESS if solved else _ACCENT)
    # A light grid anchors the net without competing with its colors.
    for x in range(82, 746, 24):
        for y in range(212, 638, 24):
            pygame.draw.circle(screen, (240, 243, 248), (x, y), 1)
    draw_cube(screen, session.state, _CUBE_ORIGIN)
    pygame.draw.line(screen, _LINE, (56, 638), (752, 638))
    if session.hint_move or session.error or session.attack_status in ("won", "timeout"):
        banner = pygame.Rect(48, 644, 712, 31)
        pygame.draw.rect(screen, (255, 241, 237) if session.error or session.attack_status == "timeout"
                         else (231, 246, 239) if session.attack_status == "won" else (237, 235, 255),
                         banner, border_radius=8)
    pygame.draw.circle(screen, (196, 83, 70) if session.error else
                       _SUCCESS if solved else _ACCENT, (62, 659), 4)
    _text(screen, _fit_text(session.message, 13, 666), (76, 647), size=13,
          color=_ACCENT if session.hint_move else _MUTED)


def _fit_text(text, size, max_width, bold=False):
    """Keep registry names and unusually large measurements inside a card."""
    font = _font(size, bold)
    if font.size(text)[0] <= max_width:
        return text
    while text and font.size(text + "…")[0] > max_width:
        text = text[:-1]
    return text + "…"


def _draw_button(screen, label, shortcut, rect, enabled, hovered, primary=False):
    if not enabled:
        background, color, border = (245, 246, 249), (166, 174, 190), (237, 239, 244)
    elif primary:
        background = (77, 77, 199) if hovered else _ACCENT
        color, border = (255, 255, 255), background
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
    _text(screen, "Session controls", (824, 134), size=18, bold=True)
    _text(screen, "ALGORITHM  /  CLICK TO CYCLE", (824, 163), size=10,
          color=_MUTED, bold=True)
    rects = _button_rects()
    enabled = session.action_enabled("solver")
    selected = session.active_solver or "No solvers available"
    _draw_button(screen, _fit_text(selected, 13, 267, True), ">",
                 rects["solver"], enabled,
                 enabled and rects["solver"].collidepoint(mouse_position))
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
                     primary=action == "solve")


def _draw_telemetry(screen, session):
    _card(screen, _TELEMETRY)
    _text(screen, "Player telemetry", (824, 505), size=18, bold=True)
    _text(screen, "PLAYER MOVES", (824, 535), size=10, color=_MUTED, bold=True)
    _text(screen, "PLAY TIME", (1000, 535), size=10, color=_MUTED, bold=True)
    _text(screen, _fit_text(str(session.player_move_count).zfill(2), 26, 150, True),
          (823, 547), size=26, color=_ACCENT, bold=True)
    _text(screen, _fit_text(_format_play_time(session.timer.elapsed_ms(session.now_tick)), 24, 145, True),
          (1000, 549), size=24, bold=True)
    timer_note = ("Manual only / 60s from scramble" if session.time_attack else
                  "AI-assisted / unranked" if session.assisted else "Manual rounds / AI time excluded")
    _text(screen, timer_note, (824, 588), size=10, color=_MUTED)
    pygame.draw.line(screen, _LINE, (824, 611), (1144, 611))
    result = session.result
    solver_label = ("Previous search finishing; play is available."
                    if session._job is not None and session._job.discarded else
                    f"{'Hint' if session.hint_move else 'Solution'} / {result.solver}"
                    if result else "Finding a solution..." if session.searching else
                    "Solver statistics appear after a search.")
    _text(screen, _fit_text(solver_label, 11, 320), (824, 619), size=11, color=_MUTED)
    time_label = f"{result.elapsed_ms:,.1f} ms" if result else "— ms"
    nodes_label = f"{result.nodes:,} nodes" if result else "— nodes"
    _text(screen, _fit_text(time_label, 13, 155, True), (824, 643),
          size=13, color=_ACCENT, bold=True)
    _text(screen, _fit_text(nodes_label, 13, 147, True), (997, 643),
          size=13, color=_INK, bold=True)


def _draw_shortcuts(screen):
    _card(screen, _SHORTCUTS)
    _text(screen, "Keyboard guide", (56, 836), size=16, bold=True)
    for i, face in enumerate(("U", "R", "F")):
        x = 56 + i * 116
        _keycap(screen, face, (x, 865), width=26)
        _text(screen, "/", (x + 30, 869), size=11, color=_MUTED)
        _keycap(screen, "Shift+" + face, (x + 40, 865), width=64)
    _text(screen, "1 / 2 / 3 = U2 / R2 / F2", (452, 842), size=13, bold=True)
    _text(screen, "Alt + face also makes half turns.", (452, 867), size=12, color=_MUTED)
    _text(screen, "Plain = clockwise / Shift = inverse", (56, 901), size=11, color=_MUTED)
    _text(screen, "T switches mode / P pauses / Esc resets", (452, 901), size=11, color=_MUTED)


def _draw_leaderboard(screen, session):
    _card(screen, _LEADERBOARD)
    _text(screen, "Top 5 / Manual solves", (824, 713), size=17, bold=True)
    _text(screen, "Local records / Normal + Time-Attack", (824, 740), size=10, color=_MUTED)
    if not session.leaderboard_rows:
        _text(screen, "No records yet — solve manually to rank!", (824, 793),
              size=12, color=_MUTED)
    for index, (name, seconds) in enumerate(session.leaderboard_rows[:5], 1):
        y = 768 + (index - 1) * 26
        _text(screen, str(index).zfill(2), (824, y), size=12, color=_ACCENT, bold=True)
        _text(screen, _fit_text(name, 13, 165), (858, y), size=13)
        _text(screen, _fit_text(_format_play_time(seconds * 1000), 13, 100),
              (1043, y), size=13, color=_MUTED)
    note = session.leaderboard_notice or "Player / AI-assisted rounds are not ranked."
    _text(screen, _fit_text(note, 10, 320), (824, 908), size=10, color=_MUTED)


def _draw_journal(screen, session):
    _card(screen, _JOURNAL)
    has_solution = bool(session.solution_moves)
    _text(screen, "Solution sequence" if has_solution else "Move journal",
          (56, 719), size=15, bold=True)
    if has_solution:
        total, index = len(session.solution_moves), session.solution_index
        if index:
            summary = f"Step {index}/{total}: {session.solution_moves[index - 1]}"
        else:
            summary = f"Ready / {total} turns"
        summary += "  / Paused" if session.paused else ""
        if not session.playing and index < total:
            summary += "  / Stopped"
        _text(screen, _fit_text(summary, 11, 214, True), (538, 721),
              size=11, color=_ACCENT, bold=True)
        # Window long paths around the current move; nothing overflows the card.
        current = max(0, index - 1)
        start = max(0, current - 5)
        visible = session.solution_moves[start:start + 12]
        x = 56
        for i, move in enumerate(visible, start):
            active = i == current
            completed = i < index
            background = _ACCENT if active else (231, 246, 239) if completed else (245, 247, 251)
            color = (255, 255, 255) if active else _SUCCESS if completed else _MUTED
            _pill(screen, move, (x, 754), background, color)
            x += 48
        if start + len(visible) < total:
            _text(screen, "…", (x, 754), size=18, color=_MUTED)
        return
    summary = (f"Undo {len(session.history.done):02d}  /  "
               f"Redo {len(session.history.undone):02d}")
    _text(screen, _fit_text(summary, 11, 145), (608, 721), size=11, color=_MUTED)
    if not session.history.done:
        _text(screen, "Your turns will appear here. Scrambles start a new history.",
              (56, 757), size=13, color=_MUTED)
        return
    recent = session.history.done[-13:]
    x = 56
    if len(session.history.done) > len(recent):
        _text(screen, "…", (x, 754), size=18, color=_MUTED)
        x += 28
    for i, move in enumerate(recent):
        latest = i == len(recent) - 1
        _pill(screen, move, (x, 754),
              (235, 235, 253) if latest else (245, 247, 251),
              _ACCENT if latest else _MUTED)
        x += 48


def _draw_scene(screen, session, mouse_position=None):
    if mouse_position is None:
        mouse_position = pygame.mouse.get_pos()
    screen.fill(BACKGROUND)
    _draw_header(screen)
    _draw_arena(screen, session)
    _draw_controls(screen, session, mouse_position)
    _draw_telemetry(screen, session)
    _draw_shortcuts(screen)
    _draw_journal(screen, session)
    _draw_leaderboard(screen, session)


def main():
    """Run the window at 60 FPS; keep cube changes in the GUI session."""
    pygame.init()
    session = _GuiSession()
    try:
        screen = pygame.display.set_mode(WINDOW_SIZE)
        pygame.display.set_caption("Pocket Cube | 2x2 AI Solver")
        clock = pygame.time.Clock()
        running = True
        while running:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                    break
                if event.type == pygame.KEYDOWN:
                    session.handle_key(event)
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    session.handle_click(event.pos)
            if not running:
                break
            session.update(pygame.time.get_ticks())
            _draw_scene(screen, session)
            pygame.display.flip()
            clock.tick(60)
    finally:
        session.close()
        _cached_font.cache_clear()
        pygame.quit()


if __name__ == "__main__":
    main()
