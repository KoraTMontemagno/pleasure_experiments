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
