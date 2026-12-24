"""File de téléchargements propre à MediWiki.

Anki partage ses fils d'exécution entre toutes ses tâches de fond : une galerie de
24 images sur un réseau lent les occuperait, et retarderait la fermeture.
"""

from __future__ import annotations

import queue
import threading
from collections.abc import Callable
from typing import Any

from .journal import journal

FILS = 2


class Telechargeur:
    def __init__(self, sur_le_fil_principal: Callable[[Callable[[], None]], None]) -> None:
        self._principal = sur_le_fil_principal
        self._file: queue.SimpleQueue[tuple[Callable[[], Any], Callable[[Any], None]] | None]
        self._file = queue.SimpleQueue()
        self._ferme = False
        self._fils: list[threading.Thread] = []

    def ajouter(self, tache: Callable[[], Any], fini: Callable[[Any], None]) -> None:
        """fini reçoit le résultat, ou None si la tâche a échoué (l'erreur est notée)."""
        if self._ferme:
            return
        if not self._fils:
            # « daemon » : un téléchargement bloqué n'empêche jamais Anki de quitter.
            self._fils = [
                threading.Thread(target=self._boucle, name="mediwiki-images", daemon=True)
                for _ in range(FILS)
            ]
            for fil in self._fils:
                fil.start()
        self._file.put((tache, fini))

    def fermer(self) -> None:
        self._ferme = True
        for _ in self._fils:
            self._file.put(None)

    def _boucle(self) -> None:
        while (element := self._file.get()) is not None and not self._ferme:
            tache, fini = element
            resultat = None
            try:
                resultat = tache()
            except Exception:
                journal.exception("Un téléchargement a échoué")
            if not self._ferme:
                self._principal(lambda f=fini, r=resultat: f(r))
