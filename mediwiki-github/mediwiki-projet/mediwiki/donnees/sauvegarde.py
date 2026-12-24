"""Sauvegardes de collection.db : rotation, contrôle et restauration."""

from __future__ import annotations

import os
import shutil
import sqlite3
from datetime import date, datetime
from pathlib import Path

from ..langue import t
from .erreurs import ErreurBase

# « MWKI » : permet de reconnaître un fichier qui n'est pas une base MediWiki.
APPLICATION_ID = 0x4D574B49
QUOTIDIENNES = 7
HEBDOMADAIRES = 4
AVANT_MIGRATION = 3


def dossier_sauvegardes(dossier: Path) -> Path:
    return dossier / "sauvegardes"


def _copier(connexion: sqlite3.Connection, cible: Path) -> None:
    """Copie cohérente, qui n'apparaît sous son nom final qu'une fois complète."""
    cible.parent.mkdir(parents=True, exist_ok=True)
    provisoire = cible.with_suffix(".tmp")
    provisoire.unlink(missing_ok=True)
    copie = sqlite3.connect(str(provisoire))
    try:
        connexion.backup(copie)
    finally:
        copie.close()
    os.replace(provisoire, cible)


def quotidienne(
    connexion: sqlite3.Connection, dossier: Path, jour: date | None = None
) -> Path:
    jour = jour or date.today()
    cible = dossier_sauvegardes(dossier) / f"collection-{jour.isoformat()}.db"
    _copier(connexion, cible)
    _faire_rotation(dossier)
    return cible


def avant_migration(connexion: sqlite3.Connection, dossier: Path, version: int) -> Path:
    horodatage = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    cible = (
        dossier_sauvegardes(dossier) / f"avant-migration-v{version}-{horodatage}.db"
    )
    _copier(connexion, cible)
    anciennes = sorted(
        cible.parent.glob("avant-migration-*.db"), key=lambda f: f.name.split("-", 3)[3]
    )
    for fichier in anciennes[:-AVANT_MIGRATION]:
        fichier.unlink(missing_ok=True)
    return cible


def exporter(connexion: sqlite3.Connection, dossier: Path, cible: Path) -> Path:
    """Copie à l'endroit choisi par l'utilisateur."""
    cible = cible if cible.suffix == ".db" else cible.with_name(cible.name + ".db")
    if cible.parent.resolve() == dossier.resolve():
        raise ErreurBase(t("Choisir un autre dossier que celui de MediWiki."))
    _copier(connexion, cible)
    return cible


def examiner(fichier: Path, version_max: int) -> dict[str, int]:
    """Ce que contient une copie. Une erreur claire si elle est inutilisable."""
    if not fichier.is_file() or not _est_saine(fichier):
        raise ErreurBase(t("Ce fichier est endommagé ou n'est pas une collection MediWiki."))
    connexion = sqlite3.connect(fichier.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        lire = lambda requete: connexion.execute(requete).fetchone()[0]  # noqa: E731
        if lire("PRAGMA application_id") != APPLICATION_ID:
            raise ErreurBase(t("Ce fichier n'est pas une collection MediWiki."))
        if (version := lire("PRAGMA user_version")) > version_max:
            raise ErreurBase(t("Cette copie vient d'une version plus récente de MediWiki."))
        return {
            "cartes": lire("SELECT count(*) FROM carte"),
            "boosters": lire("SELECT count(*) FROM deblocage") if version >= 2 else 0,
        }
    finally:
        connexion.close()


def mettre_de_cote(base: Path, dossier: Path) -> Path | None:
    """Garde le fichier actuel avant de le remplacer. Base fermée obligatoirement."""
    if not base.exists():
        return None
    horodatage = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    cote = dossier_sauvegardes(dossier) / f"avant-restauration-{horodatage}.db"
    cote.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(base, cote)
    return cote


def remplacer(base: Path, fichier: Path) -> None:
    """Le nouveau fichier n'apparaît qu'une fois complet."""
    provisoire = base.with_suffix(".restauration")
    shutil.copyfile(fichier, provisoire)
    # Un journal laissé par un arrêt brutal ne doit pas s'appliquer à la copie.
    base.with_name(base.name + "-journal").unlink(missing_ok=True)
    os.replace(provisoire, base)


def _dates(dossier: Path) -> list[tuple[date, Path]]:
    trouvees = []
    for fichier in dossier_sauvegardes(dossier).glob("collection-*.db"):
        try:
            jour = date.fromisoformat(fichier.stem.removeprefix("collection-"))
        except ValueError:
            continue
        trouvees.append((jour, fichier))
    return sorted(trouvees, reverse=True)


def _faire_rotation(dossier: Path) -> None:
    """Garde les 7 dernières, puis la plus récente de 4 semaines antérieures."""
    toutes = _dates(dossier)
    semaines: set[tuple[int, int]] = set()
    for jour, fichier in toutes[QUOTIDIENNES:]:
        semaine = jour.isocalendar()[:2]
        if semaine in semaines or len(semaines) >= HEBDOMADAIRES:
            fichier.unlink(missing_ok=True)
        else:
            semaines.add(semaine)


def derniere(dossier: Path) -> Path | None:
    toutes = _dates(dossier)
    return toutes[0][1] if toutes else None


def _est_saine(fichier: Path) -> bool:
    try:
        connexion = sqlite3.connect(str(fichier))
        try:
            return connexion.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        finally:
            connexion.close()
    except sqlite3.Error:
        return False


def restaurer(dossier: Path, nom_base: str) -> Path:
    """Remet la sauvegarde saine la plus récente. L'ancien fichier est conservé."""
    for _, fichier in _dates(dossier):
        if not _est_saine(fichier):
            continue
        base = dossier / nom_base
        if base.exists():
            horodatage = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            os.replace(base, dossier / f"collection-endommagee-{horodatage}.db")
        remplacer(base, fichier)
        return fichier
    raise ErreurBase(t("Aucune sauvegarde utilisable n'a été trouvée."))
