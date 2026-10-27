# V1.1 FINAL TEST — out-of-sample evaluation (seeds 2000–2239, run once)

> Frozen E.1 PPO (5 independent models, deterministic) vs. frozen V1.1 baselines. No retraining, retuning, Twin / reward / mask / observation / scenario change, or V2. Historical verdicts unchanged: Phase E FAILURE, Phase E.1 SUCCESS + STABLE, targeted audit INITIAL ROUTING — AI/HUMAN ONLY.

## A. Integrity

- Pre-registration `docs/final_test_v1_1_prereg.md`, SHA-256 `4ce38c31a97c4aa64651b190553a7fc6f0bd4f704f97d676ec9b0852d8acec3f` (frozen 2026-10-26T00:13:38.480392+00:00); final test opened 2026-10-26T00:14:44.566375+00:00 (flag written before the first simulation).
- Seed collision audit: **0 collisions** in 2000–2239, **0** in 2240–2999. Sources checked: b2_load_check_eval (20), b2_normal_eval (20), b2_validation (10), calibration (10), headroom_extension (10), headroom_primary (10), logged_training_days (24537), phase_d_audit (10), phase_d_extension (10), phase_d_headroom (10), phase_d_validation (10), phase_e_audit_days (10), ppo_dev_eval (80), ppo_e1_dev_eval (80), ppo_init_seeds (15), ppo_validation (80), regenerated_sampler_streams (89998), targeted_initial_headroom_days (74).
- Static scan: all integer literals 2000-2999 in src/tests/scripts are non-seed constants (n_steps, bootstrap B, loop counts) or seeds passed to guards that raise before any simulation.
- Integrity checks: **29/29 passed** before opening (E.1 dev day 1681 reproduced bit-for-bit by all 10 frozen policies; current statistics code regenerates the frozen E.1 verdict exactly).
- Disclosure: a first freeze attempt aborted BEFORE opening (check 25 used a string pattern absent from the pre-registration because of a line break — a check-implementation bug, not a protocol failure). The check pattern was corrected, the freeze re-run, and the failed record kept as `integrity_checks_attempt1_failed.json`. No final-test seed was simulated in between.
- Historical artifact trees unchanged after the run: **True** (Phase E `8717a4d9b75f…`, E.1 `9af17733e9dd…`, targeted `dfb13460a5d2…`).

| PPO model | training seed | step | SHA-256 |
|---|---:|---:|---|
| e1_s500 | 500 | 1,700,000 | `da078ace1d6b7a7d13d3b533cc9915a339181e3c83aeb7af01db90a81fc22dec` |
| e1_s501 | 501 | 350,000 | `3dbde67905b0abc622bfb7fe632ac6905eaafc51d86c62e5713aa78dcafc5905` |
| e1_s502 | 502 | 1,450,000 | `d950f9530a4a1511f8d5a7df0969206fa0de1d23310b504cde509cfe5e2b3f2b` |
| e1_s503 | 503 | 300,000 | `8b0cb9b0d022aa42dff41985f488653749896f499ff41ea2094e866a6eb5a3b9` |
| e1_s504 | 504 | 250,000 | `2d4d4117b0db5131e9ccd35d18c7c5a54a091fdd4a69ade912222945f2d54e95` |

- Evaluation: deterministic masked argmax (PPORoutingPolicy), identical to E.1.
- Environment: twin `81c04812e72c…`, reward `f59fe35b7b5f…`, encoder `2ac83961b31a…`, masks `918f793c0c09…`, environment definition `058a3e37ba11…`, scenario registry `eda9c81bd02b…` (all 36 day-config hashes recomputed and identical to Phase E: True).
- Canonical families (registry wins): AI degradation → `AI_DEGRADATION`; Demand shock → `DEMAND_SHOCK`; Human shortage → `HUMAN_SHORTAGE`; Normal / off-season → `NORMAL`; Omra / holidays → `OMRA_HOLIDAYS`; Ramadan → `RAMADAN`; Summer / high season → `SUMMER`; Worst Day → `WORST_DAY`.
- Mapping: seed 2000+i -> FAMILIES[i // 30], MIXTURE_CELLS[(i % 30) % 4]; 30 days per family; 240 days. No final-test seed was simulated before pre-registration.
- **2240–2999 remain CLOSED** (never simulated, inspected or audited; guarded in code by `assert_v2_reserved_untouched`).

## B. Overall final result (240 days; raw reward; PPO = day-level mean of the 5 models)

| Policy | Reward | Resolution % | Root HIR | Human min | Wait p90 | Abandon % | AI% | HUMAN% | WAIT% | CALLBACK% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| PPO (mean of 5) | 1515.5 | 88.9 | 0.395 | 3604 | 0.81 | 3.28 | 86.8 | 12.4 | 0.0 | 0.9 |
| RulePolicy | 1520.4 | 90.3 | 0.485 | 4257 | 2.00 | 4.39 | 67.5 | 32.5 | 0.0 | 0.0 |
| AIFirstPolicy | 1512.4 | 88.8 | 0.395 | 3589 | 0.90 | 3.45 | 86.8 | 13.2 | 0.0 | 0.0 |
| ThresholdPolicy | 1491.9 | 89.4 | 0.440 | 3933 | 1.86 | 4.63 | 74.2 | 25.8 | 0.0 | 0.0 |
| BestFixedPolicy | 1512.4 | 88.8 | 0.395 | 3589 | 0.90 | 3.45 | 86.8 | 13.2 | 0.0 | 0.0 |
| RandomPolicy | 854.6 | 82.7 | 0.637 | 4929 | 4.19 | 9.18 | 25.3 | 31.5 | 27.8 | 15.4 |

Full KPI set (means over days; raw reward SD across days):

| Policy | reward SD | reward | resolution % | root resol % | root HIR | inst HIR | HUMAN routing % | human min | util | abandon % | deadline % | unfinished % | wait mean | wait p90 | false AI n | false AI % | vis AI fail | cb success | cb failure | cb unfinished | mask freedom |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| PPO | 247.2 | 1515.5 | 88.9 | 93.0 | 0.395 | 0.378 | 12.4 | 3604 | 0.589 | 3.28 | 0.00 | 0.06 | 0.29 | 0.81 | 70.5 | 8.8 | 258.4 | 7.27 | 1.22 | 0.00 | 3.40 |
| RulePolicy | 228.2 | 1520.4 | 90.3 | 93.2 | 0.485 | 0.470 | 32.5 | 4257 | 0.695 | 4.39 | 0.00 | 0.04 | 0.52 | 2.00 | 48.5 | 7.8 | 175.1 | 0.00 | 0.00 | 0.00 | 3.41 |
| AIFirstPolicy | 248.0 | 1512.4 | 88.8 | 92.9 | 0.395 | 0.377 | 13.2 | 3589 | 0.587 | 3.45 | 0.00 | 0.06 | 0.31 | 0.90 | 70.5 | 8.8 | 258.4 | 0.00 | 0.00 | 0.00 | 3.40 |
| ThresholdPolicy | 231.1 | 1491.9 | 89.4 | 92.6 | 0.440 | 0.424 | 25.8 | 3933 | 0.642 | 4.63 | 0.00 | 0.04 | 0.52 | 1.86 | 54.5 | 8.1 | 194.7 | 0.00 | 0.00 | 0.00 | 3.41 |
| BestFixedPolicy | 248.0 | 1512.4 | 88.8 | 92.9 | 0.395 | 0.377 | 13.2 | 3589 | 0.587 | 3.45 | 0.00 | 0.06 | 0.31 | 0.90 | 70.5 | 8.8 | 258.4 | 0.00 | 0.00 | 0.00 | 3.40 |
| RandomPolicy | 323.1 | 854.6 | 82.7 | 84.2 | 0.637 | 0.626 | 31.5 | 4929 | 0.804 | 9.18 | 0.04 | 0.04 | 1.49 | 4.19 | 26.6 | 8.7 | 98.0 | 136.98 | 48.40 | 0.19 | 3.39 |

## C. PPO vs RulePolicy (primary, pre-registered)

- PPO mean reward **1515.52**; Rule mean **1520.42**
- mean paired PPO−Rule **-4.90** (median -10.35; day SD 66.4); relative -0.32%
- 95% paired day-bootstrap CI **[-13.32, +3.46]** over n = 240 days (B = 10,000)
- non-inferiority margin −2% × Rule mean = **-30.41**; CI lower -13.32 > margin
- **V1.1 FINAL — PPO NON-INFERIOR TO RULEPOLICY**

## D. PPO vs AI-first

- PPO−AIFirst +3.13 [+2.13, +4.20]; relative +0.21%  → (A) CI contains 0: **False**
- decision agreement with AI-first (each PPO's own decision states, same mask): e1_s500 98.35%, e1_s501 100.00%, e1_s502 97.04%, e1_s503 100.00%, e1_s504 100.00%; mean **99.08%** → (B) ≥ 95%: **True**
- **CLOSE TO AI-FIRST: YES**

## E. Other baselines (secondary, descriptive)

| comparison | mean [95% CI] | relative |
|---|---:|---:|
| PPO − BestFixedPolicy | +3.13 [+2.12, +4.17] | +0.21% |
| PPO − RandomPolicy | +660.88 [+615.27, +707.45] | +77.33% |
| PPO − ThresholdPolicy | +23.58 [+14.90, +32.58] | +1.58% |

## F. Seed stability (E.1 rule reused exactly)

| Seed | mean PPO reward | PPO−Rule | 95% CI | relative | Individually non-inferior? |
|---|---:|---:|---:|---:|---|
| e1_s500 | 1522.59 | +2.18 | [-6.71, +11.34] | +0.14% | yes |
| e1_s501 | 1512.39 | -8.02 | [-16.17, -0.03] | -0.53% | yes |
| e1_s502 | 1517.82 | -2.60 | [-11.69, +6.69] | -0.17% | yes |
| e1_s503 | 1512.39 | -8.02 | [-16.19, +0.19] | -0.53% | yes |
| e1_s504 | 1512.39 | -8.02 | [-16.01, +0.14] | -0.53% | yes |

- non-inferior seeds **5/5**; seed SD **4.60** (frozen threshold 13.5); range 10.20; best e1_s500 (+2.18); worst e1_s501 (-8.02)
- **TRAINING STABILITY: STABLE**

## G. Scenario results (30 days per family; CIs descriptive only)

### NORMAL

| Policy | Reward | Resolution % | Root HIR | Human min | Wait p90 | Abandon % | AI% | HUMAN% | WAIT% | CALLBACK% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| PPO (mean of 5) | 1528.8 | 90.9 | 0.396 | 3323 | 0.00 | 1.29 | 87.0 | 12.5 | 0.0 | 0.4 |
| RulePolicy | 1563.1 | 92.9 | 0.502 | 4087 | 0.96 | 1.95 | 65.4 | 34.6 | 0.0 | 0.0 |
| AIFirstPolicy | 1529.9 | 90.9 | 0.396 | 3319 | 0.00 | 1.32 | 87.0 | 13.0 | 0.0 | 0.0 |
| ThresholdPolicy | 1555.4 | 92.1 | 0.446 | 3695 | 0.32 | 1.77 | 74.8 | 25.2 | 0.0 | 0.0 |

PPO−Rule -34.23 [-52.42, -15.91]; PPO−AIFirst -1.12 [-1.97, -0.26]; false-AI penalty PPO -454.1 / Rule -290.3 / AIFirst -454.1

### SUMMER

| Policy | Reward | Resolution % | Root HIR | Human min | Wait p90 | Abandon % | AI% | HUMAN% | WAIT% | CALLBACK% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| PPO (mean of 5) | 1895.8 | 88.6 | 0.379 | 4321 | 1.28 | 3.50 | 86.7 | 12.1 | 0.0 | 1.2 |
| RulePolicy | 1865.6 | 89.3 | 0.453 | 4986 | 2.70 | 4.96 | 70.4 | 29.6 | 0.0 | 0.0 |
| AIFirstPolicy | 1890.4 | 88.5 | 0.378 | 4297 | 1.43 | 3.73 | 86.7 | 13.3 | 0.0 | 0.0 |
| ThresholdPolicy | 1821.7 | 88.4 | 0.417 | 4658 | 2.99 | 5.50 | 74.3 | 25.7 | 0.0 | 0.0 |

PPO−Rule +30.25 [+6.91, +53.60]; PPO−AIFirst +5.40 [+2.93, +8.02]; false-AI penalty PPO -612.5 / Rule -445.5 / AIFirst -612.5

### RAMADAN

| Policy | Reward | Resolution % | Root HIR | Human min | Wait p90 | Abandon % | AI% | HUMAN% | WAIT% | CALLBACK% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| PPO (mean of 5) | 1367.5 | 90.8 | 0.389 | 2974 | 0.03 | 1.43 | 87.0 | 12.6 | 0.0 | 0.4 |
| RulePolicy | 1425.7 | 93.3 | 0.501 | 3659 | 0.64 | 1.73 | 65.0 | 35.0 | 0.0 | 0.0 |
| AIFirstPolicy | 1367.8 | 90.8 | 0.389 | 2971 | 0.03 | 1.46 | 87.0 | 13.0 | 0.0 | 0.0 |
| ThresholdPolicy | 1396.4 | 92.2 | 0.444 | 3340 | 0.30 | 1.85 | 74.7 | 25.3 | 0.0 | 0.0 |

PPO−Rule -58.20 [-71.06, -45.00]; PPO−AIFirst -0.28 [-1.39, +0.87]; false-AI penalty PPO -401.0 / Rule -247.0 / AIFirst -401.0

### OMRA_HOLIDAYS

| Policy | Reward | Resolution % | Root HIR | Human min | Wait p90 | Abandon % | AI% | HUMAN% | WAIT% | CALLBACK% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| PPO (mean of 5) | 1638.7 | 89.4 | 0.410 | 3934 | 0.33 | 2.11 | 85.8 | 12.8 | 0.0 | 1.4 |
| RulePolicy | 1640.1 | 91.0 | 0.518 | 4735 | 2.03 | 3.55 | 63.3 | 36.7 | 0.0 | 0.0 |
| AIFirstPolicy | 1640.7 | 89.4 | 0.411 | 3923 | 0.40 | 2.24 | 85.8 | 14.2 | 0.0 | 0.0 |
| ThresholdPolicy | 1629.1 | 90.2 | 0.465 | 4348 | 1.68 | 3.40 | 72.0 | 28.0 | 0.0 | 0.0 |

PPO−Rule -1.37 [-19.23, +17.58]; PPO−AIFirst -1.94 [-3.99, +0.16]; false-AI penalty PPO -542.3 / Rule -347.9 / AIFirst -542.3

### AI_DEGRADATION

| Policy | Reward | Resolution % | Root HIR | Human min | Wait p90 | Abandon % | AI% | HUMAN% | WAIT% | CALLBACK% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| PPO (mean of 5) | 1345.8 | 88.8 | 0.444 | 3600 | 1.01 | 3.46 | 86.8 | 12.4 | 0.0 | 0.8 |
| RulePolicy | 1395.0 | 90.8 | 0.534 | 4202 | 2.00 | 4.06 | 67.5 | 32.5 | 0.0 | 0.0 |
| AIFirstPolicy | 1341.7 | 88.7 | 0.443 | 3585 | 1.11 | 3.62 | 86.8 | 13.2 | 0.0 | 0.0 |
| ThresholdPolicy | 1344.7 | 89.4 | 0.485 | 3892 | 2.02 | 4.54 | 74.4 | 25.6 | 0.0 | 0.0 |

PPO−Rule -49.19 [-66.94, -30.29]; PPO−AIFirst +4.15 [+1.56, +6.97]; false-AI penalty PPO -441.8 / Rule -290.9 / AIFirst -441.8

### HUMAN_SHORTAGE

| Policy | Reward | Resolution % | Root HIR | Human min | Wait p90 | Abandon % | AI% | HUMAN% | WAIT% | CALLBACK% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| PPO (mean of 5) | 1416.3 | 89.1 | 0.372 | 3174 | 0.61 | 3.00 | 86.9 | 12.4 | 0.0 | 0.7 |
| RulePolicy | 1404.1 | 90.2 | 0.457 | 3751 | 2.29 | 4.37 | 68.0 | 32.0 | 0.0 | 0.0 |
| AIFirstPolicy | 1412.6 | 89.1 | 0.371 | 3162 | 0.71 | 3.17 | 86.9 | 13.1 | 0.0 | 0.0 |
| ThresholdPolicy | 1388.3 | 89.5 | 0.415 | 3466 | 2.19 | 4.47 | 74.4 | 25.6 | 0.0 | 0.0 |

PPO−Rule +12.11 [-6.12, +29.95]; PPO−AIFirst +3.67 [+2.04, +5.44]; false-AI penalty PPO -449.0 / Rule -307.2 / AIFirst -449.0

### DEMAND_SHOCK

| Policy | Reward | Resolution % | Root HIR | Human min | Wait p90 | Abandon % | AI% | HUMAN% | WAIT% | CALLBACK% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| PPO (mean of 5) | 1592.9 | 90.4 | 0.388 | 3467 | 0.17 | 2.01 | 86.8 | 12.6 | 0.0 | 0.6 |
| RulePolicy | 1608.3 | 92.0 | 0.489 | 4205 | 1.62 | 2.91 | 66.2 | 33.8 | 0.0 | 0.0 |
| AIFirstPolicy | 1593.2 | 90.4 | 0.388 | 3458 | 0.19 | 2.08 | 86.8 | 13.2 | 0.0 | 0.0 |
| ThresholdPolicy | 1580.0 | 91.0 | 0.439 | 3848 | 1.22 | 3.10 | 73.8 | 26.2 | 0.0 | 0.0 |

PPO−Rule -15.37 [-31.50, +1.60]; PPO−AIFirst -0.26 [-1.74, +1.27]; false-AI penalty PPO -460.1 / Rule -300.9 / AIFirst -460.1

### WORST_DAY

| Policy | Reward | Resolution % | Root HIR | Human min | Wait p90 | Abandon % | AI% | HUMAN% | WAIT% | CALLBACK% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| PPO (mean of 5) | 1338.2 | 83.1 | 0.383 | 4038 | 3.07 | 9.42 | 87.0 | 11.4 | 0.0 | 1.6 |
| RulePolicy | 1261.4 | 82.7 | 0.428 | 4433 | 3.77 | 11.61 | 74.2 | 25.8 | 0.0 | 0.0 |
| AIFirstPolicy | 1322.8 | 82.8 | 0.380 | 3993 | 3.30 | 9.99 | 87.0 | 13.0 | 0.0 | 0.0 |
| ThresholdPolicy | 1219.8 | 82.0 | 0.405 | 4220 | 4.16 | 12.41 | 74.9 | 25.1 | 0.0 | 0.0 |

PPO−Rule +76.81 [+56.28, +96.55]; PPO−AIFirst +15.39 [+11.74, +19.13]; false-AI penalty PPO -540.6 / Rule -420.0 / AIFirst -540.6

### Scenario questions (descriptive)

**AI_DEGRADATION** — PPO−AIFirst +4.15 [+1.56, +6.97], PPO−Rule -49.19 [-66.94, -30.29]; AI share PPO 86.8% vs AIFirst 86.8%. Routing by hidden-window period (labels from hidden windows, analysis only):

- PPO: after: AI 85.6% / HUMAN 13.8% / WAIT 0.0% / CB 0.6%, recent AI fail 0.44, queue 0.21, forecast30 32.8; before: AI 88.0% / HUMAN 11.8% / WAIT 0.0% / CB 0.2%, recent AI fail 0.31, queue 0.08, forecast30 36.4; during: AI 86.8% / HUMAN 11.6% / WAIT 0.0% / CB 1.5%, recent AI fail 0.63, queue 1.10, forecast30 39.3
- RulePolicy: after: AI 64.4% / HUMAN 35.6% / WAIT 0.0% / CB 0.0%, recent AI fail 0.39, queue 0.44, forecast30 32.6; before: AI 66.1% / HUMAN 33.9% / WAIT 0.0% / CB 0.0%, recent AI fail 0.26, queue 0.29, forecast30 36.2; during: AI 72.3% / HUMAN 27.7% / WAIT 0.0% / CB 0.0%, recent AI fail 0.59, queue 1.35, forecast30 38.9
- AIFirstPolicy: after: AI 85.6% / HUMAN 14.4% / WAIT 0.0% / CB 0.0%, recent AI fail 0.44, queue 0.23, forecast30 32.8; before: AI 88.0% / HUMAN 12.0% / WAIT 0.0% / CB 0.0%, recent AI fail 0.31, queue 0.09, forecast30 36.4; during: AI 86.8% / HUMAN 13.2% / WAIT 0.0% / CB 0.0%, recent AI fail 0.63, queue 1.17, forecast30 39.3

**HUMAN_SHORTAGE** — utilization PPO 0.509 / Rule 0.601; HUMAN routing PPO 12.4% / Rule 32.0%; abandonment PPO 3.00% / Rule 4.37%; wait p90 PPO 0.61 / Rule 2.29; PPO−Rule +12.11 [-6.12, +29.95].

- PPO: after: AI 84.5% / HUMAN 15.3% / WAIT 0.0% / CB 0.2%, recent AI fail 0.42, queue 0.06, forecast30 24.6; before: AI 87.2% / HUMAN 12.4% / WAIT 0.0% / CB 0.4%, recent AI fail 0.33, queue 0.15, forecast30 37.8; during: AI 87.4% / HUMAN 11.2% / WAIT 0.0% / CB 1.4%, recent AI fail 0.37, queue 0.84, forecast30 39.0
- RulePolicy: after: AI 61.9% / HUMAN 38.1% / WAIT 0.0% / CB 0.0%, recent AI fail 0.36, queue 0.16, forecast30 24.4; before: AI 65.4% / HUMAN 34.6% / WAIT 0.0% / CB 0.0%, recent AI fail 0.26, queue 0.38, forecast30 37.6; during: AI 73.7% / HUMAN 26.3% / WAIT 0.0% / CB 0.0%, recent AI fail 0.32, queue 1.44, forecast30 38.6
- AIFirstPolicy: after: AI 84.5% / HUMAN 15.5% / WAIT 0.0% / CB 0.0%, recent AI fail 0.42, queue 0.06, forecast30 24.6; before: AI 87.2% / HUMAN 12.8% / WAIT 0.0% / CB 0.0%, recent AI fail 0.33, queue 0.17, forecast30 37.8; during: AI 87.4% / HUMAN 12.6% / WAIT 0.0% / CB 0.0%, recent AI fail 0.37, queue 0.90, forecast30 39.0

**DEMAND_SHOCK** — WAIT/CALLBACK share PPO 0.00% / 0.59%; abandonment PPO 2.01% / Rule 2.91%; wait p90 PPO 0.17 / Rule 1.62; PPO−Rule -15.37 [-31.50, +1.60].

- PPO: after: AI 85.8% / HUMAN 13.6% / WAIT 0.0% / CB 0.5%, recent AI fail 0.40, queue 0.17, forecast30 34.8; before: AI 87.7% / HUMAN 12.1% / WAIT 0.0% / CB 0.3%, recent AI fail 0.32, queue 0.08, forecast30 37.1; during: AI 86.9% / HUMAN 12.0% / WAIT 0.0% / CB 1.1%, recent AI fail 0.37, queue 0.71, forecast30 47.2
- RulePolicy: after: AI 64.4% / HUMAN 35.6% / WAIT 0.0% / CB 0.0%, recent AI fail 0.35, queue 0.39, forecast30 34.4; before: AI 65.5% / HUMAN 34.5% / WAIT 0.0% / CB 0.0%, recent AI fail 0.26, queue 0.26, forecast30 36.8; during: AI 69.7% / HUMAN 30.3% / WAIT 0.0% / CB 0.0%, recent AI fail 0.32, queue 1.46, forecast30 46.8
- AIFirstPolicy: after: AI 85.8% / HUMAN 14.2% / WAIT 0.0% / CB 0.0%, recent AI fail 0.40, queue 0.18, forecast30 34.8; before: AI 87.7% / HUMAN 12.3% / WAIT 0.0% / CB 0.0%, recent AI fail 0.32, queue 0.08, forecast30 37.1; during: AI 86.9% / HUMAN 13.1% / WAIT 0.0% / CB 0.0%, recent AI fail 0.37, queue 0.76, forecast30 47.2

## H. Worst Day

| | PPO | Rule | AIFirst |
|---|---:|---:|---:|
| reward | 1338.2 | 1261.4 | 1322.8 |
| resolution % | 83.1 | 82.7 | 82.8 |
| abandon % | 9.42 | 11.61 | 9.99 |
| human min | 4038 | 4433 | 3993 |
| AI% | 87.0 | 74.2 | 87.0 |
| HUMAN% | 11.4 | 25.8 | 13.0 |
| WAIT% | 0.0 | 0.0 | 0.0 |
| CALLBACK% | 1.6 | 0.0 | 0.0 |
| false-AI penalty reward | -540.6 | -420.0 | -540.6 |
| online waiting reward | -41.2 | -57.5 | -44.4 |

Final test PPO−Rule on WORST_DAY +76.81 [+56.28, +96.55]; E.1 development (10 days) PPO−Rule +52.21.

## I. Reward breakdown (mean daily contribution, raw)

| component | PPO | Rule | AIFirst | PPO−Rule | PPO−AIFirst |
|---|---:|---:|---:|---:|---:|
| correctly resolved | 2485.17 | 2422.90 | 2483.72 | +62.27 | +1.45 |
| human busy | -288.31 | -340.57 | -287.09 | +52.25 | -1.23 |
| AI busy | -34.51 | -23.58 | -34.51 | -10.93 | +0.00 |
| online waiting | -14.06 | -25.13 | -15.15 | +11.07 | +1.09 |
| callback pending | -4.09 | 0.00 | 0.00 | -4.09 | -4.09 |
| abandonment | -138.24 | -180.98 | -145.24 | +42.74 | +7.01 |
| missed deadline | -0.06 | 0.00 | 0.00 | -0.06 | -0.06 |
| false-AI penalty | -487.65 | -331.21 | -487.65 | -156.44 | +0.00 |
| callback failure | -1.05 | 0.00 | 0.00 | -1.05 | -1.05 |
| unfinished | -1.68 | -1.02 | -1.68 | -0.66 | +0.00 |
| TOTAL | 1515.52 | 1520.42 | 1512.39 | -4.90 | +3.13 |

vs Rule — PPO loses most on: false-AI penalty (-156.44), AI busy (-10.93), callback pending (-4.09); gains most on: correctly resolved (+62.27), human busy (+52.25), abandonment (+42.74).

## J. Policy behaviour

| PPO seed | agree AI-first | agree Rule | exact AI-first days /240 | PPO−AIFirst | AI% | HUMAN% | WAIT% | CALLBACK% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| e1_s500 | 98.35% | 75.56% | 1 | +10.20 [+7.85, +12.60] | 86.75 | 11.71 | 0.00 | 1.53 |
| e1_s501 | 100.00% | 77.71% | 240 | +0.00 [+0.00, +0.00] | 86.75 | 13.25 | 0.00 | 0.00 |
| e1_s502 | 97.04% | 74.13% | 0 | +5.43 [+2.34, +8.73] | 86.75 | 10.40 | 0.00 | 2.85 |
| e1_s503 | 100.00% | 77.71% | 240 | +0.00 [+0.00, +0.00] | 86.75 | 13.25 | 0.00 | 0.00 |
| e1_s504 | 100.00% | 77.71% | 240 | +0.00 [+0.00, +0.00] | 86.75 | 13.25 | 0.00 | 0.00 |
| **5-seed mean** | 99.08% | 76.57% | 144.2 | +3.13 [+2.13, +4.20] | 86.75 | 12.37 | 0.00 | 0.88 |

PPO-vs-Rule disagreement rate by observable context (all 5 seeds pooled; interpretation only, no new rule):

- ai_score: 0.4-0.7 23.1% (n=551,770); <0.4 66.3% (n=197,095); >=0.7 0.3% (n=357,100)
- deadline: 3-24h 30.6% (n=424,405); <3h 40.1% (n=86,285); >24h 15.9% (n=595,275)
- human_queue: 0 26.4% (n=882,013); 1-2 17.6% (n=142,495); 3+ 1.9% (n=81,457)
- human_utilization: 100% 17.5% (n=342,865); 50-<100% 26.3% (n=512,569); <50% 25.7% (n=250,531)
- humans_available: 0 17.5% (n=342,865); 1-2 26.6% (n=250,217); 3+ 25.8% (n=512,883)
- recent_ai_failure_rate: <0.4 24.5% (n=678,375); >=0.4 21.7% (n=427,590)
- request_type: BOOKING 23.4% (n=346,690); CHANGE_CANCEL 43.9% (n=239,690); COMPLAINT_INCIDENT 53.0% (n=121,320); FAQ 2.1% (n=398,265)
- urgency: HIGH 39.8% (n=152,325); LOW 15.6% (n=552,020); MEDIUM 27.9% (n=401,620)

WAIT / CALLBACK usage of the frozen PPO (targeted conclusion frozen, not reopened): overall WAIT 0.00%, CALLBACK 0.88%; by family: NORMAL 0.00/0.41; SUMMER 0.00/1.15; RAMADAN 0.00/0.36; OMRA_HOLIDAYS 0.00/1.41; AI_DEGRADATION 0.00/0.77; HUMAN_SHORTAGE 0.00/0.75; DEMAND_SHOCK 0.00/0.59; WORST_DAY 0.00/1.56 (WAIT%/CALLBACK%).

## K. Fairness / subgroups — DESCRIPTIVE ONLY (no influence on any label)

| language | policy | contacts/day | resolution % | inst HIR | wait mean | abandon % | AI routing % | HUMAN routing % |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| AR_DIALECT | PPO | 275.6 | 88.1 | 0.443 | 0.33 | 3.91 | 86.8 | 12.2 |
| AR_DIALECT | RulePolicy | 270.1 | 90.5 | 0.584 | 0.62 | 5.14 | 58.1 | 41.9 |
| AR_DIALECT | AIFirstPolicy | 275.6 | 88.1 | 0.442 | 0.35 | 4.10 | 86.8 | 13.2 |
| AR_MSA | PPO | 91.6 | 89.3 | 0.375 | 0.29 | 3.01 | 86.9 | 12.7 |
| AR_MSA | RulePolicy | 90.5 | 90.4 | 0.458 | 0.52 | 4.13 | 69.5 | 30.5 |
| AR_MSA | AIFirstPolicy | 91.6 | 89.2 | 0.374 | 0.30 | 3.15 | 86.9 | 13.1 |
| EN | PPO | 184.1 | 89.0 | 0.345 | 0.26 | 3.09 | 86.5 | 12.5 |
| EN | RulePolicy | 182.1 | 90.1 | 0.416 | 0.48 | 4.08 | 72.3 | 27.7 |
| EN | AIFirstPolicy | 184.1 | 88.9 | 0.345 | 0.29 | 3.26 | 86.5 | 13.5 |
| FR | PPO | 370.5 | 89.3 | 0.346 | 0.26 | 2.96 | 86.8 | 12.2 |
| FR | RulePolicy | 366.7 | 90.2 | 0.417 | 0.48 | 4.06 | 72.5 | 27.5 |
| FR | AIFirstPolicy | 370.5 | 89.3 | 0.345 | 0.28 | 3.14 | 86.8 | 13.2 |

| channel | policy | contacts/day | resolution % | inst HIR | wait mean | abandon % | AI routing % | HUMAN routing % |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| CHAT | PPO | 275.6 | 89.2 | 0.379 | 0.29 | 2.97 | 86.9 | 11.9 |
| CHAT | RulePolicy | 272.0 | 90.8 | 0.475 | 0.54 | 3.91 | 68.0 | 32.0 |
| CHAT | AIFirstPolicy | 275.6 | 89.1 | 0.379 | 0.32 | 3.16 | 86.9 | 13.1 |
| EMAIL | PPO | 46.3 | 91.8 | 0.403 | 0.35 | 0.65 | 87.3 | 12.0 |
| EMAIL | RulePolicy | 45.7 | 94.4 | 0.508 | 0.61 | 0.49 | 68.1 | 31.9 |
| EMAIL | AIFirstPolicy | 46.3 | 91.9 | 0.404 | 0.37 | 0.65 | 87.3 | 12.7 |
| PHONE | PPO | 461.8 | 88.0 | 0.369 | 0.27 | 4.22 | 86.7 | 12.6 |
| PHONE | RulePolicy | 455.6 | 88.8 | 0.456 | 0.49 | 5.85 | 67.8 | 32.2 |
| PHONE | AIFirstPolicy | 461.8 | 87.9 | 0.367 | 0.28 | 4.44 | 86.7 | 13.3 |
| WHATSAPP | PPO | 137.9 | 90.4 | 0.396 | 0.32 | 1.63 | 86.4 | 12.3 |
| WHATSAPP | RulePolicy | 136.2 | 92.8 | 0.496 | 0.58 | 1.82 | 67.7 | 32.3 |
| WHATSAPP | AIFirstPolicy | 137.9 | 90.6 | 0.397 | 0.35 | 1.70 | 86.4 | 13.6 |

## L. Scientific conclusions

1. **Generalisation of E.1:** yes — the pre-registered non-inferiority result was reproduced on 240 untouched days.
2. **Non-inferior to Rule:** V1.1 FINAL — PPO NON-INFERIOR TO RULEPOLICY.
3. **Gap:** PPO−Rule -4.90 reward/day (-0.32%), 95% CI [-13.32, +3.46], margin -30.41. No claim that PPO beats Rule is supported.
4. **Seed stability:** 5/5 seeds individually non-inferior, seed SD 4.60 (≤ 13.5 required) → TRAINING STABILITY: STABLE.
5. **Close to AI-first:** CLOSE TO AI-FIRST: YES (CI contains 0: False; mean agreement 99.08%).
6. **Value beyond AI-first:** PPO−AIFirst +3.13 [+2.13, +4.20] — measurable but small positive value (CI above 0, +0.21%); 3/5 models reproduce AI-first exactly on all 240 days, so any gain comes from the remaining models (descriptive).
7. **Strongest scenario for PPO (vs Rule, descriptive):** WORST_DAY (+76.81).
8. **Weakest scenario:** RAMADAN (-58.20).
9. **Worst Day:** final-test PPO−Rule +76.81 [+56.28, +96.55] vs E.1 development +52.21 (descriptive).
10. **Phase C/D limited headroom:** consistent — the learned policy stays within a few reward points of AI-first and Rule, as predicted by the small forced-action headroom.
11. **WAIT/CALLBACK:** PPO uses WAIT 0.00% and CALLBACK 0.88% of decisions — consistent with INITIAL ROUTING — AI/HUMAN ONLY.
12. **V1.1 scientifically complete:** yes — the pre-registered sequence (baselines → headroom → PPO → stabilisation → targeted audit → untouched final test) is closed; no further V1.1 tuning is permitted.
13. **Move to V2:** yes — remaining headroom in the V1.1 formulation is small; improvements require the V2 formulation (evaluated on the still-closed seeds 2240–2999).

### Pre-registered interpretation

> The frozen Phase E.1 PPO remained non-inferior to RulePolicy on the untouched V1.1 final test set. This confirms that the stabilized RL agent generalizes beyond validation and development data. However, the policy remains behaviorally close to AI-first, consistent with the limited routing headroom identified in Phases C and D.

V1.1 FINAL — PPO NON-INFERIOR TO RULEPOLICY

TRAINING STABILITY: STABLE

CLOSE TO AI-FIRST: YES

V1.1 FINAL TEST COMPLETE
