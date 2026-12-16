"""Optimal bidirectional breadth-first search for the fixed-corner cube.

Owner: Member 1 (Ahmed Mostafa).

Each frontier contains one complete distance layer. Expanding the smaller
layer keeps both searches breadth-first even when their depths differ.
"""
from src.cube import SOLVED, MOVE_NAMES, apply, inv, is_solved


def solve(state):
    """Return (shortest_moves, nodes_expanded) for a valid cube state.

    Count a node when it is taken from either frontier for expansion, including
    the start node. A generated meeting state is not counted separately.
    The already-solved case returns ([], 1), matching the shared contract.
    """
    if is_solved(state):
        return [], 1

    forward_frontier = [state]
    backward_frontier = [SOLVED]
    forward_visited = {state: []}
    backward_visited = {SOLVED: []}
    nodes_expanded = 0

    while forward_frontier and backward_frontier:
        forward = len(forward_frontier) <= len(backward_frontier)
        frontier = forward_frontier if forward else backward_frontier
        visited = forward_visited if forward else backward_visited
        other_visited = backward_visited if forward else forward_visited
        following = []

        for current in frontier:
            nodes_expanded += 1
            path = visited[current]
            for move in MOVE_NAMES:
                # Two turns of one face merge into at most one HTM move.
                if path and move[0] == path[-1][0]:
                    continue
                neighbor = apply(current, move)
                if neighbor in visited:
                    continue
                visited[neighbor] = path + [move]
                if neighbor in other_visited:
                    forward_path = forward_visited[neighbor]
                    backward_path = backward_visited[neighbor]
                    # Reverse the goal-side path so it leads to the solved cube.
                    moves = forward_path + [inv(m) for m in reversed(backward_path)]
                    check = state
                    for step in moves:
                        check = apply(check, step)
                    if not is_solved(check):
                        raise RuntimeError("Bidirectional path reconstruction failed")
                    return moves, nodes_expanded
                following.append(neighbor)

        if forward:
            forward_frontier = following
        else:
            backward_frontier = following

    raise ValueError("State cannot reach SOLVED using the cube move set")
