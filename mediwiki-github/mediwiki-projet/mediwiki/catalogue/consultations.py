"""Mesure les consultations des articles validés, puis calcule le classement.

Source : Wikimedia Pageviews, lecteurs humains, tous appareils, douze mois complets.
"""

from __future__ import annotations

import calendar
import threading
from datetime import date, datetime, timezone
from typing import Any

from ..donnees.base import maintenant
from ..donnees.depot_catalogue import DepotCatalogue
from ..langue import t
from ..wikimedia import requetes
from ..wikimedia.client import Client, ErreurHTTP, Interrompu
from . import classement

MOIS_MIN = 6  # en dessous, l'article est trop récent pour être classé
POPULATION_MIN = 50  # le niveau le plus rare représente 2 % : une carte sur 50
PREMIER_CLASSEMENT = 300  # articles mesurés avant un classement provisoire
RENOUVELLEMENT = 3  # mois avant une nouvelle campagne de mesure
TITRES_MAX = 6


def _rang(mois: str) -> int:
    return int(mois[:4]) * 12 + int(mois[5:7]) - 1


def _mois(rang: int) -> str:
    return f"{rang // 12:04d}-{rang % 12 + 1:02d}"


def periode(jour: date) -> tuple[str, str]:
    """Les douze derniers mois complets. Wikimedia publie un mois avec un peu de retard."""
    dernier = jour.year * 12 + jour.month - 2 - (jour.day < 4)
    return _mois(dernier - 11), _mois(dernier)


def morceaux(
    titre: str, renommages: list[tuple[str, str, str]], debut: str, fin: str
) -> dict[str, set[int]]:
    """{titre: mois pendant lesquels ce titre désignait l'article}.

    Sans cela, un article renommé perdrait son passé, ou recevrait les visites d'un
    autre sujet qui a repris son ancien nom.
    """
    premier, dernier = _rang(debut), _rang(fin)
    recents = sorted(r for r in renommages if _rang(r[0]) >= premier)
    noms = [r[1] for r in recents] + [titre]
    bornes = [premier] + [min(_rang(r[0]), dernier) for r in recents] + [dernier]
    resultat: dict[str, set[int]] = {}
    for nom, de, a in list(zip(noms, bornes, bornes[1:]))[-TITRES_MAX:]:
        resultat.setdefault(nom, set()).update(range(de, a + 1))
    return resultat


def resumer(par_mois: dict[int, int] | None, fin: str) -> tuple[str, int, int]:
    """(état, total, nombre de mois depuis la première consultation connue)."""
    if not par_mois:
        return "aucune", 0, 0
    mois = _rang(fin) - min(par_mois) + 1
    return "ok" if mois >= MOIS_MIN else "peu", sum(par_mois.values()), mois


class Mesureur:
    def __init__(self, depot: DepotCatalogue, client: Client, arret: threading.Event) -> None:
        self._depot = depot
        self._client = client
        self._arret = arret
        self._lot: list[tuple[int, str]] = []
        self._echecs: set[int] = set()
        self._echecs_de_suite = 0
        self.activite = ""

    def aujourd_hui(self) -> date:
        return datetime.now(timezone.utc).date()

    def pas(self) -> bool:
        """Avance d'une étape. Faux s'il n'y a rien à faire pour l'instant."""
        depot = self._depot
        debut, fin = self._campagne()
        if not self._lot:
            self._lot = [a for a in depot.a_mesurer(fin, 20 + len(self._echecs)) if a[0] not in self._echecs]
        if self._lot:
            if depot.meta("renommages") != fin:
                self._renommages(debut, fin)
            elif not self._classer_provisoirement(debut, fin):
                self._mesurer(*self._lot[0], debut, fin)
                self._lot.pop(0)
            return True
        if not depot.meta("terminee_le"):
            return False  # l'exploration en trouvera d'autres
        if self._echecs:
            self._ecriture_permise()
            for page_id in self._echecs:
                depot.enregistrer_consultation(page_id, debut, fin, "indisponible", 0, 0, [])
            self._echecs.clear()
            return True
        return self._classer_definitivement(debut, fin)

    def _ecriture_permise(self) -> None:
        if self._arret.is_set():
            raise Interrompu

    def _campagne(self) -> tuple[str, str]:
        """Tous les articles d'un classement sont mesurés sur la même période."""
        enregistree = self._depot.meta("campagne")
        actuelle = periode(self.aujourd_hui())
        if enregistree:
            debut, fin = enregistree.split("/")
            dernier = self._depot.classement()
            achevee = dernier is not None and dernier["complet"] and dernier["fin"] == fin
            if not achevee or _rang(actuelle[1]) - _rang(fin) < RENOUVELLEMENT:
                return debut, fin
        self._ecriture_permise()
        self._depot.noter(campagne="/".join(actuelle), renommages=None, renommages_suite=None)
        return actuelle

    # Mesures
    # ------------------------------------------------------------------

    def _renommages(self, debut: str, fin: str) -> None:
        self.activite = t("Lecture des renommages de Wikipédia")
        trouves, suite = requetes.renommages(
            self._client, f"{debut}-01T00:00:00Z", self._depot.meta("renommages_suite"), self._arret
        )
        self._ecriture_permise()
        self._depot.enregistrer_renommages(
            trouves, renommages_suite=suite, renommages=None if suite else fin
        )

    def _mesurer(self, page_id: int, titre: str, debut: str, fin: str) -> None:
        self.activite = t("Consultations de « {titre} »", titre=titre)
        noms = morceaux(titre, self._depot.renommages(page_id), debut, fin)
        jours = calendar.monthrange(int(fin[:4]), int(fin[5:7]))[1]
        par_mois: dict[int, int] = {}
        try:
            for nom, mois in noms.items():
                lignes = self._client.consultations(
                    nom, debut.replace("-", "") + "01", f"{fin.replace('-', '')}{jours}", self._arret
                )
                for ligne in lignes or []:
                    rang = _rang(f"{ligne['timestamp'][:4]}-{ligne['timestamp'][4:6]}")
                    if rang in mois:
                        par_mois[rang] = par_mois.get(rang, 0) + ligne["views"]
        except (ErreurHTTP, KeyError, TypeError, ValueError):
            # Un article qui pose problème ne doit pas bloquer les autres ; une vraie
            # panne, si.
            self._echecs.add(page_id)
            self._echecs_de_suite += 1
            if self._echecs_de_suite >= 3:
                self._echecs_de_suite = 0
                self._echecs.clear()
                self._lot = []
                raise
            return
        self._echecs_de_suite = 0
        etat, total, nombre = resumer(par_mois, fin)
        self._ecriture_permise()
        self._depot.enregistrer_consultation(page_id, debut, fin, etat, total, nombre, list(noms))

    # Classement
    # ------------------------------------------------------------------

    def _classer_provisoirement(self, debut: str, fin: str) -> bool:
        """Les articles sont mesurés dans un ordre mélangé : un début de mesure est
        déjà un échantillon représentatif."""
        dernier = self._depot.classement()
        if dernier is not None and dernier["complet"]:
            return False  # un classement complet reste en place jusqu'au suivant
        nombre = self._depot.nombre_mesures(fin)
        if nombre < (2 * dernier["population"] if dernier else PREMIER_CLASSEMENT):
            return False
        return self._classer(debut, fin, complet=False)

    def _classer_definitivement(self, debut: str, fin: str) -> bool:
        dernier = self._depot.classement()
        nombre = self._depot.nombre_mesures(fin)
        a_jour = dernier is not None and dernier["complet"] and dernier["fin"] == fin
        if nombre < POPULATION_MIN or (a_jour and dernier["population"] == nombre):
            return False
        return self._classer(debut, fin, complet=True)

    def _classer(self, debut: str, fin: str, complet: bool) -> bool:
        self.activite = t("Calcul des raretés")
        niveaux, seuils = classement.classer(self._depot.vues_par_mois(fin))
        self._ecriture_permise()
        self._depot.enregistrer_classement(
            {"cree_le": maintenant(), "debut": debut, "fin": fin,
             "population": len(niveaux), "complet": complet}, seuils, niveaux,
        )
        return True


def travail_restant(depot: DepotCatalogue, jour: date) -> bool:
    """Reste-t-il quelque chose à explorer, à mesurer ou à classer ?"""
    if not depot.meta("terminee_le") or depot.nombre_images_en_attente():
        return True
    campagne, dernier = depot.meta("campagne"), depot.classement()
    if campagne is None or dernier is None or not dernier["complet"]:
        return True
    fin = campagne.split("/")[1]
    return (
        dernier["fin"] != fin
        or dernier["population"] != depot.nombre_mesures(fin)
        or bool(depot.a_mesurer(fin, 1))
        or _rang(periode(jour)[1]) - _rang(fin) >= RENOUVELLEMENT
    )


def etat(depot: DepotCatalogue) -> dict[str, Any]:
    campagne = depot.meta("campagne")
    dernier = depot.classement()
    mesures = depot.etats_consultations(campagne.split("/")[1]) if campagne else {}
    return {
        "mesures": sum(mesures.values()),
        "classables": mesures.get("ok", 0),
        "trop_recents": mesures.get("peu", 0),
        "sans_donnees": mesures.get("aucune", 0) + mesures.get("indisponible", 0),
        "necessaires": PREMIER_CLASSEMENT,
        "classement": dernier,
    }
