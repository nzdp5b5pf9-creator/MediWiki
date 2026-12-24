"""Ouverture, vérification, migration et transactions des bases de MediWiki.

Seul le dossier `donnees` contient du SQL. Une base existante n'est jamais
remplacée automatiquement : en cas de doute, une erreur explicite est levée.
"""

from __future__ import annotations

import lzma
import os
import re
import shutil
import sqlite3
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from ..langue import t
from . import sauvegarde
from .sauvegarde import APPLICATION_ID
from .erreurs import (
    ErreurBase,
    ErreurCorruption,
    ErreurMigration,
    ErreurSchema,
    ErreurVersionFuture,
)

NOM_FICHIER = "collection.db"
DOSSIER_MIGRATIONS = Path(__file__).parent / "migrations"

CATALOGUE = "catalogue.db"
CATALOGUE_ID = 0x4D574B43  # « MWKC »
MIGRATIONS_CATALOGUE = Path(__file__).parent / "migrations_catalogue"
CATALOGUE_INITIAL = Path(__file__).parent.parent / "catalogue_initial" / "catalogue.xz"


def maintenant() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def lister_migrations(dossier: Path = DOSSIER_MIGRATIONS) -> list[tuple[int, str]]:
    """Migrations triées, numérotées 1, 2, 3… sans trou."""
    trouvees = []
    for chemin in sorted(dossier.glob("*.sql")):
        prefixe = re.match(r"(\d+)_", chemin.name)
        if prefixe:
            trouvees.append((int(prefixe[1]), chemin.read_text(encoding="utf-8")))
    if [n for n, _ in trouvees] != list(range(1, len(trouvees) + 1)):
        raise ErreurMigration(t("Les fichiers de migration sont incomplets."))
    return trouvees


def decouper(script: str) -> Iterator[str]:
    """Découpe un script en instructions, déclencheurs compris.

    `executescript` validerait la transaction en cours : on exécute donc les
    instructions une par une.
    """
    tampon = ""
    for ligne in script.splitlines(keepends=True):
        tampon += ligne
        if sqlite3.complete_statement(tampon):
            yield tampon
            tampon = ""
    if re.sub(r"--[^\n]*", "", tampon).strip():
        raise ErreurMigration(t("Une instruction SQL est incomplète."))


def _connecter(chemin: str) -> sqlite3.Connection:
    # isolation_level=None : les transactions sont toujours explicites.
    connexion = sqlite3.connect(chemin, isolation_level=None, timeout=5)
    connexion.row_factory = sqlite3.Row
    try:
        connexion.execute("PRAGMA foreign_keys = ON")
        connexion.execute("PRAGMA synchronous = FULL")
    except sqlite3.Error:
        # Fichier illisible : ne pas le garder verrouillé, il faut pouvoir le déplacer.
        connexion.close()
        raise
    return connexion


def _empreinte(connexion: sqlite3.Connection) -> dict[str, str]:
    lignes = connexion.execute(
        "SELECT type || ' ' || name, sql FROM sqlite_master"
        " WHERE name NOT LIKE 'sqlite_%' AND sql IS NOT NULL"
    )
    return {nom: " ".join(sql.split()) for nom, sql in lignes}


class Base:
    """Une connexion à la collection d'un profil."""

    def __init__(
        self,
        dossier: Path,
        migrations: Path = DOSSIER_MIGRATIONS,
        nom: str = NOM_FICHIER,
        identifiant: int = APPLICATION_ID,
        precieuse: bool = True,
    ) -> None:
        self.dossier = dossier
        self.chemin = dossier / nom
        self._identifiant = identifiant
        # Faux pour une base reconstructible : pas de copie avant migration, qui
        # prendrait la place de celles de la collection.
        self._precieuse = precieuse
        self._migrations = lister_migrations(migrations)
        self._connexion: sqlite3.Connection | None = None

    # Cycle de vie
    # ------------------------------------------------------------------

    @property
    def ouverte(self) -> bool:
        return self._connexion is not None

    @property
    def connexion(self) -> sqlite3.Connection:
        if self._connexion is None:
            raise ErreurBase(t("La base est fermée."))
        return self._connexion

    def ouvrir(self) -> Base:
        try:
            self.dossier.mkdir(parents=True, exist_ok=True)
            existait = self.chemin.exists() and self.chemin.stat().st_size > 0
            if self._precieuse and not existait and sauvegarde.derniere(self.dossier):
                # Ne jamais repartir de zéro en silence : la sauvegarde du soir
                # remplacerait la bonne copie du jour par une base vide.
                raise ErreurCorruption(t("Le fichier de la collection a disparu ou est vide."))
            self._connexion = _connecter(str(self.chemin))
            if existait:
                self._verifier_integrite()
            self._migrer(existait)
            self._verifier_schema()
        except ErreurBase:
            self.fermer()
            raise
        except sqlite3.DatabaseError as erreur:
            self.fermer()
            if isinstance(erreur, sqlite3.OperationalError):
                raise ErreurBase(t("Impossible d'ouvrir la base : {erreur}", erreur=erreur)) from erreur
            raise ErreurCorruption(t("Le fichier de la base est endommagé.")) from erreur
        except OSError as erreur:
            self.fermer()
            raise ErreurBase(
                t("Impossible d'accéder au dossier de MediWiki : {erreur}", erreur=erreur)
            ) from erreur
        return self

    def fermer(self) -> None:
        if self._connexion is not None:
            self._connexion.close()
            self._connexion = None

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Tout est écrit, ou rien."""
        connexion = self.connexion
        if connexion.in_transaction:
            raise ErreurBase(t("Une transaction est déjà en cours."))
        connexion.execute("BEGIN IMMEDIATE")
        try:
            yield connexion
            connexion.execute("COMMIT")
        except BaseException:
            if connexion.in_transaction:
                connexion.execute("ROLLBACK")
            raise

    # Contrôles
    # ------------------------------------------------------------------

    @property
    def version(self) -> int:
        return self.connexion.execute("PRAGMA user_version").fetchone()[0]

    @property
    def version_attendue(self) -> int:
        return self._migrations[-1][0]

    def _verifier_integrite(self) -> None:
        identifiant = self.connexion.execute("PRAGMA application_id").fetchone()[0]
        if identifiant != self._identifiant:
            raise ErreurCorruption(t("Ce fichier n'est pas une base MediWiki."))
        resultat = self.connexion.execute("PRAGMA quick_check").fetchone()[0]
        if resultat != "ok":
            raise ErreurCorruption(t("Le contrôle d'intégrité de la base a échoué."))
        if self.connexion.execute("PRAGMA foreign_key_check").fetchone():
            raise ErreurCorruption(t("La base contient des liens rompus."))

    def _verifier_schema(self) -> None:
        """Compare le schéma réel à celui que produisent les migrations."""
        modele = _connecter(":memory:")
        try:
            for _, script in self._migrations:
                for instruction in decouper(script):
                    modele.execute(instruction)
            attendu = _empreinte(modele)
        finally:
            modele.close()
        reel = _empreinte(self.connexion)
        ecarts = sorted(
            nom for nom in attendu.keys() | reel.keys() if attendu.get(nom) != reel.get(nom)
        )
        if ecarts:
            raise ErreurSchema(t("Schéma inattendu : {ecarts}.", ecarts=", ".join(ecarts[:5])))

    # Migrations
    # ------------------------------------------------------------------

    def _migrer(self, existait: bool) -> None:
        depart = self.version
        if depart > self.version_attendue:
            raise ErreurVersionFuture(t("Cette base vient d'une version plus récente de MediWiki."
                " Mettre l'extension à jour pour l'ouvrir."))
        if depart == self.version_attendue:
            return
        if existait and self._precieuse:
            sauvegarde.avant_migration(self.connexion, self.dossier, depart)
        for numero, script in self._migrations[depart:]:
            try:
                with self.transaction() as connexion:
                    for instruction in decouper(script):
                        connexion.execute(instruction)
                    if numero == 1:
                        connexion.execute(f"PRAGMA application_id = {self._identifiant}")
                        connexion.executemany(
                            "INSERT INTO meta(cle, valeur) VALUES(?, ?)",
                            [("appareil_id", uuid.uuid4().hex), ("cree_le", maintenant())],
                        )
                    connexion.execute(f"PRAGMA user_version = {numero}")
            except sqlite3.Error as erreur:
                raise ErreurMigration(
                    t("La mise à jour {numero} de la base a échoué. Rien n'a été modifié.", numero=numero)
                ) from erreur


class BaseCatalogue(Base):
    """Le catalogue : lu par la fenêtre pendant que l'exploration y écrit.

    Chaque fil d'exécution ouvre sa propre connexion.
    """

    def __init__(
        self, dossier: Path, initial: Path | None = None, version_connue: Callable[[], int] = lambda: 0
    ) -> None:
        super().__init__(dossier, MIGRATIONS_CATALOGUE, CATALOGUE, CATALOGUE_ID, precieuse=False)
        self.reconstruite = False
        self._initial = initial  # catalogue fourni avec l'extension
        self._version_connue = version_connue
        self.amorcee = False
        self.echec_amorcage: str | None = None

    def _vierge(self) -> bool:
        """Vrai seulement si aucune exploration n'a jamais commencé ici."""
        if not self.chemin.exists() or self.chemin.stat().st_size == 0:
            return True
        try:
            c = sqlite3.connect(self.chemin, timeout=5)
            try:
                return c.execute("SELECT 1 FROM meta WHERE cle = 'depart_le'").fetchone() is None
            finally:
                c.close()
        except sqlite3.Error:
            return False  # abîmé ou occupé : l'ouverture décidera

    def _amorcer(self) -> None:
        """Pose le catalogue fourni, jamais à la place d'un catalogue commencé.

        En cas d'échec, on continue sans lui : l'exploration reste possible.
        """
        self.amorcee, self.echec_amorcage = False, None
        if self._initial is None or not self._initial.exists():
            return
        provisoire = self.dossier / "catalogue.provisoire"
        try:
            if not self._vierge():
                return
            self.dossier.mkdir(parents=True, exist_ok=True)
            with lzma.open(self._initial) as source, open(provisoire, "wb") as cible:
                shutil.copyfileobj(source, cible, 1 << 20)
            c = _connecter(str(provisoire))
            try:
                # Un numéro que la collection ne connaît pas : ses cartes citent le
                # classement de leur tirage.
                version = self._version_connue() + 1
                c.execute("BEGIN")
                ancienne = c.execute("SELECT version FROM classement").fetchone()[0]
                if version != ancienne:
                    c.execute(
                        "INSERT INTO classement SELECT ?, cree_le, debut, fin, population, complet, seuils"
                        " FROM classement WHERE version = ?", (version, ancienne))
                    c.execute("UPDATE rarete SET version = ?", (version,))
                    c.execute("DELETE FROM classement WHERE version = ?", (ancienne,))
                c.executemany("INSERT INTO meta(cle, valeur) VALUES(?, ?)",
                              [("appareil_id", uuid.uuid4().hex), ("cree_le", maintenant())])
                c.execute("COMMIT")
            finally:
                c.close()
            for suffixe in ("-wal", "-shm"):
                self.chemin.with_name(self.chemin.name + suffixe).unlink(missing_ok=True)
            os.replace(provisoire, self.chemin)
            self.amorcee = True
        except (OSError, EOFError, lzma.LZMAError, sqlite3.Error, TypeError) as erreur:
            self.echec_amorcage = f"{type(erreur).__name__} : {erreur}"
            try:
                provisoire.unlink(missing_ok=True)
            except OSError:
                pass  # l'échec est déjà signalé

    def ouvrir(self) -> BaseCatalogue:
        self._amorcer()
        try:
            super().ouvrir()
        except (ErreurCorruption, ErreurSchema):
            # Reconstructible : on met le fichier de côté et on repart à neuf.
            horodatage = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            self.chemin.replace(self.dossier / f"catalogue-endommage-{horodatage}.db")
            for suffixe in ("-wal", "-shm"):
                self.chemin.with_name(self.chemin.name + suffixe).unlink(missing_ok=True)
            self._amorcer()
            super().ouvrir()
            self.reconstruite = True
        self.connexion.execute("PRAGMA journal_mode = WAL")
        # Une coupure peut perdre la dernière page explorée, jamais la cohérence.
        self.connexion.execute("PRAGMA synchronous = NORMAL")
        return self
