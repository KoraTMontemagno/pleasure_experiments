"""Duration x intensity pilot.

Same participant screens, response keys and timing principles as the final
pleasure experiment (pleasure_pipeline.run_final_experiment_stage), but with
fixed stimuli instead of thresholded ones: every combination of the configured
intensities and stimulus durations (default 3 x 3 = 9 conditions), 10 trials
each, fully interleaved.

Session flow
    intro pages (welcome + vibrator, task, keys -> response-key practice
    (Yes / No / painful, E, O) + pleasure-VAS practice, "you can stop at any
    time") -> first excitement VAS -> habituation (default 5 trials)
    -> main trials (excitement VAS + reposition screen every n trials,
       experimenter break every m trials) -> last excitement VAS -> end screen

Every trial: fixation, pre-stimulus jitter, vibration (intensity, duration of
that condition), post-stimulus jitter, ← No / Yes → / ↓ painful, pleasure VAS
(skipped and saved as 0 after "No"), minimum trial length min_ISI ± ISI_jitter.

Outputs (data/sub-<ID>/experiment/):
    sub-<ID>_duration_pilot_planned_order.csv
    sub-<ID>_duration_pilot_habituation_trials.csv
    sub-<ID>_duration_pilot_trials.csv
    sub-<ID>_duration_pilot_summary.json
    sub-<ID>_duration_pilot_results.png
plus the shared per-stimulus timing, excitement, participant-event and orgasm
files written by run_trial / check_arousal / the participant controls.
"""

import csv
from datetime import datetime
import itertools
import json
import math
import random

from ..common.display import as_display
from ..common.pleasure_outputs import (
    log_trial,
    participant_output_dir,
    write_planned_order,
)


PHASE_HABITUATION = "duration pilot habituation"
PHASE_MAIN = "duration pilot"
# Never more than this many trials in a row at the same intensity (or the
# same duration), so the levels are genuinely interleaved.
MAX_SAME_LEVEL_RUN = 2

TRIAL_FIELDS = [
    "timestamp",
    "subject",
    "phase",
    "trial",
    "block",
    "condition",
    "intensity",
    "stim_duration",
    "response",
    "marker_position",
    "intensity_rating",
    "vas_auto_zero",
    "orgasm_reports",
    "wait_time",
    "response_jitter",
    "trial_start_time",
    "trial_end_time",
    "min_trial_duration",
    "trial_duration",
]
PLANNED_FIELDS = ["phase", "trial", "block", "condition", "intensity",
                  "stim_duration"]


# --------------------------------------------------------------------------
# Conditions and trial order (pure functions, testable without PsychoPy)
# --------------------------------------------------------------------------

def condition_label(intensity, duration):
    return f"I{intensity:g}_D{duration:g}s"


def make_conditions(intensities, durations):
    """All intensity x duration combinations as (intensity, duration)."""
    intensities = [float(value) for value in intensities]
    durations = [float(value) for value in durations]
    if not intensities or not durations:
        raise ValueError("At least one intensity and one duration are required.")
    if len(set(intensities)) != len(intensities):
        raise ValueError("Intensities must be distinct.")
    if len(set(durations)) != len(durations):
        raise ValueError("Durations must be distinct.")
    for intensity in intensities:
        if not (math.isfinite(intensity) and 0 < intensity <= 1):
            raise ValueError(f"Intensity {intensity} must be in (0, 1].")
    for duration in durations:
        if not (math.isfinite(duration) and duration > 0):
            raise ValueError(f"Duration {duration} must be a positive number.")
    return list(itertools.product(intensities, durations))


def _longest_run(values):
    longest = current = 0
    previous = object()
    for value in values:
        current = current + 1 if value == previous else 1
        longest = max(longest, current)
        previous = value
    return longest


def _well_interleaved(sequence, max_run=MAX_SAME_LEVEL_RUN):
    """No condition twice in a row, and no more than max_run trials in a row
    at the same intensity or at the same duration."""
    if any(a == b for a, b in zip(sequence, sequence[1:])):
        return False
    return (
        _longest_run([intensity for intensity, _ in sequence]) <= max_run
        and _longest_run([duration for _, duration in sequence]) <= max_run
    )


def interleaved_condition_order(conditions, repetitions, rng, max_run=MAX_SAME_LEVEL_RUN,
                                max_attempts=10000):
    """Blocks of one trial per condition, each block shuffled.

    Every condition appears once per block (so the conditions are balanced
    over time), and the whole sequence, across block boundaries too, has no
    immediate condition repeats and no more than max_run consecutive trials
    at the same intensity or duration. Returns a list of (block, condition).
    """
    if repetitions < 1:
        raise ValueError("trials_per_condition must be a positive integer.")
    conditions = list(conditions)
    order = []
    for block in range(1, repetitions + 1):
        candidate = list(conditions)
        for _ in range(max_attempts):
            rng.shuffle(candidate)
            # check the block together with the end of the previous one
            tail = [condition for _, condition in order[-max_run:]]
            if _well_interleaved(tail + candidate, max_run):
                break
        else:
            raise RuntimeError(
                "Could not build an interleaved block; relax max_run or add "
                "more levels."
            )
        order.extend((block, condition) for condition in candidate)
    return order


def habituation_conditions(conditions, n_trials, rng, max_attempts=10000):
    """n_trials distinct conditions (with repeats only if n_trials exceeds the
    number of conditions), covering every intensity and every duration when
    n_trials allows it, in an interleaved order."""
    if n_trials < 0:
        raise ValueError("habituation_trials must be >= 0.")
    if n_trials == 0:
        return []
    intensities = {intensity for intensity, _ in conditions}
    durations = {duration for _, duration in conditions}
    need_all = n_trials >= max(len(intensities), len(durations))
    pool = list(conditions) * math.ceil(n_trials / len(conditions))
    for _ in range(max_attempts):
        chosen = rng.sample(pool, n_trials)
        covers = (
            {intensity for intensity, _ in chosen} == intensities
            and {duration for _, duration in chosen} == durations
        )
        if (covers or not need_all) and _well_interleaved(chosen):
            return chosen
    raise RuntimeError("Could not select the habituation conditions.")


# --------------------------------------------------------------------------
# Saving and plotting
# --------------------------------------------------------------------------

def _output_path(subject, suffix):
    output_dir = participant_output_dir(subject, "experiment")
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir / f"sub-{subject}_duration_pilot_{suffix}"


def _write_csv(path, fieldnames, rows):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames,
                                extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _write_planned_orders(subject, habituation, main_order):
    rows = [
        {"phase": PHASE_HABITUATION, "trial": trial, "block": "",
         "condition": condition_label(*condition), "intensity": condition[0],
         "stim_duration": condition[1]}
        for trial, condition in enumerate(habituation, start=1)
    ] + [
        {"phase": PHASE_MAIN, "trial": trial, "block": block,
         "condition": condition_label(*condition), "intensity": condition[0],
         "stim_duration": condition[1]}
        for trial, (block, condition) in enumerate(main_order, start=1)
    ]
    path = _output_path(subject, "planned_order.csv")
    _write_csv(path, PLANNED_FIELDS, rows)
    # Also in the shared planned-order file read by the experimenter monitor
    # (intensity only; the duration is in the pilot file above).
    write_planned_order(subject, PHASE_HABITUATION,
                        [intensity for intensity, _ in habituation])
    write_planned_order(subject, PHASE_MAIN,
                        [intensity for _, (intensity, _) in main_order])
    return path


def plot_duration_pilot(records, output_path, intensities, durations):
    """Two panels: mean pleasure VAS and proportion of "Yes" by intensity,
    one line per stimulus duration (error bars: SEM / binomial SE).
    Painful responses (↓) are counted in the title, not in the proportions."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    figure, (vas_axis, yes_axis) = plt.subplots(1, 2, figsize=(12, 5))
    n_painful = sum(1 for record in records if record["response"] == 1000)
    for duration in durations:
        vas_means, vas_sems, yes_props, yes_ses = [], [], [], []
        for intensity in intensities:
            cell = [
                record for record in records
                if math.isclose(record["intensity"], intensity)
                and math.isclose(record["stim_duration"], duration)
            ]
            ratings = [float(record["intensity_rating"]) for record in cell
                       if record.get("intensity_rating") is not None]
            answered = [record for record in cell if record["response"] in (0, 1)]
            mean = sum(ratings) / len(ratings) if ratings else math.nan
            sem = math.nan
            if len(ratings) > 1:
                variance = sum((r - mean) ** 2 for r in ratings) / (len(ratings) - 1)
                sem = math.sqrt(variance / len(ratings))
            prop = (sum(record["response"] for record in answered) / len(answered)
                    if answered else math.nan)
            se = (math.sqrt(prop * (1 - prop) / len(answered))
                  if answered else math.nan)
            vas_means.append(mean)
            vas_sems.append(sem)
            yes_props.append(prop)
            yes_ses.append(se)
        label = f"{duration:g} s"
        vas_axis.errorbar(intensities, vas_means, yerr=vas_sems, marker="o",
                          capsize=4, label=label)
        yes_axis.errorbar(intensities, yes_props, yerr=yes_ses, marker="o",
                          capsize=4, label=label)

    vas_axis.set(xlabel="Vibration intensity", ylim=(0, 100),
                 ylabel="Pleasure VAS (mean ± SEM)", xticks=list(intensities),
                 title="Pleasure VAS")
    yes_axis.set(xlabel="Vibration intensity", ylim=(-0.05, 1.05),
                 ylabel='P("Yes, pleasurable")', xticks=list(intensities),
                 title="Binary pleasure response")
    for axis in (vas_axis, yes_axis):
        axis.grid(alpha=0.2)
        axis.legend(title="Stimulus duration")
    figure.suptitle(
        f"Duration pilot: {len(records)} trials, {n_painful} reported painful"
    )
    figure.tight_layout()
    figure.savefig(output_path, dpi=300)
    plt.close(figure)
    return output_path


# --------------------------------------------------------------------------
# Running the session
# --------------------------------------------------------------------------

def _run_one(display, subject, phase, trial_number, total, block, condition,
             settings):
    from ..common.stimulation_utils import run_trial

    intensity, duration = condition
    trial = run_trial(
        vibr=intensity,
        display=display,
        stim_duration=duration,
        jitter_wait=settings["jitter_wait"],
        jitter_response=settings["jitter_response"],
        min_isi=settings["min_isi"],
        isi_jitter=settings["isi_jitter"],
        simulate_device=settings["simulate_device"],
        response_mode="pleasure",
        collect_intensity_rating=True,
        subject=subject,
        participant_phase=phase,
        trial_number=trial_number,
        language=settings["language"],
    )
    log_trial(
        "Pilot habituation" if phase == PHASE_HABITUATION else "Duration pilot",
        trial_number,
        total,
        intensity,
        trial["response"],
        trial.get("intensity_rating"),
        note=f"{duration:g} s",
        duration=trial.get("trial_duration"),
    )
    return {
        "timestamp": datetime.now().isoformat(timespec="milliseconds"),
        "subject": subject,
        "phase": phase,
        "trial": trial_number,
        "block": block,
        "condition": condition_label(intensity, duration),
        "intensity": intensity,
        "stim_duration": duration,
        **trial,
    }


def run_duration_pilot(
    subject,
    intensities,
    durations,
    trials_per_condition,
    habituation_trials,
    jitter_wait,
    jitter_response,
    min_isi=10.0,
    isi_jitter=0.0,
    simulate_device=False,
    seed=None,
    language="en",
    automatic_mode=False,
    practice=True,
    arousal_every=0,
    break_interval=10,
    display=None,
):
    """Run the whole pilot session. Returns the main-trial records (possibly
    fewer than planned if the participant or experimenter stopped)."""
    if not isinstance(break_interval, int) or isinstance(break_interval, bool) \
            or break_interval < 0:
        raise ValueError("break_interval must be a non-negative integer.")

    conditions = make_conditions(intensities, durations)
    intensities = sorted({intensity for intensity, _ in conditions})
    durations = sorted({duration for _, duration in conditions})
    rng = random.Random(seed)
    habituation = habituation_conditions(conditions, habituation_trials, rng)
    main_order = interleaved_condition_order(conditions, trials_per_condition, rng)
    n_main = len(main_order)
    planned_path = _write_planned_orders(subject, habituation, main_order)

    settings = {
        "jitter_wait": jitter_wait,
        "jitter_response": jitter_response,
        "min_isi": min_isi,
        "isi_jitter": isi_jitter,
        "simulate_device": simulate_device,
        "language": language,
    }
    habituation_path = _output_path(subject, "habituation_trials.csv")
    trials_path = _output_path(subject, "trials.csv")
    summary_path = _output_path(subject, "summary.json")
    summary = {
        "subject": subject,
        "started": datetime.now().isoformat(timespec="seconds"),
        "intensities": intensities,
        "durations": durations,
        "trials_per_condition": trials_per_condition,
        "n_main_trials": n_main,
        "habituation_trials": habituation_trials,
        "habituation_conditions": [condition_label(*c) for c in habituation],
        "jitter_wait": jitter_wait,
        "jitter_response": jitter_response,
        "min_isi": min_isi,
        "isi_jitter": isi_jitter,
        "arousal_every_n_trials": arousal_every,
        "break_interval": break_interval,
        "random_seed": seed,
        "simulate_device": simulate_device,
        "planned_order": str(planned_path),
        "completed": False,
    }

    def save_summary(**updates):
        summary.update(updates)
        with summary_path.open("w", encoding="utf-8") as handle:
            json.dump(summary, handle, indent=2)

    save_summary()
    print(
        f"\nDuration pilot: {len(conditions)} conditions "
        f"({len(intensities)} intensities x {len(durations)} durations), "
        f"{trials_per_condition} trials each = {n_main} trials, "
        f"after {len(habituation)} habituation trials."
    )

    habituation_records, records = [], []
    owns_display = display is None
    win = None
    try:
        from ..common.psychopy_fun import (
            participant_text,
            psycho_stuff,
            run_participant_practice,
            run_session_intro,
            run_vas_practice,
            show_break_review,
        )
        from ..common.stimulation_utils import check_arousal, show_finished

        if display is None:
            display = psycho_stuff(language=language)
        display = as_display(display)
        win = display.win
        display.quality_question.text = participant_text("pleasure_question",
                                                         language)

        def run_practice():
            run_participant_practice(display, subject, language=language,
                                     mode="pleasure", standalone=True)
            run_vas_practice(display, subject, language=language,
                             standalone=True)

        run_session_intro(display, subject, language=language, task="pilot",
                          practice=run_practice if practice else None,
                          excitement=bool(arousal_every),
                          phase=f"{PHASE_MAIN} instructions")
        # first question of the session: excitement VAS (if enabled), then
        # the screen to reposition the vibrator on the clitoris
        start_rated = check_arousal(display, subject, language, PHASE_MAIN, 0,
                                    n_main, arousal_every) is not None

        # Habituation: same trials as the main ones, saved separately.
        print(f"\nHabituation: {len(habituation)} trials")
        for trial_number, condition in enumerate(habituation, start=1):
            habituation_records.append(_run_one(
                display, subject, PHASE_HABITUATION, trial_number,
                len(habituation), "", condition, settings))
            _write_csv(habituation_path, TRIAL_FIELDS, habituation_records)

        print(f"\nMain trials: {n_main}")
        for trial_number, (block, condition) in enumerate(main_order, start=1):
            # excitement VAS + reposition screen every n trials (the start
            # rating was asked right after the instructions)
            if not (trial_number == 1 and start_rated):
                check_arousal(display, subject, language, PHASE_MAIN,
                              trial_number - 1, n_main, arousal_every)
            records.append(_run_one(
                display, subject, PHASE_MAIN, trial_number, n_main, block,
                condition, settings))
            _write_csv(trials_path, TRIAL_FIELDS, records)

            if (break_interval > 0 and trial_number % break_interval == 0
                    and trial_number < n_main):
                accepted, _ = show_break_review(
                    win,
                    title="Break",
                    message=f"{trial_number}/{n_main} pilot trials done.",
                    language=language,
                    automatic_mode=automatic_mode,
                    subject=subject,
                    phase=PHASE_MAIN,
                    trial_number=trial_number,
                    kind="rest",  # timed rest break (30 s - 3 min)
                )
                if not accepted:
                    raise KeyboardInterrupt("Aborted during the duration pilot.")

        # last excitement rating (nothing follows: no reposition screen)
        check_arousal(display, subject, language, PHASE_MAIN, n_main, n_main,
                      arousal_every, reposition=False)
        # optional free stimulation (if enabled), then the end screen
        show_finished(display, language, subject=subject,
                      simulate_device=simulate_device)
    except KeyboardInterrupt as exc:
        print(f"\n{exc}")
    finally:
        if owns_display and win is not None:
            win.close()
        save_summary(
            finished=datetime.now().isoformat(timespec="seconds"),
            completed=len(records) == n_main,
            n_habituation_done=len(habituation_records),
            n_main_done=len(records),
            n_painful_main=sum(1 for r in records if r["response"] == 1000),
            habituation_log=str(habituation_path),
            trial_log=str(trials_path),
        )

    print(f"Duration pilot trial log: {trials_path}")
    if records:
        try:
            plot_path = plot_duration_pilot(
                records, _output_path(subject, "results.png"),
                intensities, durations)
            print(f"Duration pilot plot: {plot_path}")
        except Exception as exc:  # noqa: BLE001 - never lose the session over a plot
            print(f"Could not save the duration pilot plot: {exc!r}")
    return records
