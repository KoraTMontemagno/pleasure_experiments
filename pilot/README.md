# Pleasure vibration pipeline

The wrapper runs three stages:

1. **Annoyance threshold:** an adaptive Psi staircase where right-arrow means the
   vibration felt annoying or painful.
2. **Pleasure threshold:** an adaptive Psi staircase capped at the annoyance
   estimate minus the configured safety margin. Left means not pleasurable,
   right means pleasurable, and down means painful/annoying.
3. **Validation:** the minimum, pleasure threshold, and maximum are each
   presented twice in an interleaved six-trial cycle. Each level must receive
   two non-painful/non-annoying responses. If any level is painful/annoying,
   the range is adjusted and the entire six-trial cycle restarts (at most
   3 cycles). If a cycle
   has no painful and no pleasurable response at all, all three levels are
   raised by `validation_adjustment_step` (0.1) and retested, if a cycle is
   left (any pain at the raised levels goes back to the previous cycle's
   levels and ends the validation); the raise is limited only by the device maximum, not the safe
   ceiling, since the pain threshold may rise with excitement (manual mode:
   offered as the suggested intensities). Adjacent levels are 0.1–0.2 apart,
   so minimum to maximum spans 0.2–0.4. Every validation response is logged.
4. **Fixed pleasure trials:** the validated minimum, threshold, and maximum
   are used as the three final intensity levels. `final_trials_per_intensity`
   sets the number of trials at each level (30 means 90 total); the schedule
   is shuffled with no adjacent repeats. `final_break_interval` controls how
   often break screens appear across the full trial sequence (10 means after
   every 10 trials; 0 disables scheduled breaks).

Painful/annoying responses in the pleasure-threshold stage are recorded as
`1000`, excluded from `Psi.addData`, and followed by a lower intensity. The Psi
posterior is unchanged for an excluded response; its selected stimulus index is
retargeted so the next valid answer updates the posterior for the intensity
actually delivered.

Thresholding trials ask only for the binary response and do not show the VAS.
Validation trials ask only for the binary response. After validation, three
habituation trials at the validated threshold are administered before the final
trials; those habituation trials and the final trials each include a separate
0-100 VAS screen after the binary choice. Participants use LEFT/RIGHT to move
the cursor along the visible scale line and UP to confirm. The scale has no
middle tick, and the binary choices disappear during the VAS. One second after
confirming the VAS (or the binary response in thresholding/validation), the
fixation cross returns. VAS values are logged as `intensity_rating` for the
post-validation habituation and final trials.

The annoyance threshold stage includes configured habituation; the pleasure
threshold stage has no habituation. If four maximum-intensity trials in the
annoyance stage are pain-free, threshold testing ends early and the pleasure
stage ceiling is set to the configured device maximum (1.0 by default).

During participant-facing screens, the corner controls are available:

- Press **O** to record an orgasm. The experiment displays a fixation message
  and pauses until the participant presses **S**, then resumes the remaining
  stimuli. Orgasm events are written to
  `experiment/sub-<participant>_participant_events.csv` and counted in trial
  logs.
- Press **E** to quit. Completed trials and participant events remain saved.
- During pleasure trials, use LEFT/RIGHT only to report whether the sensation
  was pleasurable. There is no separate pain/annoyance response; press **E**
  to stop if you feel pain or discomfort.

After reading the pain-threshold instructions and before the first vibration,
participants practise E (stop), LEFT/RIGHT (pleasure response), and O/S (pause
and resume) without stimulation. These practice screens show the pleasure
question, No/Yes choices, and the on-screen stop reminder. When the VAS is
introduced before the pleasure-threshold trials, participants practise rating a
very strong, not pleasurable vibration above a very faint, pleasurable one.
The practice explains that VAS measures vibration intensity, not pleasure.

The pleasure response is binary (LEFT/RIGHT). A participant who feels pain or
discomfort can stop with E; the experiment does not ask them to use a separate
pain/annoyance response key.

## Project layout

```text
launcher.py                 GUI launcher, main experiment (thresholds -> final experiment)
duration_pilot_launcher.py  GUI launcher, duration x intensity pilot
wrapper.py                  terminal entry point, main experiment
duration_pilot.py           terminal entry point, duration x intensity pilot
parameters.json             all settings (shared timing + one section per part)
code/
  common/            screens, trials, responses, device, outputs, pipeline progress
  threshold/         annoyance + pleasure thresholds (Psi), safe ceiling
  final_experiment/  validation, habituation, final trials, full-pipeline runner
  duration_pilot/    duration x intensity pilot
  monitoring/        live experimenter monitor (qc_monitor.py) and its plots
tools/               storyboard.py, visualize_data.py (offline, not needed in a session)
tests/
```

Run everything from this folder. The launchers ask for the participant and
options in dialogs, answer the wrappers' terminal prompts with dialog boxes,
write a log to `data/sub-<ID>/logs/`, and open the live monitor next to the
participant window.

## Setup and run

Install dependencies into the Python environment used for the experiment:

```bash
python -m pip install -r requirements.txt
```

Start Intiface for a real device run, then launch:

```bash
python wrapper.py
```

Enter the participant ID, choose a stage, and follow the on-screen prompts.
You can run the complete pipeline with option `1`, or run a stage independently:

1. Choose option `2` to estimate the annoyance threshold. This saves the
   annoyance estimate and configured intensity limits.
2. Choose option `3` to estimate the pleasure threshold. It loads the saved
   annoyance threshold, calculates a proposed safe ceiling, and lets the
   experimenter accept or manually enter a ceiling in the terminal.
3. Choose option `4` to validate minimum, threshold, and maximum, then run the
   final fixed-intensity trials. It loads both saved thresholds and runs the
   pseudorandomized trials at the three validated levels.

Run stages 2 and 3 first if you choose option 4 directly. Each threshold stage
updates `sub-<participant>_pleasure_pipeline_summary.json`, so the next stage
can resume from the saved results. The wrapper checks for existing participant
data before proceeding.

During the complete pipeline, one PsychoPy window remains open through the
threshold stages, reviews, and final trials. During experimenter reviews the
participant sees only a break message; threshold and intensity details are
shown in the terminal, not on the participant display. In the terminal, press
ENTER to continue or Q to stop. After the pleasure threshold estimate, press M
in the terminal to enter a manual threshold if needed. During ceiling review,
press M to set the ceiling manually; it must remain within the configured device
intensity range. The summary JSON records the estimated and selected ceiling
and whether it was overridden. The annoyance estimate is used to calculate the
proposed ceiling, but is not separately presented for experimenter review.

Set `pleasure_pipeline.automatic_mode` to `true` to skip experimenter input at
ceiling, threshold, validation, final-intensity, and between-block reviews.
Automatic mode keeps the wrapper's stage and participant-ID prompts; it does
not remove participant response/ready screens. It raises a calculated ceiling
below 0.5 to 0.5, capped at the configured device maximum. This deliberately
overrides the calculated annoyance-based ceiling. If no symmetric range can be
selected around the pleasure threshold, it uses the fallback validation
intensities (see "When a threshold is not found" below); these may exceed the
calculated annoyance-based ceiling, but never the device range. Automatic mode
is disabled by default.

To run the PsychoPy displays and collect responses without sending device
commands, use:

```bash
python wrapper.py --simulate-device
```

Simulation still requires PsychoPy and its display dependencies; it only skips
the Buttplug/Intiface device output.

To simulate a synthetic participant headlessly (without PsychoPy, a display,
or a connected device), run:

```bash
python synthetic_agent_participant_plots/simulate_agent.py --seed 123
```

By default, the simulated participant has a pain threshold of `0.65` with
Gaussian response spread `0.2`, and a pleasure threshold of `0.35` with spread
`0.3`. The spread is the psychometric curve's sigma, not the Psi posterior's
threshold uncertainty. The simulation delivers the same stimuli as a real
automatic-mode session, with the settings of `parameters.json`: pain
familiarisation (`habituation`) and staircase (`annoyance_ntrials`), the
ceiling (automatic 0.5 floor, 0.5 fallback without a pain threshold), the
pleasure familiarisation (5) and staircase (`pleasure_ntrials`) unless it is
skipped, the validation (up to 3 blocks, with the real raise/lower/fallback
rules), the post-validation habituation (one trial per level) and the final
trials (3 x `final_trials_per_intensity`). Like the real session it never
stops on its own: painful trials are counted. It also accounts for the
pleasure VAS after habituation and final trials ("No" = 0 without the scale),
the excitement checks (start, every `arousal_every_n_trials`, end), the rest
breaks, and the duration of every trial (at least `min_ISI` +- `ISI_jitter`),
and prints the stimuli, breaks and estimated minutes per phase. Durations the
participant controls are assumptions (constants at the top of
`simulate_agent.py`: answer 1.5 s, VAS 4 s, excitement check 8 s, breaks
ended at `breaks.min_seconds`), and the VAS ratings come from a simple model.
Instruction/practice screens, orgasm pauses and E are not simulated. Override assumptions with `--pain-threshold`,
`--pain-spread`, `--pleasure-threshold`, `--pleasure-spread`,
`--annoyance-trials`, `--pleasure-trials`, and `--seed`. It prints the fitted
thresholds, selected ceiling, validation cycles, and final-trial outcome; it
does not write participant data files.

To see, for simulated agents, the same overview figure the experimenter
monitor saves for every subject (staircases with estimate ± 2 SD, validation /
habituation / final trials, summary; true thresholds as dashed lines), plus a
group figure (true vs estimated thresholds, final intensities, outcomes) and a
CSV:

```bash
python synthetic_agent_participant_plots/plot_agents.py --n-agents 50 --seed 123
```

Output: `synthetic_agent_participant_plots/agent_plots/` (one
`simNN_overview.png` per agent, `group_summary.png`, `agents.csv`). Agents have
stratified pain thresholds 0.1–1.0, pleasure thresholds 0.05–0.9 and response
spreads 0.02–0.3. Excitement ratings are not simulated (that panel stays empty).

To run 50 indicative cases spanning the full `[0, 1]` range, use:

```bash
python synthetic_agent_participant_plots/sweep_agents.py --seed 123
```

This tests the 16 corners of the four-dimensional parameter space plus 34
stratified samples, varying pain threshold, pain-response spread, pleasure
threshold, and pleasure-response spread. It writes one summary row per
simulation to `synthetic_agent_sweep.csv`. Change the case count with
`--cases N` (at least 16 to retain all corners). `--grid-step STEP` instead
runs a full factorial grid, such as `--grid-step 0.5` for 81 cases.
`--replicates N` repeats cases with distinct deterministic seeds. Adaptive
trial counts and output path can be set with `--annoyance-trials`,
`--pleasure-trials`, and `--output`. Zero response spread is modeled as a step
function, with a 50% response probability exactly at the threshold. This sweep
is entirely synthetic and does not launch PsychoPy or contact the device.

## Duration x intensity pilot

```bash
python duration_pilot_launcher.py          # GUI
python duration_pilot.py [--simulate-device]   # terminal
```

Every combination of `duration_pilot.intensities` and
`duration_pilot.durations` in `parameters.json` (default 3 x 3), with
`trials_per_condition` trials each, fully interleaved, after
`habituation_trials` habituation trials. Timing and participant settings
(language, practice, excitement VAS, automatic mode, breaks) are shared with
the main experiment. Outputs go to `data/sub-<ID>/experiment/` as
`sub-<ID>_duration_pilot_*`.

## Visualize recorded data

From this directory, generate participant-wise plots of arousal ratings,
reported vibration intensity (VAS), and binary annoyance/pain responses:

```bash
python tools/visualize_data.py
```

The PNG files are saved in `data/visualizations/`. Each participant has a
separate panel, with elapsed session time on the horizontal axis. To use
another input or output directory, pass `--data-dir` or `--output-dir`.

In `parameters.json`, set `pleasure_pipeline.final_trials_per_intensity` and
`pleasure_pipeline.final_break_interval` to configure the final experiment.
For example, the defaults of 30 and 10 produce 90 total final trials, split
evenly across the three intensities, with breaks after trials 10, 20, and so
on (but not after the last trial).

The wrapper sets Matplotlib to its non-GUI `Agg` backend because the experiment
saves plots instead of opening plot windows. It also removes
`GSETTINGS_SCHEMA_DIR` from the process environment before importing the
experiment GUI libraries. If GTK still aborts on a missing GNOME schema key,
run these checks from the same activated environment and send their output to
the experiment maintainer:

```bash
gsettings list-keys org.gnome.settings-daemon.plugins.xsettings | grep -x antialiasing
printf 'GSETTINGS_SCHEMA_DIR=%s\nGTK_PATH=%s\nGTK_DATA_PREFIX=%s\n' \
  "$GSETTINGS_SCHEMA_DIR" "$GTK_PATH" "$GTK_DATA_PREFIX"
python -c 'import sys, psychopy, matplotlib; print("Python:", sys.executable); print("PsychoPy:", psychopy.__version__); print("Matplotlib backend:", matplotlib.get_backend())'
```

An empty first command result means the system schema does not define the
requested key. Simulation does not bypass PsychoPy/GTK startup, so it will not
fix a GTK schema error by itself.

Check packages without starting the task:

```bash
python wrapper.py --check-dependencies
python wrapper.py --simulate-device --check-dependencies
```

## Starting a stage on its own

Every stage can be started directly (launcher stage list, or wrapper options
2-5), also when the earlier stages were not run for this participant. Values
an earlier stage would have saved are then asked first (a dialog in the
launcher, a prompt in the terminal; Q / Cancel stops):

| Stage started | Asked if not saved |
|---|---|
| Pleasure threshold | annoyance threshold (the safe ceiling is derived from it as usual) |
| Validation | annoyance threshold, safe ceiling (ENTER = annoyance threshold - 0.1), pleasure threshold |
| Final experiment | the three final intensities |

Values must lie within `minimum_intensity`-`maximum_intensity`; the final
intensities must increase, and a maximum above the safe ceiling needs a
confirmation. Hand-entered values are saved in the summary like measured ones
and listed under `manually_entered_values` (value and time); the launcher's
stage dialog shows them as "Entered by hand".

## Breaks, experimenter decisions and free stimulation

**Experimenter decisions (manual mode, `automatic_mode: false`).** While the
experimenter reviews the ceiling or a threshold, or decides on the validation,
the participant sees only "Just wait a moment, the experiment will resume
soon". Before and after every validation block the experimenter chooses (a
dropdown in the launcher, a number in the terminal):

1. run / repeat a validation block with the current intensities
2. change the intensities (three values, increasing, within the device range;
   a maximum above the safe ceiling needs a confirmation)
3. use the intensities suggested by the automatic rule (shown after pain)
4. continue to the final experiment with the current intensities
5. stop

Every decision is saved in the summary (`validation_experimenter_decisions`).
In automatic mode the validation runs by its rule as before.

**Rest breaks.** Between blocks (final experiment, duration pilot), and at
every review in automatic mode, the participant gets a timed break: ENTER
works only after `breaks.min_seconds` (30 s); the screen counts down to
`breaks.max_seconds` (3 min) and then says the break is over. Durations are
saved in `sub-<ID>_breaks.csv`.

**Free stimulation.** After the last trial (main experiment and pilot) the
participant may use the vibrator freely, e.g. to reach an orgasm, or skip it.
LEFT / RIGHT lower / raise the intensity like the VAS (holding the key keeps
it sliding, a bit slower than the VAS: `free_stimulation.steps_to_maximum`
key events from off to `free_stimulation.maximum_intensity`);
O marks the start and S the end of an orgasm; ENTER finishes and the vibrator
is switched off. Every event, with its clock time, is saved in
`sub-<ID>_free_stimulation.csv` (orgasms also in `sub-<ID>_orgasm_events.csv`).
Set `free_stimulation.enabled` to `false` to skip it.

```json
"breaks": {"min_seconds": 30, "max_seconds": 180},
"free_stimulation": {"enabled": true, "steps_to_maximum": 150, "maximum_intensity": 1.0}
```

## When a threshold is not found

The session never stops on its own: only the participant (E) or the
experimenter (Q / "Stop the experiment") can end it. When a value cannot be
measured, the stage saves it as not found (`null` in the summary JSON, with
the reason in `<stage>_threshold_not_found`) and the next stages use fallback
values. The terminal says FALLBACK / NOT FOUND, and the launcher and monitor
show "not found (fallback used)".

| Situation | What happens |
|---|---|
| Annoyance threshold not found (no valid responses) | Pleasure stage ceiling 0.5 (`FALLBACK_CEILING`, capped at the device maximum) |
| Annoyance at the minimum intensity | Threshold saved as the minimum (so below 0.2: excluded, pleasure staircase skipped); validation uses 0.1/0.2/0.3 |
| Pain threshold below 0.2 | `participant_excluded_for_low_pain_threshold` is set (exclude in the analyses), the pleasure staircase is skipped, validation uses 0.1/0.2/0.3 |
| No room for a ceiling below the pain threshold | Pleasure staircase skipped, validation fallback levels |
| Pleasure threshold not found (no valid responses, painful twice in a row at the minimum, no estimate) | Validation uses the fallback levels |
| No symmetric validation range fits (automatic **and** manual mode) | Validation uses the fallback levels |
| Automatic validation not passed, no pleasure at threshold/maximum | Final experiment with the rule's lowered levels, or the lowest levels if they cannot be lowered (`failed_validation_fallback`) |

Fallback validation levels (`fallback_validation_levels`):

- **0.2 / 0.3 / 0.4** by default (also when no threshold is known);
- **0.1 / 0.2 / 0.3** when the pain threshold is below 0.4, or after pain at
  the minimum intensity (pain or pleasure staircase); from there the
  validation pain rules apply, and the participant can stop with E;
- the lowest levels (minimum, +0.1, +0.2) when the set above is outside
  the device range.

In manual mode the fallback levels are only the proposal: the experimenter
can change them in the validation menu before any block. The summary records
`automatic_intensity_fallback_used` and `validation_levels_fallback_reason`.

## Configure

Edit `parameters.json`. Top-level timing settings (seconds, all required
except `ISI_jitter`):

- `duration`: vibration duration of every stimulus.
- `jitter_wait` / `jitter_response`: fixation before / after the vibration,
  each drawn per trial as the value ± 0.5 s.
- `min_ISI` and `ISI_jitter`: every trial lasts at least `min_ISI` ±
  `ISI_jitter` (drawn per trial, uniform); if the participant answers sooner,
  the fixation cross stays on until then. The planned minimum
  (`min_trial_duration`) and the actual `trial_duration` are saved in every
  trial file and shown in the experimenter log.
- `habituation`: familiarisation trials before the annoyance threshold.

The `pleasure_pipeline` settings are:

- `annoyance_ntrials` and `pleasure_ntrials` (required): adaptive trials per
  threshold stage.
- `practice`: run the key and rating-scale practice (`true` / `false`).
- `arousal_every_n_trials`: excitement VAS (and the reposition screen) at the
  start, every n trials and at the end of the thresholds and final trials;
  `0` turns it off.
- `minimum_intensity` / `maximum_intensity`: allowed device intensity range.
- `validation_adjustment_step`: amount to change the validation intensities
  after a painful/annoying response, and the minimum threshold-to-maximum
  distance used for the initial symmetric validation range (default: `0.1`).
- `automatic_mode`: when `true`, automatically accepts experimenter reviews
  and raises the selected pleasure ceiling to at least 0.5 when the device
  maximum permits. It defaults to `false`.
- `language`: question and response-interface language, either `"en"` or
  `"it"` (default: `"en"`).
- `safety_margin_sd`: standard deviations to subtract from the annoyance
  threshold to set the pleasure-stage ceiling (default: 1).
- `final_trials_per_intensity`: number of final trials at each of the three
  validated intensities (default: 10). For example, `30` schedules 90 trials
  total, with 30 at each intensity.
- `final_break_interval`: show a participant break screen after each interval
  of final trials (default: 10). Set it to `0` to disable scheduled breaks.

The estimated annoyance threshold controls initial validation levels. Below
`0.2`, the participant is excluded before the pleasure stage. From `0.2` to
below `0.4`, validation starts at `0.1 / 0.2 / 0.3`. From `0.4` through `0.5`,
the maximum is `0.5`; above `0.5`, the maximum is the selected pleasure ceiling.
In the latter two cases, the pleasure threshold is used as the center when
possible, with symmetric minimum/threshold/maximum spacing of at least
`validation_adjustment_step`, while respecting the configured device minimum.

Validation trials do not include the VAS. Pain at the minimum or threshold
lowers all three levels by one adjustment step. The maximum is lowered only
when both maximum presentations in a six-trial cycle are painful. After
lowering it, if the threshold-to-maximum gap would be smaller than the
adjustment step, the threshold is lowered to restore that minimum gap and the
minimum is moved to preserve the spacing. A single painful maximum response
without pain at another level repeats the same six-trial validation cycle.
Every adjusted range is retested from the beginning, with a maximum of two
six-trial validation runs. Validation passes normally if a run has no painful
responses. If the last run does not pass (or no safe adjustment is possible),
the participant may still proceed when at least one pleasure response was
reported at the threshold or maximum in that last run. In that case, the
intensities from that last run are retained and recorded as accepted based on
pleasure, not as a strict validation pass. Otherwise, the stage stops. If an
adjustment would fall below the configured device minimum, no out-of-range
validation stimulus is delivered.

After validation and experimenter review, the participant receives three
habituation trials at the validated threshold intensity, each followed by a
VAS rating. These responses are logged separately before the randomized final
trials begin. A painful/annoying response during this habituation block stops
the run before the final trials. The VAS cursor is moved with LEFT/RIGHT and
confirmed with UP.

## Output

Participant data are organized under `data/sub-<participant>/`:

- `pain/`: annoyance/pain threshold CSVs, threshold summaries, and threshold
  plots.
- `pleasure/`: pleasure-threshold CSVs, threshold summaries, plots, and the
  pipeline summary JSON.
- `validation/`: validation trial CSV and one stacked Yes/No/Painful response
  barplot per six-trial validation run.
- `experiment/`: post-validation habituation and final experiment trial CSVs,
  a Yes/No/Painful response barplot, and a VAS-intensity boxplot grouped by
  vibration intensity, plus the participant event log when O/E is used.

Each break screen invites the participant to take a break and waits for them
to press ENTER before proceeding. In non-automatic mode, any experimenter
review or override still follows the participant's ENTER press.
