"""Budgeted Greedy Best-First Search for the fixed-corner 2x2 cube."""

import heapq
from itertools import count

from src.cube import MOVE_NAMES, apply, is_solved
from src.solvers.heuristics import h as pattern_distance


def misplaced_corners(state):
    """Count each movable corner with a wrong position or twist once."""
    cp, co = state
    # DBL (slot 6) is fixed. One turn moves four corners at once, so this
    # heuristic is non-admissible: after R it scores 4, yet R' solves in 1.
    return sum(cp[i] != i or co[i] != 0 for i in (0, 1, 2, 3, 4, 5, 7))


misplaced_cubies = misplaced_corners


def _score(state):
    """Use the cached orientation/permutation estimate to narrow plateaus."""
    # Many states tie at six or seven misplaced corners. The two estimates
    # overlap, so their sum is a ranking signal, not a lower bound on moves.
    return misplaced_corners(state) + pattern_distance(state)


def solve(state, max_nodes=50000):
    """Return (moves, nodes_expanded), counting each pop including the goal.

    Ranking by h alone can solve shallow scrambles quickly. Ignoring path
    cost can lead to longer solutions or exhaust the budget on a plateau.
    An empty path for an unsolved input means the search did not succeed.
    """
    if is_solved(state):
        return [], 1
    if max_nodes <= 0:
        return [], 0

    # Equal scores come out in insertion order, independent of state or path.
    order = count()
    frontier = [(_score(state), next(order), state, [])]
    visited = {state}
    nodes_expanded = 0

    while frontier:
        _, _, current, path = heapq.heappop(frontier)
        nodes_expanded += 1
        if is_solved(current):
            return path, nodes_expanded
        if nodes_expanded >= max_nodes:
            break

        for move in MOVE_NAMES:
            # Two consecutive turns of one face combine into at most one.
            if path and move[0] == path[-1][0]:
                continue
            child = apply(current, move)
            if child in visited:
                continue
            visited.add(child)
            heapq.heappush(frontier, (_score(child), next(order), child, path + [move]))

    return [], nodes_expanded
