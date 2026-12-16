"""Player statistics, reversible moves and local high scores for the 2x2 cube."""

import csv
from math import isfinite
import os
from pathlib import Path
import tempfile
import time

from src.cube import MOVE_NAMES, inv


class MoveCounter:
    """Count player turns, including half turns as one move each."""

    def __init__(self):
        self.count = 0

    def increment(self):
        self.count += 1

    def add(self):
        """Preserve the original counter API."""
        self.increment()

    def decrement(self):
        self.count = max(0, self.count - 1)

    def reset(self):
        self.count = 0


class GameTimer:
    """Stopwatch in seconds. Start resumes a stopped timer until reset."""

    def __init__(self):
        self.reset()

    def start(self):
        if self._started_at is None:
            self._started_at = time.perf_counter()

    def stop(self):
        if self._started_at is not None:
            # Keep the elapsed time so the timer can resume later.
            self._total = self.elapsed()
            self._started_at = None

    def reset(self):
        self._total = 0.0
        self._started_at = None

    def elapsed(self):
        if self._started_at is None:
            return self._total
        return self._total + (time.perf_counter() - self._started_at)


class MoveHistory:
    """Track original turns in two stacks. The caller applies returned moves."""

    def __init__(self):
        self.moves = []
        self._undone = []

    def push(self, move):
        if move not in MOVE_NAMES:
            raise ValueError(f"Unknown cube move: {move!r}")
        self.moves.append(move)
        # A new turn clears the old redo path.
        self._undone.clear()

    def undo(self):
        if not self.can_undo():
            return None
        move = self.moves.pop()
        self._undone.append(move)
        return inv(move)

    def redo(self):
        if not self.can_redo():
            return None
        move = self._undone.pop()
        self.moves.append(move)
        return move

    def can_undo(self):
        return bool(self.moves)

    def can_redo(self):
        return bool(self._undone)

    def clear(self):
        self.moves.clear()
        self._undone.clear()


class Leaderboard:
    """Keep the five fastest manual solves in the GUI's name,seconds CSV format."""

    LIMIT = 5

    def __init__(self, path="data/leaderboard.txt"):
        self.path = Path(path)
        self.error = None

    @staticmethod
    def _parse(line):
        """Read a CSV record or a legacy semicolon, tab or space-separated row."""
        delimiter = next((sep for sep in (",", ";", "\t") if sep in line), None)
        if delimiter:
            name, value = next(csv.reader([line], delimiter=delimiter, strict=True))
        else:
            name, value = line.rsplit(None, 1)
        name = " ".join(name.split())[:32]
        seconds = float(value)
        if name and isfinite(seconds) and seconds >= 0:
            return name, seconds
        return None

    def get_top(self, limit=5):
        """Return (name, seconds) pairs, keeping insertion order for ties."""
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
                row = self._parse(line)
            except (ValueError, csv.Error):
                continue
            if row is not None:
                rows.append(row)
        rows.sort(key=lambda row: row[1])
        return rows[:max(0, min(limit, self.LIMIT))]

    def top(self):
        return self.get_top()

    def add_entry(self, name, seconds):
        """Save a result and return whether the file was updated successfully."""
        self.error = None
        if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
            return False
        try:
            seconds = float(seconds)
        except OverflowError:
            return False
        if not isfinite(seconds) or seconds < 0:
            return False
        name = " ".join(str(name).split())[:32] or "Player"
        rows = self.get_top()
        if self.error:
            return False
        rows.append((name, seconds))
        rows.sort(key=lambda row: row[1])
        return self._save(rows[:self.LIMIT])

    def add_score(self, name, seconds):
        return self.add_entry(name, seconds)

    def clear(self):
        return self._save([])

    def _save(self, rows):
        """Replace the old file only after the complete new CSV has closed."""
        temporary = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", newline="", dir=self.path.parent,
                prefix=".leaderboard-", suffix=".tmp", delete=False,
            ) as output:
                temporary = Path(output.name)
                csv.writer(output).writerows(rows)
            os.replace(temporary, self.path)
            self.error = None
            return True
        except (OSError, UnicodeError, csv.Error):
            self.error = "Score could not be saved."
            return False
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass
