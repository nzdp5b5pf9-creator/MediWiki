"""Titres anglais des cartes, demandés en arrière-plan.

Wikidata relie l'article français à l'article anglais : une demande suffit pour
cinquante cartes. L'introduction, elle, n'est téléchargée que si on ouvre la carte.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..donnees.base import BaseCatalogue
from ..donnees.depot_catalogue import DepotCatalogue
from ..donnees.erreurs import ErreurBase
from ..langue import t
from ..wikimedia import requetes
from ..wikimedia.client import Client, ErreurAPI, ErreurReseau, Interrompu
from .exploration import ATTENTES


class Traducteur:
    def __init__(
        self,
        dossier: Path,
        client: Client,
        prevenir: Callable[[], None],
        journal: logging.Logger,
        attentes: tuple[float, ...] = ATTENTES,
    ) -> None:
        """prevenir : appelé, hors du fil principal, quand des titres utiles sont arrivés."""
        self._dossier = dossier
        self._client = client
        self._prevenir = prevenir
        self._journal = journal
        self._attentes = attentes
        self._fil: threading.Thread | None = None
        self._arret = threading.Event()
        self._probleme: str | None = None

    @property
    def active(self) -> bool:
        return self._fil is not None and self._fil.is_alive() and not self._arret.is_set()

    def etat(self) -> dict[str, Any]:
        return {"active": self.active, "probleme": self._probleme}

    def demarrer(self, obtenues: dict[int, str]) -> None:
        """obtenues : {article: fiche Wikidata} des cartes de la collection, servies d'abord."""
        if self.active:
            return
        self._arret = threading.Event()
        self._probleme = None
        self._fil = threading.Thread(
            target=self._boucle, args=(self._arret, dict(obtenues)), name="mediwiki-traduction", daemon=True
        )
        self._fil.start()

    def arreter(self, attendre: float = 0.3) -> None:
        """Comme l'exploration : on n'attend jamais la fin d'une requête."""
        self._arret.set()
        if self._fil is not None:
            self._fil.join(attendre)

    def _boucle(self, arret: threading.Event, obtenues: dict[int, str]) -> None:
        base = BaseCatalogue(self._dossier)
        try:
            base.ouvrir()
            depot = DepotCatalogue(base)
            connues = depot.traduites()
            priorite = {i: q for i, q in obtenues.items() if i not in connues}
            echecs = 0
            while not arret.is_set():
                lot = dict(list(priorite.items())[: requetes.LOT]) or depot.a_traduire(requetes.LOT)
                if not lot:
                    self._journal.info("Titres anglais à jour : %s", depot.nombre_traductions())
                    return self._annoncer(arret)
                try:
                    trouvees = requetes.traductions(self._client, lot, arret)
                except ErreurReseau as erreur:
                    self._signaler(arret, t("{erreur} Nouvel essai automatique.", erreur=erreur))
                    arret.wait(self._attentes[min(echecs, len(self._attentes) - 1)])
                    echecs += 1
                    continue
                if arret.is_set():
                    return
                echecs = 0
                self._signaler(arret, None)
                depot.enregistrer_traductions(trouvees)
                if priorite:
                    for page_id in lot:
                        priorite.pop(page_id, None)
                    self._annoncer(arret)
        except Interrompu:
            pass
        except ErreurAPI as erreur:
            self._journal.error("Wikidata a refusé une demande : %s", erreur)
            self._signaler(arret, t("Wikipédia a refusé une demande ({code}).", code=erreur.code))
        except (ErreurBase, sqlite3.Error, OSError) as erreur:
            self._journal.exception("Titres anglais arrêtés")
            self._signaler(arret, t("Le téléchargement des titres anglais s'est arrêté : {erreur}", erreur=erreur))
        except Exception as erreur:
            self._journal.exception("Titres anglais arrêtés")
            self._signaler(arret, t("Le téléchargement des titres anglais s'est arrêté : {erreur}",
                                    erreur=f"{type(erreur).__name__}, {erreur}"))
        finally:
            base.fermer()

    def _annoncer(self, arret: threading.Event) -> None:
        if not arret.is_set():
            self._prevenir()

    def _signaler(self, arret: threading.Event, probleme: str | None) -> None:
        if not arret.is_set():
            self._probleme = probleme
