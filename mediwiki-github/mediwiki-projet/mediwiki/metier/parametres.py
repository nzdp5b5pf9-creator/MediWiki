"""Réglages de MediWiki : valeurs par défaut, bornes et validation."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol
from urllib.parse import urlsplit

from ..langue import LANGUES, t

# Règle du jeu, volontairement non réglable : la base refuse un autre nombre.
CARTES_PAR_BOOSTER = 5

# Wikimedia exige un contact dans chaque requête : le champ vide y revient.
CONTACT = "https://github.com/nzdp5b5pf9-creator/MediWiki"


class ErreurParametre(ValueError):
    pass


class Depot(Protocol):
    def lire(self) -> dict[str, Any]: ...
    def ecrire(self, valeurs: dict[str, Any]) -> None: ...


def _entier(libelle: str, mini: int, maxi: int) -> Callable[[Any], int]:
    def valider(valeur: Any) -> int:
        if type(valeur) is not int or not mini <= valeur <= maxi:
            raise ErreurParametre(
                t("{libelle} : indiquer un nombre entier entre {mini} et {maxi}.", libelle=t(libelle), mini=mini, maxi=maxi)
            )
        return valeur

    return valider


def _booleen(libelle: str) -> Callable[[Any], bool]:
    def valider(valeur: Any) -> bool:
        if type(valeur) is not bool:
            raise ErreurParametre(t("{libelle} : valeur attendue, oui ou non.", libelle=t(libelle)))
        return valeur

    return valider


def _langue(valeur: Any) -> str:
    if valeur not in LANGUES:
        raise ErreurParametre(t("Langue : choisir le français ou l'anglais."))
    return valeur


def _adresse(valeur: Any) -> str:
    message = t("Page de contact : indiquer une adresse complète commençant par https://.")
    if not isinstance(valeur, str):
        raise ErreurParametre(message)
    valeur = valeur.strip()
    if not valeur:
        return CONTACT
    try:
        morceaux = urlsplit(valeur)
    except ValueError as erreur:
        raise ErreurParametre(message) from erreur
    if (
        morceaux.scheme != "https"
        or "." not in (morceaux.hostname or "")
        or len(valeur) > 200
        or not valeur.isascii()
        or not valeur.isprintable()
        or " " in valeur
    ):
        raise ErreurParametre(message)
    return valeur


# clé -> (valeur par défaut, validation)
DEFINITIONS: dict[str, tuple[Any, Callable[[Any], Any]]] = {
    "langue": ("fr", _langue),  # interface
    "langue_cartes": ("fr", _langue),
    "reponses_par_booster": (100, _entier("Réponses par booster", 30, 1000)),
    "animations": (True, _booleen("Animations")),
    "reseau_actif": (True, _booleen("Accès à Wikipédia")),
    # Le plafond de Wikimedia est de 200 : on reste nettement en dessous.
    "reseau_requetes_minute": (60, _entier("Requêtes par minute", 10, 120)),
    "reseau_delai_secondes": (20, _entier("Délai d'attente", 5, 60)),
    "reseau_contact": (CONTACT, _adresse),
    "mode_developpeur": (False, _booleen("Mode développeur")),
}


class Parametres:
    def __init__(self, depot: Depot) -> None:
        self._depot = depot

    def tous(self) -> dict[str, Any]:
        """Valeurs en vigueur. Une valeur enregistrée invalide est ignorée."""
        enregistrees = self._depot.lire()
        resultat = {}
        for cle, (defaut, valider) in DEFINITIONS.items():
            try:
                resultat[cle] = valider(enregistrees[cle])
            except (KeyError, ErreurParametre):
                resultat[cle] = defaut
        return resultat

    def modifier(self, valeurs: dict[str, Any]) -> dict[str, Any]:
        """Enregistre toutes les valeurs, ou aucune si l'une est invalide."""
        validees = {}
        for cle, valeur in valeurs.items():
            if cle not in DEFINITIONS:
                raise ErreurParametre(t("Réglage inconnu : {cle}.", cle=cle))
            validees[cle] = DEFINITIONS[cle][1](valeur)
        self._depot.ecrire(validees)
        return self.tous()
