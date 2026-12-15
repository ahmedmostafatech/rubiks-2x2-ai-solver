"""Cube correctness, solver interfaces, game features and GUI integration.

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
from src.game.features import GameTimer, Leaderboard, MoveCounter, MoveHistory
from src.solvers import SOLVERS
from src.solvers import bfs, bidirectional, greedy, heuristics, ida_star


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

    def test_every_solver_actually_solves_the_cube(self):
        state = SOLVED
        for move in ("R", "U", "F2", "R2", "U", "F"):
            state = apply(state, move)
        self.assertIs(SOLVERS["Greedy"], greedy.solve)
        for name, solve in SOLVERS.items():
            with self.subTest(solver=name):
                moves, _ = solve(state)
                result = state
                for move in moves:
                    result = apply(result, move)
                self.assertTrue(is_solved(result))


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


class TestGreedy(unittest.TestCase):
    @staticmethod
    def replay(state, moves):
        for move in moves:
            state = apply(state, move)
        return state

    def test_corner_count_includes_twists_and_can_overestimate(self):
        self.assertEqual(greedy.misplaced_corners(SOLVED), 0)
        self.assertEqual(greedy._score(SOLVED), 0)
        twisted = (SOLVED[0], (1, 2, 0, 0, 0, 0, 0, 0))
        self.assertEqual(greedy.misplaced_cubies(twisted), 2)
        for move in MOVE_NAMES:
            with self.subTest(move=move):
                state = apply(SOLVED, move)
                self.assertEqual(greedy.misplaced_corners(state), 4)
                self.assertGreater(greedy._score(state), 1)
                self.assertEqual(greedy.solve(state), ([inv(move)], 2))

    def test_valid_paths_at_exact_depths_one_to_five(self):
        for scramble_moves in ("U2 F2 R2 F U2", "U R2 F' U2 R", "R U F2 R2 U"):
            state = SOLVED
            for depth, move in enumerate(scramble_moves.split(), 1):
                state = apply(state, move)
                with self.subTest(scramble=scramble_moves, depth=depth):
                    optimal, _ = bidirectional.solve(state)
                    self.assertEqual(len(optimal), depth)
                    moves, nodes = greedy.solve(state)
                    self.assertGreaterEqual(len(moves), depth)
                    self.assertTrue(all(m in MOVE_NAMES for m in moves))
                    self.assertTrue(all(a[0] != b[0] for a, b in zip(moves, moves[1:])))
                    self.assertEqual(self.replay(state, moves), SOLVED)
                    self.assertGreaterEqual(nodes, len(moves) + 1)
                    self.assertLessEqual(nodes, 50000)

    def test_greedy_can_take_a_longer_path_than_both_optimal_solvers(self):
        for scramble_moves in ("U2 F2 R2 F U2", "R U F2 R2 U F"):
            state = self.replay(SOLVED, scramble_moves.split())
            moves, nodes = greedy.solve(state)
            self.assertEqual(self.replay(state, moves), SOLVED)
            self.assertEqual(greedy.solve(state), (moves, nodes))
            for solve in (ida_star.solve, bidirectional.solve):
                with self.subTest(scramble=scramble_moves, solver=solve.__module__):
                    optimal, _ = solve(state)
                    self.assertEqual(self.replay(state, optimal), SOLVED)
                    self.assertGreater(len(moves), len(optimal))

    def test_node_budget_counts_pops_and_accepts_goal_on_last_pop(self):
        state = self.replay(SOLVED, "U2 F2 R2 F U2".split())
        self.assertEqual(greedy.solve(SOLVED, max_nodes=0), ([], 1))
        for limit in (0, 1, 6):
            with self.subTest(limit=limit):
                self.assertEqual(greedy.solve(state, max_nodes=limit), ([], limit))
        moves, nodes = greedy.solve(state, max_nodes=7)
        self.assertEqual(nodes, 7)
        self.assertEqual(len(moves), 6)
        self.assertEqual(self.replay(state, moves), SOLVED)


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


class TestMoveCounter(unittest.TestCase):
    def test_increment_legacy_add_and_reset_are_per_game(self):
        counter, other = MoveCounter(), MoveCounter()
        self.assertEqual(counter.count, 0)
        counter.add()
        counter.increment()
        self.assertEqual(counter.count, 2)
        self.assertEqual(other.count, 0)
        counter.decrement()
        self.assertEqual(counter.count, 1)
        counter.reset()
        self.assertEqual(counter.count, 0)
        counter.decrement()
        self.assertEqual(counter.count, 0)


class TestGameTimer(unittest.TestCase):
    def test_repeated_start_stop_and_resume_exclude_paused_time(self):
        from unittest.mock import patch
        with patch("src.game.features.time.perf_counter", return_value=0.0) as clock:
            timer = GameTimer()
            timer.stop()
            self.assertIsInstance(timer.elapsed(), float)
            self.assertEqual(timer.elapsed(), 0.0)
            timer.start()
            clock.return_value = 1.25
            timer.start()
            self.assertEqual(timer.elapsed(), 1.25)
            clock.return_value = 2.5
            timer.stop()
            clock.return_value = 25.0
            timer.stop()
            self.assertEqual(timer.elapsed(), 2.5)
            timer.start()
            clock.return_value = 25.75
            self.assertEqual(timer.elapsed(), 3.25)
            timer.stop()
            clock.return_value = 30.0
            self.assertEqual(timer.elapsed(), 3.25)

    def test_reset_discards_running_and_accumulated_time(self):
        from unittest.mock import patch
        with patch("src.game.features.time.perf_counter", return_value=1.0) as clock:
            timer = GameTimer()
            timer.start()
            clock.return_value = 4.0
            timer.stop()
            timer.start()
            clock.return_value = 5.0
            timer.reset()
            clock.return_value = 8.0
            self.assertEqual(timer.elapsed(), 0.0)
            timer.start()
            clock.return_value = 8.5
            self.assertEqual(timer.elapsed(), 0.5)


class TestMoveHistory(unittest.TestCase):
    def test_undo_and_redo_replay_every_cube_state(self):
        history = MoveHistory()
        self.assertEqual(history.moves, [])
        self.assertIsNone(history.undo())
        self.assertIsNone(history.redo())
        moves = list(MOVE_NAMES)
        states = [SOLVED]
        for move in moves:
            history.push(move)
            states.append(apply(states[-1], move))
        self.assertEqual(history.moves, moves)
        state = states[-1]
        for i in reversed(range(len(moves))):
            self.assertTrue(history.can_undo())
            inverse = history.undo()
            self.assertEqual(inverse, inv(moves[i]))
            state = apply(state, inverse)
            self.assertEqual(state, states[i])
            self.assertEqual(history.moves, moves[:i])
        self.assertFalse(history.can_undo())
        for i, move in enumerate(moves):
            self.assertTrue(history.can_redo())
            restored = history.redo()
            self.assertEqual(restored, move)
            state = apply(state, restored)
            self.assertEqual(state, states[i + 1])
        self.assertFalse(history.can_redo())
        self.assertEqual(history.moves, moves)

    def test_only_a_valid_new_move_discards_the_redo_branch(self):
        history = MoveHistory()
        for move in ("U", "R", "F2"):
            history.push(move)
        history.undo()
        history.undo()
        with self.assertRaises(ValueError):
            history.push("X")
        self.assertEqual(history.moves, ["U"])
        self.assertEqual(history.redo(), "R")
        history.push("U'")
        self.assertEqual(history.moves, ["U", "R", "U'"])
        self.assertFalse(history.can_redo())
        self.assertIsNone(history.redo())

    def test_clear_empties_both_stacks_for_one_game(self):
        history, other = MoveHistory(), MoveHistory()
        history.push("F")
        history.push("U")
        history.undo()
        other.push("R")
        history.clear()
        self.assertEqual(history.moves, [])
        self.assertFalse(history.can_undo())
        self.assertFalse(history.can_redo())
        self.assertEqual(other.moves, ["R"])


class TestGuiKeyboard(unittest.TestCase):
    """Exercise keyboard play without starting Pygame or opening a window."""

    @classmethod
    def setUpClass(cls):
        try:
            import pygame
        except ModuleNotFoundError:
            raise unittest.SkipTest("Pygame is optional for core cube tests")
        from src.gui import main
        cls.pygame = pygame
        cls.gui = main

    def key(self, key, modifiers=0, repeat=False):
        return self.pygame.event.Event(
            self.pygame.KEYDOWN, key=key, mod=modifiers, repeat=repeat
        )

    def test_face_keys_cover_all_moves_and_inverse_turns_restore_cube(self):
        pg = self.pygame
        translated = set()
        for key, digit, face in ((pg.K_u, pg.K_1, "U"),
                                 (pg.K_r, pg.K_2, "R"),
                                 (pg.K_f, pg.K_3, "F")):
            variants = ((key, 0, face), (key, pg.KMOD_LSHIFT, face + "'"),
                        (key, pg.KMOD_RSHIFT, face + "'"),
                        (key, pg.KMOD_LALT, face + "2"),
                        (key, pg.KMOD_RALT | pg.KMOD_LSHIFT, face + "2"),
                        (digit, 0, face + "2"))
            for pressed, modifiers, move in variants:
                with self.subTest(move=move, modifiers=modifiers):
                    event = self.key(pressed, modifiers)
                    self.assertEqual(self.gui._move_for_key(event), move)
                    session = self.gui._GuiSession()
                    session.handle_key(event)
                    self.assertEqual(session.state, apply(SOLVED, move))
                    translated.add(move)
        self.assertEqual(translated, set(MOVE_NAMES))
        session = self.gui._GuiSession()
        session.handle_key(self.key(pg.K_r))
        self.assertFalse(is_solved(session.state))
        session.handle_key(self.key(pg.K_r, pg.KMOD_RSHIFT))
        self.assertEqual(session.state, SOLVED)

    def test_history_round_trip_and_new_turn_discards_redo(self):
        pg = self.pygame
        session, independent = self.gui._GuiSession(), self.gui._GuiSession()
        states = [SOLVED]
        for key, move in ((pg.K_r, "R"), (pg.K_u, "U"), (pg.K_3, "F2")):
            session.handle_key(self.key(key))
            states.append(apply(states[-1], move))
            self.assertEqual(session.state, states[-1])
        for expected in reversed(states[:-1]):
            session.handle_key(self.key(pg.K_z, pg.KMOD_CTRL))
            self.assertEqual(session.state, expected)
        session.handle_key(self.key(pg.K_z, pg.KMOD_CTRL))
        self.assertEqual(session.state, SOLVED)
        for expected in states[1:]:
            session.handle_key(self.key(pg.K_y, pg.KMOD_CTRL))
            self.assertEqual(session.state, expected)
        session.handle_key(self.key(pg.K_z, pg.KMOD_CTRL))
        session.handle_key(self.key(pg.K_f))
        expected = apply(states[-2], "F")
        session.handle_key(self.key(pg.K_y, pg.KMOD_CTRL))
        self.assertEqual(session.state, expected)
        self.assertFalse(session.history.can_redo())
        self.assertEqual(independent.state, SOLVED)
        self.assertFalse(independent.history.can_undo())
        self.assertFalse(independent.history.can_redo())

    def test_reset_and_scramble_clear_undo_and_redo(self):
        from unittest.mock import patch
        pg = self.pygame
        scrambled = apply(apply(SOLVED, "F2"), "U")
        for reset_key, expected in ((pg.K_ESCAPE, SOLVED),
                                    (pg.K_SPACE, scrambled)):
            with self.subTest(key=reset_key):
                session = self.gui._GuiSession()
                session.handle_key(self.key(pg.K_r))
                session.handle_key(self.key(pg.K_f))
                session.handle_key(self.key(pg.K_z, pg.KMOD_CTRL))
                self.assertTrue(session.history.can_undo())
                self.assertTrue(session.history.can_redo())
                with patch.object(self.gui, "scramble",
                                  return_value=(scrambled, ["F2", "U"])):
                    session.handle_key(self.key(reset_key))
                self.assertEqual(session.state, expected)
                for shortcut in (pg.K_z, pg.K_y):
                    session.handle_key(self.key(shortcut, pg.KMOD_CTRL))
                    self.assertEqual(session.state, expected)
                self.assertFalse(session.history.can_undo())
                self.assertFalse(session.history.can_redo())

    def test_reserved_shortcuts_and_repeats_leave_cube_unchanged(self):
        from unittest.mock import patch
        pg = self.pygame
        session = self.gui._GuiSession()
        session.handle_key(self.key(pg.K_f))
        before = session.state
        events = (self.key(pg.K_r, pg.KMOD_CTRL),
                  self.key(pg.K_r, pg.KMOD_META), self.key(pg.K_r, repeat=True))
        with patch.object(self.gui, "_start_search") as search:
            for event in events:
                session.handle_key(event)
                self.assertEqual(session.state, before)
            search.assert_not_called()
        session.handle_key(self.key(pg.K_z, pg.KMOD_CTRL))
        self.assertEqual(session.state, SOLVED)
        self.assertFalse(session.history.can_undo())

    def test_solver_selection_uses_registry_and_recovers_missing_selection(self):
        from concurrent.futures import Future
        from unittest.mock import Mock, patch
        registry = {"Alternative": Mock(), "Greedy": Mock()}
        with patch.dict(SOLVERS, registry, clear=True):
            session = self.gui._GuiSession(state=apply(SOLVED, "R"))
            self.assertEqual(session.active_solver, "Alternative")
            for expected in ("Greedy", "Alternative"):
                session.perform_action("solver", now=0)
                self.assertEqual(session.active_solver, expected)
            session.active_solver = "Removed solver"
            with patch.object(self.gui, "_start_search", return_value=Future()) as start:
                session.perform_action("solve", now=0)
                start.assert_called_once_with("Alternative", session.state)
            self.assertEqual(session.active_solver, "Alternative")
            SOLVERS["IDA*"] = Mock()
            self.assertEqual(self.gui._GuiSession().active_solver, "IDA*")
        with patch.dict(SOLVERS, {}, clear=True):
            session = self.gui._GuiSession(state=apply(SOLVED, "R"))
            self.assertEqual(session.active_solver, "")
            with patch.object(self.gui, "_start_search") as start:
                session.perform_action("solve", now=0)
                session.perform_action("hint", now=0)
                start.assert_not_called()
            self.assertFalse(session.busy)

    def test_window_starts_medium_and_presets_fit_desktop(self):
        from types import SimpleNamespace
        self.assertEqual(self.gui.WINDOW_SIZE, (1120, 700))
        desktop = SimpleNamespace(current_w=1920, current_h=1080)
        self.assertEqual(self.gui._viewport_size(desktop), (1240, 780))
        presets = {"S": (1060, 680), "M": (1240, 780), "L": (1440, 900)}
        self.assertEqual(self.gui._WINDOW_PRESETS, presets)
        for preset in presets.values():
            self.assertEqual(self.gui._viewport_size(desktop, preset), preset)
            for w, h in ((800, 900), (1366, 768)):
                with self.subTest(preset=preset, desktop=(w, h)):
                    info = SimpleNamespace(current_w=w, current_h=h)
                    width, height = self.gui._viewport_size(info, preset)
                    self.assertLessEqual(width, w * 0.92)
                    self.assertLessEqual(height, h * 0.92)
                    if preset[0] <= w * 0.92 and preset[1] <= h * 0.92:
                        self.assertEqual((width, height), preset)
                    else:
                        self.assertAlmostEqual(max(width / w, height / h), 0.92, delta=0.002)
                    self.assertAlmostEqual(width / height, preset[0] / preset[1], delta=0.005)

    def test_canvas_is_centered_and_mouse_ignores_margins(self):
        for size, expected, margin in (
                ((1500, 700), (190, 0, 1120, 700), (189, 350)),
                ((560, 900), (0, 275, 560, 350), (280, 625)),
                ((2240, 1400), (0, 0, 2240, 1400), (2240, 700))):
            with self.subTest(size=size):
                rect = self.gui._canvas_rect(size)
                self.assertEqual(tuple(rect), expected)
                self.assertEqual(self.gui._map_display_point(rect.topleft, size), (0, 0))
                self.assertEqual(self.gui._map_display_point(rect.center, size), (560, 350))
                self.assertEqual(self.gui._map_display_point(margin, size), (-1, -1))

    def test_windows_dpi_awareness_tries_per_monitor_api(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        dpi_call = Mock()
        windll = SimpleNamespace(shcore=SimpleNamespace(
            SetProcessDpiAwareness=dpi_call))
        with patch.object(self.gui.ctypes, "windll", windll, create=True):
            self.gui._enable_windows_dpi_awareness()
        dpi_call.assert_called_once_with(1)

    def test_exit_button_and_q_key_set_clean_exit_request(self):
        pg = self.pygame
        session = self.gui._GuiSession()
        exit_rect = self.gui._button_rects()["exit"]
        self.assertEqual(self.gui._hit_test(exit_rect.center), "exit")
        session.handle_click(exit_rect.center, now=0)
        self.assertTrue(session.exit_requested)
        session = self.gui._GuiSession()
        session.handle_key(self.key(pg.K_q), now=0)
        self.assertTrue(session.exit_requested)

    def test_view_switch_works_from_v_and_header_button(self):
        pg = self.pygame
        session = self.gui._GuiSession(state=apply(SOLVED, "R"))
        original = session.state
        session.handle_key(self.key(pg.K_v), now=0)
        self.assertEqual(session.view_mode, "3D Isometric")
        view_rect = self.gui._button_rects()["view"]
        self.assertEqual(self.gui._hit_test(view_rect.center), "view")
        session.handle_click(view_rect.center, now=0)
        self.assertEqual(session.view_mode, "2D Net")
        self.assertEqual(session.state, original)

    def test_algorithm_selector_cycles_through_all_registered_solvers(self):
        session = self.gui._GuiSession()
        expected = ["IDA*", "BFS", "Bidirectional BFS", "Greedy"]
        self.assertEqual(self.gui._solver_names(), expected)
        selected = [session.active_solver]
        for _ in range(len(expected)):
            session.handle_click(self.gui._button_rects()["solver"].center, now=0)
            selected.append(session.active_solver)
        self.assertEqual(selected, expected + [expected[0]])

    def test_greedy_selection_runs_real_search_and_plays_back_solution(self):
        state = SOLVED
        for move in "U2 F2 R2 F U2".split():
            state = apply(state, move)
        session = self.gui._GuiSession(state=state)
        self.addCleanup(session.close)
        buttons = self.gui._button_rects()
        for _ in range(self.gui._solver_names().index("Greedy")):
            session.handle_click(buttons["solver"].center, now=0)
        session.handle_click(buttons["solve"].center, now=0)
        session._job.future.result(timeout=5)
        session.update(0)
        self.assertEqual(session.result.solver, "Greedy")
        self.assertEqual(len(session.solution_moves), 6)
        for step in range(1, len(session.solution_moves) + 1):
            session.update(step * self.gui._STEP_INTERVAL_MS)
        self.assertEqual(session.state, SOLVED)
        self.assertFalse(session.busy)
        self.assertEqual(session.player_move_count, 0)

    def test_dbl_anchor_stickers_are_marked_in_net_and_mini_references(self):
        pg = self.pygame
        net = pg.Surface(self.gui.WINDOW_SIZE)
        self.gui.draw_cube(net, SOLVED, self.gui._CUBE_ORIGIN, sticker_size=32)
        net_markers = ((323, 437), (553, 341), (227, 341))
        self.assertTrue(all(net.get_at(position)[:3] == self.gui._ANCHOR
                            for position in net_markers))
        mini = pg.Surface(self.gui.WINDOW_SIZE)
        facelets = get_facelets(SOLVED)
        for face, center_x in (("L", 262), ("B", 378), ("D", 494)):
            self.gui._draw_mini_reference(mini, facelets, face, center_x, 407)
        mini_markers = ((258, 438), (388, 438), (490, 438))
        self.assertTrue(all(mini.get_at(position)[:3] == self.gui._ANCHOR
                            for position in mini_markers))

    def test_fixed_dbl_anchor_badge_and_hint_render_in_both_views(self):
        from unittest.mock import patch
        pg = self.pygame
        session = self.gui._GuiSession()
        anchor = self.gui._button_rects()["anchor"]
        session.handle_click(anchor.center, now=0)
        self.assertTrue(session.anchor_hint_pinned)
        screen = pg.Surface(self.gui.WINDOW_SIZE)
        for view in ("2D Net", "3D Isometric"):
            with self.subTest(view=view):
                session.view_mode = view
                with patch.object(self.gui, "_text", wraps=self.gui._text) as draw_text:
                    self.gui._draw_scene(screen, session, (0, 0))
                labels = [call.args[1] for call in draw_text.call_args_list]
                self.assertIn("Anchor: DBL (Fixed)", labels)
                self.assertTrue(any(label.startswith("Fixed Anchor Cubie (DBL):")
                                    for label in labels))
                self.assertIn("Exit", labels)
                if view == "3D Isometric":
                    self.assertIn("U / Up", labels)
                    self.assertIn("F / Front", labels)
                    self.assertIn("R / Right", labels)
        session.handle_click(anchor.center, now=0)
        self.assertFalse(session.anchor_hint_pinned)
        session.view_mode = "2D Net"
        with patch.object(self.gui, "_text", wraps=self.gui._text) as draw_text:
            self.gui._draw_scene(screen, session, anchor.center)
        labels = [call.args[1] for call in draw_text.call_args_list]
        self.assertTrue(any(label.startswith("Fixed Anchor Cubie (DBL):")
                            for label in labels))

    def test_solved_cube_banner_and_scramble_guidance_are_rendered(self):
        from unittest.mock import patch
        session = self.gui._GuiSession()
        screen = self.pygame.Surface(self.gui.WINDOW_SIZE)
        with patch.object(self.gui, "_text", wraps=self.gui._text) as draw_text:
            self.gui._draw_scene(screen, session, (0, 0))
            self.gui._draw_controls(screen, session, (0, 0))
        labels = [call.args[1] for call in draw_text.call_args_list]
        self.assertIn(
            "Cube is solved — press Scramble (Space) first, then click Solve (Enter) for AI solution",
            labels)
        self.assertIn("Solve", labels)

    def test_hint_prefers_ida_and_applies_one_move_with_undo(self):
        from concurrent.futures import Future
        from unittest.mock import Mock, patch
        original = apply(apply(SOLVED, "R"), "U")
        pending = Future()
        registry = {"Greedy": Mock(), "IDA*": Mock()}
        with patch.dict(SOLVERS, registry, clear=True), \
                patch.object(self.gui, "_start_search", return_value=pending) as start:
            session = self.gui._GuiSession(state=original, active_solver="Greedy")
            session.handle_key(self.key(self.pygame.K_h))
            start.assert_called_once_with("IDA*", original)
            session.update(0)
            self.assertEqual(session.state, original)
            pending.set_result(self.gui._SearchResult("IDA*", ("U'", "R'"), 37, 2.5))
            session.update(10)
        expected = apply(original, "U'")
        self.assertEqual(session.state, expected)
        self.assertEqual(session.hint_move, "U'")
        self.assertEqual((session.result.nodes, session.result.elapsed_ms), (37, 2.5))
        self.assertFalse(session.playing)
        session.update(10000)
        self.assertEqual(session.state, expected)
        session.perform_action("undo", now=10000)
        self.assertEqual(session.state, original)

    def test_solve_click_queues_timed_playback_and_all_turns_can_be_undone(self):
        from concurrent.futures import Future
        from unittest.mock import patch
        original = apply(apply(SOLVED, "R"), "U")
        session = self.gui._GuiSession(state=original)
        rects = self.gui._button_rects()
        self.assertIsNone(self.gui._hit_test((0, 0)))
        session.handle_click((0, 0), now=0)
        session.handle_click(rects["undo"].center, now=0)
        self.assertEqual(session.state, original)
        pending = Future()
        with patch.object(self.gui, "_start_search", return_value=pending) as start:
            self.assertEqual(self.gui._hit_test(rects["solve"].center), "solve")
            session.handle_click(rects["solve"].center, now=0)
            session.handle_click(rects["solve"].center, now=1)
            session.handle_key(self.key(self.pygame.K_f))
            self.assertEqual(start.call_count, 1)
            self.assertEqual(session.state, original)
            pending.set_result(self.gui._SearchResult(session.active_solver,
                                                      ("U'", "R'"), 21, 1.25))
            session.update(100)
        self.assertTrue(session.playing)
        self.assertEqual(session.solution_index, 0)
        session.update(549)
        self.assertEqual(session.state, original)
        session.update(550)
        self.assertEqual(session.state, apply(original, "U'"))
        self.assertEqual(session.solution_index, 1)
        session.update(1000)
        self.assertEqual(session.state, SOLVED)
        self.assertFalse(session.playing)
        for expected in (apply(original, "U'"), original):
            session.perform_action("undo", now=1000)
            self.assertEqual(session.state, expected)
        for _ in range(2):
            session.perform_action("redo", now=1000)
        self.assertEqual(session.state, SOLVED)

    def _window_click(self, logical, size, button=1):
        """Map a logical button target to a physical pixel, rounding up."""
        from math import ceil
        rect = self.gui._canvas_rect(size)
        width, height = self.gui.WINDOW_SIZE
        point = (rect.x + ceil(logical[0] * rect.width / width),
                 rect.y + ceil(logical[1] * rect.height / height))
        return self.pygame.event.Event(self.pygame.MOUSEBUTTONDOWN, button=button, pos=point)

    def _run_window_events(self, session, events, desktop=(1920, 1080)):
        from types import SimpleNamespace
        from unittest.mock import patch
        pg = self.pygame
        info = SimpleNamespace(current_w=desktop[0], current_h=desktop[1])

        def make_window(size, flags):
            return pg.Surface(desktop if flags & pg.FULLSCREEN else size)

        with patch.object(self.gui, "_enable_windows_dpi_awareness"), \
                patch.object(pg, "init"), patch.object(pg, "quit"), \
                patch.object(pg.display, "set_mode", side_effect=make_window) as set_mode, \
                patch.object(pg.display, "Info", return_value=info), \
                patch.object(pg.display, "set_caption"), \
                patch.object(pg.time, "Clock"), \
                patch.object(pg.event, "get", return_value=events + [pg.event.Event(pg.QUIT)]), \
                patch.object(self.gui, "_GuiSession", return_value=session):
            self.gui.main()
        return [call.args for call in set_mode.call_args_list]

    def test_event_loop_routes_only_left_mouse_clicks(self):
        from unittest.mock import Mock
        position = self.gui._button_rects()["hint"].center
        session = Mock()
        self._run_window_events(session, [self._window_click(position, (1240, 780), button=3),
                                          self._window_click(position, (1240, 780))])
        session.handle_click.assert_called_once_with(position)
        session.close.assert_called_once_with()

    def test_event_loop_stops_on_exit_button_before_processing_later_events(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        pg = self.pygame
        session = self.gui._GuiSession()
        display_info = SimpleNamespace(current_w=800, current_h=500)
        viewport = self.gui._viewport_size(display_info)
        logical_exit = self.gui._button_rects()["exit"].center
        events = [self._window_click(logical_exit, viewport), self.key(pg.K_f)]
        with patch.object(session, "close", wraps=session.close) as close:
            self._run_window_events(session, events, desktop=(800, 500))
        self.assertTrue(session.exit_requested)
        self.assertEqual(session.state, SOLVED)
        close.assert_called_once_with()

    def test_videoresize_remaps_clicks_and_f11_restores_dragged_size(self):
        pg = self.pygame
        session = self.gui._GuiSession()
        dragged = (1500, 700)
        view = self.gui._button_rects()["view"].center
        events = [self.key(pg.K_r),
                  pg.event.Event(pg.VIDEORESIZE, size=dragged, w=1500, h=700),
                  self._window_click(view, dragged),
                  self.key(pg.K_F11), self.key(pg.K_F11, repeat=True),
                  self.key(pg.K_F11)]
        modes = self._run_window_events(session, events)
        self.assertEqual(modes, [((1240, 780), pg.RESIZABLE),
                                 ((0, 0), pg.FULLSCREEN),
                                 (dragged, pg.RESIZABLE)])
        self.assertEqual(session.view_mode, "3D Isometric")
        self.assertEqual(session.state, apply(SOLVED, "R"))
        self.assertEqual(session.history.done, ["R"])

    def test_size_pill_switches_directly_to_each_preset_and_leaves_fullscreen(self):
        pg = self.pygame
        session = self.gui._GuiSession()
        buttons = self.gui._size_rects()
        self.assertEqual(set(buttons), {"S", "M", "L"})
        events = [self.key(pg.K_F11),
                  self._window_click(buttons["S"].center, (1920, 1080)),
                  self._window_click(buttons["L"].center, (1060, 680)),
                  self._window_click(buttons["M"].center, (1440, 900))]
        modes = self._run_window_events(session, events)
        self.assertEqual(modes, [((1240, 780), pg.RESIZABLE),
                                 ((0, 0), pg.FULLSCREEN),
                                 ((1060, 680), pg.RESIZABLE),
                                 ((1440, 900), pg.RESIZABLE),
                                 ((1240, 780), pg.RESIZABLE)])

    def test_fullscreen_button_restores_size_if_driver_lingers_at_desktop_size(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        pg = self.pygame
        info = SimpleNamespace(current_w=1920, current_h=1080)
        medium = pg.Surface((1240, 780))
        desktop = pg.Surface((1920, 1080))
        session = self.gui._GuiSession()
        with patch.object(pg.display, "Info", return_value=info), \
                patch.object(pg.display, "set_mode", side_effect=[medium, desktop,
                                                                  desktop, medium]):
            window = self.gui._Window()
            for expected in (True, False):
                click = self._window_click(self.gui._FULLSCREEN_BUTTON.center, window.size)
                window.handle_click(click.pos, session)
                self.assertEqual(window.fullscreen, expected)
        self.assertEqual(window.surface.get_size(), (1240, 780))

    def test_resized_surface_centers_scaled_scene_and_clears_old_margins(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        pg = self.pygame
        info = SimpleNamespace(current_w=1920, current_h=1080)
        surface = pg.Surface((900, 350))
        canvas = pg.Surface(self.gui.WINDOW_SIZE)
        canvas.fill((255, 0, 0))
        with patch.object(pg.display, "Info", return_value=info), \
                patch.object(pg.display, "set_mode", return_value=surface), \
                patch.object(pg.display, "flip"), \
                patch.object(pg.mouse, "get_pos", return_value=(450, 175)), \
                patch.object(self.gui, "_draw_scene") as draw:
            window = self.gui._Window()
            window.draw(canvas, self.gui._GuiSession())
        self.assertEqual(draw.call_args.args[2], (560, 350))
        for x in (0, 169, 730, 899):
            self.assertEqual(surface.get_at((x, 175))[:3], self.gui.BACKGROUND)
        for x in (170, 450, 729):
            self.assertEqual(surface.get_at((x, 175))[:3], (255, 0, 0))

    def test_pause_speed_and_stop_preserve_applied_playback_history(self):
        from concurrent.futures import Future
        from unittest.mock import patch
        original = apply(apply(apply(SOLVED, "R"), "U"), "F")
        session = self.gui._GuiSession(state=original)
        pending = Future()
        with patch.object(self.gui, "_start_search", return_value=pending):
            session.perform_action("solve", now=0)
        pending.set_result(self.gui._SearchResult(session.active_solver,
                                                  ("F'", "U'", "R'"), 3, 1.0))
        session.update(0)
        session.perform_action("pause", now=100)
        session.update(10000)
        self.assertEqual(session.state, original)
        session.perform_action("pause", now=10000)
        session.update(10450)
        after_first = apply(original, "F'")
        self.assertEqual(session.state, after_first)
        session.perform_action("speed", now=10450)
        session.update(10674)
        self.assertEqual(session.state, after_first)
        session.update(10675)
        self.assertEqual(session.state, apply(after_first, "U'"))
        session.perform_action("stop", now=10675)
        session.update(20000)
        self.assertEqual(session.state, apply(after_first, "U'"))
        self.assertFalse(session.busy)
        session.perform_action("undo", now=20000)
        self.assertEqual(session.state, after_first)

    def test_reset_and_stop_ignore_completed_search_results(self):
        from concurrent.futures import Future
        from unittest.mock import patch
        original = apply(SOLVED, "R")
        for action in ("reset", "stop"):
            with self.subTest(action=action):
                session = self.gui._GuiSession(state=original)
                pending = Future()
                with patch.object(self.gui, "_start_search", return_value=pending):
                    session.perform_action("solve", now=0)
                session.perform_action(action, now=1)
                session.handle_key(self.key(self.pygame.K_f))
                expected = apply(SOLVED if action == "reset" else original, "F")
                pending.set_result(self.gui._SearchResult(session.active_solver,
                                                          ("R'",), 1, 1.0))
                session.update(10000)
                self.assertEqual(session.state, expected)
                self.assertFalse(session.busy)
                self.assertIsNone(session.result)
                self.assertEqual(session.solution_moves, ())

    def test_worker_runs_without_blocking_controls_and_rejects_invalid_solutions(self):
        from threading import Event
        from unittest.mock import patch
        original = apply(SOLVED, "R")
        entered, release = Event(), Event()

        def gated_solver(state):
            entered.set()
            if not release.wait(3):
                raise TimeoutError("Test worker was not released")
            return ["R'"], 17

        with patch.dict(SOLVERS, {"Gated": gated_solver}, clear=True):
            session = self.gui._GuiSession(state=original)
            try:
                session.perform_action("solve", now=0)
                self.assertTrue(entered.wait(3))
                future = session._job.future
                self.assertFalse(future.done())
                session.perform_action("speed", now=1)
                session.perform_action("reset", now=2)
                self.assertEqual(session.state, SOLVED)
                self.assertFalse(future.done())
            finally:
                release.set()
            result = future.result(timeout=3)
            self.assertEqual((result.moves, result.nodes), (("R'",), 17))
            self.assertGreaterEqual(result.elapsed_ms, 0)
            session.update(10)
            self.assertIsNone(session.result)
        invalid = (([], 1), (["U"], 1), (["invalid"], 1), (["R'"], True),
                   RuntimeError("Solver failed"))
        for returned in invalid:
            def broken_solver(state):
                if isinstance(returned, Exception):
                    raise returned
                return returned

            with self.subTest(returned=returned), \
                    patch.dict(SOLVERS, {"Invalid": broken_solver}, clear=True):
                session = self.gui._GuiSession(state=original)
                session.perform_action("solve", now=0)
                expected_error = RuntimeError if isinstance(returned, RuntimeError) else ValueError
                with self.assertRaises(expected_error):
                    session._job.future.result(timeout=3)
                session.update(1)
                self.assertEqual(session.state, original)
                self.assertTrue(session.error)
                self.assertFalse(session.busy)
                self.assertFalse(session.history.can_undo())


class TestGuiPlaySession(unittest.TestCase):
    """Verify ranked play using deterministic ticks and isolated score files."""

    @classmethod
    def setUpClass(cls):
        try:
            import pygame
        except ModuleNotFoundError:
            raise unittest.SkipTest("Pygame is optional for core cube tests")
        from src.gui import main
        cls.pygame = pygame
        cls.gui = main

    def setUp(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        temporary = TemporaryDirectory(prefix="cube-gui-tests-")
        self.addCleanup(temporary.cleanup)
        self.score_path = Path(temporary.name) / "leaderboard.txt"

    def session(self, **kwargs):
        session = self.gui._GuiSession(
            leaderboard=self.gui._LeaderboardStore(self.score_path), **kwargs
        )
        self.addCleanup(session.close)
        return session

    def key(self, key, modifiers=0):
        return self.pygame.event.Event(
            self.pygame.KEYDOWN, key=key, mod=modifiers, repeat=False
        )

    def scramble_round(self, session, now, moves=("R",)):
        from unittest.mock import patch
        state = SOLVED
        for move in moves:
            state = apply(state, move)
        with patch.object(self.gui, "scramble", return_value=(state, list(moves))):
            session.perform_action("scramble", now)
        return state

    def test_play_timer_pauses_resumes_resets_and_formats_tenths(self):
        timer = self.gui._PlayTimer()
        self.assertEqual(timer.elapsed_ms(1000), 0)
        timer.start(1000)
        timer.start(1300)
        self.assertEqual(timer.elapsed_ms(1600), 600)
        timer.pause(1600)
        self.assertEqual(timer.elapsed_ms(10000), 600)
        timer.start(20000)
        self.assertEqual(timer.elapsed_ms(20700), 1300)
        timer.pause(20700)
        timer.reset()
        self.assertEqual(timer.elapsed_ms(50000), 0)
        self.assertIsNone(timer.started_at)
        for value, expected in ((-10, "00:00.0"), (99, "00:00.0"),
                                (100, "00:00.1"), (61199, "01:01.1")):
            with self.subTest(milliseconds=value):
                self.assertEqual(self.gui._format_play_time(value), expected)

    def test_only_scrambled_manual_round_scores_once_after_first_player_action(self):
        pg, session = self.pygame, self.session()
        session.handle_key(self.key(pg.K_r), 100)
        session.handle_key(self.key(pg.K_r, pg.KMOD_SHIFT), 500)
        self.assertEqual(session.leaderboard.top(), [])
        self.assertFalse(session.round_started)
        self.scramble_round(session, 1000)
        self.assertEqual(session.player_move_count, 0)
        self.assertEqual(session.timer.elapsed_ms(10000), 0)
        session.handle_key(self.key(pg.K_f), 10000)
        session.handle_key(self.key(pg.K_f, pg.KMOD_SHIFT), 11500)
        session.handle_key(self.key(pg.K_r, pg.KMOD_SHIFT), 13000)
        self.assertEqual(session.state, SOLVED)
        self.assertEqual(session.player_move_count, 3)
        self.assertTrue(session.round_finished)
        self.assertEqual(session.timer.elapsed_ms(50000), 3000)
        self.assertEqual(session.leaderboard.top(), [("Player", 3.0)])
        session.perform_action("undo", 14000)
        self.assertEqual(session.player_move_count, 2)
        session.perform_action("redo", 15000)
        self.assertEqual(session.player_move_count, 3)
        self.assertEqual(session.leaderboard.top(), [("Player", 3.0)])
        session.perform_action("reset", 16000)
        self.assertFalse(session.round_started)
        self.assertFalse(session.round_finished)
        self.assertEqual(session.player_move_count, 0)
        self.assertEqual(session.timer.elapsed_ms(20000), 0)

    def test_shared_leaderboard_can_be_used_by_the_gui_session(self):
        pg = self.pygame
        session = self.gui._GuiSession(leaderboard=Leaderboard(self.score_path))
        self.addCleanup(session.close)
        self.scramble_round(session, 0, ("R", "U"))
        session.handle_key(self.key(pg.K_u, pg.KMOD_SHIFT), 1000)
        session.handle_key(self.key(pg.K_r, pg.KMOD_SHIFT), 2250)
        self.assertEqual(session.leaderboard_rows, [("Player", 1.25)])
        self.assertFalse(session.leaderboard_notice)
        adapter = self.gui._LeaderboardStore(self.score_path)
        self.assertEqual(adapter.top(), session.leaderboard_rows)
        self.assertTrue(adapter.add_score("Second", 2.5))
        session.refresh_leaderboard()
        self.assertEqual(session.leaderboard_rows, [("Player", 1.25), ("Second", 2.5)])

    def test_ai_playback_pauses_timer_and_history_preserves_player_provenance(self):
        from concurrent.futures import Future
        from unittest.mock import patch
        pg, session = self.pygame, self.session()
        self.scramble_round(session, 0)
        session.handle_key(self.key(pg.K_u), 1000)
        pending = Future()
        with patch.object(self.gui, "_start_search", return_value=pending):
            session.perform_action("solve", 2000)
        self.assertTrue(session.assisted)
        self.assertEqual(session.timer.elapsed_ms(9000), 1000)
        pending.set_result(self.gui._SearchResult("IDA*", ("U'", "R'"), 8, 2.0))
        session.update(10000)
        session.perform_action("pause", 10050)
        session.update(50000)
        self.assertEqual(session.state, apply(apply(SOLVED, "R"), "U"))
        self.assertEqual(session.timer.elapsed_ms(50000), 1000)
        session.perform_action("pause", 50000)
        session.update(50450)
        session.update(50900)
        self.assertEqual(session.state, SOLVED)
        self.assertEqual(session.player_move_count, 1)
        self.assertEqual(session.timer.elapsed_ms(50900), 1000)
        self.assertEqual(session.leaderboard.top(), [])
        for expected in (1, 1, 0):
            session.perform_action("undo", 51000)
            self.assertEqual(session.player_move_count, expected)
        for expected in (1, 1, 1):
            session.perform_action("redo", 52000)
            self.assertEqual(session.player_move_count, expected)
        self.assertEqual(session.state, SOLVED)
        self.assertEqual(session.leaderboard.top(), [])

    def test_discarded_ai_request_stays_unranked_and_timer_resumes_on_human_turn(self):
        from concurrent.futures import Future
        from unittest.mock import patch
        pg, session = self.pygame, self.session()
        self.scramble_round(session, 0)
        session.handle_key(self.key(pg.K_u), 1000)
        pending = Future()
        with patch.object(self.gui, "_start_search", return_value=pending):
            session.perform_action("hint", 2000)
        session.perform_action("stop", 3000)
        self.assertTrue(session.assisted)
        self.assertEqual(session.timer.elapsed_ms(4000), 1000)
        session.handle_key(self.key(pg.K_u, pg.KMOD_SHIFT), 5000)
        pending.set_result(self.gui._SearchResult("IDA*", ("U'", "R'"), 8, 2.0))
        session.update(6000)
        self.assertEqual(session.state, apply(SOLVED, "R"))
        self.assertIsNone(session.result)
        session.handle_key(self.key(pg.K_r, pg.KMOD_SHIFT), 7000)
        self.assertEqual(session.state, SOLVED)
        self.assertTrue(session.round_finished)
        self.assertEqual(session.timer.elapsed_ms(20000), 3000)
        self.assertEqual(session.leaderboard.top(), [])

    def test_time_attack_blocks_ai_and_ranks_from_scramble_until_win(self):
        from unittest.mock import patch
        pg, session = self.pygame, self.session()
        session.handle_key(self.key(pg.K_t), 100)
        self.assertTrue(session.time_attack)
        self.assertEqual(session.attack_status, "ready")
        session.handle_key(self.key(pg.K_r), 200)
        self.assertEqual(session.state, SOLVED)
        with patch.object(self.gui, "_start_search") as start:
            for action in ("solve", "hint"):
                self.assertFalse(session.action_enabled(action))
                session.perform_action(action, 500)
            self.scramble_round(session, 1000)
            self.assertEqual(session.attack_remaining_ms(1000), 60000)
            self.assertEqual(session.attack_status, "running")
            for action in ("solve", "hint"):
                session.perform_action(action, 2000)
            start.assert_not_called()
        session.handle_key(self.key(pg.K_u), 5000)
        session.handle_key(self.key(pg.K_u, pg.KMOD_SHIFT), 6000)
        session.handle_key(self.key(pg.K_r, pg.KMOD_SHIFT), 11000)
        self.assertEqual(session.attack_status, "won")
        self.assertEqual(session.attack_remaining_ms(90000), 50000)
        self.assertEqual(session.timer.elapsed_ms(90000), 6000)
        self.assertEqual(session.leaderboard.top(), [("Player", 10.0)])
        for action in ("undo", "redo"):
            self.assertFalse(session.action_enabled(action))
            session.perform_action(action, 12000)
        session.handle_key(self.key(pg.K_f), 12000)
        self.assertEqual(session.state, SOLVED)

    def test_time_attack_checks_deadline_before_key_click_and_update(self):
        pg = self.pygame
        for elapsed, action in ((59999, "key"), (60000, "key"),
                                (60000, "click"), (60000, "update")):
            with self.subTest(elapsed=elapsed, action=action):
                session = self.session(time_attack=True)
                original = self.scramble_round(session, 1000)
                now = 1000 + elapsed
                if action == "key":
                    session.handle_key(self.key(pg.K_r, pg.KMOD_SHIFT), now)
                elif action == "click":
                    session.handle_click(self.gui._button_rects()["undo"].center, now)
                else:
                    session.update(now)
                if elapsed < 60000:
                    self.assertEqual(session.attack_status, "won")
                    self.assertEqual(session.state, SOLVED)
                    self.assertEqual(session.leaderboard.top(), [("Player", 59.999)])
                    self.score_path.unlink()
                else:
                    self.assertEqual(session.attack_status, "timeout")
                    self.assertEqual(session.state, original)
                    self.assertEqual(session.attack_remaining_ms(now), 0)
                    self.assertTrue(session.round_finished)
                    self.assertEqual(session.leaderboard.top(), [])
                    session.handle_key(self.key(pg.K_r, pg.KMOD_SHIFT), now + 1)
                    self.assertEqual(session.state, original)

    def test_time_attack_new_scramble_reset_and_mode_start_fresh_rounds(self):
        pg, session = self.pygame, self.session(time_attack=True)
        self.scramble_round(session, 1000)
        session.handle_key(self.key(pg.K_u), 1500)
        self.assertEqual(session.player_move_count, 1)
        self.scramble_round(session, 4000)
        self.assertEqual(session.attack_started_at, 4000)
        self.assertEqual(session.attack_remaining_ms(4000), 60000)
        self.assertEqual(session.player_move_count, 0)
        self.assertEqual(session.timer.elapsed_ms(8000), 0)
        session.update(64000)
        self.assertEqual(session.attack_status, "timeout")
        self.scramble_round(session, 70000)
        self.assertEqual(session.attack_status, "running")
        self.assertFalse(session.round_finished)
        session.perform_action("reset", 71000)
        self.assertTrue(session.time_attack)
        self.assertEqual(session.attack_status, "ready")
        self.assertEqual(session.state, SOLVED)
        self.assertIsNone(session.attack_started_at)
        session.perform_action("mode", 72000)
        self.assertFalse(session.time_attack)
        self.assertFalse(session.round_started)
        self.assertFalse(session.assisted)
        self.assertEqual(session.leaderboard.top(), [])

    def test_leaderboard_filters_bad_records_and_sorts_top_five(self):
        self.score_path.write_text(
            '\ufeffname,seconds\nFast\t0\n"Ada, One",2.5\nHana;1.2\n'
            'Bob 3.5\nElly,5\nFarah,6\nSlow,9\nbroken\n'
            'Missing,\n,2\nBad,nan\nBad,inf\nBad,-inf\nBad,-1\n',
            encoding="utf-8",
        )
        store = self.gui._LeaderboardStore(self.score_path)
        self.assertEqual(store.top(), [("Fast", 0.0), ("Hana", 1.2),
                                       ("Ada, One", 2.5), ("Bob", 3.5), ("Elly", 5.0)])
        before = self.score_path.read_bytes()
        for seconds in (True, "1", -1, float("nan"), float("inf")):
            with self.subTest(seconds=seconds):
                self.assertFalse(store.add_score("Invalid", seconds))
        self.assertEqual(self.score_path.read_bytes(), before)
        self.assertTrue(store.add_score("  New   Player  ", 1.5))
        self.assertEqual(store.top(), [("Fast", 0.0), ("Hana", 1.2),
                                       ("New Player", 1.5), ("Ada, One", 2.5), ("Bob", 3.5)])
        self.assertIn('"Ada, One",2.500', self.score_path.read_text(encoding="utf-8"))

    def test_leaderboard_read_errors_and_atomic_failure_preserve_records(self):
        from pathlib import Path
        from unittest.mock import patch
        store = self.gui._LeaderboardStore(self.score_path)
        self.assertEqual(store.top(), [])
        self.assertIsNone(store.error)
        self.score_path.write_text("Existing,5.000\n", encoding="utf-8")
        before = self.score_path.read_bytes()
        with patch.object(self.gui.os, "replace", side_effect=PermissionError("locked")):
            self.assertFalse(store.add_score("New", 1.0))
        self.assertEqual(self.score_path.read_bytes(), before)
        self.assertEqual(list(self.score_path.parent.glob(".leaderboard-*.tmp")), [])
        self.assertIsNotNone(store.error)
        with patch.object(Path, "read_text", side_effect=PermissionError("denied")):
            self.assertEqual(store.top(), [])
            self.assertIsNotNone(store.error)
            self.assertFalse(store.add_score("New", 1.0))
        self.assertEqual(self.score_path.read_bytes(), before)
        directory_store = self.gui._LeaderboardStore(self.score_path.parent)
        self.assertEqual(directory_store.top(), [])
        self.assertIsNotNone(directory_store.error)
        self.assertFalse(directory_store.add_score("New", 1.0))
        self.score_path.write_bytes(b"\xff\xfeinvalid utf8")
        self.assertEqual(store.top(), [])
        self.assertIsNotNone(store.error)
        self.assertFalse(store.add_score("New", 1.0))
        self.assertEqual(self.score_path.read_bytes(), b"\xff\xfeinvalid utf8")

    def test_leaderboard_renderer_shows_empty_state_then_loaded_records(self):
        from unittest.mock import Mock, patch
        session, screen = self.session(), Mock()
        with patch.object(self.gui, "_card"), \
                patch.object(self.gui, "_fit_text", side_effect=lambda text, *args: text), \
                patch.object(self.gui, "_text") as draw_text:
            self.gui._draw_leaderboard(screen, session)
            labels = [call.args[1] for call in draw_text.call_args_list]
            self.assertTrue(any(label.startswith("No records yet") for label in labels))
            self.score_path.write_text("Second,12.3\nFirst,2.5\n", encoding="utf-8")
            session.refresh_leaderboard()
            draw_text.reset_mock()
            self.gui._draw_leaderboard(screen, session)
            labels = [call.args[1] for call in draw_text.call_args_list]
            self.assertIn("01", labels)
            self.assertIn("02", labels)
            self.assertLess(labels.index("First"), labels.index("Second"))
            self.assertIn("00:02.5", labels)
            self.assertIn("00:12.3", labels)
            self.assertFalse(any(label.startswith("No records yet") for label in labels))


class TestLeaderboard(unittest.TestCase):
    def setUp(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        folder = TemporaryDirectory(prefix="cube-feature-tests-")
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "data" / "leaderboard.txt"
        self.board = Leaderboard(self.path)

    def test_missing_and_empty_file_and_persistent_clear(self):
        self.assertEqual(self.board.top(), [])
        self.assertIsNone(self.board.error)
        self.assertFalse(self.path.exists())
        self.assertTrue(self.board.add_entry("  ", 0))
        self.assertEqual(Leaderboard(str(self.path)).get_top(), [("Player", 0.0)])
        self.assertTrue(self.board.clear())
        self.assertEqual(self.path.read_bytes(), b"")
        self.assertEqual(Leaderboard(self.path).top(), [])
        self.assertTrue(self.board.add_score("New", 5))
        self.assertEqual(self.board.top(), [("New", 5.0)])

    def test_fastest_five_persist_in_stable_order_across_instances(self):
        import csv
        for name, time in [("Slow", 50), ("A", 5), ("B", 2), ("C", 2),
                           ("D", 10), ("E", 3), ("A", 1.125), ("Last", 70)]:
            self.assertTrue(self.board.add_entry(name, time))
        expected = [("A", 1.125), ("B", 2.0), ("C", 2.0), ("E", 3.0), ("A", 5.0)]
        reloaded = Leaderboard(self.path)
        self.assertEqual(reloaded.top(), expected)
        self.assertEqual(reloaded.get_top(2), expected[:2])
        self.assertEqual(reloaded.get_top(0), [])
        self.assertEqual(reloaded.get_top(100), expected)
        with self.path.open(encoding="utf-8", newline="") as records:
            self.assertEqual([(name, float(value)) for name, value in csv.reader(records)],
                             expected)

    def test_corrupt_lines_do_not_discard_valid_csv_and_legacy_scores(self):
        self.path.parent.mkdir()
        self.path.write_text(
            '\ufeffname,seconds\nempty,\n,0\nbad,1,2\nNaN,nan\ninf,inf\nbad,-12\n'
            'broken\n"unclosed,5\nA;1.5\nB\t3\nFirst Last 2\n"Ali, A.",0.75\n',
            encoding="utf-8")
        good = [("Ali, A.", 0.75), ("A", 1.5), ("First Last", 2.0), ("B", 3.0)]
        self.assertEqual(self.board.get_top(), good)
        self.assertTrue(self.board.add_score("  أحمد،  علي\nJunior ", 4.25))
        self.assertEqual(Leaderboard(self.path).top(), good + [("أحمد، علي Junior", 4.25)])

    def test_unreadable_data_and_invalid_scores_leave_original_bytes_untouched(self):
        self.assertTrue(self.board.add_score("Valid", 4.5))
        before = self.path.read_bytes()
        for bad in (True, -1, float("nan"), float("inf"), "4", None, 10 ** 400):
            with self.subTest(value=bad):
                self.assertFalse(self.board.add_entry("Invalid", bad))
                self.assertEqual(self.path.read_bytes(), before)
        self.path.write_bytes(b"\xff\xfe")
        self.assertEqual(self.board.top(), [])
        self.assertIsNotNone(self.board.error)
        self.assertFalse(self.board.add_score("New", 1))
        self.assertEqual(self.path.read_bytes(), b"\xff\xfe")

    def test_failed_replace_preserves_previous_file_and_removes_temporary_csv(self):
        from unittest.mock import patch
        self.assertTrue(self.board.add_score("Existing", 4.5))
        with patch("src.game.features.os.replace", side_effect=PermissionError("locked")):
            self.assertFalse(self.board.add_score("New", 1))
            self.assertIsNotNone(self.board.error)
            self.assertFalse(self.board.clear())
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.assertEqual(self.board.top(), [("Existing", 4.5)])
        self.assertIsNone(self.board.error)


if __name__ == "__main__":
    unittest.main()
