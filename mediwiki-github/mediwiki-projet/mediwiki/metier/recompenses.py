"""Récompenses de complétion : définitions et progression. Calcul pur."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ..langue import t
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


def lister(
    galerie: Galerie, domaines: dict[str, str], niveaux: dict[int, str], t: Callable[..., str] = t
) -> list[Recompense]:
    """domaines : {identifiant: libellé} ; niveaux : {1: « Commun », …}, en français.
    t : la traduction, ou langue.francais pour ce qui est enregistré."""
    attend = not galerie.complet
    obtenues = sum(galerie.total.obtenues)
    liste = [
        Recompense(
            f"cartes_{n}", "collection", t("Première carte") if n == 1 else t("{n} cartes", n=n),
            t("Obtenir une première carte.") if n == 1 else t("Obtenir {n} cartes.", n=n),
            str(n), obtenues, n, False,
        )
        for n in PALIERS_CARTES
    ]
    if sum(galerie.total.disponibles) >= CARTES_MIN:
        for p in PALIERS_GLOBAUX:
            liste.append(Recompense(
                f"global_{p}", "collection",
                t("Collection complète") if p == 100 else t("{p} % de la collection", p=p),
                t("Obtenir toutes les cartes.") if p == 100 else t("Obtenir {p} % des cartes.", p=p),
                t("{p} %", p=p), *_part(galerie.total, p), attend,
            ))
    for niveau in (4, 5, 6):
        nom = t(niveaux[niveau])
        premiere = galerie.total.obtenues[niveau - 1]
        liste.append(Recompense(
            f"premiere_{niveau}", "rarete", t("Première carte {nom}", nom=nom.lower()),
            t("Obtenir une carte de rareté {nom}.", nom=nom), nom[0], premiere, 1, False,
        ))
        if (disponibles := galerie.total.disponibles[niveau - 1]) >= CARTES_MIN:
            liste.append(Recompense(
                f"toutes_{niveau}", "rarete", t("Toutes les cartes {nom}s", nom=nom.lower()),
                t("Obtenir toutes les cartes de rareté {nom}.", nom=nom), nom[0], premiere, disponibles, attend,
            ))
    for code, (_, titre) in ENSEMBLES.items():
        compte = galerie.ensembles.get(code)
        if compte and sum(compte.disponibles) >= CARTES_MIN:
            liste.append(Recompense(
                f"ensemble_{code}", "ensemble", t(titre), t("Obtenir toutes les cartes de cet ensemble."),
                t(titre).split()[-1][0].upper(), *_part(compte, 100), attend,
            ))
    for identifiant, libelle in domaines.items():
        compte = galerie.specialites.get(identifiant)
        if not compte or sum(compte.disponibles) < CARTES_MIN:
            continue
        for p in PALIERS_DOMAINE:
            liste.append(Recompense(
                f"domaine_{identifiant}_{p}", "domaine",
                t("{domaine} : collection terminée", domaine=t(libelle)) if p == 100
                else t("{domaine} : {p} %", domaine=t(libelle), p=p),
                t("Obtenir toutes les cartes du domaine.") if p == 100
                else t("Obtenir {p} % des cartes du domaine.", p=p),
                t("{p} %", p=p), *_part(compte, p), attend,
            ))
    return liste
