"""Rattache les catégories, puis les articles, aux spécialités médicales."""

from __future__ import annotations

from collections import deque

from . import regles
from .validateur import nom_categorie


def distances(
    categories: dict[int, str], enfants: dict[int, list[int]]
) -> dict[int, dict[str, int]]:
    """Pour chaque catégorie : {spécialité: nombre de pas depuis sa racine}.

    Le graphe de Wikipédia a des boucles : chaque catégorie n'est vue qu'une fois
    par spécialité, au plus court. On ne traverse ni les catégories générales
    (« Médecine »), ni la racine d'une autre spécialité.
    """
    racines = {c: set(directes(titre)) for c, titre in categories.items()}
    generales = {
        c for c, titre in categories.items() if nom_categorie(titre) in regles.DEPART and not racines[c]
    }
    resultat: dict[int, dict[str, int]] = {}
    for specialite, _, _ in regles.SPECIALITES:
        famille = {specialite} | regles.COMPREND.get(specialite, set())
        vues = {c: 0 for c in categories if specialite in racines[c]}
        file = deque(vues)
        while file:
            categorie = file.popleft()
            distance = vues[categorie] + 1
            # La racine d'une autre spécialité arrête le parcours, sauf si elle est
            # aussi la nôtre (« Neuroanatomie », pour l'anatomie).
            etrangere = specialite not in racines[categorie] and racines[categorie] - famille
            if distance > regles.DISTANCE_MAX or etrangere:
                continue
            for enfant in enfants.get(categorie, ()):
                if enfant not in vues and enfant not in generales:
                    vues[enfant] = distance
                    file.append(enfant)
        for categorie, distance in vues.items():
            resultat.setdefault(categorie, {})[specialite] = distance
    return resultat


def classer(rattachements: list[dict[str, int]]) -> list[tuple[str, bool]]:
    """[(spécialité, principale)]. La plus proche est la principale."""
    plus_proches: dict[str, int] = {}
    for rattachement in rattachements:
        for specialite, distance in rattachement.items():
            if distance < plus_proches.get(specialite, 99):
                plus_proches[specialite] = distance
    if not plus_proches:
        return [(regles.NON_CLASSE, True)]
    # Une spécialité très lointaine n'apporte rien si une autre est directe.
    minimum = min(plus_proches.values())
    gardees = sorted((d, s) for s, d in plus_proches.items() if d <= minimum + 1)
    return [(specialite, rang == 0) for rang, (_, specialite) in enumerate(gardees)]


def directes(titre: str) -> dict[str, int]:
    nom = nom_categorie(titre)
    return {s: 0 for s, _, expression in regles.SPECIALITES if expression.search(nom)}
