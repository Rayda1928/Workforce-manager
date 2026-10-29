# Audit scientifique postmortem PPO V3

## 1. Résumé exécutif

Cet audit est un rejeu descriptif en lecture seule des 40 journées DEV déjà ouvertes, seeds 12040–12079. Aucun entraînement, TEST, nouveau checkpoint, changement de reward, masque, scénario, politique ou dashboard n'a été effectué. Le checkpoint V3 vérifié est `step_2700000.zip`, SHA-256 `36B4659C84A996D9D6F46117843FF23A87BB3C7E59785644E4FC2C67FDD56FE5`.

V3 a bien corrigé la saturation comportementale de V1/V2. Elle module fortement AI/HUMAN selon le score, la disponibilité humaine et la priorité. Les 21 dossiers non terminés ne proviennent ni de WAIT, ni de CALLBACK, ni d'une file humaine : ce sont tous des recontacts arrivés entre 20:42 et 20:59, routés directement vers HUMAN, avec un conseiller libre et une file vide, mais encore en service à l'horizon de 21:00. Le solde de +2 par rapport à V1 est faible et non statistiquement étayé : différence appariée +0,05/jour, IC bootstrap 95 % [−0,075 ; +0,200]. Ce constat ne prouve pas l'équivalence et n'annule pas l'échec du garde-fou préenregistré.

V3 conserve 6,025 fausses IA/jour de plus que Rules pour deux raisons : elle utilise davantage AI (73,74 % contre 67,67 %) et ses décisions AI sont légèrement moins sélectives (8,143 fausses IA pour 100 décisions AI contre 7,945). Son principal déficit se situe dans les scores 0,30–0,50, surtout sous congestion.

Recommandation : conserver V3 comme résultat expérimental prometteur et ne pas lancer immédiatement une V4 uniquement à cause des deux dossiers nets. Avant toute V4, répliquer V3 sur plusieurs seeds d'entraînement et un nouveau DEV indépendant. Si une V4 est exigée par l'objectif opérationnel, la priorité est une représentation explicite du temps restant jusqu'à l'horizon et un signal de faisabilité de complétion, sans modifier la dynamique du simulateur.

## 2. Vérification des données

Les quatre politiques ont été rejouées avec la configuration V1 commune et leurs checkpoints/règles figés. Les agrégats reconstruits correspondent exactement aux résultats publiés.

| Politique | UNFINISHED reconstruits/publiés | Fausses IA reconstruites/publiées | Minutes humaines, moyenne reconstruite/publiée | Reward commun reconstruit/publié |
|---|---:|---:|---:|---:|
| PPO V1 | 19 / 19 | 2 835 / 2 835 | 3 631,0488 / 3 631,0488 | 1 541,0018 / 1 541,0018 |
| PPO V2 | 19 / 19 | 2 835 / 2 835 | 3 623,6836 / 3 623,6836 | 1 535,4872 / 1 535,4872 |
| PPO V3 | 21 / 21 | 2 214 / 2 214 | 4 099,8489 / 4 099,8489 | 1 591,2991 / 1 591,2991 |
| Rules | 12 / 12 | 1 973 / 1 973 | 4 238,6947 / 4 238,6947 | 1 533,7799 / 1 533,7799 |

Les priorités rapportées sont les urgences observées par la politique (`urgency_pred`), pas une vérité cachée. Les comparaisons contact par contact ne sont déclarées comparables que lorsque l'identifiant, l'arrivée, le type et la valeur métier coïncident sous les deux trajectoires.

## 3. Audit des dossiers non terminés

### 3.1 Totaux et distributions

| Politique | Total | Moyenne/jour | Jours concernés | Action initiale | État final |
|---|---:|---:|---:|---|---|
| PPO V1 | 19 | 0,475 | 15 | 8 AI, 11 HUMAN | 5 AI_SERVICE, 14 HUMAN_SERVICE |
| PPO V2 | 19 | 0,475 | 15 | 8 AI, 11 HUMAN | 5 AI_SERVICE, 14 HUMAN_SERVICE |
| PPO V3 | 21 | 0,525 | 16 | 21 HUMAN | 21 HUMAN_SERVICE |
| Rules | 12 | 0,300 | 10 | 3 AI, 9 HUMAN | 3 AI_SERVICE, 9 HUMAN_SERVICE |

Pour V3 : 13 BOOKING, 4 CHANGE_CANCEL, 3 FAQ et 1 COMPLAINT_INCIDENT ; 10 LOW, 9 MEDIUM et 2 HIGH. Par famille : NORMAL 4, SUMMER 4, RAMADAN 3, OMRA_HOLIDAYS 3, WORST_DAY 3, AI_DEGRADATION 2, HUMAN_SHORTAGE 1, DEMAND_SHOCK 1.

Tous les UNFINISHED des quatre politiques arrivent dans la tranche 20:00–21:00. Sous V3, les arrivées sont précisément entre t=762,45 et t=778,86 minutes, soit 20:42–20:59. Il reste en moyenne 6,40 minutes avant l'horizon, avec un minimum de 1,14 et un maximum de 17,55 minutes.

| Politique | Familles (compte) | Types (BOOKING / CHANGE / COMPLAINT / FAQ) | Priorités (HIGH / MEDIUM / LOW) |
|---|---|---:|---:|
| PPO V1 | NORMAL 4, SUMMER 3, RAMADAN 3, OMRA 4, SHORTAGE 2, WORST 3 | 10 / 6 / 1 / 2 | 2 / 9 / 8 |
| PPO V2 | identique V1 | 10 / 6 / 1 / 2 | 2 / 9 / 8 |
| PPO V3 | NORMAL 4, SUMMER 4, RAMADAN 3, OMRA 3, AI_DEG 2, SHORTAGE 1, SHOCK 1, WORST 3 | 13 / 4 / 1 / 3 | 2 / 9 / 10 |
| Rules | NORMAL 2, SUMMER 3, RAMADAN 1, OMRA 3, SHORTAGE 1, WORST 2 | 8 / 2 / 0 / 2 | 1 / 5 / 6 |

### 3.2 Cause technique sous V3

Les 21 dossiers V3 ont les propriétés suivantes :

- 21/21 sont des recontacts `-R1` générés après une fausse résolution IA amont ;
- 21/21 sont envoyés directement vers HUMAN, sans décision intermédiaire ;
- 21/21 ont au moins un conseiller libre et une file humaine de taille zéro ;
- 21/21 ont une deadline prédite encore positive ;
- 0 WAIT, 0 CALLBACK, 0 minute de file humaine ;
- 11/21 auraient également autorisé AI ; AI est masquée pour les 10 autres ;
- l'état final est toujours `HUMAN_SERVICE`.

Le mécanisme directement observé est donc : **recontact tardif + service humain plus long que le temps résiduel avant l'horizon**. Ce n'est pas un problème de congestion ou d'attente en file. L'horizon tranche un service en cours et le classe `UNFINISHED`.

### 3.3 Comparaison appariée V1/V3

| Seed | Famille | V1 | V3 | Différence |
|---:|---|---:|---:|---:|
| 12046 | SUMMER | 1 | 2 | +1 |
| 12050 | RAMADAN | 1 | 0 | −1 |
| 12053 | RAMADAN | 1 | 2 | +1 |
| 12058 | OMRA_HOLIDAYS | 2 | 1 | −1 |
| 12061 | AI_DEGRADATION | 0 | 1 | +1 |
| 12062 | AI_DEGRADATION | 0 | 1 | +1 |
| 12067 | HUMAN_SHORTAGE | 1 | 0 | −1 |
| 12071 | DEMAND_SHOCK | 0 | 1 | +1 |

Les 32 autres journées sont identiques. V3 est meilleure 3 jours, identique 32, moins bonne 5. Distribution des différences : −1 sur 3 jours, 0 sur 32, +1 sur 5.

La vérification ciblée explique le solde net :

- cinq recontacts strictement comparables (`C00656-R1`, `C00665-R1`, `C00668-R1`, `C00407-R1`, `C00586-R1`) sont résolus par AI sous V1 mais routés HUMAN et tronqués à l'horizon sous V3 ;
- un recontact comparable (`C00699-R1`) est UNFINISHED sous AI/V1 mais résolu HUMAN sous V3 ;
- deux recontacts UNFINISHED sous V1 (`C00542-R1`, `C00563-R1`) ne sont pas générés sous V3, parce que la trajectoire amont diffère ; ils ne doivent pas être présentés comme les mêmes contacts sous deux politiques ;
- les autres recontacts communs restent UNFINISHED sous les deux politiques.

Le bilan est donc +5 −1 −2 = **+2**, sans supposer à tort que tous les identifiants existent dans les deux mondes.

### 3.4 Incertitude statistique

- Différence moyenne appariée V3−V1 : +0,050 dossier/jour.
- Écart-type entre différences journalières : 0,450.
- IC bootstrap apparié 95 % : [−0,075 ; +0,200].

L'intervalle contient zéro : la hausse n'est pas statistiquement étayée sur 40 jours. Cela ne démontre ni l'équivalence ni l'absence de risque. Le garde-fou préenregistré portait sur la moyenne observée sans tolérance ; il reste donc échoué.

## 4. Audit des fausses résolutions IA

### 4.1 Exposition et taux conditionnels

| Politique | Total | /jour | % des complétions AI | /100 décisions AI | AI correctes/100 décisions AI | /100 contacts |
|---|---:|---:|---:|---:|---:|---:|
| PPO V1 | 2 835 | 70,875 | 8,855 % | 8,853 | 59,003 | 7,659 |
| PPO V2 | 2 835 | 70,875 | 8,855 % | 8,853 | 59,003 | 7,659 |
| PPO V3 | 2 214 | 55,350 | 8,143 % | 8,143 | 62,880 | 6,040 |
| Rules | 1 973 | 49,325 | 7,946 % | 7,945 | 64,151 | 5,403 |

Sous V3, on observe 17 097 résolutions AI réellement correctes et 2 214 fausses résolutions apparentes, soit 19 311 résolutions AI apparentes. Parmi les fausses IA, 1 982 sont découvertes pendant la journée et 232 réglées à l'horizon.

### 4.2 Profils V3

| Bande de score | Fausses IA | Part |
|---|---:|---:|
| [0 ; 0,30[ | 85 | 3,8 % |
| [0,30 ; 0,50[ | 565 | 25,5 % |
| [0,50 ; 0,65[ | 772 | 34,9 % |
| [0,65 ; 1] | 792 | 35,8 % |

Au total, 1 422/2 214 (64,2 %) ont un score inférieur à 0,65 ; 650 (29,4 %) sont sous 0,50 et 85 (3,8 %) sous 0,30. HUMAN est autorisée dans les 2 214 cas et AI/HUMAN sont simultanément autorisées dans les 2 214 cas. Un conseiller est immédiatement libre dans 1 242 cas (56,1 %).

Répartition : BOOKING 955, FAQ 627, CHANGE_CANCEL 529, COMPLAINT_INCIDENT 103 ; priorités LOW 1 099, MEDIUM 827, HIGH 288. Valeur métier : 799 dans [1,00;1,33[, 999 dans [1,33;1,67[, 416 dans [1,67;2,00]. Congestion : 972 à 100 %, 1 104 entre 50 et 100 %, 138 sous 50 %.

Les plus grands comptes bruts sont WORST_DAY 378, SUMMER 369, AI_DEGRADATION 279 et OMRA_HOLIDAYS 277. Ces nombres ne sont pas des taux ajustés du volume ; ils indiquent une concentration d'exposition, pas à eux seuls un effet causal du scénario.

| Politique | Scores <0,30 / 0,30–0,50 / 0,50–0,65 / ≥0,65 | Types B / C / I / FAQ | Valeur 1–1,33 / 1,33–1,67 / 1,67–2 | Humain libre / aucun libre | Charge <50 / 50–<100 / 100 % |
|---|---:|---:|---:|---:|---:|
| PPO V1 | 328 / 833 / 868 / 806 | 1 058 / 762 / 380 / 635 | 868 / 1 310 / 657 | 1 901 / 934 | 630 / 1 271 / 934 |
| PPO V2 | 328 / 833 / 868 / 806 | 1 058 / 762 / 380 / 635 | 868 / 1 310 / 657 | 1 913 / 922 | 634 / 1 279 / 922 |
| PPO V3 | 85 / 565 / 772 / 792 | 955 / 529 / 103 / 627 | 799 / 999 / 416 | 1 242 / 972 | 138 / 1 104 / 972 |
| Rules | 81 / 222 / 865 / 805 | 830 / 421 / 110 / 612 | 747 / 841 / 385 | 856 / 1 117 | 192 / 664 / 1 117 |

Abréviations types : B=BOOKING, C=CHANGE_CANCEL, I=COMPLAINT_INCIDENT. Par priorité HIGH/MEDIUM/LOW, les comptes sont respectivement : V1/V2 464/1 116/1 255 ; V3 288/827/1 099 ; Rules 259/726/988. Les distributions complètes par famille sont enregistrées dans le JSON.

### 4.3 Pourquoi Rules fait mieux

Rules utilise AI moins souvent : 24 832 décisions AI contre 27 190 pour V3, soit 2 358 expositions de moins. Son taux conditionnel est également légèrement meilleur : 7,945 fausses IA/100 décisions AI contre 8,143.

La règle est : AI si score ≥0,50 ; sinon HUMAN si un conseiller est libre ou si la file est <2 ; en congestion, AI si valide. Cela produit encore des erreurs sous 0,50, mais beaucoup moins que V3 : 303 contre 650. V3 fait en revanche légèrement mieux dans [0,50;0,65[ : 772 fausses IA contre 865 pour Rules. Le déficit global V3 provient donc des deux mécanismes demandés : **davantage d'utilisation de AI et sélection conditionnelle légèrement moins prudente, surtout entre 0,30 et 0,50 sous charge**.

## 5. Compromis humain/IA

Différences moyennes V3−V1 :

| Mesure | Différence/jour |
|---|---:|
| Minutes humaines | +468,800 |
| Racines correctement résolues | +5,975 |
| Fausses IA | −15,525 |
| Abandons | −1,500 |
| Attente moyenne | +0,0215 min |
| Reward commun | +50,297 |

Cela représente 30,20 minutes humaines supplémentaires par fausse IA évitée et 78,46 minutes par résolution correcte additionnelle. Ces ratios sont descriptifs : ils agrègent plusieurs mécanismes, ne sont pas des effets marginaux causaux et deviendraient instables si le dénominateur était proche de zéro.

Face à Rules, V3 utilise 138,85 minutes humaines/jour de moins, produit 7,225 résolutions correctes racine supplémentaires, 14,85 abandons de moins et gagne 57,52 points de reward commun, mais produit 6,025 fausses IA/jour de plus. V3 constitue donc un compromis opérationnel intéressant — meilleure capacité, attente, abandon et reward — sans dominer Rules sur la prudence IA.

## 6. Comportement PPO V3

### 6.1 Score et probabilités

| Score | Occasions AI/HUMAN | HUMAN | Taux HUMAN | P(AI) moyenne | P(HUMAN) moyenne |
|---|---:|---:|---:|---:|---:|
| [0;0,30[ | 2 250 | 1 545 | 68,67 % | 0,301 | 0,617 |
| [0,30;0,50[ | 7 161 | 2 036 | 28,43 % | 0,691 | 0,274 |
| [0,50;0,65[ | 8 842 | 876 | 9,91 % | 0,878 | 0,107 |
| [0,65;1] | 13 599 | 204 | 1,50 % | 0,978 | 0,019 |

Le gradient est monotone et substantiel : V3 exploite effectivement le score. Cela ne prouve pas qu'elle « comprend » causalement le risque ; il s'agit d'une association apprise sous le reward V3.

### 6.2 Disponibilité, priorité et scénario

- Conseiller libre : 4 213 HUMAN sur 19 596 occasions, soit 21,50 %.
- Aucun conseiller libre : 448 HUMAN sur 12 256 occasions, soit 3,66 %.
- Priorité HIGH : 33,09 % HUMAN ; MEDIUM : 18,33 % ; LOW : 7,46 %.
- Taux HUMAN par famille : RAMADAN 21,02 %, NORMAL 18,49 %, DEMAND_SHOCK 16,71 %, HUMAN_SHORTAGE 15,70 %, AI_DEGRADATION 15,35 %, OMRA 15,35 %, SUMMER 10,34 %, WORST_DAY 8,05 %.

V3 réagit donc à la disponibilité humaine, à la priorité et au contexte de charge. Sous forte charge, elle conserve davantage AI, ce qui explique une partie des fausses IA résiduelles.

### 6.3 WAIT et CALLBACK

V3 ne prend aucune décision WAIT sur ces 40 jours. Elle prend 1 296 CALLBACK, à une utilisation humaine moyenne de 89,94 % : 1 104 sont résolus, 161 échouent au maximum de tentatives, 23 sont des dropouts, 5 expirent et 3 manquent une deadline. Aucun CALLBACK ne produit un dossier UNFINISHED.

CALLBACK est donc utilisé principalement sous congestion et réussit dans 85,19 % des cas. Il n'existe pas de preuve qu'il soit une échappatoire dominante à la pénalité AI ; un effet d'évitement partiel reste plausible mais non identifiable causalement dans cet audit observationnel.

## 7. Vérification du reward V3

Lecture du code et rejeu concordent :

- `ai_risk_penalty` est appelée uniquement dans la branche où l'action appliquée est AI ;
- elle utilise `rt.observed.ai_resolution_score`, calculé avant la décision ;
- un seul appel est effectué dans `apply_decision`, puis la contribution entre une seule fois dans l'accumulateur d'intervalle et d'épisode ;
- elle ne dépend d'aucun résultat futur et ne modifie ni probabilité de réussite ni masque ;
- l'environnement draine ce reward dans la transition SMDP puis transmet `raw_reward / 100` à PPO ;
- les configurations historiques ont un coefficient nul ; la composante est isolée sous `ai_risk`.

| Bande | Décisions AI | Pénalité moyenne/décision | Pénalité moyenne/jour |
|---|---:|---:|---:|
| [0;0,30[ | 704 | −2,589 | −45,572 |
| [0,30;0,50[ | 5 125 | −1,363 | −174,575 |
| [0,50;0,65[ | 7 966 | −0,441 | −87,811 |
| [0,65;1] | 13 395 | 0 | 0 |

Sur 27 190 décisions AI, 13 795 ont une pénalité non nulle. Moyenne sur toutes les décisions AI : −0,453 ; moyenne conditionnelle non nulle : −0,893 ; total moyen : −307,958/jour. Le reward V3 propre vaut donc environ 1 283,34 contre 1 591,30 sous le ledger commun V1.

À titre descriptif, la pénalité représente 12,4 % du crédit positif de résolution (+2 475,37/jour), 81,2 % de la composante fausse IA en valeur absolue (−379,29/jour) et 19,4 % du reward commun. Elle est donc matériellement visible dans le signal d'apprentissage, sans dominer toutes les composantes.

## 8. Options pour une éventuelle V4

### Option 1 — Faisabilité de complétion proche de l'horizon (prioritaire)

1. Problème : recontacts tardifs routés HUMAN alors que le service ne peut pas finir avant 21:00.
2. Changement : ajouter à l'observation un `minutes_until_horizon` explicite et un signal de durée de service estimée ; ajouter une pénalité décisionnelle préenregistrée pour le risque observable de dépassement, sans modifier l'horizon ni forcer une action.
3. Hypothèse : un signal dense de faisabilité réduit les services tronqués mieux que la pénalité terminale rare.
4. Bénéfice : moins d'UNFINISHED, décisions tardives plus cohérentes.
5. Risque : transfert opportuniste vers AI/CALLBACK, baisse de qualité ou hausse des callbacks.
6. KPI sensibles : fausses IA, callbacks, deadlines, attente et résolution correcte.
7. Coût : moyen (observation, reward, tests, protocole et entraînement).
8. Nouvel entraînement : oui, initialisation neuve.
9. Vérification : nouveau DEV sélection/évaluation indépendant, strates par temps résiduel, garde-fous sur fausses IA et callbacks.

### Option 2 — Risque AI tenant compte de la congestion

1. Problème : 650 fausses IA V3 sous score 0,50, souvent lorsque les humains sont chargés.
2. Changement : terme de risque continu intégrant score, valeur métier et coût observable d'attente humaine, plutôt qu'un seuil seul ; coefficients figés avant données.
3. Hypothèse : PPO peut arbitrer échec IA et coût de file sans retomber dans AI-first.
4. Bénéfice : rapprocher le taux conditionnel de Rules tout en conservant moins d'attente.
5. Risque : surcharge humaine, abandon, ou usage opportuniste de CALLBACK.
6. KPI sensibles : minutes humaines, attente, abandon, fausses IA.
7. Coût : moyen.
8. Nouvel entraînement : oui.
9. Vérification : fausses IA/100 décisions AI par bande et charge, plus critères globaux préenregistrés.

### Option 3 — Réplication de V3 avant changement fonctionnel

1. Problème : une seule seed d'entraînement ; le +2 UNFINISHED peut relever de la variabilité.
2. Changement : aucun changement de reward ; répéter exactement V3 sur plusieurs seeds.
3. Hypothèse : le comportement et les gains se reproduisent entre entraînements.
4. Bénéfice : distinguer défaut systématique et fluctuation d'optimisation.
5. Risque : coût calcul et absence d'amélioration fonctionnelle.
6. KPI : variance inter-seeds de tous les résultats.
7. Coût : faible en développement, moyen en calcul/évaluation.
8. Nouvel entraînement : oui, plusieurs campagnes préenregistrées.
9. Vérification : analyse hiérarchique jours × seeds sur un nouveau DEV indépendant.

Cette troisième option devrait précéder une V4 fonctionnelle. Les seeds 12040–12079 ne peuvent pas servir de validation indépendante future.

## 9. Recommandation scientifique

### Question A — V3 a-t-elle corrigé le problème comportemental ?

**OUI.** Elle choisit librement HUMAN 4 661 fois, suit un gradient monotone de score, utilise davantage HUMAN quand un conseiller est libre et pour les priorités élevées, et améliore significativement résolution correcte, fausses IA et reward face à V1/V2.

### Question B — Les deux dossiers supplémentaires sont-ils importants ?

L'écart observé est réel dans cet échantillon mais très faible : deux dossiers nets sur 40 jours. Il provient de recontacts tardifs encore en service HUMAN à l'horizon, non de congestion, WAIT ou CALLBACK. L'IC [−0,075;+0,200] dossier/jour ne soutient pas une hausse systématique, mais n'établit pas l'équivalence. Le critère préenregistré reste échoué.

### Question C — Faut-il développer V4 ?

**Pas immédiatement sur la seule base des deux dossiers.** V3 mérite d'être conservée comme résultat expérimental convaincant, non déployé. La prochaine étape scientifiquement prioritaire est une réplication multi-seeds avec nouveau DEV. Si l'objectif impose ensuite de satisfaire strictement le garde-fou, une V4 horizon-aware est justifiée ; elle devra être préenregistrée et évaluée sur des données entièrement nouvelles.

## 10. Réponses finales

1. V3 a deux dossiers nets supplémentaires parce que cinq recontacts tardifs résolus rapidement par AI sous V1 sont envoyés vers un service HUMAN plus long sous V3, partiellement compensés par un dossier sauvé et deux recontacts évités.
2. C'est principalement **HUMAN + fin de journée** ; ni WAIT, ni CALLBACK, ni file humaine.
3. Non : +0,05/jour, IC95 [−0,075;+0,200]. Le garde-fou reste néanmoins échoué.
4. V3 utilise AI plus souvent que Rules et a un taux conditionnel légèrement plus élevé, surtout entre 0,30 et 0,50 sous charge.
5. Oui : BOOKING/FAQ, priorités LOW/MEDIUM, scores <0,65 et contextes de charge concentrent l'essentiel, sans preuve causale du scénario.
6. Oui globalement : elle privilégie HUMAN quand les conseillers sont libres et gagne qualité/reward, au prix de +468,8 minutes/jour face à V1.
7. Oui : le gradient score/probabilité, la disponibilité et la priorité montrent un arbitrage cohérent.
8. Son principal défaut restant est la gestion de la faisabilité temporelle des services tardifs, puis les choix AI de score 0,30–0,50 sous congestion.
9. Une V4 est justifiée seulement après réplication si le garde-fou opérationnel demeure prioritaire ; elle n'est pas nécessaire pour reconnaître V3 comme succès expérimental comportemental.
10. Modification prioritaire : observation explicite du temps restant à l'horizon et pénalité dense de risque de non-complétion basée uniquement sur les informations disponibles à la décision.

## Limites

Audit rétrospectif sur DEV déjà consulté, une seed V3, simulation synthétique, dépendances intra-journée, scores non calibrés et absence de données réelles/TEST. Les explications mécanistes des UNFINISHED sont directement tracées ; les interprétations de politique et toute projection V4 restent des hypothèses à tester.
