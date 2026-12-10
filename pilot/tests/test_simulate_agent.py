import unittest
from unittest.mock import patch

from pleasure_experiments.pilot.synthetic_agent_participant_plots import simulate_agent


class SyntheticAgentTests(unittest.TestCase):
    def test_response_probability_has_half_response_at_threshold(self):
        self.assertAlmostEqual(
            simulate_agent._response_probability(0.65, 0.65, 0.2),
            0.5,
        )
        self.assertLess(
            simulate_agent._response_probability(0.4, 0.65, 0.2),
            0.5,
        )
        self.assertGreater(
            simulate_agent._response_probability(0.9, 0.65, 0.2),
            0.5,
        )

    def test_zero_spread_is_a_step_function(self):
        self.assertEqual(
            simulate_agent._response_probability(0.49, 0.5, 0),
            0.05,
        )
        self.assertEqual(
            simulate_agent._response_probability(0.5, 0.5, 0),
            0.5,
        )
        self.assertEqual(
            simulate_agent._response_probability(0.51, 0.5, 0),
            0.95,
        )

    def test_painful_pleasure_response_is_skipped_in_psi_update(self):
        class FakePsi:
            def __init__(self, *_args, **_kwargs):
                self.xCurrent = 0.5
                self.eThreshold = 0.4
                self.stdThreshold = 0.1
                self.eSlope = 0.2
                self.skipped = []
                self.added = []

            def skipData(self, intensity):
                self.skipped.append(intensity)
                self.xCurrent = intensity

            def addData(self, response):
                self.added.append(response)
                self.xCurrent = 0.4

        model = FakePsi()
        with (
            patch.object(simulate_agent.PsiMarginal, "Psi", return_value=model),
            patch.object(
                simulate_agent,
                "_sample_response",
                side_effect=[1, 0, 1],
            ),
        ):
            result = simulate_agent._fit_pleasure_threshold(
                minimum=0.1,
                maximum=0.8,
                n_trials=2,
                pain_threshold=0.65,
                pain_spread=0.2,
                pleasure_threshold=0.35,
                pleasure_spread=0.3,
                rng=object(),
            )

        self.assertEqual(model.skipped, [0.4])
        self.assertEqual(model.added, [1])
        self.assertEqual([trial["response"] for trial in result["trials"]], [1000, 1])
        self.assertFalse(result["safety_stop"])

    def test_pleasure_staircase_stops_after_two_painful_answers_at_minimum(self):
        class FakePsi:
            def __init__(self):
                self.xCurrent = 0.1
                self.eThreshold = 0.4
                self.stdThreshold = 0.1
                self.eSlope = 0.2
                self.skipped = []

            def skipData(self, intensity):
                self.skipped.append(intensity)
                self.xCurrent = intensity

            def addData(self, _response):
                pass

        def fit(draws):
            model = FakePsi()
            with patch.object(simulate_agent, "_make_psi", return_value=model), \
                    patch.object(simulate_agent, "_sample_response",
                                 side_effect=draws):
                result = simulate_agent._fit_pleasure_threshold(
                    0.1, 0.5, 4, 0.5, 0.1, 0.3, 0.1, rng=object())
            return result, model

        # painful twice in a row at the minimum: stop (not found)
        result, model = fit([1, 1])
        self.assertEqual(len(result["trials"]), 2)
        self.assertEqual(model.skipped, [0.1])  # the minimum is repeated
        self.assertTrue(result["pain_at_minimum"])
        self.assertIsNone(result["threshold"])
        # painful once, then "not painful" (pain 0, pleasure 1): continue
        result, _ = fit([1, 0, 1, 0, 1, 0, 1])
        self.assertEqual(len(result["trials"]), 4)
        self.assertFalse(result["pain_at_minimum"])
        self.assertEqual(result["threshold"], 0.4)

    def test_validation_retries_twice_then_accepts_pleasure_at_threshold_or_maximum(self):
        class FakeRng:
            @staticmethod
            def shuffle(_values):
                return None

        one_cycle = [0, 1, 0, 1, 1, 0, 1, 0, 1, 0, 1]
        responses = iter(one_cycle * 3)
        with patch.object(
            simulate_agent,
            "_sample_response",
            side_effect=lambda *_args: next(responses),
        ):
            levels, trials, passed, accepted_by_pleasure, raises, _ = (
                simulate_agent._validate_levels(
                    levels=(0.2, 0.3, 0.4),
                    minimum_allowed=0.1,
                    maximum_allowed=1.0,
                    adjustment_step=0.1,
                    pain_threshold=0.6,
                    pain_spread=0.1,
                    pleasure_threshold=0.3,
                    pleasure_spread=0.1,
                    rng=FakeRng(),
                )
            )

        self.assertEqual(levels, (0.2, 0.3, 0.4))
        self.assertEqual(len(trials), 18)
        self.assertFalse(passed)
        self.assertTrue(accepted_by_pleasure)
        self.assertEqual(raises, 0)
        self.assertTrue(
            any(
                trial["level"] in ("threshold", "maximum")
                and trial["pleasure_reported"]
                for trial in trials
                if trial["cycle"] == 3
            )
        )

    def test_validation_goes_back_after_pain_at_raised_levels(self):
        class FakeRng:
            @staticmethod
            def shuffle(_values):
                return None

        # step responses: "Yes" from the threshold (pain 0.75, pleasure 0.95)
        with patch.object(
                simulate_agent, "_sample_response",
                side_effect=lambda _rng, intensity, threshold, _spread:
                int(intensity >= threshold - 1e-9)):
            levels, trials, passed, accepted, raises, reverted = (
                simulate_agent._validate_levels(
                    levels=(0.5, 0.6, 0.7), minimum_allowed=0.1,
                    maximum_allowed=1.0, adjustment_step=0.1,
                    pain_threshold=0.75, pain_spread=0.1,
                    pleasure_threshold=0.95, pleasure_spread=0.1,
                    rng=FakeRng()))
        # block 1 no pain/no pleasure -> raise to 0.6/0.7/0.8 -> pain at 0.8
        self.assertEqual(raises, 1)
        self.assertTrue(reverted)
        self.assertEqual(tuple(levels), (0.5, 0.6, 0.7))
        self.assertTrue(passed)
        self.assertEqual(len(trials), 12)

    def test_validation_raises_levels_without_pain_or_pleasure(self):
        class FakeRng:
            @staticmethod
            def shuffle(_values):
                return None

        # every pain and pleasure draw is "no": blocks 1 and 2 raise, block 3
        # is the last one, so its (twice raised) levels are kept
        with patch.object(simulate_agent, "_sample_response",
                          return_value=0):
            levels, trials, passed, accepted_by_pleasure, raises, _ = (
                simulate_agent._validate_levels(
                    levels=(0.2, 0.3, 0.4),
                    minimum_allowed=0.1,
                    maximum_allowed=1.0,
                    adjustment_step=0.1,
                    pain_threshold=0.9,
                    pain_spread=0.1,
                    pleasure_threshold=0.8,
                    pleasure_spread=0.1,
                    rng=FakeRng(),
                )
            )

        self.assertEqual(levels, (0.4, 0.5, 0.6))
        self.assertEqual(raises, 2)
        self.assertTrue(passed)
        self.assertFalse(accepted_by_pleasure)
        self.assertEqual(
            sorted({trial["intensity"] for trial in trials
                    if trial["cycle"] == 3}),
            [0.4, 0.5, 0.6])

    # --- the simulation follows the real pipeline: it never stops ---------

    def run_with(self, pain_fit, pleasure_fit=None, sample=0, per_level=2):
        """simulate_agent with fixed staircase results and a fixed answer
        for every pain/pleasure draw (0 = no)."""
        import json
        import tempfile
        from pathlib import Path

        config = {"pleasure_pipeline": {
            "minimum_intensity": 0.05, "maximum_intensity": 1.0,
            "automatic_mode": True, "validation_adjustment_step": 0.1,
            "final_trials_per_intensity": per_level}}
        base_pain = {"std": 0.05, "slope": 0.1, "trials": [],
                     "pain_at_minimum": False, "pain_free_maximum_stop": False}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "parameters.json"
            path.write_text(json.dumps(config), encoding="utf-8")
            with patch.object(simulate_agent, "_fit_threshold",
                              return_value={**base_pain, **pain_fit}), \
                    patch.object(simulate_agent, "_fit_pleasure_threshold",
                                 return_value=pleasure_fit), \
                    patch.object(simulate_agent, "_sample_response",
                                 return_value=sample):
                return simulate_agent.simulate_agent(config_path=path)

    def test_low_pain_threshold_continues_with_0_1_0_2_0_3(self):
        result = self.run_with({"threshold": 0.15})
        self.assertTrue(result["excluded_low_pain"])
        self.assertIn("below 0.2", result["fallback_reason"])
        self.assertEqual(result["pleasure"]["trials"], [])  # staircase skipped
        self.assertEqual(tuple(result["initial_levels"]), (0.1, 0.2, 0.3))
        self.assertIsNone(result["stopped_at"])
        self.assertEqual(len(result["final_trials"]), 6)  # 2 per level x 3

    def test_pain_at_minimum_in_pleasure_stage_uses_0_1_0_2_0_3(self):
        result = self.run_with(
            {"threshold": 0.6},
            pleasure_fit={"threshold": None, "std": None, "trials": [],
                          "safety_stop": True, "pain_at_minimum": True})
        self.assertFalse(result["excluded_low_pain"])
        self.assertEqual(result["fallback_reason"],
                         "pain at the minimum intensity")
        self.assertEqual(tuple(result["initial_levels"]), (0.1, 0.2, 0.3))
        self.assertIsNone(result["stopped_at"])
        self.assertEqual(len(result["final_trials"]), 6)

    def test_painful_final_trials_are_counted_not_stopped(self):
        result = self.run_with({"threshold": 0.15}, sample=1, per_level=3)
        self.assertEqual(len(result["final_trials"]), 9)
        self.assertEqual(result["final_painful_trials"], 9)
        self.assertIsNone(result["stopped_at"])

    def test_failed_validation_continues_with_the_fallback_levels(self):
        class FakeRng:
            @staticmethod
            def shuffle(_values):
                return None

        # every trial painful: lowering fails (below the minimum), no
        # pleasure -> the lower of current and lowest device levels
        with patch.object(simulate_agent, "_sample_response", return_value=1):
            levels, _, passed, accepted, _, _ = simulate_agent._validate_levels(
                levels=(0.2, 0.3, 0.4), minimum_allowed=0.1,
                maximum_allowed=1.0, adjustment_step=0.1,
                pain_threshold=0.1, pain_spread=0.1,
                pleasure_threshold=0.5, pleasure_spread=0.1, rng=FakeRng())
        self.assertEqual(tuple(levels), (0.1, 0.2, 0.3))
        self.assertFalse(passed)
        self.assertFalse(accepted)

    def test_annoyance_pain_at_minimum_sets_the_minimum(self):
        class FakePsi:
            xCurrent = 0.05
            eThreshold = 0.5
            stdThreshold = 0.1
            eSlope = 0.1

            def addData(self, _response):
                pass

        with patch.object(simulate_agent, "_make_psi", return_value=FakePsi()), \
                patch.object(simulate_agent, "_sample_response", return_value=1):
            fit = simulate_agent._fit_threshold(
                "Pain", 0.05, 1.0, 10, 0.5, 0.1, rng=object())
        self.assertTrue(fit["pain_at_minimum"])
        self.assertEqual(fit["threshold"], 0.05)
        self.assertEqual(len(fit["trials"]), 1)

    def test_four_pain_free_trials_at_the_maximum_stop_the_staircase(self):
        class FakePsi:
            xCurrent = 1.0
            eThreshold = 0.9
            stdThreshold = 0.1
            eSlope = 0.1

            def addData(self, _response):
                pass

        with patch.object(simulate_agent, "_make_psi", return_value=FakePsi()), \
                patch.object(simulate_agent, "_sample_response", return_value=0):
            fit = simulate_agent._fit_threshold(
                "Pain", 0.05, 1.0, 10, 0.95, 0.1, rng=object())
        self.assertTrue(fit["pain_free_maximum_stop"])
        self.assertEqual(len(fit["trials"]), 4)

    # --- same stimuli as the real session ----------------------------------

    def test_familiarisation_follows_the_real_step_rule(self):
        # pain stage: "No" -> 0.1 up from 0.2 (capped at 1.0, not the ceiling)
        with patch.object(simulate_agent, "_sample_response", return_value=0):
            trials = simulate_agent._familiarisation(
                "annoyance", 5, 0.5, 0.1, 0.5, 0.1, rng=object())
        self.assertEqual([t["intensity"] for t in trials],
                         [0.2, 0.3, 0.4, 0.5, 0.6])
        # pleasure stage: painful -> 0.1 lower, not below 0.05
        with patch.object(simulate_agent, "_sample_response", return_value=1):
            trials = simulate_agent._familiarisation(
                "pleasure", 4, 0.5, 0.1, 0.5, 0.1, rng=object())
        self.assertEqual([t["response"] for t in trials], [1000] * 4)
        self.assertEqual([t["intensity"] for t in trials],
                         [0.2, 0.1, 0.05, 0.05])

    def test_familiarisation_stays_between_0_05_and_1(self):
        from pleasure_experiments.pilot.code.threshold.threshold_stages import (
            next_familiarisation_intensity as step)
        self.assertEqual(step(0.1, 1), 0.05)      # "Yes": down, floor 0.05
        self.assertEqual(step(0.05, 1000), 0.05)  # painful: down, floor 0.05
        self.assertEqual(step(0.2, 1), 0.1)       # pleasurable also goes down
        self.assertEqual(step(0.95, 0), 1.0)      # "No": up, cap 1.0
        self.assertEqual(step(1.0, 0), 1.0)
        self.assertEqual(step(0.2, 0), 0.3)

    def test_whole_session_has_familiarisation_and_habituation(self):
        result = self.run_with({"threshold": 0.6}, pleasure_fit={
            "threshold": 0.3, "std": 0.05, "trials": [],
            "safety_stop": False, "pain_at_minimum": False})
        self.assertEqual(len(result["pain_familiarisation"]), 5)
        self.assertEqual(len(result["pleasure_familiarisation"]), 5)
        self.assertEqual(sorted(t["intensity"]
                                for t in result["habituation_trials"]),
                         sorted(result["validated_levels"]))
        self.assertIsNone(result["pleasure_staircase_skipped"])

    def test_skipped_staircase_has_no_pleasure_familiarisation(self):
        result = self.run_with({"threshold": 0.15})
        self.assertEqual(result["pleasure_familiarisation"], [])
        self.assertIn("below 0.2", result["pleasure_staircase_skipped"])

    def test_pain_threshold_not_found_uses_the_fallback_ceiling(self):
        # no pain threshold: the pleasure staircase still runs, up to 0.5
        result = self.run_with(
            {"threshold": None, "std": None},
            pleasure_fit={"threshold": None, "std": None, "trials": [],
                          "safety_stop": True, "pain_at_minimum": False})
        self.assertFalse(result["excluded_low_pain"])
        self.assertIsNone(result["pleasure_staircase_skipped"])
        self.assertEqual(result["safe_ceiling"], 0.5)
        # pleasure not found either -> fallback 0.2/0.3/0.4
        self.assertEqual(tuple(result["initial_levels"]), (0.2, 0.3, 0.4))

    def test_trial_counts_default_to_parameters_json(self):
        import json
        import tempfile
        from pathlib import Path

        calls = {}

        def fake_fit(label, minimum, maximum, n_trials, *_args):
            calls["annoyance"] = n_trials
            return {"threshold": 0.6, "std": 0.05, "slope": 0.1, "trials": [],
                    "pain_at_minimum": False, "pain_free_maximum_stop": False}

        def fake_pleasure(minimum, maximum, n_trials, *_args):
            calls["pleasure"] = n_trials
            return {"threshold": None, "std": None, "trials": [],
                    "safety_stop": True, "pain_at_minimum": False}

        config = {"habituation": 4, "pleasure_pipeline": {
            "annoyance_ntrials": 15, "pleasure_ntrials": 20,
            "minimum_intensity": 0.1, "maximum_intensity": 1.0,
            "automatic_mode": True, "final_trials_per_intensity": 2}}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "parameters.json"
            path.write_text(json.dumps(config), encoding="utf-8")
            with patch.object(simulate_agent, "_fit_threshold",
                              side_effect=fake_fit), \
                    patch.object(simulate_agent, "_fit_pleasure_threshold",
                                 side_effect=fake_pleasure), \
                    patch.object(simulate_agent, "_sample_response",
                                 return_value=0):
                result = simulate_agent.simulate_agent(config_path=path)
        self.assertEqual(calls, {"annoyance": 15, "pleasure": 20})
        self.assertEqual(len(result["pain_familiarisation"]), 4)
        self.assertEqual(len(result["final_trials"]), 6)

    # --- session accounting (VAS, excitement checks, breaks, time) ---------

    def test_excitement_checks_follow_the_real_schedule(self):
        # start, after 5 and 10, end
        self.assertEqual(simulate_agent._excitement_checks(15, True, 5), 4)
        # final experiment: start, every 5 up to 70, end
        self.assertEqual(simulate_agent._excitement_checks(75, True, 5), 16)
        # stopped for pain at the minimum after 2 trials: no end check
        self.assertEqual(simulate_agent._excitement_checks(2, False, 5), 1)
        self.assertEqual(simulate_agent._excitement_checks(15, True, 0), 0)

    def test_trial_lasts_at_least_the_minimum_isi(self):
        import random
        timing = {"duration": 1.5, "jitter_wait": 2, "jitter_response": 2,
                  "min_isi": 10, "isi_jitter": 0}
        rng = random.Random(1)
        # stimulus + jitters + answer take < 10 s: the trial lasts 10 s
        self.assertEqual(simulate_agent._trial_seconds(timing, rng, False), 10)
        # with the VAS (5 s more) the trial can be longer than 10 s
        self.assertGreater(simulate_agent._trial_seconds(timing, rng, True),
                           10)

    def test_session_counts_vas_breaks_and_stimuli(self):
        result = self.run_with({"threshold": 0.6}, pleasure_fit={
            "threshold": 0.3, "std": 0.05, "trials": [],
            "safety_stop": False, "pain_at_minimum": False})
        session = result["session"]
        phases = {row["phase"]: row for row in session["phases"]}
        # ceiling break, break before validation, break before habituation
        self.assertEqual(session["total_rest_breaks"], 3)
        self.assertEqual(phases["final trials"]["stimuli"], 6)
        # every answer is "No": the VAS is never shown (rating 0)
        self.assertEqual(phases["final trials"]["vas_shown"], 0)
        self.assertTrue(all(t["vas_auto_zero"] and t["intensity_rating"] == 0
                            for t in result["final_trials"]))
        self.assertEqual(session["total_stimuli"],
                         sum(row["stimuli"] for row in session["phases"]))
        self.assertGreater(session["estimated_minutes"], 0)

    def test_skipped_staircase_has_no_ceiling_break(self):
        result = self.run_with({"threshold": 0.15})
        self.assertEqual(result["session"]["total_rest_breaks"], 2)

    def test_default_parameters_file_exists(self):
        # simulate_agent's default: pilot/parameters.json
        from pathlib import Path
        default = (Path(simulate_agent.__file__).resolve().parent.parent
                   / "parameters.json")
        self.assertTrue(default.is_file())


if __name__ == "__main__":
    unittest.main()
