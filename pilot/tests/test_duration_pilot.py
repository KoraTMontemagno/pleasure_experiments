import random
import unittest
from collections import Counter

from pleasure_experiments.pilot.code.duration_pilot.duration_pilot import (
    MAX_SAME_LEVEL_RUN,
    _longest_run,
    habituation_conditions,
    interleaved_condition_order,
    make_conditions,
)

INTENSITIES = (0.3, 0.6, 0.9)
DURATIONS = (0.5, 1.5, 2.5)


class DurationPilotOrderTests(unittest.TestCase):
    def setUp(self):
        self.conditions = make_conditions(INTENSITIES, DURATIONS)

    def test_nine_conditions(self):
        self.assertEqual(len(self.conditions), 9)
        self.assertEqual(len(set(self.conditions)), 9)

    def test_main_order_is_balanced_and_interleaved(self):
        for seed in range(200):
            order = interleaved_condition_order(
                self.conditions, 10, random.Random(seed))
            self.assertEqual(len(order), 90)
            sequence = [condition for _, condition in order]
            self.assertEqual(set(Counter(sequence).values()), {10})
            # every block holds each condition once
            for block in range(1, 11):
                in_block = [c for b, c in order if b == block]
                self.assertEqual(sorted(in_block), sorted(self.conditions))
            self.assertFalse(any(a == b for a, b in zip(sequence, sequence[1:])))
            self.assertLessEqual(
                _longest_run([i for i, _ in sequence]), MAX_SAME_LEVEL_RUN)
            self.assertLessEqual(
                _longest_run([d for _, d in sequence]), MAX_SAME_LEVEL_RUN)

    def test_order_is_reproducible_from_seed(self):
        first = interleaved_condition_order(self.conditions, 10, random.Random(7))
        second = interleaved_condition_order(self.conditions, 10, random.Random(7))
        self.assertEqual(first, second)

    def test_habituation_covers_every_level(self):
        for seed in range(200):
            chosen = habituation_conditions(self.conditions, 5, random.Random(seed))
            self.assertEqual(len(chosen), 5)
            self.assertEqual(len(set(chosen)), 5)
            self.assertEqual({i for i, _ in chosen}, set(INTENSITIES))
            self.assertEqual({d for _, d in chosen}, set(DURATIONS))

    def test_invalid_settings(self):
        with self.assertRaises(ValueError):
            make_conditions((0.3, 1.2), DURATIONS)
        with self.assertRaises(ValueError):
            make_conditions(INTENSITIES, (0.5, 0))
        with self.assertRaises(ValueError):
            interleaved_condition_order(self.conditions, 0, random.Random(0))


if __name__ == "__main__":
    unittest.main()
