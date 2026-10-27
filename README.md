# CallVerse Workforce Manager — RL Agent (Phase B1.5: calibrated-semantics Digital Twin)

> **The current Digital Twin is synthetic and is not yet calibrated to a real agency.**
> Every numeric parameter is marked `SYNTHETIC_ASSUMPTION_V1` and lives in `configs/*.yaml`.
> See `artifacts/calibration/current_assumption_audit.md` for what must be calibrated with real data.

## Objective

This repository contains the **Workforce Manager** of CallVerse, a multi-agent system for a
tourism contact center:

1. Client Simulator Agent
2. Customer Advisor Agent
3. **Workforce Manager Agent (RL)** ← this repository
4. Quality Analyst Agent

The Workforce Manager is an RL agent. At each routing decision it observes the current request, the
center state and a short-term demand forecast. It then picks `AI`, `HUMAN`, `WAIT` or `CALLBACK`. A
MaskablePPO policy will be trained later:

```
state -> policy -> routing action -> Digital Twin -> consequences -> reward -> next state
```

Phase status: **A** (Digital Twin foundation), **B1** (scientific lock of the Twin) and **B1.5** (patience and
callback realism) are done. B2 (baselines) has not started and is waiting for approval.

## Routing actions

| Action     | Semantics |
|------------|-----------|
| `AI`       | Sent to the simulated Customer Advisor. Outcomes: correct resolution; visible failure → automatic escalation to the human queue; or *false resolution* (looks resolved, discovered later, may cause a recontact). |
| `HUMAN`    | Assigned to the human pool; joins the human queue if nobody is free. |
| `WAIT`     | Deliberate deferral. The contact is re-routed after 2 minutes, or earlier when an advisor is truly idle. At most 3 WAITs per contact. |
| `CALLBACK` | Enters the callback queue. Callbacks are served by the human pool at lower priority than online contacts. |

## Ground truth vs observed state (anti-leakage boundary)

* `GroundTruthContact` holds the hidden truth: true urgency, deadline, patience, service times, AI outcome
  probabilities and the discovery delay. Only the twin and the reward read it.
* `SimulatedIntakeAnalyzer.analyze_request()` produces `ObservedContactFeatures`, with configurable
  prediction errors.
* `build_routing_observation()` is the single builder of the **28-feature** `RoutingObservation`, the
  only input to any policy.
* `ObservationEncoder` (`obs_encoder_v1`) is the single NumPy encoding of that observation. It outputs
  **43 float32 values**.

## Leakage-safe forecast (`forecast_30min`)

The forecaster receives only the `forecasting` config section and the arrival times already observed.
It never sees the `scenario` section: today's hidden profile, labels or future arrivals.

```
H(a,b)     = expected arrivals in [a,b) under the HISTORICAL reference profile
n_obs      = arrivals observed in [now-60, now]
n_exp      = H(now-60, now)
correction = clip((n_obs + 10) / (n_exp + 10), 0.5, 2.0)     # pseudo-count smoothing
forecast   = H(now, now+30) * correction
```

`forecasting.reference_hourly_arrival_rates` is a separate, explicit historical profile. A mandatory test
builds two worlds with identical observable history up to `t` and different hidden futures (different
hidden profiles and a post-`t` surge). The forecast, and in fact the whole observation, is identical at
every decision up to `t`. The forecasts diverge only once the surge arrivals have been observed.
Recontacts count as observed arrivals.

## False AI resolution → delayed recontact

```
AI appears to resolve (+2V provisional credit)
 -> discovery after min + Exp(mean) minutes       -(2V + 4): credit reversal + penalty
 -> with probability p the customer returns after min + Exp(mean) minutes
 -> a new contact instance arrives and needs a new routing decision
```

* **Identity:** a recontact has a new `contact_id` (`<root>-R1`), the same `root_contact_id`, a
  `parent_contact_id` and `recontact_depth = 1`.
* **Maximum depth is 1** (enforced by config validation). A recontact can itself be falsely resolved. It is
  penalized again, but it never creates another recontact.
* **What a recontact keeps:** the same customer problem (type, channel, language, value, sensitivity,
  urgency, callback eligibility, AI capability). The absolute deadline is inherited, floored at arrival +
  30 min.
* **What it redraws:** fresh latent values for patience (×0.8), service times (human ×1.2) and the
  discovery delay. Its `human_requested` probability is 0.5. All of these are `SYNTHETIC_ASSUMPTION_V1`.
* **Determinism:** occurrence, delay and every latent value come from the parent's own `recontact` stream.
  The recontact's per-instance streams use the key `(name, root_index, depth)`. Recontacts therefore never
  shift the exogenous arrivals or any other contact's draws, and the same root yields an identical
  recontact under any policy.
* A recontact is not created if the customer does not return, or if it would arrive after the horizon.
  Discovery settled at the horizon creates no recontact.

## Customer patience (B1.5)

Patience is the cumulative online waiting a customer tolerates. Every model keeps the configured **mean**,
which is `patience_mean_minutes × channel patience_multiplier` and is unchanged from B1. The model is
selected with `patience.model`:

* `weibull` (**current**): `X = floor + s·W` with `W ~ Weibull(k = 1.5)`, `floor = 0.5 min`, and
  `s = (mean − floor) / Γ(1 + 1/k)`. It has a positive mode, so there is no spike near zero.
* `exponential` (B1): `X ~ Exp(mean)`. It is kept **only** for reproducible before/after comparisons.
* `lognormal` (available, not selected): `floor + LogNormal(mean − floor, cv = 0.6)`.

## Callbacks (B1.5)

The model is selected with `callback.model`: `b1_5` is current, and `b1` is kept for comparison.

| | `b1` | `b1_5` (SYNTHETIC_ASSUMPTION_V1) |
|---|---|---|
| answer probability per dial | 0.85 | 0.65 |
| max attempts | 3 | 2 |
| completion window | none | 120 min after creation |
| pending-customer dropout | none | constant hazard, 5 % per hour pending |

**Dropout:** `λ = −ln(1 − 0.05) / 60` per minute. At creation, one draw `E ~ Exp(λ)` is taken from the
contact's own `callback_dropout` stream, and the customer drops out after exactly `E` minutes of pending
time. Because the exponential distribution is memoryless, `P(drop in Δt | pending) = 1 − e^{−λΔt}` holds
for any irregular interval. The clock stops at any terminal callback outcome.

**Precedence:** a clock that passes during a dial takes effect when that dial ends unanswered; an answered
dial is a success. Simultaneous clocks resolve in the order dropout, deadline, window. A window ending at
or after closing never fires; the callback is then `UNFINISHED` at closing.

Callback terminal reasons (`CallbackReason`) and the frozen reward mapping:

| reason | outcome | reward (event term, charged once) |
|---|---|---|
| `CALLBACK_SUCCESS` | `RESOLVED_CALLBACK` | `+2V` |
| `CUSTOMER_DROPOUT` | `CALLBACK_DROPOUT` | `−3V` (abandonment component) **only** |
| `MAX_ATTEMPTS` | `CALLBACK_FAILED` | `−1` (callback failure) |
| `WINDOW_EXPIRED` | `CALLBACK_WINDOW_EXPIRED` | `−1` (callback failure) |
| `MISSED_DEADLINE` | `MISSED_DEADLINE` | `−4V` |
| `UNFINISHED` (pending at closing) | `UNFINISHED` | `−2V` |

Callback-pending time cost accrued before the terminal event always remains. **Warning:** the current −1
penalty for `MAX_ATTEMPTS` / `WINDOW_EXPIRED` may underprice the business cost of an unresolved or lost
customer. It is deliberately unchanged and belongs to the future reward-sensitivity analysis.

## Reward (center-level, V1)

`V_i = 1 + request_value_i`. Event terms are charged once, when they happen. Time terms are integrated over
all contacts.

| Component | Amount |
|---|---|
| correct resolution | `+2·V_i` |
| human busy | `−0.08` per advisor-minute |
| AI busy | `−0.01` per AI-session-minute |
| online waiting (WAIT + queues) | `−0.05` per contact-minute, all waiting contacts |
| callback pending | `−0.02` per contact-minute |
| abandonment | `−3·V_i` |
| missed deadline | `−4·V_i` |
| false AI detected | `−(2·V_i + 4)` (reverses the provisional `+2·V_i`, then −4) |
| callback failure | `−1` (MAX_ATTEMPTS or WINDOW_EXPIRED, once per contact) |
| unfinished at end of day | `−2·V_i` |

**Reward note: correctly resolved recontact.** If a recontact is later resolved correctly, it earns
`+2·V_i` again. This is intentional. The first resolution was false and its credit was fully reversed;
the recontact's resolution is the customer's problem finally being solved. A root problem with a false
AI answer followed by a correct recontact therefore nets `+2V − (2V+4) + 2V = 2V − 4`, plus the
time costs of both instances.

## Terminal outcomes and reconciliation

Every contact instance, exogenous or recontact, receives exactly one outcome. The daily report checks
that `sum(terminal outcomes) == instances created == ARRIVAL events`. The run fails if any contact is left
without an outcome.

| Outcome | Meaning |
|---|---|
| `RESOLVED_AI` / `RESOLVED_HUMAN` / `RESOLVED_CALLBACK` | correctly resolved |
| `FALSE_AI_DISCOVERED` | false AI resolution, detected in-day or settled at the horizon |
| `FALSE_AI_UNDISCOVERED` | only if `settle_at_horizon: false` |
| `ABANDONED` | patience exhausted while waiting online (cumulative across WAIT and queues) |
| `MISSED_DEADLINE` | deadline passed while waiting (online or callback queue); a contact already in service may finish |
| `CALLBACK_FAILED` | MAX_ATTEMPTS: all dial attempts unanswered |
| `CALLBACK_WINDOW_EXPIRED` | WINDOW_EXPIRED: not completed within the callback window during operating time |
| `CALLBACK_DROPOUT` | CUSTOMER_DROPOUT: customer gave up while waiting for the callback |
| `UNFINISHED` | still in the system at the horizon |

## Human Intervention Rate (frozen definition)

A contact instance is **human-touched** if an advisor actually served it at least once. That means
service started after direct `HUMAN` routing, service started after an AI visible-failure escalation,
or a callback reached and served by an advisor. Multiple touches count once. A `HUMAN` routing that
ends before service (abandonment, missed deadline, end of day) does not count. An unanswered callback
dial does not count either.

* **Instance-level HIR** = touched instances / all instances
* **Root-level HIR** = root problems touched at least once / all root problems

HIR is a separate KPI from **human busy minutes** and from the **HUMAN routing rate**, which is decisions
selecting `HUMAN` divided by all decisions. A contact routed to `HUMAN` may never be served under congestion.

Advisor capacity is `n_advisors × operating minutes`, and advisors are present for the whole horizon.
The normal day has 8 × 780 = 6240 advisor-minutes. The load check has 4 × 720 = 2880, so it can be about
100 % utilized while showing fewer busy minutes.

## SMDP timing

Each `Transition` stores `decision_id`, `contact_id`, `timestamp`, `state`, `action`, `action_mask`,
`reward`, `reward_breakdown`, `next_state`, `next_action_mask`, `delta_t_minutes` and `done`. Its reward
covers `[t_k, t_{k+1})`. The future learner will discount each transition by `0.995 ** delta_t_minutes`
(`gamma_per_minute = 0.995`).

## Observation encoder (`obs_encoder_v1`, dim = 43)

* **Fixed order** = the `RoutingObservation` field order.
* **One-hot encoding** for request_type (4), urgency_pred (3), sensitivity_pred (3), channel (4),
  language_dialect (4) and day_type (3), in enum order.
* **22 numeric features** are clipped to fixed bounds and scaled to [0, 1]. The bounds are defined in the
  encoder, not in any scenario, so there is no fitted scaler. `deadline_remaining_pred` uses a log1p
  scale up to 72 h. `hour_sin` and `hour_cos` stay in [−1, 1].
* `ObservationEncoder.feature_names` and `describe()` give the layout. Changing any of it requires a new
  encoder version.

## Configurations

* `configs/normal_day.yaml`: `SYNTHETIC_NORMAL_DAY_V1`, the reference synthetic day.
* `configs/load_check.yaml`: **`DEVELOPMENT_LOAD_CHECK_ONLY`**. It has 1.6× arrivals, 4 advisors, tighter
  urgent deadlines and no drain. It exists only to exercise stressed code paths. It is **not** a scientific
  or protocol test scenario and must not be used to tune or report conclusions.

## Calibration audit

`python scripts/run_calibration_audit.py` runs the fixed calibration seeds `1001–1010`, listed in
`calibration/seeds.py`; other ranges are reserved for later phases. It writes:

* `artifacts/calibration/current_assumption_audit.{json,md}`: the current model over 10 normal days,
  reported as mean ± std and quantiles across seeds.
* `artifacts/calibration/b1_vs_b1_5.{json,md}`: a **paired** comparison of the B1 model
  (`exponential` + `b1`) against the B1.5 model (`weibull` + `b1_5`) on the **same** 10 seeds, with every
  other parameter identical.

The audit **changes no parameter**.

## Project structure

```
configs/                     normal_day.yaml, load_check.yaml
scripts/                     run_minimal_twin.py, run_calibration_audit.py
src/callverse_workforce/
  config/        Pydantic models + YAML loader + dotted overrides
  domain/        enums, contacts (truth / observed / runtime, lineage), observation, mask, records
  intake/        SimulatedIntakeAnalyzer
  forecasting/   DemandForecaster protocol, ReferenceProfile, ObservedCorrectionForecaster
  encoding/      ObservationEncoder (obs_encoder_v1)
  routing/       compute_action_mask, RoutingPolicy protocol, DevelopmentPolicy
  reward/        RewardBreakdown, RewardAccumulator
  twin/          generator (+ recontacts), patience models, center indicators, DigitalTwin (SimPy), RoutingEnvironment, runner
  tracing/       EventLog, summary (HIR, reconciliation, stress indicators), JSON/JSONL I/O
  calibration/   multi-seed assumption audit, paired B1 vs B1.5 comparison, seed registry
  utils/         RngManager, distributions, serialization
tests/unit, tests/integration
artifacts/results, artifacts/logs, artifacts/calibration
```

## Installation (isolated)

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"     # Windows; use .venv/bin/python elsewhere
```

## Tests

```bash
.venv/Scripts/python -m pytest
CALLVERSE_PACKAGING_TEST=1 .venv/Scripts/python -m pytest   # also builds a fresh venv and pip install -e
```

## Running

```bash
.venv/Scripts/python scripts/run_minimal_twin.py                              # normal day, seed 42
.venv/Scripts/python scripts/run_minimal_twin.py --config configs/load_check.yaml
.venv/Scripts/python scripts/run_calibration_audit.py
```

`DevelopmentPolicy` is a deterministic round-robin over valid actions. It exists only to exercise every
path. It is **not** a baseline.

## Phase B2 — non-RL baselines

* **Seed registry** (`src/callverse_workforce/seeds.py`, persisted to `artifacts/baselines/seed_registry.json`):
  calibration uses 1001–1010, B2 validation 1011–1020, NORMAL evaluation 1101–1120 and LOAD_CHECK
  evaluation 1201–1220. Seeds 2000–2999 are reserved for the final test and stay untouched. All sets are
  disjoint, and guards reject any seed outside a phase's set.
* **Policies** (`baselines/policies.py`): `RandomPolicy`, `AIFirstPolicy`, `ThresholdPolicy(theta)`,
  `RulePolicy(theta, queue_max, congested_action)` and `BestFixedPolicy(action)`. They read only the
  observation and the mask, and their parameters are immutable.
* **Protocol** (`baselines/experiments.py`): tune on NORMAL validation seeds only, using highest mean
  reward. Freeze the result to `frozen_policies.json`. Then run a paired evaluation on the evaluation seeds,
  using the frozen file only.
* **Run:** `python scripts/run_baselines.py --workers N`. It writes `artifacts/baselines/`.

## Phase C — forced-action headroom (diagnostic)

* **Seeds:** headroom days 1301–1310. Seeds 1311–1320 are reserved, and used only if a pre-registered
  uncertainty rule triggers; it did not.
* **Load levels** (`headroom/loads.py`): `NORMAL ⊂ NORMAL_X1_3 ⊂ NORMAL_X1_5`. Extra Poisson demand
  layers come from dedicated streams with the same 8 advisors, labelled `HEADROOM_DIAGNOSTIC_ONLY`. The
  score-noise levels LOW/MEDIUM/HIGH scale `ai_score_noise_std` by 0.5 / 1.0 / 1.5.
* **Branching** (`headroom/branch.py`):
  1. Replay a RulePolicy day up to a sampled decision and verify the reconstruction exactly.
  2. Call `DigitalTwin.activate_future_variant(k, ...)`: arrivals after the target and every event-time
     draw switch to variant-k streams keyed `(…, FUTURE_TAG, k)`. These are independent of the forced
     action, so the futures are paired.
  3. Force one valid action, then continue with the frozen continuation policy.
  4. Compute the exact SMDP return: events discounted by `0.995^Δt` and time costs integrated
     analytically.
* **Statistics** (`headroom/stats.py`): `J = mean of K = 8` paired futures. Ties use a paired Student-t
  interval (df = 7). Regret is reported raw, significance-filtered and cross-fitted (selection-bias-free).
* **Run:** `python scripts/run_headroom.py --stage plan|C1|C2|C3|posthoc|report --workers N`. Artifacts
  go to `artifacts/headroom/`.

## Phase D — Twin V1.1 controlled reformulation (diagnostic)

* **Pre-registration:** `docs/twin_v1_1_rationale.md`, frozen with its SHA-256 before any result in
  `artifacts/v1_1/rationale/`.
* **V1.1 mechanisms** (`config.v1_1`; all defaults reproduce V1 exactly):
  * `handoff_overhead_minutes`: added to the human service time after a visible AI failure followed by
    escalation.
  * `frustration_patience_multiplier`: scales the *remaining* patience at escalation.
  * `immediate_hangup_prob_after_ai_failure`: an immediate loss counted as one abandonment.
* **Grid:** 4 × 4 × 2 = 32 pre-registered cells (`phase_d/grid.py`).
* **Predefined V1 scenarios** (`phase_d/scenarios.py`, `config.events`): 5 AI degradation, 7
  CHANGE_CANCEL demand shock, 8 worst day. The windows are hidden and drawn per day, and nothing about
  them is observable.
* **Seeds:** audit 1401–1410, validation 1411–1420, headroom/evaluation 1421–1430; 1431–1440 reserved.
* **Run:** `python scripts/run_phase_d.py --stage rationale|audit|baselines|screening|confirm|report --workers N`.
  Results go to `artifacts/v1_1/` (V1 artifacts are never overwritten).

## Phase E — MaskablePPO on the frozen V1.1 Twin

* **Environment:** `phase_e/env.py` (`CallVerseRoutingEnv`, 43-D float32, Discrete(4), minimal masks,
  reward /100). It runs on the Phase D 4-cell mixture × 8 scenario families (`phase_e/scenarios.py`).
* **SMDP-MaskablePPO** (`phase_e/smdp.py`): per-transition discount `0.995 ** delta_t` in GAE, with no
  bootstrap after the end of day. The Transition-PPO (fixed γ) and Myopic (γ = 0) ablations share the code.
* **PPO learns alone:** the training modules never import the baselines (statically tested).
* **Protocol:** `python scripts/run_phase_e.py --stage freeze|plan|search|full|dev|report --workers N`
  (needs `pip install -e .[rl]`). Seeds: validation 1501–1580, development 1601–1680 (opened once),
  training days ≥ 100000, and 2000–2999 untouched. Artifacts go to `artifacts/ppo_v1_1/`.
* **V2** is a proposal only: `docs/v2_routing_proposal.md`.

## Phase E.1 — training-only PPO stabilisation

* **Pre-registration:** `docs/phase_e1_stabilization_prereg.md` (hash-frozen). The problem is identical to
  Phase E.
* **Optimiser changes:** 8 SubprocVecEnv workers, 16,384-transition rollouts, batch 512, 5 epochs, LR 1e-4 →
  0, target KL 0.015, entropy 0.01 → 0, value network [128, 128]. Five new seeds, each trained for ≤ 3M
  decisions.
* **Protocol:** `python scripts/run_phase_e1.py --stage prereg|plan|train|select|dev|report --workers N`.
  The new dev set is 1681–1760, opened once. Artifacts go to `artifacts/ppo_v1_1_e1/`. Phase E artifacts
  and verdict are unchanged.

## Targeted initial-routing headroom audit (WAIT / CALLBACK)

A diagnostic only: `python scripts/run_targeted_headroom.py --stage prereg|collect|replay|report --workers N`.
It collects observably WAIT- or CALLBACK-favourable *initial* routing states under the frozen RulePolicy, on a
collision-audited seed block (310000–319999). It then replays every valid action with 16 paired futures and
uses the Phase C statistics. Artifacts go to `artifacts/targeted_initial_headroom/`.

## Not implemented yet

Headroom / forced-action counterfactuals / `J(action)`, score-noise levels, PPO / MaskablePPO / DQN, rollout buffer / GAE,
seasonal and crisis scenarios, a dashboard, and real LLM integration.

## Next phase

Phases C and D are complete (`artifacts/headroom/reports/headroom_report.md`, `artifacts/v1_1/reports/phase_d_report.md`). No PPO/DQN work starts without explicit approval.
