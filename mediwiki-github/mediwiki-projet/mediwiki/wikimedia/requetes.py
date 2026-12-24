"""Demandes à MediaWiki et à Wikidata, et lecture de leurs réponses."""

from __future__ import annotations

import html
import re
import threading
from typing import Any, NamedTuple
from urllib.parse import quote

from ..langue import t
from . import client as reseau
from .client import Client, ErreurAPI, ErreurReseau

LOT = 50  # maximum d'identifiants par appel sans compte
LARGEUR = 960  # une des largeurs imposées par Wikimedia
Arret = threading.Event | None


class Membres(NamedTuple):
    articles: list[tuple[int, str]]
    categories: list[tuple[int, str]]
    suite: str | None


class Entite(NamedTuple):
    """Ce que Wikidata dit d'un sujet, réduit à ce qui sert à juger."""

    natures: frozenset[str]  # P31, « nature de l'élément »
    proprietes: frozenset[str]
    mesh: frozenset[str]  # branches MeSH, P672


class Traduction(NamedTuple):
    titre: str
    description: str | None
    article: str | None  # titre sur Wikipédia en anglais, None s'il n'y en a pas


def _contenu(donnees: dict[str, Any], liste: str) -> list[dict[str, Any]]:
    """Sans la liste attendue, une catégorie passerait pour vide et explorée."""
    try:
        contenu = donnees["query"][liste]
    except (KeyError, TypeError) as erreur:
        raise ErreurReseau(t("Réponse incomplète de Wikipédia.")) from erreur
    if not isinstance(contenu, list):
        raise ErreurReseau(t("Réponse incomplète de Wikipédia."))
    return contenu


def _toutes(trouvees: dict[int, Any], demandees: list[int]) -> dict[int, Any]:
    """MediaWiki nomme même les pages supprimées (« missing »). Une page absente de la
    réponse n'est donc pas supprimée : c'est la réponse qui est incomplète."""
    if not trouvees.keys() >= set(demandees):
        raise ErreurReseau(t("Réponse incomplète de Wikipédia."))
    return trouvees


def _pages(client: Client, parametres: dict[str, Any], arret: Arret) -> list[dict[str, Any]]:
    """Suit la pagination de MediaWiki et réunit les morceaux de chaque page."""
    reunies: dict[Any, dict[str, Any]] = {}
    suite: dict[str, str] = {}
    while True:
        donnees = client.api(
            reseau.WIKIPEDIA, {"action": "query"} | parametres | suite, arret
        )
        for page in _contenu(donnees, "pages"):
            cle = page.get("pageid") or page.get("title")
            connue = reunies.setdefault(cle, {})
            for champ, valeur in page.items():
                if isinstance(valeur, list) and champ in connue:
                    connue[champ] = connue[champ] + valeur
                else:
                    connue[champ] = valeur
        if "continue" not in donnees:
            return list(reunies.values())
        suite = donnees["continue"]


def categories_par_titre(client: Client, titres: list[str], arret: Arret) -> dict[str, int]:
    """Identifiants des catégories qui existent. Titres avec « Catégorie: »."""
    trouvees = {}
    for i in range(0, len(titres), LOT):
        for page in _pages(client, {"titles": "|".join(titres[i : i + LOT])}, arret):
            if page.get("ns") == 14 and "missing" not in page and "pageid" in page:
                trouvees[page["title"]] = page["pageid"]
    return trouvees


def membres(client: Client, categorie_id: int, suite: str | None, arret: Arret) -> Membres | None:
    """Une page de contenu d'une catégorie, ou None si elle n'existe plus."""
    parametres = {
        "action": "query", "list": "categorymembers", "cmpageid": categorie_id,
        "cmprop": "ids|title", "cmnamespace": "0|14", "cmlimit": "max",
    }
    if suite:
        parametres["cmcontinue"] = suite
    try:
        donnees = client.api(reseau.WIKIPEDIA, parametres, arret)
    except ErreurAPI as erreur:
        if erreur.code in ("nosuchpageid", "invalidcategory", "invalidparammix"):
            return None
        if erreur.code == "badcontinue" and suite:
            return membres(client, categorie_id, None, arret)
        raise
    contenu = _contenu(donnees, "categorymembers")
    return Membres(
        [(m["pageid"], m["title"]) for m in contenu if m["ns"] == 0],
        [(m["pageid"], m["title"]) for m in contenu if m["ns"] == 14],
        donnees.get("continue", {}).get("cmcontinue"),
    )


def pages(client: Client, identifiants: list[int], arret: Arret) -> dict[int, dict[str, Any]]:
    """Fiche de 50 articles au plus, avec leurs catégories visibles."""
    parametres = {
        "pageids": "|".join(map(str, identifiants)),
        "prop": "info|pageprops|description|categories|pageimages",
        "inprop": "url", "ppprop": "wikibase_item|disambiguation",
        "clshow": "!hidden", "cllimit": "max",
        "piprop": "name", "pilicense": "free", "pilimit": "50",
    }
    trouvees = {p["pageid"]: p for p in _pages(client, parametres, arret) if "pageid" in p}
    return _toutes(trouvees, identifiants)


def portails(
    client: Client, identifiants: list[int], recherches: list[str], arret: Arret
) -> dict[int, set[str]]:
    """Parmi des catégories cachées précises, celles de chaque article."""
    parametres = {
        "pageids": "|".join(map(str, identifiants)),
        "prop": "categories", "clcategories": "|".join(recherches), "cllimit": "max",
    }
    trouvees = {
        p["pageid"]: {c["title"] for c in p.get("categories", [])}
        for p in _pages(client, parametres, arret)
        if "pageid" in p
    }
    return _toutes(trouvees, identifiants)


def entites(client: Client, identifiants: list[str], arret: Arret) -> dict[str, Entite]:
    donnees = client.api(
        reseau.WIKIDATA,
        {"action": "wbgetentities", "ids": "|".join(identifiants), "props": "claims"},
        arret,
    )
    if not isinstance(donnees.get("entities"), dict):
        # Sans ce contrôle, cinquante articles seraient rejetés faute de preuve.
        raise ErreurReseau(t("Réponse incomplète de Wikidata."))
    resultat = {}
    for identifiant, brut in donnees["entities"].items():
        if "missing" in brut:
            continue
        # Une affirmation « obsolète » est une erreur connue de Wikidata.
        affirmations = {
            propriete: valides
            for propriete, liste in (brut.get("claims") or {}).items()
            if (valides := [a for a in liste if a.get("rank") != "deprecated"])
        }

        def valeurs(propriete: str) -> list[Any]:
            return [
                a["mainsnak"]["datavalue"]["value"]
                for a in affirmations.get(propriete, [])  # noqa: B023
                if a["mainsnak"].get("snaktype") == "value"
            ]

        resultat[identifiant] = Entite(
            frozenset(v["id"] for v in valeurs("P31")),
            frozenset(affirmations),
            frozenset(valeurs("P672")),
        )
        if "redirects" in brut:  # fiche fusionnée : on la retrouve sous l'ancien numéro
            resultat[brut["redirects"]["from"]] = resultat[identifiant]
    return resultat


def _texte(brut: str) -> str:
    sans_balises = re.sub(r"<(style|script)\b.*?</\1>|<[^>]+>", " ", brut, flags=re.S | re.I)
    return " ".join(html.unescape(sans_balises).split())


def images(client: Client, fichiers: list[str], arret: Arret) -> dict[str, dict[str, Any]]:
    """Dépôt, vignette, auteur et licence. fr.wikipedia répond aussi pour Commons."""
    parametres = {
        "titles": "|".join(f"Fichier:{f}" for f in fichiers),
        "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": LARGEUR,
        "iiextmetadatafilter": "LicenseShortName|LicenseUrl|Artist",
    }
    # Pas de _pages ici : la suite proposée par MediaWiki parcourt les anciennes
    # versions du fichier, qui ne servent à rien.
    donnees = client.api(reseau.WIKIPEDIA, {"action": "query"} | parametres, arret)
    resultat = {}
    for page in _contenu(donnees, "pages"):
        if not page.get("imageinfo"):
            continue
        info = page["imageinfo"][0]
        # Sans auteur ni licence, MediaWiki envoie une liste vide au lieu d'un objet.
        meta = {
            c: _texte(str(v.get("value", ""))) for c, v in (info.get("extmetadata") or {}).items()
        }
        nom = page["title"].split(":", 1)[1].replace(" ", "_")
        resultat[nom] = {
            "depot": "frwiki" if page.get("imagerepository") == "local" else "commons",
            "url": info.get("thumburl") or info.get("url"),
            # Un original plus petit est servi tel quel, sans être agrandi.
            "largeur": min(info.get("thumbwidth") or LARGEUR, info.get("width") or LARGEUR),
            "hauteur": min(info.get("thumbheight") or 10_000, info.get("height") or 10_000),
            "auteur": meta.get("Artist", "")[:300],
            "licence": meta.get("LicenseShortName", "")[:100],
            "licence_url": meta.get("LicenseUrl") or None,
            "source_url": info.get("descriptionurl"),
        }
    # Réponse tronquée : demander à part les fichiers qui n'ont pas été traités.
    if "continue" in donnees and 0 < len(resultat) < len(fichiers):
        resultat |= images(client, [f for f in fichiers if f not in resultat], arret)
    return resultat


def renommages(
    client: Client, depuis: str, suite: str | None, arret: Arret
) -> tuple[list[tuple[int, str, str, str]], str | None]:
    """[(article, date, ancien titre, nouveau titre)], du plus récent au plus ancien."""
    parametres = {
        "action": "query", "list": "logevents", "letype": "move", "lenamespace": "0",
        "leprop": "ids|title|timestamp|details", "lelimit": "max", "leend": depuis,
    }
    if suite:
        parametres["lecontinue"] = suite
    donnees = client.api(reseau.WIKIPEDIA, parametres, arret)
    trouves = [
        # « logpage » suit l'article ; « pageid » désigne la redirection laissée derrière.
        (e["logpage"], e["timestamp"], e["title"], e["params"]["target_title"])
        for e in _contenu(donnees, "logevents")
        if e.get("logpage") and e.get("title") and e.get("params", {}).get("target_ns") == 0
    ]
    return trouves, donnees.get("continue", {}).get("lecontinue")


def extrait(client: Client, page_id: int) -> tuple[str, int] | None:
    """Introduction de l'article et numéro de révision."""
    trouvees = _pages(
        client,
        {"pageids": page_id, "prop": "extracts|info", "exintro": "1", "explaintext": "1"},
        None,
    )
    if not trouvees or "missing" in trouvees[0]:
        return None
    return trouvees[0].get("extract", "").strip(), trouvees[0].get("lastrevid", 0)


# Anglais
# ----------------------------------------------------------------------


def _majuscule(nom: str) -> str:
    """Wikidata écrit « asthma ». « mRNA », « pH » et « p53 » restent tels quels."""
    return nom[0].upper() + nom[1:] if nom[:2].isalpha() and nom[:2].islower() else nom


def traductions(
    client: Client, fiches: dict[int, str], arret: Arret
) -> dict[int, Traduction | None]:
    """{article: fiche Wikidata} devient {article: titre et description en anglais}.

    None : ni article ni nom anglais. La carte reste alors en français.
    """
    try:
        donnees = client.api(
            reseau.WIKIDATA,
            {"action": "wbgetentities", "ids": "|".join(dict.fromkeys(fiches.values())),
             "props": "sitelinks|labels|descriptions", "sitefilter": "enwiki", "languages": "en|mul"},
            arret,
        )
    except ErreurAPI as erreur:
        # Un seul numéro inconnu fait refuser tout le lot : l'isoler.
        if erreur.code != "no-such-entity":
            raise
        if len(fiches) == 1:
            return dict.fromkeys(fiches)
        lignes, milieu = list(fiches.items()), len(fiches) // 2
        return (traductions(client, dict(lignes[:milieu]), arret)
                | traductions(client, dict(lignes[milieu:]), arret))
    if not isinstance(donnees.get("entities"), dict):
        raise ErreurReseau(t("Réponse incomplète de Wikidata."))
    connues: dict[str, dict[str, Any]] = {}
    for identifiant, brut in donnees["entities"].items():
        connues[identifiant] = brut
        if "redirects" in brut:
            connues[brut["redirects"]["from"]] = brut

    def lire(brut: dict[str, Any]) -> Traduction | None:
        # Un objet vide peut arriver sous la forme d'une liste vide.
        noms, descriptions = brut.get("labels") or {}, brut.get("descriptions") or {}
        article = ((brut.get("sitelinks") or {}).get("enwiki") or {}).get("title")
        # « mul » : nom commun à toutes les langues.
        nom = (noms.get("en") or noms.get("mul") or {}).get("value")
        titre = article or (_majuscule(nom) if nom else None)
        if not titre:
            return None
        return Traduction(titre, (descriptions.get("en") or {}).get("value"), article)

    return {i: lire(connues.get(q, {})) for i, q in fiches.items()}


def extrait_anglais(client: Client, article: str) -> str:
    """Introduction de l'article anglais, vide s'il a disparu."""
    donnees = client.api(
        reseau.WIKIPEDIA_ANGLAIS,
        {"action": "query", "titles": article, "redirects": "1",
         "prop": "extracts", "exintro": "1", "explaintext": "1"},
        None,
    )
    trouvees = _contenu(donnees, "pages")
    return trouvees[0].get("extract", "").strip() if trouvees else ""


def adresse_anglaise(article: str) -> str:
    return "https://en.wikipedia.org/wiki/" + quote(article.replace(" ", "_"), safe="/:(),'")
