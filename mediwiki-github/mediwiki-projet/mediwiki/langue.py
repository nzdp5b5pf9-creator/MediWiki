"""Langue de l'interface.

Le français du code sert de clé : langues/en.json donne l'anglais de chaque texte. Un
texte absent du fichier reste en français ; les tests vérifient qu'il n'en manque aucun.
"""

from __future__ import annotations

import html
import json
import re
from functools import cache
from pathlib import Path

FRANCAIS, ANGLAIS = "fr", "en"
LANGUES = (FRANCAIS, ANGLAIS)

_courante = FRANCAIS


@cache
def textes() -> dict[str, str]:
    """{français: anglais}"""
    return json.loads((Path(__file__).parent / "langues" / "en.json").read_text(encoding="utf-8"))


def courante() -> str:
    return _courante


def choisir(langue: str) -> None:
    global _courante
    _courante = langue if langue in LANGUES else FRANCAIS


def t(texte: str, /, **valeurs: object) -> str:
    """Le texte dans la langue choisie, puis ses {valeurs}."""
    if _courante == ANGLAIS:
        texte = textes().get(texte, texte)
    return texte.format(**valeurs) if valeurs else texte


def francais(texte: str, /, **valeurs: object) -> str:
    """Comme t, mais toujours en français : pour ce qui est écrit dans la collection."""
    return texte.format(**valeurs) if valeurs else texte


def preuve(texte: str) -> str:
    """Un élément retenu, enregistré en français dans le catalogue."""
    if texte.startswith("portail "):
        return t("portail {nom}", nom=t(texte.removeprefix("portail ")))
    return t(" et ").join(map(t, texte.split(" et ")))


_MORCEAU = re.compile(r">([^<>]*[^<>\s][^<>]*)<|\b(aria-label|placeholder)=\"([^\"]+)\"")


def page(source: str) -> str:
    """La page web, traduite : ses textes et ses attributs lisibles."""
    if _courante == FRANCAIS:
        return source

    def remplacer(m: re.Match[str]) -> str:
        if m[2]:
            return f'{m[2]}="{html.escape(t(html.unescape(m[3])))}"'
        texte = m[1]
        coeur = texte.strip()
        return f">{texte.replace(coeur, html.escape(t(html.unescape(coeur)), quote=False))}<"

    return _MORCEAU.sub(remplacer, source)


def morceaux(source: str) -> set[str]:
    """Tous les textes de la page, tels qu'ils servent de clés."""
    return {html.unescape((m[1] or m[3]).strip()) for m in _MORCEAU.finditer(source)}
