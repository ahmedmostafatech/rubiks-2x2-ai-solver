"""Iterative Deepening A* using the cube pattern-database heuristic."""
from math import inf

from src.cube import MOVE_NAMES, apply, is_solved
from src.solvers.heuristics import h


def solve(state):
    """Return a shortest solution and the number of visited search nodes.

    Each iteration explores the current ``g + h`` threshold completely. The
    next threshold is the smallest exceeded score observed during that pass.
    The path set detects cycles on the active recursion stack without storing
    the whole search tree.
    """
    if is_solved(state):
        return [], 1

    bound = h(state)
    path = []
    path_set = {state}
    nodes_expanded = 0

    while True:
        min_next_bound = inf

        def search(current, cost, last_face):
            nonlocal min_next_bound, nodes_expanded
            nodes_expanded += 1

            score = cost + h(current)
            if score > bound:
                min_next_bound = min(min_next_bound, score)
                return False
            if is_solved(current):
                return True

            for move in MOVE_NAMES:
                if last_face is not None and move[0] == last_face:
                    continue
                following = apply(current, move)
                if following in path_set:
                    continue

                path.append(move)
                path_set.add(following)
                found = search(following, cost + 1, move[0])
                if found:
                    return True
                path_set.remove(following)
                path.pop()

            return False

        if search(state, 0, None):
            return list(path), nodes_expanded
        if min_next_bound == inf:
            raise ValueError("State cannot reach SOLVED using the cube move set")
        # Use the smallest rejected score as the next search limit.
        bound = min_next_bound
