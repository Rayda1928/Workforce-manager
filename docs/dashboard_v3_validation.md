# Ozone Voyages — Centre de relation client : migration du dashboard V1 vers PPO V3 Risk-Aware

Date : 29 octobre 2026. Périmètre : `demo/` du projet principal (`callverse-workforce-rl`, branche `v1-dashboard`),
modifications non commitées.

Rien d'autre n'a été modifié : aucun entraînement, et aucune modification du simulateur, du reward, des observations, des
masques, des scénarios, des checkpoints ni des données scientifiques.

**Principe : migration du modèle, pas refonte du produit.** L'interface est celle du dernier dashboard V1, commit
`549c345` : « Demo V1: Ozone Voyages business dashboard (single French page) ». Le moteur de décision est PPO V3
Risk-Aware.

Une version intermédiaire à cinq onglets a existé et a été abandonnée. Elle est sauvegardée, avec un patch, dans
`C:\Users\bouda\Desktop\PI2\backup_dashboard_v3_onglets_2026-10-29\`.

## 1. Interface restaurée

`demo/dashboard/metier/ozone.py`, `commun.py` et `main.py` ont été restaurés depuis `549c345`. Le même design est
conservé :
- l'en-tête ;
- les cartes d'indicateurs ;
- « À surveiller » ;
- le suivi des demandes avec ses filtres et le parcours en 7 étapes ;
- les graphiques d'activité, de routage, de ressources et de qualité ;
- le panneau Superviseur ;
- les fenêtres « Préparer une démonstration » et « Bilan ».

L'écart avec `549c345` dans `ozone.py` se résume à +26 / −11 lignes :
- **Modèle :** une erreur bloquante si PPO V3 ne peut pas être chargé.
- **Statut de fin de journée :** « Non terminé à la fermeture » est ajouté comme statut, dans le filtre et dans les
  badges.
- **Parcours :** quand la règle de prudence du superviseur a décidé, une note donne la proposition de PPO V3 et l'action
  exécutée.
- **Carte « Dernier contrôle » :** le libellé des échecs IA sépare les échecs visibles des fausses résolutions
  découvertes.
- **Textes :** « PPO » devient « PPO V3 ».

Dans `main.py`, le Lab technique (`app.py`) n'est plus enregistré, car il contient un sélecteur de politique et des
comparaisons PPO / RulePolicy / V1.1. Le fichier reste dans le dépôt.

`commun.py` est identique à `549c345`.

## 2. Chargement de PPO V3 (seul modèle RL des sessions du dashboard)

| Élément | Valeur |
|---|---|
| Checkpoint | `demo/models/ppo_v3_risk_aware/step_2700000.zip` (copié depuis `callverse-workforce-rl-v2/artifacts/ppo_v3_risk_aware/training/checkpoints/`) |
| SHA-256 | `36b4659c84a996d9d6f46117843ff23a87bb3c7e59785644e4fc2c67fdd56fe5`, vérifié à chaque chargement |
| Fiche | `demo/models/ppo_v3_risk_aware/model_card.json` ; preuves dans `evidence/` (hashes identiques à `final_manifest.json`) |
| Chargement | `SMDPMaskablePPO.load(path, device="cpu")` via `PPOPolicy` (`demo/api/model_v3.py`) |
| Observation | 43 dimensions, `obs_encoder_v1`, `ai_resolution_score` à l'indice 23 |
| Actions | AI, HUMAN, WAIT, CALLBACK |

**Aucun autre modèle.** `DemoSession` (`demo/api/session.py`) charge `V3.checkpoint()` et rien d'autre. Le code du
dashboard n'a plus aucun chemin vers le checkpoint V1.

**Échec de chargement.** Les cas suivants lèvent `ModelUnavailable` : fichier absent, SHA-256 différent, erreur de
chargement, espace d'observation ou d'actions incompatible.
- Le service répond 503 avec la cause.
- La page n'affiche que l'erreur.
- Aucune bascule n'a lieu, ni vers V1 ni vers RulePolicy.

**Compatibilité du simulateur.** Le simulateur des deux worktrees est identique, à deux exceptions près, sans effet sur
la dynamique :
- **le reward**, dont le terme V3 ne sert qu'à l'entraînement ;
- **un champ de journal** dans `ROUTING_DECISION`.

Les observations et les masques sont identiques.

**Preuve que les décisions affichées sont celles de V3.**
- **Recalcul en parallèle.** Pour chaque décision, la proposition de V3 est recalculée sur le même vecteur et le même
  masque. Sur les 90 journées de démonstration (seeds 9010–9099), les 82 073 décisions exécutées par PPO sont toutes
  identiques à cette proposition (0 écart).
- **Chaîne d'évaluation V3.** Une session « PPO seul » produit la même suite d'actions que
  `run_simulation(..., PPORoutingPolicy(model))`.

## 3. Corrections conservées (backend)

- **Indicateurs à l'heure simulée affichée**, à partir des seuls événements observables. Une résolution IA apparente
  n'est jamais comptée comme confirmée, et une fausse résolution découverte remplace la résolution apparente.
- **Proposition et action exécutée.** Pour chaque décision, la proposition de PPO V3 est enregistrée à côté de l'action
  exécutée et de `policy_used`. Une décision du superviseur n'est jamais présentée comme une décision de PPO.
- **Rappels :** programmés, tentatives, clients joints, résolus, échoués (tentatives épuisées, fenêtre expirée, client
  perdu, échéance), et rappels encore ouverts.
- **Dossiers non terminés à la fermeture :** contacts sans issue finale à 21:00. Leur liste est identique aux issues
  UNFINISHED du simulateur (testé).
- **Réconciliations avec la vérité terrain du simulateur**, lue après la fermeture et jamais injectée dans les
  observations :
  - résolutions IA apparentes = RESOLVED_AI + fausses résolutions réglées à l'horizon ;
  - résolutions confirmées = RESOLVED_HUMAN + RESOLVED_CALLBACK ;
  - temps conseiller = `human_busy_minutes`.

Les points d'accès `/biz/decisions`, `/biz/effectifs`, `/biz/cloture`, `/biz/retro` et `/biz/experimental` restent
disponibles dans le service. Ils ne sont pas affichés par la page V1.

## 4. Superviseur

Le superviseur est inchangé : configuration Phase F gelée, contrôle toutes les 15 min, alertes, what-if, proposition au
responsable, règle de prudence et secours technique.

Avec PPO V3, sur les 90 journées de démonstration :
- 104 alertes ;
- **une seule** proposition au responsable (seed 9089, journée de surcharge, 17:01, approuvée automatiquement) ;
- 69 décisions sous la règle de prudence ;
- aucun secours technique.

**Tests de mécanisme.** Le circuit d'approbation par le responsable est testé avec une **politique factice contrôlée**
(`demo/tests/stub_policy.py`, « toujours conseiller humain »), et non avec un checkpoint. Ce circuit ne dépend pas de la
politique : la politique factice ne sert qu'à déclencher une proposition. Elle n'est jamais utilisée par le dashboard.

## 5. Démonstration

La journée recommandée est **« Manque de conseillers », seed 9015**. C'est la première journée de ce type, choisie
automatiquement. Le déroulé est dans `DEMO_GUIDE.md`. Il s'agit d'une illustration, pas d'une évaluation.

## 6. Démarrage (Windows PowerShell)

```powershell
cd C:\Users\bouda\Desktop\PI2\callverse-workforce-rl
powershell -ExecutionPolicy Bypass -File demo\run_dashboard.ps1
# puis ouvrir http://localhost:8501
```

## 7. Tests

Commande : `demo\.venv\Scripts\python.exe -m pytest demo/tests`. Le résultat est dans le rapport de livraison.

| Fichier | Ce qui est vérifié |
|---|---|
| `test_v3_integration.py` | Modèle (chemin, SHA-256, MaskablePPO, 43-D, indice 23, masques, probabilités), égalité avec la chaîne d'évaluation V3, checkpoint altéré bloquant, KPI et vérité terrain, rappels, non terminés, reproductibilité |
| `test_ozone.py` | Tests d'origine de la page V1, adaptés à V3, plus trois tests : modèle indisponible bloquant, proposition PPO V3 affichée lors d'une intervention, filtre « Non terminé à la fermeture » ; aucune mention « PPO V1 », « e1_s500 » ou « PPO V2 » |
| Autres tests | `test_business.py`, `test_product.py`, `test_demo_api.py`, `test_portable.py` |

## 8. Limites

- **Verdict du protocole V3.** Le protocole conclut : comportement confirmé, **amélioration métier non démontrée**,
  dashboard non recommandé (garde-fou des dossiers non terminés : +0,05 par jour). L'utilisation de V3 est un choix de
  démonstration des auteurs.
- **WAIT.** V3 ne l'a jamais choisi sur les 90 journées de démonstration.
- **Superviseur.** Il a été calibré avec V1 et propose très rarement la prudence avec V3. Ses seuils n'ont pas été
  modifiés.
- **Données.** Elles sont synthétiques, sans validation sur données réelles ni sur le TEST protégé, et V3 a été entraîné
  avec une seule seed d'entraînement.
- **Hors dashboard.** La démo terminal `demo/run_demo.py` utilise toujours PPO V1, et `test_portable.py` vérifie encore
  la présence des artefacts V1 qu'elle lit. Le Lab (`dashboard/app.py`, `/performance`) affiche toujours les résultats
  V1.1, mais il n'est plus accessible depuis l'application.
