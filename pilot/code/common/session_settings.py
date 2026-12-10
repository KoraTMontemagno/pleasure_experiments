"""Session-wide settings from parameters.json that several screens need.

Set once per session by configure(config) (wrapper.run_experiment and
duration_pilot.run_pilot); the screens read them from here instead of every
stage function passing them along.

    "breaks": {"min_seconds": 30, "max_seconds": 180}
        rest breaks: the participant can continue after min_seconds and is
        told the break is over after max_seconds
    "free_stimulation": {"enabled": true, "steps_to_maximum": 150,
                         "maximum_intensity": 1.0}
        optional free use of the vibrator at the end of the session. LEFT /
        RIGHT slide the intensity like the VAS (holding the key keeps it
        sliding): one key event = 1/steps_to_maximum of the range (the VAS
        uses 100, so 150 is a bit slower). maximum_intensity defaults to
        pleasure_pipeline.maximum_intensity
"""

BREAK_DEFAULTS = {"min_seconds": 30, "max_seconds": 180}
FREE_STIMULATION_DEFAULTS = {"enabled": True, "steps_to_maximum": 150,
                             "maximum_intensity": None}

breaks = dict(BREAK_DEFAULTS)
free_stimulation = {**FREE_STIMULATION_DEFAULTS, "maximum_intensity": 1.0}


def _number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SystemExit(f"{name} must be a number.")
    return float(value)


def configure(config):
    """Read and check the "breaks" and "free_stimulation" sections."""
    section = {**BREAK_DEFAULTS, **config.get("breaks", {})}
    minimum = _number(section["min_seconds"], "breaks.min_seconds")
    maximum = _number(section["max_seconds"], "breaks.max_seconds")
    if not 0 <= minimum <= maximum:
        raise SystemExit("breaks: 0 <= min_seconds <= max_seconds is required.")

    free = {**FREE_STIMULATION_DEFAULTS, **config.get("free_stimulation", {})}
    if not isinstance(free["enabled"], bool):
        raise SystemExit("free_stimulation.enabled must be true or false.")
    steps = free["steps_to_maximum"]
    if isinstance(steps, bool) or not isinstance(steps, int) or steps < 1:
        raise SystemExit("free_stimulation.steps_to_maximum must be a whole "
                         "number >= 1.")
    device_maximum = float(
        config.get("pleasure_pipeline", {}).get("maximum_intensity", 1.0))
    top = free["maximum_intensity"]
    top = device_maximum if top is None else _number(
        top, "free_stimulation.maximum_intensity")
    if not 0 < top <= 1:
        raise SystemExit("free_stimulation.maximum_intensity must be in (0, 1].")

    breaks.update(min_seconds=minimum, max_seconds=maximum)
    free_stimulation.update(enabled=free["enabled"], steps_to_maximum=steps,
                            maximum_intensity=top)
