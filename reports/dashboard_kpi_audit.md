# Audit technique des KPI du dashboard Ozone Voyages

Date : 4 novembre 2026.

Code audité : branche `v3-dashboard`, commit `db6d9af` (travail de Sahar), plus trois retouches d'affichage non commitées
faites le même jour à la demande de l'utilisateur :
- « Politique active » retirée de l'en-tête ;
- notes « état observé à HH:MM » retirées ;
- libellé « Vacances scolaires ».

Méthode : audit en lecture seule, puis tests. Aucun modèle, aucune reward, aucun masque, aucun seuil, aucune règle
métier ni aucune logique de simulation n'a été modifié. Aucune donnée TEST protégée n'a été lue : seules des seeds de
démonstration ont été utilisées (9004, 9010, 9015).

## 1. Résumé exécutif

- **La journée a été reproduite à l'identique.** Le « Mardi 7 avril 2026 — Journée normale » correspond à la seed 9010,
  et ses 852 lignes de contact sont identiques à l'archive du dashboard.
- **Les KPI auditables sont corrects.** Les 21 valeurs relevées sur les captures ont été recalculées indépendamment à
  partir du journal brut du Digital Twin. Les 21 concordent avec le backend et avec l'affichage, à l'arrondi près.
- **Aucune erreur de calcul n'a été trouvée** : pas de double comptage, pas de mauvais dénominateur, pas d'arrondi
  faux. Aucune correction du code des KPI n'a donc été faite.
- **Ambiguïtés de présentation.** Trois écarts d'instant de référence et deux libellés ambigus peuvent faire mal lire des
  valeurs pourtant exactes. Ils sont documentés comme **décisions métier à valider** (§9), sans correction automatique.
- **Tests.** 12 tests ciblés ont été ajoutés (`demo/tests/test_kpi_audit.py`). Chacun vérifie le journal brut, le
  backend et la valeur servie par l'API au dashboard.

## 2. Journée DEV reproduite

| Élément | Valeur |
|---|---|
| Journée | Mardi 7 avril 2026 — Journée normale |
| Identification | `demo/product/live.py` : `CALENDAR["NORMAL"]` commence le 7 avril 2026, donc c'est le 1er jour NORMAL de `SCHEDULE`, à l'index 0 |
| Paramètres | seed **9010**, famille NORMAL, cellule de mélange 0 (seed de démonstration, hors des plages protégées) |
| Archive comparée | `demo/archive/historique/2026-04-07.json`, écrite par le dashboard le 4 novembre 2026 à 15:39 |
| Rejeu | `LiveDay(0, 9010, "NORMAL", 0)`, avec PPO V3, le superviseur Phase F gelé et le responsable simulé, jusqu'à 21:00 |
| Résultat | **852 contacts sur 852 identiques** à l'archive : identifiant, heure, routages, résultat, statut, « traité par », nombre de décisions |

La reproduction est exacte, car la journée est déterministe pour une seed donnée. Les valeurs ci-dessous sont celles de
cette journée.

## 3. Inventaire et définition des KPI

Tous les KPI sont calculés par `demo/product/business.py`, uniquement à partir de ce que le centre **observe**. Trois
sources sont utilisées :
- les événements observables par contact (`LiveDay.contact_events`) ;
- les décisions enregistrées par l'agent (`DecisionRecord`) ;
- l'état du centre au moment de la dernière décision (`last_percept`).

La vérité terrain n'est jamais utilisée pour l'affichage.

**Traduction des événements bruts en événements observables** (`src/callverse_workforce/agent/perception.py`,
`to_observable`) :
- `AI_RESOLVED` et `AI_FALSE_RESOLUTION` deviennent tous deux `AI_APPARENT_RESOLUTION` : une fausse résolution
  ressemble à une vraie.
- `CONTACT_RESOLVED` devient `HUMAN_RESOLVED` ou `CALLBACK_RESOLVED`. Les résolutions IA vraies ne sont pas transmises,
  car elles révéleraient la vérité.
- Les échecs de rappel, les abandons et les fausses résolutions découvertes sont transmis tels quels.

**Issue d'un contact** (`business.py:188-211`, fonctions `_final_counts` et `issues`) : c'est le dernier événement final
observable du contact. Une `FALSE_AI_DISCOVERED` postérieure remplace donc la résolution apparente.

| Type de valeur | KPI |
|---|---|
| **Cumul** de 08:00 à l'heure affichée | contacts, résolutions, abandons, décisions, rappels, charge humaine, échecs IA, retours |
| **Instantané**, à la dernière décision de routage | demandes en attente, conseillers disponibles, occupation |
| **Fenêtre** de 30 min du dernier contrôle du superviseur | échecs IA · dernier contrôle |

## 4. Calculs indépendants

Le **calcul indépendant** est fait sur le journal brut du simulateur (`SimulationResult.events`, `.contacts` et
`.decisions`, vérité comprise), sans appeler `business.py`. Script : `audit_kpi.py`, conservé hors du dépôt. Les tests
de `test_kpi_audit.py` refont le même recalcul.

La colonne **Dashboard** reprend les valeurs des captures. Le formatage est `C.pct`, sans décimale par défaut ou avec 1
décimale, et `C.duree`.

| KPI | Définition | Calcul indépendant | Backend | Dashboard | Statut | Fichier:ligne |
|---|---|---|---|---|---|---|
| Contacts reçus | arrivées depuis 08:00, retours inclus | 852 événements `ARRIVAL` = 852 `ContactSummary` | 852 | 852 | PASS | business.py:237 ; ozone.py:262 |
| Clients uniques | `racine()` du contact (`C00740-R1` → `C00740`) | 825 `root_contact_id` distincts | 825 | 825 | PASS | business.py:346, 383 ; ozone.py:647 |
| Retours clients | contacts de profondeur 1 | 27 `recontact_depth > 0` = 27 `RECONTACT_SCHEDULED` | 27 | 27 | PASS | business.py:397-410 ; ozone.py:598 |
| Décisions vers l'IA | décisions AI / décisions totales | 602 décisions AI sur 852 décisions (`result.decisions`) | 602/852 = 0,7066 | 602 · 71 % | PASS | business.py:252 ; ozone.py:270 |
| Résolutions confirmées | dernier final = `HUMAN_RESOLVED` ou `CALLBACK_RESOLVED` | 379 + 12 = 391 ; vérité : `RESOLVED_HUMAN` 379 + `RESOLVED_CALLBACK` 12 | 391 | 391 | PASS | business.py:240 |
| Résolutions IA apparentes | dernier final = `AI_APPARENT_RESOLUTION`, non remise en cause | 423 = vérité `RESOLVED_AI` 420 + 3 fausses non découvertes avant 21:00 | 423 | 423 | PASS | business.py:242 |
| Taux de résolution observé | (confirmées + IA apparentes) / contacts **terminés** | (391 + 423) / 852 = 0,95540 | 0,95540 | 95,5 % | PASS | business.py:246 ; ozone.py:265 |
| Abandons / taux | `ABANDONMENT` / contacts **reçus** | 0 événement `ABANDONMENT` ; vérité `ABANDONED` = 0 | 0 · 0,0 | 0 · 0,0 % | PASS | business.py:245, 250 ; ozone.py:266 |
| Demandes en attente | file conseiller + mises en attente, à la dernière décision | `last_percept` à 19:57 : 0 + 0 | 0 | 0 | PASS (instant à préciser, §9) | business.py:253 ; ozone.py:263 |
| Conseillers disponibles | état observé à la dernière décision | `humans_available` = 2 à 19:57 | 2 | 2 | PASS (instant à préciser, §9) | business.py:258 ; ozone.py:276 |
| Occupation des conseillers | état observé à la dernière décision | `human_utilization` = 0,75 à 19:57 | 0,75 | 75 % | PASS (instant à préciser, §9) | business.py:259 ; ozone.py:277 |
| Charge humaine cumulée | durée des interactions conseiller terminées (en ligne, tentatives et échanges de rappel) | spans bruts : 3 455,34 min ; vérité `human_busy_minutes` : 3 455,34 min (écart 4·10⁻¹²) | 3 455,34 min | 57,6 h | PASS | business.py:118-134, 266 ; ozone.py:278 |
| Rappels programmés | contacts avec `CALLBACK_SCHEDULED` | 14 | 14 | 14 | PASS | business.py:161-181, 268 |
| Rappels résolus | `RESOLVED_CALLBACK` | 12 ; vérité : 12 | 12 | 12 | PASS | business.py:269 |
| Rappels échoués | `CALLBACK_FAILED`, `WINDOW_EXPIRED`, `DROPOUT` ou `DEADLINE_MISSED` | 2 `CALLBACK_FAILED` (tentatives épuisées), 0 autre motif | 2 | 2 | PASS | business.py:270 |
| Fausses résolutions IA découvertes (sur un 1er contact) | dénominateur de « suivies d'un retour » | 36 `FALSE_AI_DISCOVERED`, dont 35 sur un 1er contact et 1 sur un retour | 35 (et 36 au total, `kpis.fausses_resolutions`) | 35 | PASS (libellé à préciser, §9) | business.py:403, 411 ; ozone.py:601 |
| Clients revenus après une fausse résolution | retours / fausses découvertes sur un 1er contact | 27 / 35 = 0,7714 | 0,7714 | 77 % | PASS | business.py:412 ; ozone.py:600 |
| Retours résolus | retours dont le résultat commence par « Résolu » | 14 conseiller + 1 rappel + 10 IA apparentes = 25 ; vérité : 14 + 1 + 10 `RESOLVED_AI` | 25 | 25 | PASS (libellé à préciser, §9) | business.py:407 ; ozone.py:603 |
| Délai moyen avant retour | arrivée du retour − découverte de la fausse résolution du parent | 34,041 min | 34,041 min | 34 min | PASS | business.py:406 ; ozone.py:605 |
| Échecs IA · dernier contrôle | (visibles + fausses découvertes) / traitements IA terminés, sur [t − 30, t] | fenêtre 19:16–19:46 : 3 + 1 = 4, sur 14 traitements, soit 0,2857 | 4/14 = 0,2857 | 4 sur 14 · 29 % | PASS | business.py:137-151, 263 ; agent/tools.py:73-86 ; ozone.py:271 |
| Échecs IA cumulés (bilan) | visibles + fausses découvertes depuis 08:00 | 143 + 36 = 179 | 179 | — (bilan) | PASS | business.py:272 |

**Décisions.** Les 852 décisions ont toutes été prises par PPO V3 : `policy_used = PPO` pour 852 décisions, avec 0
alerte, 0 proposition au responsable et 0 changement de mode ce jour-là.

## 5. Incohérences confirmées

**Aucune incohérence de calcul n'a été confirmée.** Tous les numérateurs, dénominateurs et arrondis vérifiés sont
exacts.

Il y a en revanche **une incohérence de présentation**, liée à l'instant de référence en fin de journée (§6-C et §9-1).
Elle n'est pas une erreur de calcul, mais elle peut induire en erreur depuis le retrait, le même jour, de la mention
« état observé à HH:MM ».

## 6. Comportements surprenants mais corrects

### A. Taux de résolution observé : 95,5 %

Le calcul est 391 + 423 = 814 contacts résolus, sur 852 contacts terminés. Le dénominateur est le nombre de contacts
**terminés**, et non de contacts reçus. Ce jour-là, les deux sont égaux, car aucun contact n'est resté ouvert à 21:00.

**Les 38 contacts absents du numérateur :**
- 36 dont la dernière issue est une fausse résolution IA découverte ;
- 2 rappels échoués après des tentatives épuisées.

**Les retours ne créent pas de double comptage.** Un client qui revient produit deux contacts :
- le premier se termine en « fausse résolution découverte » et n'est pas compté résolu ;
- le retour a sa propre issue.

**Une résolution IA découverte fausse est bien retirée des apparentes**, car la dernière issue l'emporte. Elle est
comptée parmi les 36. Les 423 « IA apparentes » contiennent 3 fausses résolutions qui n'ont pas été découvertes avant
21:00 (vérité : `FALSE_AI_SETTLED_AT_HORIZON` = 3). C'est exactement le sens de « apparente ».

**Différents taux de la même journée** (ils ne sont pas ajoutés au dashboard, ils sont donnés pour comparaison) :

| Taux | Calcul | Valeur |
|---|---|---|
| Résolution observée, par contact | (391 + 423) / 852 | 95,54 % |
| Résolution réellement confirmée, par contact (`kpis.resolution_confirmee`, non affiché) | 391 / 852 | 45,89 % |
| Résolution réelle, par contact (vérité, lue après la fermeture) | (379 + 420 + 12) / 852 | 95,19 % |
| Fausses résolutions IA, observées | 36 découvertes / 459 résolutions IA apparentes émises | 7,84 % |
| Fausses résolutions IA, vérité | 39 / 459 | 8,50 % |
| Résolution par client unique (dernier contact résolu, IA apparente incluse) | 814 / 825 | 98,67 % |
| Résolution par client unique, confirmée | 391 / 825 | 47,39 % |

La résolution par contact (95,5 %) est inférieure à la résolution par client (98,7 %). C'est attendu : 27 clients
ont eu un premier contact en échec puis un retour, et ce retour est le plus souvent résolu.

### B. Abandons : 0, malgré 2 rappels échoués

Le modèle métier les distingue explicitement.
- **Un abandon** (`ABANDONMENT` / `Outcome.ABANDONED`) : le client quitte une attente en ligne.
- **Un rappel échoué** a trois motifs distincts :
  - `CALLBACK_FAILED` : toutes les tentatives d'appel sont restées sans réponse ;
  - `CALLBACK_WINDOW_EXPIRED` : la fenêtre de rappel a expiré ;
  - `CALLBACK_DROPOUT` : le client a été perdu pendant qu'il attendait son rappel.

Les deux échecs du jour sont des `CALLBACK_FAILED`. Le journal brut ne contient **aucun** `ABANDONMENT` pour ces
contacts (testé). Ils ne doivent donc pas être comptés comme abandons, et le dashboard ne les compte pas comme tels.

Le taux d'abandon utilise le bon dénominateur, les contacts reçus : 0 / 852.

### C. Fin de journée, occupation et état du centre

- **« Journée terminée ».** Ce libellé signifie que l'horizon de simulation de 21:00 est atteint et que le simulateur
  est clôturé. Ce jour-là, tous les contacts ont une issue finale : 0 `UNFINISHED_AT_HORIZON`. À 21:00, aucune
  interaction conseiller n'est ouverte ; la dernière s'est terminée à 20:12.
- **Charge humaine.** Les 57,6 h (3 455,34 min) correspondent exactement à la somme des durées conseiller, et à la
  valeur du simulateur `human_busy_minutes`.
- **Valeurs instantanées.** Les **2 conseillers disponibles**, les **75 % d'occupation** et les **0 demande en
  attente** sont l'état du centre à **19:57**. C'est l'heure de la dernière décision de routage, et aussi de la dernière
  arrivée.
  - Cause : ces KPI lisent `last_percept`, c'est-à-dire l'observation reçue à une décision.
  - Conséquence : ils ne sont pas mis à jour entre 19:57 et 21:00, alors que des services se terminent encore jusqu'à
    20:12.
  - Ce n'est donc pas une moyenne journalière. Ces valeurs ne partagent pas l'instant de référence des cumuls (21:00).
- **Superviseur.** Son dernier contrôle date de **19:46**.
  - Cause : il ne contrôle qu'au sein de `route()` (`agent/workforce_manager.py:132-139`). Comme il n'y a plus aucune
    décision après 19:57, le contrôle prévu à 20:01 n'a jamais lieu.
  - Ce comportement appartient au superviseur gelé de la Phase F. Il n'a pas été modifié.

### D. Routage : 602 décisions vers l'IA

Ce KPI compte des **décisions de routage**, pas des contacts, ni des contacts réellement traités par l'IA. Le
dénominateur de 852 est le nombre de **décisions** : il est égal au nombre de contacts ce jour-là, car :
- aucun contact n'a reçu plusieurs décisions ;
- PPO V3 n'a jamais choisi la mise en attente (WAIT : 0), qui est le seul cas de réévaluation.

Le cas de plusieurs décisions pour un même contact est vérifié par un test, avec une politique factice qui choisit la
mise en attente.

Ce que couvrent les décisions comptées :
- **Fallback et intervention.** Les décisions du secours technique ou de la règle de prudence sont incluses dans le
  total, et identifiées par `policy_used`. Ce jour-là, elles sont au nombre de 0.
- **Rappels.** Un rappel n'est pas une nouvelle décision. C'est l'exécution de la décision CALLBACK.
- **Retours.** Un retour est un nouveau contact, avec sa propre décision.

Les contacts réellement traités se lisent dans la colonne « Traité par » de l'historique.

### E. Fausses résolutions et retours

**Bilan de la journée :**
- 39 fausses résolutions IA en vérité : 36 découvertes et 3 non découvertes à 21:00 ;
- parmi les 36 découvertes, 35 portent sur un premier contact et 1 sur un retour.

**Ce que deviennent les 35 découvertes sur un premier contact :**
- **27 retours**, chacun relié à une découverte : 27 parents distincts, profondeur maximale 1 ;
- **8 sans retour** : 6 clients ne reviennent pas, et 2 seraient revenus après 21:00 (`RECONTACT_NOT_CREATED`, motif
  `after_horizon`).

La fausse résolution découverte sur un retour ne peut pas produire de nouveau retour. La configuration le fixe :
`configs/normal_day.yaml`, `recontact.max_depth: 1`. Elle est donc exclue, à juste titre, du dénominateur 35.

**Délai moyen.** Le retour arrive en moyenne 34,04 min après la découverte. Le calcul utilise l'arrivée du retour moins
l'horodatage de la `FALSE_AI_DISCOVERED` du parent, et se recalcule à l'identique.

**Cohérence des volumes :** 825 clients + 27 retours = 852 contacts.

**Fausses résolutions découvertes tard.** Sur les 36 découvertes, 2 ont lieu après 19:46 et n'entrent dans aucune
fenêtre de contrôle (voir la répartition au §6-F). Elles sont bien comptées dans les cumuls de la journée.

### F. Superviseur : 4 échecs sur 14 traitements

**Recompte indépendant sur la fenêtre [19:16, 19:46] :**
- 14 traitements IA terminés (`AI_RESOLVED`, `AI_FALSE_RESOLUTION` ou `AI_VISIBLE_FAILURE`) ;
- 3 échecs visibles ;
- 1 fausse résolution découverte : C00782.
- Taux : min(1, 4/14) = 28,57 %. C'est exactement la valeur enregistrée par le superviseur (`SupervisionSnapshot`).

**C00782, une fausse résolution découverte hors de sa fenêtre de traitement.** Son traitement IA s'est terminé à 19:06,
donc hors de la fenêtre. Sa découverte, à 19:43, est dans la fenêtre. C'est la définition gelée du superviseur
(`agent/tools.py:73-86`) :
- l'échec est compté au contrôle qui l'observe ;
- son traitement d'origine ne compte pas dans le dénominateur.

Le texte de la carte le signale déjà (`business.py:154-158`).

**Pas de double attribution.** Comme les fenêtres de 30 min se chevauchent et que le contrôle a lieu toutes les 15 min,
une découverte apparaît dans deux contrôles successifs.

| Nombre de fenêtres de contrôle couvrant la découverte | Nombre de découvertes |
|---|---|
| 0 (découvertes après le dernier contrôle) | 2 |
| 1 | 3 |
| 2 | 30 |
| 3 | 1 |

Elle n'est comptée qu'**une fois par contrôle**, et jamais dans un cumul. C'est le comportement attendu d'une fenêtre
glissante. Aucun seuil ni aucune politique d'intervention n'a été modifié.

### Graphique « Qualité de service »

Le graphique totalise 850 « Résolutions » sur la journée, alors que le KPI en compte 814.
- Le graphique compte des **événements** horodatés : chaque résolution IA apparente au moment où elle a lieu, y compris
  les 36 qui seront découvertes fausses plus tard.
- Le KPI compte des **issues finales** de contact.

La légende du graphique le précise (`ozone.py:745-747`). C'est correct, mais il ne faut pas comparer les deux nombres.

## 7. Corrections effectuées

**Aucune correction du calcul des KPI**, puisqu'aucune erreur n'a été démontrée.

Seul ajout : le fichier de tests de non-régression `demo/tests/test_kpi_audit.py` (§8).

Les retouches d'affichage faites plus tôt le même jour, à la demande de l'utilisateur, ne changent aucun calcul. L'une
d'elles, le retrait des notes « état observé à HH:MM » (`business.py:253-259`), touche toutefois le point §9-1.

## 8. Tests exécutés

Fichier ajouté : `demo/tests/test_kpi_audit.py`, 12 tests. Chaque cas vérifie le journal brut
(`day.env.twin.events`), l'agrégation du backend et la valeur servie au dashboard par l'API
(`/biz/overview`, `/biz/historique/{date}`, `/biz/supervision`).

| Test | Cas couvert |
|---|---|
| `test_audited_day_reproduces_the_observed_values` | Les 21 valeurs des captures, journée 9010 |
| `test_resolution_counters_against_ground_truth` | Confirmées, IA apparentes et fausses comparées à la vérité ; les 38 contacts hors numérateur |
| `test_client_with_several_contacts` | Un client avec plusieurs contacts |
| `test_false_ai_resolution_followed_by_a_return` | Une fausse résolution IA suivie d'un retour (délai, dénominateur 35) |
| `test_false_ai_resolution_without_return_before_the_end_of_day` | Une fausse résolution sans retour avant 21:00 (`after_horizon`) |
| `test_callback_resolved_and_callback_failed_without_abandonment` | Un rappel résolu, et un rappel échoué sans abandon |
| `test_true_abandonment` | Un véritable abandon (9015) |
| `test_contact_still_open_at_the_horizon` | Un contact encore en cours à l'horizon (9015) |
| `test_several_decisions_for_one_contact` | Plusieurs décisions pour un même contact (politique factice WAIT) |
| `test_human_in_the_loop_intervention_is_counted_but_never_attributed_to_ppo` | Une intervention approuvée par le responsable (9004, politique factice) |
| `test_ai_failure_discovered_after_its_treatment_window` | Un échec IA découvert après la fenêtre de traitement (C00782) |
| `test_instant_of_reference_of_end_of_day_values` | Instants de référence : 21:00, 19:57 et 19:46 |

Commande : `demo\.venv\Scripts\python.exe -m pytest demo/tests`.

**Résultats :**
- `test_kpi_audit.py` : 12 réussis, 0 échec.
- Suite complète `demo/tests` : **109 réussis, 0 échec** (97 tests existants et 12 nouveaux), code de sortie 0.
- Après les clarifications du §9 bis, 2 tests ont été ajoutés : `test_end_of_day_presentation_labels` et
  `test_supervisor_controls_once_per_quarter_hour_at_a_routing_decision`. Les tests de rendu ont été adaptés :
  `test_ozone.py`, `test_end_of_day_summary` et `test_history_returns_exports_and_hourly_chart`. Résultat de la suite
  complète : **111 réussis, 0 échec**.

## 9. Risques et ambiguïtés : décisions métier à valider

Rien de ce qui suit n'a été modifié automatiquement : chaque point change la présentation, ou la définition affichée,
d'un KPI.

1. **Instant de référence en fin de journée (le plus important).** Une fois la journée terminée, l'en-tête affiche
   21:00, mais les valeurs ne datent pas toutes de 21:00 :

   | Valeur | Instant réel |
   |---|---|
   | Cumuls | 21:00 |
   | Conseillers disponibles, occupation, demandes en attente | 19:57, dernière décision |
   | Dernier contrôle du superviseur | 19:46 |

   La note « état observé à 19:57 » rendait ce décalage visible ; elle a été retirée à la demande de l'utilisateur.
   Options :
   - **(a)** rétablir cette mention uniquement une fois la journée terminée, par exemple « état à la dernière demande
     (19:57) » ;
   - **(b)** afficher « — » pour ces trois valeurs une fois la journée terminée ;
   - **(c)** lire l'état du centre à 21:00 dans le simulateur. Cela change la source du KPI, qui ne serait plus une
     observation de décision.
2. **Libellé « Journée terminée ».** Formulation proposée : « Journée clôturée à 21:00 (fin de la simulation) ».
   Ce jour-là, tous les contacts ont une issue. Les autres jours, des contacts peuvent rester « Non terminé à la
   fermeture » : ils sont déjà affichés et testés.
3. **« Dernier contrôle 19:46 ».** Le superviseur gelé ne contrôle que lorsqu'une décision de routage a lieu. Option
   d'affichage, sans toucher au superviseur : « dernier contrôle de la journée : 19:46 (aucune demande après 19:57) ».
4. **« sur 35 fausses résolutions IA découvertes ».** Le total du jour est de 36. Le dénominateur de 35 est correct
   (1er contact uniquement, car max_depth vaut 1), mais le libellé ne le dit pas. Proposition : « sur 35 fausses
   résolutions IA découvertes sur un premier contact ».
5. **« Retours résolus » (25).** Ce total inclut 10 résolutions IA **apparentes**, non confirmées. Propositions :
   « Retours résolus (dont 10 par l'IA, apparentes) », ou un sous-titre qui sépare confirmées et apparentes.
6. **Dénominateur du taux de résolution observé.** C'est le nombre de contacts **terminés**, comme l'indique la note.
   Pendant la journée, il diffère du nombre de contacts reçus : le taux porte sur les contacts déjà clos. C'est
   cohérent, mais à garder en tête au moment de commenter le taux en direct.

**Limites de fiabilité :**
- Les données sont **synthétiques**, avec des paramètres non calibrés sur l'agence.
- Une seule journée a été auditée en détail. Les mécanismes absents de cette journée (abandons, contacts ouverts,
  décisions multiples, intervention) l'ont été sur d'autres journées de démonstration, dont deux avec une politique
  factice.
- La vérité terrain n'est lue qu'après la fermeture, pour cet audit ; elle n'est jamais affichée.

### 9 bis. Décisions validées et appliquées (4 novembre 2026)

L'audit a été validé par l'utilisateur, et les points 1 à 5 ont été appliqués. Ce sont uniquement des changements de
texte et de présentation : aucune formule, aucun dénominateur, aucun seuil et aucune logique du superviseur n'a été
modifié.

| Point | Avant | Après |
|---|---|---|
| 1. État instantané, journée terminée | (aucune note sous les cartes) | « État observé à 19:57 » sous « Conseillers disponibles », « Occupation des conseillers » et « Demandes en attente ». Pendant la simulation, aucune note, comme avant. |
| 2. Clôture | « Journée terminée » (en-tête, bandeau et bilan) | « Simulation clôturée à 21:00 ». L'heure n'est ajoutée que si l'heure affichée est l'horizon. |
| 3. Fausses résolutions suivies d'un retour | « sur 35 fausse(s) résolution(s) IA découverte(s) » | « 27 retour(s) sur 35 fausse(s) résolution(s) IA découverte(s) sur un premier contact · 36 découvertes au total, dont 1 sur un contact de retour ». Le taux de 77 % est inchangé. |
| 4. Retours résolus | « Retours résolus » — « 2 sans résolution · 0 en cours » | « Retours résolus (observés) » — « dont 10 par l'IA, apparentes (non confirmées) · 2 sans résolution · 0 en cours » |
| 5. Dernier contrôle | « Le superviseur contrôle toutes les 15 min. » | « … toutes les 15 min, à la première demande reçue après chaque échéance (sans nouvelle demande, aucun contrôle n'a lieu). » Une fois la journée terminée, la carte ajoute : « Dernier contrôle de la journée : aucune demande après 19:57, donc aucun contrôle ensuite. » |

**Cadence vérifiée (test).** Chaque contrôle a lieu à une décision de routage, avec un retard inférieur à 15 min sur
l'échéance. Il y a eu 47 contrôles pour 47 échéances jusqu'à la dernière demande (19:57), et aucun contrôle après.
Ce comportement est voulu par l'agent gelé (`agent/workforce_manager.py:136-139`) ; il n'a pas été modifié.

## 10. Verdict final

**Le dashboard est cohérent : ses KPI sont mathématiquement corrects et fidèles aux événements du Digital Twin.**

Une réserve de présentation demeure en fin de journée : l'instant de référence des valeurs instantanées et du dernier
contrôle n'est plus indiqué (§9-1).

### Résumé

- **KPI validés (PASS)** :
  - **Volumes** : contacts reçus, clients uniques, retours clients, décisions vers l'IA (602 · 71 %).
  - **Résolutions** : confirmées, IA apparentes, taux de résolution observé, abandons et taux d'abandon.
  - **État du centre** : demandes en attente, conseillers disponibles, occupation (correctes à leur instant, 19:57).
  - **Charge et rappels** : charge humaine cumulée, rappels programmés, résolus et échoués.
  - **Retours** : fausses résolutions découvertes, part suivie d'un retour, retours résolus, délai moyen avant retour.
  - **IA** : échecs IA du dernier contrôle, échecs IA cumulés.
- **KPI corrigés** : aucun, faute d'erreur démontrée.
- **KPI nécessitant une décision métier** (affichage uniquement) :
  - instant de référence des valeurs instantanées et du dernier contrôle en fin de journée ;
  - libellé « Journée terminée » ;
  - libellé « sur 35 fausses résolutions » ;
  - libellé « Retours résolus », qui inclut des résolutions IA apparentes.
- **Limites** : simulation synthétique, une journée auditée en détail, mécanismes rares vérifiés sur d'autres journées
  de démonstration.
