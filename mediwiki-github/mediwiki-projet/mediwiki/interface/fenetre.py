"""Fenêtre MediWiki : une page web locale dans une fenêtre Qt."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import aqt
from aqt.qt import (
    QCloseEvent,
    QColor,
    QKeySequence,
    QMainWindow,
    QShortcut,
    Qt,
    QWidget,
    qconnect,
)
from aqt.utils import restoreGeom, saveGeom
from aqt.webview import AnkiWebView

from .. import langue
from . import pont

WEB = Path(__file__).parent / "web"
GEOMETRIE = "mediwiki"


class Fenetre(QMainWindow):
    # Lu par le gestionnaire de fenêtres d'Anki : fermeture sans question.
    silentlyClose = True

    def __init__(self, parent: QWidget, vue: str = "accueil") -> None:
        # Fenêtre indépendante : la fenêtre principale reste utilisable.
        super().__init__(None, Qt.WindowType.Window)
        self._fermee = False
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle("MediWiki")
        self.setMinimumSize(680, 520)
        self.resize(1000, 720)
        # ⌘W sur macOS, Ctrl+W ailleurs.
        qconnect(QShortcut(QKeySequence("Ctrl+W"), self).activated, self.close)

        self.web: AnkiWebView | None = AnkiWebView(self, title="mediwiki")
        self.web.set_bridge_command(self._message, self)
        self.setCentralWidget(self.web)
        self.charger(vue)
        restoreGeom(self, GEOMETRIE, default_size=(1000, 720))
        self.show()

    def charger(self, vue: str, message: str = "") -> None:
        """Affiche la page dans la langue choisie. message : à montrer dans les réglages."""
        if self.web is None:
            return
        module = aqt.mw.addonManager.addon_from_module(__name__)
        chemin = f"/_addons/{module}/interface/web"
        self.web.stdHtml(
            langue.page((WEB / "index.html").read_text(encoding="utf-8")),
            css=[f"{chemin}/style.css"],
            js=[f"{chemin}/app.js"],
            context=self,
            default_css=False,
        )
        # Fond clair quel que soit le thème d'Anki.
        self.web.page().setBackgroundColor(QColor("#ffffff"))
        code = langue.courante()
        textes = langue.textes() if code == langue.ANGLAIS else {}
        arguments = ", ".join(json.dumps(a) for a in (vue, code, textes, message))
        self.web.eval(f"MediWiki.demarrer({arguments})")

    def reopen(self, _parent: QWidget, vue: str = "accueil") -> None:
        """Appelé par Anki quand la fenêtre est déjà ouverte."""
        if self.web is not None:
            self.web.eval(f"MediWiki.montrer({json.dumps(vue)}); MediWiki.actualiser()")

    def actualiser(self) -> None:
        """La progression a changé pendant que la fenêtre est ouverte."""
        if self.web is not None:
            self.web.eval("MediWiki.actualiser()")

    def recharger(self) -> None:
        """La collection a été remplacée : tout est à relire."""
        if self.web is not None:
            self.web.eval("MediWiki.recharger()")

    def _message(self, message: str) -> Any:
        return pont.traiter(message)

    def closeEvent(self, event: QCloseEvent | None) -> None:
        if not self._fermee:
            self._fermee = True
            saveGeom(self, GEOMETRIE)
            if self.web is not None:
                self.web.cleanup()
                self.web = None
            aqt.dialogs.markClosed("MediWiki")
        super().closeEvent(event)
