"""What is saved for a participant, shared by the launcher and the QC monitor.

Pure file reading (no PsychoPy), so it can run in the monitor process and be
tested. Paths are relative to the experiment folder (pleasure_experiments/),
where the launcher and wrapper.py run.
"""

import csv
import json
import re
from pathlib import Path

from .pleasure_outputs import RESPONSE_LABELS  # noqa: F401 (used by the QC monitor)

DATA_ROOT = Path("data")

# label shown to the experimenter -> answer to wrapper.py's "Select what to run"
FULL, ANNOYANCE, PLEASURE, VALIDATION, FINAL = (
    "1. Full pipeline (all stages)",
    "2. Annoyance threshold only",
    "3. Pleasure threshold only",
    "4. Validation only",
    "5. Final experiment only",
)
STEPS = {FULL: "1", ANNOYANCE: "2", PLEASURE: "3", VALIDATION: "4", FINAL: "5"}

# name -> (folder, file name after "sub-<ID>_")
TABLES = {
    "annoyance": ("pain", "annoyance_trial_data_detailed.csv"),
    "pleasure": ("pleasure", "pleasure_trial_data_detailed.csv"),
    "validation": ("validation", "pleasure_validation_trials.csv"),
    "habituation": ("experiment", "pleasure_habituation_trials.csv"),
    "final": ("experiment", "pleasure_final_trials.csv"),
    "events": ("experiment", "participant_events.csv"),
    "timing": ("experiment", "trial_timing.csv"),       # one row per stimulus
    "planned": ("experiment", "planned_order.csv"),     # habituation/final order
    "arousal": ("experiment", "arousal_ratings.csv"),   # excitement VAS
    # duration x intensity pilot (code/duration_pilot/duration_pilot.py)
    "pilot_habituation": ("experiment", "duration_pilot_habituation_trials.csv"),
    "pilot": ("experiment", "duration_pilot_trials.csv"),
    "pilot_planned": ("experiment", "duration_pilot_planned_order.csv"),
}
# tables that hold trials of one stage (not events/timing/planned)
STAGE_TABLES = ("annoyance", "pleasure", "validation", "habituation", "final")
PILOT_STAGE_TABLES = ("pilot_habituation", "pilot")


def subject_dir(subject, root=DATA_ROOT):
    return Path(root) / f"sub-{subject}"


def table_path(subject, name, root=DATA_ROOT):
    folder, suffix = TABLES[name]
    return subject_dir(subject, root) / folder / f"sub-{subject}_{suffix}"


def read_rows(path):
    """CSV rows as dicts; [] if missing. Tolerates a file being written."""
    try:
        with open(path, newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))
    except (OSError, csv.Error, UnicodeDecodeError):
        return []


def read_summary(subject, root=DATA_ROOT):
    path = (subject_dir(subject, root) / "pleasure"
            / f"sub-{subject}_pleasure_pipeline_summary.json")
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


def load(subject, root=DATA_ROOT):
    """Everything saved for one participant: summary + one row list per table."""
    data = {name: read_rows(table_path(subject, name, root)) for name in TABLES}
    data["summary"] = read_summary(subject, root)
    return data


def number(value, default=None):
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    return result if result == result else default  # NaN -> default


def response_code(value):
    code = number(value)
    return None if code is None else int(code)


def progress(subject, final_trials_per_intensity, root=DATA_ROOT):
    """Which stages are done (from the summary and the trial files)."""
    data = load(subject, root)
    summary = data["summary"]
    n_final = final_trials_per_intensity * 3
    return {
        "annoyance_done": "safe_ceiling" in summary,
        "pleasure_done": "pleasure_threshold" in summary,
        "validation_done": "final_intensities" in summary,
        "final_trials": len(data["final"]),
        "final_expected": n_final,
        "final_done": len(data["final"]) >= n_final,
        "any_data": subject_dir(subject, root).is_dir(),
        "summary": summary,
    }


def available_steps(state):
    """Every stage can be started: values from earlier stages that are not
    saved are asked from the experimenter (pipeline_state.load_or_ask)."""
    return [FULL, ANNOYANCE, PLEASURE, VALIDATION, FINAL]


def next_step(state):
    if not state["annoyance_done"]:
        return FULL
    if not state["pleasure_done"]:
        return PLEASURE
    if not state.get("validation_done"):
        return VALIDATION
    return FINAL


def progress_text(state):
    """Short status lines for the step dialog."""
    summary = state["summary"]

    def value(key):
        if key in summary and summary[key] is None:
            return "not found (fallback used)"
        found = number(summary.get(key))
        return "-" if found is None else f"{found:.3f}"

    hint = ("Any stage can be started; values from earlier stages that are "
            "missing are asked first.")
    lines = []
    if not state["any_data"]:
        return "No data saved yet for this participant.\n" + hint
    if state["annoyance_done"]:
        lines.append(f"Annoyance threshold: {value('annoyance_threshold')}   "
                     f"safe ceiling: {value('safe_ceiling')}")
    else:
        lines.append("Annoyance threshold: not done")
    if state["pleasure_done"]:
        lines.append(f"Pleasure threshold: {value('pleasure_threshold')}")
    else:
        lines.append("Pleasure threshold: not done")
    levels = summary.get("final_intensities")
    if levels:
        lines.append("Validation done - final intensities: "
                     + ", ".join(f"{float(level):.3f}" for level in levels))
    else:
        lines.append("Validation: not done")
    lines.append(f"Final trials saved: {state['final_trials']}"
                 f"/{state['final_expected']}")
    manual = summary.get("manually_entered_values") or {}
    if manual:
        lines.append("Entered by hand: " + ", ".join(sorted(manual)))
    lines.append(hint)
    return "\n".join(lines)


_REVIEW = re.compile(
    r"Experimenter review\s*[—-]\s*(?P<title>[^\n]*)\n(?P<message>.*)\n"
    r"(?P<options>ENTER: continue[^\n]*)",
    re.S,
)
_MANUAL = re.compile(r"M: enter a manual (?P<label>.+?)\s*:?\s*$")


def parse_review(prompt):
    """psychopy_fun.show_break_review's terminal prompt -> its parts.

    Returns dict(title, message, manual_label) or None if not a review prompt.
    manual_label is None when no manual value can be entered.
    """
    match = _REVIEW.search(prompt)
    if not match:
        return None
    manual = _MANUAL.search(match["options"].strip())
    return {
        "title": match["title"].strip(),
        "message": match["message"].strip(),
        "manual_label": manual["label"] if manual else None,
    }


# -- experimenter decisions (validation menu) -------------------------------
# The pipeline asks them in the terminal; the launchers turn the same prompt
# text into dialogs, so the format lives here, next to its parser.

def format_choice_prompt(title, message, options):
    """'Experimenter decision — <title>\\n<message>\\nChoose: [1] a | [2] b: '"""
    choices = " | ".join(f"[{key}] {label}" for key, label in options)
    return f"\nExperimenter decision — {title}\n{message}\nChoose: {choices}: "


_CHOICE = re.compile(
    r"Experimenter decision\s*[—-]\s*(?P<title>[^\n]*)\n(?P<message>.*)\n"
    r"Choose: (?P<options>\[.*?)\s*:\s*$",
    re.S,
)


def parse_choice(prompt):
    """format_choice_prompt's text -> dict(title, message, options) or None."""
    match = _CHOICE.search(prompt)
    if not match:
        return None
    options = []
    for part in match["options"].split(" | "):
        key, _, label = part.strip().partition("] ")
        options.append((key.lstrip("["), label.strip()))
    return {"title": match["title"].strip(), "message": match["message"].strip(),
            "options": options}


def format_levels_prompt(current, lowest, highest, what="validation"):
    """Three intensities; current=None: nothing to keep (Q stops)."""
    prompt = (f"Enter {what} intensities: minimum threshold maximum "
              f"(allowed {lowest:.3f}-{highest:.3f})")
    if current is not None:
        levels = " ".join(f"{level:.3f}" for level in current)
        return prompt + f", or press ENTER to keep {levels}: "
    return prompt + ", or Q to stop: "


_LEVELS = re.compile(
    r"Enter (?P<what>\w+) intensities: minimum threshold maximum "
    r"\(allowed (?P<low>[\d.]+)-(?P<high>[\d.]+)\)"
    r"(?:, or press ENTER to keep (?P<current>[\d. ]+?)|, or Q to stop)\s*:\s*$",
    re.S,
)


def parse_levels_prompt(prompt):
    """format_levels_prompt's text -> dict(what, current, low, high) or None
    (current is None when there is nothing to keep)."""
    match = _LEVELS.search(prompt)
    if not match:
        return None
    current = (tuple(float(v) for v in match["current"].split())
               if match["current"] else None)
    return {"what": match["what"], "current": current,
            "low": float(match["low"]), "high": float(match["high"])}


def format_value_prompt(label, lowest, highest, default=None):
    """A value a skipped stage would have saved, entered by hand."""
    prompt = (f"Missing value: enter the {label} "
              f"(allowed {lowest:.3f}-{highest:.3f})")
    if default is not None:
        return prompt + f", or press ENTER to use {default:.3f}: "
    return prompt + ", or Q to stop: "


_VALUE = re.compile(
    r"Missing value: enter the (?P<label>.+?) "
    r"\(allowed (?P<low>[\d.]+)-(?P<high>[\d.]+)\)"
    r"(?:, or press ENTER to use (?P<default>[\d.]+)|, or Q to stop)\s*:\s*$",
    re.S,
)


def parse_value_prompt(prompt):
    """format_value_prompt's text -> dict(label, low, high, default) or None."""
    match = _VALUE.search(prompt)
    if not match:
        return None
    return {"label": match["label"], "low": float(match["low"]),
            "high": float(match["high"]),
            "default": float(match["default"]) if match["default"] else None}


def parse_levels(text):
    """'0.2 0.35 0.5' or '0.2, 0.35, 0.5' -> (0.2, 0.35, 0.5); ValueError if
    not exactly three numbers."""
    values = [float(v) for v in text.replace(",", " ").split()]
    if len(values) != 3:
        raise ValueError("Enter exactly three numbers: minimum threshold maximum.")
    return tuple(values)
