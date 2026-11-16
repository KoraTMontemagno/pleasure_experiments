"""Threshold stages of the pleasure pipeline.

Annoyance (pain) threshold, the safe ceiling derived from it, and the
pleasure threshold below that ceiling. The validation and final-experiment
stages that follow are in code/final_experiment/pleasure_pipeline.py.
"""
import math

from ..common.pipeline_state import _create_display, _load_summary, _save_summary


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
):
    from .thresholding import run_threshold
    from ..common.psychopy_fun import show_break_review

    summary = _load_summary(subject)
    minimum_intensity = float(summary["minimum_intensity"])
    maximum_intensity = float(summary["maximum_intensity"])
    pain_threshold = float(summary["annoyance_threshold"])
    if pain_threshold < 0.2:
        summary["participant_excluded_for_low_pain_threshold"] = True
        _save_summary(subject, summary)
        print(
            f"Estimated pain threshold {pain_threshold:.3f} is below 0.2; "
            "excluding participant before the pleasure stage."
        )
        return None
    pain_free_maximum_stop = summary.get(
        "annoyance_pain_free_maximum_stop", False
    )
    if pain_free_maximum_stop:
        safe_ceiling = maximum_intensity
    else:
        safe_ceiling = calculate_safe_ceiling(
            pain_threshold,
            float(summary["annoyance_threshold_std"]),
            safety_margin_sd,
            minimum_intensity,
            maximum_intensity,
        )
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
            habituation=0,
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
                else None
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
