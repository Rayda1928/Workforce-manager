"""Filtres du tableau des demandes (sans dépendance lourde : importé aussi par la page Streamlit)."""

from __future__ import annotations


def filter_rows(rows, canal=(), type_demande=(), affectation=(), statut=(), periode=(8.0, 21.0), jour=()) -> list[dict]:
    """Filtres de l'onglet « Gestion des demandes » (une liste vide = pas de filtre)."""
    lo, hi = periode
    keep = lambda v, sel: not sel or v in sel
    return [r for r in rows if keep(r["canal"], canal) and keep(r["type_demande"], type_demande)
            and keep(r["affectation"], affectation) and keep(r["statut"], statut) and keep(r["jour"], jour)
            and lo <= r["t"] / 60 + 8 <= hi]
