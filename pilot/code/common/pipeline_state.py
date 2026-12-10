"""Pipeline progress shared by the threshold and final-experiment stages.

Each stage reads the summary JSON written by the earlier ones
(data/sub-<ID>/<pleasure folder>/sub-<ID>_pleasure_pipeline_summary.json)
and adds its own results.
"""
import json

from .pleasure_outputs import participant_output_dir


def _summary_path(subject):
    return (
        participant_output_dir(subject, "pleasure")
        / f"sub-{subject}_pleasure_pipeline_summary.json"
    )


def _load_summary(subject):
    path = _summary_path(subject)
    if not path.is_file():
        raise FileNotFoundError(
            f"Pipeline summary not found for participant {subject}: {path}. "
            "Run the earlier stage first."
        )
    with path.open(encoding="utf-8") as summary_file:
        return json.load(summary_file)


def _save_summary(subject, summary):
    path = _summary_path(subject)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as summary_file:
        json.dump(summary, summary_file, indent=2)
    print(f"Pipeline progress saved: {path}")


def _create_display(language="en"):
    from .psychopy_fun import psycho_stuff

    return psycho_stuff(
        language=language,
        instruction_text=(
            "The experiment will begin shortly.\n\n"
            "Please wait for the experimenter."
        )
    )


# -- starting a stage without the earlier ones --------------------------------
# label shown to the experimenter for every value that can be entered by hand
MANUAL_LABELS = {
    "annoyance_threshold": "annoyance (pain) threshold",
    "safe_ceiling": "safe ceiling (highest intensity of the pleasure stages)",
    "pleasure_threshold": "pleasure threshold",
}
# saved next to a hand-entered threshold; only checked for presence later
COMPANIONS = {"annoyance_threshold": {"annoyance_threshold_std": 0.0},
              "pleasure_threshold": {"pleasure_threshold_std": 0.0}}


def _ask_value(label, lowest, highest, default=None):
    """One number in [lowest, highest]; ENTER = default; Q stops."""
    from .experiment_progress import format_value_prompt

    while True:
        raw = input(format_value_prompt(label, lowest, highest, default)).strip()
        if not raw and default is not None:
            return default
        if raw.lower() in {"q", "quit", "stop"}:
            raise SystemExit(f"Stopped: no {label} entered.")
        try:
            value = float(raw)
        except ValueError:
            print("Enter a number.")
            continue
        if lowest <= value <= highest:
            return value
        print(f"The {label} must be between {lowest:.3f} and {highest:.3f}.")


def load_or_ask(subject, needed, device_range=None, summary=None):
    """The summary, with every value in `needed` that an earlier stage would
    have saved: missing ones are asked from the experimenter and saved,
    marked in "manually_entered_values" (value + time).

    device_range: (minimum, maximum) intensity from parameters.json, used if
    the summary has none (no earlier stage ran for this participant).
    Order of `needed` matters: the safe ceiling suggestion uses the
    annoyance threshold. summary: already loaded by the caller (None: load
    it here; no saved summary yet = start a new one).
    """
    from datetime import datetime

    if summary is None:
        try:
            summary = _load_summary(subject)
        except FileNotFoundError:
            summary = {"subject": subject}
    changed = False
    if device_range is not None:
        for key, value in zip(("minimum_intensity", "maximum_intensity"),
                              device_range):
            if key not in summary:
                summary[key] = float(value)
                changed = True
    if "minimum_intensity" not in summary or "maximum_intensity" not in summary:
        raise ValueError("The device intensity range is unknown: start the "
                         "stage with the configured minimum/maximum intensity.")
    lowest = float(summary["minimum_intensity"])
    highest = float(summary["maximum_intensity"])

    # a key saved as None = measured but not found: not asked, the stages
    # use their fallback values
    missing = [key for key in needed if key not in summary]
    if missing:
        print("\nThis participant has no saved "
              + ", ".join(MANUAL_LABELS[key] for key in missing)
              + " (the stage that measures it was not run). "
              "Enter the value(s) by hand.")
    manual = summary.setdefault("manually_entered_values", {})
    for key in missing:
        default = None
        if key == "safe_ceiling" and summary.get("annoyance_threshold") is not None:
            # same rule as calculate_safe_ceiling: 0.1 below the pain threshold
            suggestion = min(highest, float(summary["annoyance_threshold"]) - 0.1)
            default = round(suggestion, 3) if suggestion > lowest else None
        value = _ask_value(MANUAL_LABELS[key], lowest, highest, default)
        if (key == "pleasure_threshold" and summary.get("safe_ceiling") is not None
                and value > float(summary["safe_ceiling"])):
            print(f"Note: the pleasure threshold {value:.3f} is above the "
                  f"safe ceiling {float(summary['safe_ceiling']):.3f}.")
        summary[key] = value
        for companion, companion_value in COMPANIONS.get(key, {}).items():
            summary.setdefault(companion, companion_value)
        manual[key] = {"value": value,
                       "time": datetime.now().isoformat(timespec="seconds")}
        print(f"{MANUAL_LABELS[key].capitalize()}: {value:.3f} (entered by hand)")
        changed = True
    if not manual:
        summary.pop("manually_entered_values")
    if changed:
        _save_summary(subject, summary)
    return summary
