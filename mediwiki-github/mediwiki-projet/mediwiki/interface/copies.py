"""Enregistrer une copie de la collection, ou en restaurer une, par les fenêtres du système."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

from aqt.qt import QFileDialog, QWidget
from aqt.utils import askUser, showInfo, showWarning

from ..anki_adapter import profil
from ..anki_adapter.journal import journal
from ..donnees import sauvegarde
from ..langue import t
from ..donnees.erreurs import ErreurBase


def enregistrer(parent: QWidget) -> None:
    session = profil.session
    if session is None or not session.prete:
        return
    propose = Path.home() / "Documents" / f"mediwiki-{session.nom_profil}-{date.today().isoformat()}.db"
    choix, _ = QFileDialog.getSaveFileName(parent, t("Enregistrer une copie"), str(propose), t("Collection MediWiki") + " (*.db)")
    if not choix:
        return
    try:
        cible = sauvegarde.exporter(session.base.connexion, session.dossier, Path(choix))
    except (ErreurBase, OSError, sqlite3.Error) as erreur:
        journal.exception("Copie impossible")
        showWarning(t("La copie n'a pas pu être enregistrée : {erreur}", erreur=erreur), parent=parent)
        return
    journal.info("Copie enregistrée")
    showInfo(t("Copie enregistrée : {nom}", nom=cible.name), parent=parent)


def restaurer(parent: QWidget) -> bool:
    """Vrai si la collection a été remplacée."""
    session = profil.session
    if session is None:
        return False
    depart = sauvegarde.dossier_sauvegardes(session.dossier)
    choix, _ = QFileDialog.getOpenFileName(parent, t("Restaurer une copie"), str(depart), t("Collection MediWiki") + " (*.db)")
    if not choix:
        return False
    try:
        contenu = sauvegarde.examiner(Path(choix), session.base.version_attendue)
        if not askUser(_question(contenu, session), parent=parent, defaultno=True):
            return False
        session.restaurer_copie(Path(choix))
    except (ErreurBase, OSError, sqlite3.Error) as erreur:
        # Un mauvais fichier n'est pas une panne : la trace complète est pour le reste.
        journal.warning("Restauration refusée : %s", erreur, exc_info=not isinstance(erreur, ErreurBase))
        showWarning(t("La copie n'a pas été restaurée : {erreur}", erreur=erreur), parent=parent)
        return False
    showInfo(t("Copie restaurée. La collection précédente est gardée dans le dossier des sauvegardes."), parent=parent)
    return True


def _question(contenu: dict[str, Any], session: profil.Session) -> str:
    actuelle = t("{n} cartes", n=session.cartes.nombre_visibles()) if session.prete else t("collection illisible")
    return (
        t("Cette copie contient {cartes} cartes et {boosters} boosters débloqués."
          " Elle remplacera la collection actuelle ({actuelle}).", **contenu, actuelle=actuelle)
        + "\n\n" + t("La collection actuelle sera d'abord mise de côté. Restaurer cette copie ?")
    )
