"""The 2x2 cube: immutable corner states, face turns, scrambles and stickers.

Owner: Member 1 (Ahmed Mostafa).

State = (cp, co), with eight entries in each tuple. Slots are ordered
URF, UFL, ULB, UBR, DFR, DLF, DBL, DRB. DBL (index 6) stays fixed because
none of U, R or F touches it. Clockwise means viewed from outside that face.

For each slot, co is the index of its cubie's U/D sticker in the ordered
corner-face triple below. Twists add modulo 3; their sum stays 0 modulo 3.
The move API expects valid states and one of the nine MOVE_NAMES.
"""

import random


SOLVED = (tuple(range(8)), (0,) * 8)

# Retained for compatibility with callers of the original scaffold.
_FAKE_SCRAMBLED = ((1, 0, 2, 3, 4, 5, 6, 7), (1, 2, 0, 0, 0, 0, 0, 0))
# The unfinished solvers still import this demonstration sequence.
FAKE_SOLUTION = ["R", "U", "R'", "U'"]

MOVE_NAMES = ["U", "U2", "U'", "R", "R2", "R'", "F", "F2", "F'"]

# Each table is (source_slots, twists): entry i describes destination slot i.
# new_cp[i] = cp[source_slots[i]]
# new_co[i] = (co[source_slots[i]] + twists[i]) % 3
_QUARTER_TURNS = {
    "U": ((3, 0, 1, 2, 4, 5, 6, 7), (0, 0, 0, 0, 0, 0, 0, 0)),
    "R": ((4, 1, 2, 0, 7, 5, 6, 3), (2, 0, 0, 1, 1, 0, 0, 2)),
    "F": ((1, 5, 2, 3, 0, 4, 6, 7), (1, 2, 0, 0, 2, 1, 0, 0)),
}

# Compose each quarter turn one, two and three times. A third clockwise
# quarter turn is the inverse. MOVES values are immutable (cp, co) tables.
MOVES = {}
for _face, (_sources, _twists) in _QUARTER_TURNS.items():
    _cp, _co = SOLVED
    for _suffix in ("", "2", "'"):
        _cp = tuple(_cp[_sources[i]] for i in range(8))
        _co = tuple((_co[_sources[i]] + _twists[i]) % 3 for i in range(8))
        MOVES[_face + _suffix] = (_cp, _co)


def inv(move):
    """Return the inverse move name: R -> R', R' -> R, R2 -> R2."""
    if move.endswith("'"):
        return move[0]
    if move.endswith("2"):
        return move
    return move + "'"


def apply(state, move):
    """Return the state after a face turn, without modifying the input.

    Inputs must follow the corner convention above. An unknown move name
    raises KeyError. The returned pair of tuples is hashable for search.
    """
    cp, co = state
    sources, twists = MOVES[move]
    new_cp = tuple(cp[source] for source in sources)
    new_co = tuple((co[source] + twist) % 3
                   for source, twist in zip(sources, twists))
    return new_cp, new_co


def is_solved(state):
    """Return True exactly when state equals the fixed-frame solved state."""
    return state == SOLVED


def scramble(n):
    """Return (state, moves) after n random moves starting at SOLVED.

    Adjacent moves always use different faces. This is a random walk, not a
    uniform sample of states, and n is not necessarily the shortest distance.
    Zero returns (SOLVED, []). Negative n raises ValueError; non-integer n
    (including bool) raises TypeError.
    """
    if not isinstance(n, int) or isinstance(n, bool):
        raise TypeError("n must be an integer")
    if n < 0:
        raise ValueError("n must be non-negative")
    state = SOLVED
    moves = []
    for _ in range(n):
        choices = [move for move in MOVE_NAMES
                   if not moves or move[0] != moves[-1][0]]
        move = random.choice(choices)
        state = apply(state, move)
        moves.append(move)
    return state, moves


FACE_ORDER = ["U", "R", "F", "D", "L", "B"]
COLOR_OF_FACE = {"U": "W", "R": "R", "F": "G", "D": "Y", "L": "O", "B": "B"}

# Row-major sticker indices in face order U, R, F, D, L, B.
# Each triple starts with the U/D face, then follows the corner's handedness.
# Reading B and D from outside matters: they are not mirrored front faces.
_CORNER_FACELETS = (
    (3, 4, 9),     # URF: U, R, F
    (2, 8, 17),    # UFL: U, F, L
    (0, 16, 21),   # ULB: U, L, B
    (1, 20, 5),    # UBR: U, B, R
    (13, 11, 6),   # DFR: D, F, R
    (12, 19, 10),  # DLF: D, L, F
    (14, 23, 18),  # DBL: D, B, L
    (15, 7, 22),   # DRB: D, R, B
)
_CORNER_COLORS = tuple(
    tuple(COLOR_OF_FACE[face] for face in faces)
    for faces in ("URF", "UFL", "ULB", "UBR", "DFR", "DLF", "DBL", "DRB")
)


def get_facelets(state):
    """Return 24 sticker colors for a valid corner state.

    Faces are U, R, F, D, L, B; each face uses row-major positions 0 1 / 2 3.
    Sticker index = face_index * 4 + position. Colors are W, R, G, Y, O, B.
    Orientation rotates a cubie's three colors within its destination triple.
    """
    cp, co = state
    facelets = [""] * 24
    for slot in range(8):
        cubie = cp[slot]
        twist = co[slot]
        for sticker in range(3):
            index = _CORNER_FACELETS[slot][(sticker + twist) % 3]
            facelets[index] = _CORNER_COLORS[cubie][sticker]
    return facelets
