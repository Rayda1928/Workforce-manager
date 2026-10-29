# Préparation d'intégration dashboard — aucune intégration effectuée

- Checkpoint candidat : `artifacts/ppo_v3_risk_aware/training/checkpoints/step_2700000.zip`
- Configuration de simulation V3 : `artifacts/ppo_v3_risk_aware/resolved_config.yaml`
- Observation : `obs_encoder_v1`, 43 dimensions, ordre inchangé, score IA index 23.
- Actions et masques : AI/HUMAN/WAIT/CALLBACK, calcul de masque V1 inchangé.
- Chargement : `SMDPMaskablePPO.load(checkpoint, device="cpu")`, puis `PPORoutingPolicy(model)`.
- Dépendances : identiques à PPO V1/V2 (`torch`, `sb3-contrib`, `stable-baselines3`, `gymnasium`).
- Test d'inférence : chargement, observation 43-D, masque booléen 4-D, action déterministe valide ; couvert par la sélection et l'évaluation finales.
- Changement backend minimal ultérieur : rendre le chemin du checkpoint et le fichier de configuration sélectionnables sans remplacer la valeur PPO V1 par défaut.
- Métriques suggérées : score IA, probabilités AI/HUMAN, action, disponibilité humaine, taux HUMAN libre, fausses IA, résolution correcte, attente et minutes humaines.
- Exemple HUMAN libre : seed 12040, contact C00000, score 0,4642, 8 conseillers libres, P(HUMAN)=0,9278, issue RESOLVED_HUMAN.

Décision actuelle : **ne pas intégrer V3** ; le critère global préenregistré n'est pas satisfait. PPO V1 reste la référence du dashboard.
