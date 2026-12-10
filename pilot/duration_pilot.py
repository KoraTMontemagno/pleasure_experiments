"""Run the duration x intensity pilot.

    python pleasure_experiments/duration_pilot.py [--simulate-device]

Settings: the "duration_pilot" section of parameters.json; timing (jitters,
min_ISI, ISI_jitter) and participant settings (language, practice,
arousal_every_n_trials, automatic_mode, final_break_interval) are shared with
the main pipeline so the pilot runs under the same principles.
"""

import argparse
import os
import sys
from pathlib import Path

# folder containing pleasure_experiments/, so the imports work from any folder
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

# wrapper sets the Matplotlib backend on import and owns the shared helpers
from pleasure_experiments.pilot.wrapper import (  # noqa: E402
    CONFIG_PATH,
    EXPERIMENT_DIR,
    PROJECT_DIR,
    check_dependencies,
    load_config,
)


DEFAULTS = {
    "intensities": [0.3, 0.6, 0.9],
    "durations": [0.5, 1.5, 2.5],
    "trials_per_condition": 10,
    "habituation_trials": 5,
}


def _pilot_settings(config):
    pipeline = config.get("pleasure_pipeline", {})
    pilot = {**DEFAULTS, **config.get("duration_pilot", {})}

    min_isi = float(config["min_ISI"])
    isi_jitter = float(config.get("ISI_jitter", 0))
    if not 0 <= isi_jitter <= min_isi:
        raise SystemExit("ISI_jitter must be between 0 and min_ISI.")
    for key in ("trials_per_condition", "habituation_trials"):
        value = pilot[key]
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise SystemExit(f"duration_pilot.{key} must be a whole number >= 0.")
    if pilot["trials_per_condition"] < 1:
        raise SystemExit("duration_pilot.trials_per_condition must be >= 1.")
    maximum = float(pipeline.get("maximum_intensity", 1.0))
    if any(float(level) > maximum for level in pilot["intensities"]):
        raise SystemExit(
            f"duration_pilot.intensities exceed pleasure_pipeline."
            f"maximum_intensity ({maximum})."
        )
    language = pipeline.get("language", "en")
    if language not in {"en", "it"}:
        raise SystemExit("pleasure_pipeline.language must be 'en' or 'it'.")
    arousal_every = pipeline.get("arousal_every_n_trials", 0)
    if not isinstance(arousal_every, int) or isinstance(arousal_every, bool) \
            or arousal_every < 0:
        raise SystemExit("pleasure_pipeline.arousal_every_n_trials must be a "
                         "whole number >= 0 (0 = off).")

    return {
        "intensities": [float(level) for level in pilot["intensities"]],
        "durations": [float(duration) for duration in pilot["durations"]],
        "trials_per_condition": pilot["trials_per_condition"],
        "habituation_trials": pilot["habituation_trials"],
        "jitter_wait": config["jitter_wait"],
        "jitter_response": config["jitter_response"],
        "min_isi": min_isi,
        "isi_jitter": isi_jitter,
        "language": language,
        "automatic_mode": bool(pipeline.get("automatic_mode", False)),
        "practice": bool(pipeline.get("practice", True)),
        "arousal_every": arousal_every,
        "break_interval": pilot.get(
            "break_interval", pipeline.get("final_break_interval", 10)),
    }


def run_pilot(config, simulate_device=False):
    if str(PROJECT_DIR) not in sys.path:
        sys.path.insert(0, str(PROJECT_DIR))
    os.chdir(EXPERIMENT_DIR)  # data/ and vibrator_status.json, as in wrapper

    from pleasure_experiments.pilot.code.common import repeat_vibration
    from pleasure_experiments.pilot.code.duration_pilot.duration_pilot import run_duration_pilot
    from pleasure_experiments.pilot.code.common.pleasure_outputs import check_thresholds_files

    from pleasure_experiments.pilot.code.common import session_settings

    settings = _pilot_settings(config)
    # rest-break limits and the optional free stimulation at the end
    session_settings.configure(config)
    n_conditions = len(settings["intensities"]) * len(settings["durations"])
    n_main = n_conditions * settings["trials_per_condition"]
    print(
        "\nDuration x intensity pilot\n"
        f"  intensities: {settings['intensities']}\n"
        f"  durations (s): {settings['durations']}\n"
        f"  {settings['trials_per_condition']} trials per condition -> "
        f"{n_main} main trials, {settings['habituation_trials']} habituation trials\n"
        f"  practice: {settings['practice']}, excitement VAS every "
        f"{settings['arousal_every']} trials, break every "
        f"{settings['break_interval']} trials"
    )

    subject = input(
        "\nInput subject number (check it first, so existing data are not "
        "overwritten): \n"
    ).strip()
    if not subject:
        raise SystemExit("A subject number is required.")
    if not check_thresholds_files(subject, directories=["data"]):
        raise SystemExit("Pilot cancelled.")
    seed = sum(ord(character) for character in subject)

    if not simulate_device:
        try:
            repeat_vibration.connect()
        except Exception as exc:  # noqa: BLE001 - shown to the experimenter
            raise SystemExit(f"Could not connect to the vibrator: {exc}") from exc

    try:
        records = run_duration_pilot(
            subject=subject,
            seed=seed,
            simulate_device=simulate_device,
            **settings,
        )
        if len(records) < n_main:
            print("\nDuration pilot stopped early; partial data were saved.")
        else:
            print("\nDuration pilot completed.")
    except (FileNotFoundError, KeyError, ValueError) as exc:
        raise SystemExit(f"Could not run the duration pilot: {exc}") from exc
    finally:
        repeat_vibration.disconnect()


def main():
    parser = argparse.ArgumentParser(
        description="Run the stimulus duration x intensity pilot.")
    parser.add_argument(
        "--simulate-device",
        action="store_true",
        help="skip vibrator output while keeping PsychoPy and response prompts active",
    )
    args = parser.parse_args()
    if not check_dependencies(simulate_device=args.simulate_device):
        raise SystemExit(1)
    run_pilot(load_config(CONFIG_PATH), simulate_device=args.simulate_device)


if __name__ == "__main__":
    main()
