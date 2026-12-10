# Pleasure pilot – participant rules

The rules the code applies to each participant, in session order.
Values come from `parameters.json` as currently set:

| Setting | Value |
|---|---|
| Device range | 0.1–1.0 |
| Adjustment step | 0.1 |
| Mode | automatic |

Differences in manual mode are noted where they apply.

## Session flow

1. **Intro pages**: welcome (condom), placing the vibrator (towel, yoga block), then **trying the vibrator**: the participant controls it (arrows = intensity, SPACE = on/off, starts off), up to **2 minutes of vibration in total** (timer on screen; the vibrator stops when the time is used up), ENTER continues at any moment. Then the task pages and key practice (if *Practice* is ticked in the launcher).
2. **Pain (annoyance) staircase**: 5 familiarisation trials, then 15 trials.
3. **Ceiling selection**, with one rest break, then the **pleasure staircase**: 5 familiarisation trials, then 20 trials. The staircase may be skipped (see below).
4. One rest break, then **validation**: an instruction screen, 1–3 blocks of 6 trials, then the "EEG" screen.
5. One rest break, then the **final experiment**: 3 habituation trials (one per level), then 75 trials.
6. **Free stimulation**, only if ticked in the launcher (off by default).
7. Thank-you screen.

## Always active

- **E**: stop the session, after an "Are you sure?" confirmation.
- **O**: report an orgasm. The session pauses; **S** ends the pause, then the participant chooses to resume or end.
- **Excitement**: an excitement VAS every 5 trials, then a screen to reposition the vibrator.
- **Rest breaks**: minimum 30 s, maximum 3 min. In automatic mode every review point becomes a single rest break.
- **Intensity range**: always between **0.1** and **1.0**, except familiarisation: **0.05–1.0**.

---

## 1. Pain staircase

### Familiarisation (5 trials)

These trials don't count towards the estimate.

- Starts at **0.2**.
- After "painful": the next trial is 0.1 lower.
- After "not painful": the next trial is 0.1 higher.
- Always between **0.05 and 1.0**.

### Staircase (15 trials)

- **Method**: Psi adaptive staircase over the whole device range, in steps of 0.05.
- **Response**: RIGHT = painful/annoying.
- **Early stop: pain at the minimum.** If the participant reports pain at 0.1:
  - the staircase stops;
  - the pain threshold is set to **0.1**;
  - `annoyance_pain_at_minimum` is set.
- **Early stop: 4 pain-free trials in a row at the maximum.** "At the maximum" means within 0.05 of 1.0, and a painful answer resets the count.
  - The staircase stops.
  - The pleasure ceiling becomes **1.0**.
- **Not found**: if there are no valid responses, or the estimate is not a number, the pain threshold is "not found". The session continues with fallbacks.

## 2. Ceiling selection (upper limit for the pleasure staircase)

Rules in `threshold_stages.py`, checked in this order:

| Situation | Ceiling |
|---|---|
| 4 pain-free trials at the maximum | **1.0** (device maximum), fixed |
| Pain threshold not found | **0.5** (fallback ceiling) |
| Otherwise | **pain threshold − 0.1**, capped at 1.0 |

- **Automatic mode only: the floor.** The ceiling is then raised to **at least 0.5**, so `ceiling = max(ceiling, 0.5)`, capped at 1.0. `safe_ceiling_automatic_floor_applied` records when this happened.
  - Example: pain 0.3 → ceiling 0.2 → raised to **0.5**.
  - Example: pain 0.8 → ceiling **0.7** (no change).
- **Manual mode**: the proposed ceiling (without the 0.5 floor) is shown, and the experimenter can accept it or type their own (M).
- **What is saved**: the summary keeps both values, `safe_ceiling_estimated` (before the floor or override) and `safe_ceiling` (the value used).

## 3. Pleasure staircase

### When it is SKIPPED

The pleasure staircase is skipped in two cases:

| Condition | Why | Flag |
|---|---|---|
| Pain threshold **below 0.2** (including pain at the minimum) | Too sensitive | `participant_excluded_for_low_pain_threshold` = true |
| Pain threshold − 0.1 **≤ 0.1** (in practice: pain exactly **0.2**) | No safe range above the minimum | not flagged |

When it is skipped:

- the pleasure threshold is "not found";
- `pleasure_staircase_skipped` records the reason;
- validation starts at **0.1 / 0.2 / 0.3**.

All the validation pain rules still apply, so if everything is painful the participant stops with E.

### When it is NOT skipped

It runs in all other cases, including:

- pain threshold not found (ceiling 0.5);
- 4 pain-free trials at the maximum (ceiling 1.0);
- any pain threshold **above 0.2**.

### Familiarisation (5 trials)

These trials don't count towards the estimate.

- Starts at **0.2**.
- After "painful" (DOWN): the next trial is 0.1 lower.
- After "pleasurable": the next trial is 0.1 lower, as in the pain stage (it explores the lower range).
- After "not pleasurable": the next trial is 0.1 higher.
- Always between **0.05 and 1.0**: not limited by the ceiling.

### Staircase (20 trials)

- **Method**: Psi adaptive staircase from **0.1 up to the ceiling**, in steps of 0.05. Psi chooses every intensity, the first one included. Its slope (sigma) range is **0.01–0.3** (the pain staircase keeps the full range), so inconsistent answers do not make Psi alternate between the ends of the range (as for sub-k6).
- **Responses**: LEFT = not pleasurable, RIGHT = pleasurable, DOWN = painful.
- **A painful answer**:
  - is **not used** for the estimate;
  - the next trial is **0.1 lower** (not below 0.1).
- **Painful once at the minimum (0.1)**: the next trial is **0.1 again**, to confirm. If the participant then answers "not painful", the first answer is treated as a mistake and the staircase continues normally.
- **Early stop: painful twice in a row at the minimum (0.1).**
  - The staircase stops.
  - The threshold is "not found".
  - `pleasure_pain_at_minimum` is set.
  - Validation starts at **0.1 / 0.2 / 0.3**.
- **Not found**: if there are no valid responses, or the estimate is not a number, validation uses the fallback levels (see the next section).
- **Review**:
  - automatic mode: no separate review; the fitted threshold is used;
  - manual mode: the experimenter sees the estimate and can replace it.

## 4. Validation

### 4a. Starting levels

Starting levels follow these rules, applied in order:

| # | Situation | Starting levels |
|---|---|---|
| 1 | Pain reported at the minimum (in either staircase) | **0.1 / 0.2 / 0.3** |
| 2 | Pleasure threshold not found (incl. staircase skipped) and pain threshold < 0.4 | **0.1 / 0.2 / 0.3** |
| 3 | Pleasure threshold not found and pain threshold ≥ 0.4 or not found | **0.2 / 0.3 / 0.4** |
| 4 | Pleasure threshold found, pain threshold **0.2–0.4** | **0.1 / 0.2 / 0.3** |
| 5 | Pleasure threshold found, pain threshold **≥ 0.4** | Built around the pleasure threshold (below) |
| 6 | Rule 5 can't fit three levels in the range | Fallback from rules 2–3 |

If pain wasn't found but pleasure was, the pain threshold is treated as ceiling + 0.1. A fallback set outside the device range is replaced by the three lowest levels (0.1 / 0.2 / 0.3).

**How rule 5 builds the levels:**

1. **Top level**:
   - **0.5** if the pain threshold is ≤ 0.5;
   - otherwise the **ceiling** (with the automatic floor);
   - never above 1.0.
2. **Middle level**: the pleasure threshold, kept between the midpoint of [0.1, top] and top − 0.1.
3. **Bottom level**: placed symmetrically, so middle − bottom = top − middle.
4. **Maximum step**: if the step would be larger than **0.2**, it is set to 0.2. The levels are then re-centred as close to the pleasure threshold as possible, so the top can drop below the ceiling.
5. **Spacing**: adjacent levels are always **0.1–0.2 apart**.

| Pain | Ceiling | Pleasure threshold | Levels |
|---|---|---|---|
| 0.45 | 0.5 | 0.20 | 0.1 / 0.3 / 0.5 |
| 0.65 | 0.55 | 0.35 | 0.15 / 0.35 / 0.55 |
| 0.9 | 0.8 | 0.60 | 0.4 / 0.6 / 0.8 |

### 4b. Blocks

- **Instruction screen** before block 1: "pleasurable and neutral… a couple of painful ones is OK… if consistently painful, call an experimenter".
- **Block content**: each of the 3 levels twice (6 trials). The order is shuffled in two passes, never with the same level twice in a row.
- **Responses**: as in the pleasure staircase; DOWN = painful.
- **Number of blocks**: at most **3**. Every adjusted or raised set of levels is retested in the next block.

### 4c. What happens after each block (automatic mode)

| Block result | Action |
|---|---|
| No pain, at least one "Yes" | **Passed**: use these levels |
| No pain, no "Yes" at all, block 1 or 2 | **All levels +0.1** (limited only by the device max, not the ceiling) and run the next block |
| No pain, no "Yes", block 3 (or +0.1 would exceed 1.0) | Keep these levels (counts as passed) |
| **Any pain in a block whose levels were just raised** | **Back to the previous block's levels** (they had no pain); validation ends there (`validation_reverted_after_raise`) |
| Pain at the **minimum or middle** level (≥ 1 time) | **All levels −0.1** |
| Pain at the **maximum twice** | **Maximum −0.1**; the middle moves down if it is now less than 0.1 below the top; the bottom is mirrored |
| Both of the above | Both adjustments |
| Pain at the **maximum once** (nothing else) | Repeat at the same levels |
| A lowering would go below 0.1 | Validation stops; no further stimuli are delivered |

Examples:

- 0.3 / 0.4 / 0.5, pain at the middle → **0.2 / 0.3 / 0.4**
- 0.3 / 0.4 / 0.5, pain twice at the max → **0.2 / 0.3 / 0.4**
- 0.2 / 0.3 / 0.4, no pain, no "Yes" → **0.3 / 0.4 / 0.5**
- 0.2 / 0.3 / 0.4 raised to 0.3 / 0.4 / 0.5, then pain at 0.5 → **back to 0.2 / 0.3 / 0.4**, validation ends

### 4d. Not passed after the last block

This applies when block 3 has pain, or when a lowering went below 0.1.

| Situation | Levels used |
|---|---|
| "Yes" at the **middle or maximum** in that block | Keep the block's levels (`validation_accepted_by_pleasure`) |
| Otherwise, the rule gave lower levels | The **lowered** levels |
| Otherwise, lowering went below 0.1 | The lower of the current levels and **0.1 / 0.2 / 0.3** |
| Otherwise (pain only once at the max) | The block's levels |

The session always continues. The participant can stop with E. `failed_validation_fallback` records the levels used.

### 4e. After validation

- The **EEG screen** ("in an EEG experiment the experimenter would come in now… continue on your own if all is fine"), then SPACE.
- Then a rest break, then the final experiment with the validated levels.

### 4f. Manual mode

Before and after every block the participant sees a "please wait" screen. The experimenter chooses one of:

1. run or repeat a block;
2. change the intensities;
3. use the rule's suggestion: the lowered levels after pain, +0.1 after no pain and no "Yes", or the previous levels after pain at raised levels;
4. continue to the final experiment;
5. stop.

There is no block limit. The EEG screen is shown only if at least one block was run.

---

## 5. Final experiment

- **Habituation**: 1 trial per final level, with the VAS.
- **Final trials**: 25 per level (75 in total), shuffled with no level twice in a row. A break every 10 trials.
- **Each trial**: a Yes/No pleasure answer (DOWN = painful), then a 0–100 VAS of how pleasurable it was.
- **Painful trials** are recorded; they don't stop the session.

## 6. Free stimulation (optional)

Only if ticked in the launcher. LEFT/RIGHT change the intensity, O/S mark orgasm start and end, and ENTER ends.

---

## Known issues / points to check

1. **The automatic floor can put the ceiling above the pain threshold.** In automatic mode the ceiling is at least 0.5, even when the pain threshold is lower. For example, pain 0.3 gives a pleasure staircase up to 0.5. Painful answers there are handled, as described above.
2. **A pain threshold of exactly 0.2 isn't flagged.** It skips the pleasure staircase but does not set `participant_excluded_for_low_pain_threshold`.
3. **The README disagrees with the code.** The README says the pleasure stage has no familiarisation, but the code runs 5 trials.
