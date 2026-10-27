# Phase F: DEV protocol (written and hashed BEFORE any grid result)

This protocol implements Stage 2 of `docs/phase_f_spec.md`. It applies the frozen decisions of the Stage-2 approval
verbatim. TEST (3500–3769) stays closed. Seeds 2240–2999 are never touched.

## 1. Model and days

- **Operational PPO:** `e1_s500` **only**. SHA-256 `da078ace1d6b7a7d13d3b533cc9915a339181e3c83aeb7af01db90a81fc22dec`. The other four
  E.1 seeds play no role in DEV.
- **DEV days:** seeds 3000–3159 (formal collision audit: 0 collisions; `artifacts/phase_f/dev_seed_audit.json`). The
  mapping is `seed 3000+i → FAMILIES[i // 20]`, with cell `MIXTURE_CELLS[(i % 20) % 4]`: 8 families × 20 days.
- **Conditions per DEV day:**
  - **A = PPO_ALONE**, the e1_s500 agent with supervision in monitor-only mode (KPIs logged; detector thresholds all off).
    It must be **bit-identical** to the agent with supervision disabled; this is checked per day by action-sequence hash
    and reward.
  - **C = RULE_ALONE**, the frozen V1.1 RulePolicy, as a reference.
  - **B = PPO_WITH_EMERGENCY_ESCALATION**, for each grid configuration.
- **What-if seeds:** `whatif_seed(day_seed, supervision_cycle, k) ≥ 2**40`, identical across configurations (common random
  numbers). Results are cached per (observable-snapshot hash, plan, seeds).

## 2. References computed from DEV NORMAL A runs before any grid (`artifacts/phase_f/dev/dev_reference.json`)

- **`f_ref`**, the world-model reference AI failure rate: the median of the observable `ai_failure_rate_30` over all A
  supervision snapshots with `n_ai_30 ≥ 10` on the 20 NORMAL DEV days.
- **Alert ground truth** (`TRUE_OPERATIONAL_DEGRADATION`, evaluation only, hindsight from the A run of each day):
  - Windows are 30 minutes, sliding by 15. Each window has three statistics:
    - realised AI failure rate (visible + false resolutions by attempt start; ≥ 10 attempts);
    - abandonments / arrivals (≥ 10 arrivals);
    - mean human-queue size at decisions.
  - `q_ai_fail`, `q_abandon` and `q_queue` are the **95th percentiles** of these statistics on the 20 NORMAL DEV A days.
  - A window is degraded if any statistic is ≥ its q.
  - An episode is a maximal run of overlapping degraded windows.
  - A **true alert** falls inside an episode or ≤ 15 min before its start. Every other alert is **false**.
  - **Recall** = detected episodes / episodes. **Delay** = first alert − episode start (≥ 0).

## 3. Fixed supervision constants (not tuned)

| Constant | Value |
|---|---|
| Cadence | 15 simulated min |
| KPI window | 30 min |
| `n_min_ai` | 10 |
| `n_min_arr` | 10 |
| `q_min` | 2 |
| **Cooldown** | **30 min** |
| What-if horizon | 120 min |
| World model (primary) | **persistence** |
| `m_lo` | 0.3 |
| Primary manager | **approval_delay = 5 min**, approves iff valid emergency ∧ valid what-if ∧ `estimated_gain > G_min` ∧ confidence passes |

## 4. Stage D1: detector screening (no what-if; replay on A KPI traces)

**Grid (420 detectors):**
- `T_ai ∈ {0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60}`;
- `T_ab ∈ {0.06, 0.08, 0.10, 0.12, 0.15, off}`;
- `T_q ∈ {0.5, 1, 2, 3, off}` contacts per 15 min;
- `debounce ∈ {1, 2}`.

**Replay:** the detector runs on the A supervision KPI trace. Every alert is assumed to end in KEEP_PPO, so a 30-min
cooldown follows and there is no intervention.

**Screening constraint:** mean alerts/day on the **NORMAL** DEV days ≤ 0.5, applied to NORMAL only.

**Ranking of the passing detectors:**
1. recall of the alert-ground-truth episodes on AI_DEGRADATION DEV days (descending);
2. NORMAL alerts/day (ascending);
3. mean detection delay on AI_DEGRADATION (ascending);
4. lexicographic detector id.

The **top 6** go to D2, or all of them if fewer than 6 pass. If none passes, the output is
`PHASE F DEV — NO QUALIFYING CONFIGURATION`.

## 5. Stage D2: full agent grid (e1_s500, all 160 DEV days)

For each shortlisted detector, the grid is:
- `D ∈ {30, 60}`;
- `G_min ∈ {0, 5, 10}`;
- `K ∈ {8, 16}`;
- confidence ∈ {`t80`: one-sided 80 % paired-t lower bound of the K differences > 0, `share60`: share of positive
  differences ≥ 0.6}.

That is 24 configurations per detector and at most **144 configurations**. The grid is not expanded after inspection.

## 6. Selection rule (frozen, applied mechanically)

A configuration **qualifies** iff both constraints hold:
- **(DEV-A)** mean manager requests/day on NORMAL DEV days is ≤ 0.5;
- **(DEV-B)** on the pooled 7 non-AI_DEGRADATION families (140 days), `mean(B − A) ≥ −1 % × mean(A)`.

**Objective:** the highest `mean(B − A)` on the 20 AI_DEGRADATION DEV days.

**Tie:** a configuration is tied if it is within **2.0 reward/day** of the best qualifying configuration. Among tied
configurations, choose:
1. the fewest NORMAL requests/day;
2. then the larger `G_min`;
3. then the smaller `D`;
4. then the lexicographically smallest `config_id`.

**No qualifying configuration.** If none qualifies, the output is `PHASE F DEV — NO QUALIFYING CONFIGURATION`. Then:
- the full grid, every failure reason, the best failed AI_DEGRADATION gain, the NORMAL requests/day and the pooled B−A
  are all reported;
- **nothing is frozen and no preregistration is created**;
- STOP.

## 7. K = 32 confirmation (stability check, not tuning)

The selected configuration, and descriptively any tied finalists, are rerun with `K = 32` on all 160 DEV days.

**Material instability** for the selected configuration means any of:
- (i) it fails DEV-A or DEV-B at K = 32;
- (ii) its AI_DEGRADATION `mean(B − A)` at K = 32 has the opposite sign to the selected-K value;
- (iii) its AI_DEGRADATION `mean(B − A)` at K = 32 is < 50 % of the selected-K value, when that value is > 0.

Material instability is documented, and work STOPS before freezing; no other configuration is substituted. Otherwise the
selected configuration is frozen **with its grid-selected K**.

## 8. DEV-only sensitivities of the selected configuration (descriptive; never change the selection)

- **Mean-reversion world model:** the observed AI condition persists for 60 min instead of the full horizon.
- **Slow manager:** approval delay 30 min.
- **Conservative manager:** approves iff `estimated_gain > 2 × G_min`. With `G_min = 0` this is identical to the
  primary manager, and is reported as such.

## 9. Disclosures before the grid

- **Implementation smoke checks used DEV days only, for mechanics:**
  - one full run of DEV day 3080 with an arbitrary configuration (`T_ai = 0.45`, `G_min = 0`, `K = 8`, `share60`);
  - partial runs of DEV days 3000, 3080 and 3083 in the leakage gate and the unit/integration tests.

  No grid configuration was evaluated and no DEV aggregate was inspected.
- **Leakage gate:** `LEAKAGE TEST PASSED` (`artifacts/phase_f/leakage_audit.json`).
