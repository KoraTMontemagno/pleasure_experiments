"""Point-and-click launcher for the duration x intensity pilot.

Run:  python duration_pilot_launcher.py

Separate from launcher.py (the main pleasure experiment), but it works the
same way and reuses its dialogs: the experimenter picks participant, language
and options in a dialog, then the launcher runs duration_pilot.py unchanged
and answers its terminal prompts with dialog boxes:

    - "data already exist" -> Yes/No dialog
    - experimenter review at breaks -> Continue / Stop dialog

Pilot design (intensities, durations, trials per condition, habituation
trials) comes from the "duration_pilot" section of parameters.json and is
shown in the first dialog; edit parameters.json to change it.

Every run writes a full log to data/sub-<ID>/logs/. The live QC monitor
(code/monitoring/qc_monitor.py --pilot: only habituation + pilot trials)
opens in its own window when the participant window opens.
Simulation mode runs without the vibrator and saves data as sub-sim<ID>.
"""
import builtins
import copy
import os
import sys
from datetime import datetime
from pathlib import Path

# folder containing pleasure_experiments/, needed to import the launcher
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

# Importing launcher sets the working directory, sys.path and the
# always-on-top dialogs, exactly as for the main experiment.
from pleasure_experiments.pilot.launcher import (  # noqa: E402
    HERE,
    LANGUAGES,
    REAL_WINDOW,
    ask_review,
    ask_text,
    ask_yes_no,
    existing_participants,
    message,
    read_parameters,
    recent_output,
    run_record,
    start_qc_with_window,
    stop_monitor,
    visual,
    _values,
)
import pleasure_experiments.pilot.launcher as launcher  # noqa: E402
from pleasure_experiments.pilot import duration_pilot
from psychopy import gui  # noqa: E402

from pleasure_experiments.pilot import wrapper  # noqa: E402
from pleasure_experiments.pilot.code.common import experiment_progress as progress  # noqa: E402

# Per-trial pilot lines stay in the terminal and the log, not in dialogs.
# log_trial pads the phase label, so two spaces match trial lines only (not
# "Duration pilot stopped early ..." / "Duration pilot completed.").
launcher.NOISE = launcher.NOISE + ("Duration pilot  ", "Pilot habituation  ")


def pilot_design_text(config):
    pilot = {**duration_pilot.DEFAULTS, **config.get("duration_pilot", {})}
    n_conditions = len(pilot["intensities"]) * len(pilot["durations"])
    n_main = n_conditions * pilot["trials_per_condition"]
    return (f"Intensities: {pilot['intensities']}   durations (s): {pilot['durations']}\n"
            f"{pilot['trials_per_condition']} trials per condition -> {n_main} main trials, "
            f"{pilot['habituation_trials']} habituation trials\n"
            "(change these in parameters.json, section \"duration_pilot\")")


def choose_participant(choice, config, last):
    """Participant and options. False if closed (quit)."""
    known = [s for s in existing_participants() if not s.startswith("sim")]
    dlg = gui.Dlg(title="Duration x intensity pilot")
    if last:
        dlg.addText(last)
        dlg.addText("")
    dlg.addText(pilot_design_text(config))
    if known:
        dlg.addText("Participants with data: " + ", ".join(known))
    dlg.addField("Participant ID", initial=choice["participant"])
    dlg.addField("Language", choices=LANGUAGES, initial=choice["language"])
    dlg.addField("Practice (key and rating-scale practice)",
                 initial=choice["practice"])
    dlg.addField("Excitement VAS + reposition every n trials (0 = off)",
                 initial=str(choice["arousal"]))
    dlg.addField("Automatic mode (skip experimenter reviews at breaks)",
                 initial=choice["automatic"])
    dlg.addField("Simulation (no vibrator, debugging only)",
                 initial=choice["sim"])
    dlg.addField("Live experimenter monitor (habituation + pilot trials)",
                 initial=choice["qc"])
    data = dlg.show()
    if not dlg.OK:
        return False
    participant, language, practice, arousal, automatic, sim, qc = _values(dlg, data)
    participant = str(participant).strip()
    try:
        arousal = int(str(arousal).strip() or 0)
        if arousal < 0:
            raise ValueError
    except ValueError:
        message("Excitement VAS", "Enter a whole number of trials (0 = off).")
        return choose_participant(choice, config, last)
    if not participant or any(c in participant for c in r' \/:*?"<>|'):
        message("Participant ID", "Enter a participant ID without spaces "
                "or special characters.")
        return choose_participant(choice, config, last)
    choice.update(participant=participant, language=language,
                  practice=bool(practice), arousal=arousal,
                  automatic=bool(automatic), sim=bool(sim), qc=bool(qc))
    return True


def data_id(choice):
    return f"sim{choice['participant']}" if choice["sim"] else choice["participant"]


def has_data(subject):
    """True if sub-<ID>/ holds files other than launcher logs."""
    folder = progress.subject_dir(subject)
    return folder.is_dir() and any(
        path.is_file() and path.relative_to(folder).parts[0] != "logs"
        for path in folder.rglob("*"))


def make_input(subject, had_data):
    """Replacement for input(): the pilot's prompts are answered by dialogs."""

    def gui_input(prompt=""):
        print(prompt, end="")
        lower = prompt.lower()
        review = progress.parse_review(prompt)
        if "subject number" in lower:
            answer = subject
        elif review:
            answer = ask_review(review)
        elif "data already exists" in lower and not had_data:
            answer = "y"  # only the launcher's own log files: nothing to protect
        elif "data already exists" in lower:
            answer = ask_yes_no(
                "Data already exist for this participant.\n"
                "Run the duration pilot anyway? (earlier pilot files are overwritten)",
                context=recent_output.recent(3),
            )
        elif "y/n" in lower:
            answer = ask_yes_no(prompt.strip(), context=recent_output.recent())
        else:
            answer = ask_text(prompt)
        print(answer)
        return answer

    return gui_input


def main():
    base_config = read_parameters()
    pipeline = base_config.get("pleasure_pipeline", {})
    choice = {
        "participant": "",
        "language": pipeline.get("language", "it"),
        "practice": pipeline.get("practice", True),
        "arousal": pipeline.get("arousal_every_n_trials", 0),
        "automatic": pipeline.get("automatic_mode", False),
        "sim": False,
        "qc": True,
    }
    monitor = {"process": None, "subject": None}
    real_input = builtins.input
    real_stdout = sys.stdout
    sys.stdout = recent_output

    last = ""
    try:
        while True:
            config = copy.deepcopy(read_parameters())  # re-read: may be edited
            if not choose_participant(choice, config, last):
                break
            config.setdefault("pleasure_pipeline", {}).update(
                language=choice["language"],
                practice=choice["practice"],
                arousal_every_n_trials=choice["arousal"],
                automatic_mode=choice["automatic"],
            )

            if not wrapper.check_dependencies(simulate_device=choice["sim"]):
                message("Missing packages", "Some Python packages are missing "
                        "(see the terminal). Install them, or use Simulation.")
                continue

            subject = data_id(choice)
            had_data = has_data(subject)  # before this run's log file exists
            log_file = (progress.subject_dir(subject) / "logs"
                        / f"{datetime.now():%Y%m%d_%H%M%S}_duration_pilot.txt")
            recent_output.start_log(log_file)
            if monitor["process"] is not None and (
                not choice["qc"] or monitor["subject"] != subject
            ):
                stop_monitor(monitor)
            if choice["qc"]:
                start_qc_with_window(monitor, subject, ("--pilot",))
            print(f"Participant {subject}\nStage: duration x intensity pilot")
            print(run_record(config))
            if choice["sim"]:
                print(f"*** SIMULATION: no vibrator. Data saved as sub-{subject}. ***")
            builtins.input = make_input(subject, had_data)
            outcome, error = "finished", ""
            try:
                duration_pilot.run_pilot(config, simulate_device=choice["sim"])
            except (SystemExit, KeyboardInterrupt) as exc:
                code = getattr(exc, "code", None)
                outcome = "stopped"
                error = code if isinstance(code, str) else ""
                print(f"Pilot stopped. {error}")
            except Exception as exc:  # noqa: BLE001 - shown to the experimenter
                outcome, error = "error", repr(exc)
                print(f"ERROR: {error}")
            finally:
                builtins.input = real_input
                visual.Window = REAL_WINDOW
                recent_output.stop_log()
                os.chdir(HERE)

            if outcome == "error":
                message("Error", f"The pilot stopped with an error:\n{error}"
                        f"\n\nFull log: {log_file}")
                last = ""
            elif outcome == "stopped":
                last = f"Pilot for sub-{subject} stopped. {error}".strip()
            elif any("stopped early" in line for line in recent_output.lines):
                last = (f"Pilot for sub-{subject} stopped early; partial data "
                        f"were saved. Log: {log_file}")
            else:
                last = f"Pilot for sub-{subject}: done. Log: {log_file}"
    finally:
        sys.stdout = real_stdout
        stop_monitor(monitor)


if __name__ == "__main__":
    main()
