"""Tirage de vraies cartes : cinq articles jamais obtenus, ou pas de booster."""

from __future__ import annotations

import random
from collections.abc import Callable
from typing import Any

from ..langue import t
from .parametres import CARTES_PAR_BOOSTER


class ErreurBooster(Exception):
    """Ouverture ou révélation impossible, avec un message pour l'utilisateur."""


def choisir(
    candidats: dict[int, list[int]],
    chances: list[tuple[int, int]],
    hasard: random.Random,
    nombre: int = CARTES_PAR_BOOSTER,
) -> list[tuple[int, int]]:
    """[(article, niveau)], tous différents.

    candidats : {niveau: articles non obtenus}. Un niveau épuisé ne participe plus,
    et ses chances se répartissent entre les autres en proportion des leurs.
    """
    reste = {niveau: list(articles) for niveau, articles in candidats.items() if articles}
    if sum(map(len, reste.values())) < nombre:
        raise ErreurBooster(t("Pas assez de cartes inédites."))
    choisies = []
    for _ in range(nombre):
        niveaux = [n for n in reste if reste[n]]
        poids = [dict(chances).get(n, 0) for n in niveaux]
        if not any(poids):
            # Il ne reste que des niveaux réglés à 0 % : mieux vaut les donner que bloquer.
            poids = [len(reste[n]) for n in niveaux]
        niveau = hasard.choices(niveaux, weights=poids)[0]
        articles = reste[niveau]
        rang = hasard.randrange(len(articles))
        articles[rang], articles[-1] = articles[-1], articles[rang]
        choisies.append((articles.pop(), niveau))
    return choisies


class Boosters:
    """Du booster fermé aux cinq cartes révélées."""

    def __init__(
        self,
        cartes: Any,  # DepotCartes
        catalogue: Any,  # DepotCatalogue
        montrer: Callable[[int], dict[str, Any]],
        hasard: random.Random | None = None,
    ) -> None:
        self._hasard = hasard or random.SystemRandom()
        self._cartes = cartes
        self._catalogue = catalogue
        self._montrer = montrer

    def etat(self) -> dict[str, Any]:
        debloques, ouverts = self._cartes.compter()
        return {
            "debloques": debloques,
            "ouverts": ouverts,
            "disponibles": debloques - ouverts,
            "a_reprendre": self._cartes.en_cours(),
            "historique": self._cartes.historique(),
        }

    def candidats(self) -> dict[int, list[int]]:
        articles, fiches = self._cartes.possedees()
        resultat: dict[int, list[int]] = {}
        for page_id, niveau, wikidata in self._catalogue.candidats():
            if page_id not in articles and (wikidata is None or wikidata not in fiches):
                resultat.setdefault(niveau, []).append(page_id)
        return resultat

    def empechement(self) -> str | None:
        """Pourquoi aucun booster ne peut être ouvert maintenant."""
        if self._catalogue.classement() is None:
            return t("Les cartes attendent le premier classement des raretés, calculé dans le catalogue.")
        restantes = sum(map(len, self.candidats().values()))
        if restantes < CARTES_PAR_BOOSTER:
            combien = {0: t("Aucune carte inédite"), 1: t("Une seule carte inédite")}.get(
                restantes, t("{n} cartes inédites", n=restantes)
            )
            return t("{combien} dans le catalogue : il en faut {n}. Le booster reste disponible.",
                     combien=combien, n=CARTES_PAR_BOOSTER)
        return None

    def ouvrir(self) -> dict[str, Any]:
        numero = self._cartes.prochain()
        if numero is None:
            raise ErreurBooster(t("Aucun booster disponible."))
        if raison := self.empechement():
            raise ErreurBooster(raison)
        classement = self._catalogue.classement()
        choisies = choisir(self.candidats(), self._cartes.chances(), self._hasard)
        cartes = []
        for page_id, niveau in choisies:
            fiche = self._catalogue.fiche(page_id)
            extrait = fiche["extrait"]
            cartes.append({
                **{k: fiche[k] for k in ("page_id", "wikidata_id", "titre", "description",
                                         "url", "revision_id", "specialites", "image")},
                "extrait": extrait["texte"] if extrait else None,
                "niveau": niveau,
                "vues": fiche["consultation"]["total"],
                "mois": fiche["consultation"]["mois"],
            })
        self._cartes.enregistrer_booster(numero, classement, cartes)
        return self.detail(numero)

    def reveler(self, numero: int, position: int | None = None) -> dict[str, Any]:
        """Révèle une carte, ou toutes celles qui restent."""
        self.detail(numero)
        positions = list(range(1, CARTES_PAR_BOOSTER + 1))
        if position is not None:
            if position not in positions:
                raise ErreurBooster(t("Cette carte n'existe pas."))
            positions = [position]
        self._cartes.reveler(numero, positions)
        return self.detail(numero)

    def detail(self, numero: int) -> dict[str, Any]:
        booster = self._cartes.booster(numero)
        if booster is None:
            raise ErreurBooster(t("Ce booster n'a pas été ouvert."))
        # Une carte cachée reste secrète jusque dans la page.
        booster["cartes"] = [
            {"position": position, "carte": self._montrer(page_id)} if revelee else {"position": position}
            for position, page_id, revelee in booster.pop("positions")
        ]
        return booster
