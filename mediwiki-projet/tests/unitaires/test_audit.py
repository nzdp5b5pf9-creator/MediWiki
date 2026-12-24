"""Audit de la phase 7 : pannes, coupures et protection des données."""

from __future__ import annotations

import os
import signal
import sqlite3
import subprocess
import sys
import textwrap
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from test_cartes import classe, collection, debloquer, mesurer, tirages  # noqa: F401
from test_catalogue import base, client, explorer, monde, statuts  # noqa: F401

from mediwiki.donnees import controle, sauvegarde
from mediwiki.donnees.base import MIGRATIONS_CATALOGUE, Base, BaseCatalogue
from mediwiki.donnees.depot_cartes import DepotCartes
from mediwiki.donnees.depot_catalogue import DepotCatalogue
from mediwiki.donnees.erreurs import ErreurCorruption
from mediwiki.metier.tirage import ErreurBooster
from mediwiki.wikimedia import client as reseau
from mediwiki.wikimedia import requetes
from mediwiki.wikimedia.client import ErreurAPI, ErreurReseau

RACINE = Path(__file__).resolve().parents[2]


# Perte de la collection
# ----------------------------------------------------------------------


@pytest.mark.parametrize("vider", [False, True])
def test_collection_disparue_jamais_remplacee_en_silence(tmp_path, vider):
    b = Base(tmp_path / "m").ouvrir()
    debloquer(b, 3)
    sauvegarde.quotidienne(b.connexion, b.dossier)
    b.fermer()
    if vider:
        b.chemin.write_bytes(b"")
    else:
        b.chemin.unlink()
    with pytest.raises(ErreurCorruption, match="disparu") as e:
        Base(tmp_path / "m").ouvrir()
    assert e.value.restaurable
    sauvegarde.restaurer(b.dossier, "collection.db")
    b.ouvrir()
    assert b.connexion.execute("SELECT count(*) FROM deblocage").fetchone()[0] == 3
    b.fermer()


def test_les_copies_du_catalogue_ne_chassent_pas_celles_de_la_collection(tmp_path):
    b = Base(tmp_path).ouvrir()
    precieuse = sauvegarde.avant_migration(b.connexion, tmp_path, 1)
    b.fermer()
    ancien = tmp_path / "m"
    ancien.mkdir()
    (ancien / "001_catalogue.sql").write_bytes((MIGRATIONS_CATALOGUE / "001_catalogue.sql").read_bytes())
    for _ in range(4):
        for f in tmp_path.glob("catalogue.db*"):
            f.unlink()
        k = Base(tmp_path, ancien, "catalogue.db", 0x4D574B43).ouvrir()
        k.fermer()
        BaseCatalogue(tmp_path).ouvrir().fermer()
    assert precieuse.exists()


def test_mort_brutale_pendant_les_ecritures(tmp_path):
    """Le processus est tué (SIGKILL) à des moments quelconques, vingt fois."""
    script = tmp_path / "ecrire.py"
    script.write_text(textwrap.dedent(f"""
        import sys
        sys.path.insert(0, {str(RACINE)!r})
        from pathlib import Path
        from mediwiki.donnees.base import Base
        from mediwiki.donnees.depot_cartes import DepotCartes
        b = Base(Path({str(tmp_path / 'm')!r})).ouvrir()
        d = DepotCartes(b)
        k = dict(version=1, cree_le='x', debut='2025-12', fin='2026-11', population=1, complet=1)
        print('pret', flush=True)
        while True:
            n = b.connexion.execute('SELECT coalesce(max(numero), 0) + 1 FROM deblocage').fetchone()[0]
            with b.transaction() as c:
                c.execute("INSERT INTO deblocage VALUES(?, 'manuel', 0, 'x')", (n,))
            m = d.prochain()
            d.enregistrer_booster(m, k, [dict(page_id=m * 10 + i, wikidata_id=None, titre='T', description=None, extrait=None,
                url='u', revision_id=1, niveau=1, vues=1, mois=12, specialites=['neurologie'], image=None) for i in range(5)])
            d.reveler(m, [1, 2, 3, 4, 5])
    """))
    boosters = 0
    for tour in range(20):
        p = subprocess.Popen([sys.executable, str(script)], stdout=subprocess.PIPE)
        assert p.stdout.readline() == b"pret\n"
        time.sleep(0.02 + tour * 0.013)
        os.kill(p.pid, signal.SIGKILL)
        p.wait()
        b = Base(tmp_path / "m").ouvrir()
        assert controle.verifier(b) == [], tour
        nombre = DepotCartes(b).compter()[1]
        assert nombre >= boosters  # rien de validé ne disparaît
        boosters = nombre
        b.fermer()
    assert boosters > 20


def test_disque_plein(classe, collection):  # noqa: F811
    debloquer(collection, 30)
    t, cartes = tirages(collection, classe)
    t.reveler(t.ouvrir()["numero"])
    pages = collection.connexion.execute("PRAGMA page_count").fetchone()[0]
    collection.connexion.execute(f"PRAGMA max_page_count = {pages}")
    with pytest.raises(sqlite3.OperationalError, match="full"):
        for _ in range(19):
            t.ouvrir()
    ouverts = cartes.compter()[1]
    assert controle.verifier(collection) in ([], ["1 × numéro de booster manquant"])
    collection.connexion.execute("PRAGMA max_page_count = 1000000")
    t.ouvrir()  # la place revenue, tout continue
    assert cartes.compter()[1] == ouverts + 1


def test_le_controle_detecte_les_anomalies(classe, collection):  # noqa: F811
    debloquer(collection, 1)
    t, _ = tirages(collection, classe)
    t.ouvrir()
    assert controle.verifier(collection) == []
    c = collection.connexion
    c.execute("PRAGMA foreign_keys = OFF")
    c.execute("DROP TRIGGER acq_sans_suppr")
    c.execute("DELETE FROM acquisition WHERE position = 2")
    assert controle.verifier(collection) == ["1 × booster sans exactement cinq cartes", "1 × carte sans acquisition"]


def test_catalogue_occupe_par_l_exploration(classe, base):  # noqa: F811
    """La fenêtre lit et écrit pendant que l'exploration écrit."""
    autre = sqlite3.connect(base.chemin, isolation_level=None, check_same_thread=False)
    autre.execute("BEGIN IMMEDIATE")
    autre.execute("UPDATE article SET description = 'x'")
    debut = time.monotonic()
    assert classe.statistiques()["valides"] and time.monotonic() - debut < 0.2  # lire n'attend pas
    threading.Timer(0.4, lambda: autre.execute("COMMIT")).start()
    classe.appliquer_avis(263, "hors_sujet")  # écrire attend, puis passe
    assert classe.fiche(263)["motif"] == "avis"
    time.sleep(0.1)
    autre.close()


# Réponses invalides
# ----------------------------------------------------------------------

INVALIDES = [
    b"", b"<html>Wikimedia Error</html>", b'{"query": {"pages": [', b"null", b"[]", b"42", b'"texte"', b"{}",
    b'{"query": null}', b'{"query": {}}', b'{"query": {"pages": null, "categorymembers": null, "logevents": null}}',
    b'{"entities": null}', b'{"entities": []}', b'{"items": null}', b'{"items": [{}]}', b'{"items": [{"timestamp": "2026010100", "views": null}]}',
]


@pytest.mark.parametrize("corps", INVALIDES)
def test_reponse_invalide_jamais_prise_pour_vraie(monkeypatch, corps):
    class Faux(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            self.send_response(200)
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

        def log_message(self, *_):
            pass

    for cle in ("HTTP_PROXY", "http_proxy"):
        monkeypatch.delenv(cle, raising=False)
    serveur = HTTPServer(("127.0.0.1", 0), Faux)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    adresse = f"http://127.0.0.1:{serveur.server_address[1]}"
    for nom in ("WIKIPEDIA", "WIKIDATA", "CONSULTATIONS"):
        monkeypatch.setattr(reseau, nom, adresse)
    c = client()
    appels = [
        lambda: requetes.membres(c, 1, None, None), lambda: requetes.pages(c, [1], None),
        lambda: requetes.portails(c, [1], ["x"], None), lambda: requetes.entites(c, ["Q1"], None),
        lambda: requetes.images(c, ["a.jpg"], None), lambda: requetes.extrait(c, 1),
        lambda: requetes.renommages(c, "2025-01-01T00:00:00Z", None, None),
        lambda: requetes.categories_par_titre(c, ["Catégorie:X"], None), lambda: c.consultations("X", "1", "2"),
    ]
    try:
        for appel in appels:
            with pytest.raises((ErreurReseau, ErreurAPI)):
                appel()
    finally:
        serveur.shutdown()
        serveur.server_close()


def test_reponse_invalide_ne_change_pas_le_catalogue(monde, base, monkeypatch):  # noqa: F811
    explorer(base, pas=3)
    avant = statuts(base)
    monkeypatch.setattr(type(monde), "wikidata", lambda *_: {})
    monkeypatch.setattr(reseau, "ESSAIS", 1)
    with pytest.raises(ErreurReseau):
        explorer(base)
    # Aucun article n'a été rejeté faute de preuve : ils attendent une vraie réponse.
    encore = statuts(base)
    assert ("rejete", "non_medical") not in encore.values()
    assert {t for t, v in encore.items() if v[0] == "decouvert"} >= {t for t, v in avant.items() if v[0] == "decouvert"}


def test_page_oubliee_par_wikipedia_n_est_pas_supprimee(monde, base, monkeypatch):  # noqa: F811
    explorer(base)
    depot = DepotCatalogue(base)
    depot.tout_reverifier()
    complete = monde._pages
    monkeypatch.setattr(monde, "_pages", lambda ids, p: complete([i for i in ids if i != 263], p))
    monkeypatch.setattr(reseau, "ESSAIS", 1)
    with pytest.raises(ErreurReseau):
        explorer(base)
    assert depot.fiche(263)["statut"] == "valide"


# Cartes obtenues et catalogue qui change
# ----------------------------------------------------------------------


def test_article_supprime_renomme_ou_rejete_reste_dans_la_collection(classe, collection, monde, base):  # noqa: F811
    debloquer(collection, 20)
    t, cartes = tirages(collection, classe)
    for _ in range(20):
        t.reveler(t.ouvrir()["numero"])
    titres = {i: cartes.carte(i)["titre"] for i in cartes.visibles(0, 100)}
    supprime, renomme = list(titres)[:2]
    del monde.pages[supprime]
    for c in monde.categories.values():
        c["membres"] = [m for m in c["membres"] if m != supprime]
    monde.pages[renomme]["titre"] = "Nouveau titre"
    classe.tout_reverifier()
    explorer(base)
    mesurer(base)
    assert classe.fiche(supprime)["motif"] == "supprime"
    assert classe.fiche(renomme)["titre"] == "Nouveau titre"
    assert {i: cartes.carte(i)["titre"] for i in cartes.visibles(0, 100)} == titres
    assert supprime not in {i for i, _, _ in classe.candidats()}
    # L'article renommé garde son identifiant : il ne peut pas être tiré une seconde fois.
    assert renomme not in {i for liste in t.candidats().values() for i in liste}
    assert controle.verifier(collection) == []


def test_article_supprime_puis_recree(classe, collection):  # noqa: F811
    """Nouvel identifiant Wikipédia, même sujet : la fiche Wikidata évite le doublon."""
    debloquer(collection, 1)
    t, cartes = tirages(collection, classe)
    booster = t.reveler(t.ouvrir()["numero"])
    q = booster["cartes"][0]["carte"]["wikidata_id"]
    c = classe._base.connexion
    c.execute("INSERT INTO article(page_id, titre, titre_cle, wikidata_id, statut, a_traiter, decouvert_le) VALUES(777, 'Recréé', 'recree', ?, 'valide', 0, 'x')", (q,))
    c.execute("INSERT INTO rarete VALUES(777, 1, 1)")
    assert 777 not in {i for liste in t.candidats().values() for i in liste}


def test_plusieurs_boosters_dont_un_en_cours(classe, collection):  # noqa: F811
    debloquer(collection, 3)
    t, _ = tirages(collection, classe)
    premier = t.ouvrir()["numero"]
    t.reveler(premier, 1)
    second = t.ouvrir()["numero"]
    assert [premier, second] == [1, 2] and t.etat()["a_reprendre"] == 1 and t.etat()["disponibles"] == 1
    t.reveler(second)
    t.reveler(premier)
    t.reveler(t.ouvrir()["numero"])
    assert t.etat()["disponibles"] == 0 and controle.verifier(collection) == []
    with pytest.raises(ErreurBooster):
        t.ouvrir()


def test_probabilites_apres_epuisement_reel(classe, collection, monkeypatch):  # noqa: F811
    """Le niveau Mythique épuisé par de vrais tirages : les suivants s'en passent."""
    debloquer(collection, 20)
    t, cartes = tirages(collection, classe)
    monkeypatch.setattr(cartes, "chances", lambda: [(n, 10_000 * (n == 6)) for n in range(1, 7)])
    t.ouvrir()
    assert 6 not in t.candidats()
    monkeypatch.undo()
    niveaux = [cartes.carte(i, True)["niveau"] for _ in range(10) for _, i, _ in cartes.booster(t.ouvrir()["numero"])["positions"]]
    assert 6 not in niveaux


def test_redemarrer_n_ecrit_rien(collection):  # noqa: F811
    from mediwiki.donnees.depots import DepotProgression
    from mediwiki.metier.compteur import LOCALE, Compteur, Revision

    class Source(list):
        def lister(self, depart):
            return [r for r in self if r.id >= depart]

        def compter(self, depart):
            return len(self.lister(depart))

    source = Source()
    c = Compteur(DepotProgression(collection), source, lambda: 100)
    c.demarrer(0)
    source.extend(Revision(1000 + i, 4000) for i in range(250))
    c.relever(LOCALE)
    avant = list(collection.connexion.iterdump())
    c = Compteur(DepotProgression(collection), source, lambda: 100)
    assert c.demarrer() == 0 and c.total == 250
    assert list(collection.connexion.iterdump()) == avant
