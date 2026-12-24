"""Le catalogue livré avec l'extension : son contenu, et quand il s'installe."""

from __future__ import annotations

import lzma
import sqlite3
import sys
from datetime import date
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE / "outils"))

from mediwiki.catalogue import classement, consultations, regles
from mediwiki.donnees.base import CATALOGUE_INITIAL, BaseCatalogue
from mediwiki.donnees.depot_catalogue import DepotCatalogue
from preparer_catalogue import preparer


@pytest.fixture
def pose(tmp_path):
    base = BaseCatalogue(tmp_path / "m", CATALOGUE_INITIAL, lambda: 7).ouvrir()
    yield base, DepotCatalogue(base)
    base.fermer()


def test_contenu(pose):
    base, depot = pose
    lire = lambda sql: base.connexion.execute(sql).fetchone()[0]  # noqa: E731
    assert base.amorcee and base.echec_amorcage is None
    s = depot.statistiques()
    assert s["valides"] == 16_477 and s["a_traiter"] == s["categories_restantes"] == 0 and s["terminee_le"]
    # Rien de personnel, rien d'écarté.
    for table in ("extrait", "renommage", "categorie_absente"):
        assert lire(f"SELECT count(*) FROM {table}") == 0
    assert lire("SELECT count(*) FROM article WHERE statut <> 'valide'") == 0
    assert lire("SELECT count(*) FROM image WHERE fichier_local IS NOT NULL OR etat = 'attente'") == 0
    assert lire("SELECT count(*) FROM article a WHERE NOT EXISTS(SELECT 1 FROM article_specialite s WHERE s.page_id = a.page_id)") == 0
    assert depot.meta("specialites") == regles.VERSION_SPECIALITES
    # Tous les titres anglais demandés, aucune introduction.
    assert depot.nombre_traductions() == (16_477, 16_477) and len(depot.titres_anglais()) == 16_445
    assert lire("SELECT count(*) FROM traduction WHERE extrait IS NOT NULL") == 0
    assert depot.titres_anglais()[263][0] == "Asthma"
    # Les raretés se recalculent à l'identique à partir des consultations.
    dernier = depot.classement()
    niveaux, _ = classement.classer(depot.vues_par_mois(dernier["fin"]))
    assert dernier["complet"] and {i: n for i, n, _ in depot.candidats()} == niveaux and len(niveaux) == 16_172


def test_rien_a_telecharger_avant_trois_mois(pose):
    _, depot = pose
    assert not consultations.travail_restant(depot, date(2026, 12, 25))
    assert not consultations.travail_restant(depot, date(2027, 2, 20))
    assert consultations.travail_restant(depot, date(2027, 3, 10))


def test_numero_de_classement_et_identifiants(pose, tmp_path):
    base, depot = pose
    assert depot.classement()["version"] == 8  # la collection en connaissait 7
    assert base.connexion.execute("SELECT DISTINCT version FROM rarete").fetchall()[0][0] == 8
    autre = BaseCatalogue(tmp_path / "autre", CATALOGUE_INITIAL).ouvrir()
    assert DepotCatalogue(autre).classement()["version"] == 1
    assert DepotCatalogue(autre).meta("appareil_id") != depot.meta("appareil_id")
    autre.fermer()


def test_ne_remplace_jamais_un_catalogue_commence(tmp_path):
    ancien = BaseCatalogue(tmp_path).ouvrir()
    DepotCatalogue(ancien).noter(depart_le="2026-12-24")
    ancien.fermer()
    avant = (tmp_path / "catalogue.db").read_bytes()
    base = BaseCatalogue(tmp_path, CATALOGUE_INITIAL).ouvrir()
    assert not base.amorcee and DepotCatalogue(base).statistiques()["valides"] == 0
    base.fermer()
    assert (tmp_path / "catalogue.db").read_bytes() == avant


def test_remplace_un_catalogue_vide_ou_endommage(tmp_path):
    BaseCatalogue(tmp_path).ouvrir().fermer()  # installé en 1.2.0, jamais lancé
    base = BaseCatalogue(tmp_path, CATALOGUE_INITIAL).ouvrir()
    assert base.amorcee and not base.reconstruite
    base.fermer()
    (tmp_path / "catalogue.db").write_bytes(b"abime" * 5000)
    base = BaseCatalogue(tmp_path, CATALOGUE_INITIAL).ouvrir()
    assert base.amorcee and base.reconstruite and DepotCatalogue(base).statistiques()["valides"] == 16_477
    assert len(list(tmp_path.glob("catalogue-endommage-*.db"))) == 1
    base.fermer()


@pytest.mark.parametrize("contenu", [b"", b"pas du xz", lzma.compress(b"pas une base"), None])
def test_fichier_fourni_inutilisable(tmp_path, contenu):
    fichier = tmp_path / "x.xz"
    fichier.write_bytes(CATALOGUE_INITIAL.read_bytes()[:500_000] if contenu is None else contenu)
    base = BaseCatalogue(tmp_path / "m", fichier).ouvrir()  # l'exploration reste possible
    assert base.echec_amorcage and not base.amorcee and DepotCatalogue(base).statistiques()["valides"] == 0
    base.fermer()
    assert not (tmp_path / "m" / "catalogue.provisoire").exists()


def test_preparer_refuse_un_catalogue_incomplet(tmp_path):
    BaseCatalogue(tmp_path).ouvrir().fermer()
    with pytest.raises(SystemExit, match="incomplet"):
        preparer(tmp_path / "catalogue.db", tmp_path / "x.xz")


def test_preparer_retire_le_personnel(pose, tmp_path):
    base, depot = pose
    page = depot.candidats()[0][0]
    depot.enregistrer_extrait(page, "texte lu", 1)
    base.connexion.execute("DELETE FROM traduction")
    depot.enregistrer_traductions({page: ("Title", "d", "Title"), 1: ("Gone", None, "Gone")})
    depot.enregistrer_extrait_anglais(page, "read text")
    depot.tout_reverifier()  # comme « Rechercher les nouveautés »
    depot.noter(campagne="2025-12/2026-11")
    base.connexion.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    resume = preparer(base.chemin, tmp_path / "y.xz")
    assert resume["cartes"] == 16_172 and resume["titres_anglais"] == 1  # gardé, sans le texte lu
    neuf = BaseCatalogue(tmp_path / "n", tmp_path / "y.xz").ouvrir()
    assert DepotCatalogue(neuf).statistiques()["a_traiter"] == 0
    with pytest.raises(sqlite3.IntegrityError):  # les contraintes sont bien là
        neuf.connexion.execute("INSERT INTO rarete VALUES(1, 1, 9)")
    assert neuf.connexion.execute("SELECT count(*) FROM extrait").fetchone()[0] == 0
    assert DepotCatalogue(neuf).traduction(page)["extrait"] is None
    neuf.fermer()
