# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 nzdp5b5pf9-creator
# https://github.com/nzdp5b5pf9-creator/MediWiki
"""MediWiki : les révisions Anki deviennent une collection de cartes médicales.

Ce fichier ne fait que brancher l'extension sur Anki. Hors d'Anki (tests), il
ne fait rien : les modules `metier` et `donnees` s'utilisent alors seuls.
"""

from __future__ import annotations

try:
    from aqt import mw
except ImportError:
    mw = None

if mw is not None:
    from .anki_adapter import hooks

    hooks.installer()
