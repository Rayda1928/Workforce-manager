# Twin V1.1 rationale and pre-registration (Phase D)

Status: written **before** any V1.1 / scenario experiment was run. A SHA-256 copy of this file is stored
with every Phase D artifact set (`artifacts/v1_1/rationale/`). If this document changes after results exist,
the hash mismatch is detected by the experiment script and the tests.

## 1. Why a V1.1

Phase C (frozen V1 Twin) concluded **HEADROOM INSUFFICIENT — REFORMULATE BEFORE PPO**:

- 54–73 % of sampled states were statistically tied.
- Alternatives almost never clearly beat AI.
- The cross-fitted Rule regret was ≤ 0 at all loads.

One plausible reason is that V1 treats a visible AI failure as nearly free. The customer is escalated with
unchanged patience, the advisor's handling time is unaffected, and nobody hangs up because of the failed
bot. Real contact centres report the opposite. V1.1 adds a small number of such **sequential operational
consequences of AI failure**. Each one is switchable, and with all of them OFF the twin is exactly V1.

**The goal is to map *when* contextual routing becomes valuable, not to make PPO win.** If the map shows
no useful region, that is the result.

## 2. Mechanisms (all `SYNTHETIC_ASSUMPTION_V1_1`, none calibrated)

| Mechanism | Definition | Operational plausibility |
|---|---|---|
| A. `handoff_overhead_minutes` | Added to the human service time of a contact escalated after a **visible** AI failure. Not applied to direct HUMAN routing, successful AI, false AI resolutions, or callbacks. A false-AI recontact is a new instance and only gets it if its own AI attempt fails visibly. | The advisor reads the bot transcript, the customer repeats information, context transfer is imperfect. |
| B. `frustration_patience_multiplier` | At escalation after a visible failure: `remaining = (patience − waited) × m`. Time already waited is kept; no patience is resampled. | Customers are less willing to queue again after a failed self-service attempt. |
| C. `immediate_hangup_prob_after_ai_failure` | Drawn right after a visible failure, before escalation. A hangup is a customer loss: outcome `ABANDONED`, existing abandonment reward `−3V`, charged once. There is no escalation, no handoff overhead and no frustration. | Some customers give up as soon as the bot fails. |
| (D. AI concurrency) | V1 already has `ai.max_concurrency = 30` with queueing. It is **not** modified and **not** swept: no real API, LLM or throughput limit is available from the Customer Advisor team. | — |

The draws for C use a dedicated per-contact stream (`ai_failure_hangup`, variant-keyed in headroom futures).

## 3. Pre-registered sweep (32 cells, fixed)

- `handoff_overhead_minutes ∈ {0, 1, 2, 4}`
- `frustration_patience_multiplier ∈ {1.0, 0.8, 0.6, 0.4}`
- `immediate_hangup_prob_after_ai_failure ∈ {0.00, 0.05}`

The V1 reference cell is (0, 1.0, 0.00) and must reproduce V1 byte-for-byte. No favourite cell is chosen.

**Severity score**, used only for ordering: `s = handoff/4 + (1 − m)/0.6 + hangup/0.05` (range 0–3).
Ties break on (handoff, −m, hangup).

## 4. Unchanged

- Reward coefficients (all ten).
- AI true correct / visible-failure / false-resolution rates and AI service times inside the V1.1 grid.
- Patience model (B1.5 Weibull), callbacks (B1.5), masks, WAIT semantics, recontacts, forecast.
- Observation (28 features) and encoder (43-D).
- HIR definitions, and the NORMAL arrival profile with 8 advisors.

## 5. Predefined V1 scenarios (`PREDEFINED_V1_SCENARIO`, V1.1 mechanisms OFF)

Parameters are fixed here, before any run. Start times are drawn per day from dedicated hidden streams.
No scenario flag is observable. The forecaster keeps the historical reference profile and reacts only to
observed arrivals.

- **Scenario 5 — partial AI degradation:**
  - The start is uniform in [120, 420] min (10:00–15:00) and the duration is 180 min.
  - For AI attempts started inside the window, `P(correct) × 0.5` (the visible-failure probability absorbs
    the difference; false resolution is unchanged) and AI service time × 1.5.
  - It is observable only through `recent_ai_failure_rate`, `ai_load` and outcomes.
- **Scenario 7 — sudden demand shock:**
  - CHANGE_CANCEL demand increases by 150 % of its normal intensity for 120 min, with the start uniform in
    [120, 480].
  - Shock contacts have tighter urgency (LOW 0.1 / MEDIUM 0.3 / HIGH 0.6), hence more short deadlines.
  - They come from dedicated streams, so the base day is unchanged.
- **Scenario 8 — worst day:**
  - +30 % demand (nested layer), 7 advisors (one absent) and the Scenario 5 degradation.
  - Patience means × 0.8 (more impatient customers).
  - Queue pressure follows from these components.

## 6. Seeds (disjoint from all earlier sets)

| Use | Seeds |
|---|---|
| Phase D development / audit | 1401–1410 |
| Phase D baseline validation | 1411–1420 |
| Phase D headroom and baseline evaluation | 1421–1430 |
| Phase D extension (only if confirmatory intervals cannot separate 0.1 from 0.5) | 1431–1440 |
| Final test (untouched) | 2000–2999 |

## 7. Baseline protocol (decided now)

- **PRIMARY.**
  - Tune Threshold (θ ∈ {0.3, …, 0.9}), RulePolicy (the B2 27-candidate grid) and BestFixed (4 actions) on a
    fixed V1.1 validation mixture: cells (0, 1.0, 0.00), (1, 0.8, 0.00), (2, 0.6, 0.05), (4, 0.4, 0.05),
    each on validation seeds 1411–1420.
  - The objective is mean total reward over the 40 cell-days. Ties go to the first candidate in grid order.
  - These parameters are frozen as the V1.1 baselines and used unchanged in every cell.
  - AIFirst and Random are untuned.
- **DIAGNOSTIC (labelled `DIAGNOSTIC_CELL_SPECIFIC`).** Per-cell tuning of Threshold, Rule and BestFixed on
  the same validation seeds. It is reported only, and never used as a headroom reference.
- **Evaluation.** Frozen V1.1 baselines plus the frozen V1 (B2) AIFirst and RulePolicy as reference,
  evaluated on seeds 1421–1430 in every cell.
- **Scenarios (V1 twin).** The frozen B2 baselines.

## 8. Headroom protocol (Phase C machinery, unchanged)

- **Method:**
  - Replay from the start, then reconstruct the state.
  - Use only states with ≥ 2 valid actions.
  - Sample with the peak-weighted strata.
  - Use common futures across actions, the SMDP discount 0.995^Δt, paired-t TIE classification and
    cross-fitted regret.
- **Pre-target and primary continuation policy:** the PRIMARY frozen V1.1 RulePolicy for V1.1 cells, and
  the frozen B2 RulePolicy for scenarios.
- **D2 screening** (all 32 cells):
  - Days 1421–1423, the deterministic 10-states-per-day stratified subset
    (calm 1, rising 2, peak 4, post-peak 1, late 2), K = 4, Rule continuation.
  - Screening only locates regions; no final claims come from it.
- **D3 confirmatory:** the full protocol on seeds 1421–1430 with 30 states per day, K = 8 and Rule
  continuation. AIFirst-continuation robustness runs on the 10-per-day subset with K = 8.
- **D3 selection rules (fixed before screening):**
  1. the V1 reference cell (0, 1.0, 0.00);
  2. the maximum-severity cell (4, 0.4, 0.05);
  3. the *boundary* cell: the lowest-severity cell screened EMERGING or CLEARLY_POSITIVE; if none, the
     mid-grid cell (2, 0.6, 0.00);
  4. the *high-headroom* cell: the screened cell with the highest screening cross-fitted Rule regret not
     already selected;
  5. Scenarios 5, 7 and 8.

  The optional combined V1.1 × scenario analysis is run only if a V1.1 cell is CLEARLY_POSITIVE in D3.

## 9. Interpretation rules (fixed before results)

Let `R` be the mean cross-fitted Rule regret per eligible decision, with a 95 % day-clustered bootstrap CI.
`MEANINGFUL = 0.5`, the same value as Phase C.

| Class | Condition |
|---|---|
| **CLEARLY_POSITIVE** | `CI_lo > 0` and `R ≥ 0.5` |
| **EMERGING** | `CI_lo > 0` and `R < 0.5`, **or** `R ≥ 0.5` and `CI_lo ≤ 0` |
| **NEGLIGIBLE** | `CI_lo ≤ 0` and `R < 0.5` |

The absolute effect, the effect relative to mean J and the near-tie share are always reported next to the
class. A higher win frequency of some action is never enough on its own.

**Learnability.** For each D3 configuration:

- A ridge regression on the 43-D encoded observation predicts `J(a) − J(AI)` for every action. Training
  labels use futures 0–3; evaluation uses futures 4–7 on **held-out days** (leave-one-day-out).
- The *learnable gain* is the mean held-out `J(argmax predicted) − J(Rule action)`, with a day-clustered CI.
- It is a diagnostic of observability, not a routing policy.

**Final decision** (exactly one):

- **SUFFICIENT — READY TO DESIGN PPO** if some D3 V1.1 configuration is CLEARLY_POSITIVE under Rule
  continuation, *and* its AIFirst-continuation cross-fitted CI lower bound > 0, *and* its learnable gain has
  CI lower bound > 0 with mean ≥ 0.25.
- **FRAGILE — MORE VALIDATION BEFORE PPO** if some D3 configuration has a cross-fitted CI lower bound > 0,
  but one of the other conditions fails.
- **INSUFFICIENT — REFORMULATE AGAIN** otherwise.

Scenario conclusions are reported separately from the V1.1 conclusions.

## 10. Still synthetic

All V1.1 parameters, scenario parameters, the patience means, AI rates, callback parameters, the arrival
profile and the intake noise are synthetic. None is calibrated to a real agency.
