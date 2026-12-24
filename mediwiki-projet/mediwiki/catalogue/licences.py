"""Licences acceptées pour les images. Tout ce qui n'est pas listé est refusé.

L'API ne signale pas les logos protégés comme « non libres » : seule cette liste
protège.
"""

from __future__ import annotations

import re
from typing import Any

_DOMAINE_PUBLIC = re.compile(r"^(public domain|domaine public|pd\b|cc0\b|cc-zero|no restrictions)", re.I)
_LIBRE = re.compile(
    r"^(cc[ -]by([ -]sa)?[ -]\d|cc[ -]by([ -]sa)?$|gfdl|licence art libre|free art licen[sc]e|fal\b|lal\b|"
    r"attribution\b|mit\b|bsd\b|gpl|lgpl|agpl|ogl)",
    re.I,
)
_RESTREINTE = re.compile(r"\b(nc|nd|non-?commercial|no ?deriv)", re.I)


def examiner(image: dict[str, Any]) -> str | None:
    """Motif de refus, ou None si l'image peut être affichée avec attribution."""
    licence = image["licence"]
    if not image.get("url") or not image.get("source_url"):
        return "Adresse manquante"
    if not licence:
        return "Licence non indiquée"
    libre_de_droits = bool(_DOMAINE_PUBLIC.search(licence))
    if not libre_de_droits and (not _LIBRE.search(licence) or _RESTREINTE.search(licence)):
        return f"Licence non acceptée : {licence}"
    if not image["auteur"]:
        if not libre_de_droits:
            return "Auteur non indiqué"
        image["auteur"] = "Auteur non indiqué"
    return None
