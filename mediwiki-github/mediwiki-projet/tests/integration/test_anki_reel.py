"""Installe l'archive .ankiaddon dans un vrai Anki, le lance et le redémarre."""

from __future__ import annotations

import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest

pytest.importorskip("aqt")
RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE / "outils"))
from empaqueter import empaqueter  # noqa: E402

PREPARER = """
import sys
from pathlib import Path
from aqt.profiles import ProfileManager
from aqt.addons import AddonManager, InstallOk
base, archive = sys.argv[1:]; Path(base).mkdir()
pm = ProfileManager(Path(base)); pm.setupMeta()
for nom in ("Premier", "Second"): pm.create(nom)
pm.load("Premier"); pm.meta["firstRun"] = False; pm.meta["updates"] = False; pm.setLang("fr_FR"); pm.save()
class FauxMw: pass
mw = FauxMw(); mw.pm = pm
am = AddonManager.__new__(AddonManager); am.mw = mw; am.dirty = False
sys.path.insert(0, am.addonsFolder())
resultat = am.install(archive)
assert isinstance(resultat, InstallOk), resultat
assert am.addon_meta("mediwiki").compatible(), "version d'Anki refusée"
"""


@pytest.fixture(scope="module")
def anki(tmp_path_factory):
    base = tmp_path_factory.mktemp("anki")
    archive = empaqueter(base / "mediwiki.ankiaddon", catalogue=False)
    noms = zipfile.ZipFile(archive).namelist()
    assert "__init__.py" in noms and "manifest.json" in noms
    assert not [n for n in noms if "__pycache__" in n]
    subprocess.run(
        [sys.executable, "-c", PREPARER, str(base / "data"), str(archive)], check=True,
        env=os.environ | {"QT_QPA_PLATFORM": "offscreen"},
    )
    pilote = base / "data" / "addons21" / "zz_pilote"
    pilote.mkdir()
    (pilote / "__init__.py").write_text(
        Path(__file__).with_name("pilote_anki.py").read_text(encoding="utf-8"), encoding="utf-8"
    )
    return base


def lancer(base: Path, scenario: str, avec=None, **variables: str) -> tuple[dict, str]:
    sortie = Path(os.environ.get("MW_CAPTURES", base)) / scenario
    sortie.mkdir(parents=True, exist_ok=True)
    env = os.environ | {
        "QT_QPA_PLATFORM": "offscreen",
        "QTWEBENGINE_DISABLE_SANDBOX": "1",
        "MW_SCENARIO": scenario,
        "MW_SORTIE": str(sortie),
    } | variables
    for temoin in ("rapport.json", "pret", "continuer"):
        (sortie / temoin).unlink(missing_ok=True)
    with open(sortie / "console.txt", "w+") as flux:
        r = subprocess.Popen(
            [sys.executable, "-c", "import aqt; aqt.run()", "-b", str(base / "data"), "-p", "Premier"],
            env=env, stdout=flux, stderr=subprocess.STDOUT,
        )
        try:
            if avec:
                avec(sortie)
            r.wait(timeout=150)
        finally:
            r.kill()
        flux.seek(0)
        console = flux.read()
    assert (sortie / "rapport.json").exists(), console
    rapport = json.loads((sortie / "rapport.json").read_text())
    assert "exception" not in rapport, rapport.get("exception", "") + console
    assert r.returncode == 0, console
    return dict(rapport["etapes"]), console


def verifier_console(console: str) -> None:
    # Les infobulles d'Anki (« Collection synchronisée ») sont signalées à la fermeture.
    console = "\n".join(l for l in console.splitlines() if "closed: <PyQt6.QtWidgets.QLabel" not in l and not re.search(r":(INFO|DEBUG):addon\.(mediwiki|1234567890):", l))
    for signe in ("Traceback", "JS error", "Uncaught", "mediwiki", "Window should have been closed", "NOT NULL"):
        assert signe.lower() not in console.lower(), console


def journal(base: Path) -> str:
    return "".join(f.read_text() for f in (base / "data").rglob("*.log") if "mediwiki" in str(f))


def test_1_premier_lancement(anki):
    e, console = lancer(anki, "premier")
    assert "MediWiki" in e["menus"] and e["lien_barre"]
    assert e["base_ouverte"] and e["aucune_fenetre_au_demarrage"]
    assert e["fond"] == "rgb(255, 255, 255)"
    assert e["onglets"] == ["Accueil", "Collection", "Boosters", "Catalogue", "Statistiques"]
    for vue in ("accueil", "collection", "boosters", "catalogue", "statistiques", "parametres"):
        assert e["vue_" + vue] == ["vue-" + vue]
        assert e["gravure_" + vue][0] == vue + ".webp" and e["gravure_" + vue][1] > 900
    assert "Révisions effectuées" in e["fiche"] and "Attend le premier classement" in e["fiche"]
    assert "entre 30 et 1000" in e["retour_29"]
    assert e["retour_120"] == "Réglages enregistrés."
    assert e["fenetre_unique"] and e["fermee"] and e["anki_utilisable"] and e["rouverte"]
    dossier = anki / "data" / "Premier" / "mediwiki"
    assert (dossier / "collection.db").exists()
    assert len(list((dossier / "sauvegardes").glob("collection-*.db"))) == 1
    verifier_console(console)
    assert "ERROR" not in journal(anki)


def test_2_redemarrage_revision_et_profils(anki):
    e, console = lancer(anki, "redemarrage")
    assert e["parametres"]["reponses_par_booster"] == 120
    assert e["parametres"]["animations"] is False
    assert e["champ"] == "120" and e["seuil_affiche"] == "120"
    assert e["revision_native"] == 1 and e["annulation_native"] == 0
    assert e["fenetre_fermee_avec_profil"] and e["session_fermee"]
    assert e["autre_dossier"] and e["autre_profil_par_defaut"] == 100
    verifier_console(console)
    assert "ERROR" not in journal(anki)


def test_3_base_abimee_puis_restauree(anki):
    dossier = anki / "data" / "Premier" / "mediwiki"
    (dossier / "collection.db").write_bytes(b"abime" * 1000)
    e, _ = lancer(anki, "corrompue")
    assert "endommagé" in e["erreur"]
    assert e["alerte"] and e["bouton_restaurer"] and not e["alerte_apres"]
    assert e["parametres"]["reponses_par_booster"] == 120
    assert list(dossier.glob("collection-endommagee-*.db"))
    # Fichier disparu : même protection, au lieu d'une collection vide.
    (dossier / "collection.db").unlink()
    e, _ = lancer(anki, "corrompue")
    assert "disparu" in e["erreur"] and e["bouton_restaurer"] and not e["alerte_apres"]
    assert e["parametres"]["reponses_par_booster"] == 120


def test_4_reinstallation_conserve_les_donnees(anki):
    """Mettre à jour l'extension remplace son dossier, pas les données."""
    import shutil

    shutil.rmtree(anki / "data" / "addons21" / "mediwiki")
    with zipfile.ZipFile(anki / "mediwiki.ankiaddon") as archive:
        archive.extractall(anki / "data" / "addons21" / "mediwiki")
    e, console = lancer(anki, "redemarrage")
    assert e["parametres"]["reponses_par_booster"] == 120
    verifier_console(console)


def test_5_une_erreur_javascript_serait_vue(anki):
    _, console = lancer(anki, "erreur_js")
    with pytest.raises(AssertionError):
        verifier_console(console)
    assert "contre-epreuve" in console


# Phase 3 : un profil neuf, pour compter à partir de zéro.


def preparer(tmp_path_factory):
    base = tmp_path_factory.mktemp("anki3")
    archive = empaqueter(base / "mediwiki.ankiaddon", catalogue=False)
    subprocess.run(
        [sys.executable, "-c", PREPARER, str(base / "data"), str(archive)], check=True,
        env=os.environ | {"QT_QPA_PLATFORM": "offscreen"},
    )
    pilote = base / "data" / "addons21" / "zz_pilote"
    pilote.mkdir()
    (pilote / "__init__.py").write_text(
        Path(__file__).with_name("pilote_anki.py").read_text(encoding="utf-8"), encoding="utf-8"
    )
    return base


@pytest.fixture(scope="module")
def anki3(tmp_path_factory):
    return preparer(tmp_path_factory)


CONNECTER = """
import sys
from pathlib import Path
from aqt.profiles import ProfileManager
base, cle, adresse = sys.argv[1:]
pm = ProfileManager(Path(base)); pm.setupMeta(); pm.load("Premier")
pm.set_sync_key(cle); pm.set_sync_username("moi"); pm.set_custom_sync_url(adresse)
pm.profile["autoSync"] = True; pm.save()
"""


def paquet_etranger(chemin: Path) -> None:
    """350 réponses d'une autre personne, datées dans le futur proche."""
    from anki.collection import Collection, DeckIdLimit, ExportAnkiPackageOptions

    col = Collection(str(chemin.with_suffix(".anki2")))
    note = col.new_note(col.models.by_name("Basic"))
    note["Front"] = "étranger"
    col.add_note(note, 1)
    debut = int(time.time() * 1000) + 60_000
    col.db.executemany(
        "insert into revlog values(?,?,?,?,?,?,?,?,?)",
        [(debut + i * 9000, note.card_ids()[0], 5, 3, 10, 5, 2500, 4000, 1) for i in range(350)],
    )
    col.export_anki_package(
        out_path=str(chemin),
        options=ExportAnkiPackageOptions(with_scheduling=True, with_media=False, with_deck_configs=False, legacy=False),
        limit=DeckIdLimit(1),
    )
    col.close()


def test_6_revisions_reelles(anki3, tmp_path):
    paquet_etranger(tmp_path / "etranger.apkg")
    e, console = lancer(anki3, "revisions", MW_PAQUET=str(tmp_path / "etranger.apkg"))
    # [total, avancement, disponibles, ouverts]
    assert e["depart"] == [0, 0, 0, 0]
    assert e["a75"] == [75, 75, 0, 0]
    assert e["texte75"] == "75 / 100 révisions" and e["barre75"] == "75%"
    assert e["a99"] == [99, 99, 0, 0]
    assert e["texte99"] == "99 / 100 révisions"  # fenêtre ouverte, mise à jour seule
    assert e["a100"] == [100, 0, 1, 0]
    assert e["annulee"] == [99, 0, 1, 0]
    assert e["retablie"] == [100, 0, 1, 0]
    assert e["repondue_a_nouveau"] == [100, 0, 1, 0]
    assert e["revlog_False"] == [3, 0] and e["filtre_False"] == [100, 0, 1, 0]
    assert e["revlog_True"][1] == 1 and e["filtre_True"] == [101, 1, 1, 0]
    assert e["import"] == [101, 1, 1, 0] and e["quarantaine"] == 350
    assert "350 révisions" in e["avis"]
    assert e["refuse"] == [[101, 1, 1, 0], []]
    verifier_console(console)
    assert "ERROR" not in journal(anki3)


def test_7_boosters_et_mode_developpeur(anki3):
    e, console = lancer(anki3, "boosters")
    assert e["apres_redemarrage"] == [101, 1, 1, 0]
    assert "1 booster en réserve" in e["empechement"] and "premier classement" in e["empechement"]
    assert "premier classement" in e["refus"]["erreur"] and e["toujours_la"] == [101, 1, 1, 0]
    assert e["collection_vide"] == 0
    origine = [[1, 6000], [2, 2200], [3, 1000], [4, 500], [5, 250], [6, 50]]
    assert e["proba"] == [0, {"erreur": "Action inconnue."}, origine]
    assert e["sans_animation"] == [False, "0s"]
    assert e["dev_cache"] and "erreur" in e["simulation"]
    assert "MediWiki 1.4.1" in e["dev_texte"] and e["dev_ferme"] == [True, False]
    verifier_console(console)
    assert "ERROR" not in journal(anki3)


@pytest.fixture
def serveur(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {k: v for k, v in os.environ.items() if "proxy" not in k.lower()} | {
        "SYNC_USER1": "moi:secret", "SYNC_BASE": str(tmp_path / "serveur"),
        "SYNC_HOST": "127.0.0.1", "SYNC_PORT": str(port),
    }
    p = subprocess.Popen([sys.executable, "-m", "anki.syncserver"], env=env)
    for _ in range(100):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                break
        time.sleep(0.1)
    yield f"http://127.0.0.1:{port}/"
    p.kill()


def test_8_telephone_et_synchronisation(tmp_path, tmp_path_factory, serveur, monkeypatch):
    """Vrai serveur Anki. Le téléphone révise avant, puis pendant qu'Anki est ouvert."""
    from anki.collection import Collection
    from anki.scheduler_pb2 import CardAnswer

    for cle in list(os.environ):
        if "proxy" in cle.lower():
            monkeypatch.delenv(cle)
    base = preparer(tmp_path_factory)
    lancer(base, "vide")  # premier lancement : fixe le point de départ

    ordi = Collection(str(base / "data" / "Premier" / "collection.anki2"))
    conf = ordi.decks.config_dict_for_deck_id(1)
    conf["new"]["perDay"], conf["new"]["delays"] = 9999, []
    ordi.decks.update_config(conf)
    for i in range(200):
        note = ordi.new_note(ordi.models.all()[0])
        note.fields[0] = f"q{i}"
        ordi.add_note(note, 1)
    auth = ordi.sync_login("moi", "secret", serveur)
    ordi.close_for_full_sync()
    ordi.full_upload_or_download(auth=auth, server_usn=None, upload=True)
    ordi.reopen(after_full_sync=True)
    ordi.close()

    tel = Collection(str(tmp_path / "telephone.anki2"))
    tel.close_for_full_sync()
    tel.full_upload_or_download(auth=auth, server_usn=None, upload=False)
    tel.reopen(after_full_sync=True)

    def reviser(nombre):
        for _ in range(nombre):
            q = tel.sched.get_queued_cards()
            carte = tel.get_card(q.cards[0].card.id)
            carte.start_timer()
            tel.sched.answer_card(
                tel.sched.build_answer(card=carte, states=q.cards[0].states, rating=CardAnswer.EASY)
            )
        assert tel.sync_collection(auth, False).required == 0

    subprocess.run(
        [sys.executable, "-c", CONNECTER, str(base / "data"), auth.hkey, serveur], check=True
    )
    reviser(130)

    def pendant(sortie):
        while not (sortie / "pret").exists():
            time.sleep(0.05)
        reviser(20)
        (sortie / "continuer").touch()

    e, console = lancer(base, "synchro", avec=pendant, MW_ATTENDRE="1")
    assert e["apres_ouverture"] == [130, 30, 1, 0] and e["quarantaine"] == []
    verifier_console(console)
    # Les 20 dernières sont arrivées pendant la fermeture d'Anki.
    c = sqlite3.connect(base / "data" / "Premier" / "mediwiki" / "collection.db")
    assert c.execute("SELECT origine, statut, count(*) FROM revision_vue GROUP BY 1, 2").fetchall() == [
        ("synchro", "comptee", 150)
    ]
    c.close()
    e, console = lancer(base, "synchro")
    assert e["apres_ouverture"] == [150, 50, 1, 0] and e["quarantaine"] == []
    verifier_console(console)
    assert "ERROR" not in journal(base)
    tel.close()


# Phase 4


def test_9_catalogue(tmp_path_factory, monkeypatch):
    from faux_wikimedia import FauxWikimedia

    for cle in list(os.environ):
        if "proxy" in cle.lower():
            monkeypatch.delenv(cle)
    base = preparer(tmp_path_factory)
    faux = FauxWikimedia().monde().peupler(120)
    for titre, vues in (("Rougeole", 4863), ("Asthme", 1394), ("Neurologie", 900)):
        faux.consulter(titre, vues)
    faux.delai = 0.15
    with faux:
        e, console = lancer(base, "catalogue", MW_WIKIMEDIA=faux.adresse)
        verifier_console(console)
        assert e["rien_sans_demande"] == [False, None]
        assert "Le catalogue est vide" in e["vide"] and "Commencer l'exploration" in e["vide"]
        assert e["silence"] < 0.35, "l'interface s'est figée"
        assert "Catalogue incomplet" in e["en_cours"] and "Mettre en pause" in e["en_cours"]
        assert "terminée le" not in e["en_cours"]
        assert "en pause" in e["en_pause"] and "Reprendre" in e["en_pause"] and e["pause_reelle"]
        assert e["reprise"] and e["inachevee"]
        assert faux.maximum == 1

        faux.delai = 0.01

        def couper(sortie):
            while not (sortie / "pret").exists():
                time.sleep(0.05)
            faux.pannes = [(500, {})] * 1000
            (sortie / "continuer").touch()

        e, console = lancer(base, "catalogue_suite", avec=couper, MW_WIKIMEDIA=faux.adresse)
        faux.pannes = []
        c, console5 = lancer(base, "cartes_reelles", MW_WIKIMEDIA=faux.adresse)
        i, console6 = lancer(base, "interface", MW_WIKIMEDIA=faux.adresse)
    verifier_console(console)
    verifier_console(console5)
    verifier_cartes(c)
    verifier_console(console6)
    verifier_interface(i)
    assert "Exploration terminée le" in e["termine"] and "exhaustif" not in e["termine"]
    assert e["en_liste"] == 40 and "Asthme" in e["liste"] and "Sigmund Freud" not in e["liste"]
    assert e["recherche"] == ["Rougeole"]
    for morceau in ("Rougeole", "sujet médical", "CC BY-SA 4.0", "CDC/NIP/Barbara Rice", "Public domain", "Infectiologie"):
        assert morceau in e["article"], morceau
    assert e["image_affichee"] == 50
    assert e["lien"] == [["https://fr.wikipedia.org/wiki/Rougeole"], "Rougeole"]
    assert e["avis"][0] == "rejete" and "Retiré du catalogue par vous" in e["avis"][1]
    assert e["sans_statut"] == [None, None] and e["refuse_freud"] == []
    assert "sujet médical" in e["hors_connexion_98465"] and e["hors_connexion_image_98465"] == 50
    assert "erreur 500" in e["hors_connexion_263"] and e["hors_connexion_image_263"] == 50  # image déjà vue en galerie
    assert "désactivé dans les réglages" in e["reseau_coupe"]
    assert "ERROR" not in journal(base)
    c = sqlite3.connect(base / "data" / "Premier" / "mediwiki" / "collection.db")
    assert c.execute("SELECT count(*), count(DISTINCT page_id) FROM carte").fetchone() == (70, 70)
    assert c.execute("SELECT count(*) FROM image_cache WHERE etat = 'refusee'").fetchone()[0] <= 2
    c.close()


def verifier_cartes(e):
    assert "Aucune carte pour l'instant" in e["collection_vide"]
    assert "complet" in e["chiffres"]
    assert e["galerie"][0] == 24 and e["galerie"][1] >= 14
    assert e["mythiques"] and set(e["mythiques"]) == {"Mythique"}
    assert e["secret"] and e["collection_avant"] == 0
    assert e["une"] == [1, [e["titres"][2]]]
    assert "Reprendre le booster" in e["reprendre"] and e["toujours_revelee"] == 1
    assert e["cinq"] == e["titres"] and e["collection"] == sorted(e["titres"])
    assert e["titres"][0] in e["grande"] and "Obtenue le" in e["grande"] and "Lire l'article" in e["grande"]
    assert e["retour"] == "Retour au booster" and "Booster nº" in e["revenu"]
    assert "image libre" not in e["sans_image"].lower() and "Commun" in e["sans_image"]
    for morceau in ("Rougeole", "Maladie infectieuse virale", "Mythique", "58 356 vues", "Infectiologie",
                    "CDC/NIP/Barbara Rice", "Public domain", "Classement nº"):
        assert morceau in e["rougeole"].replace("\u202f", " "), (morceau, e["rougeole"])
    assert "5 cartes" in e["propose"] or "carte" in e["propose"]
    assert e["conservees"] and e["actualisees"] and e["plus_propose"]
    assert e["sans_catalogue"][0] == sorted(e["titres"]) and e["sans_catalogue"][1] >= 1


def verifier_interface(e):
    # Accueil
    assert "Cartes possédées\n5" in e["accueil"] and "Boosters disponibles\n14" in e["accueil"], e["accueil"]
    assert len(e["dernieres"]) == 5 and e["domaines_accueil"] >= 2
    # Ouverture progressive : une carte à la fois, dans l'ordre.
    assert e["boutons"] == ["Révéler la première", "Révéler la suivante", "Révéler la dernière"]
    assert e["une_par_une"] == [1, 2, 3, 4]
    assert e["fin"] == [5, True]
    assert e["mythique"][0] is True and e["mythique"][1] == "none"
    # Sans animation, tout est immédiat.
    assert e["sans_animation"] == [5, "0s", False]
    # Galerie
    assert e["obtenues"] == "15 cartes" and e["recherche"] == e["attendue"]
    assert sorted(e["posees"]) == ["Examen de juin", "à relire"] and e["retiree"] == ["Examen de juin"]
    assert len(e["par_texte"]) == 1 and e["choix_etiquettes"] == ["Toutes", "Examen de juin (1)"]
    assert e["par_filtre"] == [e["par_texte"], ["Examen de juin"]] and e["renommee"] == ["Partiel"]
    assert e["confirmation"] == ["Confirmer : retirer de 1 carte", 1] and e["supprimee"] == [[], "15 cartes"]
    assert set(e["hors_selection"]) == {None}
    assert e["choisies"][0][:4] == ["true", "false", "true", "false"] and e["choisies"][1:] == ["2 cartes sélectionnées", False]
    assert [(x["nom"], x["nombre"]) for x in e["etiquetees"][0]] == [("Cardio S2", 2)]
    assert e["etiquetees"][1] == "« Cardio S2 » ajoutée à 2 cartes." and e["etiquetees"][2] == e["choisies"][0]
    nombre = e["toutes_etiquetees"][0][0]["nombre"]
    assert 10 <= nombre <= 15 and e["toutes_etiquetees"][1] == f"{nombre} cartes sélectionnées"
    assert e["toutes_retirees"] == [[], "« Cardio S2 » retirée de la sélection."]
    assert "obtenues" in e["manquante_refusee"]["erreur"]
    assert e["terminee"][0] and set(e["terminee"][1]) == {None} and not e["sans_texte"]
    assert e["alphabetique"] == sorted(e["alphabetique"])
    assert e["rarete"] == sorted(e["rarete"], reverse=True) and e["popularite"] == sorted(e["popularite"], reverse=True)
    assert e["aujourd_hui"] == "15 cartes" and e["vieilles"] == "Aucune carte ne correspond à ces critères."
    assert e["manquantes"][0] == 24 and e["manquantes"][1] == 0 and e["manquantes"][2] == 24
    assert e["manquantes_total"] == "108 cartes" and e["page2"].startswith("Page 2 sur 5")
    assert e["titres_masques"] and "que sur les cartes obtenues" in e["recherche_muette"]
    assert "Obtenue le" in e["ouverte"] and e["retour_position"] > 100
    # Domaines
    assert e["domaines"][:3] == ["Anatomie", "Neuroanatomie", "Neurologie"] and len(e["domaines"]) == 24
    assert "Cardiologie" in e["domaine"] and "sur 120 cartes" in e["domaine"].replace("\u202f", " "), e["domaine"]
    assert e["domaine"].count(" sur ") >= 7  # total et six raretés
    # Récompenses : 50 % de cardiologie, conservées après redémarrage de la vue.
    assert "Cardiologie : 50 %" in e["recompenses"] and "50 cartes" not in e["recompenses"].split("Obtenues")[0]
    assert e["recompenses_base"] >= 5 and e["definitives"]
    # Statistiques
    assert e["barres"] == [30, 12] and "Cardiologie" in e["stats"] and "Carte la plus consultée" in e["stats"]
    # Aucun bouton décoratif.
    assert e["boutons_muets"] == []
    assert e["silence"] < 0.35


# Phase 7 : parcours complet, gros volumes, réseau bloqué


@pytest.fixture
def sans_proxy(monkeypatch):
    for cle in list(os.environ):
        if "proxy" in cle.lower():
            monkeypatch.delenv(cle)


def test_10_parcours_complet(tmp_path_factory, sans_proxy):
    from faux_wikimedia import FauxWikimedia

    base = preparer(tmp_path_factory)  # installation par le gestionnaire d'Anki
    with FauxWikimedia().monde().peupler(80) as faux:
        e, console = lancer(base, "parcours", MW_WIKIMEDIA=faux.adresse)
        verifier_console(console)
        assert e["1_installe"] and e["2_depart"] == [0, 0, 0, 0]
        assert e["3_premiere"] == [[1, 1, 0, 0], "1 / 100 révisions"]
        assert e["4_a99"] == [[99, 99, 0, 0], "99 / 100 révisions"]
        assert e["5_a100"] == [100, 0, 1, 0] and e["6_bouton"] == "Ouvrir un booster"
        cinq = e["8_cinq"]
        assert e["cadre"] == ["0px", "0px", "0px"]  # la carte a déjà son cadre
        assert "Première carte" in e["gain"] and "Nouvelle" in e["gain"]
        assert len(cinq) == len(set(cinq)) == 5
        vu = e["ecran"]
        assert all(t in vu["collection"] for t in cinq)
        assert "Cartes possédées\n5" in vu["accueil"] and "Revoir" in vu["boosters"]
        assert "Révisions\n100" in vu["statistiques"] and "100 réponses en 30 jours" in vu["statistiques"]
        assert "5 cartes en 12 semaines" in vu["statistiques"] and "Première carte" in vu["recompenses"]
        assert sum(int(m) for m in __import__("re").findall(r"(\d+) sur \d+", vu["domaines"])) >= 1
        assert e["controle"] == []
        assert "cohérente" in e["diagnostic"] and "Booster nº 1 ouvert" in e["diagnostic"]
        assert not any(t in e["diagnostic"] for t in cinq)

        suite, console = lancer(base, "parcours_suite", MW_WIKIMEDIA=faux.adresse)
    verifier_console(console)
    assert suite["base"] == e["base"]  # chaque ligne de chaque table
    assert suite["progression"] == [100, 0, 0, 1]
    assert suite["ecran"] == vu
    assert suite["profil_Second"] == [0, 0, 0, 0] and suite["profil_Premier"] == [100, 0, 0, 1]
    assert suite["base_apres_profils"] == e["base"]
    assert "ERROR" not in journal(base)

    with FauxWikimedia().monde().peupler(80) as faux:
        c, console = lancer(base, "copies", MW_WIKIMEDIA=faux.adresse)
    # Une seule trace attendue : la panne d'écriture provoquée.
    debut, _, fin = console.partition("Traceback")
    assert fin.count("Traceback") == 0 and "disque plein" in fin
    assert not any(s in console for s in ("JS error", "Uncaught", "Window should have been closed"))
    assert c["copie"] and c["avance"] == [[103, 3, 0, 2], 10]
    assert c["intacte"] and c["apres_panne"]
    assert "5 cartes et 1 boosters" in c["questions"][0] and "10 cartes" in c["questions"][0]
    attendus = ["Copie enregistrée", "n'est pas une collection", "endommagé", "disque plein", "Copie restaurée"]
    assert len(c["messages"]) == 5 and all(a in m for a, m in zip(attendus, c["messages"])), c["messages"]
    # Les trois révisions faites depuis attendent une décision ; rien d'autre ne diffère.
    assert set(c["differences"]) <= {"revision_vue", "progression", "lot"}, c["differences"]
    assert c["restauree"][:2] == [[100, 0, 0, 1], 5] and c["restauree"][2][0]["nombre"] == 3
    assert "Cartes possédées\n5" in c["accueil"] and c["mises_de_cote"] == 2
    assert c["reprise"] == [101, 1, 0, 1]


def remplir(base: Path, revisions=100_000, articles=20_000, cartes=3_000) -> None:
    """Des années d'utilisation : révisions, catalogue classé, collection."""
    dossier = base / "data" / "Premier"
    maintenant = int(time.time() * 1000)
    debut = maintenant - revisions * 20_000
    anki = sqlite3.connect(dossier / "collection.anki2")
    anki.executemany("INSERT OR IGNORE INTO revlog VALUES(?,?,?,?,?,?,?,?,?)",
                     [(debut + i * 20_000, 1, 0, 3, 10, 5, 2500, 4000, 1) for i in range(revisions)])
    anki.commit()
    anki.close()
    c = sqlite3.connect(dossier / "mediwiki" / "collection.db")
    c.execute("UPDATE progression SET depart_revlog_id = ?", (debut,))
    c.executemany("INSERT INTO revision_vue VALUES(?, 'locale', 'comptee', NULL, 'x')", [(debut + i * 20_000,) for i in range(revisions)])
    c.executemany("INSERT INTO deblocage VALUES(?, 'revisions', 100, '2026-01-01T00:00:00+00:00')", [(i,) for i in range(1, revisions // 100 + 1)])
    c.execute("INSERT INTO classement VALUES(1, '2026-12-01T00:00:00+00:00', '2025-12', '2026-11', ?, 1)", (articles,))
    niveau = lambda i: 1 + (i % 20 > 7) + (i % 20 > 12) + (i % 20 > 15) + (i % 20 > 17) + (i % 100 == 99)  # noqa: E731
    appareil = c.execute("SELECT valeur FROM meta WHERE cle = 'appareil_id'").fetchone()[0]
    for b in range(1, cartes // 5 + 1):
        c.execute("INSERT INTO booster(booster_id, appareil_id, numero, ouvert_le, catalogue_version, profil_id) VALUES(?,?,?,?,1,1)", (f"b{b}", appareil, b, "2026-06-01T00:00:00+00:00"))
        for p in range(1, 6):
            i = (b - 1) * 5 + p
            c.execute("INSERT INTO carte(page_id, titre, description, url, niveau, vues_12m, mois, classement, obtenue_le) VALUES(?,?,?,?,?,?,12,1,'x')", (i, f"Maladie {i}", "d", "https://fr.wikipedia.org", niveau(i), i))
            c.execute("INSERT INTO carte_specialite VALUES(?, 'neurologie', 1)", (i,))
            c.execute("INSERT INTO acquisition VALUES(?,?,?,?,'x')", (f"a{i}", f"b{b}", i, p))
            c.execute("INSERT INTO revelation VALUES(?,?,?)", (f"b{b}", p, "2026-12-20T00:00:00+00:00"))
        c.execute("UPDATE booster SET etat = 'scelle', revele_le = 'x' WHERE booster_id = ?", (f"b{b}",))
    c.commit()
    c.close()
    k = sqlite3.connect(dossier / "mediwiki" / "catalogue.db")
    k.executemany("INSERT INTO meta VALUES(?, ?)", [("depart_le", "x"), ("terminee_le", "2026-12-01"), ("specialites", "2"), ("campagne", "2025-12/2026-11")])
    k.executemany("INSERT INTO article(page_id, titre, titre_cle, url, description, statut, a_traiter, decouvert_le) VALUES(?,?,?,'https://fr.wikipedia.org','d','valide',0,'2026-12-01')",
                  [(i, f"Maladie {i}", f"maladie {i}") for i in range(1, articles + 1)])
    k.executemany("INSERT INTO consultation VALUES(?,'2025-12','2026-11','ok',?,12,'[]','x')", [(i, i) for i in range(1, articles + 1)])
    k.execute("INSERT INTO classement VALUES(1, '2026-12-01T00:00:00+00:00', '2025-12', '2026-11', ?, 1, ?)", (articles, json.dumps([{"niveau": n, "part": 1, "nombre": 1, "minimum": 1} for n in range(1, 7)])))
    k.executemany("INSERT INTO rarete VALUES(?, 1, ?)", [(i, niveau(i)) for i in range(1, articles + 1)])
    k.executemany("INSERT INTO article_specialite VALUES(?, ?, 1)", [(i, ["neurologie", "cardiologie", "anatomie"][i % 3]) for i in range(1, articles + 1)])
    k.commit()
    k.close()


def test_11_gros_volumes(tmp_path_factory, sans_proxy):
    base = preparer(tmp_path_factory)
    lancer(base, "vide")
    remplir(base)
    debut = time.monotonic()
    lancer(base, "vide")
    avec = time.monotonic() - debut
    e, console = lancer(base, "charge")
    verifier_console(console)
    print("\nMESURES", json.dumps({k: v for k, v in e.items()}, indent=1)[:6000], "lancement complet", avec)
    assert e["volumes"] == [100_000, 3_000, 20_000]
    mediane = lambda l: l[len(l) // 2]  # noqa: E731
    assert mediane(e["sans_fenetre_ms"]) < 20 and mediane(e["avec_fenetre_ms"]) < 20
    assert e["galerie_ms"] < 600
    assert max(e["actions_ms"].values()) < 700, e["actions_ms"]


def test_12_reseau_bloque(tmp_path_factory, sans_proxy):
    from faux_wikimedia import FauxWikimedia

    base = preparer(tmp_path_factory)
    faux = FauxWikimedia().monde()
    faux.delai = 60
    with faux:
        e, console = lancer(base, "reseau_bloque", MW_WIKIMEDIA=faux.adresse)
        duree = time.time() - e["fin_a"]
    verifier_console(console)
    assert e["total"] == 10 and e["dix_reponses_s"] < 8
    assert e["pause_s"] < 1.2, e["pause_s"]  # 0,3 s d'attente du pilote comprise
    assert duree < 6, duree  # Anki quitte sans attendre le réseau


# Version 1.4.0 : français ou anglais


def test_16_en_anglais(tmp_path_factory, sans_proxy):
    from faux_wikimedia import FauxWikimedia

    base = preparer(tmp_path_factory)
    with FauxWikimedia().monde().peupler(80) as faux:
        lancer(base, "parcours", MW_WIKIMEDIA=faux.adresse)
        assert not [r for r in faux.journal if "sitelinks" in r.get("props", "") or r["chemin"] == "/anglais"]
        faux.journal.clear()
        e, console = lancer(base, "en_anglais", MW_WIKIMEDIA=faux.adresse)
        demandes = [r for r in faux.journal if "sitelinks" in r.get("props", "")]
    verifier_console(console)
    assert e["restes"] == {k: [] for k in e["restes"]} and len(e["restes"]) >= 12, e["restes"]
    assert e["retour"].startswith("Settings saved.") and e["lang"] == "en"
    assert e["menu"] == ["Open MediWiki", "MediWiki settings"]
    faits, total = e["traductions"]
    assert faits == total > 80 and len(demandes) <= total / 50 + 2  # cinquante par demande, cartes obtenues d'abord
    francaises, cartes, recompenses = e["avant"]
    assert len(e["titres"]) == len(francaises) == 5 and e["titres"] != francaises
    anglais, francais = e["choisie"]
    assert anglais.startswith("Made-up disease") and francais.startswith("Maladie simulée")
    assert e["bilingue"] == [[anglais], [anglais]]
    assert f"{anglais} is a medical topic." in e["article"] and "sujet médical" not in e["article"]
    assert "Introduction of the article" in e["article"] and "Obtained on" in e["article"]
    adresse = "https://en.wikipedia.org/wiki/" + anglais.replace(" ", "_")
    assert {adresse, adresse + "?action=history", "https://creativecommons.org/licenses/by-sa/4.0/deed.en"} <= set(e["liens"])
    assert "Made-up disease 0018" in e["secours"] and "sujet médical" in e["secours"]
    assert "No English article" in e["secours"]
    assert "Measles" in e["liste"] and "Real medical topic" not in e["liste"]
    assert "booster" in e["refus"]["erreur"] and "available" in e["refus"]["erreur"]
    # La collection reste écrite en français : changer de langue ne la modifie pas.
    apres, apres_recompenses = e["apres"]
    # Le scénario ouvre la fiche 0018 : si elle a été tirée, son introduction s'ajoute.
    cartes = [c for c in cartes if not c.startswith("(9500018,")]
    assert set(cartes) <= set(apres) and len(apres) == 10 and not any("Made-up" in c for c in apres)
    assert set(recompenses) <= set(apres_recompenses) and not any("card" in r for r in apres_recompenses)
    assert e["progression"][0][:2] == e["progression"][1][:2] and "ERROR" not in journal(base)

    e, console = lancer(base, "en_anglais_suite")
    verifier_console(console)
    assert e["onglets"] == ["Home", "Collection", "Boosters", "Catalogue", "Statistics"]
    assert sum(t.startswith("Made-up") for t in e["titres"]) >= 6
    assert e["mixte_retour"] == "Réglages enregistrés."
    assert e["mixte"] == ["Accueil", e["titres"]]
    assert set(francaises) <= set(e["francais"]) and not any("Made-up" in t for t in e["francais"])
    assert "Première carte" in e["recompenses"]
    assert "ERROR" not in journal(base)


def test_17_langue_par_defaut(tmp_path_factory, sans_proxy):
    """Première installation : anglais, même dans un Anki français. Une collection
    existante sans ce réglage reste en français."""
    for anki in ("fr_FR", "en_US"):
        base = preparer(tmp_path_factory)
        changer_langue(base, anki)
        e, console = lancer(base, "langue_par_defaut", MW_LANGUE_LIVREE="1")
        verifier_console(console)
        assert e["reglages"] == ["en", "en"] and e["onglets"][0] == "Home"
    base = preparer(tmp_path_factory)
    changer_langue(base, "en_US")
    lancer(base, "langue_par_defaut")  # collection née en français, sans réglage enregistré
    e, _ = lancer(base, "langue_par_defaut", MW_LANGUE_LIVREE="1")
    assert e["reglages"] == ["fr", "fr"] and e["onglets"][0] == "Accueil"


def changer_langue(base: Path, code: str) -> None:
    subprocess.run([sys.executable, "-c", """
import sys
from pathlib import Path
from aqt.profiles import ProfileManager
pm = ProfileManager(Path(sys.argv[1])); pm.setupMeta(); pm.load("Premier"); pm.setLang(sys.argv[2]); pm.save()
""", str(base / "data"), code], check=True, env=os.environ | {"QT_QPA_PLATFORM": "offscreen"})
