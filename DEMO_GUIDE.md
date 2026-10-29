# DEMO GUIDE — Ozone Voyages · Centre de relation client (routage PPO V3 Risk-Aware)

Durée : 5 à 7 minutes. La page est celle du dashboard V1 : une seule page en français, avec, de haut en bas :
- l'en-tête ;
- les indicateurs ;
- le suivi des demandes clients et le parcours d'un contact ;
- les graphiques d'activité ;
- le superviseur.

Toutes les décisions de routage sont prises par PPO V3 Risk-Aware.

Les exemples ci-dessous sont des **traces réelles** de la journée « Manque de conseillers » (HUMAN_SHORTAGE, seed 9015).
C'est la première journée de ce type, choisie automatiquement par la fenêtre « Préparer une démonstration ». Elle a été
retenue pour illustrer le fonctionnement, pas pour évaluer la politique.

## 0. Avant la séance

```powershell
cd C:\Users\bouda\Desktop\PI2\callverse-workforce-rl
powershell -ExecutionPolicy Bypass -File demo\run_dashboard.ps1   # puis http://localhost:8501
```

- Si une erreur rouge « PPO V3 Risk-Aware n'a pas pu être chargé » apparaît, ne pas présenter : le modèle est bloqué
  volontairement, et aucune autre politique ne le remplace.
- La journée 9015 n'est proposée automatiquement que si aucune journée « Manque de conseillers » n'a encore été lancée
  depuis le démarrage du service. En cas de doute, relancer le service.
- Ouvrir **🎬 Préparer une démonstration**, choisir « Manque de conseillers », vitesse **Rapide**, puis cliquer sur
  ▶ Démarrer.

## 1. Introduction (≈ 45 s)

> « Ozone Voyages utilise un Workforce Manager basé sur le Reinforcement Learning. Pour chaque demande, l'agent PPO V3
> analyse le contexte observable et choisit entre assistant IA, conseiller humain, mise en attente ou rappel. Le Digital
> Twin simule le centre : clients, conseillers, rappels ; aucune donnée réelle. »

Montrer dans l'en-tête l'heure simulée, le scénario, la **politique active (PPO V3 Risk-Aware)** et l'état du
superviseur.

## 2. Indicateurs, vers 11:00 (≈ 1 min)

Mettre en **⏸ Pause** vers 11:00.

Montrer :
- **Contacts reçus**, **Décisions vers l'IA**.
- **Taux de résolution observé** : sa note sépare les résolutions confirmées des résolutions IA apparentes.
  > « Une résolution IA apparente peut encore se révéler fausse. »
- **Taux d'abandon** (abandons / contacts reçus), **Demandes en attente**, **Conseillers disponibles**.

## 3. Suivi des demandes : quatre contacts réels (≈ 2 min)

Taper l'identifiant dans la recherche, puis cliquer sur la ligne. Le parcours s'affiche à droite.

### C00071 — conseiller humain choisi alors que l'IA était autorisée (09:32)
- **Analyse :** score IA estimé 34 %.
- **Charge du centre :** 7 conseillers disponibles.
- **Décision :** conseiller humain, politique utilisée PPO V3 Risk-Aware.
- **Parcours :** résolue par un conseiller à 09:45.

### C00096 — assistant IA, score élevé (10:02)
- **Analyse :** score 83 %.
- **Parcours :** résolution IA apparente à 10:03.

### C00027 — erreur IA découverte (08:51)
- **Analyse :** score 64 %.
- **Décision :** assistant IA.
- **Parcours :** résolution apparente à 08:59, puis fausse résolution IA découverte à 09:48.
- **À dire :** c'est pour cela qu'une résolution apparente n'est pas un succès confirmé.

### C00146 — conseiller humain sans conseiller libre (10:50)
- **Charge du centre :** 0 conseiller disponible.
- **Décision :** l'attente et le rappel n'étaient pas autorisés (demande urgente à échéance courte) ; la demande entre en
  file.
- **Parcours :** prise en charge à 10:51, résolue à 11:00.

### Exemples de secours
- **Rappel résolu (C00266, 12:19) :** l'IA n'était pas autorisée car le client demandait un conseiller.
- **Rappel échoué (C00223, 11:43) :** deux tentatives sans réponse.
- **Échec IA puis conseiller (C00020, 08:37).**
- **Abandon (C00326, 12:58).**

## 4. Activité, routage et superviseur, vers 17:45 (≈ 1 min 30)

Reprendre à vitesse Normale jusqu'à environ 17:45, puis mettre en pause.

Montrer :
- **Indicateurs :** 0 conseiller disponible et une occupation de 100 % pendant le manque de conseillers. Entre 15:00 et
  18:00, 183 décisions sont prises sans aucun conseiller libre.
- **Graphiques :** l'activité, le **routage** (en fin de journée AI 610, HUMAN 204, CALLBACK 19, **attente 0**), et les
  ressources et l'attente.
  > « PPO V3 n'a jamais choisi la mise en attente sur nos 90 journées de démonstration. »
- **Superviseur :**
  - le dernier contrôle ;
  - les alertes de 17:30 (hausse de la file, 51 %) et 18:15 (taux d'abandon, 16 %), toutes deux suivies de « PPO V3
    maintenu » ;
  - aucune intervention ce jour-là.

## 5. Fin de journée (≈ 45 s)

Passer en vitesse Rapide jusqu'à 21:00, puis cliquer sur **📋 Consulter le bilan**.

| Indicateur | Valeur |
|---|---|
| Contacts reçus | 833 |
| Abandons | 18 (2,2 %) |
| Contacts non terminés | **3** |

Les 3 contacts non terminés sont des retours de clients arrivés à 20:23, 20:55 et 20:59 (C00740-R1, C00774-R1,
C00589-R1), encore en traitement à 21:00. Dans la liste, filtrer le statut **« Non terminé à la fermeture »** : ils ne
sont ni résolus ni abandonnés, et la journée n'est pas prolongée.

## 6. Limites scientifiques à mentionner

- Tout est simulé : les paramètres sont synthétiques et non calibrés, et aucune validation n'a été faite sur données
  réelles ni sur le TEST protégé.
- PPO V3 a été entraîné avec une seule seed et évalué sur 40 journées DEV, sans superviseur. Résultats moyens :
  - résolution correcte 94,04 % ;
  - 55,35 fausses résolutions IA par jour ;
  - abandon 2,70 %.
- Le verdict préenregistré est : comportement confirmé, mais **amélioration métier non démontrée**, car le garde-fou des
  dossiers non terminés n'est pas passé.
- La journée 9015 est une illustration, pas une mesure de performance.
- Le superviseur intervient rarement avec V3 : une seule proposition sur 90 journées de démonstration (journée de
  surcharge, seed 9089).
