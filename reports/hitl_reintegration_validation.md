# Réintégration du Human-in-the-Loop (HITL) — validation

Date : 2026-11-04 · Branche `v3-dashboard`, HEAD `db6d9af` · Aucun commit, aucun push, stash conservé.
Base de référence : les six corrections de `reports/workforce_manager_bugfix_report.md` (conservées, 51/51 tests).

## Résumé

La chaîne complète est réintégrée et fonctionne avec le vrai PPO V3 :

> PPO V3 → superviseur → anomalie → 16 futurs contrefactuels → proposition → approbation / refus →
> restriction temporaire → PPO V3 avec masque final → expiration automatique.

Elle a été démontrée de bout en bout sur la journée DEV isolée seed 9001, dans l'API et dans la page Streamlit :
- la proposition est naturelle ;
- l'approbation suit le protocole sécurisé ;
- 33 décisions de PPO V3 sur 40 ont réellement changé (IA retirée) ;
- l'expiration a lieu exactement à l'heure prévue.

Le constat principal est ailleurs. **Avec la configuration Phase F gelée (`g_min = 10`), le superviseur ne fait aucune
proposition sur les 90 journées DEV, ni sur la journée 9001.** Le what-if évalue maintenant l'intervention qui serait
réellement appliquée : PPO V3 avec l'IA réservée aux demandes à faible risque. Il l'estime défavorable dans presque
toutes les alertes :

| Mesure sur les 90 alertes | Valeur |
|---|---:|
| Effet estimé médian | −36 points |
| Effet estimé maximal | +4,8 points |
| Alertes avec un effet positif | 8 |
| … et ≥ 60 % de futurs favorables | 2 |

Le mécanisme est donc complet et sûr, mais il ne se déclenche pas en conditions gelées. Ce n'est pas un défaut de
code ; c'est une question de calibration et de conception de l'intervention, traitée au §10. La proposition que le
stash obtenait sur la seed 9001 venait du bug 3 (observation périmée) : ce point est prouvé au §9.

---

## 1. Ce qui existait dans `stash@{0}`

| | |
|---|---|
| Stash | `a7a49f9` · « Travail local human-in-the-loop (avant pull Sahar db6d9af, 2026-11-04) » |
| Créé le | 2026-11-04 15:23:27 +0100, sur `b7514b2` |
| Volume | 32 fichiers, +2175 / −161 lignes |

Il contient bien le développement HITL. 17 fichiers suivis y sont modifiés :

| Fichier | Contenu |
|---|---|
| `agent/workforce_manager.py` | `TEMPORARY_PRUDENCE` → PPO avec masque restreint ; `intervention_policy` (what-if) ; `InterventionEvent` ; `advance_time` ; `cancel_intervention` ; durée 15 ou 30 min |
| `agent/routing_policy.py` | `RestrictedPPOPolicy` |
| `agent/manager.py` | `proposed_duration_minutes` ; durée dans la réponse |
| `agent/logger.py` | masques métier et final, intervention dans `DecisionRecord` |
| `agent/tools.py` | nouvel indicateur `ai_failure_window` (fausses résolutions attribuées à leur traitement) |
| `demo/product/live.py` | inbox sans réponse automatique ; carte de proposition ; annulation |
| `demo/product/server.py`, `demo/api/app.py`, `demo/api/session.py` | `duration_minutes` dans les réponses ; `rule_fallback=False` |
| `demo/product/business.py`, `demo/product/monitoring.py` | textes, historique, masques par décision |
| `demo/dashboard/metier/ozone.py` | carte de proposition, choix 15 / 30 min, intervention active, annulation, historique |
| Tests | `test_business`, `test_demo_api`, `test_ozone`, `test_product`, `tests/integration/test_phase_f_agent.py` |

15 fichiers y sont nouveaux :
- **Cœur et scénario HITL :**
  - `src/callverse_workforce/agent/intervention.py` ;
  - `demo/product/hil_dev_server.py`, `demo/dashboard/hil_dev_main.py`, `demo/run_hil_dev_demo.ps1` ;
  - `scripts/find_hil_dev_scenario.py`, `scripts/validate_human_intervention.py`.
- **Tests :** `demo/tests/test_hil_dev_mode.py`, `tests/unit/test_human_intervention.py`.
- **Ancien tableau de bord du stash :** `demo/dashboard/metier/{centre,demandes,performance}.py`.
- **Documentation et analyses :**
  - `docs/human_in_loop_intervention.md`, `docs/audit_ppo_v3_callback_decisions.md`, `docs/ppo_v3_vs_baselines_dev.md` ;
  - `scripts/compare_ppo_v3_baselines.py`.

Dans le code actif avant cette mission, `intervention.py` était absent. La prudence approuvée était encore RulePolicy.
L'inbox approuvait automatiquement au bout de 5 min, et le what-if comparait PPO à RulePolicy.

**Spécification vérifiée dans le code sauvegardé** (`intervention.py`, `AI_MIN_SCORE = 0.80`). Pendant l'intervention,
l'IA reste autorisée seulement si :
- le score IA est ≥ 0,80 ;
- la sensibilité est `LOW` ;
- l'urgence n'est pas `HIGH` ;
- l'IA était déjà autorisée par le masque métier.

Les trois autres actions gardent leur état métier, et un masque vide lève une erreur. **Les quatre conditions sont
confirmées.**

**Durée : la valeur « 15 minutes » de la mission n'est pas celle du code.** Dans le stash, la proposition portait
`d_minutes` = **30 min** (la durée gelée Phase F, évaluée par le what-if). Le responsable pouvait choisir 15 ou 30 min
dans le dashboard, et la validation `validate_human_intervention.py` utilisait 30 min.

## 2. Ce qui a été récupéré

Récupération sélective, fonction par fonction, à partir de `git show`. Aucun `stash pop` ou `apply`, aucun écrasement.

| Élément | Où |
|---|---|
| `restrict_for_low_risk_ai`, `MaskRestrictionResult`, `RestrictedPPOPolicy` | `agent/intervention.py` (nouveau) |
| Prudence approuvée = **même PPO V3**, IA retirée du masque pour les demandes à risque | `workforce_manager.route` / `_intervention_mask` |
| What-if : branche B = l'intervention réellement approuvable (`RestrictedPPOPolicy`) | `workforce_manager.candidate` |
| `InterventionEvent` (activated, refused, expired_unanswered, expired, cancelled, interrupted) | `workforce_manager` |
| `advance_time` (réponse, expiration de la proposition, fin de l'intervention entre deux décisions) | `workforce_manager`, `LiveDay.step` |
| `cancel_intervention` | `workforce_manager`, `LiveOperations`, `POST /live/intervention/cancel` |
| `DecisionRecord` : `effective_mask`, `final_mask`, `intervention_id`, `ai_blocked_by_intervention` | `logger.decision(extra)` |
| Inbox sans approbation automatique | `live.InboxManager` |
| Carte de proposition, intervention active, historique, parcours client | `business.py`, `monitoring.py`, `ozone.py` (design de Sahar conservé) |
| Journée DEV isolée seed 9001, lanceur et script de recherche | `demo/product/hil_dev.py` (nouveau), `hil_dev_server.py`, `hil_dev_main.py`, `run_hil_dev_demo.ps1`, `scripts/find_hil_dev_scenario.py` |

## 3. Ce qui a été adapté aux six corrections, ou volontairement non repris

**Adaptations :**

| Sujet | Stash | Réintégration |
|---|---|---|
| Protocole d'approbation (bug 2) | `{"decision", "duration_minutes"}`, réponse à « la proposition en attente » | Inchangé depuis le bug 2 : `run_id + request_id + decision + expected_version`, vérifié et appliqué sous le verrou ; l'ancien protocole renvoie 422 |
| Durée | Choix 15 / 30 min au moment de l'approbation | **Durée fixée dans la proposition** (`duration_minutes = d_minutes = 30`) : l'approbation active exactement ce qui a été proposé et évalué par le what-if. Le choix 15 min n'est pas repris, car aucun what-if ne l'évalue |
| Masque (bug 4) | Masque métier ∧ restriction | **Masque simulateur ∧ masque métier recalculé ∧ restriction HITL** ; vide → `RoutingFailure`, rien d'exécuté |
| Exceptions (bug 1) | `advance_time` non protégé | Protégé comme la supervision (`SupervisionFailure`, superviseur dégradé) ; un secours technique pendant l'intervention la termine (`interrupted`, tracé) |
| Proposition sans réponse | En attente indéfiniment | **Expire** à l'échéance gelée (5 min simulées) : `EXPIRE`, aucune restriction, retour à PPO V3 avec le cooldown |
| Annulation | Aucun identifiant | `run_id + intervention_id` obligatoires ; une autre intervention ou simulation → 409 |
| Heure de la réponse | `day.now` (dernière décision) | `day.clock` (heure affichée au responsable) ; la restriction commence à cette heure |
| Phase F scientifique | `TEMPORARY_PRUDENCE` = PPO partout ; tests Phase F modifiés | Paramètre `prudence` : « rule » par défaut (Phase F, `run_agent_day`, Lab, tests Phase F **inchangés**), « restricted_ppo » pour le dashboard (`LiveDay`) |
| Panne du simulateur à l'exécution | — | `ExecutionFailure` tracée (décision enregistrée, `executed=False`), journée FAILED, jamais rejouée |

**Non repris volontairement :**

| Élément | Raison |
|---|---|
| `ai_failure_window` (nouvelle formule du taux d'échec IA) | Change la définition d'un déclencheur Phase F gelé, alors que la mission impose de préserver le superviseur. Rejoué sur la journée 9001 : il ne change aucune recommandation (§9). À évaluer à part |
| `centre.py`, `demandes.py`, `performance.py` (ancien dashboard du stash) | Remplacés par le dashboard à cinq onglets de Sahar (design conservé) |
| `rule_fallback=False` (`LiveDay` sans secours technique) | Le bug 1 corrigé s'appuie sur le secours technique RulePolicy en cas de panne de PPO |
| `duration_minutes` dans le Lab (`demo/api/app.py`), modifications de `test_demo_api` et `test_phase_f_agent` | Le Lab garde la prudence Phase F (« rule ») |
| `docs/audit_ppo_v3_callback_decisions.md`, `docs/ppo_v3_vs_baselines_dev.md`, `scripts/compare_ppo_v3_baselines.py`, `scripts/validate_human_intervention.py` | Analyses hors exécution du HITL, laissées dans le stash |
| `tests/unit/test_human_intervention.py` | Ses tests de restriction sont couverts par `test_hitl_reintegration.py` ; ceux de `ai_failure_window` portent sur une formule non reprise |

## 4. Fichiers modifiés

**Agent (`src/callverse_workforce/agent/`) :**
- `intervention.py` *(nouveau)* ;
- `workforce_manager.py` ;
- `manager.py` (`EXPIRE`, `ManagerRequest.restriction` et `duration_minutes`) ;
- `logger.py` (champs d'intervention).

`config.py`, `emergency.py`, `guardrails.py`, `memory.py`, `ppo_engine.py` et `tools.py` ne portent que les six
corrections déjà livrées.

**Démo :**
- `demo/api/session.py` (paramètre `prudence`) ;
- `demo/product/live.py`, `server.py`, `business.py`, `monitoring.py` ;
- `demo/dashboard/metier/ozone.py` ;
- *(nouveaux)* `demo/product/hil_dev.py`, `demo/product/hil_dev_server.py`, `demo/dashboard/hil_dev_main.py`,
  `demo/run_hil_dev_demo.ps1`, `scripts/find_hil_dev_scenario.py`.

**Tests :**
- *(nouveaux)* `demo/tests/test_hitl_reintegration.py` (24 tests), `demo/tests/hil_days.py` ;
- *(adaptés)* `test_workforce_bugfix.py`, `test_product.py`, `test_ozone.py`, `test_kpi_audit.py`. Le détail est au §8.

**Inchangés :**
- le checkpoint PPO V3 (SHA-256 `36b4659c…56fe5`) et les 43 caractéristiques (encodeur, `state_builder`) ;
- la reward, les hyperparamètres et les baselines ;
- le Digital Twin et les scénarios ;
- les seuils gelés (`selection.json`) ;
- les formules des KPI, les données TEST et les archives clients (`demo/archive/historique`, dernière écriture 16:55,
  avant la mission) ;
- `stash@{0}`.

Sauvegarde de l'état d'avant la mission : `backup_avant_hitl_2026-11-04/`, qui contient :
- les fichiers modifiés et non suivis ;
- `modifs_suivies.patch` ;
- `stash0_complet.patch` et le SHA du stash.

## 5. Protocole d'approbation effectivement utilisé

`POST /live/manager` avec le corps `{run_id, request_id, decision: "approve"|"refuse", expected_version}`, tous les
champs obligatoires (sinon 422). Les vérifications se font dans cet ordre, sous `LiveOperations.lock`, et l'application
se fait dans le même bloc :

| Ordre | Contrôle | Code si échec |
|---|---|---:|
| 1 | Simulation (`run_id`) | 409 |
| 2 | Proposition connue | 404 |
| 3 | Non expirée (`clock` < envoi + 5 min) | 409 |
| 4 | Non traitée | 409 |
| 5 | Version attendue = 1 | 409 |
| 6 | Encore en attente dans l'agent | 409 |

Si tout passe, la réponse est enregistrée et `advance_time(clock)` est appelé : la restriction démarre immédiatement. La
réponse HTTP renvoie `intervention_id`. Le cœur de l'agent rejette aussi toute réponse dont l'identifiant, l'heure ou la
décision ne correspond pas à la proposition en attente (`ManagerResponseRejected`). Une approbation active exactement la
restriction et la durée portées par la proposition. Un refus ou une expiration n'active rien.

Le dashboard envoie les identifiants de la carte affichée. Les clés des boutons contiennent `run_id + request_id` : un
rafraîchissement ne rejoue jamais un clic (test 18).

## 6. Composition exacte des masques

```text
masque_effectif = masque_simulateur ∧ masque_métier_recalculé         (bug 4 ; contradiction → MaskMismatch)
masque_final    = masque_effectif ∧ restriction_HITL                    (seulement pendant une intervention active)
restriction_HITL : IA retirée si NON(score ≥ 0,80 ∧ sensibilité = LOW ∧ urgence ≠ HIGH) ; HUMAN, WAIT, CALLBACK inchangés
```

- PPO V3 (même checkpoint, mêmes 43 entrées) choisit dans le `masque_final`.
- Le garde-fou revalide l'action contre ce masque.
- Le simulateur revérifie une dernière fois contre son propre masque.

Une action interdite par l'un des masques n'est jamais exécutée, et la restriction ne peut jamais réautoriser l'IA
(test 13). Un `masque_final` vide déclenche `RoutingFailure` « masque final vide sous l'intervention … » : rien n'est
exécuté et la journée passe en FAILED (test 14). Les règles métier ne masquent jamais HUMAN : ce cas n'arrive que si
le simulateur et les règles se contredisent.

Le what-if utilise la même restriction (`RestrictedPPOPolicy`) dans sa branche B, de `now + 5` à `now + 5 + 30` min.

## 7. Durée et conditions de la restriction

| Paramètre | Valeur |
|---|---|
| Durée | 30 min simulées (`d_minutes` gelé), fixée dans la proposition |
| Début | Heure simulée de l'approbation valide |
| Fin | Début + 30 min, appliquée par l'horloge même sans décision |
| Après la fin | Masque habituel, cooldown de 30 min, retour au mode `NORMAL_PPO` |
| Conditions d'autorisation de l'IA | Score ≥ 0,80, sensibilité LOW, urgence non HIGH, IA déjà autorisée |
| Fin anticipée | Annulation par le responsable (identifiants affichés), ou secours technique (`interrupted`) |
| Proposition sans réponse | Expire 5 min simulées après l'envoi (environ 15 s réelles, l'horloge ralentit pendant l'attente) |
| Traçabilité | `InterventionEvent`, `PrudencePeriod`, `ModeTransition`, champs de `DecisionRecord`, historique du dashboard |

## 8. Tests réalisés et résultats

Tous les tests sont exécutés avec `demo/.venv` et le checkpoint réel.

| Suite | Résultat |
|---|---|
| `demo/tests` complète (démo, API, dashboard, KPI, 6 bugs, HITL) | **186 réussis, 0 échec**, exit 0 (162 avant + 24 nouveaux) |
| dont `test_hitl_reintegration.py` | **24/24** |
| dont `test_workforce_bugfix.py` (six bugs) | **51/51** |
| `tests/integration/test_phase_f_agent.py` | **41/41**, non modifiés |
| `tests/integration/test_v2_headroom.py` | **67/67** |
| `tests/unit` (masques, observation, encodeur 43-D, prévision, patience, reward, RNG / config) | **67/67** |
| SimPy et routage (`test_routing_paths`, `test_full_day`, `test_recontact`, `test_forecast_leakage`) | **45/45** |

Les 18 cas de la mission, plus les tests ajoutés, dans `test_hitl_reintegration.py` :

| # | Cas | Test | Résultat |
|---|---|---|---|
| 1 | Aucun problème : aucune proposition | `test_01` (9010, 08:00–12:00) | PASS |
| 2 | Alerte isolée : pas de proposition prématurée | `test_02` (debounce 2) | PASS |
| 3 | Anomalie persistante : what-if de 16 futurs | `test_03` | PASS |
| 4 | Gain insuffisant : pas de proposition | `test_04` (10,0 ; 9,99 ; part 59 %) + `test_04b` (9001 au seuil gelé : 0 proposition) | PASS |
| 5 | Gain suffisant : proposition valide | `test_05` | PASS |
| 6 | Approbation : activation exacte | `test_06` | PASS |
| 7 | Refus : aucune restriction | `test_07` | PASS |
| 8 | Proposition expirée : approbation rejetée | `test_08` | PASS |
| 9 | Réponse à A après création de B : B intacte | `test_09_17` | PASS |
| 10 | Approbation en double ou divergente : rejet | `test_10`, `test_10b` (4 threads, une activation) | PASS |
| 11 | IA interdite pour les demandes à risque | `test_11_12` | PASS |
| 12 | Demande éligible : l'IA reste autorisée | `test_11_12`, `test_12b` | PASS |
| 13 | Masque métier sans IA : jamais réautorisée | `test_13` | PASS |
| 14 | Masque final vide : échec explicite | `test_14` | PASS |
| 15 | Expiration : retour au masque normal | `test_15` (à l'horloge, sans décision), `test_15b` (annulation sécurisée) | PASS |
| 16 | Exception de supervision : pas d'arrêt silencieux | `test_16`, `test_16b` | PASS |
| 17 | Propositions successives : pas de confusion | `test_09_17` | PASS |
| 18 | Rafraîchissement Streamlit : pas d'approbation accidentelle | `test_18` (3 rendus sans clic, puis 2 après) | PASS |

Tests supplémentaires :

| Test | Résultat |
|---|---|
| Bout en bout Streamlit sur la journée 9001 (approbation dans la page, restriction réelle, carte active, expiration, historique) | PASS |
| Panne du simulateur pendant l'exécution d'une décision (`ExecutionFailure`, journée FAILED, aucun doublon) | PASS |
| Configuration gelée inchangée | PASS |

**Comment la proposition est obtenue dans les tests.** Aucune proposition n'arrive avec le seuil gelé (§9). Les tests du
circuit d'approbation utilisent donc la journée DEV isolée 9001, dont la proposition est naturelle, avec un seul
changement de test : `g_min = 5`.
- PPO V3, le détecteur, le what-if, la règle des 60 %, les masques et le protocole sont les vrais.
- Rien n'est injecté.
- Les what-if, déterministes, sont mis en cache entre deux reconstructions de la journée (`tests/hil_days.py`).

**Tests adaptés, sans affaiblir ce qu'ils vérifient.** Ils dépendaient de propositions obtenues avec le stub
`FixedActionStub` sur la journée 9004. Avec le nouveau what-if, ce stub n'en produit plus : la branche restreinte
reste identique pour HUMAN et défavorable pour AI (−28, −7,5).
- `test_workforce_bugfix.py` : le fixture d'approbation et deux tests passent sur la proposition naturelle 9001.
  - La prudence est vérifiée sur le masque final.
  - L'assertion du test concurrent est renforcée (une seule réponse, une seule activation), car la réponse est
    maintenant appliquée immédiatement.
- `test_product.py` : `test_inbox_auto_answer_is_the_phase_f_manager` vérifiait l'**approbation automatique**, que la
  mission interdit. Il est remplacé par `test_inbox_unanswered_proposal_expires_and_is_never_approved`. Le test
  d'approbation et de refus vérifie désormais `expires_at`.
- `test_ozone.py`, `test_kpi_audit.py` : même proposition naturelle. Le parcours client montre que l'intervention a
  retiré l'IA.

## 9. Scénario seed 9001

La journée isolée a été retrouvée et restaurée (`product/hil_dev.py`) : dégradation IA sévère à partir de 09:00
pendant 600 min, `correct_multiplier` 0,05, `service_time_multiplier` 1,5. Il s'agit d'une surcharge de configuration
de cette journée seulement ; les scénarios existants sont inchangés.

**Avec la configuration gelée (`g_min = 10`) :**
- 12 alertes « taux d'échec IA », 12 simulations de 16 futurs, 12 recommandations KEEP_PPO, **aucune proposition** ;
- meilleur effet estimé +8,51 points (18:15, 75 % de futurs favorables) ;
- le serveur DEV démarre quand même et l'indique (`/dev-validation/info : natural_proposal = false`).

**Pourquoi le stash obtenait une proposition.** Le code du stash, exporté en lecture seule dans un dossier temporaire,
avec son propre script de recherche, donne Q041 à 18:16 : +13,85 points, 68,75 %.

| Code rejoué sur la seed 9001 | Effet à 18:15 | Proposition |
|---|---:|---|
| Stash d'origine | +13,85 | Q041 |
| Code actuel | +8,51 | aucune |
| Code actuel + formule `ai_failure_window` du stash | +8,51 | aucune |
| Code actuel + **seulement** le bug 3 restauré (observation précédente) | **+13,85** | **Q041 à 18:16** |

La différence vient donc entièrement du bug 3 : le what-if du stash partait d'un état du centre périmé.

**Chaîne complète avec le vrai PPO V3** (seuil de test `g_min = 5`) :

| Étape | Résultat |
|---|---|
| Proposition naturelle | Q022 à 13:30 : +6,31 points, 68,75 % des 16 futurs, restriction 30 min, expiration 13:35 |
| Approbation | Par `/live/manager` à 13:31 → `I-Q022`, 13:31–14:01 |
| Décisions sous intervention | 40, dont **33 avec l'IA retirée**. Dans ces 33 cas, PPO V3 choisissait l'IA sur le masque habituel ; il a choisi une autre action |
| IA exécutée | 5 fois, pour des demandes à faible risque, jamais sur une décision où elle était retirée |
| Expiration | 14:01 exactement, sans attendre une décision ; masque habituel ensuite |
| Interface | La même chaîne passe dans la page Streamlit (test de bout en bout) |

Ce scénario repose sur un seuil de test. Avec le seuil gelé, il ne produit pas de proposition.

## 10. Revalidation DEV Phase F

Les 90 journées DEV du dashboard (seeds 9010–9099) ont été rejouées avec le vrai checkpoint et le superviseur gelé.
Le passage se fait par `LiveOperations`, comme dans le dashboard (pas d'une minute simulée), avec un responsable qui
répond à chaque proposition dès qu'elle s'affiche. Les données TEST n'ont pas été utilisées.

**Configuration gelée.** Aucune proposition n'arrive, donc les variantes « approuver », « refuser » et « pas de
réponse » sont identiques par construction.

| Mesure (90 journées) | Après les 6 bugs (avant le HITL) | Après la réintégration du HITL |
|---|---:|---:|
| Alertes | 89 | 90 |
| Recommandations calculées (16 futurs) | 89 | 90 |
| Propositions | 3 (9025, 9033, 9049) | **0** |
| Interventions (prudence) | 3 × RulePolicy, approuvées automatiquement | 0 |
| Journées aux actions identiques | — | 87/90 |
| Incohérences de masque, échecs de routage, échecs de supervision | 0 / 0 / 0 | 0 / 0 / 0 |

Les 3 journées qui changent (9025, 9033, 9049, toutes WORST_DAY) sont exactement celles dont la proposition disparaît.
Avant, le responsable simulé l'approuvait automatiquement et RulePolicy orientait les demandes pendant 30 min.
Maintenant, PPO V3 continue. Leurs KPI retrouvent les valeurs sans intervention :

| Journée | Résolution | Abandon |
|---|---|---|
| 9025 | — | 8,80 → 8,71 % |
| 9033 | 83,08 → 83,27 % | 10,55 → 10,18 % |
| 9049 | 87,68 → 88,12 % | 5,90 → 5,46 % |

L'alerte de plus (61 alertes « échec IA » au lieu de 60) vient de la prudence disparue, qui ne suspend plus la
détection. Ces changements viennent du what-if, qui évalue maintenant la restriction de l'IA et non plus RulePolicy,
et de la suppression de l'approbation automatique.

**Pourquoi aucune proposition.** Sur les 90 alertes :
- l'effet estimé de la restriction va de −155,9 à +4,8 points, médiane −36,0 ;
- 8 alertes ont un effet positif, 2 seulement avec ≥ 60 % de futurs favorables (+2,34 et +4,12) ;
- même avec `g_min = 0`, il n'y aurait que 2 propositions.

**Analyse de sensibilité DEV** (mesure seulement : `g_min = 0`, approuver ou refuser chaque proposition, comparaison
appariée) :

| Journée | Intervention | Décisions sous intervention | IA retirée | Résolution | Abandon | IA | Échecs IA | Charge humaine | Rappels |
|---|---|---:|---:|---|---|---|---|---|---|
| 9020 Ramadan | Q024, 14:06–14:36 | 19 | 12 | 95,26 → 95,53 % | = | 71,2 → 70,0 % | 183 → 179 | +51 min | 19 → 20 |
| 9046 Dégradation IA | Q038, 17:32–18:02 | 30 | 21 | 95,08 → 94,82 % | 0,39 → 0,52 % | 69,5 → 67,1 % | 215 → 206 | +51 min | 14 → 24 |

Sur ces deux interventions :
- 2 activations et 2 expirations à l'heure prévue ;
- 49 décisions sous intervention, 33 avec l'IA retirée, **0 exécution de l'IA retirée** ;
- toutes les décisions prises par PPO V3, aucun échec.

Le refus laisse les 90 journées strictement identiques à la variante sans proposition.

**Cohérence et régressions.**
- Les interventions respectent la règle de prudence : l'IA n'est retirée que pour des demandes à risque et reste
  utilisée pour les autres.
- Aucune régression technique.
- Comportement inattendu : aucun, hormis l'absence totale de proposition au seuil gelé.

**Faut-il recalibrer ?** Oui, mais ce n'est pas qu'une affaire de seuil.
- `g_min = 10` a été choisi en Phase F pour une autre intervention (RulePolicy) et avec les bugs 3 et 5.
- Pour l'intervention actuelle, même `g_min = 0` ne produit que 2 propositions, avec un effet réel faible et de signe
  variable :
  - moins d'échecs IA ;
  - plus de charge humaine et de rappels ;
  - résolution +0,27 point ou −0,26 point selon la journée.
- Le stash, avec une approbation contrôlée, observait déjà plus d'attente, de charge et d'abandons, surtout en
  WORST_DAY.

**Rien n'a été recalibré.** Méthode proposée, à valider avant toute mise en œuvre :
1. Préenregistrer le protocole (grille, métriques, règle de décision) avant tout rejeu.
2. Utiliser des seeds DEV dédiées, séparées en un jeu de calibration et un jeu de confirmation, hors seeds TEST
   (2000–2999, 3500–3769, 4000–4089) et hors seeds DEV V3 (12000–12079). Les 90 journées du dashboard servent seulement
   au contrôle.
3. Grille des candidats :
   - restriction : score 0,80 ou 0,90, et/ou HUMAN réservé aux demandes sensibles ;
   - durée : 15 ou 30 min (le what-if évaluant la durée proposée) ;
   - `g_min` : 0, 2, 5 ou 10 ;
   - confiance : share60 ou t80.
4. Rejeux appariés « approuver » contre « refuser », avec la même seed.
   - Critère principal : la reward du jumeau.
   - Garde-fous : abandon, résolution, charge humaine.
5. Ne retenir un candidat que si l'effet est positif avec un intervalle excluant 0 sur la calibration, puis confirmé
   sur le jeu séparé.
6. Faire valider le choix par l'équipe avant de changer `selection.json`.

## 11. Problèmes restants

1. **Pas de proposition en conditions gelées.** Le HITL ne s'active jamais sur les journées DEV : décision de
   calibration ou de conception (§10).
2. **Délai de réponse court.** Une proposition expire au bout de 5 min simulées, soit environ 15 s réelles à la vitesse
   du dashboard. C'est la valeur gelée, non modifiée ; le bouton Pause permet de lire la carte.
3. **Le Lab garde l'ancienne prudence.** `/sessions/...`, non affiché par le dashboard, utilise toujours la prudence
   RulePolicy Phase F (`prudence="rule"`) et l'ancien format de réponse. Une substitution y reste impossible (bug 2,
   protection du cœur).
4. **Choix 15 / 30 min non repris.** Le stash le proposait ; il n'est pas réintégré parce qu'aucun what-if ne l'évalue.
   Il pourra être réintroduit sous la forme de deux propositions distinctes, chacune évaluée.
5. **Formule `ai_failure_window` non intégrée.** Elle est à évaluer à part ; elle est sans effet sur la journée 9001.
6. **Limite d'AppTest.** AppTest ne gère pas `st.rerun(scope="fragment")` après un clic. Le test vérifie que c'est la
   seule erreur possible ; dans un navigateur, le clic s'exécute dans le fragment.
7. **Redémarrer le dashboard.** Celui lancé à 16:51 tourne sur l'ancien code : il faut le redémarrer.

## 12. Verdict

Le HITL est **réintégré, cohérent avec les six corrections et sécurisé** :
- une approbation ne peut viser que la proposition affichée, une seule fois et avant son échéance ;
- elle restreint réellement les actions de PPO V3, sans jamais réautoriser une action interdite ;
- la restriction expire d'elle-même ;
- refus et expiration n'appliquent rien.

La démonstration de bout en bout, avec le vrai PPO V3 et une proposition naturelle, est faite sur la journée DEV
isolée **avec un seuil de gain de test**. **Avec la configuration gelée, le superviseur ne propose jamais
l'intervention sur les données DEV**, parce que son what-if l'estime défavorable. Le système est démontrable, mais son
déclenchement opérationnel dépend d'une recalibration à valider (§10).

| Fonctionnalité | État | Preuve |
|---|---|---|
| Détection des anomalies | PASS | `test_01`–`test_03` ; 90 alertes sur 90 journées DEV ; debounce par indicateur (bug 5, 51/51) |
| Simulation contrefactuelle | PASS | `test_03` (16 futurs par alerte) ; branche B = restriction réellement approuvable ; 90 évaluations DEV |
| Création de proposition | PASS (mécanisme) — aucune au seuil gelé | `test_05`, `test_09_17` (propositions naturelles, `g_min` de test) ; `test_04b` et rejeu DEV : 0 au seuil gelé |
| Approbation sécurisée | PASS | `test_06`, `test_08`, `test_10`, `test_10b`, `test_18` ; bug 2 (51/51) |
| Refus | PASS | `test_07` ; sensibilité DEV : refus = sans proposition sur 90/90 journées |
| Restriction réelle des actions IA | PASS | 9001 : 33/40 décisions modifiées ; DEV `g_min = 0` : 33/49 ; 0 IA retirée exécutée ; `test_11_12`–`test_14` |
| Expiration automatique | PASS | `test_15` (à l'horloge), 9001 à 14:01 ; DEV 2/2 à l'heure prévue ; `test_08` (proposition expirée) |
| PPO V3 préservé | PASS | Checkpoint SHA-256 inchangé, 43 entrées et encodeur non modifiés ; Phase F 41/41 ; tests unitaires 67/67 ; décisions toutes par PPO V3 |
| Six bugs toujours corrigés | PASS | `test_workforce_bugfix.py` 51/51 ; suite démo 186/186 |
| Tests de bout en bout | PASS (seuil de test) — NOT TESTED au seuil gelé, faute de proposition | `test_end_to_end_isolated_dev_day_in_streamlit` ; API, PPO V3 réel, Digital Twin |
