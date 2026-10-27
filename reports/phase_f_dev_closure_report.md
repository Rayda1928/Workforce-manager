# Phase F: DEV closure report

**Labels**

- `PHASE F RUNTIME — IMPLEMENTED AND VALIDATED`
- `PHASE F EMERGENCY ESCALATION — NOT SUPPORTED BY DEV`
- `PHASE F TEST — NOT OPENED`
- `V2 ARCHITECTURAL READINESS — CONFIRMED`

## 1. What was built and validated

Phase F turned the frozen V1.1 PPO routing policy (`e1_s500`, SHA-256 `da078ace…22dec`) into a single
`WorkforceManagerAgent`. It has two loops:
- **a fast loop**, run for every contact: perception → state builder (the frozen 43-D encoder) → PPO → guardrails →
  executor → log / memory;
- **a supervision loop**, run every 15 simulated minutes: KPIs, forecast, observable context → emergency detector. On
  an emergency, a leakage-free Digital-Twin what-if, a recommendation and manager approval by exception follow.

Modules: `src/callverse_workforce/agent/`. Specification: `docs/phase_f_spec.md`. DEV protocol: `docs/phase_f_dev_protocol.md`
(SHA-256 `0908e0ac…73b90`, hashed before any grid result).

| Check | Result |
|---|---|
| Test suite | **340 / 340 passed**, including **41 new Phase F tests** |
| Leakage gate | **passed all 7 checks** (`artifacts/phase_f/leakage_audit.json`) |
| Frozen V1.1 artifacts and Twin / reward / encoder / mask / domain sources | unchanged (hash comparison test) |
| PPO_ALONE (monitor-only) vs supervision disabled | bit-identical on all 160 DEV days |
| Operational PPO | `e1_s500`, selected before any Phase F TEST and unchanged |
| DEV seed audit (3000–3159) | 0 collisions |

The seven leakage checks are:
- the hidden-source swap gives an identical output;
- mutating every hidden field gives an identical output;
- there is zero exact-time overlap with live future arrivals;
- the live RNG is untouched;
- what-if seeds are ≥ 2⁴⁰;
- the planner references no forbidden attributes;
- the planner accepts an `ObservableSnapshot` only.

## 2. DEV findings (e1_s500 only, 160 days)

- The emergency-detector screen (D1) kept 10 of 420 detectors under the NORMAL limit of ≤ 0.5 alerts/day. All 10 require
  `T_ai = 0.60` and debounce 2. Their recall of AI-degradation episodes was 0.39, with an **observed detection delay of
  about 60 minutes** (56–64 min across the shortlist).
- The full agent grid (D2) evaluated **144 configurations**. All of them satisfied both DEV constraints.
- **The best initial AI_DEGRADATION improvement was +1.95 reward/day**, at K = 8.
- **At K = 32 the best candidates dropped to about −0.38 reward/day.** The best K = 32 value among the tied finalists was
  +1.62.
- The frozen selection rule, applied mechanically (tie window 2.0, then fewest NORMAL requests), selected
  `ai0.6_ab0.15_q0.5_db2_D30_G10_K16_share60`. Its initial difference was **about −0.008 reward/day** (one intervention in
  20 AI_DEGRADATION days), and **its K = 32 confirmation produced 0.00**. The sign change met pre-registered instability
  criterion (ii), so the work stopped before freezing. No configuration was frozen and **no Phase F preregistration was
  created**.
- For reference, **RulePolicy exceeded PPO by about 36 reward/day over whole AI_DEGRADATION DEV days** (1422.9 vs 1386.9).

Short, fixed-duration RulePolicy interventions of 30 or 60 minutes, triggered late and rarely, did not recover the
advantage that RulePolicy shows over the *entire* degraded day.

**Supported conclusion:**

> The specific observable-triggered, fixed-duration temporary RulePolicy intervention was not supported by Phase-F DEV.

This conclusion does **not** say that RulePolicy is globally superior. It does not say that emergency supervision is
useless in general. It does not say that the unopened Phase F TEST (3500–3769) would necessarily have failed: it was
never executed, and it remains closed and reserved.

## 3. What stays operational

Closing the experiment withdraws only **the performance claim for temporary prudence**. Temporary RulePolicy prudence is
not a scientifically validated production performance mechanism. It must not be enabled or presented as one.

The following remain available and tested:
- KPI monitoring;
- emergency detection and alerts;
- forecast retrieval;
- observable-context retrieval;
- deterministic explanations, with optional LLM rephrasing;
- decision and event logging;
- memory and tool interfaces;
- the API;
- **technical fallback** to RulePolicy when PPO genuinely cannot execute.

`TECHNICAL_FALLBACK` stays separate from `TEMPORARY_PRUDENCE`, and it is not an emergency-performance improvement.

## 4. Scope limitation carried into V2

> V2's `POST_AI_FAILURE` decision context addresses visible AI failures only. False AI resolutions, which contributed the
> largest PPO loss relative to RulePolicy in the frozen V1.1 reward breakdown, are not addressed by this V2 change.

In the V1.1 final test, the false-AI component of PPO − Rule was −156.4 reward/day, the largest component. An undetected
false resolution is never treated as a visible failure. Any future solution needs its own observable detection mechanism
and its own validation.

## 5. Protected seeds and artifacts

- 2240–2999 (V2 final test) and 3500–3769 (Phase F TEST) were never simulated.
- All V1.1 artifacts are unchanged.
- Phase F DEV artifacts are preserved in `artifacts/phase_f/`, and the DEV report is
  `artifacts/phase_f/reports/phase_f_dev_report.md`.

## 6. V2 architectural readiness

The runtime already supports everything V2 needs to plug in:
- a generic `RoutingPolicy` interface;
- a versioned `ObservationContract`;
- `decision_type`, with `POST_AI_FAILURE` reserved but disabled;
- an `ActionRegistry` with handler dispatch;
- a version-aware mask provider;
- a policy-agnostic supervisor;
- a policy-aware what-if interface.

A mock 3-action / 10-D policy runs through the unchanged agent shell (test 39). V2 itself is specified in
`docs/v2_headroom_spec.md` and is **not implemented**.
