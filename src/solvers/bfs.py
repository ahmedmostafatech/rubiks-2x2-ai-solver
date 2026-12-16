"""Breadth-First Search in the cube's unweighted move graph.

Owner: Member 1 (Ahmed Mostafa).
Consecutive turns of one face combine into at most one move, so omitting
them cannot remove a shortest solution in the half-turn metric.
"""
from collections import deque

from src.cube import MOVE_NAMES, apply, is_solved


def solve(state):
    """Return (shortest_moves, nodes_expanded) for a valid cube state.

    A node counts when popped, including the goal. The solved input returns
    ([], 1). Visited states are marked on enqueue to prevent duplicate work.
    Parent links store the path without copying it into every queue entry.
    """
    if is_solved(state):
        return [], 1

    frontier = deque([state])
    visited = {state}
    parents = {state: (None, None)}
    nodes_expanded = 0

    while frontier:
        current = frontier.popleft()
        nodes_expanded += 1
        if is_solved(current):
            # Rebuild the solution from the parent links.
            moves = []
            while parents[current][0] is not None:
                current, move = parents[current]
                moves.append(move)
            moves.reverse()
            return moves, nodes_expanded

        last_move = parents[current][1]
        for move in MOVE_NAMES:
            if last_move is not None and move[0] == last_move[0]:
                continue
            following = apply(current, move)
            if following in visited:
                continue
            visited.add(following)
            parents[following] = (current, move)
            frontier.append(following)

    raise ValueError("state has no path to SOLVED")
