# Workforce Manager : diagnostic, correction et validation de six défauts

Date : 4 novembre 2026.

Code de départ : branche `v3-dashboard`, commit `db6d9af`, plus les changements locaux non commités de l'audit des KPI.
Ces changements ont été sauvegardés au préalable dans `C:\Users\bouda\Desktop\PI2\backup_avant_bugfix_2026-11-04\`.

Aucun commit et aucun push n'ont été faits.

**Non modifié :**
- PPO V3 Risk-Aware : checkpoint, 43 entrées, poids, entraînement ;
- reward, baselines, scénarios ;
- seuils numériques du superviseur ;
- formules des KPI ;
- données historiques ;
- design, onglets et organisation du dashboard.

**Données utilisées.** Uniquement des seeds de démonstration DEV (9004, 9010, 9015, et 9010-9099 pour les rejeux).
Aucune donnée TEST protégée n'a été consultée.

**Méthode.**
1. Un test de reproduction a été écrit **avant** chaque correction : `demo/tests/test_workforce_bugfix.py`, 51 tests.
2. Ces tests ont été exécutés sur une **copie figée du code d'origine**, puis sur le code corrigé.
3. Les 90 journées DEV de démonstration ont été rejouées avec le vrai checkpoint PPO V3, avant et après correction.
4. Les effets du correctif 3 et du correctif 5 ont été isolés par deux rejeux de contrôle, chacun avec un seul de ces
   deux correctifs annulé.

## A. Diagnostic initial

| Bug | Présent avant correction ? | Cause exacte | Reproduction (sur le code d'origine) |
|---|---|---|---|
| 1. Exception : routage et horloge arrêtés | **Oui** | `WorkforceManagerAgent.route()` appelait `_poll_manager`, `_check_prudence_end` et `_supervise` hors de toute protection. `self.fallback.predict(...)` n'était pas protégé. Dans `LiveOperations._run()`, aucun `try` : une exception tuait le thread d'horloge, alors que FastAPI continuait à répondre. Aucun état FAILED ni surveillance de progression. | Panne injectée dans `tools.get_kpis` : `RuntimeError` remonte de `route()` et le routage s'arrête. Secours en panne : exception brute. API : aucun état de santé (`KeyError: 'sante'`). |
| 2. Approbation appliquée à la mauvaise proposition | **Oui** | `POST /live/manager` ne recevait que `{"decision"}`. `LiveOperations.respond()` l'appliquait à la proposition en attente **au moment du clic**. `agent._poll_manager()` appliquait toute réponse sans comparer son `request_id` à la proposition en attente. | Réponse sans identifiant acceptée (200). Une réponse adressée à une autre proposition (Q000) a été appliquée à la proposition en attente Q011 (`pending_request` remis à `None`). |
| 3. Superviseur sur une observation ancienne | **Oui** | `_supervise()` s'exécutait avant `memory.add_decision()`, seul endroit où `last_percept` était mis à jour. `get_kpis`, `forecast` et `observable_snapshot` lisaient donc l'état du centre de la décision **précédente**. | Journée 9015 : le superviseur a lu une occupation de 11,84 au lieu de 15,12 (valeur de l'instant du contrôle). |
| 4. Action interdite malgré `mask_mismatch` | **Oui** | `GuardrailManager.check_mask()` se contentait de compter l'incohérence entre le masque du simulateur et le masque métier recalculé. L'action restait celle validée contre le seul masque du simulateur. Le repli `safe_action` renvoyait HUMAN sans vérifier qu'HUMAN était autorisé. | Masque métier interdisant AI : AI exécutée quand même, par la politique de test, par le secours et pendant la prudence. Masque effectif vide : aucune erreur. |
| 5. Alertes de types différents confondues | **Oui** | `EmergencyDetector` n'avait qu'un compteur `streak`, commun à tous les déclencheurs, alors que la spécification dit « *a trigger must hold on k_debounce consecutive supervision cycles* » (`docs/phase_f_spec.md:286`). Le dashboard annonce de même « 2 contrôles de suite » par indicateur. | Avec `debounce = 2` : IA puis abandon déclenchent une alerte ABANDONMENT ; IA, puis abandon, puis IA déclenchent une alerte. |
| 6. Configuration invalide acceptée | **Oui** | `SupervisionConfig.__post_init__` ne vérifiait que le profil, `debounce`, `k_futures` et `d_minutes`. Avec `cadence_minutes = 0`, la boucle `while self.next_supervision <= now: next_supervision += cadence` ne termine jamais. | Les 20 configurations invalides testées (cadence nulle, négative, NaN ou infinie, fenêtre nulle, horizon invalide, seuils hors bornes…) sont toutes acceptées. Une simulation démarre avec `cadence_minutes = 0`. |

**Preuve avant / après.** Le fichier de tests final a été exécuté sur la copie figée du code d'origine :
**7 réussis, 44 échoués**. Les 7 qui réussissent sont attendus :
- **comportements déjà corrects** : repli quand PPO est en panne, refus d'une action masquée par le simulateur lui-même,
  configuration actuelle valide ;
- **deux alertes IA consécutives, et le cooldown** : ils déclenchaient déjà correctement ;
- **deux garde-fous de test.**

Sur le code corrigé : **51 réussis, 0 échec**.

**Dépendances entre corrections :**
- **1 et 4 partagent le même point d'arrêt explicite** (`RoutingFailure`) : secours en panne, ou masque effectif vide.
- **3 conditionne le contrôle de fraîcheur** utilisé pour signaler une erreur de supervision (1).
- **5 et 3 modifient tous deux les alertes du superviseur.** Leurs effets ont été séparés (§D).

## B. Corrections réalisées

### Bug 1 — Exceptions, routage et horloge

**Fichiers modifiés :**
- `src/callverse_workforce/agent/workforce_manager.py` : `route()` (l. 139), `_fallback_action()` (l. 194),
  `_routing_failed()` (l. 205), `_supervision_failed()` (l. 210), `status()` ;
- `src/callverse_workforce/agent/guardrails.py` : `RoutingFailure` (l. 14) ;
- `demo/product/live.py` : `LiveDay.step()` (l. 169), `LiveOperations.tick()` (l. 339), `_fail()` (l. 369),
  `health()` (l. 375), `_run()` (l. 497), `phase()`, `state()`, `STALL_SECONDS` (l. 48) ;
- `demo/product/server.py` : `sante` dans `/biz/overview` ;
- `demo/dashboard/metier/ozone.py` : messages dans « À surveiller », état « Simulation interrompue (erreur) ».

**Le correctif :**
- **Supervision isolée.** La supervision (réponse du responsable, fin de prudence, contrôle) est enveloppée dans sa propre
  frontière. Une erreur est enregistrée (`SupervisionFailure`) et visible : `status()["supervision"]` et
  `sante.superviseur_degrade`.
  - Le routage continue avec la politique active.
  - Une analyse interrompue est abandonnée : retour à PPO, avec cooldown.
- **PPO protégé.** Une erreur PPO bascule, comme avant, vers le secours configuré (`fallback_policy`, RulePolicy).
  C'est le seul secours autorisé.
- **Secours protégé séparément.** Si le secours lève une exception ou renvoie une action hors du masque effectif, une
  **`RoutingFailure`** est levée.
  - Aucune action n'est choisie arbitrairement : l'ancien repli implicite vers HUMAN est supprimé.
  - Rien n'est exécuté ni enregistré comme décidé ; l'incident est tracé (`RoutingFailure`, `executed=False`).
- **Horloge.** `tick()` capture toute erreur de la journée, la journalise avec sa trace et passe la journée en
  **FAILED**.
  - `_run()` est protégé à son tour : le thread d'horloge ne meurt plus.
  - Une journée FAILED ne reprend jamais, même après `/live/resume`, ce qui empêche toute décision rejouée ou dupliquée.
    Seul le démarrage d'une nouvelle journée la remplace.
- **Alignement des données.** Le percept du point de décision qui a échoué est déplacé dans `failed_percepts`. Les vues
  métier gardent ainsi leur alignement 1 pour 1 entre percepts et décisions : ce défaut secondaire, révélé par les tests,
  faisait planter `/biz/overview` après un échec.
- **États exposés.** `health()` renvoie IDLE, RUNNING, PAUSED, COMPLETED ou FAILED, ainsi que :
  - `horloge_active` (thread vivant) ;
  - `progression_bloquee` : une journée RUNNING dont l'heure simulée n'a pas bougé depuis 15 s.

**Pourquoi c'est sûr :**
- Le chemin nominal est inchangé : mêmes appels, même ordre pour PPO.
- Aucune exception n'est avalée sans trace ni état visible.
- L'arrêt de la journée est préféré à une action non vérifiée.

**Tests** (8) :
- exception du superviseur ;
- exception PPO ;
- exception du secours ;
- PPO et secours en panne simultanément, avec l'état FAILED exposé par l'API et aucun doublon après reprise ;
- exception de l'horloge, avec l'API disponible ;
- horloge bloquée ;
- cohérence des états RUNNING, PAUSED et COMPLETED.

L'absence d'action interdite et de décision exécutée deux fois est vérifiée dans ces tests, à partir du journal brut du
simulateur.

**Résultat :**
- **Avant** : 7 sur 8 échouent ; seul le test de panne PPO passait déjà.
- **Après** : 8 sur 8 passent.

### Bug 2 — Approbation Human-in-the-Loop

**Fichiers modifiés :**
- `demo/product/server.py` : modèle `Answer` (l. 52), `live_manager()` (l. 96) ;
- `demo/product/live.py` :
  - `ProposalNotFound` et `ProposalConflict` (l. 76-80) ;
  - `InboxManager.version()` et `respond()` (l. 101-106) ;
  - `LiveDay.card()`, qui ajoute `run_id` et `version` ;
  - `LiveOperations.respond()` (l. 460) ;
- `src/callverse_workforce/agent/workforce_manager.py` : `_poll_manager()` (l. 235) ;
- `src/callverse_workforce/agent/manager.py` : `ExternalManager.respond()` ;
- `demo/dashboard/metier/ozone.py` : `repondre()` (l. 309) et les boutons Approuver / Refuser.

**Le protocole :**
- **Corps obligatoire** : `{run_id, request_id, decision, expected_version}`.
  - `run_id` est l'identifiant de la journée simulée (`DemoSession.id`).
  - La version d'une proposition vaut 1 tant qu'elle attend, 2 une fois qu'elle a reçu une réponse.
- **Vérifications** faites dans l'ordre, sous le verrou de l'horloge, donc **atomiques** avec l'écriture de la réponse :

  | Vérification | Code de refus |
  |---|---|
  | Même simulation | 409 |
  | Proposition existante (sinon : inconnue, ou pas encore émise) | 404 |
  | Proposition non expirée : heure simulée inférieure à l'envoi + 5 min | 409 |
  | Pas déjà traitée | 409 |
  | Version attendue égale à la version courante | 409 |
  | Proposition encore en attente dans l'agent | 409 |
  | Décision valide | 422 |

- **Cœur de l'agent.** `_poll_manager()` n'applique une réponse que si :
  - elle porte le `request_id` de la proposition en attente ;
  - elle n'est pas antérieure à l'envoi ;
  - elle n'est pas dans le futur ;
  - sa décision est connue.

  Sinon, elle est tracée (`ManagerResponseRejected`) et la proposition continue d'attendre sa propre réponse.
- **Traçabilité.** `PrudencePeriod` enregistre le `request_id` approuvé.
- **Dashboard.** Il transmet les identifiants de la proposition **affichée** et montre le refus du service. Une réponse
  n'est jamais reportée sur la proposition suivante.

**Pourquoi c'est sûr :**
- La vérification est faite à deux niveaux, l'API et le cœur de l'agent.
- La lecture et l'écriture se font sous un même verrou.
- Rien n'est substitué en cas de doute.

**Tests** (8) :
- approbation valide, avec vérification que la restriction appliquée est celle de la proposition approuvée ;
- refus valide ;
- doublon ;
- proposition expirée ;
- réponse à A après la création de B (jour 9004 : A = Q011 expire, B = Q019) ;
- mauvais `run_id`, mauvais `request_id`, version future ou passée, décision inconnue, corps sans identifiants ;
- 4 approbations concurrentes : exactement 1 appliquée ;
- cœur de l'agent : réponse destinée à une autre proposition.

**Résultat :**
- **Avant** : 8 sur 8 échouent.
- **Après** : 8 sur 8 passent.

### Bug 3 — Observation du superviseur

**Fichiers modifiés :**
- `src/callverse_workforce/agent/memory.py` : `observe_percept()` (l. 94) ; `add_decision()` l'appelle, sans effet si
  l'observation est déjà enregistrée ;
- `workforce_manager.py` : `route()` enregistre l'observation **avant** la supervision ; `_supervise()` refuse une
  observation périmée et horodate l'instantané (`observation_t`) ;
- `tools.py` : `get_kpis()` renvoie `observation_t`.

**Le correctif :**
- L'enregistrement de l'observation est séparé de celui de la décision.
- Le superviseur lit l'état du centre à l'instant du contrôle.
- Si l'horodatage de l'observation lue diffère de l'instant du contrôle, le contrôle échoue explicitement : c'est une
  `SupervisionFailure`, jamais une analyse silencieuse d'un état périmé.
- Les 43 entrées de PPO sont inchangées : le `StateBuilder` lit toujours le percept courant.

**Tests** (2) :
- sur la journée 9015 (variations brutales de la file et des effectifs), chaque contrôle lit l'observation de son
  instant, et la file et l'occupation lues sont celles de l'instant du contrôle ;
- un garde-fou vérifie que l'observation précédente différait réellement sur certains contrôles.

Il n'y a pas de test séparé pour une « période sans arrivée » : le superviseur ne contrôle qu'à une décision de routage,
donc toujours sur l'observation de cette décision. C'est vérifié dans le test de cadence de `test_kpi_audit.py`.

**Résultat :**
- **Avant** : échec (11,84 lu au lieu de 15,12).
- **Après** : réussi.

### Bug 4 — Masque effectif

**Fichiers modifiés :**
- `guardrails.py` : `effective_mask()` (l. 38), et `validate()` qui reçoit le masque effectif ;
- `ppo_engine.py` : `decide()`, qui transmet le masque effectif à la politique ;
- `workforce_manager.py` : `_effective_mask()` (l. 177), utilisé par PPO, le secours et la prudence.

**Inventaire des masques :**

| Masque | Origine | Rôle |
|---|---|---|
| Masque du simulateur (`DecisionPoint.action_mask`, puis `Percept.action_mask`) | calculé par le Digital Twin | revérifié par `DigitalTwin.apply_decision()` au moment de l'exécution : `InvalidActionError` si l'action est masquée |
| Masque des règles métier | recalculé par l'agent : `MaskProvider`, `compute_action_mask` | — |

**Le masque qui fait autorité** est l'**intersection** des deux masques. C'est une stratégie conservatrice : une action
n'est autorisée que si les deux masques l'autorisent.
- **Contradiction** : elle est tracée (`MaskMismatch`, avec les deux masques et le masque effectif) et l'intersection
  s'applique.
- **Masque métier non calculable, ou masque effectif vide** : `RoutingFailure`, rien n'est exécuté.
- **Action finale** : elle est toujours validée contre le masque effectif, pour PPO, le secours et la prudence.
- **PPO** reçoit le masque effectif pour son argmax masqué. Sans contradiction, c'est **le même objet** qu'avant : les
  décisions sont inchangées.

**Restriction Human-in-the-Loop.** Dans la version actuelle, l'intervention humaine est l'approbation de la **règle de
prudence** (RulePolicy pendant 30 min) ; elle n'est pas un masque. La restriction « IA interdite » sous forme de masque
n'existe que dans le travail mis de côté (`stash@{0}`, `agent/intervention.py`). Si ce travail est réintégré, cette
restriction devra entrer dans `_effective_mask()` comme un troisième terme de l'intersection.

**Tests** (6) :
- AI autorisée par un masque et interdite par l'autre ;
- une seule action autorisée, avec le vrai PPO V3 ;
- masque effectif vide ;
- secours avec masque restrictif ;
- prudence approuvée avec masque restrictif ;
- refus par le simulateur d'une action masquée au moment de l'exécution (changement de masque entre observation et
  exécution).

**Résultat :**
- **Avant** : 5 sur 6 échouent ; le refus par le simulateur passait déjà.
- **Après** : 6 sur 6 passent.

### Bug 5 — Debounce par indicateur

**Fichier modifié :** `src/callverse_workforce/agent/emergency.py`, `EmergencyDetector` (l. 36), `detect()` (l. 53).

**Le correctif :**
- Un compteur par déclencheur (`AI_FAILURE_RATE`, `ABANDONMENT`, `QUEUE_GROWTH`). Chaque compteur est remis à zéro dès
  que **sa** condition disparaît.
- Une alerte n'est émise que lorsqu'**un même** indicateur a tenu `debounce` contrôles consécutifs.
- Si plusieurs indicateurs l'atteignent au même contrôle, l'ordre de priorité `TRIGGER_ORDER` existant décide.
- Le cooldown (`eligible=False`) remet tous les compteurs à zéro, comme avant.
- Les seuils sont inchangés.
- Avec `debounce = 1`, le comportement est identique à l'ancien.

**Changement de comportement documenté.** C'est la règle de la spécification qui s'applique désormais. Or la
configuration Phase F (`debounce = 2`) avait été **sélectionnée sur DEV avec l'ancienne implémentation**. Les résultats
Phase F publiés ne sont donc plus automatiquement représentatifs du superviseur corrigé (voir §D).

**Tests** (7) :
- deux alertes IA consécutives ;
- IA puis abandon ;
- abandon puis IA ;
- deux alertes simultanées ;
- disparition puis réapparition ;
- cooldown ;
- absence de déclenchement prématuré.

**Résultat :**
- **Avant** : 4 sur 7 échouent.
- **Après** : 7 sur 7 passent.

### Bug 6 — Validation de la configuration

**Fichier modifié :** `src/callverse_workforce/agent/config.py`, `SupervisionConfig.__post_init__()` (l. 45).

**Le correctif :** toutes les valeurs numériques doivent être finies, et une configuration invalide lève une
`ValueError` qui nomme chaque champ en cause.

| Champs | Règle |
|---|---|
| Cadence, fenêtre, horizon, D, retour à la moyenne | strictement positifs |
| Cooldown, délai d'approbation | positifs ou nuls |
| Seuils `t_ai`, `t_ab` | dans [0, 1] ; `t_q` ≥ 0 |
| `f_ref` | dans [0, 1[ |
| `m_lo` | dans ]0, 1] |
| Valeurs entières | entières et bornées |
| Compatibilité des durées | la fenêtre KPI couvre au moins la cadence ; délai d'approbation + D ≤ horizon du what-if |

L'erreur est levée à la construction de la configuration, donc **avant** le démarrage d'une simulation : `DemoSession`
la construit dans `frozen_inputs()`. La configuration figée actuelle (`selection.json`), les valeurs par défaut et
toutes celles des tests Phase F restent valides.

**Tests** (22) :
- 20 configurations invalides ;
- la configuration actuelle et les valeurs par défaut ;
- le refus avant le démarrage d'une `LiveDay`.

**Résultat :**
- **Avant** : 21 sur 22 échouent ; seule la configuration actuelle valide passait.
- **Après** : 22 sur 22 passent.

### Tests existants adaptés au nouveau contrat d'approbation

Ces tests vérifient les mêmes comportements, avec le nouveau protocole :
- `demo/tests/test_product.py::test_inbox_answer_by_the_manager` envoie maintenant les identifiants ; une réponse à une
  proposition non émise est refusée (404, au lieu de 409 « rien en attente ») ;
- `demo/tests/test_kpi_audit.py::test_human_in_the_loop_intervention_is_counted_but_never_attributed_to_ppo`.

## C. Résultats des tests

| Suite | Exécutés | Réussis | Échoués | Nature |
|---|---|---|---|---|
| `demo/tests/test_workforce_bugfix.py` sur le **code d'origine** (copie figée) | 51 | 7 | 44 | preuve de reproduction |
| `demo/tests/test_workforce_bugfix.py` sur le code corrigé | 51 | 51 | 0 | non-régression |
| `demo/tests` complète (dashboard AppTest, API FastAPI, KPI, PPO V3 réel, superviseur, HIL, archives) | 162 | 162 | 0 | intégration |
| `tests/integration/test_phase_f_agent.py` (suite de référence de l'agent Phase F) | 41 | 41 | 0 | intégration |
| `tests/integration/test_v2_headroom.py` (utilise `WorkforceManagerAgent`) | 67 | 67 | 0 | intégration |
| Rejeu des 90 journées DEV (9010-9099), avant et après | 90 + 90 | — | — | non-régression comportementale (§D) |
| Rejeux de contrôle : un seul des correctifs 3 et 5 actif | 90 + 90 | — | — | attribution des effets (§D) |

**Tests réels et tests avec injection :**
- **Réels** : tous les tests utilisent le vrai Digital Twin SimPy et, sauf exceptions ci-dessous, le vrai checkpoint
  PPO V3.
- **Injections** : des pannes explicites (une méthode remplacée par une fonction qui lève une exception) et un masque
  métier remplacé pour forcer une contradiction.
- **Politique factice** : `FixedActionStub` sert pour le circuit d'approbation, que PPO V3 ne déclenche jamais sur les
  jours de démonstration, et pour forcer une action interdite.
- **Tests unitaires purs** : le debounce et la configuration sont testés sur des KPI fabriqués à la main.

**Tests non exécutés :**
- **Scénario HIL seed 9001.** Il dépend du travail mis de côté (`stash@{0}` : `scripts/find_hil_dev_scenario.py`,
  `demo/product/hil_dev_server.py`, `agent/intervention.py`), qui ne fait pas partie de la version actuelle. Il est
  donc **NOT TESTED**. Le circuit Human-in-the-Loop actuel a été testé sur la journée 9004, cellule 2.
- **Reste de `tests/`.** Les autres fichiers de `tests/` (simulateur, baselines, expériences) ne touchent pas l'agent ;
  ils n'ont pas été relancés.

**Données préservées :**
- **Archives.** Les fichiers de `demo/archive/historique/` n'ont été ni lus ni écrits par les tests. Ceux modifiés le
  4 novembre (16:27 et 16:55) l'ont été par le dashboard de l'utilisateur, lancé à 16:51.
- **KPI.** Leurs définitions sont inchangées : les 14 tests d'audit des KPI passent.

## D. Impact métier

Les 90 journées DEV de démonstration ont été rejouées avant et après correction : mêmes seeds, même checkpoint
PPO V3, superviseur Phase F et responsable simulé. Les 8 familles sont couvertes, dont NORMAL, AI_DEGRADATION,
HUMAN_SHORTAGE, DEMAND_SHOCK et WORST_DAY.

| | Avant | Après |
|---|---|---|
| Journées à la suite d'actions identique | — | **86 / 90** |
| Alertes du superviseur | 104 | **89** |
| Propositions au responsable | 1 (9089) | **3** (9025, 9033, 9049) |
| Changements d'état du superviseur | 210 | 184 |
| Incohérences de masque | 0 | 0 |
| Contrôles du superviseur | 4 403 | 4 403 |

**Attribution, par les rejeux de contrôle :**

| Correctif actif seul | Alertes | Propositions | Journées aux actions modifiées |
|---|---|---|---|
| 5 (debounce par indicateur) | 92 | 1, inchangée | 0 |
| 3 (observation courante) | 99 | 1, déplacée de 9089 à 9049 | 2 |
| 3 et 5 | 89 | 3 | 4 |

**Corrections sans effet sur ces journées : 1, 2, 4 et 6.** Il n'y a eu ni panne, ni incohérence de masque, ni
configuration invalide.

**Ce qui change, et ce qui ne change pas :**
- **Décisions de PPO.** Le modèle et ses entrées sont inchangés : à entrée égale, il décide pareil. 86 journées sont
  identiques décision par décision. Sur les 4 journées WORST_DAY qui diffèrent, la divergence vient uniquement des
  périodes de règle de prudence approuvées, qui modifient ensuite la trajectoire du centre.
- **Actions autorisées.** Elles ne changent que s'il y a une contradiction de masques ; il n'y en a eu aucune.
- **Alertes du superviseur.** Elles changent sur 34 journées :
  - correctif 5 : moins d'alertes, puisque deux indicateurs différents ne s'additionnent plus ;
  - correctif 3 : des alertes apparaissent, disparaissent ou se décalent, puisque la file, son évolution et l'occupation
    lues sont désormais celles de l'instant du contrôle.
- **Propositions Human-in-the-Loop.** Il y en a 3 au lieu de 1 :
  - 9025 et 9033 en apparaissent ;
  - celle de 9089 disparaît ;
  - celle de 9049 apparaît avec le correctif 3 seul.
- **KPI observés.** Ils ne changent que sur ces 4 journées, et faiblement :

  | Journée | Taux de résolution | Taux d'abandon |
  |---|---|---|
  | 9025 | 84,68 % → 84,68 % | 8,72 % → 8,80 % |
  | 9033 | 83,27 % → 83,08 % | 10,18 % → 10,55 % |
  | 9049 | 88,12 % → 87,68 % | 5,46 % → 5,90 % |
  | 9089 | 86,87 % → 87,34 % | 7,45 % → 6,98 % |

  Ce sont des effets du superviseur, pas des différences dues à l'aléatoire : le rejeu est déterministe et les 86 autres
  journées sont identiques bit à bit. Les formules des KPI n'ont pas changé.

**À réévaluer scientifiquement.** La configuration du superviseur (`debounce = 2`, seuils, `g_min`…) a été sélectionnée
en Phase F DEV avec l'ancien debounce et l'ancienne observation. Les verdicts Phase F, et les chiffres cités jusqu'ici
(104 alertes et 1 proposition sur 90 journées), décrivent l'ancien comportement. Il faut donc :
- rejouer le protocole Phase F DEV avec le superviseur corrigé avant toute nouvelle conclusion ;
- ne pas présenter les anciens résultats comme ceux du superviseur corrigé.

Les seuils n'ont pas été retouchés pour retrouver les anciens chiffres.

## E. Verdict final

| Bug | Corrigé | Test de reproduction | Test d'intégration | Risque restant |
|---|---|---|---|---|
| 1. Exceptions et horloge | Oui | PASS (avant : FAIL) | PASS (API `/live/state`, `/biz/overview` ; journée réelle ; thread d'horloge) | Une erreur **pendant l'exécution** par le simulateur, après l'enregistrement de la décision par l'agent, laisse un `DecisionRecord` sans exécution. La journée passe en FAILED (terminal, visible), mais ce cas n'a pas de test dédié. |
| 2. Approbation de la mauvaise proposition | Oui | PASS (avant : FAIL) | PASS (API, dashboard AppTest « Approuver », 4 réponses concurrentes) | L'API du Lab (`/sessions/{sid}/manager`, non affichée par le dashboard) garde son ancien corps `{decision}`. La substitution y est impossible, car sa journée est figée tant qu'une proposition attend, et le cœur de l'agent rejette désormais une réponse étrangère. |
| 3. Observation ancienne | Oui | PASS (avant : FAIL) | PASS (journée 9015 réelle, rejeux) | Changement de comportement du superviseur (§D) : réévaluation scientifique nécessaire. |
| 4. Action interdite malgré le mismatch | Oui | PASS (avant : FAIL) | PASS (PPO V3 réel, secours, prudence, simulateur) | La restriction HIL sous forme de masque (`stash@{0}`) n'est pas dans la version actuelle : NOT TESTED. Elle sera à intégrer dans le masque effectif si ce travail revient. |
| 5. Alertes confondues | Oui | PASS (avant : FAIL) | PASS (rejeux : 104 → 92 alertes avec ce seul correctif) | La configuration Phase F a été choisie avec l'ancienne règle : à revalider sur DEV. |
| 6. Configuration invalide | Oui | PASS (avant : FAIL) | PASS (refus avant le démarrage d'une `LiveDay`) | Les bornes de compatibilité ajoutées sont des choix techniques documentés. Toutes les configurations Phase F existantes restent valides. |

**Verdict.** Les six défauts étaient présents. Ils sont corrigés et vérifiés par des tests qui échouaient avant et
passent après, sur la pile réelle. Les corrections 3 et 5 modifient le comportement du superviseur sur les journées DEV.
Cet effet est mesuré et documenté, et il impose une réévaluation de la configuration Phase F avant toute conclusion
scientifique.

**Action requise.** Le dashboard lancé à 16:51 a chargé le code pendant les corrections. Il faut le redémarrer
(`demo\run_dashboard.ps1`) pour utiliser la version corrigée.
