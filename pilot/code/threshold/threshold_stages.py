"""Threshold stages of the pleasure pipeline.

Annoyance (pain) threshold, the safe ceiling derived from it, and the
pleasure threshold below that ceiling. The validation and final-experiment
stages that follow are in code/final_experiment/pleasure_pipeline.py.
"""
import math

from ..common.pipeline_state import (
    _create_display,
    _load_summary,
    _save_summary,
    load_or_ask,
)

# Pleasure-stage ceiling when no annoyance threshold was found (same value
# as the automatic-mode floor of the ceiling).
FALLBACK_CEILING = 0.3
# Pain thresholds below this exclude the participant from the analyses; the
# session still continues, with the lowest validation intensities.
LOW_PAIN_THRESHOLD = 0.2
# Pleasure staircase: it stops (threshold "not found") only after this many
# painful answers in a row at the minimum intensity; after the first one the
# minimum is repeated to confirm it (protects against a mistaken key press).
PLEASURE_PAIN_AT_MINIMUM_STOP = 2

# Psi slope (sigma of the cumulative Gaussian) grid of the pleasure staircase.
# The pain staircase keeps 0.001 .. (maximum - minimum). A narrower range
# stops Psi from believing in a nearly flat curve after inconsistent answers
# (it then alternates between the ends of the range, e.g. sub-k6) and keeps
# the trials near the threshold.
PLEASURE_SLOPE_RANGE = (0.01, 0.3)

# Familiarisation trials before each staircase (no Psi update): start at
# 0.2, 0.1 down after a "Yes" or a painful answer, 0.1 up after a "No",
# always within FAMILIARISATION_MIN-FAMILIARISATION_MAX (the familiarisation
# minimum is lower than the session minimum_intensity on purpose).
FAMILIARISATION_START = 0.2
FAMILIARISATION_STEP = 0.1
FAMILIARISATION_MIN = 0.05
FAMILIARISATION_MAX = 1.0


def next_familiarisation_intensity(intensity, response):
    """Next familiarisation intensity. response: 1 = Yes (painful in the
    pain stage, pleasurable in the pleasure stage), 1000 = painful
    (pleasure stage), anything else = No."""
    if response in (1, 1000):
        intensity -= FAMILIARISATION_STEP
    else:
        intensity += FAMILIARISATION_STEP
    return round(min(FAMILIARISATION_MAX,
                     max(FAMILIARISATION_MIN, intensity)), 10)


def threshold_not_found(reason, pain_at_minimum=False, min_vibr=None,
                        max_vibr=None):
    """Result of a threshold stage without a threshold (threshold None): the
    experiment does not stop, the next stages use fallback values."""
    return {
        "threshold": None,
        "estimated_threshold": None,
        "manually_overridden": False,
        "std": None,
        "not_found_reason": reason,
        "pain_at_minimum": bool(pain_at_minimum),
        "stimulus_min": min_vibr,
        "stimulus_max": max_vibr,
        "pain_free_maximum_stop": False,
        "pain_free_maximum_trials": 0,
    }


def calculate_safe_ceiling(
    threshold,
    uncertainty,
    safety_margin_sd,
    minimum_intensity,
    maximum_intensity,
):
    values = (threshold, uncertainty, safety_margin_sd, minimum_intensity, maximum_intensity)
    if not all(math.isfinite(value) for value in values):
        raise ValueError("Threshold and intensity settings must be finite numbers.")
    if uncertainty < 0 or safety_margin_sd < 0:
        raise ValueError("Uncertainty and safety margin must be nonnegative.")
    if minimum_intensity >= maximum_intensity:
        raise ValueError("minimum_intensity must be below maximum_intensity.")

    safe_ceiling = min(
        maximum_intensity,
        threshold - 0.1, #I am conservative to begin with
    ) 
    if safe_ceiling <= minimum_intensity:
        raise ValueError(
            "The annoyance threshold leaves insufficient range below the "
            "configured minimum intensity."
        )
        
    return safe_ceiling


def automatic_ceiling(computed_ceiling, minimum_allowed, maximum_allowed):
    """Raise the automatic ceiling to 0.5 where device bounds allow."""
    if not all(
        math.isfinite(value)
        for value in (computed_ceiling, minimum_allowed, maximum_allowed)
    ):
        raise ValueError("Automatic ceiling settings must be finite numbers.")
    if minimum_allowed >= maximum_allowed:
        raise ValueError("minimum_allowed must be below maximum_allowed.")
    return min(maximum_allowed, max(computed_ceiling, 0.5))


def _threshold_summary_fields(stage, result):
    return {
        f"{stage}_threshold": result["threshold"],
        f"{stage}_threshold_estimated": result["estimated_threshold"],
        f"{stage}_threshold_manually_overridden": result[
            "manually_overridden"
        ],
        f"{stage}_threshold_std": result["std"],
        # None = threshold found; otherwise why it was not (fallback used)
        f"{stage}_threshold_not_found": result.get("not_found_reason"),
        f"{stage}_pain_at_minimum": result.get("pain_at_minimum", False),
    }


def run_annoyance_stage(
    subject,
    ntrials,
    habituation,
    stim_duration,
    jitter_wait,
    jitter_response,
    min_isi=10.0,
    isi_jitter=0.0,
    minimum_intensity=0.1,
    maximum_intensity=1.0,
    simulate_device=False,
    display=None,
    language="en",
    automatic_mode=False,
    practice=True,
    arousal_every=0,
):
    from .thresholding import run_threshold

    owns_display = display is None
    if display is None:
        display = _create_display(language)
    try:
        result = run_threshold(
            subject=subject,
            pattern="annoyance",
            ntrials=ntrials,
            habituation=habituation,
            stim_duration=stim_duration,
            jitter_wait=jitter_wait,
            jitter_response=jitter_response,
            min_isi=min_isi,
            isi_jitter=isi_jitter,
            simulate_device=simulate_device,
            min_vibr=minimum_intensity,
            max_vibr=maximum_intensity,
            display=display,
            review_threshold=False,
            language=language,
            automatic_mode=automatic_mode,
            practice=practice,
            arousal_every=arousal_every,
        )
        if result is None:
            return None
        if result.get("pain_at_minimum"):
            # annoyance already at the lowest intensity: the threshold is at
            # most the minimum (the next stages use their lowest fallbacks)
            result = {**result, "threshold": float(minimum_intensity)}

        summary = {
            "subject": subject,
            "minimum_intensity": minimum_intensity,
            "maximum_intensity": maximum_intensity,
            "annoyance_ntrials": ntrials,
            "annoyance_pain_free_maximum_stop": result.get(
                "pain_free_maximum_stop", False
            ),
            "annoyance_pain_free_maximum_trials": result.get(
                "pain_free_maximum_trials", 0
            ),
            **_threshold_summary_fields("annoyance", result),
        }
        _save_summary(subject, summary)
        return result
    finally:
        if owns_display:
            display[0].close()


def run_pleasure_threshold_stage(
    subject,
    ntrials,
    stim_duration,
    jitter_wait,
    jitter_response,
    min_isi=10.0,
    isi_jitter=0.0,
    safety_margin_sd=1.0,
    simulate_device=False,
    display=None,
    language="en",
    automatic_mode=False,
    practice=True,
    arousal_every=0,
    device_range=None,
):
    """Pleasure threshold below the safe ceiling derived from the annoyance
    threshold. Without a saved annoyance threshold (stage started on its
    own), the experimenter enters it by hand; device_range = (minimum,
    maximum) intensity from parameters.json."""
    from .thresholding import run_threshold
    from ..common.psychopy_fun import show_break_review

    try:
        summary = _load_summary(subject)
    except FileNotFoundError:
        summary = {"subject": subject}
    summary = load_or_ask(subject, ["annoyance_threshold"], device_range,
                          summary=summary)
    minimum_intensity = float(summary["minimum_intensity"])
    maximum_intensity = float(summary["maximum_intensity"])
    pain_value = summary.get("annoyance_threshold")
    pain_threshold = None if pain_value is None else float(pain_value)
    pain_free_maximum_stop = summary.get(
        "annoyance_pain_free_maximum_stop", False
    )
    # Fallbacks instead of stopping the session:
    #   no annoyance threshold     -> ceiling FALLBACK_CEILING (0.5)
    #   pain threshold below 0.2,
    #   or no room for a ceiling   -> no pleasure staircase; the validation
    #                                 uses its lowest fallback intensities
    skip_reason = None
    ceiling_fallback = None
    if pain_threshold is not None and pain_threshold < LOW_PAIN_THRESHOLD:
        summary["participant_excluded_for_low_pain_threshold"] = True
        skip_reason = (f"pain threshold {pain_threshold:.3f} is below "
                       f"{LOW_PAIN_THRESHOLD}")
    if pain_free_maximum_stop:
        safe_ceiling = maximum_intensity
    elif pain_threshold is None:
        safe_ceiling = min(FALLBACK_CEILING, maximum_intensity)
        ceiling_fallback = (f"no annoyance threshold: fallback ceiling "
                            f"{safe_ceiling:.3f}")
    else:
        try:
            safe_ceiling = calculate_safe_ceiling(
                pain_threshold,
                float(summary.get("annoyance_threshold_std") or 0.0),
                safety_margin_sd,
                minimum_intensity,
                maximum_intensity,
            )
        except ValueError as exc:
            safe_ceiling = pain_threshold
            skip_reason = skip_reason or f"no safe pleasure range: {exc}"
    if skip_reason is not None:
        print(f"\nPleasure threshold staircase SKIPPED ({skip_reason}). "
              "The session continues: the validation uses the lowest "
              "fallback intensities.")
        result = threshold_not_found(f"skipped: {skip_reason}")
        summary.update({
            "safety_margin_sd": safety_margin_sd,
            "safe_ceiling_estimated": safe_ceiling,
            "safe_ceiling": safe_ceiling,
            "safe_ceiling_manually_overridden": False,
            "safe_ceiling_override_reason": None,
            "safe_ceiling_automatic_floor_applied": False,
            "pleasure_ntrials": 0,
            "pleasure_staircase_skipped": skip_reason,
            **_threshold_summary_fields("pleasure", result),
        })
        _save_summary(subject, summary)
        return result
    if ceiling_fallback is not None:
        print(f"\n{ceiling_fallback.capitalize()}.")
    if automatic_mode:
        selected_auto_ceiling = automatic_ceiling(
            safe_ceiling,
            minimum_intensity,
            maximum_intensity,
        )
    else:
        selected_auto_ceiling = safe_ceiling
    owns_display = display is None
    if display is None:
        display = _create_display(language)
    try:
        accepted, selected_ceiling = show_break_review(
            display[0],
            title="Review the pleasure-stage ceiling",
            message=(
                (
                    "Four pain-free trials were delivered at maximum "
                    f"intensity. The pleasure-stage ceiling is fixed at "
                    f"{maximum_intensity:.3f}."
                    if pain_free_maximum_stop
                    else
                    f"Proposed pleasure-stage ceiling: "
                    f"{selected_auto_ceiling:.3f}\n"
                    "Enter M in the terminal if you want to set the ceiling manually."
                )
            ),
            threshold=(
                None if pain_free_maximum_stop else selected_auto_ceiling
            ),
            minimum=minimum_intensity,
            maximum=maximum_intensity,
            language=language,
            value_label="ceiling",
            automatic_mode=automatic_mode,
            subject=subject,
            phase="pleasure threshold ceiling review",
        )
        if not accepted:
            return None
        if pain_free_maximum_stop:
            selected_ceiling = maximum_intensity
        elif selected_ceiling is None:
            return None

        result = run_threshold(
            subject=subject,
            pattern="pleasure",
            ntrials=ntrials,
            habituation=5,
            stim_duration=stim_duration,
            jitter_wait=jitter_wait,
            jitter_response=jitter_response,
            min_isi=min_isi,
            isi_jitter=isi_jitter,
            simulate_device=simulate_device,
            min_vibr=minimum_intensity,
            max_vibr=selected_ceiling,
            display=display,
            review_threshold=True,
            language=language,
            automatic_mode=automatic_mode,
            practice=practice,
            arousal_every=arousal_every,
        )
        if result is None:
            return None

        summary.update({
            "safety_margin_sd": safety_margin_sd,
            "safe_ceiling_estimated": safe_ceiling,
            "safe_ceiling": selected_ceiling,
            "safe_ceiling_manually_overridden": not math.isclose(
                selected_ceiling, safe_ceiling
            ) and not automatic_mode and not pain_free_maximum_stop,
            "safe_ceiling_override_reason": (
                "four_pain_free_trials_at_maximum"
                if pain_free_maximum_stop
                else ceiling_fallback
            ),
            "safe_ceiling_automatic_floor_applied": (
                automatic_mode
                and selected_ceiling > safe_ceiling
            ),
            "pleasure_ntrials": ntrials,
            **_threshold_summary_fields("pleasure", result),
        })
        _save_summary(subject, summary)
        return result
    finally:
        if owns_display:
            display[0].close()
