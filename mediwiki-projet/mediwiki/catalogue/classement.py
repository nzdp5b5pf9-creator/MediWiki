"""Rareté d'un article d'après ses consultations. Calcul pur, sans base ni réseau."""

from __future__ import annotations

from typing import Any

# (niveau, part de la population en dix-millièmes), du moins au plus consulté.
PARTS = [(1, 4000), (2, 2500), (3, 1500), (4, 1000), (5, 800), (6, 200)]


def classer(vues_par_mois: dict[int, float]) -> tuple[dict[int, int], list[dict[str, Any]]]:
    """({article: niveau}, seuils). Les plus consultés sont les plus rares.

    Des articles à égalité reçoivent toujours le même niveau, le plus courant des
    niveaux possibles : personne n'est « Mythique » grâce à un tri arbitraire.
    """
    ordre = sorted(vues_par_mois, key=lambda i: (vues_par_mois[i], i))
    limites, cumul = [], 0
    for niveau, part in PARTS:
        cumul += part
        limites.append((cumul * len(ordre), niveau))
    niveaux: dict[int, int] = {}
    precedente, niveau = None, 1
    for rang, article in enumerate(ordre):
        if vues_par_mois[article] != precedente:
            precedente = vues_par_mois[article]
            niveau = next(n for limite, n in limites if (rang + 0.5) * 10_000 < limite)
        niveaux[article] = niveau
    seuils = []
    for niveau, part in PARTS:
        valeurs = [vues_par_mois[a] for a, n in niveaux.items() if n == niveau]
        seuils.append({
            "niveau": niveau, "part": part, "nombre": len(valeurs),
            "minimum": round(min(valeurs), 1) if valeurs else None,
        })
    return niveaux, seuils
