"""Modèle de carte, le même partout : galerie, booster, catalogue, grand format."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

RESUME_MAX = 180


@dataclass(frozen=True)
class Image:
    adresse: str | None  # None : pas encore téléchargée
    largeur: int | None
    hauteur: int | None
    auteur: str | None
    licence: str | None
    licence_url: str | None
    source_url: str | None
    schema: bool  # dessin ou schéma : à montrer en entier, jamais recadré


@dataclass(frozen=True)
class Rarete:
    niveau: int
    code: str
    libelle: str
    classement: int  # version du classement
    classement_le: str
    provisoire: bool


@dataclass(frozen=True)
class Consultations:
    total: int
    mois: int
    debut: str
    fin: str


@dataclass(frozen=True)
class Carte:
    page_id: int
    titre: str
    resume: str
    specialites: tuple[str, ...]
    url: str | None
    image: Image | None
    sans_image: str | None  # pourquoi il n'y a pas d'image
    consultations: Consultations | None
    rarete: Rarete | None
    sans_rarete: str | None  # pourquoi l'article n'est pas classé
    obtenue_le: str | None
    etiquettes: tuple[dict[str, Any], ...] = ()

    def page(self) -> dict[str, Any]:
        """Forme envoyée à l'interface."""
        return asdict(self)


def resumer(description: str | None, extrait: str | None) -> str:
    """Description de Wikipédia, sinon première phrase de l'introduction."""
    if description and description.strip():
        texte = description.strip()
        return texte[0].upper() + texte[1:]
    texte = " ".join((extrait or "").split())
    # Fin de phrase : un point suivi d'une majuscule, sans couper « M. Pasteur ».
    phrase = re.match(r".{25,}?[a-zà-ÿ)»0-9]{2,}[.!?](?=\s+[A-ZÀ-Ý«]|$)", texte)
    texte = phrase[0] if phrase else texte
    if len(texte) <= RESUME_MAX:
        return texte
    return texte[: RESUME_MAX - 1].rsplit(" ", 1)[0].rstrip(" ,;:(") + "…"


def est_schema(fichier: str) -> bool:
    """Sur Wikimedia, les photos sont en JPEG et les schémas en SVG, PNG ou GIF."""
    return not re.search(r"\.(jpe?g|tiff?|webp)$", fichier, re.I)
