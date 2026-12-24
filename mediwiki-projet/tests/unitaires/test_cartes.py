"""Consultations, raretés, tirages et cartes (phase 5)."""

from __future__ import annotations

import collections
import logging
import random
import sqlite3
import threading
from datetime import date

import pytest
from test_catalogue import attendre, base, client, explorer, monde  # noqa: F401

from mediwiki.catalogue import consultation, consultations
from mediwiki.catalogue.classement import PARTS, classer
from mediwiki.catalogue.consultations import Mesureur, morceaux, periode, travail_restant
from mediwiki.catalogue.exploration import Exploration
from mediwiki.donnees.base import DOSSIER_MIGRATIONS, Base, BaseCatalogue
from mediwiki.donnees.depot_cartes import DepotCartes
from mediwiki.donnees.depot_catalogue import DepotCatalogue
from mediwiki.donnees.depot_etiquettes import DepotEtiquettes
from mediwiki.donnees.depots import DepotParametres
from mediwiki.donnees.erreurs import ErreurBase
from mediwiki.metier import cartes as modele
from mediwiki.metier.parametres import Parametres
from mediwiki.metier.tirage import Boosters, ErreurBooster, choisir

JOUR = date(2026, 12, 24)
PERIODE = ("2025-12", "2026-11")
CHANCES = [(1, 6000), (2, 2200), (3, 1000), (4, 500), (5, 250), (6, 50)]


class MesureurDate(Mesureur):
    jour = JOUR

    def aujourd_hui(self):
        return self.jour


def mesurer(b, jour=JOUR):
    m = MesureurDate(DepotCatalogue(b), client(), threading.Event())
    m.jour = jour
    while m.pas():
        pass
    return DepotCatalogue(b)


@pytest.fixture
def classe(monde, base):  # noqa: F811
    """Catalogue exploré, mesuré et classé : 100 maladies simulées et les vrais articles."""
    monde.peupler(100)
    for titre, vues in (("Asthme", 1394), ("Rougeole", 4863), ("Neurologie", 900), ("Cardiologie", 756)):
        monde.consulter(titre, vues)
    monde.consulter("Endonèvre", 20, "2026-09")
    explorer(base)
    return mesurer(base)


@pytest.fixture
def collection(tmp_path):
    b = Base(tmp_path / "collection").ouvrir()
    yield b
    b.fermer()


def debloquer(b, nombre):
    with b.transaction() as c:
        depart = c.execute("SELECT count(*) FROM deblocage").fetchone()[0]
        c.executemany("INSERT INTO deblocage VALUES(?, 'manuel', 0, 'x')", [(depart + i,) for i in range(1, nombre + 1)])


def tirages(b, depot, graine=1):
    cartes = DepotCartes(b)
    return Boosters(cartes, depot, cartes.carte, random.Random(graine)), cartes


# Classement
# ----------------------------------------------------------------------


def test_les_six_niveaux():
    niveaux, seuils = classer({i: float(i) for i in range(1000)})
    comptes = collections.Counter(niveaux.values())
    assert [comptes[n] for n in range(1, 7)] == [400, 250, 150, 100, 80, 20]
    assert [s["nombre"] for s in seuils] == [400, 250, 150, 100, 80, 20]
    assert [s["minimum"] for s in seuils] == [0, 400, 650, 800, 900, 980]
    # Les plus consultés sont les plus rares, sans exception.
    assert all(niveaux[i] <= niveaux[i + 1] for i in range(999))
    assert sum(p for _, p in PARTS) == 10_000


def test_egalites():
    assert set(classer({i: 5.0 for i in range(200)})[0].values()) == {1}
    vues = {i: float(i // 7) for i in range(700)}
    niveaux, _ = classer(vues)
    par_valeur = collections.defaultdict(set)
    for i, n in niveaux.items():
        par_valeur[vues[i]].add(n)
    assert all(len(n) == 1 for n in par_valeur.values())
    assert set(niveaux.values()) == {1, 2, 3, 4, 5, 6}


@pytest.mark.parametrize("n", [50, 51, 99, 137, 5000])
def test_parts_respectees_a_une_carte_pres(n):
    comptes = collections.Counter(classer({i: float(i) for i in range(n)})[0].values())
    for niveau, part in PARTS:
        assert abs(comptes[niveau] - n * part / 10_000) <= 1
    assert comptes[6] >= 1


# Période, renommages, données manquantes
# ----------------------------------------------------------------------


def test_periode_glissante():
    assert periode(date(2026, 12, 24)) == ("2025-12", "2026-11")
    assert periode(date(2027, 1, 2)) == ("2025-12", "2026-11")  # décembre pas encore publié
    assert periode(date(2027, 1, 10)) == ("2026-01", "2026-12")


def r(m):
    return consultations._rang(m)


def test_renommages_decoupes_par_mois():
    un = morceaux("Nouveau", [("2026-06-15T00:00:00Z", "Ancien", "Nouveau")], *PERIODE)
    assert un == {"Ancien": set(range(r("2025-12"), r("2026-06") + 1)), "Nouveau": set(range(r("2026-06"), r("2026-11") + 1))}
    # Aller-retour : le même titre n'est pas additionné deux fois.
    deux = morceaux("A", [("2026-02-01T00:00:00Z", "A", "B"), ("2026-03-01T00:00:00Z", "B", "A")], *PERIODE)
    assert set(deux) == {"A", "B"} and deux["B"] == {r("2026-02"), r("2026-03")}
    assert deux["A"] == set(range(r("2025-12"), r("2026-11") + 1))
    assert set(morceaux("X", [("2024-01-01T00:00:00Z", "Vieux", "X")], *PERIODE)) == {"X"}


# Relevés le 24/12/2026 sur l'API Wikimedia Pageviews, de décembre 2025 à novembre 2026.
REELS = {
    "Rougeole": [5396, 5682, 6837, 4316, 4766, 4857, 2744, 4248, 4954, 3105, 3147, 8307],
    "Asthme": [1970, 1971, 1244, 1545, 1669, 1724, 1211, 1077, 1040, 1056, 1096, 1127],
    "Cardiologie": [917, 816, 714, 868, 916, 945, 726, 727, 668, 726, 495, 559],
    "Endonèvre": [36, 53, 33, 46, 35, 26, 15, 11, 20, 63, 30, 41],
}
MOIS = [consultations._mois(r("2025-12") + i) for i in range(12)]


def test_statistiques_reelles(monde, base):  # noqa: F811
    monde.peupler(60)
    for titre, vues in REELS.items():
        monde.vues[titre] = dict(zip(MOIS, vues))
    monde.vues["Neurologie"] = {"2026-09": 19, "2026-10": 14, "2026-11": 12}  # forme de « Neuropelvéologie »
    explorer(base)
    depot = mesurer(base)
    totaux = {i: depot.fiche(i)["consultation"] for i in (98465, 263, 106373, 13712392, 136577)}
    assert [totaux[i]["total"] for i in (98465, 263, 106373, 13712392)] == [58359, 16730, 9077, 409]
    assert all(totaux[i]["mois"] == 12 and totaux[i]["etat"] == "ok" for i in (98465, 263, 106373, 13712392))
    assert (totaux[98465]["debut"], totaux[98465]["fin"]) == PERIODE
    niveaux = depot.niveaux([98465, 263, 106373, 13712392])
    assert niveaux[98465][0] == 6 and niveaux[98465][0] > niveaux[106373][0] > niveaux[13712392][0] == 1
    # Trop peu de données : mesuré, mais pas classé.
    assert totaux[136577]["etat"] == "peu" and totaux[136577]["mois"] == 3
    assert depot.fiche(136577)["rarete"] is None


def test_sans_donnees_indisponibles_et_recents(classe, base):  # noqa: F811
    etat = consultations.etat(classe)
    # Les six « Trouble du sommeil », le connexe, « Logo simulé » n'ont aucune statistique.
    assert etat["sans_donnees"] == 8 and etat["trop_recents"] == 1 and etat["classables"] == 104
    assert classe.fiche(9310000)["consultation"]["etat"] == "aucune"
    assert classe.fiche(9310000)["rarete"] is None and classe.fiche(13712392)["rarete"] is None
    k = classe.classement()
    assert k["population"] == 104 and k["complet"] == 1 and k["version"] == 1
    assert (k["debut"], k["fin"]) == PERIODE
    assert {i for i, _, _ in classe.candidats()}.isdisjoint({9310000, 13712392, 12411868})
    assert not travail_restant(classe, JOUR)


def test_article_en_panne_ne_bloque_pas(monde, base):  # noqa: F811
    monde.peupler(60)
    monde.pannes_vues = {"Maladie simulée 0007"}
    explorer(base)
    depot = mesurer(base)
    assert depot.fiche(9500007)["consultation"]["etat"] == "indisponible"
    assert depot.classement()["population"] == 59


def test_renommage_reel_additionne(monde, base):  # noqa: F811
    monde.peupler(60)
    # « Rougeole » s'appelait autrement jusqu'en juin ; l'ancien nom a ensuite été
    # repris par un autre sujet, très consulté.
    monde.consulter("Rougeole", 100, "2026-06")
    monde.consulter("Rougeole (maladie)", 100, "2025-01", "2026-05")
    monde.consulter("Rougeole (maladie)", 9999, "2026-07")
    for i, (page, ancien, nouveau, jour) in enumerate([
        (98465, "Rougeole (maladie)", "Rougeole", "2026-06-01"), (1, "x", "y", "2026-07-01"),
        (2, "x", "y", "2026-08-01"), (263, "Autre", "Asthme", "2020-01-01"),
    ]):
        monde.renommages.append({"logid": i, "title": ancien, "logpage": page, "pageid": 7,
                                 "params": {"target_ns": 0, "target_title": nouveau}, "timestamp": jour + "T00:00:00Z"})
    explorer(base)
    c = mesurer(base).fiche(98465)["consultation"]
    assert c["total"] == 1200 and c["mois"] == 12
    assert sum(r.get("list") == "logevents" for r in monde.journal) == 2  # pagination suivie


def test_classement_provisoire_puis_complet(monde, base, monkeypatch):  # noqa: F811
    monkeypatch.setattr(consultations, "PREMIER_CLASSEMENT", 30)
    monde.peupler(120)
    e = explorer(base)
    m = MesureurDate(e, client(), threading.Event())
    versions = []
    while m.pas():
        k = e.classement()
        if k and k["version"] not in [v["version"] for v in versions]:
            versions.append(k)
    assert [(v["population"], v["complet"]) for v in versions] == [(30, 0), (60, 0), (120, 0), (120, 1)] or \
        [(v["population"], v["complet"]) for v in versions] == [(30, 0), (60, 0), (120, 1)]
    # L'ordre mélangé rend le premier échantillon représentatif : médiane proche de la vraie.
    assert 300 < versions[0]["seuils"][1]["minimum"] < 700


def test_nouvelle_campagne_apres_trois_mois(classe, base, monde):  # noqa: F811
    avant = len(monde.journal)
    mesurer(base, date(2027, 2, 10))
    assert len(monde.journal) == avant and classe.classement()["version"] == 1
    assert travail_restant(classe, date(2027, 3, 10))
    monde.consulter("Maladie simulée 0001", 90_000, "2026-12")
    mesurer(base, date(2027, 3, 10))
    k = classe.classement()
    assert (k["version"], k["debut"], k["fin"], k["complet"]) == (2, "2026-03", "2027-02", 1)
    assert classe.niveaux([9500001])[9500001][0] == 6


def test_reprise_apres_interruption(monde, tmp_path):  # noqa: F811
    monde.peupler(60)
    b = BaseCatalogue(tmp_path / "c").ouvrir()
    explorer(b)
    b.fermer()
    monde.journal.clear()
    while True:  # la base est rouverte à chaque étape
        b.ouvrir()
        m = MesureurDate(DepotCatalogue(b), client(), threading.Event())
        if not m.pas():
            break
        b.fermer()
    demandes = [x["chemin"] for x in monde.journal if x["chemin"].startswith("/vues/")]
    assert len(demandes) == len(set(demandes)) and DepotCatalogue(b).classement()["complet"]
    b.fermer()


def test_arriere_plan_explore_et_mesure(monde, base, monkeypatch):  # noqa: F811
    monkeypatch.setattr(Mesureur, "aujourd_hui", lambda _s: JOUR)
    monde.peupler(80)
    x = Exploration(base.dossier, client(), {}, logging.getLogger("t"), attentes=(0.05,))
    x.demarrer()
    attendre(lambda: not x.active, 40)
    assert x.etat()["probleme"] is None
    depot = DepotCatalogue(base)
    assert depot.meta("terminee_le") and depot.classement()["complet"] and not travail_restant(depot, JOUR)
    assert monde.maximum == 1


# Probabilités et tirages
# ----------------------------------------------------------------------


def ecart_admis(n, p):
    """Cinq écarts-types : un tirage correct ne sort presque jamais de là."""
    return 5 * (n * p * (1 - p)) ** 0.5 + 1


def test_frequences_sur_un_grand_nombre():
    hasard, comptes, n = random.Random(2026), collections.Counter(), 200_000
    candidats = {niveau: list(range(niveau * 1000, niveau * 1000 + 100)) for niveau in range(1, 7)}
    for _ in range(n // 5):
        comptes.update(niveau for _, niveau in choisir(candidats, CHANCES, hasard))
    for niveau, p in CHANCES:
        assert abs(comptes[niveau] - n * p / 10_000) < ecart_admis(n, p / 10_000), niveau


@pytest.mark.parametrize("epuises", [{1}, {6}, {1, 2, 3}, {2, 4, 6}])
def test_frequences_avec_niveaux_epuises(epuises):
    hasard, comptes, n = random.Random(7), collections.Counter(), 100_000
    candidats = {x: [] if x in epuises else list(range(x * 1000, x * 1000 + 100)) for x in range(1, 7)}
    for _ in range(n // 5):
        comptes.update(niveau for _, niveau in choisir(candidats, CHANCES, hasard))
    reste = {x: p for x, p in CHANCES if x not in epuises}
    assert set(comptes) <= set(reste)
    for niveau, p in reste.items():
        attendu = p / sum(reste.values())
        assert abs(comptes[niveau] - n * attendu) < ecart_admis(n, attendu), niveau


def test_epuisement_au_milieu_d_un_booster():
    choisies = choisir({6: [1, 2], 1: [3, 4, 5]}, [(1, 1), (6, 9999)], random.Random(1))
    assert {i for i, _ in choisies} == {1, 2, 3, 4, 5}


def test_chaque_article_d_un_niveau_a_la_meme_chance():
    hasard, comptes = random.Random(3), collections.Counter()
    for _ in range(20_000):
        comptes.update(i for i, _ in choisir({1: list(range(20))}, CHANCES, hasard))
    assert all(abs(comptes[i] - 5000) < ecart_admis(20_000, 0.25) for i in range(20))


def test_niveau_regle_a_zero():
    chances = [(1, 10_000), (2, 0), (3, 0), (4, 0), (5, 0), (6, 0)]
    pleins = {1: list(range(50)), 6: list(range(100, 150))}
    hasard = random.Random(1)
    assert all(n == 1 for _ in range(500) for _, n in choisir(pleins, chances, hasard))
    assert len(choisir({6: [1, 2, 3, 4, 5]}, chances, hasard)) == 5  # plutôt que bloquer


def test_moins_de_cinq_cartes():
    with pytest.raises(ErreurBooster):
        choisir({1: [1, 2], 6: [3, 4]}, CHANCES, random.Random(1))


def test_probabilites_fixes(collection):
    cartes, c = DepotCartes(collection), collection.connexion
    assert cartes.chances() == CHANCES
    for sql in (
        "INSERT INTO profil_drop(nom, cree_le) VALUES('x', 'x')", "UPDATE profil_drop SET actif = 0",
        "UPDATE probabilite_drop SET dix_milliemes = 0 WHERE niveau = 1",
    ):
        with pytest.raises(sqlite3.IntegrityError, match="fixes"):
            c.execute(sql)
    assert cartes.chances() == CHANCES


# Vraies cartes
# ----------------------------------------------------------------------


def test_tout_le_catalogue_sans_doublon(classe, collection):
    """104 articles : 20 boosters complets, puis 4 cartes qui attendent."""
    debloquer(collection, 30)
    t, cartes = tirages(collection, classe)
    obtenues = []
    for _ in range(20):
        booster = t.ouvrir()
        assert [c["position"] for c in booster["cartes"]] == [1, 2, 3, 4, 5]
        assert all("carte" not in c for c in booster["cartes"])  # secret avant la révélation
        obtenues += [c["carte"]["page_id"] for c in t.reveler(booster["numero"])["cartes"]]
    assert len(obtenues) == len(set(obtenues)) == 100
    with pytest.raises(ErreurBooster, match="4 cartes inédites"):
        t.ouvrir()
    assert t.etat()["ouverts"] == 20 and t.etat()["disponibles"] == 10  # aucun booster perdu
    assert cartes.nombre_visibles() == 100
    fiche = cartes.carte(obtenues[0])
    assert fiche["classement"] == 1 and fiche["vues_12m"] > 0 and (fiche["debut"], fiche["fin"]) == PERIODE


def test_sans_classement_pas_de_booster(monde, base, collection):  # noqa: F811
    debloquer(collection, 1)
    t, _ = tirages(collection, DepotCatalogue(base))
    with pytest.raises(ErreurBooster, match="premier classement"):
        t.ouvrir()
    assert t.etat()["disponibles"] == 1


def test_ouverture_interrompue_n_ecrit_rien(classe, collection, monkeypatch):
    debloquer(collection, 1)
    t, cartes = tirages(collection, classe)
    monkeypatch.setattr(DepotCartes, "_ecrire_image", lambda *_: 1 / 0)
    avant = list(collection.connexion.iterdump())
    for graine in range(5):
        t._hasard = random.Random(graine)
        try:
            t.ouvrir()
        except ZeroDivisionError:
            break
    else:
        pytest.fail("aucune image dans cinq tirages")
    assert list(collection.connexion.iterdump()) == avant


def test_revelation_carte_par_carte(classe, collection):
    debloquer(collection, 1)
    t, cartes = tirages(collection, classe)
    n = t.ouvrir()["numero"]
    assert cartes.nombre_visibles() == 0 and t.etat()["a_reprendre"] == n
    d = t.reveler(n, 3)
    assert ["carte" in c for c in d["cartes"]] == [False, False, True, False, False]
    t.reveler(n, 3)
    assert cartes.nombre_visibles() == 1 and d["terminee_le"] is None
    assert t.reveler(n)["terminee_le"] and t.etat()["a_reprendre"] is None
    with pytest.raises(ErreurBooster):
        t.reveler(n, 6)


def test_rarete_conservee_puis_actualisee_sur_demande(classe, collection, monde, base):  # noqa: F811
    debloquer(collection, 20)
    t, cartes = tirages(collection, classe)
    for _ in range(20):
        t.reveler(t.ouvrir()["numero"])
    avant = cartes.raretes()
    # Consultations inversées : les moins lus deviennent les plus lus.
    for i in range(100):
        monde.consulter(f"Maladie simulée {i + 1:04d}", 10 * (100 - i), "2026-03")
    mesurer(base, date(2027, 3, 10))
    assert classe.classement()["version"] == 2
    assert cartes.raretes() == avant  # un nouveau classement ne touche pas la collection
    nouvelles = {i: v for i, v in classe.niveaux(avant).items()}
    changees = [i for i in avant if nouvelles[i][0] != avant[i]]
    assert len(changees) > 50
    with pytest.raises(sqlite3.IntegrityError, match="sur demande"):
        collection.connexion.execute("UPDATE carte SET niveau = 7 - niveau")
    cartes.actualiser_raretes(classe.classement(), nouvelles)
    assert cartes.raretes() == {i: v[0] for i, v in nouvelles.items()}
    assert cartes.carte(changees[0])["classement"] == 2
    journal = collection.connexion.execute("SELECT count(*) FROM changement_rarete").fetchone()[0]
    assert journal == len(changees)


def test_version_du_classement_apres_reconstruction(monde, tmp_path):  # noqa: F811
    monde.peupler(60)
    b = BaseCatalogue(tmp_path / "neuf").ouvrir()
    DepotCatalogue(b).noter(version_min="7")  # la collection connaît déjà le classement 7
    explorer(b)
    assert mesurer(b).classement()["version"] == 8
    b.fermer()


def test_passage_de_la_1_0_0(tmp_path):
    """Probabilités personnalisées et seuil trop bas : retour aux règles, sans rien perdre."""
    anciennes = tmp_path / "m"
    anciennes.mkdir()
    for f in DOSSIER_MIGRATIONS.glob("00[1-6]*.sql"):
        (anciennes / f.name).write_bytes(f.read_bytes())
    b = Base(tmp_path / "d", anciennes).ouvrir()
    c = b.connexion
    c.execute("INSERT INTO profil_drop(profil_id, nom, cree_le) VALUES(2, 'Personnalisé', 'x')")
    c.executemany("INSERT INTO probabilite_drop VALUES(2, ?, ?)", [(n, 10_000 * (n == 6)) for n in range(1, 7)])
    c.execute("UPDATE profil_drop SET actif = 0")
    c.execute("UPDATE profil_drop SET actif = 1 WHERE profil_id = 2")
    c.execute("INSERT INTO parametre VALUES('reponses_par_booster', '12', 'x')")
    b.fermer()
    b = Base(tmp_path / "d").ouvrir()
    assert DepotCartes(b).chances() == CHANCES
    assert b.connexion.execute("SELECT count(*) FROM profil_drop").fetchone()[0] == 2
    assert Parametres(DepotParametres(b)).tous()["reponses_par_booster"] == 30
    b.fermer()


def test_etiquettes(classe, collection):
    debloquer(collection, 1)
    t, _ = tirages(collection, classe)
    un, deux, trois = [c["carte"]["page_id"] for c in t.reveler(t.ouvrir()["numero"])["cartes"]][:3]
    e = DepotEtiquettes(collection)
    e.poser(un, "  Examen   de juin ")
    e.poser(deux, "EXAMEN DE JUIN")  # la même
    e.poser(un, "Examen de juin")
    e.poser(un, "Œdème")
    assert [(x["nom"], x["nombre"]) for x in e.toutes()] == [("Examen de juin", 2), ("Œdème", 1)]
    assert [x["nom"] for x in e.de(un)] == ["Examen de juin", "Œdème"] and e.de(trois) == []
    examen, oedeme = (x["id"] for x in e.toutes())
    assert e.cartes(examen) == {un, deux} and e.contenant("oedeme") == {un} and e.contenant("%") == set()
    for mauvais in ("", "   ", None, 3, "x" * 41, "a\x00b"):
        with pytest.raises(ErreurBase):
            e.poser(un, mauvais)
    with pytest.raises(ErreurBase, match="existe déjà"):
        e.renommer(oedeme, "examen de juin")
    e.renommer(examen, "Examen de Juin")  # seule la casse change
    e.renommer(oedeme, "'; DROP TABLE carte; --")
    assert {x["nom"] for x in e.de(un)} == {"Examen de Juin", "'; DROP TABLE carte; --"}
    e.retirer(un, oedeme)
    assert [x["nom"] for x in e.toutes()] == ["Examen de Juin"]  # plus portée : elle disparaît
    with pytest.raises(sqlite3.IntegrityError):
        e.poser(999_999_999, "Fantôme")
    assert len(e.toutes()) == 1  # rien d'écrit à moitié
    # Plusieurs cartes à la fois : toutes, ou aucune.
    e.poser_sur([un, deux, trois], "Lot")
    lot = next(x["id"] for x in e.toutes() if x["nom"] == "Lot")
    assert e.cartes(lot) == {un, deux, trois}
    assert [(x["nom"], x["nombre"]) for x in e.portees([deux, trois])] == [("Examen de Juin", 1), ("Lot", 2)]
    with pytest.raises(sqlite3.IntegrityError):
        e.poser_sur([un, 999_999_999], "Raté")
    assert "Raté" not in {x["nom"] for x in e.toutes()}
    e.retirer_de([un, deux], lot)
    assert e.cartes(lot) == {trois}
    e.retirer_de([trois], lot)
    e.supprimer(examen)
    assert e.toutes() == [] and collection.connexion.execute("SELECT count(*) FROM carte").fetchone()[0] == 5


def test_boosters_de_test_rendus(tmp_path):
    """Passage de la 0.3.0 : les ouvertures avec cartes de test sont annulées."""
    from mediwiki.donnees.base import DOSSIER_MIGRATIONS

    anciennes = tmp_path / "m"
    anciennes.mkdir()
    for f in sorted(DOSSIER_MIGRATIONS.glob("*.sql"))[:3]:
        (anciennes / f.name).write_bytes(f.read_bytes())
    b = Base(tmp_path / "d", anciennes).ouvrir()
    debloquer(b, 3)
    b.connexion.execute("INSERT INTO ouverture_test VALUES(1, 'x', NULL)")
    b.connexion.execute("INSERT INTO carte_test VALUES(1, 1, 'Carte de test 1-1', 6, NULL)")
    b.fermer()
    b = Base(tmp_path / "d").ouvrir()
    assert DepotCartes(b).compter() == (3, 0) and DepotCartes(b).prochain() == 1
    b.fermer()


# Images et modèle
# ----------------------------------------------------------------------


def test_une_image_partagee_n_est_telechargee_qu_une_fois(classe, monde, tmp_path):  # noqa: F811
    # Les maladies 2 et 42 utilisent toutes deux « Photo_1.jpg ».
    fiches = [classe.fiche(9500002), classe.fiche(9500042)]
    assert fiches[0]["image"]["fichier"] == fiches[1]["image"]["fichier"]
    monde.journal.clear()
    monde.delai = 0.1
    c = client()
    fils = [
        threading.Thread(target=consultation.telecharger, args=(c, f, {"extrait": False, "image": True}, tmp_path))
        for f in fiches * 3
    ]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    assert sum(x["chemin"].startswith("/image") for x in monde.journal) == 1
    assert consultation.locale(fiches[1]["image"], tmp_path)
    assert consultation.manque(fiches[1], tmp_path, complet=False) == {"extrait": False, "image": False}


def test_resume():
    assert modele.resumer("maladie infectieuse virale", "x") == "Maladie infectieuse virale"
    texte = "L'endonèvre est décrit par M. Key en 1876, autour des fibres nerveuses. Il est fin."
    assert modele.resumer(None, texte) == "L'endonèvre est décrit par M. Key en 1876, autour des fibres nerveuses."
    long = modele.resumer(None, "mot " * 200)
    assert len(long) <= modele.RESUME_MAX and long.endswith("mot…")
    assert modele.resumer(None, None) == ""


def test_schemas_et_photos():
    assert modele.est_schema("Coeur.svg") and modele.est_schema("Schema.PNG")
    assert not modele.est_schema("RougeoleDP.jpg") and not modele.est_schema("a.JPEG")


def test_passage_du_catalogue_0_3_0(tmp_path):
    """Le catalogue déjà exploré est gardé ; seules les adresses d'images sont relues."""
    from mediwiki.donnees.base import CATALOGUE, CATALOGUE_ID, MIGRATIONS_CATALOGUE

    ancien = tmp_path / "m"
    ancien.mkdir()
    (ancien / "001_catalogue.sql").write_bytes((MIGRATIONS_CATALOGUE / "001_catalogue.sql").read_bytes())
    b = Base(tmp_path / "d", ancien, CATALOGUE, CATALOGUE_ID).ouvrir()
    b.connexion.execute("INSERT INTO article(page_id, titre, titre_cle, statut, a_traiter, decouvert_le) VALUES(1, 'T', 't', 'valide', 0, 'x')")
    b.connexion.execute("INSERT INTO image(page_id, fichier, etat, depot, url, auteur, licence, source_url) VALUES(1, 'a.jpg', 'admise', 'commons', 'u', 'x', 'CC0', 's')")
    b.connexion.execute("INSERT INTO meta VALUES('souhaitee', '1'), ('depart_le', 'x'), ('terminee_le', 'x')")
    b.fermer()
    neuf = BaseCatalogue(tmp_path / "d").ouvrir()
    depot = DepotCatalogue(neuf)
    assert depot.fiche(1)["statut"] == "valide" and depot.fiche(1)["image"]["etat"] == "attente"
    assert depot.meta("terminee_le") and travail_restant(depot, JOUR)  # les mesures partiront seules
    neuf.fermer()
