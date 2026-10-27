# V2: post-AI-failure decision context — specification and headroom protocol

**Status: SPECIFICATION + EXECUTABLE PROTOCOL (Stage 1B, amended: disjoint calibration and evaluation seeds; linked freeze
records), decisions U1–U7 recorded. Running ANY DEV stage (calibrate, collect, branches, analyze) is NOT authorised until a
separate explicit approval.**

- The V2 simulator and the executable protocol are implemented in `src/callverse_workforce/v2_postfail/` (Stage 1). They
  are verified by tests that use only synthetic fixtures and already-opened, non-protected V1.1 / E.1 days.
- No V2 headroom experiment has been run, no DEV day (4000–4079) has been simulated, and PPO V2 has not been trained.
- The protected TEST ranges are closed: 2240–2999 (V2 final test) and 3500–3769 (unopened Phase F TEST).
- V1.1 remains the frozen historical baseline. The Phase F closure (`reports/phase_f_dev_closure_report.md`) is unchanged.
- This document is a specification, not a headroom preregistration. A separate preregistration is created only after
  explicit approval.

---

## 1. Scientific motivation

| Evidence (all frozen) | Result |
|---|---|
| Phase C / D forced-action headroom of the INITIAL decision | insufficient |
| Targeted INITIAL WAIT / CALLBACK audit | `INITIAL ROUTING — AI/HUMAN ONLY; MOVE WAIT/CALLBACK TO V2` |
| V1.1 final test (240 days) | PPO non-inferior to Rule (−4.90/day), behaviourally close to AI-first (99.08 % agreement) |
| Phase F DEV | the fixed-duration temporary RulePolicy intervention was not supported |

In V1 and V1.1, a **visible AI failure is hard-coded**: the contact is escalated straight into the online human queue.
Under the frozen PPO this happens about 258 times per day in the final test. It is the main point where the routing
problem still has decisions the agent does not control.

V2 asks whether giving the agent a decision at that moment creates **meaningful, reproducible contextual headroom**
against a simple legacy behaviour **and** a reasonable contextual rule, **before** any PPO V2 training.

**Scope limitation (U7).**

> V2's `POST_AI_FAILURE` decision context addresses visible AI failures only. False AI resolutions, which contributed the
> largest PPO loss relative to RulePolicy in the frozen V1.1 reward breakdown, are not addressed by this V2 change.

- V2 addresses **observable** AI failures, not false AI resolutions. In the V1.1 final test, the false-AI component of
  PPO − Rule was −156.4 reward/day.
- V2 does not claim to reduce that loss.
- An undetected false resolution is never treated as a visible failure.
- Recontacts after discovered false resolutions are also out of scope.
- A future solution would need its own observable detection mechanism and its own validation.

---

## 2. Decision contexts and candidate actions

| `decision_type` | When | Candidate actions | Always masked |
|---|---|---|---|
| `INITIAL` | the contact's first routing decision (unchanged V1.1 timing) | `AI`, `HUMAN` | V1.1 masks for AI: `human_requested`, `ai_unavailable` |
| `POST_AI_FAILURE` | right after a **visible** AI failure (`AI_VISIBLE_FAILURE`) and every WAIT re-evaluation that follows | `HUMAN_NORMAL`, `HUMAN_HIGH`, `WAIT`, `CALLBACK` | **AI** (no immediate repeated attempt) |

**INITIAL**
- `HUMAN` has the exact V1.1 semantics: online priority (NORMAL class) and the frozen service time.
- `WAIT` and `CALLBACK` are removed from INITIAL, following the frozen targeted-audit conclusion.
- The AI path is unchanged.

**POST_AI_FAILURE timing.** The decision point comes after the frozen V1.1 consequences of the failure:
- the immediate-hangup draw (V1.1 C);
- if the customer stayed, the frustration multiplier on remaining patience (V1.1 B).

A contact that hung up gets no decision. The `escalated` flag is set exactly as in V1.1.

---

## 3. Action semantics

### 3.1 HUMAN_NORMAL
This is **the V1.1 escalation**:
- the contact enters the shared human queue in the NORMAL class;
- frustration-scaled patience applies;
- the service time is the contact's frozen draw;
- handoff follows §3.5.

### 3.2 HUMAN_HIGH
Identical to HUMAN_NORMAL **except for queue ordering** (HIGH class, §4). The following do **not** change:
- service time;
- handoff;
- correctness;
- patience;
- cost.

The simulator has no mechanism supporting such differences, and none is introduced.

### 3.3 WAIT: frozen V1.1 semantics, with a dedicated V2 counter (U1, decided)

**Frozen semantics, unchanged:**
- re-evaluation comes after `wait.reevaluation_minutes = 2.0` simulated minutes, or earlier when a human **genuinely**
  becomes idle (the V1.1 wake rule: oldest WAIT first, one per truly idle advisor);
- at most `wait.max_waits = 3` WAIT decisions per contact;
- during WAIT, the online waiting cost accrues, and the patience and deadline timers keep running;
- WAIT is also masked for HIGH predicted urgency with less than 180 minutes of predicted deadline (frozen
  `mask.urgent_deadline_threshold_minutes`).

**U1 decision:** a V2-specific **`wait_count`**.

| Aspect | Rule |
|---|---|
| Initialisation | `wait_count = 0` when the contact instance is created (at arrival), exactly like the twin's existing per-contact `ContactRuntimeState.wait_count` |
| Recontacts | a recontact is a new contact instance, so it starts at 0 (consistent with the existing lifecycle) |
| Increment | +1 **only** when a WAIT action is executed (the existing twin increments `wait_count` in `apply_decision` when `action is WAIT`) |
| Context change | never reset, including the INITIAL → POST_AI_FAILURE transition and every re-evaluation |
| Observation | `wait_count` is part of the observable V2 state (§5) |
| Mask | the V2 mask provider masks WAIT iff `wait_count ≥ 3`, so a **fourth WAIT is impossible** |
| `routing_attempt_count` | kept as the overall routing-attempt counter; it is **never** used as a substitute for the WAIT count |
| Re-evaluation | every re-evaluation after a POST_AI_FAILURE WAIT is again a `POST_AI_FAILURE` decision, with AI masked |
| V1.1 | `routing/mask.py` (which derives WAITs from `routing_attempt_count`), the 43-D encoder and every V1.1 artifact stay unchanged; the V1.1 path keeps its own mask provider |

### 3.4 CALLBACK: the frozen V1.1 model, unchanged

The frozen `callback.b1_5` parameters are reused as-is:

| Parameter | Value |
|---|---|
| answer probability | 0.65 per dial attempt |
| maximum attempts | 2 |
| completion window | 120 min |
| retry delay | 30 min |
| attempt duration | 1 min of advisor time |
| dropout hazard | 0.05 / h |
| `max_pending` | 200 |
| queue priority | lowest (callback class) |

**Reward accounting is unchanged:**

| Outcome | Reward |
|---|---|
| success | +2V |
| dropout | −3V (abandonment only) |
| `MAX_ATTEMPTS` or window expired | −1 |
| missed deadline | −4V |
| unfinished at horizon | −2V |
| pending time | −0.02 per minute |

**Mask:** CALLBACK is masked if `callback_allowed` is false, if callbacks are unavailable, or if the urgency prediction
is HIGH with less than 180 minutes of deadline.

### 3.5 Human handoff overhead (U2, decided): an explicit V2 change

**V2 rule:** for a contact whose `escalated` flag is set (a visible AI failure happened), the V1.1 handoff overhead
`v1_1.handoff_overhead_minutes` (mixture-cell value) is added **exactly once**, at the moment a human advisor
**actually connects** with the contact. This holds whichever path the connection takes:
- online human service start (`HUMAN_SERVICE_STARTED`): HUMAN_NORMAL, HUMAN_HIGH, or a human assignment after WAIT;
- **answered** callback (`CALLBACK_REACHED`). The overhead is added to the callback service.

It is **not** applied when a callback is merely scheduled, to an unanswered dial attempt, or to a contact that never
connects. A per-contact flag `handoff_applied` prevents double counting.

**Difference from V1.1.** V1.1 applied the overhead only on the online path (`_human_path`). The callback path never
added it. V2 closes this asymmetry so that CALLBACK gets no artificial advantage. V1.1 code paths and artifacts are
unchanged; the rule exists only in the V2 Twin path.

---

## 4. Shared human queue, priority and aging

There is **one shared human pool**; no separate advisors are invented.

**Service order when an advisor becomes free (non-preemptive):**
1. human-shortage holds (frozen V1.1 scenario mechanism, unchanged);
2. **AGED NORMAL** contacts, FIFO by the time they reached the aging limit;
3. **HIGH** contacts, FIFO by queue-entry time;
4. **NORMAL** contacts (INITIAL `HUMAN` and POST `HUMAN_NORMAL`), FIFO by queue-entry time;
5. callbacks (unchanged lowest class, FIFO).

**Aging rule (hard guarantee).**
- A NORMAL contact whose **cumulative human-queue waiting time** (`human_queue_minutes` + the current spell) reaches
  **A_age** is promoted to AGED NORMAL at that instant.
- From then on it receives the **next eligible human service opportunity**. Only shortage holds and AGED NORMAL contacts
  promoted earlier come before it.
- No newly arriving HIGH contact can postpone it.
- There is **no HUMAN_HIGH cap (U6)**. Aging is the fairness mechanism; any cap would need separate approval.

### 4.1 Primary aging limit (U3, decided): the theoretical median base patience of the frozen NORMAL online mix

**Sources (authoritative, frozen):**

| Item | Value and source |
|---|---|
| Configuration | `configs/normal_day.yaml` (SHA-256 `315cea00…edb933`), section `patience: model: weibull, weibull.shape: 1.5, weibull.floor_minutes: 0.5` |
| NORMAL scenario | `phase_e/scenarios.family_overrides("NORMAL") == {}`: the base configuration unchanged; `events.patience_scale = 1.0` |
| Distribution | `twin/patience.py` `PatienceDistribution` |
| Class mean | `twin/generator.py` `ContactGenerator._make_contact`: `m = request_types[type].patience_mean_minutes × channels[channel].patience_multiplier` |
| Class draws | request type and channel are drawn by **independent** categorical draws |

**Parameterisation, confirmed from the implementation.**
- `X = f + s · W`, where `W` follows the **standard** Weibull distribution with shape `k` (`numpy Generator.weibull(k)`,
  CDF `1 − exp(−w^k)`).
- **k = 1.5** is the **shape**.
- `s = (m − f) / Γ(1 + 1/k)` is the **scale**, chosen so that `E[X] = m`.
- **f = 0.5 min** is the **floor**, added to every draw. The implementation's CDF is `F(x) = 1 − exp(−((x − f)/s)^k)` for
  `x > f`, and `0` otherwise.
- Class median: `f + s · (ln 2)^{1/k}`.

**Classes and weights.** There are 4 request types × 4 channels. The weights are
`w = share(type) × share(channel)` (normalised): FAQ 0.40, BOOKING 0.30, CHANGE_CANCEL 0.20, COMPLAINT_INCIDENT 0.10;
PHONE 0.50, CHAT 0.30, WHATSAPP 0.15, EMAIL 0.05.

**Scope.**
- All V1.1 channels wait online in the simulator, so all are included.
- The mix is the configured **exogenous (depth-0) arrival mix**.
- Recontacts (patience × 0.8) are policy-dependent and not part of the configured mix, so they are excluded.
- The **frustration multiplier is not applied**: this is base patience.

| type \ channel (weight; class median, min) | PHONE | CHAT | WHATSAPP | EMAIL |
|---|---:|---:|---:|---:|
| FAQ (m = 6) | 0.200; 5.2718 | 0.120; 7.8746 | 0.060; 15.6830 | 0.020; 104.1779 |
| BOOKING (m = 8) | 0.150; 7.0070 | 0.090; 10.4774 | 0.045; 20.8885 | 0.015; 138.8818 |
| CHANGE_CANCEL (m = 7) | 0.100; 6.1394 | 0.060; 9.1760 | 0.030; 18.2858 | 0.010; 121.5299 |
| COMPLAINT_INCIDENT (m = 10) | 0.050; 8.7422 | 0.030; 13.0802 | 0.015; 26.0941 | 0.005; 173.5857 |

The class means `m` shown are the PHONE values; each channel multiplies them by its `patience_multiplier`.

**Mixture median.**
- `F_mix(t) = Σ_c w_c · F_c(t)`, using the implementation's own `PatienceDistribution.cdf` (floor included).
- `t_median = inf{t : F_mix(t) ≥ 0.5}`.
- It is found by bisection on the monotone `F_mix` over `[0.5, max_c Q_c(0.999999)]`. Bisection stops when the interval is
  shorter than 1e-12 min (51 iterations), with `F_mix(t_median) = 0.5000000000000`.
- No simulation and no sampling are involved.
- Record: `artifacts/v2_headroom/u3_aging_threshold.json`.

**Result: primary A_age = 8.387374 simulated minutes** (the overall mixture median). This is **not** the unweighted mean
of the class medians, which would be 42.93.

**Sensitivity (pre-registered, secondary): A_age = 3.0 min.** It equals the frozen service-level threshold. It is reported
next to the primary result and does not change the decision gate.

A_age is an **offline protocol parameter** computed from configured distributions. It never reveals an individual
customer's hidden patience to the Workforce Manager, the policies or the counterfactual planner.

### 4.2 Consistency requirements
- Without any HIGH contact, aging reproduces V1.1 FIFO exactly, because aged contacts are the oldest NORMAL contacts.
  Hence **V2 with Baseline 1 reproduces V1.1 queue order**. This is a regression test.
- Callbacks are not aged; they keep their 120-minute window.
- Accumulated human-queue time is kept across WAIT and queue re-entry.
- The discipline is implemented once and used by the V2 Twin, the hypothetical-world builder and the metrics. V1.1 keeps
  `simpy.PriorityResource` untouched.
- All compared branches use the same pool, the same priority semantics, the same FIFO within class, and the same A_age.

### 4.3 Fairness (U5, decided)
The **aging guarantee is a hard check**: in every branch, no AGED NORMAL contact may be passed by a HIGH contact.

The following are reported **descriptively**, separately for NORMAL and HIGH, with no invented numerical fairness
threshold:
- mean, maximum and p95 human-queue waiting time;
- the number of aging overrides (AGED NORMAL served ahead of waiting HIGH contacts);
- abandonment rate;
- deadline violations;
- correct resolutions.

---

## 5. Observation contract V2 (the frozen V1.1 43-D encoding is untouched)

`observation_schema = V2_INITIAL_POSTFAIL`:
- the 28 frozen semantic features, with identical definitions;
- `decision_type` (one-hot, 2);
- `wait_count` (0–3, scaled /3);
- `escalated` (bool).

All of these are observable. Nothing hidden is added: no true urgency, no patience, no AI correctness, no scenario label,
and no A_age-derived per-contact quantity.

The V2 encoder is a **separate** registered schema. `ObservationEncoder` (V1_1_43D) is never modified.

---

## 6. Frozen baselines

Both baselines run under the same V2 Twin mechanics, reward, masks, queue discipline, aging rule, handoff rule and paired
hypothetical futures as every candidate.

### Baseline 1: legacy escalation (`B1-LEGACY-v1`)
- `INITIAL`: the frozen V1.1 `RulePolicy` (θ = 0.5, queue_max = 2, congested → AI). It only ever outputs AI or HUMAN.
- `POST_AI_FAILURE`: **always `HUMAN_NORMAL`**. It is never modified on the basis of results.

### Baseline 2: contextual rule (`B2-CTX-v1`), frozen
- `INITIAL`: the same frozen V1.1 RulePolicy.
- `POST_AI_FAILURE`, in this order:
  1. If `urgency_pred == HIGH` (the frozen intake prediction enum): **`HUMAN_HIGH`**.
  2. Else, **`CALLBACK`** if all of the following hold:
     - CALLBACK is valid in the V2 mask (allowed, available, not urgent-short-deadline);
     - `humans_available == 0` and `human_queue_size ≥ 2`;
     - `deadline_remaining_pred ≥ 180` min.
  3. Else: **`HUMAN_NORMAL`**, the fallback, which is never masked.
- **WAIT is never chosen** by B2.
- **Threshold origins** (no tuning):
  - the queue condition is the frozen RulePolicy congestion definition (`queue_max = 2`);
  - 180 min is the frozen `urgent_deadline_threshold_minutes`, which also exceeds the 120-minute callback window;
  - HIGH urgency is the frozen intake prediction.

---

## 7. Leakage-free headroom methodology

**Days (Stage 1B amendment: calibration and evaluation are disjoint).**

| Set | Seeds | Mapping | Use |
|---|---|---|---|
| **Evaluation** | `V2_HEADROOM_EVAL_SEEDS` = 4000–4079 | positional over exactly these 80 seeds: seed `4000+i` → `FAMILIES[i // 10]`, cell `MIXTURE_CELLS[(i % 10) % 4]` (`protocol.eval_days`); 8 families × 10 days, each family h0 ×3, h1 ×3, h2 ×2, h4 ×2 | POST_AI_FAILURE states for H1/H2/H3 (B1, B2, robustness, sensitivities, K = 64); **never** for `f_ref` |
| **Calibration** | `V2_HEADROOM_CAL_SEEDS` = 4080–4089 | its own explicit mapping (`protocol.cal_days`, never the evaluation index): 10 **NORMAL** days, cells h0 h1 h2 h4 h0 h1 h2 h4 h0 h1 (h0 ×3, h1 ×3, h2 ×2, h4 ×2), the cell pattern of the NORMAL evaluation days | **only** `f_ref` (A1); **never** an evaluation state |

**Enforcement of the separation:**
- **Registry:** both sets are registered in `seeds.py`, which asserts at import time that they are disjoint.
- **Every entry point checks the set:**
  - `eval_days`, `cal_days`, `calibration_trace` and `live_b1_day` all go through `require_seeds`;
  - a calibration day passed to `live_b1_day`, or an evaluation day passed to `calibration_trace`, raises
    `SeedPolicyError` before any simulation;
  - `protocol.assert_disjoint` runs at every stage authorization.

The amendment exists because the Stage-1 freeze (`f37bbe39`) derived `f_ref` from NORMAL days 4000–4009, which were
also evaluation days. That freeze is **superseded**.

**State generation.**
- Each DEV day is run live with B1. This is equivalent to V1.1 dynamics.
- The same sampled states are used for every comparison row of §7.1a. Only the branch continuation differs between rows;
  the state distribution does not.
- Every POST_AI_FAILURE decision state is recorded, as observable data only.
- **20 states per day** are sampled with a fixed seed (outcome-blind, uniform over the day's eligible POST states),
  giving about 1,600 states. If a day has fewer, all of its states are used. The actual per-day counts are recorded in
  the pre-branch freeze; they are not assumed to be 20.

**Hypothetical worlds.** For each state:
- A `V2Snapshot` is built with `v2_postfail/snapshot.take_snapshot` (whitelist of observable fields; Phase F perception
  filter for events). It adds the V2 fields: the queue class of contacts in the system, `escalated`, `wait_count` and
  accumulated queue time.
- **K = 32 new hypothetical futures** (primary, revised before any result to address L2) are generated: seeds `2**40 + crc32("v2hr|day|state") * 64 + k`, disjoint from all
  day seeds and from the Phase F what-if seeds by tag.
- Hidden attributes are re-drawn from the frozen generator distributions given the observed attributes.
- **Never used:**
  - hidden scenario identity;
  - true future arrivals or AI condition;
  - true urgency;
  - patience;
  - future service, abandonment or callback draws.
- The true live future is never copied or replayed.

### 7.0a Sampled states, f_ref and in-system restoration (Stage 1 implementation clarifications, before any result)

**Sampled states.**
- **Eligible population:** the live-B1 routing decisions with `decision_type == POST_AI_FAILURE` and `wait_count == 0`.
  Under B1 that is every POST state, because B1 never WAITs.
- **Never eligible:** INITIAL decisions.
- **Dependence on the live run:** a POST state exists only after an observed AI failure in the live B1 run. This
  dependence on the live trajectory is expected and observable. Selection never depends on branch results, future
  information or anything unobservable at decision time.
- **Rule:**
  - if a day has ≤ 20 eligible states, all are selected;
  - otherwise 20 are drawn **uniformly without replacement**, with no weighting and no exclusion, using
    `SeedSequence(20261028, spawn_key=(day_seed,))` (`protocol.sample_indices`);
  - `state_id = "day_seed:index"`.
- **Two-pass consistency check** (`protocol.collect_day`):
  - **pass 1** counts the eligible states and fixes the indices;
  - **pass 2** replays the same day and captures exactly those snapshots;
  - pass 2 must reproduce pass 1's eligible count, its sequence of eligible contact ids and the selected indices, and
    every captured snapshot must target the expected contact. Otherwise `ReplayDivergence` is raised: fail closed.
  - The per-day eligible counts and selected indices are recorded in `dev/pre_branch_freeze.json`.

**A1, world-model reference `f_ref` (approved; calculation procedure frozen here, value computed only in the authorised
DEV stage).** The Phase F world model needs a reference "normal" AI failure rate.
- **Routing used:** INITIAL = frozen `RulePolicy`, POST_AI_FAILURE = B1 (`HUMAN_NORMAL`). This is a dedicated
  calibration run, `protocol.calibration_trace`, which collects **no** evaluation snapshot.
- **Days:** the 10 **calibration** days 4080–4089 only (NORMAL, cells h0 ×3, h1 ×3, h2 ×2, h4 ×2). Evaluation days
  4000–4079 never contribute.
- **Evaluation instants:** the first routing decision at or after each 15-minute boundary `k·15` (k = 1, 2, …) of the
  simulated day. At most one evaluation per boundary.
- **Window:** the observable events with timestamp in `[t − 30, t]`, where t is the evaluation instant. Events are taken
  after the Phase F perception filter, so truth is stripped.
- **Denominator (`n`):** the completed AI attempts in the window, i.e. the number of `AI_APPARENT_RESOLUTION` events
  (correct or false resolution, which the centre cannot tell apart) plus `AI_VISIBLE_FAILURE` events.
- **Numerator:** the observed failures, i.e. `AI_VISIBLE_FAILURE` + `FALSE_AI_DISCOVERED` events in the window. This is
  the same definition as the twin's own indicator and as the Phase F KPI.
- **Window rate:** `min(1, numerator / n)`.
- **Zero or small denominators:** a window with `n < 10`, including `n = 0`, is **excluded**. It is neither imputed nor
  counted as 0.
- **Aggregation:** `f_ref` = the **median** of the retained window rates, pooled over all evaluation instants of the 10
  calibration days (`protocol.f_ref_from_traces`).
- **Fail closed:** if no eligible window remains, or if the median is ≥ 1 (which makes the multiplier undefined), a
  `FRefError` is raised and nothing is written.
- **Where `f_ref` is used:** only in the hypothetical-world AI success model, through `m̂ = clip((1 − f_obs) /
  (1 − f_ref), 0.3, 1)` (`agent.whatif.ai_multiplier`). It is not a B2-CTX-v1 threshold and not a decision-state
  feature.
- **Single value:** `f_ref` is used for **every** comparison, i.e. the B1 and B2 sets, the AIFirst robustness sets and
  every sensitivity. It is never recomputed per baseline, branch or set, and never revised from branch outcomes.
- **Provenance:** the value is recorded in `artifacts/v2_headroom/dev/f_ref.json`. The procedure, seeds and mapping,
  the number of eligible and excluded windows, per-day provenance, the code commit, the spec hash and the SHA-256 of
  `f_ref.json` and `calibration_traces.json` are recorded in `dev/calibration_freeze.json`. All of this is written by
  the separate `calibrate` stage (`scripts/run_v2_headroom.py --stage calibrate`), long before any branch.
- **Not computed in Stage 1.** The Phase F value (0.364, measured under PPO routing) is not reused.

**Restoration of in-system contacts** (`V2Twin.seed_contact`, `world.restore_world`). Each contact resumes from its exact
pending point, using its OBSERVABLE lifecycle state.

All contacts are restored at `start = now − 1e-6`, in this creation order:
1. contacts already holding an advisor;
2. holds for unexplained occupancy;
3. AI-in-service contacts;
4. all others, by live state-entry time.

The following are copied exactly from the snapshot:
- `escalated` and the decision context (an escalated contact stays POST_AI_FAILURE, so AI stays masked);
- `wait_count` and `routing_attempt_count`;
- the queue class and the human-queue time of earlier spells;
- the online wait so far;
- `handoff_applied`;
- the callback creation time, attempt count and attempt times;
- the live state-entry time (the timer and FIFO reference).

**Hidden attributes** are re-drawn from the frozen generator distributions given the observed type, channel and
language, never copied from the live truth:
- **Patience:** the total patience is conditioned on exceeding the observed online wait. For escalated contacts, the
  frozen V1.1 frustration rule of the hypothetical cell is applied to the remainder.
- **Service in progress:** the total human or AI service time is conditioned on exceeding the observed elapsed time
  (handoff included if already applied).
- **Conditional draws:** rejection sampling with 50 tries. The documented fallback is the elapsed time + 0.1 min.
- **Deadline:** the observed predicted deadline.

| Live state | Restoration semantics |
|---|---|
| `PENDING_INITIAL` / `PENDING_POST` | gets its pending decision, in the same context (masks recomputed by the frozen V2 mask) |
| `WAITING` | resumes the **remaining** re-evaluation time `2.0 − elapsed`; it can still be woken early by an idle advisor; `wait_count` is unchanged; the re-evaluation is POST_AI_FAILURE |
| `HUMAN_QUEUE` | re-enters the shared pool in its class with its **original queue-entry time** (FIFO position) and its aging clock (`entry + A_age − earlier-spell time`) |
| `HUMAN_SERVICE` | the advisor is already held; the **residual** service runs, then the frozen resolution; no new service start, no second handoff |
| `AI_QUEUE` | re-enters the AI queue (FIFO by live entry time); its attempt has not started |
| `AI_SERVICE` | the attempt **in progress continues** for its residual time. It is not restarted and gets no new start event. Its outcome is drawn at completion with the non-degraded probability, because the attempt started before the snapshot and therefore before any hypothetical degradation window. A completed AI attempt is never replayed, and an escalated contact never receives AI |
| `CALLBACK_QUEUE` | the callback continues with its original creation time (120-minute window), attempt count and attempt times. After a failed dial, the next request waits until `last dial + 1 + 30` min; a never-dialled callback keeps its original queue position |
| `CALLBACK_ATTEMPT` | the dial in progress continues (the advisor is held) for `1 − elapsed` min, then the frozen answer draw |
| `CALLBACK_SERVICE` | connected: the advisor is held, the residual service runs, then success |
| awaiting false-AI discovery | not restored: the centre believes these contacts resolved, so they are not in the observable system |

**Callback dropout clock:** re-drawn from the restoration instant as Exp(frozen hazard). This is exact for the constant
dropout hazard, which is memoryless. Indicators are warmed from the observable 60-minute history (the Phase F
`_warm_indicators` rule). The discounted-return origin is `start − 1e-6`.

**Verification** (tests 49–53b; two fixtures from opened E.1 days, with 7 distinct lifecycle states including a HIGH
queue entry, prior callback attempts and a dial in progress):
- a round trip (live snapshot → restore → snapshot) reproduces every contact's state, context, counters, waits and
  callback history, and the exact human-queue order;
- restoration cannot bypass masks: no AI after a failure, and no fourth WAIT;
- no completed effect is duplicated: no re-started AI attempt, no re-scheduled callback, no second handoff, and callback
  attempts never exceed 2;
- the restored world is identical for every evaluated action;
- resumed WAIT timers and callback retry times follow the live clocks.

**Note on the targeted audit.** That audit replayed the true day up to the target, keeping the hidden attributes of
contacts already in the system. V2 does **not** reuse that state reconstruction, because of the leakage rule. Only its
continuation and valuation convention is reused (U4).

### 7.1 Continuation and value through the end of the day (U4, decided)

V2 reuses **exactly the continuation convention of the frozen targeted headroom audit**. Sources:
- `src/callverse_workforce/targeted/audit.py` (`jobs_for`, `analyze_subset`);
- `src/callverse_workforce/headroom/branch.py` (`simulate_branch`, `run_branch`, `DiscountedReturn`; module docstring
  steps 4–5);
- `artifacts/targeted_initial_headroom/preregistration.json`, which records `primary_continuation` and `robustness_continuation`.

The convention:
1. The forced action is applied **exactly once** at the target decision.
2. Then the **continuation policy** takes **every** later decision **until the end of the simulated day**. This includes
   the target contact's own later decisions, for example after WAIT. The day horizon is
   `scenario.horizon_minutes = arrival_window + drain = 780` min for the frozen configuration.
3. The day is closed by the frozen end-of-day `finalize`:
   - every non-terminal contact is charged `unfinished` (−2V);
   - undiscovered false AI resolutions are settled (`false_ai_discovery.settle_at_horizon: true`).

   The V1.1 reward accounting and end-of-day semantics are unchanged.
4. **Value = the SMDP-discounted return from the target time:**
   - every event reward is discounted by `γ^(t_event − t_target)` with **γ = `smdp.gamma_per_minute` = 0.995**;
   - time-integrated costs are integrated analytically over each interval (`DiscountedReturn.factor`);
   - the analysed quantity is `discounted_return`, the one `targeted/audit.analyze_subset` reads.
5. The same continuation, horizon, discounting and terminal treatment apply to **every** compared action and baseline.

The Phase F 120-minute horizon with terminal cost is **not** used.

### 7.1a Continuation policy (Decision C)

The continuation policy is fixed **by the baseline comparison**, never by the action being evaluated. After the evaluated
action is applied once at the target POST_AI_FAILURE decision, every later decision until minute 780 is taken by the
policies below. This includes other contacts' decisions and the target contact's own later decisions, for example its
re-evaluation after WAIT.

| Setting | Comparison vs | INITIAL decisions | POST_AI_FAILURE decisions |
|---|---|---|---|
| **Primary** | **B1** | frozen V1.1 `RulePolicy` (θ = 0.5, queue_max = 2, congested → AI) | **B1** (`HUMAN_NORMAL`) |
| **Primary** | **B2** | frozen V1.1 `RulePolicy` | **B2** (`B2-CTX-v1`) |
| Robustness | B1 | `AIFirstPolicy` | B1 |
| Robustness | B2 | `AIFirstPolicy` | B2 |

**Each comparison has its own branch set.**
- For a state s and a comparison X, every valid action at s (the candidates and X's own action x(s)) is evaluated with
  **the same** continuation of that row, on **the same** K futures.
- The H1–H3 statistics against X use only the branch set of X's row.
- Results of different rows are never pooled.
- The B1 and B2 decisions use the same INITIAL continuation within a setting.

**Repository representation.**
- RulePolicy and AIFirstPolicy are `baselines/policies.RulePolicy` and `AIFirstPolicy`, built with `make_policy` from the
  frozen `artifacts/v1_1/baselines/frozen/frozen_v1_1_policies.json`.
- RulePolicy returns AI (if valid and `ai_resolution_score ≥ θ`), else HUMAN (if an advisor is free or the queue is
  < queue_max), else `_first_valid(congested = AI, HUMAN)`. AIFirstPolicy returns `_first_valid(AI, HUMAN, CALLBACK, WAIT)`.
- In the V2 INITIAL context only AI and HUMAN are valid, so both policies output **only AI or HUMAN** without
  modification. "Restricted to AI/HUMAN" is therefore satisfied by the frozen code plus the V2 INITIAL mask; nothing is
  re-coded.
- B1 and B2 are new deterministic V2 policies (§6). They exist only as specified here; they are implemented in the later,
  approved stage.

**Enforcement of an identical continuation across actions.** The frozen job builder `targeted/audit.jobs_for` constructs
one continuation spec `cont` per call and attaches the same object to every forced action and future of a state
(`BranchJob(..., a.value, variant, pre, cont)`). `headroom/branch.simulate_branch` then applies the forced action
exactly once (`env.step(action)`) and calls `cont.predict` for every later decision until the day ends. V2 reuses this
structure, with one branch-job set per row of the table. A static test (test 44) asserts that within a set, the
continuation spec is identical for all actions.

**Points to verify at implementation time** (the V2 Twin does not exist yet, so these cannot be checked in code now):
- the V2 Twin tags each decision point with `decision_type`: INITIAL at first routing, POST_AI_FAILURE after a
  non-hangup visible failure and at the WAIT re-evaluations that follow;
- the V2 mask provider masks AI in POST_AI_FAILURE;
- the continuation dispatches by `decision_type`.

In V1.1, the absence of a second AI attempt is structural (escalation is automatic). V2 makes it an explicit mask rule.
These are implementation requirements (tests 28–31, 44–45), not existing code.

### 7.1b World-model assumption for end-of-day branches (R1)

**Primary assumption: constant observed conditions until closing.** The hypothetical world, built from the observable
snapshot (§7), keeps three things **unchanged until minute 780**:
- the currently observed **arrival scale** (`forecast_30min / reference expectation`, clipped to [0.5, 3]);
- the observed **AI condition** (`m̂` from the observed 30-minute AI failure rate);
- the **unexplained staff occupancy** (occupied advisors not accounted for by visible service, held to the end of the
  day).

This is a **modelling assumption**, not a claim that real operating conditions stay constant through the day. The
γ = 0.995/min discount, about a 138-minute half-life, reduces the weight of distant outcomes. It **does not remove** the
bias the assumption can cause, for example in an incident that ends before closing.

**Secondary sensitivity: the existing Phase F return to normal.** The only return-to-normal model in the repository is
the Phase F DEV-only mean-reversion world model:
- defined in `agent/whatif.py`: `world_parameters`, `degradation_minutes = mean_reversion_minutes` when
  `world_model == "mean_reversion"`, applied through `hypothetical_config`;
- with `agent/config.py` `mean_reversion_minutes = 60.0`;
- documented in `docs/phase_f_dev_protocol.md` §8.

It is reused **unchanged**: the observed AI condition persists for **60 minutes** after the target time, and then the AI
returns to the frozen normal behaviour for the rest of the day. It is reported separately and never replaces the primary
assumption. Neither variant is tuned after results.

**Limitation, documented, not invented.** That existing model reverts **only the AI condition**. No authoritative
return-to-normal definition exists for the arrival scale or for unexplained occupancy, so in the sensitivity they stay at
their primary (constant) treatment. No new reversion dynamics are introduced.

### 7.2 Leakage gate (must pass before any headroom run)
The 7 Phase F checks are repeated with V2 snapshots:
- identical snapshot + identical seeds give an identical output under a swap of the hidden source (for example NORMAL
  vs AI_DEGRADATION);
- the same holds under mutation of every hidden field;
- zero exact-time overlap with live future arrivals;
- the live RNG is untouched;
- seeds ≥ 2⁴⁰;
- no forbidden attributes;
- the planner accepts a snapshot only.

Any failure means `LEAKAGE TEST FAILED`, and work STOPS: no headroom run and no training.

---

## 8. Frozen metrics and acceptance criteria

### 8.1 Exact reused definitions (no modification)

**"Clearly better" (H1).** Source: `src/callverse_workforce/headroom/stats.py`, functions `paired_interval`,
`clearly_positive` and `T975`. These are the Phase C functions reused unchanged by `targeted/audit.py` for its pairwise
`clearly_positive` flags:

```python
T975 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
        11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131, 16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093,
        20: 2.086, 24: 2.064, 29: 2.045}      # two-sided 97.5% Student-t quantiles by df
def t_quantile(df): T975[df] if df in T975 else (T975[max(k <= df)] if df < 30 else 1.96)
def paired_interval(diffs):  mean = d.mean(); sd = d.std(ddof=1); half = t_quantile(K-1) * sd / sqrt(K)
                             -> t_lo = mean - half, t_hi = mean + half
def clearly_positive(diffs): return paired_interval(diffs)["t_lo"] > 0
```

- Action `a` is **clearly better** than action `b` on a set of paired futures iff `clearly_positive(G[a] − G[b])` on
  those futures. That is, the two-sided 95 % paired Student-t interval (df = n − 1, where n is the number of futures
  used) of the mean difference has a lower bound strictly above 0. Under the R2 protocol below, n = K/2 (the held-out
  fold).
- The state label `a_BEST` / `TIE` (`analyze_state`) is the same test applied to best vs second-best. It is reported as
  "action-best frequencies after ties and uncertainty".
- The thresholds `CLEAR_MEANINGFUL = 0.10`, `CLEAR_WEAK = 0.05` and `ADV_MEANINGFUL = 0.5` are the constants of
  `targeted/audit.py` (lines 31–33).

**Cross-fitted advantage (H2).** Source: `headroom/stats.py` `analyze_state`, `regret[name]["cross_fitted"]` (Phase C
2-fold split and swap):
- the futures are split into `{0..K/2−1}` and `{K/2..K−1}`;
- the argmax action is chosen on one half and evaluated against the baseline's action on the other half;
- the halves are swapped, and the two results are averaged.

**Day-clustered CI (H3).** Source: `headroom/stats.py` `cluster_bootstrap_mean`: a 95 % percentile CI of a mean that
resamples whole days (B = 4000), keyed exactly as in the targeted audit.

### 8.2 Criteria against a baseline X ∈ {B1, B2}

`x(s)` is X's action in state s.

| Condition | Definition |
|---|---|
| **H1** | the share of states where the **held-out selected alternative** is clearly better than x(s) (definition 8.1, R2 protocol in §8.2a) is **≥ 10 %** |
| **H2** | the mean cross-fitted advantage over X is **> +0.5** discounted reward per decision |
| **H3** | the day-clustered 95 % CI lower bound of that advantage is **> 0** |

- **MEANINGFUL HEADROOM vs X** iff H1 ∧ H2 ∧ H3.
- **WEAK** iff not meaningful, and either the H1 share is ≥ 5 % or H2 and H3 both hold.
- **NONE** otherwise.

If fewer than 1,000 states are analysed, the report adds `LIMITED STATISTICAL POWER`.

### 8.2a H1 with separated selection and evaluation (R2)

**Problem.** Taking the union of pairwise positive tests over up to 3 alternatives on the same futures inflates H1: the
best of several noisy alternatives is selected and tested on the same data.

**Method.** The method reuses the authoritative fold split of `headroom/stats.py` `analyze_state` (the "Phase C 2-fold
split / swap"):
- `half = K // 2`;
- `folds = (arange(half), arange(half, K))`;
- the folds are used in both orders, `for sel, ev in (folds, folds[::-1])`;
- the argmax tie-break is the existing `max(acts, key=lambda a: (G[a][sel].mean(), -acts.index(a)))`.

For a state s, a baseline X with action x(s), and the valid alternatives `A' = valid(s) \ {x(s)}` (where `A'` is
non-empty):

1. **Selection (fold `sel` only):** `a*_sel = argmax_{a ∈ A'} mean(G[a][sel])`. Exactly one alternative is chosen, with
   the existing tie-break, using only the selection-fold futures.
2. **Evaluation (fold `ev` only):** `c_sel = clearly_positive(G[a*_sel][ev] − G[x(s)][ev])`. This is the frozen
   `paired_interval` on the n = K/2 held-out paired futures (df = K/2 − 1, `t_quantile` from `T975`).
3. **Rotation:** steps 1–2 are repeated with the folds swapped.
4. **State-level H1 value:** `h1(s) = (c_fold1 + c_fold2) / 2 ∈ {0, 0.5, 1}`. Only out-of-fold evaluations are
   aggregated.
5. **H1 share:** the mean of `h1(s)` over the analysed states, compared with the unchanged threshold **10 %**.
6. **Day-level dependence:** the H1 share is reported with a day-clustered CI (`cluster_bootstrap_mean` over `h1(s)`,
   clustered by day seed). The pass/fail rule is the point share against 10 %, exactly as the targeted audit applied
   `CLEAR_MEANINGFUL` to its point share.

A state with no valid alternative (`A'` empty) contributes `h1(s) = 0` and is counted. The action used for selection is
never tested on the futures that selected it.

**H2 and H3 are unchanged.**
- H2 is `analyze_state(...)["regret"][X]["cross_fitted"]`. It already separates selection (argmax over all valid actions
  on one fold) from evaluation (the other fold), and its result can be 0 or negative when the baseline action is
  re-selected.
- H3 is the day-clustered CI of H2.

The difference is stated explicitly. H1 selects among alternatives only; H2 selects among all valid actions, as in the
frozen regret code.

**Statistical consequence, documented.** Each held-out test uses n = K/2 futures:
- 16 at the primary **K = 32** (df 15, `T975[15]` = 2.131);
- 32 in the **K = 64** stability check (df 31; the frozen `t_quantile` returns 1.96 for df ≥ 30). This lowers power relative to a full-K test. It is the price of
removing the selection bias. No threshold is changed to compensate.

**Validation requirement.** This combination of existing functions (fold split, argmax tie-break, `clearly_positive`)
introduces no new statistic. Its implementation must pass two synthetic tests before use:
- **test 46:** under a null where all actions are equal in distribution, the H1 share is about 2.5 % or less (the
  one-sided α of the frozen test) and does not grow with the number of alternatives;
- **test 47:** an alternative with a large planted advantage is detected.

### 8.3 Stability and fairness requirements
- **Pre-registered stability rule (K = 64, selected summary only).**
  - **Scope:** the **same** pre-selected 25 % subsample of states (seed 20261027, drawn **once** from the sorted **collected** state ids at the end of `collect`, saved to
    `dev/k64_state_ids.json` and frozen by hash in the committed pre-branch freeze; `branches` and `analyze` **load**
    this list and never recompute it) is
    used for both K values, separately for **each of the two primary comparisons** (vs B1, vs B2). The check is not
    extended to all states, the robustness rows or the sensitivities.
  - **What is compared:** on that subsample, H1, H2 and H3 are computed twice: from the primary K = 32 branches (the
    subsample rows of the full run) and from the K = 64 re-run. Each uses the frozen §8.2 definitions and thresholds and
    the day-clustered CI. The three **pass/fail verdicts** are then compared (`stats.mc_stability`).
  - **Result:** if **any** of the H1, H2 or H3 verdicts differs between K = 32 and K = 64, in either primary comparison,
    the result is **`UNSTABLE`** and **PPO V2 is not trained** (gate verdict `UNSTABLE — PPO V2 TRAINING NOT
    JUSTIFIED`). A subsample mismatch also fails closed as `UNSTABLE`.
  - **Fixed before any result.** The rule is not relaxed or reinterpreted afterwards. The primary K = 32 **full-sample**
    results are reported separately from this subsample comparison.
- **Aging guarantee (§4.3).** It must hold in every branch.

### 8.4 Reported metrics (descriptive)
- action-best frequencies, raw and after ties and uncertainty;
- the cross-fitted regret of B1 and of B2;
- paired differences against both baselines, with day-clustered CIs;
- best − second-best gaps: median and p90, and the share of states with a gap > 0.5;
- everything above by scenario family and by urgency stratum;
- NORMAL vs HIGH waiting and aging metrics;
- WAIT outcomes (re-evaluations, abandonment during WAIT, limit reached) and CALLBACK outcomes (success, dropout,
  max-attempts, window expired, unfinished);
- the A_age = 3.0 sensitivity;
- the K = 64 subsample check.

### 8.5 Decision gate (primary continuation of each comparison, §7.1a; primary world model and A_age)
- **PPO V2 training can be considered only if:**
  - the result is MEANINGFUL vs B1 **and** MEANINGFUL vs B2;
  - the §8.3 stability rule returns `STABLE` for both primary comparisons;
  - the aging guarantee holds.
- If the stability rule returns `UNSTABLE`, that takes precedence: the verdict is `UNSTABLE — PPO V2 TRAINING NOT
  JUSTIFIED`.
- MEANINGFUL vs B1 but not vs B2: the report says *"the contextual rule already captures the measured advantage"*. **PPO V2
  training is not justified** by this experiment.
- Otherwise: **PPO V2 training not yet justified.**
- The MEANINGFUL vs B1 result uses the primary B1 row; the MEANINGFUL vs B2 result uses the primary B2 row (§7.1a).
- The AIFirst-INITIAL robustness rows, the mean-reversion world model (§7.1b) and the 3.0-minute aging sensitivity are
  descriptive and reported separately. They cannot change the gate.

**Not allowed after the results:**
- changing the reward;
- relaxing H1–H3;
- tuning B2 or A_age;
- changing WAIT, CALLBACK or handoff semantics;
- choosing favourable families;
- using either protected TEST range;
- starting training automatically.

A negative headroom result is a valid scientific result.

---

## 9. Seed policy and audit

| Range | Role | Status |
|---|---|---|
| 2240–2999 | V2 final test | **closed**, never used |
| 3500–3769 | Phase F TEST | **closed**, never opened |
| 3000–3159 | Phase F DEV | used |
| **4000–4079** | **V2 headroom evaluation** (`V2_HEADROOM_EVAL_SEEDS`) | audited (amended): **0 collisions** |
| **4080–4089** | **V2 headroom calibration** (`V2_HEADROOM_CAL_SEEDS`; `f_ref` only) | audited (amended): **0 collisions** |
| ≥ 2⁴⁰ | what-if futures (tagged) | disjoint by construction |

**Audit** (`artifacts/v2_headroom/dev_seed_audit.json`; read-only, no simulation):
- the full registry and every logged or regenerable source: PPO training days, sampler streams, PPO init seeds, Phase E
  audit days, targeted days;
- the V1.1 final test, the V2 reserve, Phase F DEV and Phase F TEST;
- every integer under a JSON key containing "seed" in all 493 artifact files (420 MB). A positive control found the known
  used seeds 3080, 1681 and 2005;
- an AST literal scan of `src/`, `tests/` and `scripts/`. Its one hit, `cluster_bootstrap_mean(b=4000)`, is a bootstrap
  count, not a seed.

**Not covered:** simulations outside this repository and deleted artifacts.

**Amended audit** (`artifacts/v2_headroom/dev_seed_audit_amended.json`; `scripts/run_v2_headroom.py --stage audit`;
static, no simulation). It covers evaluation 4000–4079 and calibration 4080–4089:
- **Registry and logged sources:** the same as above, plus the V1.1 final test, the protected ranges and Phase F DEV.
- **Artifacts:** every seed-keyed integer in all artifact files except the protocol records under
  `artifacts/v2_headroom/`.
- **Code:** AST literals in src/tests/scripts. Each hit is classified **by exact file and value with a stated reason**:
  - the declarations of the new seed sets in `seeds.py`;
  - the audit's own declaration table;
  - `cluster_bootstrap_mean(b=4000)`;
  - range assertions and synthetic fixtures in the V2 tests, which run no simulation.
- **Positive control:** the known used seeds 3080, 1681 and 2005 must be detected.

**Result:** 0 collisions, no evaluation/calibration overlap, no unexplained literal, positive control detected.

A first run of the amended audit **failed closed** on an unclassified literal in the audit's own declaration table.
The table entry was corrected to list exactly its own values, and the audit was re-run.

Later V2 stages each need their own fresh, audited ranges.

---

## 10. Test plan (implemented with V2, before any headroom run)

**WAIT and U1:**
1. Re-evaluation comes after 2 minutes, or earlier when a human genuinely becomes idle.
2. `wait_count` starts at 0 for every contact instance, including recontacts.
3. `wait_count` increments only when WAIT is executed; it is never incremented by other actions or by context changes.
4. The V2 mask forbids a 4th WAIT (`wait_count ≥ 3`), and `routing_attempt_count` does not influence the WAIT mask.
5. Every re-evaluation after a POST_AI_FAILURE WAIT is `POST_AI_FAILURE`, with AI masked.
6. The V1.1 mask (`routing/mask.py`) is byte-identical, and V1.1 behaviour is unchanged.

**CALLBACK:**

7. The answer probability is 0.65 (configuration check and a deterministic fixed-stream check).
8. At most 2 attempts.
9. The 120-minute window is enforced.
10. Dropout, failure, deadline and unfinished accounting are identical to V1.1.

**Handoff (U2):**

11. The overhead is added once at online human connection for escalated contacts.
12. It is added once at an **answered** callback for escalated contacts.
13. It is not added at callback scheduling or on an unanswered dial.
14. It is never added twice (`handoff_applied`).
15. Non-escalated contacts never receive it.
16. V1.1 handoff behaviour is unchanged.

**Queue and aging (U3):**

17. HIGH is normally served before NORMAL.
18. A NORMAL contact beyond A_age cannot be postponed by newly arriving HIGH contacts.
19. FIFO holds within each class.
20. The same discipline is used by the twin, the hypothetical builder and the metrics.
21. Behaviour is consistent across WAIT, CALLBACK and queue re-entry; accumulated queue time is kept.
22. With no HIGH contacts, the V2 queue reproduces V1.1 FIFO.
23. The A_age value equals the recorded `u3_aging_threshold.json` value, recomputed analytically.
24. No per-contact patience reaches the policy or the planner.

**V1.1 preservation:**

25. V1.1 code paths are bit-identical (already-opened V1.1 days re-simulated and matching).
26. V2 with B1 reproduces V1.1 dynamics. In Stage 1 this is verified on **already-opened E.1 development days** (all
    8 families and all 4 cells), never on the V2 DEV range, **except for the documented U2 handoff change, which only affects
    post-failure callbacks; B1 never uses CALLBACK**. If exact identity proves impossible, work stops for review with the
    documented cause.
27. The 43-D encoder, masks, reward, checkpoints and frozen artifact hashes are unchanged.

**Decision context:**

28. A POST_AI_FAILURE point follows every non-hangup visible failure, and never a false resolution.
29. `decision_type` is present on every event.
30. INITIAL offers AI and HUMAN only.
31. The V2 registry (ActionRegistry), the V2 mask provider (MaskProvider interface) and the V2 observation contract
    and encoder load through the **unchanged** Phase F agent shell, and route INITIAL decisions. POST_AI_FAILURE routing
    *through the agent shell* is out of scope for the headroom protocol, which runs at Twin level (L4).

**Baselines:**

32. B1 is deterministic.
33. B2 follows the frozen condition order on hand-built states, and its fallback is valid.

**Continuation (U4):**

34. The forced action is applied once, then the continuation policy runs to the 780-minute horizon.
35. The end-of-day `finalize` settlement is identical to V1.1.
36. The discounted return equals `DiscountedReturn` with γ = 0.995.
37. Every action and baseline uses the same horizon and terminal treatment.

**Leakage and statistics:**

38. The 7 leakage checks pass with V2 snapshots.
39. H1 uses `headroom.stats.clearly_positive` exactly, and H2/H3 use `analyze_state` cross-fitted regret and
    `cluster_bootstrap_mean`.
40. The gate, the WEAK/NONE logic and the MC flag are correct on synthetic data.
41. Scenario and stratum results cannot change the gate.

**Seeds:**

42. Protected TEST ranges are inaccessible.
43. A DEV collision causes an abort.

**Continuation and R2:**

44. Within one comparison set, every evaluated action and the baseline's own action use the identical continuation spec
    and the identical K futures. The continuation never depends on the evaluated action.
45. The continuation dispatches by `decision_type` according to the §7.1a table. INITIAL outputs are only AI or HUMAN.
    AI is masked at every POST_AI_FAILURE decision.
46. Synthetic null test for the held-out H1 (§8.2a): the H1 share is about 2.5 % or less and does not grow with the
    number of alternatives.
47. Synthetic planted-effect test for the held-out H1: the effect is detected. Selection and evaluation folds never
    overlap.
48. The mean-reversion sensitivity uses the unchanged Phase F definition (`world_model = "mean_reversion"`, 60 min, AI
    condition only).

**Restoration (Stage 1 additions):**

49. Round trip: live snapshot → restoration → snapshot reproduces state, context, counters, waits, callback history and
    the human-queue order. Run on two fixtures.
50. Restoration cannot bypass masks: no AI for an escalated contact, and no fourth WAIT.
51. No duplicated completed effects: no re-started AI attempt or second AI start, no re-scheduled callback, no second
    handoff, callback attempts ≤ 2, and no aging violation.
52. The restored world is identical for every evaluated action; the forced action is applied only afterwards.
53. / 53b. Resumed WAIT timers and callback retry times follow the live clocks, checked statically and dynamically.

**Historical-test amendment (approved):** `tests/integration/test_v2_isolation.py` runs three checks:
- static imports: no V1.1 / E.1 / Phase F module imports `v2_postfail`;
- runtime imports: importing the environment, encoder, mask, policies, twin and agent runtime in a fresh interpreter
  loads no `v2_postfail` module;
- the narrowed E.1 scan still detects a V2 action name in any legacy module, and it excludes exactly one directory.

**Stage 1B amendment tests** (`tests/integration/test_v2_amendment.py`; synthetic git repositories and synthetic
simulation functions only):

54. Seed sets are registered, disjoint and outside the protected ranges.
55. The calibration mapping is 10 NORMAL days with cells h0 ×3, h1 ×3, h2 ×2, h4 ×2, equal to the NORMAL evaluation
    cells.
56. The evaluation design is unchanged: 80 days, 8 × 10, cells per family 3/3/2/2.
57. Seed roles are enforced at runtime: an evaluation day cannot calibrate, and a calibration day cannot give states.
58. `f_ref` appears only in the world-model multiplier: never in B2, the encoder, actions, snapshots or the queue.
59. `f_ref` A1 on synthetic traces: median of the n ≥ 10 windows; excluded counts; fail closed when no window is
    eligible or the median is ≥ 1.
60. Two-pass consistency: exact agreement passes; a count, contact-sequence, missing-snapshot or target divergence
    fails closed; at most 20 eligible means all are taken; sampling is deterministic and without replacement.
61. An artifact-only commit passes the source guard, and so does an ignored file inside a protected path.
62. A modification under each of the five protected paths is rejected, both uncommitted and committed after the
    freeze.
63. A staged-only change (working tree equal to the commit) is rejected, and so is an untracked protected file.
64. A missing artifact and an artifact hash mismatch are rejected.
65. A changed spec hash, a non-existent code commit or an abbreviated code commit is rejected.
66. `calibrate` refuses without authorization, with an authorization for another commit, or for another stage.
67. Full synthetic sequence:
    - `collect` refuses without a calibration freeze, and with an uncommitted one;
    - `branches` refuses with an uncommitted pre-branch freeze, and `analyze` with an uncommitted manifest;
    - the K = 64 list is loaded, not recomputed;
    - tampering with `states.pkl`, `k64_state_ids.json`, `f_ref.json` or a branch file is rejected;
    - the freeze records hold the per-day counts and indices and the family counts.
68. A missing prescribed K = 64 state gives `UNSTABLE` and the gate verdict `UNSTABLE`.
69. No real `dev_authorization.json` exists, and every real stage is refused.

---

## 11a. Freeze sequence and runtime guards (Stage 1B)

**Sequence** (`v2_postfail/pipeline.py`; each step also requires `dev_authorization.json` to name the frozen code
commit, the spec hash and **that stage**):
1. **Protocol freeze:** code commit, spec hash, `protocol_freeze.json`, committed.
2. **`calibrate`:** seeds 4080–4089 only → `dev/f_ref.json`, `dev/calibration_traces.json` and
   `dev/calibration_freeze.json`, which records the code commit, the spec hash, the seeds and mapping, the procedure, the
   value, the eligible and excluded windows, per-day provenance and the SHA-256 of both outputs.
   **The operator commits these records.**
3. **`collect`:** first verifies the calibration freeze (committed and unchanged; same commit and spec; seeds; output
   hashes; `f_ref` value). It then runs seeds 4000–4079 only, with the two-pass check, and writes:
   - `dev/states.pkl`;
   - `dev/k64_state_ids.json`;
   - `dev/pre_branch_freeze.json`, which records the code commit, the spec hash, the hashes of
     `calibration_freeze.json`, `f_ref.json`, `states.pkl` and `k64_state_ids.json`, the state total, per-day eligible
     counts and selected indices, family and family×cell counts, the evaluation seeds, and the K = 64 file reference.

   **The operator commits the pre-branch freeze and the K = 64 list.** `states.pkl` is protected by its hash.
4. **`branches`** (a later, separate authorization): verifies everything above. It loads the frozen states, the K = 64
   list and `f_ref`, runs all sets, and writes the branch files plus `dev/branches_manifest.json` (the pre-branch freeze
   hash and the branch file hashes). **The operator commits the manifest.**
5. **`analyze`:** verifies everything, including the committed manifest and the branch file hashes. It computes H1, H2
   and H3, the K-stability rule and the gate.

**Guards** (`v2_postfail/guards.py`):
- **Source integrity on exactly** `src tests scripts configs docs`:
  - `git diff --exit-code <FROZEN_CODE_COMMIT> -- <paths>` (working tree);
  - `git diff --cached --exit-code <FROZEN_CODE_COMMIT> -- <paths>` (staged);
  - `git ls-files --others --exclude-standard -- <paths>` must be empty (untracked, non-ignored).

  Artifact-only commits pass, and any later change to a protected path, committed or not, is rejected.
- **Commits:** the frozen code commit must be a full 40-character SHA that exists in the repository.
- **Artifacts:** every frozen artifact is checked against its SHA-256 held in a **separate** record, never inside the
  artifact itself. Freeze records must be committed and unchanged since their commit.
- **Refusals:** a missing record or artifact, any mismatch, seed overlap, or an absent or invalid authorization all
  refuse the stage.
- **Large data:** `dev/*.pkl` and `dev/branches/` are git-ignored and protected by their hashes.

---

## 11. Stopping conditions

STOP and report, with no workaround, if any of these happen:
- the leakage gate fails;
- a V1.1 regression fails (tests 25–27);
- a seed collision is found;
- a WAIT, CALLBACK, handoff or aging regression fails;
- the held-out H1 validation tests (46–47) fail, or the continuation-identity test (44) fails;
- the stability rule returns `UNSTABLE` (§8.3);
- `f_ref` cannot be computed by A1 (`FRefError`), a state-collection replay diverges (`ReplayDivergence`), or any §11a
  guard refuses;
- the decision gate is not met. In that case PPO V2 training is not justified.

---

## 12. Compute estimate

Branches now run to the end of the day, about 6.5 hours on average from a POST state, instead of 2 hours. The estimate is:

about 1,600 states × about 3.9 actions × **32** futures × about 0.4 s per end-of-day branch (measured in Stage 1:
0.17–1.15 s on an opened E.1 day) ≈ 8 × 10⁴ core-seconds **per comparison set**.

- The two primary sets total about 1.6 × 10⁵ core-seconds, or about 3.2 h on 14 workers.
- The two AIFirst robustness sets, the mean-reversion and 3.0-minute sensitivities on the primary sets, and the K = 64
  subsample (25 % × 2 sets × 64) bring the total to about 8 × 10⁵ core-seconds, or about 16 h on 14 workers.

---

## 13. Decisions

| ID | Final decision |
|---|---|
| **U1** | dedicated V2 `wait_count` (§3.3); V1.1 mask unchanged |
| **U2** | handoff applied exactly once, at actual human connection (online or **answered** callback) for escalated contacts (§3.5); an explicit V2 change |
| **U3** | primary A_age = **8.387374 min** (overall mixture median of frozen NORMAL base patience, §4.1); sensitivity 3.0 min |
| **U4** | continuation to the end of the day with the targeted-audit convention (§7.1); no 120-minute horizon |
| **C** | the continuation policy is fixed per baseline comparison: INITIAL by the frozen RulePolicy (robustness: AIFirstPolicy), POST_AI_FAILURE by the baseline under evaluation; it is identical across all compared actions (§7.1a) |
| **R1** | primary assumption: constant observed arrival scale, AI condition and unexplained occupancy until minute 780 (a stated modelling assumption with residual bias). Secondary sensitivity: the existing Phase F mean-reversion model, unchanged (AI condition for 60 min, then normal); arrivals and occupancy have no authoritative reversion model and are not reverted (§7.1b) |
| **K** | primary **K = 32**; stability **K = 64** on the same fixed 25 % subsample of each primary comparison; any H1/H2/H3 verdict change means `UNSTABLE` and no PPO V2 (§8.3) |
| **A1** | approved, amended: one `f_ref` under Rule/B1 routing (median of observable 30-minute rates, n ≥ 10, at 15-minute boundaries) from the **calibration days 4080–4089 only**, used for every comparison, computed in the separately authorised `calibrate` stage and frozen before evaluation (§7.0a, §11a) |
| **S** | evaluation 4000–4079 and calibration 4080–4089 are disjoint, registered and enforced at runtime; two-pass state collection; K = 64 list frozen at collection; linked calibration and pre-branch freezes (§7, §11a) |
| **R2** | H1 uses held-out selection: one alternative is selected per fold on the selection fold only, then tested with `clearly_positive` on the held-out fold; folds are swapped and averaged (§8.2a). H2 and H3 are unchanged |
| **U5** | aging guarantee as a hard check; other fairness metrics descriptive |
| **U6** | no HUMAN_HIGH cap |
| **U7** | false AI resolutions and their recontacts are out of scope (§1) |

**Remaining limitations** (documented, not blockers):
- **L1, R1 residual bias:** constant conditions until closing can bias end-of-day values. The sensitivity reverts only the
  AI condition (§7.1b).
- **L2, R2 power:** held-out H1 tests use K/2 futures, now 16 at the primary K = 32 (df 15). Power is reduced
  relative to full-K tests. No threshold is adjusted.
- **L3, mechanisms now implemented** (Stage 1) and verified by tests 28–31 and 44–45: V2 decision-type tagging, the POST
  AI mask and continuation dispatch.
- **L4, agent-shell scope:** the Phase F agent shell routes V2 INITIAL decisions unchanged (test 31). Routing
  POST_AI_FAILURE decisions *through the agent shell* would need two shell generalisations:
  - `StateBuilder`'s enabled decision types;
  - `MemoryStore`'s action → lifecycle table.

  They are deliberately not made here: Phase F stays closed, and the headroom protocol runs at Twin level.
- **L5, restoration approximations** (§7.0a). Contacts resume from their exact pending points. The remaining,
  unavoidable approximations are:
  - (a) hidden durations and patience are re-drawn conditionally on the observed elapsed times, never copied;
  - (b) the outcome of an AI attempt in progress is drawn with the non-degraded probability, because the attempt started
    before the snapshot;
  - (c) the callback dropout clock is re-drawn, which is exact for a constant hazard;
  - (d) contacts awaiting a false-AI discovery are not restored, since they are unobservable;
  - (e) the forecaster's warm-up uses observable arrival history only.

  All of these are identical across compared branches and covered by tests 49–53b.
- **L6 — State-distribution limitation:** The headroom results apply to `POST_AI_FAILURE` states generated by the live
  B1 policy. Results must not be presented as an exhaustive measure of B2 on its own state distribution. B2's result is
  its continuation value on the states produced by the live B1 policy. No B2-generated state set is added.

---

## 14. Implementation (Stage 1)

`src/callverse_workforce/v2_postfail/` contains:

| File | Contents |
|---|---|
| `twin.py` | `V2Twin`, a subclass of the frozen DigitalTwin, plus `V2Environment` |
| `queue.py` | `AgingHumanPool` |
| `actions.py` | V2 actions, `V2Mask` and `V2_REGISTRY` |
| `encoding.py` | the V2 47-D encoder: the V1.1 43-D encoding of the 28 features, plus decision-type one-hot (2), wait_count/3 and escalated |
| `policies.py` | B1, B2 and `ContinuationPolicy` |
| `snapshot.py` | the observable snapshot |
| `world.py` | end-of-day branches |
| `stats.py` | H1 held-out, H2, H3, classification, MC check and gate |
| `protocol.py` | constants, evaluation and calibration day mappings, calibration trace, two-pass collection, A1 `f_ref`, K = 64 subsample rule, harness |
| `guards.py` | source-integrity (5 protected paths), artifact-hash and committed-record guards |
| `pipeline.py` | `calibrate` / `collect` / `branches` / `analyze` with linked freeze records and authorization checks (§11a) |
| `leakage.py` | the V2 leakage gate |

Also: `scripts/run_v2_headroom.py`, whose execution is guarded by a missing authorization file, and
`tests/integration/test_v2_headroom.py`, which holds tests 1–53b, `tests/integration/test_v2_isolation.py`, and
`tests/integration/test_v2_amendment.py`, which holds tests 54–69.

The package is named `v2_postfail`, not `v2/`. Historical V1.1 and Phase F integrity tests assert that
`src/callverse_workforce/v2` does not exist, as evidence that no V2 code ran in *those* phases. They stay unchanged and
valid.

**Historical-test amendment (approved in the Stage-1 brief, §7; resolved).** The historical E.1 test
`tests/integration/test_phase_e1.py::test_masks_observation_and_actions_unchanged` ended with a string scan of **all** of
`src/` for `HUMAN_HIGH` / `HUMAN_NORMAL`, as evidence that no V2 action existed during E.1. The V2 package necessarily
defines those names, so the scan failed.

**Amendment:**
- the scan now excludes **exactly** the directory `src/callverse_workforce/v2_postfail/`, with no wildcard and no other
  exclusion;
- every runtime assertion is unchanged: the 43-D observation, `Discrete(4)`, the action order, and the masks over 50
  steps.

| | SHA-256 of `tests/integration/test_phase_e1.py` |
|---|---|
| before | `437d1f113e6f176114e0c8558bf6edd6051954f7b5688169dabc728f58676bcc` |
| after | `4367dec0ff1c86ae959968c30d669f48acbcc28e89496f60823313647cdfa0e2` |

**Why the historical guarantee is not weakened:**
- every legacy module (V1.1, E, E.1, Phase F) is still scanned, so a V2 action name added to any of them, including
  `domain/enums.py` and `routing/mask.py`, still fails the test;
- the excluded directory is new code that no legacy module imports. This is verified statically and at runtime by
  `tests/integration/test_v2_isolation.py`;
- the behavioural assertions of the original test are untouched.

No frozen V1.1, E or E.1 runtime code or artifact was modified.

**Never modified:** the V1.1 Twin paths, `routing/mask.py`, `encoding/observation_encoder.py`, the reward, PPO E.1
checkpoints, the baselines, and every frozen artifact.
