"""Validation in manual mode: the experimenter decides before and after every
block (run / repeat, change intensities, use the suggestion, continue, stop)."""
import contextlib
import io
import os
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot  # noqa: E402,F401 (load before patch.dict(sys.modules))

from pleasure_experiments.pilot.code.common import experiment_progress as progress
from pleasure_experiments.pilot.code.final_experiment.pleasure_pipeline import (
    adjust_validation_levels,
    run_final_intensity_validation,
)


class FakeText:
    text = ""


DISPLAY = (types.SimpleNamespace(name="win"), object(), FakeText(), object(),
           object(), FakeText(), object(), FakeText(), FakeText(), FakeText())


class ManualValidationTests(unittest.TestCase):
    def run_validation(self, choices, responses, inputs=(), levels=(0.3, 0.5, 0.7),
                       safe_ceiling=0.75):
        """choices: experimenter decisions, either a key or a callable(options)
        returning a key. responses: participant answers, in trial order."""
        menus, presented, waits = [], [], []
        choices, responses = list(choices), iter(responses)

        def choose(title, message, options):
            menus.append({"title": title, "message": message, "options": options})
            choice = choices.pop(0)
            return choice(options) if callable(choice) else choice

        psychopy_module = types.ModuleType(
            "pleasure_experiments.pilot.code.common.psychopy_fun")
        psychopy_module.ask_experimenter_choice = choose
        psychopy_module.show_wait_screen = lambda win, language: waits.append(win)
        psychopy_module.show_break_review = lambda *a, **k: self.fail(
            "manual validation must not show the old review")
        stimulation_module = types.ModuleType(
            "pleasure_experiments.pilot.code.common.stimulation_utils")

        def fake_run_trial(**kwargs):
            presented.append(kwargs["vibr"])
            return {"response": next(responses)}

        stimulation_module.show_ready_screen = lambda *a, **k: None
        stimulation_module.run_trial = fake_run_trial
        with tempfile.TemporaryDirectory() as temp_dir:
            original_dir = os.getcwd()
            try:
                os.chdir(temp_dir)
                with patch.dict(sys.modules, {
                    "pleasure_experiments.pilot.code.common.psychopy_fun": psychopy_module,
                    "pleasure_experiments.pilot.code.common.stimulation_utils": stimulation_module,
                }), patch("builtins.input", side_effect=list(inputs)), \
                        contextlib.redirect_stdout(io.StringIO()) as log:
                    result = run_final_intensity_validation(
                        subject="manual", display=DISPLAY, minimum_allowed=0.1,
                        initial_minimum=levels[0], initial_threshold=levels[1],
                        initial_maximum=levels[2], adjustment_step=0.1,
                        stim_duration=1, jitter_wait=0, jitter_response=0,
                        simulate_device=True, automatic_mode=False,
                        maximum_allowed=1.0, safe_ceiling=safe_ceiling)
            finally:
                os.chdir(original_dir)
        self.assertEqual(choices, [], "not every scripted decision was asked")
        return result, menus, presented, waits, log.getvalue()

    def test_pain_gives_a_suggestion_the_experimenter_can_use(self):
        def respond(**kwargs):
            return 1000 if kwargs["vibr"] == 0.7 else 1

        expected = adjust_validation_levels((0.3, 0.5, 0.7), {"minimum": 0,
                                            "threshold": 0, "maximum": 2},
                                            0.1, 0.1)
        menus, presented = [], []
        choices = ["1", "3", "1", "4"]

        def choose(title, message, options):
            menus.append((message, options))
            return choices.pop(0)

        psychopy_module = types.ModuleType(
            "pleasure_experiments.pilot.code.common.psychopy_fun")
        psychopy_module.ask_experimenter_choice = choose
        psychopy_module.show_wait_screen = lambda *a: None
        stimulation_module = types.ModuleType(
            "pleasure_experiments.pilot.code.common.stimulation_utils")

        def fake_run_trial(**kwargs):
            presented.append(kwargs["vibr"])
            return {"response": respond(**kwargs)}

        stimulation_module.show_ready_screen = lambda *a, **k: None
        stimulation_module.run_trial = fake_run_trial
        with tempfile.TemporaryDirectory() as temp_dir:
            original_dir = os.getcwd()
            try:
                os.chdir(temp_dir)
                with patch.dict(sys.modules, {
                    "pleasure_experiments.pilot.code.common.psychopy_fun": psychopy_module,
                    "pleasure_experiments.pilot.code.common.stimulation_utils": stimulation_module,
                }), contextlib.redirect_stdout(io.StringIO()):
                    result = run_final_intensity_validation(
                        subject="manual", display=DISPLAY, minimum_allowed=0.1,
                        initial_minimum=0.3, initial_threshold=0.5,
                        initial_maximum=0.7, adjustment_step=0.1,
                        stim_duration=1, jitter_wait=0, jitter_response=0,
                        simulate_device=True, automatic_mode=False,
                        maximum_allowed=1.0, safe_ceiling=0.75)
            finally:
                os.chdir(original_dir)

        self.assertEqual(choices, [])
        self.assertIsNotNone(expected)
        # first menu: before any block
        first_message, first_options = menus[0]
        self.assertIn("No validation block run yet.", first_message)
        self.assertEqual(dict(first_options)["1"],
                         "Run a validation block with these intensities")
        self.assertNotIn("3", dict(first_options))
        # second menu: block 1 results, pain at the maximum, suggestion offered
        second_message, second_options = menus[1]
        self.assertIn("maximum   0.700: Yes 0, No 0, Painful 2", second_message)
        self.assertIn("suggests", second_message)
        self.assertEqual(dict(second_options)["1"],
                         "Repeat a validation block with these intensities")
        self.assertIn("3", dict(second_options))
        # block 2 ran at the suggested levels; no pain there -> passed
        self.assertEqual(len(presented), 12)
        self.assertEqual(sorted(set(presented[6:])), sorted(set(expected)))
        self.assertEqual(result["levels"], tuple(expected))
        self.assertNotIn(0.7, expected)  # the painful maximum was lowered
        self.assertTrue(result["validation_passed"])
        self.assertEqual(result["validation_cycles"], 2)
        self.assertEqual(result["validation_mode"], "manual")
        self.assertEqual([d["decision"].split(" ")[0] for d in
                          result["experimenter_decisions"]],
                         ["Run", "Use", "Repeat", "Continue"])

    def test_continue_without_any_block(self):
        result, menus, presented, waits, _ = self.run_validation(["4"], [])
        self.assertEqual(presented, [])
        self.assertEqual(result["levels"], (0.3, 0.5, 0.7))
        self.assertFalse(result["validation_passed"])
        self.assertEqual(result["validation_cycles"], 0)
        self.assertEqual(len(waits), 1)  # participant saw "wait a moment"

    def test_stop(self):
        result, *_ = self.run_validation(["5"], [])
        self.assertIsNone(result)

    def test_changed_intensities_are_checked_then_used(self):
        inputs = [
            "0.2 0.3",            # not three numbers
            "0.4 0.3 0.5",        # not increasing
            "0.05 0.3 0.5",       # below the device range
            "0.3 0.5 0.8", "n",   # above the safe ceiling: not confirmed
            "0.3 0.5 0.8", "y",   # confirmed
        ]
        result, menus, presented, waits, log = self.run_validation(
            ["2", "1", "4"], [1] * 6, inputs=inputs)
        self.assertEqual(result["levels"], (0.3, 0.5, 0.8))
        self.assertEqual(sorted(set(presented)), [0.3, 0.5, 0.8])
        self.assertTrue(result["validation_passed"])
        self.assertIn("Enter exactly three numbers", log)
        self.assertIn("must increase", log)
        self.assertIn("between 0.100 and 1.000", log)
        # the second menu shows the new intensities
        self.assertIn("0.300 / 0.500 / 0.800", menus[1]["message"])

    def test_changing_intensities_after_a_block_means_not_validated(self):
        result, *_ = self.run_validation(
            ["1", "2", "4"], [1] * 6, inputs=["0.3 0.5 0.6"])
        self.assertEqual(result["levels"], (0.3, 0.5, 0.6))
        self.assertFalse(result["validation_passed"])  # 0.6 was never tested

    def test_enter_keeps_the_current_intensities(self):
        result, *_ = self.run_validation(["2", "4"], [], inputs=[""])
        self.assertEqual(result["levels"], (0.3, 0.5, 0.7))


class DecisionPromptTests(unittest.TestCase):
    def test_choice_prompt_round_trip(self):
        options = [("1", "Run a validation block with these intensities"),
                   ("3", "Use the suggested intensities 0.200 / 0.300 / 0.400"),
                   ("5", "Stop the experiment")]
        prompt = progress.format_choice_prompt(
            "Validation", "Current: 0.3\nLast block: none", options)
        parsed = progress.parse_choice(prompt)
        self.assertEqual(parsed["title"], "Validation")
        self.assertEqual(parsed["message"], "Current: 0.3\nLast block: none")
        self.assertEqual(parsed["options"], options)
        self.assertIsNone(progress.parse_review(prompt))
        self.assertIsNone(progress.parse_choice("Data already exists [y/n]: "))

    def test_levels_prompt_round_trip(self):
        prompt = progress.format_levels_prompt((0.2, 0.35, 0.5), 0.1, 1.0)
        self.assertEqual(progress.parse_levels_prompt(prompt),
                         {"what": "validation", "current": (0.2, 0.35, 0.5),
                          "low": 0.1, "high": 1.0})
        # final stage without a saved validation: nothing to keep, Q stops
        prompt = progress.format_levels_prompt(None, 0.1, 1.0, what="final")
        self.assertEqual(progress.parse_levels_prompt(prompt),
                         {"what": "final", "current": None, "low": 0.1, "high": 1.0})
        prompt = progress.format_value_prompt("safe ceiling (x)", 0.1, 1.0, 0.5)
        self.assertEqual(progress.parse_value_prompt(prompt),
                         {"label": "safe ceiling (x)", "low": 0.1, "high": 1.0,
                          "default": 0.5})
        prompt = progress.format_value_prompt("pleasure threshold", 0.1, 1.0)
        self.assertIsNone(progress.parse_value_prompt(prompt)["default"])
        self.assertIsNone(progress.parse_levels_prompt(prompt))
        self.assertIsNone(progress.parse_value_prompt(
            progress.format_levels_prompt(None, 0.1, 1.0)))
        self.assertEqual(progress.parse_levels("0.2, 0.35 0.5"), (0.2, 0.35, 0.5))
        with self.assertRaises(ValueError):
            progress.parse_levels("0.2 0.3")


if __name__ == "__main__":
    unittest.main()
