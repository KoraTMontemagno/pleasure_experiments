"""Validation and final experiment of the pleasure pipeline.

Validation of the final intensities, post-validation habituation, the final
pleasure trials, and run_pleasure_pipeline, which runs every stage in order
(the threshold stages are in code/threshold/threshold_stages.py).
"""
import numpy as np
import csv
from datetime import datetime
import math
from pathlib import Path
import random

from ..common.display import as_display
from ..common.pipeline_state import (  # noqa: F401 (_summary_path re-exported)
    _create_display,
    _load_summary,
    _save_summary,
    _summary_path,
    load_or_ask,
)
from ..common.experiment_progress import (
    format_levels_prompt,
    parse_levels,
)
from ..common.pleasure_outputs import (
    log_trial,
    write_planned_order,
    participant_output_dir,
    plot_response_summary,
    plot_vas_by_intensity,
)
from ..threshold.threshold_stages import (
    FALLBACK_CEILING,
    automatic_ceiling,
    run_annoyance_stage,
    run_pleasure_threshold_stage,
)


MAX_VALIDATION_RUNS = 3
# Distance between adjacent validation/final levels (low-medium, medium-high)
MIN_LEVEL_STEP = 0.1
MAX_LEVEL_STEP = 0.2


def _check_level_spacing(levels):
    """Adjacent levels must be MIN_LEVEL_STEP..MAX_LEVEL_STEP apart."""
    for lower, upper in zip(levels, levels[1:]):
        step = upper - lower
        if not MIN_LEVEL_STEP - 1e-9 <= step <= MAX_LEVEL_STEP + 1e-9:
            raise ValueError(
                f"Validation levels {levels} are {step:.3f} apart; adjacent "
                f"levels must be {MIN_LEVEL_STEP}-{MAX_LEVEL_STEP} apart."
            )
    return levels


def select_initial_validation_levels(
    pain_threshold,
    pleasure_threshold,
    minimum_allowed,
    maximum_allowed,
    safe_ceiling,
    adjustment_step,
):
    values = (
        pain_threshold,
        pleasure_threshold,
        minimum_allowed,
        maximum_allowed,
        safe_ceiling,
        adjustment_step,
    )
    if not all(math.isfinite(value) for value in values):
        raise ValueError("Validation thresholds and bounds must be finite.")
    if adjustment_step <= 0:
        raise ValueError("validation_adjustment_step must be positive.")
    if pain_threshold < 0.2:
        raise ValueError(
            "Estimated pain threshold is below 0.2; the participant is "
            "excluded from the pleasure stages."
        )
    if pain_threshold < 0.4:
        levels = (0.1, 0.2, 0.3)
        if minimum_allowed > levels[0] or maximum_allowed < levels[-1]:
            raise ValueError(
                "The 0.1/0.2/0.3 validation levels are outside the configured "
                "device intensity range."
            )
        return levels

    target_maximum = 0.5 if pain_threshold <= 0.5 else safe_ceiling
    target_maximum = min(target_maximum, maximum_allowed)
    if target_maximum <= minimum_allowed + 2 * adjustment_step:
        raise ValueError(
            "The selected maximum does not leave room for three distinct "
            "validation levels with the configured minimum step."
        )

    lowest_middle = (target_maximum + minimum_allowed) / 2
    highest_middle = target_maximum - adjustment_step
    middle = min(max(pleasure_threshold, lowest_middle), highest_middle)
    step = target_maximum - middle
    if step > MAX_LEVEL_STEP:
        # Levels at most MAX_LEVEL_STEP apart: keep that spacing and centre it
        # as close to the pleasure threshold as the range allows.
        step = MAX_LEVEL_STEP
        middle = min(max(pleasure_threshold, minimum_allowed + step),
                     target_maximum - step)
        target_maximum = middle + step
    minimum = middle - step
    minimum, middle, target_maximum = (
        round(value, 10) for value in (minimum, middle, target_maximum)
    )
    if (
        step + 1e-12 < max(adjustment_step, MIN_LEVEL_STEP)
        or minimum < minimum_allowed - 1e-12
    ):
        raise ValueError(
            "Could not select three symmetric validation levels within the "
            "device range."
        )
    return _check_level_spacing(
        tuple(round(value, 10) for value in (minimum, middle, target_maximum)))


def adjust_validation_levels(
    levels,
    painful_counts,
    adjustment_step,
    minimum_allowed,
):
    """Apply the specified pain-response adjustments to a validation range."""
    minimum, threshold, maximum = levels
    threshold_or_minimum_pain = (
        painful_counts.get("minimum", 0) > 0
        or painful_counts.get("threshold", 0) > 0
    )
    maximum_pain_twice = painful_counts.get("maximum", 0) >= 2
    if not threshold_or_minimum_pain and not maximum_pain_twice:
        return None

    if threshold_or_minimum_pain:
        minimum -= adjustment_step
        threshold -= adjustment_step
        maximum -= adjustment_step

    if maximum_pain_twice:
        maximum -= adjustment_step
        if maximum - threshold < adjustment_step:
            threshold = maximum - adjustment_step
        minimum = 2 * threshold - maximum

    levels = tuple(round(value, 10) for value in (minimum, threshold, maximum))
    if levels[0] < minimum_allowed:
        raise ValueError(
            "Pain/annoyance during validation required lowering the intensity "
            "range below the configured device minimum."
        )
    if not levels[0] < levels[1] < levels[2]:
        raise ValueError(
            "Could not keep three ordered validation intensities after "
            "adjusting for painful responses."
        )
    return _check_level_spacing(levels)


def raise_validation_levels(levels, adjustment_step, maximum_allowed):
    """No pain and no pleasure in a validation block: all three levels one
    adjustment_step higher (same spacing). Limited only by the device
    maximum, not the safe ceiling (the pain threshold may rise with
    excitement); the raised levels are always tested in a further block.
    Returns None if the maximum would exceed the device maximum."""
    raised = tuple(round(value + adjustment_step, 10) for value in levels)
    if raised[-1] > maximum_allowed + 1e-9:
        return None
    return raised


def _no_pain_no_pleasure(records, cycle_number):
    """True if no response of this block is painful (1000) or pleasurable
    (1); a missing response counts as not pleasurable."""
    responses = [record["response"] for record in records
                 if record["validation_cycle"] == cycle_number]
    return bool(responses) and not any(
        response in (1, 1000) for response in responses)


def automatic_fallback_intensities(minimum_allowed, maximum_allowed):
    levels = (0.2, 0.3, 0.4)
    if minimum_allowed > levels[0] or maximum_allowed < levels[-1]:
        raise ValueError(
            "Automatic fallback intensities 0.2/0.3/0.4 are outside the "
            "configured device intensity range."
        )
    return levels


def lowest_levels(minimum_allowed, maximum_allowed):
    """The three lowest levels in the device range, MIN_LEVEL_STEP apart
    (evenly spread over the range if it is too narrow for that)."""
    top = minimum_allowed + 2 * MIN_LEVEL_STEP
    if top <= maximum_allowed + 1e-9:
        levels = (minimum_allowed, minimum_allowed + MIN_LEVEL_STEP, top)
    else:
        levels = (minimum_allowed, (minimum_allowed + maximum_allowed) / 2,
                  maximum_allowed)
    return tuple(round(value, 10) for value in levels)


def fallback_validation_levels(pain_threshold, minimum_allowed,
                               maximum_allowed, pain_at_minimum=False):
    """Validation intensities when they cannot be derived from the
    thresholds (threshold not found, range does not fit, ...), so the session
    never stops:
        pain reported at the minimum intensity -> 0.1 / 0.2 / 0.3
        pain threshold below 0.4               -> 0.1 / 0.2 / 0.3
        otherwise (also: no thresholds)        -> 0.2 / 0.3 / 0.4
    A set outside the device range is replaced by lowest_levels. From there
    the validation's pain rules apply (the participant can stop with E).
    Returns (levels, description)."""
    if pain_at_minimum:
        levels, name = (0.1, 0.2, 0.3), "0.1/0.2/0.3 (pain at the minimum intensity)"
    elif pain_threshold is not None and pain_threshold < 0.4:
        levels, name = (0.1, 0.2, 0.3), "0.1/0.2/0.3 (pain threshold below 0.4)"
    else:
        levels, name = (0.2, 0.3, 0.4), "0.2/0.3/0.4"
    if minimum_allowed - 1e-9 <= levels[0] and levels[-1] <= maximum_allowed + 1e-9:
        return levels, name
    return (lowest_levels(minimum_allowed, maximum_allowed),
            f"lowest levels ({name} is outside the device range)")


def pseudorandom_balanced_order(levels, n_trials, seed=None):
    if len(levels) != 3 or len(set(levels)) != 3:
        raise ValueError("Exactly three distinct intensity levels are required.")
    if n_trials < 1 or n_trials % len(levels) != 0:
        raise ValueError("n_trials must be a positive multiple of three.")

    rng = random.Random(seed)
    order = []
    for _ in range(n_trials // len(levels)):
        group = list(levels)
        rng.shuffle(group)
        if order and group[0] == order[-1]:
            group = group[1:] + group[:1]
        order.extend(group)
    return order


def _write_trial_log(path, rows):
    fieldnames = [
        "timestamp",
        "subject",
        "trial",
        "intensity",
        "stimulus_type",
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
        "validation_cycle",
        "validation_intensity",
    ]
    with path.open("w", newline="", encoding="utf-8") as log_file:
        writer = csv.DictWriter(log_file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


LEVEL_NAMES = ("minimum", "threshold", "maximum")


def _run_validation_block(subject, display, levels, cycle_number, first_trial,
                          records, log_path, output_dir, trial_settings,
                          language="en", n_cycles=None):
    """One validation block: minimum, threshold and maximum twice each,
    interleaved (never the same level twice in a row across the two passes).
    Appends to `records`, rewrites the log, saves the block's response plot.
    Returns (painful counts per level name, last trial number). Before the
    first block the participant reads what the validation is for
    ("validation_ready")."""
    from ..common.stimulation_utils import run_trial, show_ready_screen

    if cycle_number == 1:
        show_ready_screen(display, "validation_ready", subject, language,
                          phase="validation")

    first_pass = list(LEVEL_NAMES)
    random.shuffle(first_pass)
    second_pass = first_pass.copy()
    random.shuffle(second_pass)
    while second_pass[0] == first_pass[-1]:
        random.shuffle(second_pass)
    schedule = first_pass + second_pass
    painful_counts = {name: 0 for name in LEVEL_NAMES}
    by_name = dict(zip(LEVEL_NAMES, levels))
    trial_number = first_trial
    label = (f"Validation {cycle_number}/{n_cycles}" if n_cycles
             else f"Validation {cycle_number}")
    for cycle_trial_number, level_name in enumerate(schedule, start=1):
        trial_number += 1
        level = by_name[level_name]
        trial = run_trial(
            vibr=level,
            display=display,
            response_mode="pleasure",
            collect_intensity_rating=False,
            subject=subject,
            participant_phase="validation",
            trial_number=trial_number,
            language=language,
            **trial_settings,
        )
        records.append({
            "timestamp": datetime.now().isoformat(timespec="milliseconds"),
            "subject": subject,
            "trial": trial_number,
            "intensity": level,
            "validation_cycle": cycle_number,
            "validation_intensity": level_name,
            "orgasm_reports": trial.get("orgasm_reports", 0),
            **trial,
        })
        log_trial(label, cycle_trial_number, len(schedule), level,
                  trial["response"], note=level_name,
                  duration=trial.get("trial_duration"))
        _write_trial_log(log_path, records)
        if trial["response"] == 1000:
            painful_counts[level_name] += 1

    plot_response_summary(
        records[-len(schedule):],
        output_dir
        / f"sub-{subject}_pleasure_validation_cycle-{cycle_number:02d}_responses.png",
        f"Validation cycle {cycle_number}: responses by intensity",
    )
    return painful_counts, trial_number


def run_final_intensity_validation(
    subject,
    display,
    minimum_allowed,
    initial_minimum,
    initial_threshold,
    initial_maximum,
    adjustment_step,
    stim_duration,
    jitter_wait,
    jitter_response,
    min_isi=10.0,
    isi_jitter=0.0,
    simulate_device=False,
    language="en",
    automatic_mode=False,
    maximum_allowed=1.0,
    safe_ceiling=None,
):
    """Validate the three final intensities.

    Automatic mode: blocks of six trials; pain lowers the levels by rule
    (adjust_validation_levels), up to MAX_VALIDATION_RUNS blocks. A block
    with no pain and no pleasure raises all levels by adjustment_step
    (raise_validation_levels) and is retested, if a block is left.
    Manual mode: before and after every block the experimenter decides
    (_run_manual_validation): run / repeat a block, change the intensities,
    use the rule's suggestion, continue to the final experiment, or stop;
    the participant sees "just wait a moment" meanwhile.
    """
    if not all(
        math.isfinite(value)
        for value in (
            initial_minimum,
            initial_threshold,
            initial_maximum,
            minimum_allowed,
            adjustment_step,
        )
    ):
        raise ValueError("Validation intensity settings must be finite numbers.")
    if adjustment_step <= 0:
        raise ValueError("validation_adjustment_step must be positive.")
    if not initial_minimum < initial_threshold < initial_maximum:
        raise ValueError(
            "Validation values must satisfy minimum < threshold < maximum."
        )

    display = as_display(display)
    win = display.win
    output_dir = participant_output_dir(subject, "validation")
    output_dir.mkdir(parents=True, exist_ok=True)
    log_path = output_dir / f"sub-{subject}_pleasure_validation_trials.csv"
    trial_settings = dict(
        stim_duration=stim_duration, jitter_wait=jitter_wait,
        jitter_response=jitter_response, min_isi=min_isi,
        isi_jitter=isi_jitter, simulate_device=simulate_device,
    )
    levels = (initial_minimum, initial_threshold, initial_maximum)
    if not automatic_mode:
        return _run_manual_validation(
            subject, display, levels, minimum_allowed, maximum_allowed,
            safe_ceiling, adjustment_step, log_path, output_dir,
            trial_settings, language)

    from ..common.psychopy_fun import show_break_review

    accepted, _ = show_break_review(
        win,
        title="Validation intensities",
        message=(
            "The pleasure threshold, minimum, and maximum will each be "
            "presented twice in an interleaved order. Pain at the minimum "
            "or threshold lowers the full range. The maximum is lowered only "
            "if both maximum presentations are painful. Every adjusted range "
            "is retested from the beginning, up to three runs. If the last run "
            "does not pass, pleasure reported at the threshold or maximum "
            "allows those levels to be retained. A run with no pain and no "
            "pleasure raises all levels by the adjustment step (at most up "
            "to the device maximum) and retests them, if a run is left; "
            "any pain at the raised levels goes back to the previous run's "
            "levels."
        ),
        language=language,
        automatic_mode=automatic_mode,
        subject=subject,
        phase="validation",
    )
    if not accepted:
        return None

    minimum, threshold, maximum = levels
    trial_number = 0
    cycle_number = 0
    records = []
    accepted_by_pleasure = False
    validation_passed = False
    fallback_levels = None  # levels used although the validation failed
    raised_for_no_pleasure = 0
    # levels of the previous (pain-free) block when this block's levels come
    # from a +step raise; pain in the raised block -> back to them
    levels_before_raise = None
    reverted_after_raise = False

    while cycle_number < MAX_VALIDATION_RUNS:
        cycle_number += 1
        painful_counts, trial_number = _run_validation_block(
            subject, display, (minimum, threshold, maximum), cycle_number,
            trial_number, records, log_path, output_dir, trial_settings,
            language, n_cycles=MAX_VALIDATION_RUNS)

        if any(painful_counts.values()) and levels_before_raise is not None:
            # the raise went above what is comfortable: use the previous
            # block's levels (no pain there) and end the validation
            print("Pain after raising the levels: going back to the "
                  f"previous block's {_format_levels(levels_before_raise)}.")
            minimum, threshold, maximum = levels_before_raise
            reverted_after_raise = True
            validation_passed = True
            break
        levels_before_raise = None

        if not any(painful_counts.values()):
            if _no_pain_no_pleasure(records, cycle_number):
                raised = raise_validation_levels(
                    (minimum, threshold, maximum), adjustment_step,
                    maximum_allowed)
                if cycle_number >= MAX_VALIDATION_RUNS:
                    print("No pain and no pleasure in the last validation "
                          "run: keeping these levels (no run left to test "
                          "higher ones).")
                elif raised is None:
                    print("No pain and no pleasure, but raising the levels "
                          "would exceed the device maximum: keeping them.")
                else:
                    print("No pain and no pleasure: raising all levels by "
                          f"{adjustment_step:.3f} to {_format_levels(raised)} "
                          "and validating again.")
                    levels_before_raise = (minimum, threshold, maximum)
                    minimum, threshold, maximum = raised
                    raised_for_no_pleasure += 1
                    continue
            validation_passed = True
            break

        adjustment_failed = False
        try:
            adjusted_levels = adjust_validation_levels(
                (minimum, threshold, maximum),
                painful_counts,
                adjustment_step,
                minimum_allowed,
            )
        except ValueError as exc:
            print(
                f"Validation stopped safely: {exc} "
                "No further validation stimuli will be delivered."
            )
            adjusted_levels = None
            adjustment_failed = True

        pleasure_reported_at_key_level = any(
            record["validation_cycle"] == cycle_number
            and record["validation_intensity"] in ("threshold", "maximum")
            and record["response"] == 1
            for record in records
        )
        final_run = cycle_number >= MAX_VALIDATION_RUNS or adjustment_failed
        if final_run:
            if pleasure_reported_at_key_level:
                accepted_by_pleasure = True
                print(
                    "Validation did not pass, but pleasure was reported at "
                    "the threshold or maximum in the last run. Keeping these "
                    "levels and proceeding."
                )
                break
            # Not passed: continue anyway (the session never stops), with
            # the rule's lower levels if any, else the lowest device levels.
            if adjusted_levels is not None:
                fallback = adjusted_levels
            elif adjustment_failed:
                fallback = min((minimum, threshold, maximum),
                               lowest_levels(minimum_allowed, maximum_allowed),
                               key=lambda levels: levels[-1])
            else:
                fallback = (minimum, threshold, maximum)
            minimum, threshold, maximum = fallback
            fallback_levels = fallback
            print(
                "Validation did not pass and no pleasure was reported at the "
                "threshold or maximum in the last run. Continuing (fallback) "
                "with " + _format_levels(fallback) + "."
            )
            break

        if adjusted_levels is None:
            print(
                "Only one painful response occurred at the maximum; "
                "repeating validation at the same levels."
            )
            continue
        minimum, threshold, maximum = adjusted_levels

    _show_validation_done(display, subject, language)
    return {
        "validated_minimum": minimum,
        "validated_threshold": threshold,
        "validated_maximum": maximum,
        "levels": (minimum, threshold, maximum),
        "trials": records,
        "log_path": str(log_path),
        "validation_passed": validation_passed,
        "accepted_by_pleasure": accepted_by_pleasure,
        "validation_cycles": cycle_number,
        "raised_for_no_pleasure": raised_for_no_pleasure,
        "reverted_after_raise": reverted_after_raise,
        "validation_mode": "automatic",
        "failed_validation_fallback": (
            None if fallback_levels is None else list(fallback_levels)),
    }


def _show_validation_done(display, subject, language):
    """After the validation: in an EEG session the experimenter would come
    in now; here the participant continues on their own if all is fine
    ("validation_done", SPACE to continue)."""
    from ..common.stimulation_utils import show_ready_screen

    show_ready_screen(display, "validation_done", subject, language,
                      phase="validation end")


def _format_levels(levels):
    return " / ".join(f"{level:.3f}" for level in levels)


def _block_summary(records, cycle_number):
    """'minimum 0.200: Yes 1, No 1, Painful 0' lines for one block."""
    lines = []
    for name in LEVEL_NAMES:
        rows = [r for r in records if r["validation_cycle"] == cycle_number
                and r["validation_intensity"] == name]
        if not rows:
            continue
        counts = {code: sum(r["response"] == code for r in rows)
                  for code in (1, 0, 1000)}
        lines.append(f"  {name:<9} {float(rows[0]['intensity']):.3f}: "
                     f"Yes {counts[1]}, No {counts[0]}, Painful {counts[1000]}")
    return lines


def _ask_levels(current, lowest, highest, safe_ceiling, what="validation"):
    """Experimenter enters three intensities (ENTER keeps the current ones;
    with current=None, Q stops). They must increase and stay within the
    device range; a maximum above the safe ceiling needs a confirmation;
    unusual spacing is only reported."""
    while True:
        raw = input(format_levels_prompt(current, lowest, highest, what)).strip()
        if not raw and current is not None:
            return current
        if current is None and raw.lower() in {"q", "quit", "stop"}:
            raise SystemExit(f"Stopped: no {what} intensities entered.")
        try:
            levels = parse_levels(raw)
        except ValueError as exc:
            print(exc)
            continue
        if not all(math.isfinite(v) and lowest <= v <= highest for v in levels):
            print(f"Every intensity must be between {lowest:.3f} and {highest:.3f}.")
            continue
        if not levels[0] < levels[1] < levels[2]:
            print("The intensities must increase: minimum < threshold < maximum.")
            continue
        try:
            _check_level_spacing(levels)
        except ValueError as exc:
            print(f"Note: {exc}")
        if safe_ceiling is not None and levels[2] > safe_ceiling + 1e-9:
            answer = input(
                f"The maximum {levels[2]:.3f} is above the safe ceiling "
                f"{safe_ceiling:.3f}. Use these intensities anyway? [y/n]: "
            ).strip().lower()
            if answer not in {"y", "yes"}:
                continue
        return levels


def _run_manual_validation(subject, display, levels, minimum_allowed,
                           maximum_allowed, safe_ceiling, adjustment_step,
                           log_path, output_dir, trial_settings, language):
    """Manual mode: the experimenter decides before and after every block."""
    from ..common.psychopy_fun import ask_experimenter_choice, show_wait_screen

    records, decisions = [], []
    cycle_number = trial_number = 0
    block_levels = None      # levels of the last block run
    last_counts = None       # painful counts of the last block
    suggestion = None        # the automatic rule's proposal after pain
    raised_from = None       # levels before an applied +step raise
    suggest_revert = False   # pain at raised levels: suggest going back
    while True:
        show_wait_screen(display.win, language)
        lines = [f"Current intensities (minimum / threshold / maximum): "
                 f"{_format_levels(levels)}"]
        if safe_ceiling is not None:
            lines.append(f"Safe ceiling: {safe_ceiling:.3f}   device range "
                         f"{minimum_allowed:.3f}-{maximum_allowed:.3f}")
        if cycle_number == 0:
            lines.append("No validation block run yet.")
        else:
            lines.append(f"Last validation block ({cycle_number}), at "
                         f"{_format_levels(block_levels)}:")
            lines += _block_summary(records, cycle_number)
            if not any(last_counts.values()) and suggestion is not None:
                lines.append("No painful responses and no pleasure: the rule "
                             f"suggests raising to {_format_levels(suggestion)}.")
            elif not any(last_counts.values()):
                lines.append("No painful responses: these intensities passed.")
            elif suggest_revert:
                lines.append("Painful responses at the raised intensities: the "
                             "rule suggests going back to the previous block's "
                             f"{_format_levels(suggestion)}.")
            elif suggestion is not None:
                lines.append("Painful responses. The automatic rule suggests "
                             f"{_format_levels(suggestion)}.")
            else:
                lines.append("Painful responses. The automatic rule has no "
                             "lower range to suggest (or would repeat the same "
                             "levels).")
        options = [
            ("1", "Run a validation block with these intensities"
             if cycle_number == 0 else
             "Repeat a validation block with these intensities"),
            ("2", "Change the intensities"),
        ]
        if suggestion is not None and suggestion != levels:
            options.append(("3", "Use the suggested intensities "
                                 + _format_levels(suggestion)))
        options += [("4", "Continue to the final experiment with these intensities"),
                    ("5", "Stop the experiment")]
        choice = ask_experimenter_choice(
            "Validation", "\n".join(lines), options)
        decisions.append({"time": datetime.now().isoformat(timespec="seconds"),
                          "after_block": cycle_number,
                          "levels": list(levels),
                          "decision": dict(options)[choice]})
        print(f"Experimenter: {dict(options)[choice]}")
        if choice == "1":
            cycle_number += 1
            block_levels = levels
            last_counts, trial_number = _run_validation_block(
                subject, display, levels, cycle_number, trial_number, records,
                log_path, output_dir, trial_settings, language)
            suggestion = None
            suggest_revert = False
            if any(last_counts.values()) and raised_from is not None:
                # pain at raised levels: back to the previous block's levels
                suggestion, suggest_revert = raised_from, True
            elif any(last_counts.values()):
                try:
                    suggestion = adjust_validation_levels(
                        levels, last_counts, adjustment_step, minimum_allowed)
                except ValueError as exc:
                    print(f"Automatic rule: {exc}")
            elif _no_pain_no_pleasure(records, cycle_number):
                suggestion = raise_validation_levels(
                    levels, adjustment_step, maximum_allowed)
                if suggestion is None:
                    print("Automatic rule: no pain and no pleasure, but "
                          "raising would exceed the device maximum.")
            raised_from = None  # only the block right after a raise
        elif choice == "2":
            levels = _ask_levels(levels, minimum_allowed, maximum_allowed,
                                 safe_ceiling)
            raised_from = None
        elif choice == "3":
            # a raise suggestion (last block without pain): remember the
            # levels it started from
            raised_from = (block_levels if not any(last_counts.values())
                           else None)
            levels = suggestion
        elif choice == "4":
            break
        else:
            return None

    if cycle_number > 0:  # at least one block was delivered
        _show_validation_done(display, subject, language)
    minimum, threshold, maximum = levels
    return {
        "validated_minimum": minimum,
        "validated_threshold": threshold,
        "validated_maximum": maximum,
        "levels": tuple(levels),
        "trials": records,
        "log_path": str(log_path),
        # passed = the last block was at exactly these levels, without pain
        "validation_passed": bool(
            last_counts is not None and not any(last_counts.values())
            and tuple(block_levels) == tuple(levels)),
        "accepted_by_pleasure": False,
        "validation_cycles": cycle_number,
        "validation_mode": "manual",
        "experimenter_decisions": decisions,
    }

def run_post_validation_habituation(
    subject,
    display,
    intensities,
    stim_duration,
    jitter_wait,
    jitter_response,
    min_isi=10.0,
    isi_jitter=0.0,
    simulate_device=False,
    language="en",
    seed=None,
):
    from ..common.stimulation_utils import run_trial
    display = as_display(display)
    output_dir = participant_output_dir(subject, "experiment")
    output_dir.mkdir(parents=True, exist_ok=True)
    log_path = output_dir / f"sub-{subject}_pleasure_habituation_trials.csv"
    records = []
    safety_stop = False

    # One trial per intensity (e.g. the three final levels), shuffled, so the
    # participant meets the whole range before the final trials.
    intensities = [float(value) for value in intensities]
    order = list(np.random.default_rng(seed).permutation(intensities))
    n_trials = len(order)
    write_planned_order(subject, "post-validation habituation", order)
    print(f"\nHabituation: {n_trials} trials")
    for trial_number, intensity in enumerate(order, start=1):
        trial = run_trial(
            vibr=intensity,
            display=display,
            stim_duration=stim_duration,
            jitter_wait=jitter_wait,
            jitter_response=jitter_response,
            min_isi=min_isi,
            isi_jitter=isi_jitter,
            simulate_device=simulate_device,
            response_mode="pleasure",
            collect_intensity_rating=True,
            subject=subject,
            participant_phase="post-validation habituation",
            trial_number=trial_number,
            language=language,
        )
        records.append({
            "timestamp": datetime.now().isoformat(timespec="milliseconds"),
            "subject": subject,
            "trial": trial_number,
            "intensity": intensity,
            "orgasm_reports": trial.get("orgasm_reports", 0),
            **trial,
        })
        log_trial(
            "Habituation",
            trial_number,
            n_trials,
            intensity,
            trial["response"],
            trial.get("intensity_rating"),
            duration=trial.get("trial_duration"),
        )
        _write_trial_log(log_path, records)

    return {
        "trials": records,
        "log_path": str(log_path),
        "safety_stop": safety_stop,
    }


def run_final_pleasure_trials(
    subject,
    levels,
    n_trials,
    stim_duration,
    jitter_wait,
    jitter_response,
    min_isi=10.0,
    isi_jitter=0.0,
    simulate_device=False,
    seed=None,
    display=None,
    language="en",
    automatic_mode=False,
    break_interval=10,
    arousal_every=0,
):
    from ..common.psychopy_fun import event, participant_text, show_break_review
    from ..common.stimulation_utils import check_arousal, run_trial, show_finished

    if not isinstance(break_interval, int) or isinstance(break_interval, bool):
        raise ValueError("break_interval must be a non-negative integer.")
    if break_interval < 0:
        raise ValueError("break_interval must be a non-negative integer.")

    order = pseudorandom_balanced_order(levels, n_trials, seed=seed)
    stimulus_type_by_intensity = dict(
        zip(sorted(levels), ("low", "medium", "high"))
    )
    write_planned_order(subject, "final experiment", order,
                        stimulus_type_by_intensity)
    output_dir = participant_output_dir(subject, "experiment")
    output_dir.mkdir(parents=True, exist_ok=True)
    log_path = output_dir / f"sub-{subject}_pleasure_final_trials.csv"
    records = []
    owns_display = display is None
    win = None

    try:
        if display is None:
            display = _create_display(language)
        display = as_display(display)
        win = display.win
        quality_question = display.quality_question
        quality_question.text = participant_text("pleasure_question", language)
        # No ready screen: the final trials follow the habituation directly.

        for trial_number, intensity in enumerate(order, start=1):
            check_arousal(display, subject, language, "final experiment",
                          trial_number - 1, n_trials, arousal_every)
            trial = run_trial(
                vibr=intensity,
                display=display,
                stim_duration=stim_duration,
                jitter_wait=jitter_wait,
                jitter_response=jitter_response,
                min_isi=min_isi,
                isi_jitter=isi_jitter,
                simulate_device=simulate_device,
                response_mode="pleasure",
                collect_intensity_rating=True,
                subject=subject,
                participant_phase="final experiment",
                trial_number=trial_number,
                language=language,
            )
            records.append({
                "timestamp": datetime.now().isoformat(timespec="milliseconds"),
                "subject": subject,
                "trial": trial_number,
                "intensity": intensity,
                "stimulus_type": stimulus_type_by_intensity[intensity],
                "orgasm_reports": trial.get("orgasm_reports", 0),
                **trial,
            })
            log_trial(
                "Final experiment",
                trial_number,
                n_trials,
                intensity,
                trial["response"],
                trial.get("intensity_rating"),
                duration=trial.get("trial_duration"),
            )
            _write_trial_log(log_path, records)

            if (
                break_interval > 0
                and trial_number % break_interval == 0
                and trial_number < n_trials
            ):
                # timed rest break for the participant (30 s - 3 min)
                accepted, _ = show_break_review(
                    win,
                    title="Break",
                    message="Rest break between blocks.",
                    language=language,
                    automatic_mode=automatic_mode,
                    subject=subject,
                    phase="final experiment",
                    trial_number=trial_number,
                    kind="rest",
                )
                if not accepted:
                    raise KeyboardInterrupt(
                        "Aborted during final pleasure trials."
                    )
        # last excitement rating (no reposition screen: nothing follows),
        # then the end-of-experiment screen
        check_arousal(display, subject, language, "final experiment",
                      n_trials, n_trials, arousal_every, reposition=False)
        # optional free stimulation (if enabled), then the end screen
        show_finished(display, language, subject=subject,
                      simulate_device=simulate_device)
    except KeyboardInterrupt as exc:
        print(f"\n{exc}")
    finally:
        if owns_display and win is not None:
            win.close()

    print(f"Final pleasure-trial log: {log_path}")
    plot_response_summary(
        records,
        output_dir / f"sub-{subject}_pleasure_experiment_responses.png",
        "Final experiment: responses by intensity",
    )
    plot_vas_by_intensity(
        records,
        output_dir / f"sub-{subject}_pleasure_experiment_vas.png",
        "Final experiment: pleasure VAS by vibration intensity",
    )
    return records


def _check_final_settings(final_trials_per_intensity, final_break_interval):
    if (
        not isinstance(final_trials_per_intensity, int)
        or isinstance(final_trials_per_intensity, bool)
        or final_trials_per_intensity < 1
    ):
        raise ValueError("final_trials_per_intensity must be a positive integer.")
    if (
        not isinstance(final_break_interval, int)
        or isinstance(final_break_interval, bool)
        or final_break_interval < 0
    ):
        raise ValueError("final_break_interval must be a non-negative integer.")


def run_validation_stage(
    subject,
    intensity_step,
    stim_duration,
    jitter_wait,
    jitter_response,
    min_isi=10.0,
    isi_jitter=0.0,
    simulate_device=False,
    display=None,
    validation_adjustment_step=0.1,
    language="en",
    automatic_mode=False,
    device_range=None,
):
    """Validate the three final intensities (needs both thresholds) and save
    them in the summary ("final_intensities"). Returns the validation result,
    or None if stopped / not accepted. Thresholds / ceiling not saved (earlier
    stages not run) are entered by hand; device_range = (minimum, maximum)
    intensity from parameters.json."""
    from ..common.psychopy_fun import show_break_review

    try:
        summary = _load_summary(subject)
    except FileNotFoundError:
        summary = {"subject": subject}
    summary = load_or_ask(
        subject, ["annoyance_threshold", "safe_ceiling", "pleasure_threshold"],
        device_range, summary=summary)
    required = (
        "minimum_intensity",
        "maximum_intensity",
        "annoyance_threshold",
        "safe_ceiling",
        "pleasure_threshold",
        "pleasure_threshold_std",
    )
    missing = [key for key in required if key not in summary]
    if missing:
        raise ValueError(
            "Earlier pipeline stages are incomplete; missing: "
            + ", ".join(missing)
        )

    owns_display = display is None
    if display is None:
        display = _create_display(language)
    try:
        # the pleasure threshold before any earlier validation adjusted it
        # (None = not found: the fallback intensities are used)
        original_value = summary.get(
            "pleasure_threshold_before_validation", summary["pleasure_threshold"])
        original_threshold = None if original_value is None else float(original_value)
        pain_value = summary["annoyance_threshold"]
        pain_threshold = None if pain_value is None else float(pain_value)
        minimum_allowed = float(summary["minimum_intensity"])
        maximum_allowed = float(summary["maximum_intensity"])
        ceiling_value = summary["safe_ceiling"]
        selected_ceiling = (min(FALLBACK_CEILING, maximum_allowed)
                            if ceiling_value is None else float(ceiling_value))
        if automatic_mode:
            selected_ceiling = automatic_ceiling(
                selected_ceiling,
                minimum_allowed,
                maximum_allowed,
            )
        # Never stop here: if the intensities cannot be derived from the
        # thresholds, use fallback_validation_levels (0.2/0.3/0.4, ...); in
        # manual mode the experimenter can still change them in the menu.
        fallback_reason = None
        pain_at_minimum = bool(summary.get("annoyance_pain_at_minimum")
                               or summary.get("pleasure_pain_at_minimum"))
        if original_threshold is None or pain_at_minimum:
            fallback_reason = (
                summary.get("pleasure_threshold_not_found")
                or summary.get("annoyance_threshold_not_found")
                or "threshold not found")
        else:
            if pain_threshold is None:
                # pleasure threshold found below the fallback ceiling: build
                # the range around it, up to that ceiling
                print("No annoyance threshold: validation range up to the "
                      f"ceiling {selected_ceiling:.3f}.")
            try:
                (
                    initial_minimum,
                    initial_threshold,
                    initial_maximum,
                ) = select_initial_validation_levels(
                    pain_threshold=(selected_ceiling + 0.1
                                    if pain_threshold is None else pain_threshold),
                    pleasure_threshold=original_threshold,
                    minimum_allowed=minimum_allowed,
                    maximum_allowed=maximum_allowed,
                    safe_ceiling=selected_ceiling,
                    adjustment_step=validation_adjustment_step,
                )
            except ValueError as exc:
                fallback_reason = str(exc)
        if pain_threshold is not None and pain_threshold < 0.2:
            # excluded from the analyses, but the session continues
            summary["participant_excluded_for_low_pain_threshold"] = True
        fallback_used = fallback_reason is not None
        if fallback_used:
            (initial_minimum, initial_threshold, initial_maximum), name = (
                fallback_validation_levels(pain_threshold, minimum_allowed,
                                           maximum_allowed, pain_at_minimum))
            print(f"\nValidation intensities FALLBACK: {name} "
                  f"(reason: {fallback_reason}).")
        validation = run_final_intensity_validation(
            subject=subject,
            display=display,
            minimum_allowed=float(summary["minimum_intensity"]),
            initial_minimum=initial_minimum,
            initial_threshold=initial_threshold,
            initial_maximum=initial_maximum,
            adjustment_step=validation_adjustment_step,
            stim_duration=stim_duration,
            jitter_wait=jitter_wait,
            jitter_response=jitter_response,
            min_isi=min_isi,
            isi_jitter=isi_jitter,
            simulate_device=simulate_device,
            language=language,
            automatic_mode=automatic_mode,
            maximum_allowed=maximum_allowed,
            safe_ceiling=selected_ceiling,
        )
        if validation is None:
            return None

        final_minimum = validation["validated_minimum"]
        adjusted_threshold = validation["validated_threshold"]
        levels = validation["levels"]
        print(
            "Final three pleasure-test intensities: "
            + ", ".join(f"{level:.3f}" for level in levels)
        )
        review_title = "Review the final trial intensities"
        review_message = "Selected levels: " + ", ".join(
            f"{level:.3f}" for level in levels
        )
        if validation["accepted_by_pleasure"]:
            review_title = "Review the provisionally accepted intensities"
            review_message = (
                "Validation did not pass. Pleasure was reported at the "
                "threshold or maximum in the last run, so these levels will "
                "be retained:\n"
                + ", ".join(f"{level:.3f}" for level in levels)
            )
        # Manual mode: the experimenter already chose these intensities in
        # the validation menu ("continue to the final experiment").
        if automatic_mode:
            accepted, _ = show_break_review(
                display[0],
                title=review_title,
                message=review_message,
                language=language,
                automatic_mode=automatic_mode,
                subject=subject,
                phase="final intensity review",
            )
            if not accepted:
                return None

        summary.update({
            "intensity_step": intensity_step,
            "safe_ceiling_automatic_floor_applied": (
                automatic_mode
                and summary["safe_ceiling"] is not None
                and selected_ceiling > float(summary["safe_ceiling"])
            ),
            "automatic_intensity_fallback_used": fallback_used,
            "validation_levels_fallback_reason": fallback_reason,
            "failed_validation_fallback": validation.get(
                "failed_validation_fallback"),
            "pleasure_threshold_before_validation": original_threshold,
            # a threshold that was not found stays None
            "pleasure_threshold": (
                None if original_threshold is None else adjusted_threshold),
            "pleasure_threshold_adjusted_for_range": (
                original_threshold is not None
                and not math.isclose(original_threshold, adjusted_threshold)
            ),
            "final_minimum_intensity": final_minimum,
            "final_maximum_intensity": validation["validated_maximum"],
            "validation_adjustment_step": validation_adjustment_step,
            "validation_trials": validation["trials"],
            "validation_log": validation["log_path"],
            "validation_cycles": validation["validation_cycles"],
            "validation_passed": validation["validation_passed"],
            "validation_accepted_by_pleasure": validation[
                "accepted_by_pleasure"
            ],
            "validation_raised_for_no_pleasure": validation.get(
                "raised_for_no_pleasure", 0),
            "validation_reverted_after_raise": validation.get(
                "reverted_after_raise", False),
            "validation_mode": validation.get("validation_mode", "automatic"),
            "validation_experimenter_decisions": validation.get(
                "experimenter_decisions", []),
            "final_intensities": levels,
        })
        _save_summary(subject, summary)
        return validation
    except KeyboardInterrupt as exc:
        print(f"\n{exc}")
        return None
    finally:
        if owns_display:
            display[0].close()


def run_final_experiment_stage(
    subject,
    final_trials_per_intensity,
    stim_duration,
    jitter_wait,
    jitter_response,
    min_isi=10.0,
    isi_jitter=0.0,
    simulate_device=False,
    seed=None,
    display=None,
    language="en",
    automatic_mode=False,
    practice=True,
    arousal_every=0,
    final_break_interval=10,
    device_range=None,
):
    """Final experiment with the validated intensities saved in the summary:
    rating-scale practice, habituation (one trial per intensity), final
    trials. Returns the final trial records, or None if stopped. Without a
    saved validation the experimenter enters the three intensities by hand
    (within device_range = (minimum, maximum) from parameters.json)."""
    _check_final_settings(final_trials_per_intensity, final_break_interval)
    final_n_trials = final_trials_per_intensity * 3

    try:
        summary = _load_summary(subject)
    except FileNotFoundError:
        summary = {"subject": subject}
    if "final_intensities" not in summary:
        lowest, highest = device_range or (summary.get("minimum_intensity"),
                                           summary.get("maximum_intensity"))
        if lowest is None or highest is None:
            raise ValueError(
                "No validated intensities saved for this participant: "
                "run the validation first."
            )
        print("\nThis participant has no validated intensities (the validation "
              "was not run). Enter the three final intensities by hand.")
        entered = _ask_levels(None, float(lowest), float(highest),
                              summary.get("safe_ceiling"), what="final")
        summary.setdefault("minimum_intensity", float(lowest))
        summary.setdefault("maximum_intensity", float(highest))
        summary["final_intensities"] = list(entered)
        summary.setdefault("manually_entered_values", {})["final_intensities"] = {
            "value": list(entered),
            "time": datetime.now().isoformat(timespec="seconds")}
        _save_summary(subject, summary)
    levels = tuple(float(level) for level in summary["final_intensities"])

    owns_display = display is None
    if display is None:
        display = _create_display(language)
    try:
        # The pleasure VAS is first used in the post-validation habituation:
        # introduce and practise it here.
        from ..common.psychopy_fun import run_vas_practice

        if practice:
            run_vas_practice(display, subject, language=language)

        habituation = run_post_validation_habituation(
            subject=subject,
            display=display,
            intensities=levels,
            seed=seed,
            stim_duration=stim_duration,
            jitter_wait=jitter_wait,
            jitter_response=jitter_response,
            min_isi=min_isi,
            isi_jitter=isi_jitter,
            simulate_device=simulate_device,
            language=language,
        )
        summary.update({
            "post_validation_habituation_trials": habituation["trials"],
            "post_validation_habituation_log": habituation["log_path"],
            "final_n_trials": final_n_trials,
            "final_trials_per_intensity": final_trials_per_intensity,
            "final_break_interval": final_break_interval,
            "random_seed": seed,
        })
        _save_summary(subject, summary)
        if habituation["safety_stop"]:
            return None

        return run_final_pleasure_trials(
            subject=subject,
            levels=levels,
            n_trials=final_n_trials,
            stim_duration=stim_duration,
            jitter_wait=jitter_wait,
            jitter_response=jitter_response,
            min_isi=min_isi,
            isi_jitter=isi_jitter,
            simulate_device=simulate_device,
            seed=seed,
            display=display,
            language=language,
            automatic_mode=automatic_mode,
            break_interval=final_break_interval,
            arousal_every=arousal_every,
        )
    except KeyboardInterrupt as exc:
        print(f"\n{exc}")
        return None
    finally:
        if owns_display:
            display[0].close()


def run_final_pleasure_stage(
    subject,
    intensity_step,
    final_trials_per_intensity,
    stim_duration,
    jitter_wait,
    jitter_response,
    min_isi=10.0,
    isi_jitter=0.0,
    simulate_device=False,
    seed=None,
    display=None,
    validation_adjustment_step=0.1,
    return_details=False,
    language="en",
    automatic_mode=False,
    practice=True,
    arousal_every=0,
    final_break_interval=10,
):
    """Validation, then the final experiment (as in the full pipeline)."""
    _check_final_settings(final_trials_per_intensity, final_break_interval)
    owns_display = display is None
    if display is None:
        display = _create_display(language)
    try:
        validation = run_validation_stage(
            subject=subject,
            intensity_step=intensity_step,
            stim_duration=stim_duration,
            jitter_wait=jitter_wait,
            jitter_response=jitter_response,
            min_isi=min_isi,
            isi_jitter=isi_jitter,
            simulate_device=simulate_device,
            display=display,
            validation_adjustment_step=validation_adjustment_step,
            language=language,
            automatic_mode=automatic_mode,
        )
        if validation is None:
            return None
        final_trials = run_final_experiment_stage(
            subject=subject,
            final_trials_per_intensity=final_trials_per_intensity,
            stim_duration=stim_duration,
            jitter_wait=jitter_wait,
            jitter_response=jitter_response,
            min_isi=min_isi,
            isi_jitter=isi_jitter,
            simulate_device=simulate_device,
            seed=seed,
            display=display,
            language=language,
            automatic_mode=automatic_mode,
            practice=practice,
            arousal_every=arousal_every,
            final_break_interval=final_break_interval,
        )
        if final_trials is None:
            return None
        if return_details:
            return {
                "trials": final_trials,
                "final_intensities": validation["levels"],
                "validated_maximum": validation["validated_maximum"],
                "final_minimum": validation["validated_minimum"],
                "pleasure_threshold": validation["validated_threshold"],
                "validation_passed": validation["validation_passed"],
                "validation_accepted_by_pleasure": validation[
                    "accepted_by_pleasure"
                ],
            }
        return final_trials
    finally:
        if owns_display:
            display[0].close()


def run_pleasure_pipeline(
    subject,
    annoyance_ntrials,
    pleasure_ntrials,
    habituation,
    stim_duration,
    jitter_wait,
    jitter_response,
    min_isi=10.0,
    isi_jitter=0.0,
    minimum_intensity=0.1,
    maximum_intensity=1.0,
    intensity_step=0.05,
    safety_margin_sd=1.0,
    final_trials_per_intensity=10,
    final_break_interval=10,
    simulate_device=False,
    seed=None,
    validation_adjustment_step=0.1,
    language="en",
    automatic_mode=False,
    practice=True,
    arousal_every=0,
):
    if (
        not isinstance(final_trials_per_intensity, int)
        or isinstance(final_trials_per_intensity, bool)
        or final_trials_per_intensity < 1
    ):
        raise ValueError("final_trials_per_intensity must be a positive integer.")
    if (
        not isinstance(final_break_interval, int)
        or isinstance(final_break_interval, bool)
        or final_break_interval < 0
    ):
        raise ValueError("final_break_interval must be a non-negative integer.")

    display = _create_display(language)
    try:
        annoyance = run_annoyance_stage(
            subject=subject,
            ntrials=annoyance_ntrials,
            habituation=habituation,
            stim_duration=stim_duration,
            jitter_wait=jitter_wait,
            jitter_response=jitter_response,
            min_isi=min_isi,
            isi_jitter=isi_jitter,
            minimum_intensity=minimum_intensity,
            maximum_intensity=maximum_intensity,
            simulate_device=simulate_device,
            display=display,
            language=language,
            automatic_mode=automatic_mode,
            practice=practice,
            arousal_every=arousal_every,
        )
        if annoyance is None:
            return None

        pleasure = run_pleasure_threshold_stage(
            subject=subject,
            ntrials=pleasure_ntrials,
            stim_duration=stim_duration,
            jitter_wait=jitter_wait,
            jitter_response=jitter_response,
            min_isi=min_isi,
            isi_jitter=isi_jitter,
            safety_margin_sd=safety_margin_sd,
            simulate_device=simulate_device,
            display=display,
            language=language,
            automatic_mode=automatic_mode,
            practice=practice,
            arousal_every=arousal_every,
        )
        if pleasure is None:
            return None

        summary = _load_summary(subject)
        final_result = run_final_pleasure_stage(
            subject=subject,
            intensity_step=intensity_step,
            final_trials_per_intensity=final_trials_per_intensity,
            final_break_interval=final_break_interval,
            stim_duration=stim_duration,
            jitter_wait=jitter_wait,
            jitter_response=jitter_response,
            min_isi=min_isi,
            isi_jitter=isi_jitter,
            simulate_device=simulate_device,
            seed=seed,
            display=display,
            validation_adjustment_step=validation_adjustment_step,
            return_details=True,
            language=language,
            automatic_mode=automatic_mode,
            practice=practice,
            arousal_every=arousal_every,
        )
        if final_result is None:
            return None
        return {
            "annoyance": annoyance,
            "safe_ceiling": summary["safe_ceiling"],
            "pleasure": pleasure,
            "final_intensities": final_result["final_intensities"],
            "final_trials": final_result["trials"],
        }
    finally:
        display[0].close()
