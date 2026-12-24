"""Compteur de révisions et déblocage des boosters.

Le compteur n'ajoute jamais « +1 » à l'aveugle. L'historique d'Anki (revlog) fait
foi : chaque ligne a un identifiant unique, noté une seule fois dans
revision_vue avec son origine. Le total est le nombre de lignes acceptées qui
existent encore dans l'historique.

Un booster débloqué dépense les réponses qui l'ont payé, au seuil du moment :
    progression = total - réponses dépensées
Annuler une réponse fait donc baisser la progression, jamais les boosters, et
répondre à nouveau ne débloque rien deux fois.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Iterable
from typing import Any, NamedTuple, Protocol

LOCALE = "locale"
SYNCHRO = "synchro"
INCONNUE = "inconnue"

# Un lot synchronisé est douteux si trop de réponses se chevauchent.
CHEVAUCHEMENTS_MIN = 5
CHEVAUCHEMENTS_PART = 0.05
TOLERANCE_MS = 1000


class Revision(NamedTuple):
    id: int  # instant de la réponse, en millisecondes
    duree: int  # temps passé sur la carte, en millisecondes


class Source(Protocol):
    """Historique des réponses."""

    def lister(self, depart: int) -> list[Revision]: ...
    def compter(self, depart: int) -> int: ...


def chevauchements(nouvelles: set[int], toutes: Iterable[Revision]) -> int:
    """Nombre de réponses nouvelles données pendant une autre réponse."""
    nombre = 0
    precedente: Revision | None = None
    for revision in sorted(toutes):
        if (
            precedente is not None
            and revision.id - revision.duree < precedente.id - TOLERANCE_MS
            and (revision.id in nouvelles or precedente.id in nouvelles)
        ):
            nombre += 1
        precedente = revision
    return nombre


class Compteur:
    def __init__(self, depot: Any, source: Source, seuil: Callable[[], int]) -> None:
        self._depot = depot
        self._source = source
        self._seuil = seuil
        self._statuts: dict[int, str] = {}
        self._presentes: set[int] = set()
        self._depart = 0
        self.total = 0

    def demarrer(self, maintenant_ms: int | None = None) -> int:
        """Point de départ au premier lancement, puis relevé de l'historique."""
        depart = self._depot.depart()
        if depart is None:
            depart = int(time.time() * 1000) if maintenant_ms is None else maintenant_ms
            self._depot.creer(depart)
        self._depart = depart
        self._statuts = self._depot.statuts()
        self.total = self._depot.dernier_total()
        return self.relever(INCONNUE)

    # Relevés
    # ------------------------------------------------------------------

    def relever(self, origine: str) -> int:
        """Compare tout l'historique à ce qui est connu. Rend les boosters gagnés.

        On relit tout depuis le départ, et pas seulement « après la dernière
        ligne » : une réponse du téléphone peut arriver tard avec une date
        ancienne.
        """
        revisions = self._source.lister(self._depart)
        nouvelles = [r.id for r in revisions if r.id not in self._statuts]
        self._presentes = {r.id for r in revisions}
        if not nouvelles:
            return self._valider([], origine, "comptee")
        statut = "comptee"
        if origine == INCONNUE:
            statut = "quarantaine"
        elif origine == SYNCHRO:
            croisees = chevauchements(set(nouvelles), revisions)
            if croisees >= max(CHEVAUCHEMENTS_MIN, len(nouvelles) * CHEVAUCHEMENTS_PART):
                statut = "quarantaine"
        return self._valider(nouvelles, origine, statut)

    def reponse_locale(self, identifiant: int) -> int:
        """Une réponse vient d'être donnée sur cet ordinateur."""
        if identifiant in self._statuts:
            return 0
        if self._source.compter(self._depart) == len(self._presentes) + 1:
            # Cas courant : une ligne de plus, sans relire tout l'historique.
            gagnes = self._valider([identifiant], LOCALE, "comptee", self.total + 1)
            self._presentes.add(identifiant)
            return gagnes
        # D'autres lignes ont changé : on n'atteste que cette réponse.
        gagnes = self._attester(identifiant)
        return gagnes + self.relever(INCONNUE)

    def _attester(self, identifiant: int) -> int:
        self._presentes = {r.id for r in self._source.lister(self._depart)}
        if identifiant not in self._presentes:
            return 0
        return self._valider([identifiant], LOCALE, "comptee")

    def a_change(self) -> bool:
        """Contrôle rapide : l'historique a-t-il gagné ou perdu des lignes ?"""
        return self._source.compter(self._depart) != len(self._presentes)

    def trancher(self, lot: str, accepter: bool) -> int:
        with self._depot.transaction() as connexion:
            self._depot.trancher_lot(connexion, lot, "comptee" if accepter else "refusee")
        self._statuts = self._depot.statuts()
        return self.relever(INCONNUE)

    # Écriture
    # ------------------------------------------------------------------

    def _valider(
        self, nouvelles: list[int], origine: str, statut: str, total: int | None = None
    ) -> int:
        """Révisions, total et boosters dans une seule transaction."""
        lot = None
        if nouvelles and statut == "quarantaine":
            lot = (origine == INCONNUE and self._depot.lot_inconnu()) or uuid.uuid4().hex
        if total is None:
            total = sum(1 for i in self._presentes if self._statuts.get(i) == "comptee")
            total += len(nouvelles) if statut == "comptee" else 0
        seuil = self._seuil()
        gagnes = 0
        reste = total - self._depot.reponses_depensees()
        if not nouvelles and total == self.total and reste < seuil:
            return 0
        with self._depot.transaction() as connexion:
            self._depot.ajouter_revisions(connexion, nouvelles, origine, statut, lot)
            self._depot.ecrire_total(connexion, total)
            while reste >= seuil:
                self._depot.debloquer(connexion, "revisions", seuil)
                reste -= seuil
                gagnes += 1
        # La mémoire ne change qu'une fois l'écriture réussie.
        self._statuts.update(dict.fromkeys(nouvelles, statut))
        self.total = total
        return gagnes

    # Lecture
    # ------------------------------------------------------------------

    def comptees_depuis(self, debut_ms: int) -> list[int]:
        """Réponses comptées et toujours présentes dans Anki : une annulée ne compte pas."""
        presentes = {r.id for r in self._source.lister(debut_ms)}
        return [i for i in self._depot.comptees_depuis(debut_ms) if i in presentes]

    def etat(self) -> dict[str, int]:
        seuil = self._seuil()
        reste = self.total - self._depot.reponses_depensees()
        return {
            "total": self.total,
            "seuil": seuil,
            # Négatif juste après l'annulation d'une réponse qui avait débloqué un booster.
            "avancement": max(reste, 0),
            "restantes": seuil - reste,
        }

    def quarantaine(self) -> list[dict[str, Any]]:
        lots: dict[str, dict[str, Any]] = {}
        for lot, origine, identifiant in self._depot.quarantaine():
            if identifiant not in self._presentes:
                continue  # import annulé entre-temps
            entree = lots.setdefault(
                lot, {"lot": lot, "origine": origine, "nombre": 0, "debut": identifiant}
            )
            entree["nombre"] += 1
            entree["fin"] = identifiant
        return list(lots.values())
