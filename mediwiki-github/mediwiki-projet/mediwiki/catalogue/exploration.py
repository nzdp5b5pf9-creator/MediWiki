"""Exploration en arrière-plan : démarrage, pause, reprise, arrêt propre."""

from __future__ import annotations

import logging
import sqlite3
import sys
import threading
import traceback
from pathlib import Path, PurePath
from typing import Any

from ..donnees.base import BaseCatalogue
from ..donnees.depot_catalogue import DepotCatalogue
from ..donnees.erreurs import ErreurBase
from ..langue import t
from ..wikimedia.client import Client, ErreurAPI, ErreurReseau, Interrompu
from .consultations import Mesureur
from .explorateur import Explorateur

PANNES_MAX = 3  # erreurs inattendues de suite avant de mettre une tâche de côté
ATTENTES = (30, 60, 120, 300, 600)  # secondes entre deux essais hors connexion


def _origine() -> str:
    """De quoi retrouver la cause d'une erreur sur une simple capture d'écran."""
    genre, erreur, trace = sys.exc_info()
    lieu = traceback.extract_tb(trace)[-1]
    texte = f"{genre.__name__}, {PurePath(lieu.filename).name} ligne {lieu.lineno}, {erreur}"
    return t("Détail : {texte}", texte=texte[:200])


class Exploration:
    def __init__(
        self,
        dossier: Path,
        client: Client,
        avis: dict[int, str],
        journal: logging.Logger,
        attentes: tuple[float, ...] = ATTENTES,
    ) -> None:
        self._dossier = dossier
        self._client = client
        self._avis = avis
        self._journal = journal
        self._attentes = attentes
        self._fil: threading.Thread | None = None
        self._arret = threading.Event()
        self._activite = ""
        self._probleme: str | None = None
        self._pannes: dict[str, int] = {}
        self._ensuite = False

    @property
    def active(self) -> bool:
        return self._fil is not None and self._fil.is_alive() and not self._arret.is_set()

    def etat(self) -> dict[str, Any]:
        return {
            "active": self.active,
            "activite": self._activite if self.active else "",
            "probleme": self._probleme,
            "attente": round(self._client.attente_restante()) if self.active else 0,
        }

    def demarrer(self, reclasser_seulement: bool = False) -> None:
        """reclasser_seulement : travail local, sans réseau, même en pause."""
        if self.active:
            self._ensuite |= not reclasser_seulement
            return
        self._ensuite = not reclasser_seulement
        # Chaque lancement a son propre signal : un ancien fil encore bloqué dans
        # une requête garde le sien et ne peut plus écrire.
        self._arret = threading.Event()
        self._probleme = None
        self._activite = ""
        self._fil = threading.Thread(
            target=self._boucle, args=(self._arret,), name="mediwiki-exploration", daemon=True
        )
        self._fil.start()

    def arreter(self, attendre: float = 0.3) -> None:
        """Rien n'est plus écrit après l'arrêt. On n'attend que la fin d'une écriture
        en cours, jamais celle d'une requête : l'écran serait figé."""
        self._arret.set()
        if self._fil is not None:
            self._fil.join(attendre)

    def _boucle(self, arret: threading.Event) -> None:
        base = BaseCatalogue(self._dossier)
        try:
            base.ouvrir()
            depot = DepotCatalogue(base)
            explorateur = Explorateur(depot, self._client, arret, self._avis)
            mesureur = Mesureur(depot, self._client, arret)
            self._pannes = {}
            explorateur.reclasser_si_besoin()
            if not self._ensuite:
                return
            echecs = 0
            self._journal.info("Exploration en marche : %s", depot.statistiques())
            while not arret.is_set():
                try:
                    # Explorer et mesurer en alternance. Avant le premier classement,
                    # mesurer davantage : il débloque les vraies cartes.
                    tours = 1 if depot.classement() else 4
                    if not any([
                        self._avancer(explorateur, arret),
                        *(self._avancer(mesureur, arret) for _ in range(tours)),
                    ]):
                        return
                    if echecs:
                        self._journal.info("Réseau rétabli après %d essais", echecs)
                    echecs = 0
                    if not self._pannes:
                        self._signaler(arret, None)
                except ErreurReseau as erreur:
                    attente = self._attentes[min(echecs, len(self._attentes) - 1)]
                    echecs += 1
                    if echecs == 1:
                        self._journal.warning("Réseau : %s", erreur)
                    self._signaler(arret, t("{erreur} Nouvel essai automatique.", erreur=erreur))
                    arret.wait(attente)
        except Interrompu:
            pass
        except ErreurAPI as erreur:
            self._journal.error("Wikipédia a refusé une demande : %s", erreur)
            self._signaler(arret, t("Wikipédia a refusé une demande ({code}).", code=erreur.code))
        except (ErreurBase, sqlite3.Error, OSError) as erreur:
            self._journal.exception("Exploration arrêtée")
            self._signaler(arret, t("L'exploration s'est arrêtée : {erreur}", erreur=erreur))
        except Exception:
            self._journal.exception("Exploration arrêtée")
            self._signaler(arret, t("L'exploration s'est arrêtée.") + " " + _origine())
        finally:
            base.fermer()

    def _avancer(self, ouvrier: Explorateur | Mesureur, arret: threading.Event) -> bool:
        if arret.is_set():
            raise Interrompu
        nom = "La mesure des consultations" if isinstance(ouvrier, Mesureur) else "L'exploration"
        if self._pannes.get(nom, 0) >= PANNES_MAX:
            return False  # l'autre tâche continue
        try:
            avance = ouvrier.pas()
        except (Interrompu, ErreurReseau, ErreurAPI, ErreurBase, sqlite3.Error, OSError):
            raise
        except Exception:
            self._pannes[nom] = self._pannes.get(nom, 0) + 1
            self._journal.exception("%s a échoué", nom)
            suite = t("est suspendue jusqu'à la prochaine reprise") if self._pannes[nom] >= PANNES_MAX else t("a échoué, nouvel essai")
            self._signaler(arret, f"{t(nom)} {suite}. {_origine()}")
            arret.wait(self._attentes[0] / 10)
            return True
        self._pannes.pop(nom, None)
        if avance and not arret.is_set():
            self._activite = ouvrier.activite
            self._journal.debug("%s", ouvrier.activite)
        return avance

    def _signaler(self, arret: threading.Event, probleme: str | None) -> None:
        if not arret.is_set():
            self._probleme = probleme


