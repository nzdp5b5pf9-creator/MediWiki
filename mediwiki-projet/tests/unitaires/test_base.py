from __future__ import annotations

import sqlite3
from datetime import date, timedelta

import pytest

from mediwiki.donnees import sauvegarde
from mediwiki.donnees.base import APPLICATION_ID, DOSSIER_MIGRATIONS, Base, decouper
from mediwiki.donnees.erreurs import (
    ErreurBase,
    ErreurCorruption,
    ErreurMigration,
    ErreurSchema,
    ErreurVersionFuture,
)

CARTE = "INSERT INTO carte(page_id,titre,url,niveau,vues_12m,obtenue_le) VALUES(?,?,?,?,?,?)"


@pytest.fixture
def base(tmp_path):
    b = Base(tmp_path / "mediwiki").ouvrir()
    yield b
    b.fermer()


def migrations_v2(tmp_path, sql):
    dossier = tmp_path / "migrations"
    dossier.mkdir()
    for f in DOSSIER_MIGRATIONS.glob("*.sql"):
        (dossier / f.name).write_bytes(f.read_bytes())
    (dossier / "008_essai.sql").write_text(sql, encoding="utf-8")
    return dossier


def test_creation_au_premier_lancement(base):
    c = base.connexion
    assert base.chemin.exists()
    assert base.version == 7
    assert c.execute("PRAGMA application_id").fetchone()[0] == APPLICATION_ID
    assert c.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    libelles = [r[0] for r in c.execute("SELECT libelle FROM niveau_rarete ORDER BY niveau")]
    assert libelles == ["Commun", "Peu commun", "Rare", "Épique", "Légendaire", "Mythique"]
    chances = [r[0] for r in c.execute("SELECT dix_milliemes FROM probabilite_drop ORDER BY niveau")]
    assert chances == [6000, 2200, 1000, 500, 250, 50]
    # Aucune fausse donnée.
    for table in ("carte", "booster", "acquisition", "revision_vue", "progression"):
        assert c.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


def test_conservation_apres_reouverture(base):
    with base.transaction() as c:
        c.execute(CARTE, (98465, "Rougeole", "u", 3, 58359, "2026-12-23"))
    appareil = base.connexion.execute("SELECT valeur FROM meta WHERE cle='appareil_id'").fetchone()[0]
    base.fermer()
    base.ouvrir()
    assert base.connexion.execute("SELECT titre FROM carte").fetchone()[0] == "Rougeole"
    assert base.connexion.execute("SELECT valeur FROM meta WHERE cle='appareil_id'").fetchone()[0] == appareil


def test_transaction_annulee_en_entier(base):
    with pytest.raises(sqlite3.IntegrityError):
        with base.transaction() as c:
            c.execute(CARTE, (1, "A", "u", 1, 1, "x"))
            c.execute(CARTE, (1, "B", "u", 1, 1, "x"))
    assert base.connexion.execute("SELECT count(*) FROM carte").fetchone()[0] == 0


def test_transactions_imbriquees_refusees(base):
    with pytest.raises(ErreurBase):
        with base.transaction():
            with base.transaction():
                pass
    assert not base.connexion.in_transaction


def test_booster_incomplet_refuse(base):
    c = base.connexion
    c.execute(
        "INSERT INTO booster(booster_id,appareil_id,numero,ouvert_le,catalogue_version,profil_id)"
        " VALUES('b','a',1,'x',1,1)"
    )
    with pytest.raises(sqlite3.IntegrityError, match="5 cartes"):
        c.execute("UPDATE booster SET etat='scelle'")


def test_fichier_corrompu_signale_et_conserve(tmp_path):
    chemin = tmp_path / "collection.db"
    chemin.write_bytes(b"ceci n'est pas une base" * 100)
    avant = chemin.read_bytes()
    with pytest.raises(ErreurCorruption):
        Base(tmp_path).ouvrir()
    assert chemin.read_bytes() == avant


def test_base_etrangere_refusee(tmp_path):
    c = sqlite3.connect(tmp_path / "collection.db")
    c.execute("CREATE TABLE autre(x)")
    c.commit()
    c.close()
    with pytest.raises(ErreurCorruption):
        Base(tmp_path).ouvrir()


def test_schema_modifie_detecte(base):
    base.connexion.execute("DROP INDEX ix_carte_date")
    base.fermer()
    with pytest.raises(ErreurSchema, match="ix_carte_date"):
        base.ouvrir()
    assert not base.ouverte


def test_version_future_refusee(base):
    base.connexion.execute("PRAGMA user_version = 99")
    base.fermer()
    with pytest.raises(ErreurVersionFuture):
        base.ouvrir()


def test_dossier_inaccessible(tmp_path):
    (tmp_path / "fichier").write_text("x")
    with pytest.raises(ErreurBase, match="dossier"):
        Base(tmp_path / "fichier").ouvrir()


def test_migration_conserve_les_donnees_et_sauvegarde(base, tmp_path):
    base.connexion.execute(CARTE, (7, "Asthme", "u", 2, 1, "x"))
    base.fermer()
    b2 = Base(base.dossier, migrations_v2(tmp_path, "ALTER TABLE carte ADD COLUMN essai TEXT;")).ouvrir()
    assert b2.version == 8
    assert b2.connexion.execute("SELECT titre, essai FROM carte").fetchone()[:] == ("Asthme", None)
    b2.fermer()
    copies = list(sauvegarde.dossier_sauvegardes(base.dossier).glob("avant-migration-v7-*.db"))
    assert len(copies) == 1


def test_migration_en_echec_ne_change_rien(base, tmp_path):
    base.fermer()
    dossier = migrations_v2(tmp_path, "CREATE TABLE a(x);\nINSERT INTO inconnue VALUES(1);")
    with pytest.raises(ErreurMigration):
        Base(base.dossier, dossier).ouvrir()
    base.ouvrir()  # toujours lisible par la version 6, schéma intact
    assert base.version == 7


def test_script_incomplet_refuse():
    with pytest.raises(ErreurMigration):
        list(decouper("CREATE TABLE a(x);\nCREATE TABLE b("))
    assert len(list(decouper("CREATE TABLE a(x);\n-- fin\n"))) == 1


def test_rotation_des_sauvegardes(base):
    fin = date(2026, 12, 31)
    for i in reversed(range(60)):
        sauvegarde.quotidienne(base.connexion, base.dossier, fin - timedelta(days=i))
    fichiers = sorted(sauvegarde.dossier_sauvegardes(base.dossier).iterdir())
    assert len(fichiers) == 11  # 7 quotidiennes + 4 hebdomadaires
    assert sauvegarde.derniere(base.dossier).name == "collection-2026-12-31.db"


def test_restauration_saute_une_copie_abimee(base):
    base.connexion.execute(CARTE, (7, "Asthme", "u", 2, 1, "x"))
    sauvegarde.quotidienne(base.connexion, base.dossier, date(2026, 12, 1))
    mauvaise = sauvegarde.quotidienne(base.connexion, base.dossier, date(2026, 12, 2))
    mauvaise.write_bytes(b"abime" * 500)
    base.fermer()
    base.chemin.write_bytes(b"abime" * 500)
    assert sauvegarde.restaurer(base.dossier, "collection.db").name == "collection-2026-12-01.db"
    base.ouvrir()
    assert base.connexion.execute("SELECT titre FROM carte").fetchone()[0] == "Asthme"
    assert len(list(base.dossier.glob("collection-endommagee-*.db"))) == 1


def test_restauration_sans_copie(tmp_path):
    with pytest.raises(ErreurBase):
        sauvegarde.restaurer(tmp_path, "collection.db")


def test_passage_de_la_version_0_1_0(tmp_path):
    """La base créée par la première version livrée garde ses réglages."""
    dossier = tmp_path / "m"
    dossier.mkdir()
    (dossier / "001_initial.sql").write_bytes((DOSSIER_MIGRATIONS / "001_initial.sql").read_bytes())
    ancienne = Base(tmp_path / "d", dossier).ouvrir()
    ancienne.connexion.execute("INSERT INTO parametre VALUES('reponses_par_booster','120','x')")
    ancienne.fermer()
    nouvelle = Base(tmp_path / "d").ouvrir()
    assert nouvelle.version == 7
    assert nouvelle.connexion.execute("SELECT valeur_json FROM parametre").fetchone()[0] == "120"
    nouvelle.fermer()
