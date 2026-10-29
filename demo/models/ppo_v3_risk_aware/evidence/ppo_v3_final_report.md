# PPO V3 Risk-Aware — rapport final DEV

## Statut technique

- V3 implémentée et entraînée : OUI — 2,998,272 transitions en 20.68 min.
- Checkpoint sélectionné : `C:\Users\bouda\Desktop\PI2\callverse-workforce-rl-v2\artifacts\ppo_v3_risk_aware\training\checkpoints\step_2700000.zip`
- SHA-256 : `36B4659C84A996D9D6F46117843FF23A87BB3C7E59785644E4FC2C67FDD56FE5`
- Données TEST protégées utilisées : **NON**.
- Protocole figé : `F49135877C8142DE0BFEC69EE0788D65020574928E95F8A8AF68A6DE0DA3BF94`.

## Résultats DEV finaux

| KPI | PPO V1 | PPO V2 | PPO V3 | Rules |
|---|---:|---:|---:|---:|
| Résolution correcte | 93.340% | 93.255% | 94.040% | 93.288% |
| Fausses résolutions IA/jour | 70.875 | 70.875 | 55.350 | 49.325 |
| Abandon | 2.830% | 2.917% | 2.698% | 4.239% |
| Minutes humaines/jour | 3631.05 | 3623.68 | 4099.85 | 4238.69 |
| Attente moyenne (min) | 0.267 | 0.278 | 0.288 | 0.544 |
| Attente P95 (min) | 1.791 | 1.846 | 1.940 | 3.339 |
| Routage AI | 86.53% | 86.53% | 73.74% | 67.67% |
| Routage HUMAN | 11.78% | 11.75% | 22.86% | 32.33% |
| HUMAN libre face à AI | 0 | 0 | 4661 | 6951 |
| Reward métier commun V1 | 1541.00 | 1535.49 | 1591.30 | 1533.78 |

## Arbitrage V3 par score IA

| Bande | n | AI | HUMAN | WAIT | CALLBACK | Résolution correcte | Fausse IA/état |
|---|---:|---:|---:|---:|---:|---:|---:|
| 0.00_0.30 | 2250 | 31.29% | 68.67% | 0.00% | 0.04% | 92.89% | 3.78% |
| 0.30_0.50 | 7161 | 71.57% | 28.43% | 0.00% | 0.00% | 88.23% | 7.89% |
| 0.50_0.65 | 8842 | 90.09% | 9.91% | 0.00% | 0.00% | 88.12% | 8.73% |
| 0.65_1.00 | 13599 | 98.50% | 1.50% | 0.00% | 0.00% | 91.68% | 5.82% |

## Inférence appariée V3 − V1

- Résolution correcte : +0.700 point, IC95 [+0.576, +0.835].
- Fausses IA/jour : -15.525, IC95 [-17.150, -13.975].
- Reward commun : +50.30, IC95 [+39.82, +60.48].

## Conclusion

- **Hypothèse comportementale V3 confirmée : OUI.**
- **Amélioration métier démontrée : NON.**
- **V3 recommandée pour le dashboard : NON.**

Le verdict suit strictement les critères préenregistrés. Aucun résultat TEST n'a été consulté et le dashboard reste inchangé.

## Diagnostic comportemental détaillé

Sur 31 852 situations finales où AI et HUMAN sont simultanément autorisées, V3 choisit librement HUMAN 4 661 fois (14,63 %). Un conseiller est immédiatement libre dans 4 213 de ces cas (90,39 %). Parmi les choix HUMAN, 4 457 ont un score IA inférieur à 0,65 : 1 545 sous 0,30, 2 036 entre 0,30 et 0,50, et 876 entre 0,50 et 0,65. Les 204 autres se situent à 0,65 ou plus. Le score médian des choix HUMAN est 0,381 (P05 0,115 ; P95 0,640 ; min 0 ; max 1).

La politique n'est plus saturée de façon anormale vers AI. Sur les états d'arbitrage, la moyenne pondérée est P(AI)=0,8378 et P(HUMAN)=0,1434. La corrélation score IA/P(AI) vaut +0,549 et score IA/P(HUMAN) −0,529. Par bande, P(HUMAN) moyenne décroît de 0,617 sous 0,30 à 0,019 au-dessus de 0,65. Toutes les probabilités sont finies, normalisées et issues du même masque que l'action déterministe.

Le reward V3 est effectivement attribué : sur le DEV final, 344,875 décisions AI à risque par jour reçoivent en moyenne −307,96 points bruts/jour, exactement sur les actions AI avec score inférieur à 0,65. Ce terme est présent dans la transition SMDP et PPO reçoit le total divisé par 100. Le reward V3 moyen propre est 1 283,34, mais il n'est pas utilisé pour comparer les politiques ; le tableau utilise le reward V1 commun.

Les 200 derniers épisodes d'entraînement montrent 71,69 % AI, 22,78 % HUMAN, 0,99 % WAIT et 4,54 % CALLBACK. V3 n'a donc pas simplement remplacé AI par HUMAN : elle utilise encore majoritairement AI et conserve les autres actions.

## CALLBACK et qualité complémentaire

V3 programme 32,40 callbacks/jour : 27,60 succès, 0,575 dropout, 4,025 échecs au maximum de tentatives, 0,125 expiration de fenêtre et 0,075 deadline manquée ; aucun callback non terminé. Les issues se réconcilient avec les callbacks programmés sur les 40 jours. Le taux apparent de résolution au niveau instance est 96,746 %, à ne pas confondre avec la résolution réellement correcte. Le taux moyen de deadline manquée est 0,0066 %.

## Comparaisons statistiques

Face à V2, V3 gagne +0,785 point de résolution correcte (IC95 +0,632 à +0,947), réduit les fausses IA de 15,525/jour (IC95 −17,100 à −13,975) et gagne +55,81 points de reward commun (IC95 +44,79 à +67,19).

Face à RulePolicy, V3 gagne +0,752 point de résolution correcte (IC95 +0,488 à +1,014), réduit l'abandon de 1,540 point et gagne +57,52 points de reward commun (IC95 +40,52 à +75,45). Cependant, V3 produit 6,025 fausses IA/jour de plus (IC95 +4,875 à +7,300). Elle n'est donc pas meilleure que RulePolicy selon le critère préenregistré, qui exige aussi une baisse des fausses IA.

Face à V1, le temps humain augmente de 468,80 minutes/jour (+12,91 %), l'attente moyenne de 0,0215 minute et le P95 de 0,149 minute ; l'abandon baisse de 0,132 point. Ces garde-fous passent. Le seul garde-fou échoué est celui des dossiers non terminés : 0,525/jour contre 0,475, soit +0,05/jour (deux dossiers supplémentaires sur 40 jours). Même si cet écart est petit, la règle préenregistrée était stricte et interdit de conclure à une amélioration métier démontrée.

## Exemples réels de décisions

- HUMAN libre : seed 12040, contact C00000, t=0,634 min, score IA 0,464, 8 conseillers libres, file 0. Probabilités AI 0,0206, HUMAN 0,9278, WAIT 0,0139, CALLBACK 0,0377. Action HUMAN, issue RESOLVED_HUMAN.
- AI à score élevé : des exemples réels sont enregistrés dans `dev_evaluation_summary.json`; V3 conserve massivement AI dans la bande ≥0,65 (98,50 %).
- Congestion et WAIT/CALLBACK : les exemples exacts avec seed, contact, heure, masque, probabilités et issue sont enregistrés dans `dev_evaluation_summary.json`. Le superviseur est désactivé : toutes les décisions rapportées sont celles de la politique ou des baselines, aucune n'est imposée par le superviseur.

## Réponses aux questions essentielles

1. V3 choisit HUMAN lorsque AI est autorisée : **oui**.
2. Nombre : **4 661 fois**, dont 4 213 avec conseiller immédiatement libre.
3. Scores : 4 457 choix sous 0,65 ; médiane 0,381 ; 204 choix à 0,65 ou plus.
4. Les fausses IA diminuent face à V1 : **oui**, −15,525/jour, IC95 entièrement négatif.
5. La résolution correcte augmente : **oui**, +0,700 point, IC95 entièrement positif.
6. Les abandons augmentent : **non**, ils baissent de 0,132 point face à V1.
7. L'attente augmente : **légèrement**, +0,0215 min en moyenne et +0,149 min au P95, sous les limites.
8. Le temps humain augmente : **oui**, +468,80 min/jour, soit +12,91 %, sous la limite de 25 %.
9. V3 est meilleure que V1 : **pas démontrée selon le critère global figé**, malgré trois gains statistiquement étayés, car le garde-fou non-terminés échoue.
10. V3 est meilleure que RulePolicy : **non selon le critère figé**, car elle conserve davantage de fausses IA.
11. Les gains de résolution, fausses IA et reward face à V1 sont statistiquement étayés par bootstrap apparié ; le verdict global reste négatif.
12. Recommandation dashboard : **NON à ce stade**. Conserver PPO V1 et présenter V3 comme résultat expérimental prometteur mais non déployable selon le protocole.

## Limites et analyse de l'échec du niveau 2

Faits démontrés : V3 exploite le score, désature la politique, route librement vers HUMAN, réduit les fausses IA face à V1/V2 et améliore la résolution et le reward commun. Elle ne satisfait pas le garde-fou strict des non-terminés et reste moins prudente que Rules sur les fausses IA.

Hypothèses plausibles : la pénalité immédiate est assez visible pour structurer les probabilités, tandis que les récompenses terminales et l'état de capacité expliquent les choix AI/HUMAN résiduels. Les choix HUMAN à score élevé montrent que le score n'est pas l'unique variable utilisée. WAIT et CALLBACK ne semblent pas être une échappatoire dominante.

Limites non résolues : les avantages PPO par transition n'ont pas été instrumentés séparément ; l'influence causale est inférée de l'intervention unique et du changement comportemental, pas d'une décomposition d'avantage. Une seule seed d'entraînement empêche d'estimer la variance inter-entraînements. Les scores et paramètres restent synthétiques, sans validation réelle ni TEST protégé.
