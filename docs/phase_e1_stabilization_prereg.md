# Phase E.1 — PPO training-stabilisation pre-registration

Status: written **before** any Phase E.1 training artifact. Its SHA-256 is stored in
`artifacts/ppo_v1_1_e1/preregistration_hash.json`, and every E.1 stage verifies it.

## Motivation and hypothesis

Phase E showed a valid but unstable PPO policy. Its official verdict, **PPO V1.1 FAILURE —
TRAINING/FORMULATION ISSUE**, is unchanged and permanent. In Phase E:

- PPO − Rule per seed ranged from +14.5 to −57.4, and only 2/5 seeds were individually non-inferior.
- Validation curves showed sharp drops and recoveries.

Phase E.1 tests whether optimisation instability explains a material part of the performance gap. It does
not assume beforehand that training is the only problem: Phases C and D already showed that V1.1 has
limited structural headroom.

**Single hypothesis:** PPO training can be made substantially more stable and competitive *without changing
the routing problem*.

## Frozen problem (identical to Phase E)

The following are unchanged:

- The Twin and the V1.1 Phase D 4-cell mixture (p = 0.25 each).
- The 8 scenario families and the training distribution (NORMAL 0.30, SUMMER 0.10, RAMADAN 0.10,
  OMRA_HOLIDAYS 0.10, HIGH_LOAD 0.125, HUMAN_SHORTAGE 0.125, AI_DEGRADATION 0.06, DEMAND_SHOCK 0.06,
  WORST_DAY 0.03).
- The reward, its coefficients and the fixed /100 scaling.
- The 43-D observation, the 4 actions and the minimal masks.
- The SMDP discount `0.995 ** delta_t`.
- The frozen V1.1 baselines, the Phase E verdict logic and the −2 % margin.

There is no WAIT or saturation penalty, no new mask, no oversampling, no demonstrations or imitation, no
baseline actions and no V2.

## Training changes (the only intervention)

| Item | Phase E | Phase E.1 |
|---|---|---|
| Parallel environments | 1 | **8** (`SubprocVecEnv`; independent day sampler and simulator per worker) |
| `n_steps` per env / rollout size | 2048 / 2048 | 2048 / **16,384** transitions |
| `batch_size` | 64 | **512** (32 mini-batches per epoch) |
| `n_epochs` | 10 | **5** |
| learning rate | 3e-4 constant | **1e-4, linear decay to 0** |
| `target_kl` | none | **0.015** (sb3 stops the epoch loop when KL > 1.5 × target) |
| entropy coefficient | 0.01 constant | **0.01, linear decay to 0** |
| network | pi = vf = [64, 64] | **pi = [64, 64], vf = [128, 128]** |
| `gae_lambda`, `clip_range`, `vf_coef`, `max_grad_norm` | 0.95, 0.2, 0.5, 0.5 | unchanged |
| algorithm | SMDP-MaskablePPO | **SMDP-MaskablePPO** (unchanged; Transition-PPO is NOT adopted post hoc) |
| budget per seed | 1M | **≤ 3,000,000 decisions**: 183 rollouts × 16,384 = 2,998,272 |
| seeds | 100–104 | **5 new seeds: 500–504** |

There is no further hyperparameter search, and no EMA, Polyak averaging, ensembling or checkpoint averaging.

## Checkpoints and selection

- **Frequency:** a checkpoint every 50,000 decisions (the parameters at the first step at or after each
  multiple of 50k), plus the final model. If the compute plan shows 50k is unreasonable, a larger fixed
  interval is written into `compute_plan.json` before training starts.
- **Evaluation:** every checkpoint is evaluated on all **80 validation days (1501–1580)**, reused from
  Phase E, with deterministic masked argmax — the same convention as Phase E.
- **Selection:** the checkpoint with the highest mean raw validation reward. **Tie tolerance: 1.0 reward
  point per day.** Among checkpoints within 1.0 of the maximum, the earliest is chosen.
- **Never used for selection:** training reward, the Phase E development days (1601–1680, closed), or the
  E.1 development days.

## Development evaluation (opened exactly once)

- **Seeds:** new E.1 development days 1681–1760, with 8 families × 10 days. Families come in blocks of 10
  consecutive seeds and the cells rotate through the mixture, the same mapping rule as Phase E.
- **When:** opened only after the training configuration is frozen, all 5 seeds are trained and the
  checkpoints are selected.
- **Final test:** seeds 2000–2999 stay untouched.

## Verdicts (fixed now)

**Primary verdict** (same implementation as Phase E):

- `D_d = mean_s PPO_s(d) − Rule(d)` over the 80 E.1 development days, with a 95 % paired bootstrap CI.
  `margin = −0.02 × Rule mean`.
- **SUCCESS**, `PPO V1.1 E.1 SUCCESS — COMPETITIVE WITH STRONG BASELINES`, iff CI_lower > margin.
- **PARTIAL**, `PPO V1.1 E.1 PARTIAL SUCCESS — VALID BUT BELOW RULE`, iff not SUCCESS and
  mean(PPO − Random) > 0 and mean(PPO − AIFirst) > 0.
- **FAILURE**, `PPO V1.1 E.1 FAILURE — STABILIZATION INSUFFICIENT`, otherwise.

**Secondary stability criterion** (does not change the primary verdict):

- **STABLE** iff at least 4/5 seeds are individually non-inferior (per-seed paired CI_lower > margin) **and**
  the between-seed SD of the per-seed mean PPO − Rule is ≤ 13.5 reward points per day. That is about 50 % of
  the Phase E SD of about 27.
- Otherwise **NOT STABLE**.
- The range max − min, which was 71.9 in Phase E, is reported descriptively only.

## Interpretation (fixed now)

| Primary verdict | Stability | Statement |
|---|---|---|
| SUCCESS | STABLE | "Phase E failed the original pre-registered evaluation. Phase E.1, a separately pre-registered training-only experiment, showed that PPO can become both competitive and stable without changing the routing problem." |
| SUCCESS | NOT STABLE | "PPO became competitive on average, but training reliability remains insufficient because seed sensitivity persists." |
| not SUCCESS | STABLE | "Training stabilization succeeded, but the remaining performance gap is consistent with the limited structural headroom previously identified in Phases C and D." |
| not SUCCESS | NOT STABLE | "The tested optimization improvements were insufficient. Combined with Phase C/D headroom results, this strengthens the motivation for a V2 routing formulation." |

Phase E's result is never rewritten.
