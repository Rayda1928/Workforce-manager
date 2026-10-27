# PHASE F: Workforce Manager Agentic Runtime (Stage 1 specification)

Status: **STAGE 1, SPECIFICATION ONLY.** No runtime code, no DEV, no TEST, and no use of seeds 2240–2999.

Frozen inputs (never modified, reinterpreted or overwritten):
- V1.1 final: `V1.1 FINAL — PPO NON-INFERIOR TO RULEPOLICY`, `TRAINING STABILITY: STABLE`, `CLOSE TO AI-FIRST: YES`.
- E.1: `SUCCESS + STABLE`.
- Phase E: `FAILURE`.
- Targeted audit: `INITIAL ROUTING — AI/HUMAN ONLY; MOVE WAIT/CALLBACK TO V2`.

Phase F does not train anything. PPO stays **offline-trained in the Digital Twin and frozen for runtime use**. The supervision
thresholds are deterministic parameters chosen on DEV. They are not reinforcement learning, and the agent does not learn online.

---

## 0. Scope in one paragraph

A single `WorkforceManagerAgent` wraps the frozen PPO E.1 routing policy in two loops:
- **Fast loop**, once per contact: perceive → build state → PPO → guardrails → execute → log.
- **Supervision loop**, every 15 simulated minutes: KPIs, forecast and memory → emergency detection. Only if an emergency is
  found does it go on to a leakage-free Digital-Twin what-if, an evidence-based recommendation, and manager approval by
  exception. If approved, a temporary RulePolicy prudence period runs for `D` minutes, followed by automatic return to PPO.

Technical PPO failure triggers a separate, automatic fallback. The agent is fully functional without an LLM; an LLM may only
rephrase explanations. There is one agent, not a multi-agent system.

---

## 1. Architecture

```text
                              WorkforceManagerAgent
┌──────────────────────────────────────────────────────────────────────────────┐
│ FAST LOOP (every routing event, decision_type = INITIAL)                       │
│                                                                              │
│  PerceptionAdapter ─► StateBuilder ─► PPODecisionEngine ─► GuardrailManager   │
│   (observable only)   (frozen 43-D     (RoutingPolicy:      (mask validity,   │
│                        encoder, V1_1)    frozen PPO E.1)      mode, fallback)  │
│                                                                    │         │
│                         DecisionLogger + MemoryStore ◄── RoutingExecutor      │
│                                                         (ActionRegistry       │
│                                                          dispatch)            │
├──────────────────────────────────────────────────────────────────────────────┤
│ SUPERVISION LOOP (every 15 simulated minutes, piggy-backed on the event clock) │
│                                                                              │
│  ToolRegistry.get_kpis() ─ forecast() ─ get_recent_context()                   │
│        │                                                                     │
│        ▼                                                                     │
│  EmergencyDetector ──(none)──► log snapshot, KEEP PPO                         │
│        │ operational emergency                                               │
│        ▼                                                                     │
│  ToolRegistry.run_twin_whatif()  (sandboxed, observable-only, new RNG)        │
│        ▼                                                                     │
│  SupervisorController ─► KEEP_PPO | RECOMMEND_TEMPORARY_PRUDENCE_MODE         │
│        ▼                                                                     │
│  ManagerInterface.notify_manager() ─► SimulatedManager (APPROVE / REJECT)     │
│        ▼                                                                     │
│  mode = TEMPORARY_PRUDENCE for D min ─► automatic return to NORMAL_PPO        │
│                                                                              │
│  ExplanationService (structured evidence first; optional LLM text)            │
│  AgentAPI (status / kpis / decisions / emergencies / memory / whatif / route) │
└──────────────────────────────────────────────────────────────────────────────┘
```

### 1.1 Reuse map (nothing duplicated)

| Need | Reused frozen component |
|---|---|
| Observation (28 semantic features) | `twin.digital_twin.DigitalTwin.observe` → `domain.observation.RoutingObservation` |
| 43-D encoding | `encoding.observation_encoder.ObservationEncoder` (single implementation) |
| Masks | `routing.mask.compute_action_mask` (the twin computes the mask; the agent re-validates with the same function) |
| PPO loading and inference | `phase_e.smdp.SMDPMaskablePPO.load` + `phase_e.training.PPORoutingPolicy` (deterministic masked argmax) |
| Prudence / fallback policy | `baselines.policies.RulePolicy` with `artifacts/v1_1/baselines/frozen/frozen_v1_1_policies.json` |
| Scenarios / days | `phase_e.scenarios.day_config`, `DaySpec`, `phase_d.grid.MIXTURE_CELLS` |
| Forecast | `forecasting.forecaster.build_forecaster` (leakage-safe `ObservedCorrectionForecaster`) |
| Day metrics | `baselines.metrics.policy_day_metrics` |
| Statistics | `phase_e.evaluation.paired_bootstrap` (day-level, B = 10,000) |
| Seed audit | `final_test.v1_1.consumed_seed_sources` + the V1.1 final range + the V2 reserve |

### 1.2 Live runtime substrate (simulation)

The agent drives the frozen `twin.environment.RoutingEnvironment` exactly as `twin.runner.run_simulation` does:
`reset(seed)` → `DecisionPoint` → `agent.route(...)` → `env.step(action)`.

The agent never holds a reference to the `DigitalTwin`. It sees only what the `PerceptionAdapter` forwards:
- the `DecisionPoint` (observation, mask, timestamp);
- whitelisted observable events (§4).

Consequence: with the supervision loop disabled, `PPO_WITH_EMERGENCY_ESCALATION` reproduces `PPO_ALONE` **bit-for-bit**. This
is a mandatory test (§12, F-04).

---

## 2. Modules, responsibilities and interfaces

All new modules live in `src/callverse_workforce/agent/`. Signatures below are binding for Stage 2; private helpers are free.

| File | Class / function | Responsibility |
|---|---|---|
| `workforce_manager.py` | `WorkforceManagerAgent` | Owns the state machine, both loops, wiring, startup metadata log |
| `perception.py` | `PerceptionAdapter`, `SimulationPerception`, `ObservableEvent` | Converts a runtime event into an observable-only `Percept` |
| `state_builder.py` | `StateBuilder`, `ObservationContract` | Builds the encoded state via the frozen encoder; exposes schema metadata |
| `memory.py` | `MemoryStore` | Bounded ring buffers + append-only audit log (§6) |
| `tools.py` | `ToolRegistry`, `ToolCall` | Real tools; every call logged with inputs/outputs hash (§7) |
| `routing_policy.py` | `RoutingPolicyAdapter` (Protocol), `PolicyMetadata`, `PPOPolicy`, `RulePolicyAdapter` | Generic policy interface (V2-ready) |
| `ppo_engine.py` | `PPODecisionEngine` | Calls the active `RoutingPolicyAdapter`; catches technical failures |
| `emergency.py` | `EmergencyDetector`, `EmergencyThresholds`, `Emergency` | Pure function of KPIs + memory; debounce/cooldown |
| `whatif.py` | `HypotheticalWorldBuilder`, `run_twin_whatif`, `WhatIfResult` | Observable-only sandboxed planning (§8) |
| `supervisor.py` | `SupervisorController`, `Recommendation` | KEEP_PPO vs RECOMMEND_TEMPORARY_PRUDENCE_MODE |
| `guardrails.py` | `GuardrailManager` | Validates action vs mask, mode/policy consistency, fallback trigger |
| `executor.py` | `RoutingExecutor` | Dispatches through `ActionRegistry` handlers |
| `actions.py` | `ActionRegistry`, `ActionSpec` | Central action metadata (V1.1 mapping reproduced exactly) |
| `logger.py` | `DecisionLogger` | Structured JSONL decision/transition/supervision logs |
| `explanation.py` | `ExplanationService`, `TemplateExplainer`, `LLMExplainer` (optional) | Structured evidence → text; never control logic |
| `manager.py` | `ManagerInterface`, `SimulatedManager`, `ManagerDecision` | Approval by exception |
| `api.py` | `AgentAPI` | Dashboard-ready endpoints (§10) |
| `evaluation.py` | `run_agent_day`, `alert_ground_truth`, statistics | DEV/TEST harness (not used at runtime) |

### 2.1 Core data types (frozen dataclasses)

```python
class DecisionType(str, Enum): INITIAL = "INITIAL"          # POST_AI_FAILURE reserved for V2 (not enabled)

@dataclass(frozen=True)
class Percept:                       # what the agent may know at a routing event
    decision_id: str; contact_id: str; timestamp: float
    decision_type: DecisionType      # always INITIAL in Phase F
    observation: RoutingObservation  # the 28 frozen semantic features
    action_mask: ActionMask          # frozen V1.1 mask

@dataclass(frozen=True)
class ObservableEvent:               # whitelisted outcome feed (§4)
    timestamp: float; event_type: str; contact_id: str; data: Mapping[str, Any]

@dataclass(frozen=True)
class EncodedState:
    vector: np.ndarray               # dtype float32; length = contract.dim (43 for V1_1)
    contract: ObservationContract    # policy_version="V1_1", observation_schema="V1_1_43D", decision_type=INITIAL

@dataclass(frozen=True)
class RoutingOutcome:
    decision_id: str; action: RoutingAction; policy_used: str   # "PPO" | "RULE_PRUDENCE" | "RULE_TECH_FALLBACK"
    mode: AgentMode; guardrail: str | None; latency_ms: float
```

### 2.2 Generic routing-policy interface (§46a, §46g)

```python
class RoutingPolicyAdapter(Protocol):
    def load(self) -> None: ...
    def reset(self) -> None: ...
    def predict(self, state: EncodedState, observation: RoutingObservation, mask: ActionMask) -> RoutingAction: ...
    def get_policy_metadata(self) -> PolicyMetadata: ...

@dataclass(frozen=True)
class PolicyMetadata:
    name: str; policy_version: str; model_sha256: str | None; observation_schema: str
    supported_decision_types: tuple[DecisionType, ...]; action_registry_version: str; mask_version: str
```

- `PPOPolicy(path)` wraps `PPORoutingPolicy`. Its `predict` uses `state.vector` (encoded once by `StateBuilder`) so the
  encoder runs exactly once per decision.
- `RulePolicyAdapter(params)` wraps the frozen `RulePolicy` and uses `observation`.
- The agent, supervisor, memory and perception never import `phase_e.smdp` or `PPORoutingPolicy`. Only `routing_policy.py`
  does.

### 2.3 ActionRegistry (§46d–46f)

```python
@dataclass(frozen=True)
class ActionSpec:
    action_id: str; ppo_index: int; valid_decision_types: tuple[DecisionType, ...]; handler: str; log_name: str

ACTION_REGISTRY_V1_1 = ActionRegistry(version="V1_1", specs=(
    ActionSpec("AI", 0, (INITIAL,), "submit_ai", "AI"),
    ActionSpec("HUMAN", 1, (INITIAL,), "submit_human", "HUMAN"),
    ActionSpec("WAIT", 2, (INITIAL,), "submit_wait", "WAIT"),
    ActionSpec("CALLBACK", 3, (INITIAL,), "submit_callback", "CALLBACK")))
```

- `ppo_index` is asserted equal to `domain.enums.ACTION_ORDER` and to the frozen environment action space at load time.
- `RoutingExecutor.execute(outcome)` looks up `registry[action].handler` and calls the substrate-specific handler. In
  simulation every handler delegates to `RoutingEnvironment.step(action)`.
- There is no `if AI … elif HUMAN …` anywhere outside `actions.py`. A static test enforces this.

### 2.4 Mask provider (§46e)

`ToolRegistry.get_action_mask(policy_version, decision_type, observable_state)` dispatches to a version-keyed provider. For
`V1_1/INITIAL` that provider is exactly `routing.mask.compute_action_mask`, with the frozen config and the observable
`ServiceAvailability`.

In the fast loop the twin-provided mask is used, and the guardrail asserts it is **identical** to the recomputed one. A
mismatch triggers a guardrail violation and is logged; the action is then taken from the twin mask.

---

## 3. Fast routing loop

```text
route(percept):
  1. state = StateBuilder.build(percept)                        # frozen encoder, contract V1_1_43D
  2. policy = active_policy(mode)                               # NORMAL_PPO→PPO; TEMPORARY_PRUDENCE→Rule;
                                                                #   TECHNICAL_FALLBACK→Rule; ANALYSIS/WAITING→PPO
  3. try: action = PPODecisionEngine.decide(policy, state, percept)
     except TechnicalFailure: enter TECHNICAL_FALLBACK; action = Rule.predict(...)
  4. action = GuardrailManager.validate(action, percept.action_mask, mode)
       invalid PPO output (masked / not in registry / NaN) ⇒ TechnicalFailure path (step 3)
  5. RoutingExecutor.execute(action)                            # ActionRegistry dispatch
  6. DecisionLogger.log_decision(...); MemoryStore.add_decision(...)
  7. if percept.timestamp ≥ next_supervision_time: run supervision cycle (§5)
```

- In `NORMAL_PPO` there is no LLM, no manager, no RulePolicy evaluation and no what-if. A static/AST test checks that
  `route()` reaches none of `ExplanationService`, `ManagerInterface`, `run_twin_whatif`, or `RulePolicy` when the mode is
  `NORMAL_PPO`, using a call-tracing test double.
- In `EMERGENCY_ANALYSIS` and `WAITING_MANAGER_APPROVAL`, **PPO keeps routing**.
- Simulated-time semantics: supervision and analysis take zero simulated time. The manager's approval delay is simulated time
  (§9.2).

---

## 4. Perception (observable only)

`SimulationPerception` forwards:
- **Per routing event:** the frozen `RoutingObservation`, which contains exactly the 28 features listed in the Phase F prompt
  §6. `hour_sin` and `hour_cos` are derived by the encoder from `clock_hour`. The percept also carries the frozen
  `ActionMask`, the timestamp and `decision_type = INITIAL`.
- **Observable outcome events.** Whitelist: `ARRIVAL` (timestamp and contact id only), `ROUTING_DECISION`,
  `HUMAN_QUEUE_ENTERED`, `HUMAN_SERVICE_STARTED`, `HUMAN_SERVICE_COMPLETED`, `AI_ATTEMPT_STARTED`, `AI_VISIBLE_FAILURE`,
  `AI_ESCALATION`, `AI_RESOLVED` (as seen by the centre), `FALSE_AI_DISCOVERED` (only when it is discovered),
  `CALLBACK_*`, `ABANDONMENT`, `DEADLINE_MISSED`, `CONTACT_RESOLVED`.
- **Never forwarded:**
  - `truth` payloads (the `ARRIVAL.truth` dict is stripped);
  - `AI_FALSE_RESOLUTION` at its simulator time;
  - `REWARD` events;
  - `degradation_window`, `shortage_window`, `shock_window`;
  - `config.events` and `config.scenario.name`/`purpose`;
  - the family label, the mixture cell and the day seed.

An AST test asserts that `agent/` never reads `.truth`, `degradation_window`, `shortage_window`, `shock_window`,
`config.events`, `scenario.name` or `family`. A runtime test feeds a twin whose events contain truth payloads and checks that
no `Percept`/`ObservableEvent` carries them.

### 4.1 StateBuilder

`StateBuilder.build(percept)` calls `ObservationEncoder().encode(percept.observation)`, the same object used by the research
env (`phase_e.env`). It returns an `EncodedState` with its `ObservationContract`.

Test F-01: over every decision of three E.1 dev days, the agent's vector is `np.array_equal` to the research env vector, with
dtype float32 and dimension 43. The rest of the agent reads `contract.dim`; it never hard-codes 43.

---

## 5. Supervision loop

### 5.1 Cadence

The supervision cadence is `S = 15` simulated minutes. It runs at the first routing event with
`timestamp ≥ last_supervision + 15`. The simulation is event-driven, so a 15-minute gap without decisions delays supervision
to the next event. This is logged as `cadence_lag`.

### 5.2 KPIs: `get_kpis()`, from observable data only

| KPI | Definition (rolling window W_kpi = 30 min unless stated) |
|---|---|
| `ai_failure_rate_30` | (AI_VISIBLE_FAILURE + FALSE_AI_DISCOVERED) / AI attempts completed, from agent memory |
| `recent_ai_failure_rate` | the frozen observation feature (60-min twin indicator); reported as well |
| `abandonment_rate_30` | ABANDONMENT / arrivals |
| `human_queue_growth` | OLS slope of `human_queue_size` snapshots over the last 30 min (contacts / 15 min) |
| `human_utilization`, `humans_available`, `human_queue_size`, `oldest_human_wait`, `callbacks_pending`, `ai_load` | latest observation |
| `arrival_rate`, `forecast_30min` | latest observation / `forecast()` |
| `service_level`, `recent_abandonment_rate` | latest observation |
| `ppo_health` | inference error count, mean latency, last exception |

### 5.3 EmergencyDetector

The detector is a pure function `detect(kpis, memory, thresholds, now) -> Emergency | None`.

**Triggers**, in priority order (the first match is reported; all matches are logged):
- `AI_FAILURE_RATE` if `ai_failure_rate_30 > T_ai` and at least `n_min_ai` completed AI attempts are in the window.
- `ABANDONMENT` if `abandonment_rate_30 > T_ab` and at least `n_min_arr` arrivals are in the window.
- `QUEUE_GROWTH` if `human_queue_growth > T_q` and `human_queue_size ≥ q_min`.

PPO technical failure is **not** an operational emergency. It is handled by §9.4.

**Debounce:** a trigger must hold on `k_debounce` consecutive supervision cycles; the candidate values are 1 and 2.

**Cooldown:** after a recommendation is resolved (rejected, prudence ended, or KEEP_PPO after analysis), no new analysis
runs for `cooldown` minutes.

**Never used:** hidden scenario label, hidden windows, mixture cell, day seed, true future, or the reward signal.

If there is no emergency, the cycle logs a `SupervisionSnapshot`, keeps PPO, and makes **no Twin call** (test F-08).

### 5.4 Operational emergency flow

```text
Emergency → mode EMERGENCY_ANALYSIS → get_kpis(), forecast(), get_recent_context()
         → run_twin_whatif(snapshot, candidate=RulePolicy, plan=Prudence(D), horizon=120, seed=whatif_seed)
         → SupervisorController.recommend(emergency, whatif)
             KEEP_PPO                               → mode NORMAL_PPO (cooldown starts)
             RECOMMEND_TEMPORARY_PRUDENCE_MODE      → notify_manager() → mode WAITING_MANAGER_APPROVAL
```

`RECOMMEND_TEMPORARY_PRUDENCE_MODE` requires **all** of the following:
1. a valid emergency;
2. a valid `WhatIfResult` (`status == OK`, K futures completed);
3. `estimated_gain > G_min`;
4. the confidence rule passes. Candidates:
   - (a) the lower paired-t bound at 80 % of the mean branch difference over the K futures is > 0;
   - (b) the share of futures with a positive difference is ≥ `p_min`.

   DEV picks one of them, and it is frozen in the preregistration.

---

## 6. MemoryStore

There are two layers.

**Working memory.** Bounded deques, used for context and KPIs, with a maximum age of 120 min and maximum sizes:

| buffer | max size |
|---|---|
| decisions | 5,000 |
| outcomes | 5,000 |
| ai_failures | 2,000 |
| abandonments | 2,000 |
| queue_snapshots | 1,000 |
| kpi_snapshots | 500 |

**Audit log.** Append-only JSONL, never truncated during a run. Records:

| record | key fields |
|---|---|
| `AgentStarted` | timestamp, policy metadata (all §46g fields), registry version, mask version, encoder schema, config hashes |
| `DecisionRecord` | decision_id, contact_id, t, decision_type, mode, policy_used, action, mask, guardrail, latency |
| `OutcomeRecord` | t, contact_id, observable event type |
| `SupervisionSnapshot` | t, mode, active policy, KPI snapshot, forecast, trigger evaluation, `cadence_lag` |
| `EmergencyRecord` | emergency_id, t, trigger, observed value, threshold, debounce count |
| `WhatIfRecord` | whatif_id, t, snapshot hash, seeds, K, horizon, D, per-branch summaries, per-future totals, estimated_gain, uncertainty |
| `RecommendationRecord` | id, emergency_id, whatif_id, recommendation, criteria evaluated |
| `ManagerRequest` / `ManagerResponse` | request_id, sent_t, response_t, decision, manager profile |
| `ModeTransition` | t, from, to, reason, active_policy_before, active_policy_after |
| `PrudencePeriod` | start, scheduled_end, actual_end, contacts routed |
| `TechnicalFallbackEvent` | t_start, t_end, exception class/message, contacts routed |
| `ExplanationRecord` | id, structured evidence, rendered text, renderer (`template` / `llm`) |

**Memory never alters the PPO input.** `StateBuilder` takes only the `Percept`. Test F-27b: a run with memory pre-filled with
random junk produces identical PPO actions.

Reproducibility: every record carries the run id, day seed and code hash. Replaying a day with the same config yields a
byte-identical audit log, apart from wall-clock latency fields, which are excluded from the hash.

---

## 7. ToolRegistry: real tools that change control flow

| Tool | Signature | Used by |
|---|---|---|
| `get_kpis()` | `() -> KPISnapshot` | every supervision cycle; detector input |
| `forecast()` | `() -> ForecastSummary` (`forecast_30min`, the arrival rate and the expected arrivals over the 120-min horizon, from the frozen reference profile × the observed correction) | detector context; what-if arrival intensity |
| `get_recent_context(window_min=30)` | `-> RecentContext` (action shares, AI failures, abandonments, queue trajectory, last mode changes) | what-if snapshot; explanation |
| `run_twin_whatif(snapshot, candidate_policy, intervention_plan, horizon_min, whatif_seed)` | `-> WhatIfResult` | only on an operational emergency |
| `get_action_mask(policy_version, decision_type, observable_state)` | `-> ActionMask` | guardrail re-validation |
| `get_agent_status()` | `-> AgentStatus` (mode, loaded policy metadata, PPO health, current emergency, last supervision t, prudence status/remaining, fallback status) | API, explanation, tests |

Every call writes a `ToolCall` record: tool name, t, input hash, output hash, duration. Tests assert that tool outputs are
consumed, for example: the detector decision changes when `get_kpis` returns different values; prudence is scheduled from
`WhatIfResult`; and `forecast` sets the what-if arrival intensity.

---

## 8. `run_twin_whatif`: leakage-free Digital-Twin planning

### 8.1 What is compared (exactly the proposed intervention)

Each what-if uses K hypothetical futures and a planning horizon of **H = 120 simulated min**.
- **Branch A:** the current routing policy (PPO) for the full H.
- **Branch B:** RulePolicy for `D_eff` minutes, then PPO for the rest of H. Here
  `D_eff = D` and the switch point is `now + approval_delay`, because prudence can only start after approval. Before that,
  PPO routes, as in the live system. The interval before the switch is therefore **identical** in A and B and simply cancels.

There is no "Rule for the full 2 h" branch. The policy switch is implemented by `TimedPlanPolicy(segments=[(t0, t1, policy),
…])`, which reads the hypothetical twin clock through the observation's `clock_hour`.

`estimated_gain = mean_k [J_B(k) − J_A(k)]`, where J is the raw reward accrued in `[now, now+H]` plus a terminal
correction (§8.5).

### 8.2 Why the existing headroom branching cannot be reused as-is

`headroom.branch` replays the **live day's true history**, then swaps in a new future. The contacts already in the system
would keep their true hidden attributes: patience, `ai_correct_prob`, deadlines, and the hidden degradation window. Using
that inside an agent would leak hidden truth. Phase F therefore builds a **fresh hypothetical twin from an observable
snapshot only**.

### 8.3 `HypotheticalWorldBuilder` (observable snapshot → hypothetical twin)

**Input.** The builder's only input type is `ObservableSnapshot`, a frozen dataclass built by the agent from tools and
memory. It contains:
- the current clock;
- the last observation (centre state);
- the observed attributes of contacts currently in the human queue, in AI service, waiting, or callback-pending, with
  elapsed times. These are intake predictions only: `request_type`, `urgency_pred`, `sensitivity_pred`, `channel`,
  `language`, `request_value`, `predicted deadline`, `ai_resolution_score`, `callback_allowed`, `human_requested`;
- the number of busy human slots and the elapsed service times (observable);
- `forecast()` and recent KPIs.

It contains no twin reference. An AST test enforces that `whatif.py` never imports or receives `DigitalTwin`/
`RoutingEnvironment` instances of the live day.

**Hypothetical config.** The hypothetical twin is built with the **unchanged** V1.1 Twin code. Only its inputs are chosen:
- **Base:** `configs/normal_day.yaml`, the non-scenario baseline. The hidden family overrides are never read.
- **Mixture cell:** for each future k, a cell is drawn from the **public prior** `MIXTURE_PROBABILITIES` (0.25 each) with
  the what-if RNG. The true cell is hidden.
- **Arrival intensity:** the reference profile scaled by the observable ratio `forecast_30min / profile_expected_30min`,
  clipped to [0.5, 3]. Arrivals are generated by the frozen `ContactGenerator` with the hypothetical seed and kept only in
  `(now, now+H]`.
- **AI condition:** an observable degradation estimate
  `m̂ = clip((1 − f_obs) / (1 − f_ref), m_lo, 1)`, where:
  - `f_obs = ai_failure_rate_30`;
  - `f_ref` is the median `ai_failure_rate_30` on DEV NORMAL days, computed under PPO_ALONE;
  - `m_lo = 0.3`.

  If `m̂ < 1`, the hypothetical config enables the frozen `events.ai_degradation` mechanism with `correct_multiplier = m̂`,
  `service_time_multiplier = 1.0`, and a window covering `[now, now+H]`. Since `start_min = start_max = now`, the frozen
  window draw is deterministic. This is a world-model assumption: "the currently observed AI condition persists over H". It
  is documented as such. The true multiplier, duration and service slowdown remain unknown.
- **Staffing:** `n_advisors` stays at the configured headcount. The currently occupied slots, whether serving or absent, are
  indistinguishable to the agent. They are modelled as **holds** with residual durations drawn from the frozen human
  service-time distribution, conditioned on the observed elapsed time. The holds are not contacts, so they add no busy cost,
  and they are identical in both branches.
- **Contacts already in the system:** each becomes a synthetic `GroundTruthContact` arriving at `now`, with its observed
  attributes as truth proxies. Its hidden attributes are drawn from the frozen generator's conditional distributions given
  the observed attributes, using the what-if RNG:
  - patience is conditioned on survival beyond the elapsed waiting time;
  - `ai_correct_prob` comes from the score model;
  - service times are drawn fresh.

  Their state is restored by `PreRoutedPolicy`, which forces `HUMAN` for queued contacts, `AI` for AI-in-service contacts
  (with residual AI time), `WAIT` / `CALLBACK` for those modes, and then defers to the branch policy for every new decision.
  The current pending contact is routed by the branch policy.
- **Observation indicators** (60-min windows): pre-seeded through the twin's public `indicators` API with synthetic history
  that reproduces the observed rates, so the branch policies see a warm state.

None of this touches `twin/*.py`. Twin source hashes are re-verified after every DEV/TEST run (test F-36).

### 8.4 New RNG and pairing

- `whatif_seed = 2**40 + crc32(f"{run_id}|{day_seed}|{supervision_index}") * 64 + k`.
- This space (≥ 2⁴⁰) is disjoint from every day-seed space used so far: all day seeds are < 2³¹. It cannot collide with
  any registered, training, final-test or V2 seed. The audit checks this explicitly.
- Branches A and B of future k use the **same** `whatif_seed`, hence the same hypothetical arrivals, synthetic contacts,
  holds and per-contact event streams (frozen keyed RNG). Pairing means "same **new** hypothetical future", never "the real
  future".
- The live twin's RNG is never touched. Test F-12 checks that a live day with a what-if executed mid-day and then KEEP_PPO is
  bit-identical to PPO_ALONE.

### 8.5 Output: `WhatIfResult`

Per branch, mean ± SD over K: reward (raw), resolution rate, abandonment, human utilization, mean/p90 wait, false-AI
penalty, expected human queue at H.

Also: `estimated_gain`, the per-future differences, paired SD, the 80 % paired-t lower bound, the share of positive futures,
`status`, `K`, `H`, `D`, seeds, snapshot hash and wall time.

Terminal correction: contacts still open at `now+H` incur the frozen unfinished-at-horizon cost in both branches. Because
the branches share a future, this is a paired, consistent approximation. It is documented as a planning-horizon
approximation.

### 8.6 Leakage invariance test (gate for TEST)

1. Run two live days with different **hidden** sources: NORMAL `h0_m1_p0` and AI_DEGRADATION `h4_m0.4_p0.05`, using a
   DEV seed.
2. Build `ObservableSnapshot` S_A from day A at some t. Overwrite day B's snapshot context so its observable content equals
   S_A: the same observation, in-system observed attributes and KPIs.
3. `run_twin_whatif(S_A, …, seed)` must equal `run_twin_whatif(S_B≡S_A observably, …, seed)` exactly, as a dict equality of
   all outputs.
4. In addition:
   - (i) a type/AST test checks that the builder signature accepts only `ObservableSnapshot`;
   - (ii) a mutation test changes every hidden field (truth patience, `ai_correct_prob`, degradation window, cell, family,
     future arrival list) of the live twin between two calls; the what-if output must be unchanged;
   - (iii) a test checks that the live future arrival times never appear among hypothetical arrivals more often than chance.
     It compares the multiset intersection to its expectation under independence.

Any failure prints `LEAKAGE TEST FAILED`, and Stage 3 refuses to start. A flag in `artifacts/phase_f/leakage_audit.json` is
checked by the TEST runner.

---

## 9. Agent state machine, manager and fallback

### 9.1 States and transitions (all logged as `ModeTransition`)

```text
NORMAL_PPO ──operational emergency──► EMERGENCY_ANALYSIS
EMERGENCY_ANALYSIS ──KEEP_PPO / invalid what-if──► NORMAL_PPO            (cooldown)
EMERGENCY_ANALYSIS ──RECOMMEND──► WAITING_MANAGER_APPROVAL               (PPO keeps routing)
WAITING_MANAGER_APPROVAL ──REJECT──► NORMAL_PPO                           (cooldown)
WAITING_MANAGER_APPROVAL ──APPROVE──► TEMPORARY_PRUDENCE (RulePolicy, D minutes, fixed end)
TEMPORARY_PRUDENCE ──t ≥ end──► NORMAL_PPO                                (no extension; cooldown)
{NORMAL_PPO, EMERGENCY_ANALYSIS, WAITING_MANAGER_APPROVAL} ──PPO technical failure──► TECHNICAL_FALLBACK
TECHNICAL_FALLBACK ──PPO health check passes──► NORMAL_PPO
TEMPORARY_PRUDENCE + PPO failure: stays Rule; marks ppo_unhealthy; at prudence end → TECHNICAL_FALLBACK if still unhealthy
```

Illegal transitions raise `IllegalTransition`. A transition-table test enumerates the full table.

### 9.2 Manager

- `ManagerInterface.notify_manager(request: ManagerRequest) -> request_id` sends the request.
- `poll(now) -> ManagerDecision | None` returns the response; it is checked at every routing event.
- The manager decides **only** the policy-level intervention, never individual contacts.

`SimulatedManager` (deterministic, honest proxy; it does not model human psychology):
- **Primary:** responds after `approval_delay` simulated minutes, with `APPROVE iff estimated_gain > G_min AND confidence
  passes`, otherwise `REJECT`. With this rule the primary manager approves every valid recommendation. That is by design: it
  is an evidence-following manager proxy, and the report says so.
- **Secondary (pre-registered sensitivity):**
  - `SLOW`: `approval_delay = 30`;
  - `CONSERVATIVE`: approves iff `estimated_gain > 2·G_min`.

### 9.3 Temporary prudence

When approved, `active_policy = RulePolicy` (the frozen V1.1 parameters) from `t_approve` to `t_approve + D`. Return to PPO
is automatic, with no extension. A new prudence period requires a new emergency, a new what-if, a new recommendation and a
new approval.

The what-if's Branch B assumes the same switch time, so the plan simulated is the plan executed.

### 9.4 Technical fallback

- **Triggers:** model not loaded or failed to load, inference exception, invalid output (masked action, index outside the
  registry, NaN logits), encoder exception, or an inference-service timeout.
- **Action:** immediate `TECHNICAL_FALLBACK` to RulePolicy. No manager is involved, because routing cannot stop.
- **Recovery:** a health check runs at each supervision cycle (a probe decision on the last percept). On success the agent
  returns to `NORMAL_PPO`.
- **Logging:** fallback is logged as `TechnicalFallbackEvent`. It is never counted as prudence.
- **Evaluation:** in DEV/TEST the expected count is 0. A separate fault-injection test (DEV seeds only, not part of the
  TEST metrics) exercises it.

---

## 10. ExplanationService and the (optional) LLM

**Structured evidence comes first.** For every recommendation and transition, an `Evidence` dict is produced, as in the
Phase F prompt §24:
- the trigger, observed value and threshold;
- the forecast;
- the Twin results for both branches and the gain;
- the recommendation, manager decision and duration.

**Rendering.** `TemplateExplainer` is the default. It is deterministic and used in all DEV/TEST runs. `LLMExplainer` is
optional; it is disabled in DEV/TEST and enabled only through runtime config. It receives the Evidence JSON and returns text.

Control logic never reads explanation text. A test runs the agent with an explainer returning random text and checks that
the actions, transitions and audit log are identical apart from the text fields. With the LLM unavailable (an import error
or exception), the agent falls back to the template.

An LLM may never route, detect, set thresholds, compute gains, approve, or alter PPO, reward or the Twin.

---

## 11. AgentAPI (internal, dashboard-ready)

The API is a plain Python class with route-style methods returning JSON-serialisable dicts. An optional thin HTTP adapter on
stdlib `http.server` adds **no new dependency**; whether to provide it is open question 6.

| Endpoint | Method | Returns |
|---|---|---|
| `/agent/status` | `status()` | mode, PPO loaded + metadata, current policy, emergency status, last supervision, last KPI snapshot |
| `/agent/kpis` | `kpis()` | latest `KPISnapshot` + recent history |
| `/agent/decisions?limit=` | `decisions(limit)` | recent `DecisionRecord`s |
| `/agent/emergencies` | `emergencies()` | `EmergencyRecord` + linked what-if / recommendation / manager records |
| `/agent/memory?type=&limit=` | `memory(type, limit)` | audit records |
| `/agent/whatif/{id}` | `whatif(id)` | full `WhatIfRecord` |
| `/agent/route` | `route(percept_json)` | `RoutingOutcome` (fast loop) |
| `/agent/manager-response` | `manager_response(request_id, decision)` | resulting transition |

---

## 12. Test plan

The 267 + 32 existing tests are preserved. The new tests live in `tests/integration/test_phase_f_agent.py` and
`tests/integration/test_phase_f_v2_ready.py`. Numbering follows the Phase F prompt §43 (F-01…F-36) and §46k (V-01…V-12).

| # | Test (method) |
|---|---|
| F-01 | encoder reuse: agent vectors `array_equal` research env vectors on 3 E.1 dev days; same class object |
| F-02 | PPO hashes = `artifacts/final_test_v1_1/model_hashes.json` |
| F-03 | no retraining: AST, no `learn`/`train_seed`/`build_model`/optimizer calls under `agent/`; weights hash unchanged after a run |
| F-04 | NORMAL mode uses PPO: escalation disabled ⇒ bit-identical to `PPO_ALONE` (rewards + action sequence) |
| F-05 | no LLM in fast loop (call tracer) |
| F-06 | no manager in normal fast loop (call tracer) |
| F-07 | supervision cadence: cycles at first event ≥ k·15 min; lag logged |
| F-08 | no emergency ⇒ zero `run_twin_whatif` calls |
| F-09 | emergency ⇒ exactly one what-if per analysis |
| F-10 | hidden scenario unavailable: AST + runtime percept scan (§4) |
| F-11 | what-if seeds ≥ 2⁴⁰, distinct per (run, cycle, k) |
| F-12 | live future never copied: live day with mid-day what-if + KEEP_PPO bit-identical to PPO_ALONE; arrival-overlap test |
| F-13 | paired futures: branch A/B of future k share arrivals, synthetic contacts and holds |
| F-14 | leakage invariance (§8.6) |
| F-15 | Branch A = PPO for H (plan inspection + action log) |
| F-16 | Branch B = PPO until approval, Rule for D, then PPO |
| F-17 / F-18 | thresholds and G_min loaded from frozen JSON whose hash equals the preregistration; mutation ⇒ refuse to run |
| F-19 | recommendation requires emergency + valid what-if + gain + confidence (table of synthetic cases) |
| F-20 | simulated manager deterministic (same inputs ⇒ same decision/time) |
| F-21 / F-22 | reject ⇒ PPO continues; approve ⇒ TEMPORARY_PRUDENCE |
| F-23 / F-24 | prudence lasts exactly D; automatic return; no extension |
| F-25 / F-26 | technical fallback automatic (fault injection); logged separately, never counted as prudence |
| F-27 | every routing event / transition / tool call has an audit record; memory cannot change PPO input |
| F-28 | explanation text cannot change logic |
| F-29 | full runtime with LLM import blocked |
| F-30 / F-31 / F-32 | DEV/TEST disjoint; collision ⇒ abort; any seed in 2240–2999 ⇒ `SeedPolicyError` |
| F-33 | PPO_ALONE always reported (report generator fails without it) |
| F-34 | alert metrics on hand-built timelines (precision/recall/delay) |
| F-35 | primary success criterion on synthetic data (all four pass/fail combinations) |
| F-36 | V1.1 artifact trees and twin/reward/encoder/mask source hashes unchanged after DEV and TEST |
| V-01 … V-12 | as Phase F prompt §46k. V-11 loads a mock 3-action policy + mock registry + mock 10-D schema and runs the fast loop and supervision without editing Perception / Memory / Supervisor |

---

## 13. Alert ground truth (evaluation only, never given to the agent)

`TRUE_OPERATIONAL_DEGRADATION` is defined on the **PPO_ALONE** run of each day, so the label does not depend on the agent's
interventions. It is computed with full hindsight from that run's event log, on 30-min windows sliding by 15 min:
- a window is **degraded** if:
  - its realised AI failure rate (visible failures + false resolutions, attributed to the attempt start) ≥ `q_ai`, **or**
  - its abandonment rate ≥ `q_ab`, **or**
  - its human-queue time-average ≥ `q_q`;
- `q_*` are the **95th percentiles** of the same window statistics on DEV **NORMAL** days under PPO_ALONE. They are fixed
  before any threshold search and frozen in the preregistration;
- a **degradation episode** is a maximal run of degraded windows lasting at least 30 min.

Alert metrics:
- **True alert:** an emergency raised inside an episode or ≤ 15 min before its start.
- **False alert:** an emergency raised anywhere else.
- **Precision** = true alerts / all alerts. **Recall** = detected episodes / episodes.
- **Detection delay** = first alert time − episode start, for detected episodes.
- **Missed** = undetected episodes.

The hidden-window overlap (for example with `degradation_window`) is reported **descriptively** for AI_DEGRADATION and
WORST_DAY.

---

## 14. Seeds, DEV, TEST and budget

### 14.1 Collision audit procedure (run before DEV and again before TEST)

Sources, each as a set of integers:
- `final_test.v1_1.consumed_seed_sources(ROOT)`. This covers every registered set, the Phase E audit days, PPO init seeds,
  logged training days, the regenerated sampler streams, and the targeted collection days;
- the V1.1 final test seeds **2000–2239**;
- the V2 reserve **2240–2999**, which is forbidden in its entirety.

Required: 0 overlap with the Phase F DEV ∪ TEST ranges. Also DEV ∩ TEST = ∅, and every what-if seed is ≥ 2⁴⁰.

If a collision is found, the run stops for review. No seed is substituted.

Outputs: `artifacts/phase_f/dev_seed_audit.json` and `test_seed_audit.json`. Registry: add `PHASE_F_DEV_SEEDS` and
`PHASE_F_TEST_SEEDS` to `seeds.py` (additive), and add a `days_for` purpose for each.

### 14.2 Proposed ranges

**The open band 3000–99999 has never been used**: registered sets are < 3000, and training and audit seeds are ≥ 100000.

| Set | Range | Days | Mapping |
|---|---|---|---|
| **Phase F DEV** | **3000–3159** | 160 = 8 families × **20** | seed 3000+i → `FAMILIES[i // 20]`, cell `MIXTURE_CELLS[(i % 20) % 4]` |
| **Phase F TEST** | **3500–3739** | 240 = 8 families × **30** | seed 3500+i → `FAMILIES[i // 30]`, cell `MIXTURE_CELLS[(i % 30) % 4]` |
| what-if futures | ≥ 2⁴⁰ (derived) | — | §8.4 |

There are 340 untouched seeds between DEV and TEST (3160–3499), kept as an unused buffer.

### 14.3 Evaluated conditions

Each condition runs per PPO model; daily value = mean of the 5 frozen E.1 models, exactly as V1.1.

| Condition | Definition |
|---|---|
| **A. PPO_ALONE** | agent with supervision disabled (≡ frozen PPO) |
| **B. PPO_WITH_EMERGENCY_ESCALATION** | full agent, primary SimulatedManager |
| B-slow, B-conservative | sensitivity managers (secondary) |
| **C. RULE_ALONE** | frozen RulePolicy (reference only) |

### 14.4 DEV selection protocol (fixed now, before DEV)

**Stage D1: cheap scan.** No what-if; detection only, on PPO_ALONE logs.
- Grid:
  - `T_ai ∈ {0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60}`;
  - `T_ab ∈ {0.06, 0.08, 0.10, 0.12, 0.15, ∞}`;
  - `T_q ∈ {0.5, 1, 2, 3, ∞}` contacts/15 min;
  - `k_debounce ∈ {1, 2}`.
- Constraint: mean alerts/day on the 4 NORMAL-type families (NORMAL, SUMMER, RAMADAN, OMRA_HOLIDAYS) ≤ **0.5**.
- Rank by recall on AI_DEGRADATION episodes. The top **6** configurations go to stage D2.

**Stage D2: full agent runs.** For the 6 detectors:
- grid `D ∈ {30, 60}` min, `G_min ∈ {0, 5, 10}` raw reward over H, `K ∈ {8, 16}`, confidence rule ∈ {(a), (b) p_min = 0.6};
- `cooldown = 30 min`, primary `approval_delay = 5 min`, both fixed;
- because DEV uses a factorial design, what-if results are cached per (day, cycle, D, K).

**Selection rule.** Among configurations satisfying:
- pooled non-AI_DEGRADATION DEV `B − A` mean ≥ −0.5 % × mean(A);
- normal-family manager requests ≤ 0.5/day;

pick the one maximising the mean AI_DEGRADATION DEV `B − A`. Ties go to fewer manager requests, then larger `G_min`, then
smaller `K`.

If no configuration has a positive AI_DEGRADATION DEV gain, the selected configuration is still frozen and TEST is still
run, if you approve. A negative result is a valid result.

### 14.5 TEST statistics and success criterion (to be frozen in the preregistration)

**Condition 1.** On the 30 AI_DEGRADATION TEST days, the day-paired `B − A` (5-model day means) must have a 95 % percentile
bootstrap CI lower bound **> 0**. Bootstrap: B = 10,000, `phase_e.evaluation.paired_bootstrap`, fixed key.

**Condition 2.** On the 210 pooled TEST days of the other 7 families, the CI lower bound of `B − A` must be
**> −1 % × mean reward(A)** over those days.

**Verdict:** `PHASE F — EMERGENCY ESCALATION SUCCESS` iff both conditions hold; otherwise
`PHASE F — EMERGENCY ESCALATION NOT VALIDATED`.

Everything else is descriptive:
- scenario CIs, alert metrics, the sensitivity managers;
- RULE_ALONE;
- the normal-day interruption metrics (§34). These are also reported against the DEV constraint of 0.5 requests/day.

### 14.6 Computational budget

Measured V1.1 costs: about 2.6 s per agent-day of PPO inference and simulation, on one core. A 2-hour what-if branch takes
about 0.45 s, so K = 16 × 2 branches ≈ 15 s per what-if. With 14 workers:

| Step | Work | Estimate |
|---|---|---|
| DEV PPO_ALONE + Rule (D1 inputs) | 160 days × 6 policies | ≈ 3 min |
| D1 scan | detector replay over logs (no sim) | < 5 min |
| D2 | 6 detectors × ≤ 24 supervision variants, 160 days × 5 models, cached what-ifs (≈ 2–4 per AI-degraded day, ≤ 0.5 per normal day) | ≈ 3–6 h |
| Leakage / unit / integration tests | | ≈ 15 min |
| TEST | 240 days × 5 models × (A + B + B-slow + B-cons) + Rule | ≈ 1.5–2 h |

---

## 15. Files to add / modify

**Add:**
- `src/callverse_workforce/agent/`: the 18 modules listed in §2;
- `scripts/run_phase_f.py`, with stages `audit_dev`, `dev`, `select`, `prereg`, `audit_test`, `test`, `report`. It writes a
  flag before TEST, refuses a rerun, and its output guard writes only under `artifacts/phase_f/`;
- `tests/integration/test_phase_f_agent.py` and `tests/integration/test_phase_f_v2_ready.py`;
- `docs/phase_f_preregistration.md` (Stage 2);
- `reports/phase_f_agentic_runtime_report.md` (Stage 3);
- `artifacts/phase_f/`, with the files and directories listed in the Phase F prompt §44, plus `leakage_audit.json`.

**Modify (additive only):**
- `seeds.py`: add `PHASE_F_DEV_SEEDS` and `PHASE_F_TEST_SEEDS`;
- `phase_e/evaluation.days_for`: add two purposes.

**Never modify:**
- `twin/`, `reward/`, `encoding/`, `routing/`, `domain/`, `phase_e/{env,smdp,training,scenarios}.py`, `phase_d/`,
  `baselines/`;
- every `artifacts/` tree other than `artifacts/phase_f/`.

---

## 16. V2 readiness (design only, no V2 code)

The following are reusable unchanged: the agent shell, perception, memory, tools, supervision, emergency, what-if, manager,
logger, explanation and API.

V2 swaps only:
- the `RoutingPolicyAdapter`;
- the `ObservationContract` / `StateBuilder` schema;
- the mask provider entry;
- the `ActionRegistry` (for example `HUMAN_NORMAL`, `HUMAN_HIGH`);
- the executor handlers;
- `decision_type` handling (`POST_AI_FAILURE`).

`DecisionType.POST_AI_FAILURE` exists only as a reserved enum value. Registering a policy that declares it raises
`NotImplementedError("V2")` (test V-12).

---

## 17. Known risks (stated before any result)

1. **Weak signal.** V1.1 showed that Rule beats PPO by about 49/day on AI_DEGRADATION days, but over the whole day. Prudence
   covers only D-minute windows, so the achievable gain per day may be small relative to day-level noise (SD ≈ 66). With 30
   TEST days, condition 1 may lack power. This is open question 1.
2. **Normal-day pull.** Rule also beats PPO on NORMAL (−34) and RAMADAN (−58). A what-if could therefore show gains on
   ordinary days. Only the emergency triggers, `G_min` and the confidence rule gate this. This is why the DEV constraint caps
   requests on normal days.
3. **World-model approximations** (§8.3): the persistence of the observed AI condition, the prior-sampled cell, occupied
   slots modelled as service holds, and the 2-hour horizon with a terminal unfinished cost. They are stated in the
   preregistration and the report. They are the price of zero leakage.
4. **WORST_DAY negative control.** PPO already beats Rule there (+76.8). Interventions on WORST_DAY are reported
   specifically. They are expected to be rejected by the what-if (gain ≤ G_min).
