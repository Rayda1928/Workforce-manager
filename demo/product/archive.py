"""Archive des journées terminées pour l'historique des clients : la page les retrouve après un redémarrage du service.

Un fichier JSON par date (demo/archive/historique/<date>.json, ou DEMO_ARCHIVE_DIR), écrit à la fin de chaque journée
simulée à partir des mêmes vues que l'historique en direct (product/business.py) ; rejouer une date remplace son
fichier. Un index (index.json) donne le libellé des journées sans relire les fichiers. Seules les ARCHIVE_MAX journées
les plus récentes sont gardées. Lecture seule ensuite : faits enregistrés, rien n'est recalculé ni inventé.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from product import business as B

ARCHIVE_MAX = 30
_cache: dict[str, tuple[float, dict[str, Any]]] = {}  # fichier -> (mtime, contenu) : la page relit la même journée


def dossier() -> Path:
    return Path(os.environ.get("DEMO_ARCHIVE_DIR") or Path(__file__).resolve().parents[1] / "archive" / "historique")


def _ecrire(path: Path, data: Any) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, default=lambda o: o.item() if hasattr(o, "item") else str(o)),
                   encoding="utf-8")
    tmp.replace(path)  # jamais de fichier à moitié écrit


def _index() -> dict[str, dict[str, str]]:
    try:
        return json.loads((dossier() / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def sauver(day) -> Path:
    """Archive l'historique complet de la journée : lignes de contact et fiche de chaque client."""
    rows = B.contact_rows([day])
    date = day.date.isoformat()
    data = {"date": date, "jour": B.jour_fr(day), "scenario": B.scenario_fr(day), "contacts": rows,
            "fiches": {c["client"]: B.historique_client(day, c["client"], rows) for c in B.historique_clients(rows)}}
    d = dossier()
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{date}.json"
    _ecrire(path, data)
    index = _index()
    index.pop(date, None)  # une date rejouée devient la plus récente
    index[date] = {"jour": data["jour"], "scenario": data["scenario"], "enregistree": datetime.now().isoformat(timespec="seconds")}
    for old in list(index)[:-ARCHIVE_MAX]:
        index.pop(old)
        (d / f"{old}.json").unlink(missing_ok=True)
    _ecrire(d / "index.json", index)
    return path


def jours() -> list[dict[str, Any]]:
    """Journées archivées, de la plus ancienne à la plus récente (ordre d'enregistrement)."""
    return [{"date": date, "jour": x["jour"], "scenario": x["scenario"]} for date, x in _index().items()
            if (dossier() / f"{date}.json").exists()]


def charger(date: str) -> dict[str, Any] | None:
    path = dossier() / f"{date}.json"
    try:
        mtime = path.stat().st_mtime
        if str(path) in _cache and _cache[str(path)][0] == mtime:
            return _cache[str(path)][1]
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):  # absente ou illisible : la journée n'est simplement pas proposée
        return None
    _cache.clear()
    _cache[str(path)] = (mtime, data)
    return data
