"""Session intro pages (psychopy_fun.run_session_intro) with a fake PsychoPy."""
import importlib
import sys
import types
import unittest
from unittest.mock import patch


def _load_psychopy_fun(keys, drawn, controls_log):
    class FakeStim:
        boundingBox = (100, 30)

        def __init__(self, _win=None, text="", **_kwargs):
            self.text = text

        def draw(self):
            drawn.append(self.text)

    def wait_keys(**_kwargs):
        if not keys:
            raise AssertionError("The intro asked for more keys than expected.")
        return [keys.pop(0)]

    psychopy = types.ModuleType("psychopy")
    psychopy.core = types.SimpleNamespace()
    psychopy.event = types.SimpleNamespace(waitKeys=wait_keys)
    psychopy.monitors = types.ModuleType("psychopy.monitors")
    psychopy.visual = types.SimpleNamespace(TextStim=FakeStim, Rect=FakeStim)

    controls = types.SimpleNamespace(
        set_context=lambda *args: controls_log.append(args),
        draw=lambda: None,
        process_keys=lambda *_a, **_k: None,
        hint_height=lambda: 28,
    )
    controls_module = types.ModuleType(
        "pleasure_experiments.pilot.code.common.participant_controls")
    controls_module.get_participant_controls = lambda *_a, **_k: controls
    modules = {
        "psychopy": psychopy,
        "psychopy.event": psychopy.event,
        "psychopy.monitors": psychopy.monitors,
        "pleasure_experiments.pilot.code.common.participant_controls": controls_module,
    }
    return modules, FakeStim


class SessionIntroTests(unittest.TestCase):
    def run_intro(self, keys, task="pilot", language="en", practice=True,
                  excitement=True, familiarisation=False, tried=None):
        drawn, contexts, practised = [], [], []
        tried = [] if tried is None else tried
        modules, FakeStim = _load_psychopy_fun(keys, drawn, contexts)
        with patch.dict(sys.modules, modules):
            sys.modules.pop("pleasure_experiments.pilot.code.common.psychopy_fun", None)
            pf = importlib.import_module("pleasure_experiments.pilot.code.common.psychopy_fun")
            display = (types.SimpleNamespace(flip=lambda: None, size=(1920, 1080)),
                       ) + tuple(FakeStim() for _ in range(9))
            pf.run_session_intro(
                display, "s1", language=language, task=task,
                practice=(lambda: practised.append(True)) if practice else None,
                excitement=excitement,
                familiarisation=((lambda: tried.append(True))
                                 if familiarisation else None))
            pages = pf.intro_pages(task, language, practice=practice,
                                   excitement=excitement,
                                   familiarisation=familiarisation)
        sys.modules.pop("pleasure_experiments.pilot.code.common.psychopy_fun", None)
        pages_shown = [int(c[1].split()[1]) for c in contexts]
        return pages_shown, practised, drawn, pages

    def test_pages_in_order_practice_on_the_keys_page_then_start(self):
        shown, practised, drawn, pages = self.run_intro(
            ["right", "return", "right", "space"])
        self.assertEqual(shown, [1, 2, 3, 4])
        self.assertEqual(practised, [True])
        self.assertEqual(len(pages), 4)
        self.assertIn("condom", pages[0])
        self.assertIn("clitoris", pages[0])
        self.assertIn("PLEASURABLE", pages[1])
        self.assertIn("DOWN", pages[2])
        self.assertIn("practice of these keys", pages[2])
        self.assertIn("stop the experiment at any moment", pages[3])
        self.assertIn("ready to start", pages[3])
        self.assertIn("how sexually excited", pages[3])
        # footer: no "back" on the first page, "start" on the last one
        self.assertIn("start the practice", drawn)
        self.assertIn("start", drawn)

    def test_back_and_forth_rereads_without_repeating_the_practice(self):
        keys = ["right", "left", "left", "right", "right",   # 1 2 1 1 2 3
                "right",                                      # practice -> 4
                "left", "left", "right", "right",             # 3 2 3 4
                "return"]
        shown, practised, _, _ = self.run_intro(keys)
        self.assertEqual(shown, [1, 2, 1, 1, 2, 3, 4, 3, 2, 3, 4])
        self.assertEqual(practised, [True])

    def test_without_practice_or_excitement_nothing_is_announced(self):
        shown, practised, _, pages = self.run_intro(
            ["right"] * 4, task="experiment", practice=False, excitement=False)
        self.assertEqual(shown, [1, 2, 3, 4])
        self.assertEqual(practised, [])
        self.assertNotIn("practice", pages[2])
        self.assertNotIn("excited", pages[3])
        self.assertIn("annoying or painful", pages[1])

    def test_italian_pages(self):
        _, _, _, pages = self.run_intro(["right"] * 4, task="experiment",
                                        language="it")
        self.assertIn("preservativo", pages[0])
        self.assertIn("fastidiose o dolorose", pages[1])
        self.assertIn("SINISTRA", pages[2])
        self.assertIn("in qualsiasi momento", pages[3])

    def test_familiarisation_pages_and_vibrator_test(self):
        tried = []
        # welcome, place, try (-> familiarisation), task, keys (-> practice),
        # ready
        shown, practised, drawn, pages = self.run_intro(
            ["right"] * 6, task="experiment", familiarisation=True,
            tried=tried)
        self.assertEqual(shown, [1, 2, 3, 4, 5, 6])
        self.assertEqual(tried, [True])
        self.assertEqual(practised, [True])
        self.assertEqual(len(pages), 6)
        self.assertIn("condom", pages[0])
        self.assertNotIn("clitoris", pages[0])  # placing: next page
        self.assertIn("yoga block", pages[1])
        self.assertIn("SPACE", pages[2])
        self.assertIn("DOWN", pages[4])
        self.assertIn("try the vibrator", drawn)

    def test_going_back_does_not_repeat_the_vibrator_test(self):
        tried = []
        keys = ["right", "right", "right",   # 1 2 3 (try) -> 4
                "left", "right",             # 3 -> 4 again, no new test
                "right", "right", "right"]   # 5 (practice) 6 end
        shown, _, _, _ = self.run_intro(keys, task="experiment",
                                        familiarisation=True, tried=tried)
        self.assertEqual(shown, [1, 2, 3, 4, 3, 4, 5, 6])
        self.assertEqual(tried, [True])

    def test_italian_familiarisation_pages(self):
        _, _, _, pages = self.run_intro(["right"] * 6, task="experiment",
                                        language="it", familiarisation=True)
        self.assertIn("preservativo", pages[0])
        self.assertIn("testina", pages[1])
        self.assertIn("BARRA SPAZIATRICE", pages[2])

    def test_pilot_vas_practice_does_not_say_from_now_on(self):
        drawn, contexts = [], []
        keys = ["return",                       # intro
                "right", "up", "return",        # strong: 1
                "right", "right", "up", "return",  # faint: 2 -> correct
                "return"]
        modules, FakeStim = _load_psychopy_fun(keys, drawn, contexts)

        class Scale:
            def reset(self):
                pass

            def setRating(self, _value):
                pass

            def draw(self):
                pass

        with patch.dict(sys.modules, modules):
            sys.modules.pop("pleasure_experiments.pilot.code.common.psychopy_fun", None)
            pf = importlib.import_module("pleasure_experiments.pilot.code.common.psychopy_fun")
            display = (types.SimpleNamespace(flip=lambda: None), FakeStim(),
                       FakeStim(), FakeStim(), FakeStim(), FakeStim(),
                       FakeStim(), FakeStim(), Scale(), FakeStim())
            pf.run_vas_practice(display, "s1", language="en", standalone=True)
        sys.modules.pop("pleasure_experiments.pilot.code.common.psychopy_fun", None)
        self.assertEqual(keys, [])
        intro = drawn[0]
        self.assertTrue(intro.startswith("After each Yes/No answer"))
        self.assertFalse(any("From now on" in text for text in drawn))
        self.assertFalse(any("In this part" in text for text in drawn))


if __name__ == "__main__":
    unittest.main()
