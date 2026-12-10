"""Optional free stimulation at the end of the session.

After the last trial the participant is offered to use the vibrator freely
(e.g. to reach an orgasm). They can skip it. If they accept, they control the
intensity on a scale like the VAS: LEFT = less, RIGHT = more, and holding the
key keeps it sliding (every key event, including the keyboard's auto-repeat,
moves 1/steps_to_maximum of the range; the VAS moves 1/100, so the default 150
is a bit slower), from off up to maximum_intensity. They take all the time
they need, press O when an orgasm starts and S when it is over, and ENTER (or
E) to finish. While sliding, the device gets at most one command every
COMMAND_INTERVAL seconds; the final value is always sent. The vibrator starts off and is always switched off at
the end, also if the session is aborted.

Saved in data/sub-<ID>/experiment/:
    sub-<ID>_free_stimulation.csv   every event with its clock time:
                                    offered / declined / started / intensity /
                                    orgasm_start / orgasm_end / finished
    sub-<ID>_orgasm_events.csv      one row per orgasm (phase "free
                                    stimulation"), as for orgasms in the trials
"""
import time
from datetime import datetime

from . import session_settings
from .pleasure_outputs import append_csv, now_iso, participant_output_dir

PHASE = "free stimulation"
COMMAND_INTERVAL = 0.1  # s between device commands while the intensity slides
FIELDS = ["timestamp", "subject", "event", "intensity", "elapsed_s"]


def _wait_for(event, keys):
    """Keys pressed, lower case (blocks)."""
    return {str(key).lower() for key in event.waitKeys(keyList=keys) or []}


def run_free_stimulation(display, subject, language="en", simulate_device=False):
    """Offer, then run, the free stimulation. Returns a summary dict, or None
    when disabled. Skipping is recorded as 'declined'."""
    settings = session_settings.free_stimulation
    if not settings["enabled"]:
        return None

    from psychopy import event, visual

    from . import repeat_vibration
    from .display import as_display
    from .participant_controls import ORGASM_FIELDS
    from .psychopy_fun import (
        TEXT_COLOR,
        VAS_MARKER_COLOR,
        KeyRow,
        _scaled_font_size,
        font_type,
        fontsize,
        participant_text,
    )

    display = as_display(display)
    win = display.win
    folder = participant_output_dir(subject, "experiment")
    log_path = folder / f"sub-{subject}_free_stimulation.csv"
    orgasm_path = folder / f"sub-{subject}_orgasm_events.csv"
    started = None

    def record(name, intensity=""):
        elapsed = ("" if started is None
                   else round((datetime.now() - started).total_seconds(), 3))
        append_csv(log_path, FIELDS, {"timestamp": now_iso(), "subject": subject,
                                      "event": name, "intensity": intensity,
                                      "elapsed_s": elapsed})

    def text_stim(text, pos=(0, 0), italic=False):
        return visual.TextStim(
            win, text=text, color=TEXT_COLOR, colorSpace="rgb255",
            height=_scaled_font_size(fontsize), wrapWidth=_scaled_font_size(1700),
            font=font_type, pos=pos, italic=italic)

    # 1. offer: RIGHT = yes, LEFT = no -----------------------------------------
    record("offered")
    offer = text_stim(participant_text("free_offer", language))
    event.clearEvents()
    while True:
        offer.draw()
        win.flip()
        keys = _wait_for(event, ["left", "right", "escape"])
        if keys.intersection({"left", "escape"}):
            record("declined")
            print("Free stimulation: declined.")
            return {"accepted": False}
        if "right" in keys:
            break

    # 2. instructions, ENTER to begin -------------------------------------------
    instructions = text_stim(participant_text("free_instructions", language))
    while True:
        instructions.draw()
        win.flip()
        keys = _wait_for(event, ["return", "space", "escape"])
        if "escape" in keys:
            record("declined")
            return {"accepted": False}
        if keys.intersection({"return", "space"}):
            break

    # 3. participant-controlled vibration ----------------------------------------
    maximum = settings["maximum_intensity"]
    n_steps = settings["steps_to_maximum"]
    level_text = text_stim("", pos=(0, 250))
    scale = visual.Slider(
        win=win, size=(1200, 60), pos=(0, 0), units="pix",
        labels=[participant_text("free_off", language),
                participant_text("free_max", language)],
        ticks=(0, 100), granularity=0, style="rating", color=TEXT_COLOR,
        colorSpace="rgb255", lineColor=TEXT_COLOR,
        labelHeight=_scaled_font_size(fontsize), markerColor=VAS_MARKER_COLOR,
        font=font_type,
    )
    scale.marker.size = (18, 30)
    scale.marker.lineColor = "white"
    scale.marker.lineWidth = 3
    keys_row = KeyRow(
        win,
        [("←", participant_text("free_less", language)),
         ("→", participant_text("free_more", language)),
         ("O", participant_text("free_orgasm_start", language)),
         ("S", participant_text("free_orgasm_end", language))],
        y=-260, height=_scaled_font_size(fontsize - 20), color=TEXT_COLOR,
        font=font_type, spacing=_scaled_font_size(fontsize - 20) * 9,
    )
    status = text_stim(participant_text("free_finish", language), pos=(0, -430),
                       italic=True)

    step_index = 0
    sent_level, last_sent = 0.0, 0.0  # what the device has, and when
    orgasm = None  # open orgasm: {"start": iso, "_start": datetime}
    n_orgasms = 0
    highest = 0.0
    started = datetime.now()
    record("started", 0.0)
    print("Free stimulation: started (vibrator off until the participant "
          "raises the intensity).")
    event.clearEvents()
    try:
        while True:
            level = round(maximum * step_index / n_steps, 3)
            level_text.text = participant_text("free_level", language).format(
                percent=int(round(level * 100)))
            scale.setRating(100 * level / maximum)
            level_text.draw()
            scale.draw()
            keys_row.draw()
            status.draw()
            win.flip()
            pressed = [str(key).lower() for key in event.getKeys(
                keyList=["left", "right", "o", "s", "return", "space", "e",
                         "escape"])]
            keys = set(pressed)
            # like the VAS: one step per key event (auto-repeat included)
            step_index += pressed.count("right") - pressed.count("left")
            step_index = max(0, min(n_steps, step_index))
            level = round(maximum * step_index / n_steps, 3)
            now = time.monotonic()
            if level != sent_level and now - last_sent >= COMMAND_INTERVAL:
                repeat_vibration.set_level(level, simulate_device=simulate_device)
                sent_level, last_sent = level, now
                highest = max(highest, level)
                record("intensity", level)
            if "o" in keys and orgasm is None:
                orgasm = {"start": now_iso(), "_start": datetime.now()}
                n_orgasms += 1
                record("orgasm_start", level)
                print("Free stimulation: orgasm reported (O).")
                status.text = participant_text("free_orgasm_on", language)
            if "s" in keys and orgasm is not None:
                record("orgasm_end", level)
                _write_orgasm(orgasm_path, ORGASM_FIELDS, subject, orgasm, "S pressed")
                orgasm = None
                print("Free stimulation: orgasm over (S).")
                status.text = participant_text("free_orgasm_off", language)
            if keys.intersection({"return", "space", "e", "escape"}):
                break
    finally:
        repeat_vibration.set_level(0, simulate_device=simulate_device)
        if orgasm is not None:  # finished before pressing S
            _write_orgasm(orgasm_path, ORGASM_FIELDS, subject, orgasm,
                          "finished without S")
        record("finished", 0.0)
    duration = (datetime.now() - started).total_seconds()
    print(f"Free stimulation: finished after {duration:.0f} s, "
          f"{n_orgasms} orgasm report(s), highest intensity {highest:.2f}.")
    return {"accepted": True, "duration_s": duration, "orgasms": n_orgasms,
            "highest_intensity": highest}


# ---------------------------------------------------------------------------
# Vibration familiarisation (session intro, before the first trial)
# ---------------------------------------------------------------------------
FAMILIARISATION_PHASE = "vibration familiarisation"
FAMILIARISATION_SECONDS = 120  # cumulative vibration time allowed
FAMILIARISATION_FIELDS = ["timestamp", "subject", "event", "intensity",
                          "elapsed_s", "vibration_s"]


def _format_clock(seconds):
    seconds = max(0, int(round(seconds)))
    return f"{seconds // 60}:{seconds % 60:02d}"


def run_vibration_familiarisation(display, subject, language="en",
                                  simulate_device=False,
                                  limit_s=FAMILIARISATION_SECONDS):
    """The participant tries the vibrator on themselves (session intro).

    Same intensity scale as the free stimulation (0 .. maximum_intensity in
    steps_to_maximum steps; LEFT = less, RIGHT = more, auto-repeat slides).
    The vibrator starts OFF; SPACE turns it on / off. Vibration time is
    cumulative and limited to limit_s (timer below the scale); when it is
    used up the vibrator stops. ENTER continues with the instructions at any
    moment. O / E work as everywhere (the vibrator is switched off first).
    The vibrator is always off at the end, also if the session is aborted.
    Saved in data/sub-<ID>/experiment/sub-<ID>_vibration_familiarisation.csv
    (started / on / off / intensity / time_up / finished)."""
    from psychopy import event, visual

    from . import repeat_vibration
    from .display import as_display
    from .participant_controls import get_participant_controls
    from .psychopy_fun import (
        TEXT_COLOR,
        VAS_MARKER_COLOR,
        KeyRow,
        _scaled_font_size,
        font_type,
        fontsize,
        participant_text,
    )

    settings = session_settings.free_stimulation
    maximum = settings["maximum_intensity"]
    n_steps = settings["steps_to_maximum"]
    display = as_display(display)
    win = display.win
    controls = get_participant_controls(win, subject, language)
    controls.set_context(FAMILIARISATION_PHASE, "")
    folder = participant_output_dir(subject, "experiment")
    log_path = folder / f"sub-{subject}_vibration_familiarisation.csv"
    started = datetime.now()
    used = 0.0  # cumulative seconds with the vibrator on (level > 0)

    def record(name, intensity=""):
        append_csv(log_path, FAMILIARISATION_FIELDS, {
            "timestamp": now_iso(), "subject": subject, "event": name,
            "intensity": intensity,
            "elapsed_s": round((datetime.now() - started).total_seconds(), 3),
            "vibration_s": round(used, 3)})

    def text_stim(text, pos=(0, 0), italic=False):
        return visual.TextStim(
            win, text=text, color=TEXT_COLOR, colorSpace="rgb255",
            height=_scaled_font_size(fontsize), wrapWidth=_scaled_font_size(1700),
            font=font_type, pos=pos, italic=italic)

    level_text = text_stim("", pos=(0, 250))
    scale = visual.Slider(
        win=win, size=(1200, 60), pos=(0, 0), units="pix",
        labels=[participant_text("free_off", language),
                participant_text("free_max", language)],
        ticks=(0, 100), granularity=0, style="rating", color=TEXT_COLOR,
        colorSpace="rgb255", lineColor=TEXT_COLOR,
        labelHeight=_scaled_font_size(fontsize), markerColor=VAS_MARKER_COLOR,
        font=font_type,
    )
    scale.marker.size = (18, 30)
    scale.marker.lineColor = "white"
    scale.marker.lineWidth = 3
    keys_row = KeyRow(
        win,
        [("←", participant_text("free_less", language)),
         ("→", participant_text("free_more", language)),
         (participant_text("try_space_key", language),
          participant_text("try_toggle", language))],
        y=-200, height=_scaled_font_size(fontsize - 20), color=TEXT_COLOR,
        font=font_type, spacing=_scaled_font_size(fontsize - 20) * 9,
    )
    timer_text = text_stim("", pos=(0, -330))
    status = text_stim(participant_text("try_continue", language),
                       pos=(0, -440), italic=True)

    step_index = 0
    switched_on = False      # SPACE state (starts off)
    sent_level, last_sent = 0.0, 0.0
    time_up = False
    record("started", 0.0)
    print(f"Vibration familiarisation: started (off; up to {limit_s:.0f} s "
          "of vibration).")
    event.clearEvents()
    last_tick = time.monotonic()
    try:
        while True:
            now = time.monotonic()
            if switched_on and sent_level > 0:
                used += now - last_tick
            last_tick = now
            if not time_up and used >= limit_s:
                time_up, switched_on = True, False
                record("time_up", sent_level)
                print("Vibration familiarisation: time is up.")
                status.text = participant_text("try_time_up", language)

            level = round(maximum * step_index / n_steps, 3)
            state = participant_text("try_on" if switched_on else "try_off",
                                     language)
            level_text.text = participant_text("try_level", language).format(
                percent=int(round(level * 100)), state=state)
            scale.setRating(100 * level / maximum)
            timer_text.text = participant_text("try_timer", language).format(
                time=_format_clock(limit_s - used))
            for stim in (level_text, scale, keys_row, timer_text, status):
                stim.draw()
            controls.draw()
            win.flip()

            pressed = [str(key).lower() for key in event.getKeys(
                keyList=["left", "right", "space", "return", "o", "e",
                         "escape"])]
            keys = set(pressed)
            step_index += pressed.count("right") - pressed.count("left")
            step_index = max(0, min(n_steps, step_index))
            if pressed.count("space") % 2 and not time_up:
                switched_on = not switched_on
                record("on" if switched_on else "off",
                       round(maximum * step_index / n_steps, 3))
            if keys.intersection({"o", "e", "escape"}):
                # vibrator off before any pause / quit question
                repeat_vibration.set_level(0, simulate_device=simulate_device)
                sent_level, switched_on = 0.0, False
                controls.process_keys(pressed, fixation=display.fixation)
                controls.set_context(FAMILIARISATION_PHASE, "")
                last_tick = time.monotonic()
                continue
            if "return" in keys:
                break
            wanted = (round(maximum * step_index / n_steps, 3)
                      if switched_on else 0.0)
            now = time.monotonic()
            if wanted != sent_level and (
                    wanted == 0 or now - last_sent >= COMMAND_INTERVAL):
                repeat_vibration.set_level(wanted, simulate_device=simulate_device)
                sent_level, last_sent = wanted, now
                record("intensity", wanted)
    finally:
        repeat_vibration.set_level(0, simulate_device=simulate_device)
        record("finished", 0.0)
    print(f"Vibration familiarisation: finished after {used:.0f} s of "
          "vibration.")
    return {"vibration_s": used, "time_up": time_up}


def _write_orgasm(path, fields, subject, orgasm, outcome):
    end = datetime.now()
    append_csv(path, fields, {
        "subject": subject, "phase": PHASE, "trial": "",
        "orgasm_start": orgasm["start"], "orgasm_end": end.isoformat(timespec="milliseconds"),
        "duration_s": round((end - orgasm["_start"]).total_seconds(), 3),
        "decision_time": "", "outcome": outcome,
    })
