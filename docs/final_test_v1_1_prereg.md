# V1.1 FINAL TEST — pre-registration (run ONCE)

Status: written before any seed in 2000–2999 was simulated. The SHA-256 of this file is stored in
`artifacts/final_test_v1_1/preregistration_hash.json`. The run refuses to start if it does not match, and
refuses to run a second time.

## Purpose

Obtain the official out-of-sample V1.1 result on days never used for training, validation, development,
audit or headroom analysis. Nothing is retrained, re-selected or retuned.

## Permanent seed split of the reserved range 2000–2999

| Range | Use |
|---|---|
| **2000–2239** | **V1.1 final test**: 240 days = 8 families × 30 |
| **2240–2999** | **Reserved for V2: completely closed** (never simulated, inspected, validated, tuned, audited or debugged) |

Code guards (`FINAL_V1_1_SEEDS`, `V2_RESERVED_SEEDS`) reject any use of 2240–2999. Before seed 2000 is
opened, a collision audit must report **0 collisions** for 2000–2239 against every seed ever consumed.
Otherwise the run stops for protocol review; no substitute seeds are chosen.

## Scenario families and mapping

- **Families:** the frozen registry identifiers of Phase E / E.1 (the registry wins over any prose name):
  `NORMAL` (normal / off-season), `SUMMER`, `RAMADAN`, `OMRA_HOLIDAYS`, `AI_DEGRADATION`,
  `HUMAN_SHORTAGE`, `DEMAND_SHOCK`, `WORST_DAY`.
- **Mapping** (the same rule as the E.1 development set, with blocks of 30): seed `2000 + i` →
  family `FAMILIES[i // 30]`, Phase D mixture cell `MIXTURE_CELLS[(i % 30) % 4]`.
- **Cell counts:** each family gets cells 0 and 1 eight times each, and cells 2 and 3 seven times each.
- **Freeze:** the full seed → family/cell table is stored in `artifacts/final_test_v1_1/seed_registry.json`
  before execution.
- **Day construction:** days are built by the frozen `phase_e.scenarios.day_config` and simulated by the
  frozen Twin, exactly as in E.1 development.

## Frozen policies

- **PPO:** the five selected Phase E.1 checkpoints (seeds 500–504). Their SHA-256 hashes, training seeds,
  steps, architecture and configuration go in `model_hashes.json`. Evaluation is **deterministic masked
  argmax**, identical to E.1. There is no retraining, fine-tuning, weight averaging or action ensembling;
  the five models are evaluated independently.
- **Baselines:** the frozen V1.1 baselines from `artifacts/v1_1/baselines/frozen/frozen_v1_1_policies.json`:
  RulePolicy (θ = 0.5, queue_max = 2, congested → AI), ThresholdPolicy (θ = 0.4), AIFirstPolicy,
  BestFixedPolicy (AI) and RandomPolicy (dedicated stream per day seed). They are hashed in
  `baseline_hashes.json` and not retuned.
- **Pairing:** every policy runs on the same seed, so the same exogenous day.

## Statistics (unchanged code from Phase E / E.1)

- **Daily PPO value:** `PPO_mean_d = (1/5) Σ_s PPO_s(d)`. This is a statistical aggregation, not an ensemble.
- **Primary difference:** `D_d = PPO_mean_d − Rule_d` over exactly **240** days; the unit of inference is
  the day.
- **CI:** 95 % percentile paired bootstrap over days, using `phase_e.evaluation.paired_bootstrap`
  (B = 10,000, fixed RNG).
- **Margin:** `−0.02 × mean Rule reward`.

**Official verdict**

- `V1.1 FINAL — PPO NON-INFERIOR TO RULEPOLICY` iff CI_lower(D) > margin.
- `V1.1 FINAL — PPO NOT NON-INFERIOR TO RULEPOLICY` otherwise.

**Stability** (the E.1 rule reused exactly; `phase_e1.evaluation.stability`, with the stored E.1 threshold
13.5):

- `TRAINING STABILITY: STABLE` iff at least 4/5 seeds are individually non-inferior with the same margin,
  **and** the between-seed SD of the per-seed mean (PPO_s − Rule) is ≤ 13.5.
- Otherwise `NOT STABLE`.
- The seed range, best seed and worst seed are descriptive.

**Close to AI-first**

- `CLOSE TO AI-FIRST: YES` iff **(A)** the paired 95 % CI of `PPO_mean_d − AIFirst_d` contains 0, **or**
  **(B)** the mean routing-decision agreement between PPO and AI-first is ≥ 95 %.
- Agreement is measured on each PPO's own decision states, comparing its action with the AI-first action
  under the same mask. It is reported per seed, and the mean is taken over the five seeds.
- Otherwise `NO`.

Secondary comparisons (Threshold, BestFixed, Random), scenario-level CIs and subgroup or fairness metrics
are **descriptive only** and cannot change any label.

## Pre-written interpretation

**If non-inferior:**

> The frozen Phase E.1 PPO remained non-inferior to RulePolicy on the untouched V1.1 final test set.
> This confirms that the stabilized RL agent generalizes beyond validation and development data.

**If not non-inferior:**

> The Phase E.1 PPO passed development non-inferiority but did not reproduce that result on the untouched
> final test set. The development SUCCESS result remains valid for its dataset, while the final test shows
> limited out-of-sample reliability.

**If CLOSE TO AI-FIRST = YES**, add in either case:

> However, the policy remains behaviorally close to AI-first, consistent with the limited routing headroom
> identified in Phases C and D.

No claim that PPO beats Rule is made unless the paired evidence separately supports it.

## No-rerun rule

The test runs once. A flag file is written before the first simulation, and a second run is refused. After
opening there is no retraining, no checkpoint change, no scenario, mapping, baseline, Twin, reward or mask
change, and no rerun because of the result.

If a genuine software bug is found, the original result is preserved, the bug is documented, and work stops
for protocol review.

## Integrity checks (all must pass before seed 2000 is opened, otherwise abort)

- The pre-registration and its hash exist, and the collision audit reports 0 collisions.
- Model, environment (Twin, reward, encoder, masks, scenario registry, mixture), baseline and statistics-code
  hashes are recorded.
- The 8 canonical families, the 30-per-family mapping, the 240 seeds and the closed 2240–2999 range are
  verified.
- Evaluation is deterministic; no training or checkpoint-selection code is invoked.
- The Phase E, E.1 and targeted-headroom artifact trees are hashed before the run and re-verified after it.
- No V2 code is executed.

## Frozen hashes (computed before any final-test simulation)

**PPO models** (E.1 selected checkpoints, `selected_checkpoints.json` SHA-256
`66c9f3ecb6ba6b871502a2087b21a191dccddd4e176758326a0e7328f0dd2cae`, identical to the hash recorded when E.1 dev opened):

| model | training seed | step | SHA-256 |
|---|---:|---:|---|
| e1_s500 | 500 | 1,700,000 | `da078ace1d6b7a7d13d3b533cc9915a339181e3c83aeb7af01db90a81fc22dec` |
| e1_s501 | 501 | 350,000 | `3dbde67905b0abc622bfb7fe632ac6905eaafc51d86c62e5713aa78dcafc5905` |
| e1_s502 | 502 | 1,450,000 | `d950f9530a4a1511f8d5a7df0969206fa0de1d23310b504cde509cfe5e2b3f2b` |
| e1_s503 | 503 | 300,000 | `8b0cb9b0d022aa42dff41985f488653749896f499ff41ea2094e866a6eb5a3b9` |
| e1_s504 | 504 | 250,000 | `2d4d4117b0db5131e9ccd35d18c7c5a54a091fdd4a69ade912222945f2d54e95` |

Architecture: SMDP-MaskablePPO, pi [64, 64] / vf [128, 128], 43-D observation, 4 actions. The full learning
configuration is `artifacts/ppo_v1_1_e1/training_config.json`.

**Environment**

| item | SHA-256 |
|---|---|
| Twin source (`twin/*.py`) | `81c04812e72c6a721ee7bc276cc8519ed351dc5d1a1b0bc02aca4812ed084ae8` |
| reward source (`reward/*.py`) | `f59fe35b7b5f151e59c31a50481bf5d1fb76289db1a0f8a4ae93a0c8f2b99384` |
| observation encoder (`encoding/*.py`) | `2ac83961b31a7b555204eff5effeee684304932d232f1a99ccdc849d72dfd3a8` |
| mask logic (`routing/*.py`) | `918f793c0c0985ea71c4c2c1372493fd6b941407cf9de4f098934f94d2c35d75` |
| mixture (`phase_d/grid.py`) | `4bfc962948566f0622f4d675b8bdc925599ad6ea8b7ecebcabf7fd6a3ae638d2` |
| scenario code (`phase_e/scenarios.py`) | `5a58b6f439d6d12177c3a4d5265564001f000d927cab46b96d3823feed880856` |
| Gym env (`phase_e/env.py`) | `d9c6beb485391af43edd40c8f41db1e867f9474b1e32ceee0f239a094fe48ccf` |
| base config `configs/normal_day.yaml` | `315cea0035d0ac2dbfaf19e6d19916ba4de6b6bfef9681830b1926d869edb933` |
| Phase E `environment_definition.json` | `058a3e37ba119c8be0bbb453e80e6238e3f674c4f6a1b5c40776fb25de2d41b9` (= E.1 frozen value) |
| Phase E `scenario_registry.json` | `eda9c81bd02b442ba8f1731bf0cdd0537ceb894955bfb42f47c988a0aae229e9` (= E.1 frozen value) |

**Baselines:** `frozen_v1_1_policies.json` `6c9411ce2952a3b2e9b9301172d399a79eed4c854e41505c0d97e561e9353941`;
`baselines/policies.py` `139ea01c39421c87663fe8e04d0890616effa3a559273c10e9a2685ae0865b93`.

**Statistics code.** Function-source SHA-256 values are stored in `environment_hashes.json`.
`paired_bootstrap` = `7eb74a8d12c6766c17c8681b03a8951c3021bbab629f74d5aa6eb3ffd467f0d3`. Before opening, the code
must regenerate the frozen E.1 verdict exactly from the stored E.1 per-day results.

**Code-change disclosure.** The only edits since E.1 are additive:
- `seeds.py` adds `FINAL_V1_1_SEEDS`, `V2_RESERVED_SEEDS` and `assert_v2_reserved_untouched`;
- `phase_e/evaluation.days_for` adds the `"final_v1_1"` purpose and the V2 guard;
- the new package `final_test/` is added.

No simulation, statistics or policy code changed.

Before opening, the frozen E.1 development day 1681, which is already opened, is re-simulated by all 10 frozen
policies. Each must reproduce its stored E.1 reward bit-for-bit.
