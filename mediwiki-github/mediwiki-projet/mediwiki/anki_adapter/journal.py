"""Journal officiel d'Anki pour les extensions."""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any

from aqt.addons import AddonManager

journal = AddonManager.get_logger(__name__)


def protege(fonction: Callable[..., Any]) -> Callable[..., Any]:
    """Une erreur de MediWiki est notée, sans jamais bloquer Anki."""

    @functools.wraps(fonction)
    def enveloppe(*args: Any, **kwargs: Any) -> Any:
        try:
            return fonction(*args, **kwargs)
        except Exception:
            journal.exception("Erreur dans %s", fonction.__name__)
            return None

    return enveloppe
