"""Shared solver registry for the GUI and benchmark.

Each solver returns (list_of_moves, nodes_expanded) for a cube state.
"""
from . import bfs, bidirectional, ida_star, greedy

SOLVERS = {
    "BFS": bfs.solve,
    "Bidirectional BFS": bidirectional.solve,
    "IDA*": ida_star.solve,
    "Greedy": greedy.solve,
}
