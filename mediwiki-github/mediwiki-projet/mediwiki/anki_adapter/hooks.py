"""Branchement de MediWiki sur Anki, avec les seuls points d'entrée officiels."""

from __future__ import annotations

from typing import Any

import aqt
from aqt import gui_hooks
from aqt.qt import QAction, QMenu, qconnect
from aqt.toolbar import Toolbar
from aqt.utils import tooltip

from ..langue import t
from . import profil
from .journal import journal, protege

NOM_FENETRE = "MediWiki"
MENU = (("Ouvrir MediWiki", "accueil"), ("Réglages de MediWiki", "parametres"))
_actions: list[QAction] = []


def installer() -> None:
    from ..interface.fenetre import Fenetre

    # Copie locale et copie d'AnkiWeb portent des noms différents, mais écrivent dans la
    # même collection : une seule doit travailler.
    if getattr(aqt.mw, "mediwiki_actif", None):
        journal.warning("MediWiki est installé deux fois : seule la copie %s est active", aqt.mw.mediwiki_actif)
        return
    aqt.mw.mediwiki_actif = __name__.split(".")[0]
    module = aqt.mw.addonManager.addon_from_module(__name__)
    aqt.mw.addonManager.setWebExports(module, r"(interface/web/.*\.(css|js|webp)|user_files/images/\w+\.(jpg|png|webp|gif))")
    aqt.mw.addonManager.setConfigAction(module, _ouvrir_parametres)
    # Le gestionnaire d'Anki garantit une seule fenêtre, fermée avec le profil.
    aqt.dialogs.register_dialog(NOM_FENETRE, Fenetre)

    gui_hooks.main_window_did_init.append(_ajouter_menu)
    gui_hooks.top_toolbar_did_init_links.append(_ajouter_lien)
    gui_hooks.profile_did_open.append(_profil_ouvert)
    gui_hooks.profile_will_close.append(_profil_ferme)
    gui_hooks.reviewer_did_answer_card.append(_reponse)
    # Couvre annulation, rétablissement et import de paquets.
    gui_hooks.operation_did_execute.append(_operation)
    gui_hooks.collection_did_temporarily_close.append(_collection_rouverte)
    gui_hooks.collection_did_load.append(_collection_rouverte)
    gui_hooks.sync_will_start.append(_synchro_debut)
    gui_hooks.sync_did_finish.append(_synchro_fin)


def ouvrir_fenetre(vue: str = "accueil") -> None:
    if profil.session is not None:
        aqt.dialogs.open(NOM_FENETRE, aqt.mw, vue)


@protege
def _ouvrir_parametres() -> None:
    ouvrir_fenetre("parametres")


@protege
def _ajouter_menu() -> None:
    # Un vrai menu : macOS n'affiche pas une action seule dans la barre.
    menu = QMenu("MediWiki", aqt.mw)
    for libelle, vue in MENU:
        action = QAction(t(libelle), aqt.mw)
        # Sans cela, macOS peut déplacer l'action dans le menu « Anki ».
        action.setMenuRole(QAction.MenuRole.NoRole)
        qconnect(action.triggered, lambda _=False, v=vue: ouvrir_fenetre(v))
        menu.addAction(action)
        _actions.append(action)
    aqt.mw.form.menubar.insertMenu(aqt.mw.form.menuHelp.menuAction(), menu)


def traduire_menu() -> None:
    """Après l'ouverture d'un profil ou un changement de langue."""
    for action, (libelle, _) in zip(_actions, MENU):
        action.setText(t(libelle))


@protege
def _ajouter_lien(liens: list[str], barre: Toolbar) -> None:
    liens.append(
        barre.create_link(
            "mediwiki", "MediWiki", ouvrir_fenetre, tip=t("Ouvrir MediWiki"), id="mediwiki"
        )
    )


@protege
def _profil_ouvert() -> None:
    profil.ouvrir_session(aqt.mw.pm.name, aqt.mw.pm.profileFolder())
    traduire_menu()


@protege
def _profil_ferme() -> None:
    # Fermer la fenêtre d'abord : elle lit la base.
    fenetre = aqt.dialogs.getInstance(NOM_FENETRE)
    if fenetre is not None:
        fenetre.close()
    session = profil.session
    if session is None:
        return
    session.changement()
    session.exploration.arreter(0)
    session.traducteur.arreter(0)
    # Anki appelle ce hook AVANT la synchronisation de fermeture. Fermer tout de
    # suite ferait passer les réponses du téléphone pour des inconnues.
    if aqt.mw.can_auto_sync():
        session.en_fermeture = True
    else:
        profil.fermer_session()


# Compteur
# ----------------------------------------------------------------------


def _annoncer(gagnes: int) -> None:
    if gagnes:
        texte = t("1 booster débloqué") if gagnes == 1 else t("{n} boosters débloqués", n=gagnes)
        tooltip(t("MediWiki : {texte}", texte=texte))


def _rafraichir() -> None:
    fenetre = aqt.dialogs.getInstance(NOM_FENETRE)
    if fenetre is not None:
        fenetre.actualiser()


def _noter_gain(gagnes: int, source: str) -> None:
    if gagnes:
        journal.info("%d booster(s) débloqué(s), %s", gagnes, source)


@protege
def _reponse(_reviewer: Any, carte: Any, _ease: int) -> None:
    if profil.session is not None:
        gagnes = profil.session.reponse(carte.id)
        _noter_gain(gagnes, "réponse")
        _annoncer(gagnes)
        _rafraichir()


@protege
def _operation(_changements: Any, _origine: Any) -> None:
    session = profil.session
    if session is None:
        return
    gagnes = session.changement()
    if gagnes is not None:
        _annoncer(gagnes)
        _rafraichir()


@protege
def _collection_rouverte(_col: Any) -> None:
    if profil.session is not None and not profil.session.en_fermeture:
        _annoncer(profil.session.changement() or 0)
        _rafraichir()


@protege
def _synchro_debut() -> None:
    if profil.session is not None:
        profil.session.synchro_debut()


@protege
def _synchro_fin() -> None:
    session = profil.session
    if session is None:
        return
    gagnes = session.synchro_fin()
    _noter_gain(gagnes, "synchronisation")
    if session.en_fermeture:
        profil.fermer_session()
    else:
        _annoncer(gagnes)
        _rafraichir()
