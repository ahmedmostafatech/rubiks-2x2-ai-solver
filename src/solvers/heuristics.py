"""Admissible pattern-database heuristics for the fixed-corner 2x2 cube.

The orientation abstraction forgets corner positions. The permutation
abstraction forgets corner twists. Their exact distances are lower bounds on
the full problem, so their maximum is also an admissible heuristic.
"""
from collections import deque
from functools import lru_cache
from itertools import permutations
from math import factorial

from src.cube import MOVE_NAMES, MOVES


_MOVABLE_SLOTS = (0, 1, 2, 3, 4, 5, 7)
_PIECE_TO_DIGIT = {piece: digit for digit, piece in enumerate(_MOVABLE_SLOTS)}
_SLOT_TO_ABSTRACT_INDEX = {slot: index for index, slot in enumerate(_MOVABLE_SLOTS)}
_FACTORIALS = tuple(factorial(value) for value in range(7))
_ORIENTATION_COUNT = 3 ** 6
_PERMUTATION_COUNT = factorial(7)


def _orientation_index(orientations):
    """Rank the six independent corner twists as a base-three integer."""
    index = 0
    for orientation in orientations:
        index = index * 3 + orientation
    return index


def _permutation_index(permutation):
    """Return the lexicographic Lehmer rank of a permutation of 0..6."""
    rank = 0
    available = (1 << 7) - 1
    for position, value in enumerate(permutation):
        smaller_to_right = (available & ((1 << value) - 1)).bit_count()
        rank += smaller_to_right * _FACTORIALS[6 - position]
        available &= ~(1 << value)
    return rank


@lru_cache(maxsize=1)
def _build_pattern_databases():
    """Build both abstract distance tables once, by BFS outward from SOLVED."""
    orientation_distances = [-1] * _ORIENTATION_COUNT
    orientation_goal = (0,) * 6
    orientation_distances[0] = 0
    frontier = deque([orientation_goal])

    while frontier:
        orientations = frontier.popleft()
        current_index = _orientation_index(orientations)
        # DBL (slot 6) is fixed at twist zero. The final movable corner's
        # twist is determined by the total-twist invariant modulo three.
        full_orientation = orientations + (0, (-sum(orientations)) % 3)
        for move in MOVE_NAMES:
            sources, twists = MOVES[move]
            following = tuple(
                (full_orientation[sources[slot]] + twists[slot]) % 3
                for slot in range(6)
            )
            following_index = _orientation_index(following)
            if orientation_distances[following_index] == -1:
                orientation_distances[following_index] = orientation_distances[current_index] + 1
                frontier.append(following)

    if any(distance < 0 for distance in orientation_distances):
        raise RuntimeError("Orientation pattern database is not fully reachable")

    # Enumerating permutations in lexicographic order gives their Lehmer rank.
    permutations_by_rank = tuple(permutations(range(7)))
    permutation_rank = {state: rank for rank, state in enumerate(permutations_by_rank)}
    if _permutation_index(permutations_by_rank[-1]) != _PERMUTATION_COUNT - 1:
        raise RuntimeError("Permutation Lehmer ranking is inconsistent")

    # Each entry says which abstract old slot supplies a destination slot.
    abstract_sources = {}
    for move in MOVE_NAMES:
        sources, _ = MOVES[move]
        abstract_sources[move] = tuple(
            _SLOT_TO_ABSTRACT_INDEX[sources[slot]] for slot in _MOVABLE_SLOTS
        )

    permutation_distances = [-1] * _PERMUTATION_COUNT
    permutation_distances[0] = 0
    frontier = deque([0])
    while frontier:
        current_rank = frontier.popleft()
        state = permutations_by_rank[current_rank]
        next_distance = permutation_distances[current_rank] + 1
        for sources in abstract_sources.values():
            following = tuple(state[source] for source in sources)
            following_rank = permutation_rank[following]
            if permutation_distances[following_rank] == -1:
                permutation_distances[following_rank] = next_distance
                frontier.append(following_rank)

    if any(distance < 0 for distance in permutation_distances):
        raise RuntimeError("Permutation pattern database is not fully reachable")

    return tuple(orientation_distances), tuple(permutation_distances)


def build_pattern_databases():
    """Return the cached orientation and permutation distance tables.

    The orientation table has one entry per assignment of the six independent
    twists (3**6). The permutation table has one entry per arrangement of the
    seven movable corners (7!). The fixed DBL corner is omitted from both.
    """
    return _build_pattern_databases()


def h(state):
    """Return max(orientation distance, permutation distance) for ``state``."""
    orientation_distances, permutation_distances = build_pattern_databases()
    cp, co = state
    orientation_index = _orientation_index(co[:6])
    permutation = tuple(_PIECE_TO_DIGIT[cp[slot]] for slot in _MOVABLE_SLOTS)
    permutation_index = _permutation_index(permutation)
    # Adding the estimates could count the same move twice.
    return max(orientation_distances[orientation_index],
               permutation_distances[permutation_index])
