"""Récompenses de complétion : définitions et progression. Calcul pur."""

from __future__ import annotations

from dataclasses import dataclass

from .galerie import Compte, Galerie

CARTES_MIN = 5  # un domaine de trois cartes ne mérite pas une récompense
PALIERS_CARTES = (1, 25, 100, 250, 500, 1000, 2500)
PALIERS_GLOBAUX = (10, 25, 50, 100)
PALIERS_DOMAINE = (50, 100)

# Petits ensembles : une catégorie de Wikipédia chacun, existence vérifiée le 24/12/2026.
ENSEMBLES = {
    "neurotransmetteurs": ("Catégorie:Neurotransmetteur", "Tous les neurotransmetteurs"),
    "hormones": ("Catégorie:Hormone", "Toutes les hormones"),
    "vitamines": ("Catégorie:Vitamine", "Toutes les vitamines"),
    "nerfs_craniens": ("Catégorie:Nerf crânien", "Tous les nerfs crâniens"),
    "acides_amines": ("Catégorie:Acide aminé protéinogène", "Tous les acides aminés protéinogènes"),
    "muscles_membre_superieur": (
        "Catégorie:Muscle du membre supérieur", "Tous les muscles du membre supérieur",
    ),
}


@dataclass(frozen=True)
class Recompense:
    code: str
    groupe: str  # collection, domaine, ensemble, rarete
    titre: str
    description: str
    marque: str  # ce qui s'inscrit dans le médaillon
    obtenues: int
    requises: int
    attend_classement: bool  # total encore provisoire : pas décernée pour l'instant

    @property
    def gagnee(self) -> bool:
        return not self.attend_classement and self.obtenues >= self.requises


def _part(compte: Compte, pourcent: int) -> tuple[int, int]:
    disponibles = sum(compte.disponibles)
    return sum(compte.obtenues), -(-disponibles * pourcent // 100)


def lister(galerie: Galerie, domaines: dict[str, str], niveaux: dict[int, str]) -> list[Recompense]:
    """domaines : {identifiant: libellé} ; niveaux : {1: « Commun », …}."""
    attend = not galerie.complet
    obtenues = sum(galerie.total.obtenues)
    liste = [
        Recompense(
            f"cartes_{n}", "collection", "Première carte" if n == 1 else f"{n} cartes",
            "Obtenir une première carte." if n == 1 else f"Obtenir {n} cartes.",
            str(n), obtenues, n, False,
        )
        for n in PALIERS_CARTES
    ]
    if sum(galerie.total.disponibles) >= CARTES_MIN:
        for p in PALIERS_GLOBAUX:
            liste.append(Recompense(
                f"global_{p}", "collection",
                "Collection complète" if p == 100 else f"{p} % de la collection",
                "Obtenir toutes les cartes." if p == 100 else f"Obtenir {p} % des cartes.",
                f"{p} %", *_part(galerie.total, p), attend,
            ))
    for niveau in (4, 5, 6):
        nom = niveaux[niveau]
        premiere = galerie.total.obtenues[niveau - 1]
        liste.append(Recompense(
            f"premiere_{niveau}", "rarete", f"Première carte {nom.lower()}",
            f"Obtenir une carte de rareté {nom}.", nom[0], premiere, 1, False,
        ))
        if (disponibles := galerie.total.disponibles[niveau - 1]) >= CARTES_MIN:
            liste.append(Recompense(
                f"toutes_{niveau}", "rarete", f"Toutes les cartes {nom.lower()}s",
                f"Obtenir toutes les cartes de rareté {nom}.", nom[0], premiere, disponibles, attend,
            ))
    for code, (_, titre) in ENSEMBLES.items():
        compte = galerie.ensembles.get(code)
        if compte and sum(compte.disponibles) >= CARTES_MIN:
            liste.append(Recompense(
                f"ensemble_{code}", "ensemble", titre, "Obtenir toutes les cartes de cet ensemble.",
                titre.split()[-1][0].upper(), *_part(compte, 100), attend,
            ))
    for identifiant, libelle in domaines.items():
        compte = galerie.specialites.get(identifiant)
        if not compte or sum(compte.disponibles) < CARTES_MIN:
            continue
        for p in PALIERS_DOMAINE:
            liste.append(Recompense(
                f"domaine_{identifiant}_{p}", "domaine",
                f"{libelle} : collection terminée" if p == 100 else f"{libelle} : {p} %",
                f"Obtenir {'toutes les' if p == 100 else f'{p} % des'} cartes du domaine.",
                f"{p} %", *_part(compte, p), attend,
            ))
    return liste
