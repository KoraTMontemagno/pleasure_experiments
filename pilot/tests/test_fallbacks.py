"""The session never stops when a threshold is not found: the stages save
"not found" (None) and the next ones continue with fallback values."""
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

from pleasure_experiments.pilot.code.common import pipeline_state  # noqa: E402
from pleasure_experiments.pilot.code.final_experiment import pleasure_pipeline as pp  # noqa: E402
from pleasure_experiments.pilot.code.threshold import threshold_stages as ts  # noqa: E402

PSYCHOPY_FUN = "pleasure_experiments.pilot.code.common.psychopy_fun"
THRESHOLDING = "pleasure_experiments.pilot.code.threshold.thresholding"


class FallbackLevelTests(unittest.TestCase):
    def test_fallback_ladder(self):
        self.assertEqual(pp.fallback_validation_levels(None, 0.1, 1.0)[0],
                         (0.2, 0.3, 0.4))
        self.assertEqual(pp.fallback_validation_levels(0.7, 0.1, 1.0)[0],
                         (0.2, 0.3, 0.4))
        self.assertEqual(pp.fallback_validation_levels(0.3, 0.1, 1.0)[0],
                         (0.1, 0.2, 0.3))
        self.assertEqual(pp.fallback_validation_levels(0.7, 0.1, 1.0, True)[0],
                         (0.1, 0.2, 0.3))
        # pain at the minimum: 0.1/0.2/0.3, not the lowest levels 0.05/...
        self.assertEqual(pp.fallback_validation_levels(0.7, 0.05, 1.0, True)[0],
                         (0.1, 0.2, 0.3))
        self.assertEqual(pp.fallback_validation_levels(0.05, 0.05, 1.0, True)[0],
                         (0.1, 0.2, 0.3))
        # outside the device range: the lowest levels that fit
        self.assertEqual(pp.fallback_validation_levels(None, 0.25, 1.0)[0],
                         (0.25, 0.35, 0.45))
        self.assertEqual(pp.fallback_validation_levels(None, 0.1, 0.25)[0],
                         (0.1, 0.175, 0.25))


class StageFallbackTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._cwd = os.getcwd()
        os.chdir(self._tmp.name)

    def tearDown(self):
        os.chdir(self._cwd)
        self._tmp.cleanup()

    def save(self, **values):
        pipeline_state._save_summary("f1", {
            "subject": "f1", "minimum_intensity": 0.1, "maximum_intensity": 1.0,
            **values})

    def pleasure_stage(self, threshold_result, automatic_mode=True):
        calls = []
        psychopy_module = types.ModuleType(PSYCHOPY_FUN)
        psychopy_module.show_break_review = lambda *a, **k: (True, k.get("threshold"))
        threshold_module = types.ModuleType(THRESHOLDING)

        def fake_threshold(**kwargs):
            calls.append(kwargs)
            return threshold_result

        threshold_module.run_threshold = fake_threshold
        window = types.SimpleNamespace(close=lambda: None)
        with patch.dict(sys.modules, {PSYCHOPY_FUN: psychopy_module,
                                      THRESHOLDING: threshold_module}), \
                contextlib.redirect_stdout(io.StringIO()) as log:
            result = ts.run_pleasure_threshold_stage(
                subject="f1", ntrials=5, stim_duration=1, jitter_wait=0,
                jitter_response=0, display=(window,),
                automatic_mode=automatic_mode, device_range=(0.1, 1.0))
        return result, calls, log.getvalue()

    def validation_stage(self, automatic_mode=True):
        started = {}

        def fake_validation(**kwargs):
            started.update(kwargs)
            levels = (kwargs["initial_minimum"], kwargs["initial_threshold"],
                      kwargs["initial_maximum"])
            return {"validated_minimum": levels[0], "validated_threshold": levels[1],
                    "validated_maximum": levels[2], "levels": levels,
                    "trials": [], "log_path": "v.csv", "validation_passed": True,
                    "accepted_by_pleasure": False, "validation_cycles": 1}

        psychopy_module = types.ModuleType(PSYCHOPY_FUN)
        psychopy_module.show_break_review = lambda *a, **k: (True, None)
        window = types.SimpleNamespace(close=lambda: None)
        with patch.dict(sys.modules, {PSYCHOPY_FUN: psychopy_module}), \
                patch.object(pp, "run_final_intensity_validation",
                             side_effect=fake_validation), \
                patch("builtins.input", side_effect=AssertionError("asked")), \
                contextlib.redirect_stdout(io.StringIO()) as log:
            result = pp.run_validation_stage(
                subject="f1", intensity_step=0.05, stim_duration=1,
                jitter_wait=0, jitter_response=0, display=(window,),
                automatic_mode=automatic_mode, device_range=(0.1, 1.0))
        return result, started, log.getvalue()

    def test_pleasure_threshold_not_found_then_validation_uses_0_2_0_3_0_4(self):
        self.save(annoyance_threshold=0.8, annoyance_threshold_std=0.05)
        not_found = ts.threshold_not_found("no valid pleasure responses were recorded")
        result, calls, _ = self.pleasure_stage(not_found)
        self.assertEqual(len(calls), 1)
        self.assertEqual(result["not_found_reason"],
                         "no valid pleasure responses were recorded")
        summary = pipeline_state._load_summary("f1")
        self.assertIsNone(summary["pleasure_threshold"])
        self.assertEqual(summary["pleasure_threshold_not_found"],
                         "no valid pleasure responses were recorded")

        for automatic_mode in (True, False):
            with self.subTest(automatic_mode=automatic_mode):
                validation, started, log = self.validation_stage(automatic_mode)
                self.assertEqual(validation["levels"], (0.2, 0.3, 0.4))
                self.assertIn("FALLBACK: 0.2/0.3/0.4", log)
                summary = pipeline_state._load_summary("f1")
                self.assertTrue(summary["automatic_intensity_fallback_used"])
                self.assertEqual(summary["validation_levels_fallback_reason"],
                                 "no valid pleasure responses were recorded")
                self.assertIsNone(summary["pleasure_threshold"])  # stays not found
                self.assertEqual(summary["final_intensities"], [0.2, 0.3, 0.4])

    def test_low_pain_threshold_continues_with_lowest_levels(self):
        self.save(annoyance_threshold=0.15, annoyance_threshold_std=0.05)
        result, calls, log = self.pleasure_stage(None)
        self.assertEqual(calls, [])  # staircase skipped, no stop
        self.assertIn("skipped", result["not_found_reason"])
        summary = pipeline_state._load_summary("f1")
        self.assertTrue(summary["participant_excluded_for_low_pain_threshold"])
        self.assertIsNone(summary["pleasure_threshold"])
        validation, _, _ = self.validation_stage()
        self.assertEqual(validation["levels"], (0.1, 0.2, 0.3))

    def test_pain_at_minimum_uses_lowest_levels(self):
        self.save(minimum_intensity=0.15, annoyance_threshold=0.15,
                  annoyance_threshold_std=None, annoyance_pain_at_minimum=True,
                  annoyance_threshold_not_found="annoyance reported at the "
                                                "minimum intensity 0.150")
        result, calls, _ = self.pleasure_stage(None)
        self.assertEqual(calls, [])
        validation, _, log = self.validation_stage()
        self.assertEqual(validation["levels"], (0.15, 0.25, 0.35))
        self.assertIn("pain at the minimum", log)

    def test_pleasure_pain_at_minimum_uses_0_1_0_2_0_3(self):
        # device minimum 0.05: validation starts at 0.1/0.2/0.3, not 0.05/...
        self.save(minimum_intensity=0.05, annoyance_threshold=0.6,
                  annoyance_threshold_std=0.05, safe_ceiling=0.5,
                  pleasure_threshold=None, pleasure_threshold_std=None,
                  pleasure_pain_at_minimum=True,
                  pleasure_threshold_not_found="pain reported at the minimum "
                                               "intensity 0.050")
        validation, _, log = self.validation_stage()
        self.assertEqual(validation["levels"], (0.1, 0.2, 0.3))
        self.assertIn("pain at the minimum", log)

    def test_no_annoyance_threshold_uses_fallback_ceiling(self):
        self.save(annoyance_threshold=None, annoyance_threshold_std=None,
                  annoyance_threshold_not_found="no valid annoyance responses")
        found = {"threshold": 0.3, "estimated_threshold": 0.3,
                 "manually_overridden": False, "std": 0.05}
        result, calls, _ = self.pleasure_stage(found)
        self.assertAlmostEqual(calls[0]["max_vibr"], ts.FALLBACK_CEILING)
        summary = pipeline_state._load_summary("f1")
        self.assertEqual(summary["safe_ceiling"], ts.FALLBACK_CEILING)
        self.assertIn("fallback ceiling", summary["safe_ceiling_override_reason"])
        # the found pleasure threshold is still used, range up to the ceiling
        validation, _, _ = self.validation_stage()
        self.assertEqual(validation["levels"][-1], 0.5)
        self.assertFalse(pipeline_state._load_summary("f1")[
            "automatic_intensity_fallback_used"])

    def test_range_that_does_not_fit_falls_back_in_manual_mode_too(self):
        # device maximum 0.3: no symmetric range fits (used to stop in manual
        # mode), and 0.2/0.3/0.4 does not fit either -> lowest levels
        self.save(maximum_intensity=0.3, annoyance_threshold=0.45,
                  annoyance_threshold_std=0.05, safe_ceiling=0.3,
                  pleasure_threshold=0.25, pleasure_threshold_std=0.05)
        validation, _, log = self.validation_stage(automatic_mode=False)
        self.assertEqual(validation["levels"], (0.1, 0.2, 0.3))
        self.assertIn("outside the device range", log)


if __name__ == "__main__":
    unittest.main()
