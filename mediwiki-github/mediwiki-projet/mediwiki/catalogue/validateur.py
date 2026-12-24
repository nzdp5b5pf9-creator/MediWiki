"""Décide si un article est un sujet médical.

Deux preuves indépendantes sont exigées. Une seule : à revoir, jamais tiré.
"""

from __future__ import annotations

from typing import Any, NamedTuple

from ..wikimedia.requetes import Entite
from . import regles

VALIDE, A_REVOIR, REJETE = "valide", "a_revoir", "rejete"


class Verdict(NamedTuple):
    statut: str
    motif: str | None = None
    preuves: tuple[str, ...] = ()


def nom_categorie(titre: str) -> str:
    return titre.removeprefix("Catégorie:")


def branche_exclue(titre: str) -> str | None:
    """Motif pour ne pas explorer cette catégorie."""
    nom = nom_categorie(titre)
    for motif, expression in regles.BRANCHES_EXCLUES + regles.CATEGORIES_EXCLUES:
        if expression.search(nom):
            return motif
    return None


def exclure_sans_wikidata(page: dict[str, Any]) -> str | None:
    """Motifs lisibles directement sur Wikipédia."""
    if "missing" in page:
        return "supprime"
    if page.get("redirect"):
        return "redirection"
    if page.get("ns") != 0:
        return "categorie"
    if "disambiguation" in page.get("pageprops", {}):
        return "homonymie"
    if regles.TITRE_LISTE.search(page["title"]):
        return "liste"
    noms = [nom_categorie(c["title"]) for c in page.get("categories", [])]
    for motif, expression in regles.CATEGORIES_EXCLUES:
        if any(expression.search(nom) for nom in noms):
            return motif
    return None


def exclure_par_wikidata(entite: Entite) -> str | None:
    for motif, natures in regles.NATURES_EXCLUES.items():
        if entite.natures & natures:
            return motif
    if "P569" in entite.proprietes:  # date de naissance
        return "personne"
    if "P159" in entite.proprietes:  # siège
        return "organisation"
    if "P625" in entite.proprietes:  # coordonnées géographiques
        return "lieu"
    if "P1476" in entite.proprietes and entite.proprietes & {"P50", "P123", "P577", "P57", "P161"}:
        return "oeuvre"
    return None


def preuves_wikidata(entite: Entite) -> tuple[str, ...]:
    preuves = [nom for p, nom in regles.PROPRIETES_MEDICALES.items() if p in entite.proprietes]
    preuves += [nom for q, nom in regles.NATURES_MEDICALES.items() if q in entite.natures]
    if any(b.startswith(regles.BRANCHES_MESH) for b in entite.mesh):
        preuves.append("branche médicale du MeSH")
    if not preuves:
        indices = [nom for p, nom in regles.INDICES.items() if p in entite.proprietes]
        if len(indices) >= 2:
            preuves = [" et ".join(indices)]
    return tuple(dict.fromkeys(preuves))


def juger(portails: set[str], entite: Entite | None) -> Verdict:
    """Pour un article qu'aucun motif n'exclut."""
    if entite is not None and (motif := exclure_par_wikidata(entite)):
        return Verdict(REJETE, motif)
    suivi = tuple(
        "portail " + p.removeprefix("Catégorie:Portail:").removesuffix("/Articles liés")
        for p in regles.PORTAILS
        if p in portails
    )
    references = preuves_wikidata(entite) if entite is not None else ()
    if suivi and references:
        return Verdict(VALIDE, None, suivi + references)
    if suivi:
        return Verdict(A_REVOIR, "wikipedia_seul" if entite else "sans_wikidata", suivi)
    if references:
        return Verdict(A_REVOIR, "wikidata_seul", references)
    return Verdict(REJETE, "non_medical")
