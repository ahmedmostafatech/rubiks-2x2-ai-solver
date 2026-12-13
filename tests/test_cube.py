"""Cube correctness tests and solver-interface checks.

Cube tests and the BFS, bidirectional, and IDA* correctness tests are active.
The all-solver correctness test stays skipped while Greedy is still a stub.
Run from the project root with:
    python -m unittest discover -s tests
"""
from collections import Counter
from math import factorial
import random
import unittest

from src.cube import (
    SOLVED, MOVE_NAMES, MOVES, FACE_ORDER, COLOR_OF_FACE,
    inv, apply, scramble, is_solved, get_facelets,
)
from src.solvers import SOLVERS
from src.solvers import bfs, bidirectional, heuristics, ida_star


_SOLVED_FACELETS = "WWWWRRRRGGGGYYYYOOOOBBBB"


def _sticker_geometry():
    """Independent row-major face geometry: x right, y up, z front.

    Each face is viewed from outside. The U/F/D and L/F/R/B edges agree
    with the unfolded net; in particular B and D need their own directions.
    This reference uses no production move tables or corner/facelet maps.
    """
    stickers = []
    for face in "URFDLB":
        for row in range(2):
            for col in range(2):
                horizontal, vertical = 2 * col - 1, 1 - 2 * row
                position, normal = {
                    "U": ((horizontal, 1, -vertical), (0, 1, 0)),
                    "R": ((1, vertical, -horizontal), (1, 0, 0)),
                    "F": ((horizontal, vertical, 1), (0, 0, 1)),
                    "D": ((horizontal, -1, vertical), (0, -1, 0)),
                    "L": ((-1, vertical, horizontal), (-1, 0, 0)),
                    "B": ((-horizontal, vertical, -1), (0, 0, -1)),
                }[face]
                stickers.append((position, normal))
    return stickers


_STICKER_GEOMETRY = _sticker_geometry()
_STICKER_INDEX = {geometry: i for i, geometry in enumerate(_STICKER_GEOMETRY)}


def _physical_move(facelets, move):
    """Rotate stickers by -90 degrees around the outward face normal."""
    face = move[0]
    axis = {"U": 1, "R": 0, "F": 2}[face]
    turns = 2 if move.endswith("2") else 3 if move.endswith("'") else 1

    def rotate(vector):
        x, y, z = vector
        return {"U": (-z, y, x), "R": (x, z, -y), "F": (y, -x, z)}[face]

    result = list(facelets)
    for _ in range(turns):
        following = [None] * 24
        for index, (position, normal) in enumerate(_STICKER_GEOMETRY):
            if position[axis] == 1:
                position, normal = rotate(position), rotate(normal)
            following[_STICKER_INDEX[(position, normal)]] = result[index]
        result = following
    return result


def _sample_states():
    """Deterministic states without changing the application's random state."""
    rng = random.Random(20261212)
    state = SOLVED
    yield state
    for step in range(80):
        state = apply(state, rng.choice(MOVE_NAMES))
        if step % 8 == 7:
            yield state


class TestBasics(unittest.TestCase):
    def test_solved_state_has_8_corners(self):
        self.assertEqual(SOLVED, (tuple(range(8)), (0,) * 8))

    def test_there_are_9_moves(self):
        self.assertEqual(
            MOVE_NAMES, ["U", "U2", "U'", "R", "R2", "R'", "F", "F2", "F'"]
        )
        self.assertEqual(set(MOVES), set(MOVE_NAMES))
        for move, (permutation, twists) in MOVES.items():
            with self.subTest(move=move):
                self.assertIsInstance(permutation, tuple)
                self.assertIsInstance(twists, tuple)
                self.assertEqual(sorted(permutation), list(range(8)))
                self.assertEqual(len(twists), 8)
                self.assertTrue(all(twist in (0, 1, 2) for twist in twists))
                self.assertEqual(sum(twists) % 3, 0)
                self.assertEqual((permutation[6], twists[6]), (6, 0))

    def test_inverse_of_inverse_is_the_same_move(self):
        for move in MOVE_NAMES:
            with self.subTest(move=move):
                self.assertEqual(inv(inv(move)), move)
                self.assertIn(inv(move), MOVE_NAMES)

    def test_scramble_returns_the_requested_number_of_moves(self):
        _, moves = scramble(7)
        self.assertEqual(len(moves), 7)
        self.assertIsInstance(moves, list)

    def test_facelets_gives_24_stickers(self):
        self.assertEqual(len(get_facelets(SOLVED)), 24)

    def test_every_solver_returns_a_list_and_a_node_count(self):
        state, _ = scramble(5)
        for name, solve in SOLVERS.items():
            with self.subTest(solver=name):
                moves, nodes = solve(state)
                self.assertIsInstance(moves, list)
                self.assertIsInstance(nodes, int)

    def test_every_solver_handles_solved_input(self):
        for name, solve in SOLVERS.items():
            with self.subTest(solver=name):
                self.assertEqual(solve(SOLVED), ([], 1))


class TestRealCube(unittest.TestCase):
    def test_four_turns_come_back_to_start(self):
        for state in _sample_states():
            for move in MOVE_NAMES:
                with self.subTest(state=state, move=move):
                    result = state
                    for _ in range(4):
                        result = apply(result, move)
                    self.assertEqual(result, state)

    def test_move_then_its_inverse_is_identity(self):
        for state in _sample_states():
            for move in MOVE_NAMES:
                with self.subTest(state=state, move=move):
                    self.assertEqual(apply(apply(state, move), inv(move)), state)

    def test_half_turn_matches_two_quarter_turns(self):
        for state in _sample_states():
            for face in "URF":
                with self.subTest(state=state, face=face):
                    self.assertEqual(
                        apply(state, face + "2"), apply(apply(state, face), face)
                    )
                    self.assertEqual(apply(apply(state, face + "2"), face + "2"), state)

    def test_inverse_matches_three_quarter_turns(self):
        for state in _sample_states():
            for face in "URF":
                with self.subTest(state=state, face=face):
                    self.assertEqual(
                        apply(state, face + "'"),
                        apply(apply(apply(state, face), face), face),
                    )

    def test_moves_preserve_legal_state_and_fixed_dbl_corner(self):
        for state in _sample_states():
            for move in MOVE_NAMES:
                with self.subTest(state=state, move=move):
                    cp, co = apply(state, move)
                    self.assertEqual(sorted(cp), list(range(8)))
                    self.assertEqual(len(co), 8)
                    self.assertTrue(all(twist in (0, 1, 2) for twist in co))
                    self.assertEqual(sum(co) % 3, 0)
                    self.assertEqual((cp[6], co[6]), (6, 0))

    def test_apply_does_not_mutate_input_and_returns_hashable_tuples(self):
        for state in _sample_states():
            original = (tuple(state[0]), tuple(state[1]))
            for move in MOVE_NAMES:
                with self.subTest(state=state, move=move):
                    result = apply(state, move)
                    self.assertEqual(state, original)
                    self.assertIsNot(result, state)
                    self.assertIsInstance(result, tuple)
                    self.assertTrue(all(isinstance(part, tuple) for part in result))
                    self.assertEqual({result: "visited"}[result], "visited")

    def test_u_relocates_orientations_without_adding_twists(self):
        for state in _sample_states():
            with self.subTest(state=state):
                self.assertEqual(sorted(apply(state, "U")[1]), sorted(state[1]))
        self.assertEqual(apply(SOLVED, "U")[1], (0,) * 8)

    def test_r_and_f_twist_four_corners(self):
        for move in ("R", "F"):
            with self.subTest(move=move):
                twists = apply(SOLVED, move)[1]
                self.assertEqual(Counter(twists), {0: 4, 1: 2, 2: 2})
                self.assertEqual(apply(SOLVED, move + "2")[1], (0,) * 8)

    def test_is_solved_recognizes_real_moves_and_inverse_sequences(self):
        self.assertTrue(is_solved(SOLVED))
        for move in MOVE_NAMES:
            with self.subTest(move=move):
                changed = apply(SOLVED, move)
                self.assertFalse(is_solved(changed))
                self.assertTrue(is_solved(apply(changed, inv(move))))

    @unittest.skip("Greedy is still a stub; Member 1 solvers are tested separately")
    def test_every_solver_actually_solves_the_cube(self):
        state, _ = scramble(6)
        for name, solve in SOLVERS.items():
            moves, _ = solve(state)
            result = state
            for move in moves:
                result = apply(result, move)
            self.assertTrue(is_solved(result), name)


class TestUninformedSolvers(unittest.TestCase):
    """Check real solutions and optimality against shallow move-graph shells."""

    def assert_solution(self, solve, state, distance):
        original = (tuple(state[0]), tuple(state[1]))
        moves, nodes = solve(state)
        self.assertIsInstance(moves, list)
        self.assertIsInstance(nodes, int)
        self.assertGreaterEqual(nodes, 1)
        self.assertEqual(len(moves), distance)
        self.assertTrue(all(move in MOVE_NAMES for move in moves))
        self.assertTrue(all(a[0] != b[0] for a, b in zip(moves, moves[1:])))
        result = state
        for move in moves:
            result = apply(result, move)
        self.assertEqual(result, SOLVED)
        self.assertEqual(state, original)

    def test_solved_input_contract(self):
        for solve in (bfs.solve, bidirectional.solve):
            with self.subTest(solver=solve.__module__):
                self.assertEqual(solve(SOLVED), ([], 1))

    def test_every_single_move_is_solved_optimally(self):
        for solve in (bfs.solve, bidirectional.solve):
            for move in MOVE_NAMES:
                with self.subTest(solver=solve.__module__, move=move):
                    state = apply(SOLVED, move)
                    self.assert_solution(solve, state, 1)

    def test_exact_shallow_distances_without_same_face_pruning(self):
        # Build an independent distance oracle using every outgoing move.
        # All depth-two states and a small depth-three sample keep this fast.
        distances = {SOLVED: 0}
        frontier = [SOLVED]
        samples = []
        for depth in range(1, 4):
            following = []
            for current in frontier:
                for move in MOVE_NAMES:
                    neighbor = apply(current, move)
                    if neighbor not in distances:
                        distances[neighbor] = depth
                        following.append(neighbor)
            if depth == 2:
                samples.extend(following)
            elif depth == 3:
                samples.extend(following[:9])
            frontier = following
        self.assertTrue(samples)
        for solve in (bfs.solve, bidirectional.solve):
            for state in samples:
                with self.subTest(solver=solve.__module__, state=state):
                    self.assert_solution(solve, state, distances[state])


class TestInformedSolvers(unittest.TestCase):
    """Pattern-database coverage, admissibility, and optimal IDA* solutions."""

    @staticmethod
    def random_state(rng, scramble_length):
        state = SOLVED
        last_face = None
        for _ in range(scramble_length):
            choices = [move for move in MOVE_NAMES if move[0] != last_face]
            move = rng.choice(choices)
            state = apply(state, move)
            last_face = move[0]
        return state

    def test_pattern_databases_cover_and_cache_the_abstract_spaces(self):
        orientation, permutation = heuristics.build_pattern_databases()
        self.assertEqual(len(orientation), 3 ** 6)
        self.assertTrue(all(distance >= 0 for distance in orientation))
        self.assertEqual(max(orientation), 6)
        self.assertEqual(len(permutation), 7 * 6 * 5 * 4 * 3 * 2 * 1)
        self.assertTrue(all(distance >= 0 for distance in permutation))
        self.assertIs(heuristics.build_pattern_databases()[0], orientation)
        self.assertIs(heuristics.build_pattern_databases()[1], permutation)
        self.assertEqual(heuristics.h(SOLVED), 0)

    def test_heuristic_is_admissible_on_scrambles_of_depths_one_to_eleven(self):
        rng = random.Random(35017)
        for depth in range(1, 12):
            for sample in range(2):
                state = self.random_state(rng, depth)
                optimal_moves, _ = bidirectional.solve(state)
                estimate = heuristics.h(state)
                with self.subTest(depth=depth, sample=sample):
                    self.assertLessEqual(estimate, len(optimal_moves))

    def test_ida_star_is_optimal_on_hard_scrambles(self):
        rng = random.Random(90311)
        for depth in range(8, 12):
            state = self.random_state(rng, depth)
            expected_moves, _ = bidirectional.solve(state)
            moves, nodes = ida_star.solve(state)
            with self.subTest(scramble_depth=depth):
                self.assertEqual(len(moves), len(expected_moves))
                self.assertGreaterEqual(nodes, 1)
                self.assertTrue(all(move in MOVE_NAMES for move in moves))
                self.assertTrue(all(a[0] != b[0] for a, b in zip(moves, moves[1:])))
                result = state
                for move in moves:
                    result = apply(result, move)
                self.assertTrue(is_solved(result))

    def test_certified_maximum_distance_positions(self):
        # A separate, unpruned BFS over all 7! * 3**6 states certified these
        # fixtures at distance 11 (the HTM diameter), not merely scramble
        # length 11. The complete distance-11 shell contains 2,644 states.
        states = (
            (tuple(range(8)), (1, 0, 1, 0, 2, 1, 0, 1)),
            ((7, 5, 4, 3, 0, 1, 6, 2), (0, 2, 1, 1, 0, 0, 0, 2)),
        )
        for state in states:
            for solve in (bidirectional.solve, ida_star.solve):
                with self.subTest(state=state, solver=solve.__module__):
                    moves, nodes = solve(state)
                    self.assertEqual(len(moves), 11)
                    self.assertGreaterEqual(nodes, 1)
                    result = state
                    for move in moves:
                        result = apply(result, move)
                    self.assertEqual(result, SOLVED)

    def test_max_is_admissible_when_one_move_changes_both_patterns(self):
        orientation, permutation = heuristics.build_pattern_databases()
        turned = apply(SOLVED, "R")
        orientation_distance = orientation[
            sum(value * (3 ** (5 - index)) for index, value in enumerate(turned[1][:6]))
        ]
        piece_to_digit = {piece: digit for digit, piece in enumerate((0, 1, 2, 3, 4, 5, 7))}
        perm = tuple(piece_to_digit[turned[0][slot]] for slot in (0, 1, 2, 3, 4, 5, 7))
        rank = sum(
            sum(other < value for other in perm[index + 1:])
            * factorial(6 - index)
            for index, value in enumerate(perm)
        )
        permutation_distance = permutation[rank]
        self.assertEqual((orientation_distance, permutation_distance), (1, 1))
        self.assertEqual(heuristics.h(turned), max(orientation_distance, permutation_distance))
        self.assertEqual(heuristics.h(turned), 1)
        self.assertEqual(orientation_distance + permutation_distance, 2)

    def test_ida_star_solved_input_contract(self):
        self.assertEqual(ida_star.solve(SOLVED), ([], 1))


class TestScramble(unittest.TestCase):
    def test_zero_moves_returns_solved_and_an_empty_list(self):
        self.assertEqual(scramble(0), (SOLVED, []))

    def test_negative_move_count_is_rejected(self):
        for count in (-1, -20):
            with self.subTest(count=count), self.assertRaises(ValueError):
                scramble(count)

    def test_non_integer_move_count_is_rejected(self):
        for count in (1.5, "3", None, True, False):
            with self.subTest(count=count), self.assertRaises(TypeError):
                scramble(count)

    def test_scrambles_replay_exactly_without_adjacent_same_face(self):
        for count in (1, 2, 7, 25, 100):
            with self.subTest(count=count):
                state, moves = scramble(count)
                self.assertEqual(len(moves), count)
                self.assertTrue(all(move in MOVE_NAMES for move in moves))
                self.assertTrue(all(a[0] != b[0] for a, b in zip(moves, moves[1:])))
                replay = SOLVED
                for move in moves:
                    replay = apply(replay, move)
                self.assertEqual(state, replay)
                for move in reversed(moves):
                    replay = apply(replay, inv(move))
                self.assertEqual(replay, SOLVED)

    def test_scramble_uses_randomness_reproducibly(self):
        previous_rng_state = random.getstate()
        try:
            random.seed(3510)
            first = scramble(30)
            random.seed(3510)
            self.assertEqual(scramble(30), first)
            random.seed(8372)
            self.assertNotEqual(scramble(30)[1], first[1])
        finally:
            random.setstate(previous_rng_state)


class TestFacelets(unittest.TestCase):
    def test_solved_colors_follow_the_exact_shared_face_order(self):
        self.assertEqual(FACE_ORDER, list("URFDLB"))
        self.assertEqual(COLOR_OF_FACE, dict(zip("URFDLB", "WRGYOB")))
        self.assertEqual(get_facelets(SOLVED), list(_SOLVED_FACELETS))

    def test_clockwise_quarter_turn_colors(self):
        expected = {
            "U": "WWWWBBRRRRGGYYYYGGOOOOBB",
            "R": "WGWGRRRRGYGYYBYBOOOOWBWB",
            "F": "WWOOWRWRGGGGRRYYOYOYBBBB",
        }
        for move, colors in expected.items():
            with self.subTest(move=move):
                self.assertEqual("".join(get_facelets(apply(SOLVED, move))), colors)

    def test_every_move_matches_independent_3d_sticker_rotation(self):
        for state in _sample_states():
            before = get_facelets(state)
            for move in MOVE_NAMES:
                with self.subTest(state=state, move=move):
                    self.assertEqual(
                        get_facelets(apply(state, move)), _physical_move(before, move)
                    )

    def test_long_sequence_matches_independent_3d_sticker_rotation(self):
        rng = random.Random(1017)
        state = SOLVED
        physical = list(_SOLVED_FACELETS)
        for step in range(300):
            move = rng.choice(MOVE_NAMES)
            state = apply(state, move)
            physical = _physical_move(physical, move)
            with self.subTest(step=step, move=move):
                self.assertEqual(get_facelets(state), physical)

    def test_scramble_facelets_match_replaying_physical_sticker_moves(self):
        state, moves = scramble(50)
        physical = list(_SOLVED_FACELETS)
        for move in moves:
            physical = _physical_move(physical, move)
        self.assertEqual(get_facelets(state), physical)

    def test_each_color_occurs_four_times_for_real_states(self):
        for state in _sample_states():
            with self.subTest(state=state):
                colors = get_facelets(state)
                self.assertIsInstance(colors, list)
                self.assertEqual(len(colors), 24)
                self.assertEqual(Counter(colors), dict.fromkeys("WRGYOB", 4))

    def test_facelets_are_fresh_and_do_not_change_the_state(self):
        state = apply(apply(SOLVED, "R"), "U")
        original = (tuple(state[0]), tuple(state[1]))
        colors = get_facelets(state)
        expected = colors.copy()
        colors[0] = "changed outside the cube"
        self.assertEqual(state, original)
        self.assertEqual(get_facelets(state), expected)


if __name__ == "__main__":
    unittest.main()
