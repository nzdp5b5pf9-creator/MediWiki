"""Vue d'ensemble : toutes les cartes qu'on peut obtenir, possédées ou non.

Construite une fois en mémoire (titres et chiffres, jamais d'images), puis filtrée
instantanément.
"""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass
from typing import Any

TRIS: dict[str, Callable[[Entree], Any]] = {
    "recentes": lambda e: (-(e.obtenue_ms or 0), e.cle),
    # Manquantes à la fin : intercalées, elles trahiraient leur titre.
    "alphabetique": lambda e: (e.obtenue_ms is None, e.cle),
    "rarete": lambda e: (-e.niveau, e.cle),
    "popularite": lambda e: (-e.vues, e.cle),
}
POSSESSIONS = ("obtenues", "manquantes", "toutes")


@dataclass(frozen=True, slots=True)
class Entree:
    page_id: int
    titre: str
    cle: str  # sans accent ni majuscule
    niveau: int
    vues: float  # par mois
    specialites: tuple[str, ...]
    ensembles: tuple[str, ...]
    obtenue_ms: float | None  # None : manquante


@dataclass(slots=True)
class Compte:
    """Cartes disponibles et obtenues, en tout et par niveau de rareté."""

    disponibles: list[int]
    obtenues: list[int]

    @classmethod
    def vide(cls) -> Compte:
        return cls([0] * 6, [0] * 6)

    def ajouter(self, entree: Entree) -> None:
        self.disponibles[entree.niveau - 1] += 1
        if entree.obtenue_ms is not None:
            self.obtenues[entree.niveau - 1] += 1

    def page(self) -> dict[str, Any]:
        return {
            "disponibles": sum(self.disponibles),
            "obtenues": sum(self.obtenues),
            "niveaux": [
                {"niveau": i + 1, "disponibles": d, "obtenues": o}
                for i, (d, o) in enumerate(zip(self.disponibles, self.obtenues))
            ],
        }


class Galerie:
    def __init__(self, entrees: list[Entree], complet: bool) -> None:
        self.entrees = entrees
        # Tant que le classement est provisoire, le nombre de cartes va augmenter.
        self.complet = complet
        self.total = Compte.vide()
        self.specialites: dict[str, Compte] = {}
        self.ensembles: dict[str, Compte] = {}
        for entree in entrees:
            self.total.ajouter(entree)
            # Une carte compte dans chacun de ses domaines, une seule fois dans chacun.
            for groupe, noms in ((self.specialites, entree.specialites), (self.ensembles, entree.ensembles)):
                for nom in noms:
                    groupe.setdefault(nom, Compte.vide()).ajouter(entree)

    def chercher(
        self,
        texte: str = "",
        specialite: str | None = None,
        niveau: int | None = None,
        possession: str = "obtenues",
        depuis_ms: float | None = None,
        tri: str = "recentes",
        parmi: set[int] | None = None,
        aussi: Collection[int] = (),
    ) -> list[Entree]:
        """texte : déjà ramené à sa forme de recherche. parmi : seulement ces cartes.
        aussi : cartes que le texte retrouve autrement que par leur titre."""
        trouvees = [
            e
            for e in self.entrees
            if (possession == "toutes" or (e.obtenue_ms is not None) == (possession == "obtenues"))
            and (niveau is None or e.niveau == niveau)
            and (specialite is None or specialite in e.specialites)
            and (depuis_ms is None or (e.obtenue_ms is not None and e.obtenue_ms >= depuis_ms))
            and (parmi is None or e.page_id in parmi)
            and (not texte or texte in e.cle or e.page_id in aussi)
        ]
        return sorted(trouvees, key=TRIS[tri])
