# Ozone Voyages — Workforce Manager (PPO V3 Risk-Aware) : livraison en conteneur

Ce document s'adresse à l'équipe qui reçoit la démonstration pour l'intégrer. Il décrit :
- ce que contient l'image ;
- comment la charger et la lancer ;
- les points d'accès disponibles ;
- les contraintes à respecter.

## 1. Contenu de la livraison

| Fichier | Rôle |
|---|---|
| `ozone-voyages-wfm_v3.tar.gz` | Image Docker `ozone-voyages-wfm:v3` (linux/amd64, CPU uniquement), exportée avec `docker save` |
| `ozone-voyages-wfm_v3.tar.gz.sha256` | Empreinte SHA-256 de l'archive, pour vérifier qu'elle n'a pas été altérée pendant le transfert |
| `docker-compose.yml` | Lancement des deux services à partir de l'image |
| `conteneurisation.md` | Ce document |

L'image est construite à partir du `Dockerfile` à la racine du projet. Elle contient deux services :
- **`api`** : le service Workforce Manager (FastAPI / Uvicorn, port 8000). Il simule le centre de contact (Digital Twin)
  et route chaque demande avec **PPO V3 Risk-Aware**.
- **`dashboard`** : le dashboard métier en français (Streamlit, port 8501). Il ne fait que consommer l'API.

Les deux services utilisent la même image ; seule la commande de démarrage change.

### Ce que contient l'image (`/app`, 28 Mo hors Python)

- **`src/callverse_workforce/`** : le simulateur et l'agent, en lecture seule.
- **`configs/`** : la configuration de la journée.
- **`demo/`** : le service, le dashboard et les tests de la démonstration.
- **`demo/models/ppo_v3_risk_aware/step_2700000.zip`** : le seul checkpoint présent.
  - SHA-256 : `36b4659c84a996d9d6f46117843ff23a87bb3c7e59785644e4fc2c67fdd56fe5`.
  - L'empreinte est vérifiée à la construction de l'image (le build échoue sinon) et à chaque chargement du modèle.
- **10 fichiers figés** d'`artifacts/` et `reports/` : les paramètres du superviseur, les résultats affichés par
  `/performance`, et deux fichiers lus uniquement par les tests.

Cette liste est le résultat d'une mesure, pas d'une supposition : chaque fichier ouvert a été enregistré pendant une
journée complète et un appel à chaque point d'accès, puis la suite de tests a été lancée dans l'image.

L'image ne contient **ni le checkpoint PPO V1**, ni les 600 Mo d'artefacts d'expérimentation, ni `.git`, ni
d'environnement virtuel.

Les dépendances Python sont celles de `demo/requirements.txt`, épinglées à l'identique de l'environnement de
développement : Python 3.12, torch 2.14.1+cpu, stable-baselines3 2.9.0, sb3-contrib 2.9.0, Streamlit 1.66.1,
FastAPI 0.162.0. Les services tournent sous un utilisateur non-root (`ozone`, uid 10001).

## 2. Recevoir et lancer

Prérequis : Docker Engine 24 ou plus récent avec le plugin Compose. Prévoir environ 2 Go de disque et 2 Go de RAM.

```bash
sha256sum -c ozone-voyages-wfm_v3.tar.gz.sha256        # doit afficher : OK
docker load -i ozone-voyages-wfm_v3.tar.gz              # -> Loaded image: ozone-voyages-wfm:v3
docker compose -p ozone up -d                           # dans le dossier du docker-compose.yml
docker compose -p ozone ps                              # api : "healthy" en 10 à 30 s
```

- Dashboard : http://localhost:8501
- API : http://localhost:8000 (documentation interactive : http://localhost:8000/docs)

**Ports occupés.** Si 8000 ou 8501 sont déjà pris sur la machine hôte, ils se changent sans modifier le fichier :

```bash
API_PORT=8010 DASHBOARD_PORT=8601 docker compose -p ozone up -d
```

Le dashboard joint toujours l'API par le réseau interne de Compose (`http://api:8000`), quels que soient les ports de
l'hôte.

**Arrêt :** `docker compose -p ozone down`.

**Santé.** Le service `api` n'est déclaré `healthy` que lorsque `/biz/model` répond `"ok": true`, c'est-à-dire PPO V3
chargé et vérifié. Le dashboard ne démarre qu'à ce moment-là.

## 3. Points d'accès utiles à l'intégration

Toutes les réponses sont en JSON. Les libellés métier sont en français.

| Méthode et chemin | Rôle |
|---|---|
| `GET /biz/model` | État du modèle : `ok`, nom, checkpoint, SHA-256, dimension d'observation (43), indice du score IA (23), cause de l'erreur éventuelle |
| `GET /health` | Vivacité du service |
| `GET /live/types` | Types de journée disponibles (normale, pic de demandes, manque de conseillers…) |
| `POST /live/start` | Démarrer une journée. Corps : `{"family": "HUMAN_SHORTAGE", "seed": 9015}`, la seed est facultative |
| `POST /live/pause`, `POST /live/resume`, `POST /live/speed` | Contrôle de l'horloge simulée |
| `POST /live/advance?minutes=N` | Avancer une journée en pause de N minutes simulées (au plus 120) |
| `POST /live/reset` | Revenir à l'état initial |
| `GET /biz/overview` | En-tête et indicateurs de la journée en cours |
| `GET /biz/contacts`, `GET /biz/contact/{date}/{id}` | Liste des demandes et parcours détaillé d'un contact |
| `GET /biz/decisions`, `GET /biz/effectifs`, `GET /biz/supervision` | Décisions de routage (proposition PPO V3 et action exécutée), ressources, superviseur |
| `GET /biz/charts`, `GET /biz/bilan`, `GET /biz/cloture` | Séries des graphiques, bilan et dossiers non terminés de fin de journée |
| `POST /live/manager` | Réponse du responsable à une proposition du superviseur (`{"decision": "approve"}` ou `"refuse"`) |

La liste complète, avec les schémas, est dans `/docs`.

**Variables d'environnement**

| Variable | Valeur par défaut | Effet |
|---|---|---|
| `DEMO_API_URL` | `http://api:8000` dans Compose | Adresse de l'API utilisée par le dashboard |
| `DEMO_LIVE_AUTOSTART` | `1` | Mettre `0` pour que l'horloge simulée ne démarre pas avec le service |
| `API_PORT`, `DASHBOARD_PORT` | `8000`, `8501` | Ports publiés sur l'hôte |

## 4. Contraintes à connaître

- **Une seule instance de l'API.** La journée simulée est gardée en mémoire dans le processus. Ne pas mettre plusieurs
  répliques derrière un répartiteur de charge : chaque réplique simulerait une journée différente.
- **Aucune persistance.** Un redémarrage du conteneur repart d'une journée vierge. C'est voulu pour une démonstration :
  aucun volume n'est nécessaire.
- **Aucune authentification.** L'API et le dashboard sont prévus pour un réseau de démonstration. Ils ne doivent pas
  être exposés sur Internet sans un proxy authentifiant.
- **Seeds protégées.** Le service refuse les seeds réservées aux tests scientifiques. Seules les journées de
  démonstration (9010–9099) sont jouées.
- **Échec du modèle.** Si le checkpoint PPO V3 est absent ou altéré, l'API répond 503 avec la cause, et le dashboard
  affiche une erreur bloquante. Il n'y a aucune bascule vers une autre politique.
- **Données.** Tout est simulé, avec des paramètres synthétiques ; aucune donnée client réelle n'est utilisée. Les
  limites scientifiques sont décrites dans `docs/dashboard_v3_validation.md`.

## 5. Vérification dans l'image

La suite de tests de la démonstration peut être lancée dans l'image :

```bash
docker run --rm ozone-voyages-wfm:v3 python -m pytest -p no:cacheprovider -q /app/demo/tests \
    --ignore=/app/demo/tests/test_portable.py
```

`test_portable.py` est exclu car il vérifie la présence du checkpoint PPO V1. Celui-ci ne sert qu'à la démo en terminal
`demo/run_demo.py` et n'est volontairement pas dans l'image.

## 6. Continuer le développement avec Docker (sans installer Python)

Il suffit de cloner le dépôt (branche `v3-dashboard`) et d'avoir Docker. Le fichier `docker-compose.dev.yml` utilise la
même image, mais le code vient du clone : chaque modification est prise en compte sans reconstruire l'image.
- **Le service** redémarre quand un fichier de `demo/api`, `demo/product` ou `src/` change.
- **Le dashboard** se recharge à l'enregistrement.

```bash
git clone -b v3-dashboard https://github.com/Rayda1928/Workforce-manager.git
cd Workforce-manager
docker compose -f docker-compose.dev.yml up --build        # 1re fois : environ 5 min (téléchargement de torch)
# dashboard : http://localhost:8501   API : http://localhost:8000/docs
```

**Shell de travail.** Un terminal avec l'environnement Python du projet (torch, stable-baselines3, sb3-contrib, simpy…),
pour les tests et les scripts :

```bash
docker compose -f docker-compose.dev.yml run --rm shell
python -m pytest -p no:cacheprovider -q demo/tests --ignore=demo/tests/test_portable.py   # dans le shell
```

**Tests du simulateur (`tests/`).** Ils ne passent pas dans un clone neuf, pour deux raisons :
- ils lisent les artefacts d'expérimentation, qui ne sont pas dans git ;
- certains lisent des chemins absolus Windows enregistrés dans les fichiers figés (par exemple
  `tests/integration/test_final_test_v1_1.py`).

C'est une limite du dépôt, pas de Docker.

**À savoir**
- **Sous Linux**, exécuter d'abord `export UID GID`, pour que les fichiers créés dans le clone appartiennent à
  l'utilisateur. Sous Windows et macOS (Docker Desktop), ce n'est pas nécessaire.
- **Nouvelle dépendance.** Pour en ajouter une, l'écrire dans `demo/requirements.txt`, avec une version épinglée, puis
  relancer avec `--build`.
- **`artifacts/`** n'est que partiellement dans git (environ 600 Mo, ignorés). La démo et les tests de `demo/` n'ont
  besoin que des fichiers suivis. Pour relancer les expériences, ou la démo terminal `demo/run_demo.py` (qui utilise PPO
  V1), copier le dossier `artifacts/` reçu à part à la racine du clone : il est visible tout de suite dans le
  conteneur.
- **Le dossier `demo/.venv`** d'une machine Windows ne sert à rien ici et ne doit pas être copié.

## 7. Reconstruire l'image (côté émetteur)

À la racine du projet :

```bash
docker build -t ozone-voyages-wfm:v3 .
docker save ozone-voyages-wfm:v3 | gzip > ozone-voyages-wfm_v3.tar.gz
sha256sum ozone-voyages-wfm_v3.tar.gz > ozone-voyages-wfm_v3.tar.gz.sha256
```

`.dockerignore` fonctionne en liste blanche : seuls les fichiers décrits au §1 sont envoyés au build.
