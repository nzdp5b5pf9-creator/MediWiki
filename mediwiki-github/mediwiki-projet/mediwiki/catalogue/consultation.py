"""Introduction et image d'un article, téléchargées quand on le consulte."""

from __future__ import annotations

import hashlib
import os
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ..langue import t
from ..wikimedia import requetes
from ..wikimedia.client import Client, ErreurAPI, ErreurReseau
from . import licences

EXTENSIONS = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif"}
FRAICHEUR = timedelta(days=30)
CACHE_MAX = 500 * 1024 * 1024


def _perime(extrait: dict[str, Any] | None) -> bool:
    if extrait is None:
        return True
    age = datetime.now(timezone.utc) - datetime.fromisoformat(extrait["recupere_le"])
    return age > FRAICHEUR


def _sans_texte(source: dict[str, Any], complet: bool) -> bool:
    """Une carte fermée n'a besoin de l'introduction que s'il n'y a pas de description."""
    return _perime(source["extrait"]) if complet else not (source["description"] or source["extrait"])


def extrait_anglais(traduction: dict[str, Any] | None) -> dict[str, Any] | None:
    """L'introduction anglaise déjà lue, dans la même forme que la française."""
    if traduction is None or traduction["extrait"] is None:
        return None
    return {"texte": traduction["extrait"], "recupere_le": traduction["recupere_le"]}


def manque(
    fiche: dict[str, Any], dossier: Path, complet: bool = True, anglais: bool = False
) -> dict[str, bool]:
    """Ce qu'il faut télécharger. En anglais, le texte français ne sert qu'aux articles
    qui n'existent pas en anglais."""
    image = fiche["image"]
    en_ligne = fiche["motif"] not in ("supprime", "redirection")
    traduction = fiche.get("traduction") if anglais else None
    a_traduire = anglais and traduction is None and bool(fiche.get("wikidata_id"))
    article = bool(traduction and traduction["article"])
    besoins = {
        "extrait": en_ligne and not article and _sans_texte(fiche, complet),
        "image": en_ligne and image is not None and image["etat"] != "refusee"
        and locale(image, dossier) is None,
    }
    if anglais:
        besoins["traduction"] = a_traduire
        besoins["extrait_anglais"] = article and _sans_texte(
            {"description": traduction["description"], "extrait": extrait_anglais(traduction)}, complet)
    return besoins


def telecharger(
    client: Client, fiche: dict[str, Any], besoins: dict[str, bool], dossier: Path,
    proteges: frozenset[str] = frozenset(), complet: bool = True,
) -> dict[str, Any]:
    """Hors du fil principal : réseau et fichiers, jamais la base."""
    resultat: dict[str, Any] = {
        "extrait": None, "image": None, "erreur": None, "traduction": None, "extrait_anglais": None,
    }
    page_id = fiche["page_id"]
    try:
        if besoins.get("traduction"):
            demandee = requetes.traductions(client, {page_id: fiche["wikidata_id"]}, None)
            resultat["traduction"] = demandee
            trouvee = demandee[page_id] or requetes.Traduction(None, None, None)
            fiche = fiche | {"traduction": trouvee._asdict() | {"extrait": None, "recupere_le": None}}
            besoins = manque(fiche, dossier, complet, anglais=True)
        if besoins.get("extrait_anglais"):
            resultat["extrait_anglais"] = requetes.extrait_anglais(client, fiche["traduction"]["article"])
        if besoins["extrait"]:
            resultat["extrait"] = requetes.extrait(client, fiche["page_id"])
        if besoins["image"]:
            image = fiche["image"]
            if image["etat"] == "attente":
                trouvee = requetes.images(client, [image["fichier"]], None).get(image["fichier"])
                motif = licences.examiner(trouvee) if trouvee else "Fichier introuvable"
                resultat["image"] = (trouvee, motif)
                image = None if motif else trouvee | {"fichier": image["fichier"], "etat": "admise"}
            if image:
                obtenir(client, image, dossier, proteges)
    except (ErreurReseau, ErreurAPI, OSError) as erreur:
        resultat["erreur"] = str(erreur)
    return resultat


def locale(image: dict[str, Any], dossier: Path) -> str | None:
    """Nom du fichier déjà téléchargé, s'il existe."""
    if image["etat"] != "admise":
        return None
    for extension in EXTENSIONS.values():
        nom = f"{empreinte(image['depot'], image['fichier'])}.{extension}"
        if (dossier / nom).exists():
            return nom
    return None


def empreinte(depot: str, fichier: str) -> str:
    """Un fichier de Wikimedia = un nom local, quel que soit l'article qui l'utilise."""
    return hashlib.sha256(f"{depot}/{fichier}/{requetes.LARGEUR}".encode()).hexdigest()[:32]


_verrou = threading.Lock()
_en_cours: dict[str, threading.Lock] = {}


def obtenir(client: Client, image: dict[str, Any], dossier: Path, proteges: frozenset[str]) -> None:
    """Télécharge l'image une seule fois, même si deux cartes la demandent ensemble."""
    cle = empreinte(image["depot"], image["fichier"])
    with _verrou:
        verrou = _en_cours.setdefault(cle, threading.Lock())
    with verrou:
        if locale(image, dossier) is None:
            _ranger(*client.image(image["url"]), cle, dossier, proteges)


def _ranger(contenu: bytes, genre: str, cle: str, dossier: Path, proteges: frozenset[str]) -> None:
    if genre not in EXTENSIONS:
        raise ErreurReseau(t("Format d'image non pris en charge."))
    nom = f"{cle}.{EXTENSIONS[genre]}"
    dossier.mkdir(parents=True, exist_ok=True)
    provisoire = dossier / (nom + ".partiel")
    provisoire.write_bytes(contenu)
    os.replace(provisoire, dossier / nom)
    with _verrou:
        _faire_de_la_place(dossier, proteges)


def _faire_de_la_place(dossier: Path, proteges: frozenset[str]) -> None:
    """Retire les plus anciennes, jamais celles des cartes obtenues."""
    fichiers = sorted(
        (
            (f.stat().st_mtime, f.stat().st_size, f)
            for f in dossier.iterdir()
            if f.suffix != ".partiel" and f.stem not in proteges
        ),
        reverse=True, key=lambda f: f[0],
    )
    total = 0
    for _, taille, fichier in fichiers:
        total += taille
        if total > CACHE_MAX:
            fichier.unlink(missing_ok=True)
