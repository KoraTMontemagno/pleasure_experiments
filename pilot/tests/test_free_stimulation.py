"""Optional free stimulation at the end of the session (fake PsychoPy)."""
import contextlib
import csv
import importlib
import io
import os
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from pleasure_experiments.pilot.code.common import session_settings


def fake_psychopy(wait_keys, get_keys):
    class Stim:
        boundingBox = (100, 30)

        def __init__(self, *_a, text="", **_k):
            self.text = text
            self.marker = types.SimpleNamespace()
            self.ratings = []

        def draw(self):
            pass

        def setRating(self, value):
            self.ratings.append(value)

    wait_keys, get_keys = list(wait_keys), list(get_keys)

    def get(**_kwargs):
        if not get_keys:
            raise AssertionError("free stimulation never finished")
        item = get_keys.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    psychopy = types.ModuleType("psychopy")
    psychopy.core = types.SimpleNamespace()
    psychopy.monitors = types.ModuleType("psychopy.monitors")
    psychopy.event = types.SimpleNamespace(
        waitKeys=lambda **_k: wait_keys.pop(0), getKeys=get,
        clearEvents=lambda *a, **k: None)
    psychopy.visual = types.SimpleNamespace(TextStim=Stim, Slider=Stim, Rect=Stim)
    return psychopy


class FreeStimulationTests(unittest.TestCase):
    def setUp(self):
        self.saved = (dict(session_settings.breaks),
                      dict(session_settings.free_stimulation))
        session_settings.configure({"free_stimulation": {
            "enabled": True, "steps_to_maximum": 2, "maximum_intensity": 0.1}})

    def tearDown(self):
        session_settings.breaks.update(self.saved[0])
        session_settings.free_stimulation.update(self.saved[1])

    def run_free(self, wait_keys, get_keys, frame_seconds=1.0):
        """frame_seconds: fake clock advance per screen refresh (commands to
        the device are throttled to one per COMMAND_INTERVAL)."""
        levels = []
        clock = {"now": 0.0}

        def monotonic():
            clock["now"] += frame_seconds
            return clock["now"]

        psychopy = fake_psychopy(wait_keys, get_keys)
        display = (types.SimpleNamespace(flip=lambda: None, size=(1920, 1080)),) + tuple(
            object() for _ in range(9))
        with tempfile.TemporaryDirectory() as temp_dir:
            original_dir = os.getcwd()
            os.chdir(temp_dir)
            try:
                with patch.dict(sys.modules, {"psychopy": psychopy}):
                    for name in ("psychopy_fun", "free_stimulation"):
                        sys.modules.pop(f"pleasure_experiments.pilot.code.common.{name}", None)
                    free = importlib.import_module(
                        "pleasure_experiments.pilot.code.common.free_stimulation")
                    from pleasure_experiments.pilot.code.common import repeat_vibration
                    with patch.object(repeat_vibration, "set_level",
                                      lambda level, simulate_device=False: levels.append(level)), \
                            patch.object(free.time, "monotonic", monotonic), \
                            contextlib.redirect_stdout(io.StringIO()):
                        try:
                            result = free.run_free_stimulation(
                                display, "fs", "en", simulate_device=True)
                        except RuntimeError as exc:
                            result = exc
                    for name in ("psychopy_fun", "free_stimulation"):
                        sys.modules.pop(f"pleasure_experiments.pilot.code.common.{name}", None)
                folder = "data/sub-fs/experiment"
                events = self.read(f"{folder}/sub-fs_free_stimulation.csv")
                orgasms = self.read(f"{folder}/sub-fs_orgasm_events.csv")
            finally:
                os.chdir(original_dir)
        return result, levels, events, orgasms

    @staticmethod
    def read(path):
        if not os.path.isfile(path):
            return []
        with open(path, encoding="utf-8") as handle:
            return list(csv.DictReader(handle))

    def test_participant_controls_intensity_and_marks_the_orgasm(self):
        result, levels, events, orgasms = self.run_free(
            wait_keys=[["right"], ["return"]],           # accept, begin
            get_keys=[[], ["right"], ["right"], ["right"],  # 0.05, 0.10, capped
                      ["o"], ["left"], ["s"], ["return"]])
        self.assertTrue(result["accepted"])
        self.assertEqual(result["orgasms"], 1)
        self.assertEqual(result["highest_intensity"], 0.1)
        # 0.05, 0.10 (third RIGHT is capped at the maximum: no command), 0.05, off
        self.assertEqual(levels, [0.05, 0.1, 0.05, 0])
        self.assertEqual([e["event"] for e in events],
                         ["offered", "started", "intensity", "intensity",
                          "orgasm_start", "intensity", "orgasm_end", "finished"])
        self.assertEqual(len(orgasms), 1)
        self.assertEqual(orgasms[0]["phase"], "free stimulation")
        self.assertEqual(orgasms[0]["outcome"], "S pressed")
        self.assertTrue(orgasms[0]["orgasm_start"] <= orgasms[0]["orgasm_end"])

    def test_holding_a_key_keeps_sliding_with_throttled_commands(self):
        session_settings.free_stimulation.update(steps_to_maximum=150,
                                                 maximum_intensity=1.0)
        # holding RIGHT: one auto-repeat event per 20 ms frame for 1 s (50
        # events), then released for 0.2 s, then ENTER
        held = [["right"]] * 50
        released = [[]] * 10
        result, levels, events, _ = self.run_free(
            wait_keys=[["right"], ["return"]],
            get_keys=held + released + [["return"]], frame_seconds=0.02)
        # 50 events = 50/150 of the range, like the VAS but slower
        self.assertAlmostEqual(result["highest_intensity"], round(50 / 150, 3))
        # commands at most every 0.1 s (about 10 in 1 s), not one per event
        self.assertLessEqual(len(levels) - 1, 12)
        self.assertGreaterEqual(len(levels) - 1, 8)
        # the levels only go up while held, the last command is the final
        # value (sent after release), then off
        self.assertEqual(levels[:-1], sorted(levels[:-1]))
        self.assertAlmostEqual(levels[-2], round(50 / 150, 3))
        self.assertEqual(levels[-1], 0)

    def test_skipping_is_recorded_and_never_vibrates(self):
        result, levels, events, _ = self.run_free(wait_keys=[["left"]], get_keys=[])
        self.assertEqual(result, {"accepted": False})
        self.assertEqual(levels, [])
        self.assertEqual([e["event"] for e in events], ["offered", "declined"])

    def test_vibrator_is_switched_off_even_if_something_fails(self):
        result, levels, events, orgasms = self.run_free(
            wait_keys=[["right"], ["return"]],
            get_keys=[["right"], ["o"], RuntimeError("window closed")])
        self.assertIsInstance(result, RuntimeError)
        self.assertEqual(levels[-1], 0)
        self.assertEqual(events[-1]["event"], "finished")
        self.assertEqual(orgasms[0]["outcome"], "finished without S")

    def test_disabled_does_nothing(self):
        session_settings.free_stimulation["enabled"] = False
        result, levels, events, _ = self.run_free(wait_keys=[], get_keys=[])
        self.assertIsNone(result)
        self.assertEqual(events, [])


class SessionSettingsTests(unittest.TestCase):
    def setUp(self):
        self.saved = (dict(session_settings.breaks),
                      dict(session_settings.free_stimulation))

    def tearDown(self):
        session_settings.breaks.update(self.saved[0])
        session_settings.free_stimulation.update(self.saved[1])

    def test_defaults_and_device_maximum(self):
        session_settings.configure({"pleasure_pipeline": {"maximum_intensity": 0.8}})
        self.assertEqual(session_settings.breaks,
                         {"min_seconds": 30.0, "max_seconds": 180.0})
        self.assertEqual(session_settings.free_stimulation["maximum_intensity"], 0.8)
        self.assertTrue(session_settings.free_stimulation["enabled"])

    def test_invalid_values_stop_with_a_message(self):
        for config in ({"breaks": {"min_seconds": 200, "max_seconds": 180}},
                       {"breaks": {"min_seconds": "30"}},
                       {"free_stimulation": {"enabled": "yes"}},
                       {"free_stimulation": {"steps_to_maximum": 0}},
                       {"free_stimulation": {"steps_to_maximum": 1.5}},
                       {"free_stimulation": {"maximum_intensity": 1.5}}):
            with self.assertRaises(SystemExit):
                session_settings.configure(config)


if __name__ == "__main__":
    unittest.main()
