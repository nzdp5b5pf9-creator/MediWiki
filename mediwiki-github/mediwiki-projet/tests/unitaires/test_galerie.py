"""Galerie, domaines et récompenses (phase 6)."""

from __future__ import annotations

import sqlite3
import time

import pytest
from test_cartes import classe, collection  # noqa: F401
from test_catalogue import base, client, explorer, monde  # noqa: F401

from mediwiki.catalogue import regles, specialites
from mediwiki.donnees.depot_cartes import DepotCartes
from mediwiki.metier import recompenses
from mediwiki.metier.galerie import Entree, Galerie

NIVEAUX = {1: "Commun", 2: "Peu commun", 3: "Rare", 4: "Épique", 5: "Légendaire", 6: "Mythique"}


def entree(i, obtenue=None, niveau=1, specialites=("neurologie",), ensembles=(), vues=None, titre=None):
    titre = titre or f"Carte {i:03d}"
    return Entree(i, titre, titre.casefold(), niveau, vues if vues is not None else float(i), specialites, ensembles, obtenue)


def lister(galerie):
    return {r.code: r for r in recompenses.lister(galerie, {"neurologie": "Neurologie", "neuroanatomie": "Neuroanatomie"}, NIVEAUX)}


def test_carte_de_plusieurs_domaines_comptee_une_fois_en_tout():
    g = Galerie([entree(1, 5.0, specialites=("neurologie", "neuroanatomie")), entree(2, specialites=("neurologie",))], True)
    assert g.total.page()["disponibles"] == 2 and g.total.page()["obtenues"] == 1
    assert g.specialites["neurologie"].page()["disponibles"] == 2
    assert g.specialites["neuroanatomie"].page() == {
        "disponibles": 1, "obtenues": 1,
        "niveaux": [{"niveau": n, "disponibles": int(n == 1), "obtenues": int(n == 1)} for n in range(1, 7)]}


def test_filtres_et_tris():
    g = Galerie([
        entree(1, 100.0, 6, vues=50, titre="Zona"), entree(2, 300.0, 1, vues=900, titre="Asthme"),
        entree(3, 200.0, 3, ("cardiologie",), vues=10, titre="Myocarde"), entree(4, None, 5, vues=70, titre="Aorte"),
    ], True)
    t = lambda **k: [e.titre for e in g.chercher(**k)]  # noqa: E731
    assert t() == ["Asthme", "Myocarde", "Zona"]
    assert t(tri="alphabetique") == ["Asthme", "Myocarde", "Zona"]
    assert t(tri="rarete") == ["Zona", "Myocarde", "Asthme"]
    assert t(tri="popularite") == ["Asthme", "Zona", "Myocarde"]
    assert t(possession="manquantes") == ["Aorte"] and len(t(possession="toutes")) == 4
    assert t(specialite="cardiologie") == ["Myocarde"] and t(niveau=6) == ["Zona"]
    assert t(depuis_ms=200) == ["Asthme", "Myocarde"] and t(depuis_ms=200, possession="manquantes") == []
    assert t(texte="card") == ["Myocarde"] and t(texte="absent") == []


def test_grande_collection_reste_instantanee():
    g = Galerie([entree(i, float(i) if i % 3 else None, i % 6 + 1) for i in range(20_000)], True)
    debut = time.perf_counter()
    assert len(g.chercher("carte 1", tri="popularite", possession="toutes")) > 1000
    assert time.perf_counter() - debut < 0.15


def test_paliers_de_domaine():
    cartes = lambda obtenues: Galerie([entree(i, 1.0 if i < obtenues else None) for i in range(11)], True)  # noqa: E731
    assert not lister(cartes(5))["domaine_neurologie_50"].gagnee  # 5 sur 11 : sous la moitié
    assert lister(cartes(6))["domaine_neurologie_50"].gagnee
    assert not lister(cartes(10))["domaine_neurologie_100"].gagnee
    complet = lister(cartes(11))
    assert complet["domaine_neurologie_100"].gagnee and complet["global_100"].titre == "Collection complète"
    assert "domaine_neuroanatomie_50" not in complet  # domaine vide


def test_aucune_completion_sur_un_classement_provisoire():
    r = lister(Galerie([entree(i, 1.0) for i in range(30)], False))
    assert r["cartes_25"].gagnee and not r["domaine_neurologie_100"].gagnee and not r["global_100"].gagnee


def test_ensemble_des_neurotransmetteurs():
    g = Galerie([entree(i, 1.0, ensembles=("neurotransmetteurs",)) for i in range(6)] + [entree(99)], True)
    assert lister(g)["ensemble_neurotransmetteurs"].gagnee
    assert not lister(g)["domaine_neurologie_100"].gagnee


def test_recompense_definitive(collection):  # noqa: F811
    d = DepotCartes(collection)
    d.ajouter_recompenses([("cartes_1", "Première carte", "x", 1, 1)])
    avant = d.recompenses()
    d.ajouter_recompenses([("cartes_1", "Autre", "y", 9, 1)])
    assert d.recompenses() == avant
    for ordre in ("DELETE FROM recompense", "UPDATE recompense SET titre = 'z'"):
        with pytest.raises(sqlite3.IntegrityError):
            collection.connexion.execute(ordre)
    collection.fermer()
    collection.ouvrir()
    assert d.recompenses() == avant


def test_les_domaines_demandes():
    assert len(regles.DOMAINES) == len(set(regles.DOMAINES)) == 24
    assert set(regles.DOMAINES) <= set(regles.LIBELLES)
    assert [regles.LIBELLES[i] for i in regles.DOMAINES] == [
        "Anatomie", "Neuroanatomie", "Neurologie", "Neurosciences", "Physiologie", "Biochimie", "Biologie moléculaire",
        "Génétique", "Embryologie", "Histologie", "Pharmacologie", "Microbiologie", "Bactériologie", "Virologie",
        "Immunologie", "Cardiologie", "Pneumologie", "Gastroentérologie", "Endocrinologie", "Néphrologie", "Hématologie",
        "Oncologie", "Infectiologie", "Ophtalmologie"]


def test_neuroanatomie_comprise_dans_l_anatomie():
    titres = {1: "Catégorie:Anatomie", 2: "Catégorie:Neuroanatomie", 3: "Catégorie:Sillon", 4: "Catégorie:Cardiologie"}
    d = specialites.distances(titres, {1: [2, 4], 2: [3], 4: []})
    assert d[3] == {"anatomie": 1, "neuroanatomie": 1, "neurologie": 1}
    assert "anatomie" in d[4] and d[4]["cardiologie"] == 0
    assert {s for s, _ in specialites.classer([d[3]])} == {"anatomie", "neuroanatomie", "neurologie"}


def test_reclassement_apres_mise_a_jour(monde, base):  # noqa: F811
    depot = explorer(base)
    avant = depot.fiche(263)["specialites"]
    with base.transaction() as c:
        c.execute("UPDATE article_specialite SET specialite_id = 'orl'")
    depot.noter(specialites="1")
    requetes = len(monde.journal)
    explorer(base)
    assert depot.fiche(263)["specialites"] == avant and depot.meta("specialites") == regles.VERSION_SPECIALITES
    assert len(monde.journal) == requetes  # sans rien redemander à Wikipédia


def test_galerie_depuis_un_vrai_catalogue(classe):  # noqa: F811
    lignes = classe.entrees()
    assert len(lignes) == classe.nombre_candidats() == 104
    assert classe.specialites_de_tous()[98465] and classe.membres_de("Catégorie:Asthme") == [263]
