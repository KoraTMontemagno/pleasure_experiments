"""Starting a stage without the earlier ones: missing values are entered by
hand (pipeline_state.load_or_ask, final stage intensities)."""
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


class InTempDir(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._cwd = os.getcwd()
        os.chdir(self._tmp.name)

    def tearDown(self):
        os.chdir(self._cwd)
        self._tmp.cleanup()

    def ask(self, needed, inputs, device_range=(0.1, 1.0)):
        with patch("builtins.input", side_effect=list(inputs)) as asked, \
                contextlib.redirect_stdout(io.StringIO()) as log:
            summary = pipeline_state.load_or_ask("m1", needed, device_range)
        return summary, asked, log.getvalue()


class LoadOrAskTests(InTempDir):
    def test_everything_missing_is_asked_checked_and_saved(self):
        summary, asked, log = self.ask(
            ["annoyance_threshold", "safe_ceiling", "pleasure_threshold"],
            ["0.6",          # annoyance threshold
             "",             # safe ceiling: ENTER = suggestion 0.6 - 0.1
             "abc", "1.5", "0.3"])  # pleasure threshold, after two retries
        self.assertEqual(summary["annoyance_threshold"], 0.6)
        self.assertEqual(summary["safe_ceiling"], 0.5)
        self.assertEqual(summary["pleasure_threshold"], 0.3)
        self.assertEqual((summary["minimum_intensity"], summary["maximum_intensity"]),
                         (0.1, 1.0))
        # companions only checked for presence by the later stages
        self.assertEqual(summary["annoyance_threshold_std"], 0.0)
        self.assertEqual(summary["pleasure_threshold_std"], 0.0)
        self.assertEqual(sorted(summary["manually_entered_values"]),
                         ["annoyance_threshold", "pleasure_threshold", "safe_ceiling"])
        self.assertIn("or press ENTER to use 0.500", asked.call_args_list[1].args[0])
        self.assertIn("Enter a number.", log)
        self.assertIn("must be between 0.100 and 1.000", log)
        # saved: a second start asks nothing
        again, asked_again, _ = self.ask(
            ["annoyance_threshold", "safe_ceiling", "pleasure_threshold"], [])
        self.assertEqual(asked_again.call_count, 0)
        self.assertEqual(again["safe_ceiling"], 0.5)

    def test_saved_values_are_not_asked(self):
        pipeline_state._save_summary("m1", {
            "minimum_intensity": 0.05, "maximum_intensity": 0.9,
            "annoyance_threshold": 0.7, "annoyance_threshold_std": 0.04,
            "safe_ceiling": 0.6})
        summary, asked, _ = self.ask(
            ["annoyance_threshold", "safe_ceiling", "pleasure_threshold"], ["0.35"])
        self.assertEqual(asked.call_count, 1)  # only the pleasure threshold
        self.assertIn("allowed 0.050-0.900", asked.call_args_list[0].args[0])
        self.assertEqual(summary["annoyance_threshold_std"], 0.04)  # kept
        self.assertEqual(list(summary["manually_entered_values"]), ["pleasure_threshold"])

    def test_q_stops(self):
        with self.assertRaises(SystemExit):
            self.ask(["annoyance_threshold"], ["q"])

    def test_nothing_missing_writes_no_manual_marker(self):
        pipeline_state._save_summary("m1", {
            "minimum_intensity": 0.1, "maximum_intensity": 1.0,
            "annoyance_threshold": 0.7})
        summary, asked, _ = self.ask(["annoyance_threshold"], [])
        self.assertEqual(asked.call_count, 0)
        self.assertNotIn("manually_entered_values", summary)


class PleasureStageAloneTests(InTempDir):
    def test_pleasure_threshold_stage_without_annoyance_stage(self):
        from pleasure_experiments.pilot.code.threshold.threshold_stages import (
            run_pleasure_threshold_stage,
        )

        threshold_calls = []
        psychopy_module = types.ModuleType("pleasure_experiments.pilot.code.common.psychopy_fun")
        psychopy_module.show_break_review = lambda *a, **k: (True, k.get("threshold"))
        threshold_module = types.ModuleType("pleasure_experiments.pilot.code.threshold.thresholding")

        def fake_threshold(**kwargs):
            threshold_calls.append(kwargs)
            return {"threshold": 0.4, "estimated_threshold": 0.4,
                    "manually_overridden": False, "std": 0.1}

        threshold_module.run_threshold = fake_threshold
        window = types.SimpleNamespace(close=lambda: None)
        with patch.dict(sys.modules, {
            "pleasure_experiments.pilot.code.common.psychopy_fun": psychopy_module,
            "pleasure_experiments.pilot.code.threshold.thresholding": threshold_module,
        }), patch("builtins.input", side_effect=["0.7"]), \
                contextlib.redirect_stdout(io.StringIO()):
            result = run_pleasure_threshold_stage(
                subject="m1", ntrials=5, stim_duration=1, jitter_wait=0,
                jitter_response=0, display=(window,), device_range=(0.1, 1.0))
        summary = pipeline_state._load_summary("m1")
        self.assertEqual(result["threshold"], 0.4)
        # ceiling from the hand-entered pain threshold: 0.7 - 0.1
        self.assertAlmostEqual(threshold_calls[0]["max_vibr"], 0.6)
        self.assertEqual(summary["annoyance_threshold"], 0.7)
        self.assertEqual(summary["pleasure_threshold"], 0.4)
        self.assertIn("annoyance_threshold", summary["manually_entered_values"])


class FinalStageAloneTests(InTempDir):
    def run_final(self, inputs, device_range=(0.1, 1.0)):
        from pleasure_experiments.pilot.code.final_experiment import pleasure_pipeline as pp

        with patch.object(pp, "run_post_validation_habituation", return_value={
                "trials": [], "log_path": "h.csv", "safety_stop": False}) as hab, \
                patch.object(pp, "run_final_pleasure_trials", return_value=[]) as final, \
                patch.dict(sys.modules, {"pleasure_experiments.pilot.code.common.psychopy_fun":
                                         types.SimpleNamespace(run_vas_practice=lambda *a, **k: None)}), \
                patch("builtins.input", side_effect=list(inputs)), \
                contextlib.redirect_stdout(io.StringIO()) as log:
            pp.run_final_experiment_stage(
                subject="m1", final_trials_per_intensity=2, stim_duration=1,
                jitter_wait=0, jitter_response=0, display=object(),
                practice=False, device_range=device_range)
        return hab, final, log.getvalue()

    def test_final_stage_without_validation_asks_the_three_intensities(self):
        hab, final, log = self.run_final(["0.4 0.3 0.5", "0.2 0.3 0.4"])
        self.assertIn("must increase", log)
        self.assertEqual(final.call_args.kwargs["levels"], (0.2, 0.3, 0.4))
        self.assertEqual(hab.call_args.kwargs["intensities"], (0.2, 0.3, 0.4))
        summary = pipeline_state._load_summary("m1")
        self.assertEqual(summary["final_intensities"], [0.2, 0.3, 0.4])
        self.assertEqual(summary["manually_entered_values"]["final_intensities"]["value"],
                         [0.2, 0.3, 0.4])

    def test_final_stage_q_stops(self):
        with self.assertRaises(SystemExit):
            self.run_final(["q"])

    def test_final_stage_without_device_range_or_summary_explains(self):
        with self.assertRaisesRegex(ValueError, "run the validation first"):
            self.run_final([], device_range=None)


if __name__ == "__main__":
    unittest.main()
