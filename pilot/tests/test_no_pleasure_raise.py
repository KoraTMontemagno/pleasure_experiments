"""Validation: a block with no pain and no pleasure raises all three levels
by the adjustment step (limited by the device maximum only) and retests."""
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

from pleasure_experiments.pilot.code.final_experiment.pleasure_pipeline import (
    raise_validation_levels,
    run_final_intensity_validation,
)


class FakeText:
    text = ""


READY_SCREENS = []  # (text key, trials delivered before it)

DISPLAY = (types.SimpleNamespace(name="win"), object(), FakeText(), object(),
           object(), FakeText(), object(), FakeText(), FakeText(), FakeText())


def run_validation(respond, automatic_mode, levels=(0.3, 0.5, 0.7),
                   maximum_allowed=1.0, choices=()):
    """respond(intensity) -> response code. Returns (result, presented
    intensities, experimenter menus, printed log)."""
    presented, menus, choices = [], [], list(choices)
    READY_SCREENS.clear()

    def choose(title, message, options):
        menus.append((message, dict(options)))
        return choices.pop(0)

    psychopy_module = types.ModuleType(
        "pleasure_experiments.pilot.code.common.psychopy_fun")
    psychopy_module.ask_experimenter_choice = choose
    psychopy_module.show_wait_screen = lambda *a, **k: None
    psychopy_module.show_break_review = lambda *a, **k: (True, None)
    stimulation_module = types.ModuleType(
        "pleasure_experiments.pilot.code.common.stimulation_utils")

    def fake_run_trial(**kwargs):
        presented.append(kwargs["vibr"])
        return {"response": respond(kwargs["vibr"])}

    stimulation_module.show_ready_screen = (
        lambda display, key, *a, **k: READY_SCREENS.append((key, len(presented))))
    stimulation_module.run_trial = fake_run_trial
    with tempfile.TemporaryDirectory() as temp_dir:
        original_dir = os.getcwd()
        try:
            os.chdir(temp_dir)
            with patch.dict(sys.modules, {
                "pleasure_experiments.pilot.code.common.psychopy_fun": psychopy_module,
                "pleasure_experiments.pilot.code.common.stimulation_utils": stimulation_module,
            }), contextlib.redirect_stdout(io.StringIO()) as log:
                result = run_final_intensity_validation(
                    subject="raise", display=DISPLAY, minimum_allowed=0.1,
                    initial_minimum=levels[0], initial_threshold=levels[1],
                    initial_maximum=levels[2], adjustment_step=0.1,
                    stim_duration=1, jitter_wait=0, jitter_response=0,
                    simulate_device=True, automatic_mode=automatic_mode,
                    maximum_allowed=maximum_allowed, safe_ceiling=0.6)
        finally:
            os.chdir(original_dir)
    return result, presented, menus, log.getvalue()


class RaiseValidationLevelsTests(unittest.TestCase):
    def test_raises_all_levels_keeping_the_spacing(self):
        self.assertEqual(raise_validation_levels((0.3, 0.5, 0.7), 0.1, 1.0),
                         (0.4, 0.6, 0.8))

    def test_no_raise_above_the_device_maximum(self):
        self.assertEqual(raise_validation_levels((0.5, 0.7, 0.9), 0.1, 1.0),
                         (0.6, 0.8, 1.0))
        self.assertIsNone(raise_validation_levels((0.6, 0.8, 1.0), 0.1, 1.0))


class AutomaticNoPleasureTests(unittest.TestCase):
    def test_no_pain_no_pleasure_raises_and_retests(self):
        # "No" below 0.8, "Yes" from 0.8: block 1 has no pleasure at all
        result, presented, _, log = run_validation(
            lambda vibr: 1 if vibr >= 0.8 - 1e-9 else 0, automatic_mode=True)
        self.assertCountEqual(presented[:6], [0.3, 0.5, 0.7] * 2)
        # above the safe ceiling (0.6): only the device maximum limits it
        self.assertCountEqual(presented[6:], [0.4, 0.6, 0.8] * 2)
        self.assertEqual(result["levels"], (0.4, 0.6, 0.8))
        self.assertTrue(result["validation_passed"])
        self.assertEqual(result["raised_for_no_pleasure"], 1)
        self.assertIn("raising all levels", log)

    def test_last_block_without_pleasure_keeps_the_levels(self):
        result, presented, _, log = run_validation(lambda vibr: 0,
                                                   automatic_mode=True)
        self.assertEqual(len(presented), 18)  # at most three blocks
        self.assertEqual(result["levels"], (0.5, 0.7, 0.9))
        self.assertTrue(result["validation_passed"])
        self.assertEqual(result["raised_for_no_pleasure"], 2)
        self.assertIn("no run left", log)

    def test_pleasure_in_the_block_passes_without_raising(self):
        result, presented, _, _ = run_validation(
            lambda vibr: 1 if vibr == 0.7 else 0, automatic_mode=True)
        self.assertEqual(len(presented), 6)
        self.assertEqual(result["levels"], (0.3, 0.5, 0.7))
        self.assertEqual(result["raised_for_no_pleasure"], 0)

    def test_no_raise_above_the_device_maximum(self):
        result, presented, _, log = run_validation(
            lambda vibr: 0, automatic_mode=True, levels=(0.6, 0.8, 1.0))
        self.assertEqual(len(presented), 6)
        self.assertEqual(result["levels"], (0.6, 0.8, 1.0))
        self.assertTrue(result["validation_passed"])
        self.assertIn("exceed the device maximum", log)


def pain_from_0_8(vibr):
    """No pain and no pleasure below 0.8, painful from 0.8."""
    return 1000 if vibr >= 0.8 - 1e-9 else 0


class RevertAfterRaiseTests(unittest.TestCase):
    """Pain in a block whose levels come from a +0.1 raise: back to the
    previous (pain-free) block's levels, and the validation ends."""

    def test_automatic_pain_after_raise_goes_back(self):
        result, presented, _, log = run_validation(pain_from_0_8,
                                                   automatic_mode=True)
        self.assertEqual(len(presented), 12)  # no third block
        self.assertCountEqual(presented[6:], [0.4, 0.6, 0.8] * 2)
        self.assertEqual(result["levels"], (0.3, 0.5, 0.7))
        self.assertTrue(result["reverted_after_raise"])
        self.assertTrue(result["validation_passed"])
        self.assertEqual(result["raised_for_no_pleasure"], 1)
        self.assertIn("going back", log)

    def test_pain_without_a_raise_uses_the_normal_rule(self):
        # pain in the first block (no raise before it): all levels -0.1
        # (0.3 painful, the rest pleasurable; block 2 at 0.2/0.4/0.6 passes)
        result, _, _, _ = run_validation(
            lambda vibr: 1000 if abs(vibr - 0.3) < 1e-9 else 1,
            automatic_mode=True)
        self.assertFalse(result["reverted_after_raise"])
        self.assertEqual(result["levels"], (0.2, 0.4, 0.6))

    def test_manual_suggests_the_previous_levels(self):
        # menus: run block 1 | raise | run block 2 | (pain at 0.8) use the
        # suggestion = go back | continue
        result, _, menus, _ = run_validation(
            pain_from_0_8, automatic_mode=False,
            choices=["1", "3", "1", "3", "4"])
        message, options = menus[3]
        self.assertIn("going back to the previous block", message)
        self.assertEqual(options["3"],
                         "Use the suggested intensities 0.300 / 0.500 / 0.700")
        self.assertEqual(result["levels"], (0.3, 0.5, 0.7))


class ManualNoPleasureTests(unittest.TestCase):
    def test_raise_is_offered_as_the_suggestion(self):
        # run a block (all "No"), use the suggestion, continue
        result, presented, menus, _ = run_validation(
            lambda vibr: 0, automatic_mode=False, choices=["1", "3", "4"])
        message, options = menus[1]
        self.assertIn("no pleasure", message)
        self.assertEqual(options["3"],
                         "Use the suggested intensities 0.400 / 0.600 / 0.800")
        self.assertEqual(len(presented), 6)
        self.assertEqual(result["levels"], (0.4, 0.6, 0.8))
        self.assertFalse(result["validation_passed"])  # raised levels untested


class ValidationScreensTests(unittest.TestCase):
    """"validation_ready" before the first block, "validation_done" after
    the last one (EEG note: continue on your own if all is fine)."""

    def test_automatic_before_first_and_after_last_block(self):
        # three blocks (no pleasure -> raise -> raise -> block 3)
        _, presented, _, _ = run_validation(lambda vibr: 0, automatic_mode=True)
        self.assertEqual(len(presented), 18)
        self.assertEqual(READY_SCREENS, [("validation_ready", 0),
                                         ("validation_done", 18)])

    def test_manual_mode_too(self):
        run_validation(lambda vibr: 1, automatic_mode=False,
                       choices=["1", "4"])
        self.assertEqual(READY_SCREENS, [("validation_ready", 0),
                                         ("validation_done", 6)])

    def test_manual_without_any_block_shows_neither(self):
        run_validation(lambda vibr: 1, automatic_mode=False, choices=["4"])
        self.assertEqual(READY_SCREENS, [])

    def test_texts_exist_in_both_languages(self):
        from pleasure_experiments.pilot.code.common.psychopy_fun import (
            participant_text)
        for language in ("en", "it"):
            self.assertIn("(↓)", participant_text("validation_ready", language))
            self.assertIn("EEG", participant_text("validation_done", language))


if __name__ == "__main__":
    unittest.main()
