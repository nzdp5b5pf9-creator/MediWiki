"""Les archives livrées, installées dans un Anki neuf puis par-dessus la version précédente.

Une archive par extension dans dist/. Pour la mise à jour, MW_ANCIENNE désigne
le dossier du projet dans sa version 1.3.1 ; sans lui, ce test est sauté.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

pytest.importorskip("aqt")
from test_anki_reel import PREPARER, RACINE, journal, lancer, sans_proxy, verifier_console  # noqa: E402, F401

NEUF = PREPARER.split("class FauxMw")[0].replace("base, archive = sys.argv[1:]", "base = sys.argv[1]")


def anki_neuf(tmp_path_factory, pilote: Path) -> Path:
    base = tmp_path_factory.mktemp("neuf")
    subprocess.run([sys.executable, "-c", NEUF, str(base / "data")], check=True, env=os.environ | {"QT_QPA_PLATFORM": "offscreen"})
    poser_pilote(base, pilote)
    return base


def poser_pilote(base: Path, pilote: Path) -> None:
    dossier = base / "data" / "addons21" / "zz_pilote"
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / "__init__.py").write_text(pilote.read_text(encoding="utf-8"), encoding="utf-8")


PILOTE = Path(__file__).with_name("pilote_anki.py")


@pytest.mark.parametrize("extension", ["ankiaddon", "zip"])
def test_13_archive_livree(tmp_path_factory, sans_proxy, extension):  # noqa: F811
    from faux_wikimedia import FauxWikimedia

    archive = RACINE / "dist" / f"mediwiki.{extension}"
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        noms = z.namelist()
        contenu = {n: z.read(n) for n in noms}
    source = {f.relative_to(RACINE / "mediwiki").as_posix(): f.read_bytes() for f in (RACINE / "mediwiki").rglob("*")
              if f.is_file() and "__pycache__" not in f.parts and "images" not in f.parts}
    assert contenu == source, "archive périmée : relancer outils/empaqueter.py"
    assert {"manifest.json", "__init__.py"} <= set(noms)  # à la racine, sans dossier parent
    for indesirable in ("__pycache__", ".pyc", ".DS_Store", "test", "essai", ".db", "meta.json"):
        permis = {"donnees/migrations/006_sans_cartes_de_test.sql"}
        assert not [n for n in noms if indesirable in n and n not in permis], indesirable

    base = anki_neuf(tmp_path_factory, PILOTE)
    e, console = lancer(base, "installer", MW_ARCHIVE=str(archive))
    assert e["installation"][1] == [] and e["version"] == "1.4.1"
    installes = {f.relative_to(base / "data/addons21/mediwiki").as_posix() for f in (base / "data/addons21/mediwiki").rglob("*") if f.is_file()}
    assert installes - {"meta.json"} == set(noms) - {"manifest.json"} or installes - {"meta.json"} == set(noms)
    # Profil neuf, sans réseau : tout doit marcher avec le catalogue fourni.
    e, console = lancer(base, "cle_en_main")
    verifier_console(console)
    assert e["depart"] == {"valides": 16477, "requetes": 0, "active": False, "travail": False, "candidats": 16172, "complet": 1}
    assert "Exploration terminée" in e["catalogue"] and "16477" in "".join(e["chiffres"].split())
    assert len(set(e["cinq"])) == 5 and e["progression"] == [100, 0, 0, 1] and e["requetes"] == 0 and e["controle"] == []
    suite, console = lancer(base, "cle_suite")
    verifier_console(console)
    # Le catalogue fourni n'est posé qu'une fois : la décision prise entre-temps tient.
    assert suite["valides"] == 16476 and suite["base"] == e["base"]
    assert journal(base).count("Catalogue fourni installé") == 1

    # La même installation, telle que la reçoit un nouvel utilisateur : en anglais.
    base = anki_neuf(tmp_path_factory, PILOTE)
    lancer(base, "installer", MW_ARCHIVE=str(archive), MW_LANGUE_LIVREE="1")
    e, console = lancer(base, "cle_en_main_anglais", MW_LANGUE_LIVREE="1")
    verifier_console(console)
    assert e["reglages"] == ["en", "en"] and e["traductions"] == [16477, 16477]
    assert len(e["cartes"]) == 5 and all(titre == (anglais or titre) for titre, anglais in e["cartes"])
    assert e["recherche"][0] == "Myocardial infarction"
    assert e["en_fr"][:2] == ["Réglages enregistrés.", "Accueil"] and e["en_fr"][2][0] == "Infarctus du myocarde"
    assert e["en_en"][:2] == ["Settings saved.", "Home"] and "Myocardial infarction" in e["en_en"][2]
    assert "ERROR" not in journal(base)

    # Et l'exploration depuis zéro marche toujours, sans ce fichier.
    base = anki_neuf(tmp_path_factory, PILOTE)
    lancer(base, "installer", MW_ARCHIVE=str(archive))
    (base / "data/addons21/mediwiki/catalogue_initial/catalogue.xz").unlink()
    with FauxWikimedia().monde().peupler(80) as faux:
        e, console = lancer(base, "parcours", MW_WIKIMEDIA=faux.adresse)
        verifier_console(console)
        suite, console = lancer(base, "parcours_suite", MW_WIKIMEDIA=faux.adresse)
        verifier_console(console)
    assert e["5_a100"] == [100, 0, 1, 0] and len(set(e["8_cinq"])) == 5 and e["controle"] == []
    assert suite["base"] == e["base"] and suite["ecran"] == e["ecran"]
    assert "ERROR" not in journal(base)


@pytest.mark.skipif("MW_ANCIENNE" not in os.environ, reason="version 1.3.1 absente")
def test_14_mise_a_jour_depuis_1_3_1(tmp_path_factory, sans_proxy):  # noqa: F811
    from faux_wikimedia import FauxWikimedia

    ancienne = Path(os.environ["MW_ANCIENNE"])
    base = anki_neuf(tmp_path_factory, ancienne / "tests/integration/pilote_anki.py")
    poser_pilote(base, PILOTE)
    # Sans le catalogue fourni, pour que la 1.3.1 télécharge des images du faux Wikipédia.
    nue = base / "ancienne.ankiaddon"
    with zipfile.ZipFile(ancienne / "dist/mediwiki.ankiaddon") as z, zipfile.ZipFile(nue, "w") as sortie:
        for nom in z.namelist():
            if not nom.startswith("catalogue_initial"):
                sortie.writestr(nom, z.read(nom))
    lancer(base, "installer", MW_ARCHIVE=str(nue))
    poser_pilote(base, ancienne / "tests/integration/pilote_anki.py")
    images = base / "data/addons21/mediwiki/user_files/images"
    donnees = base / "data/Premier/mediwiki"
    with FauxWikimedia().monde().peupler(80) as faux:
        avant, console = lancer(base, "parcours", MW_WIKIMEDIA=faux.adresse)
        verifier_console(console)
        (donnees / "essai").mkdir()
        (donnees / "essai/collection.db").write_bytes(b"simulation")
        memes_images = sorted(f.name for f in images.rglob("*") if f.is_file())
        assert memes_images
        poser_pilote(base, PILOTE)
        # Par-dessus, dans un Anki ouvert où la 1.3.1 est active.
        e, console = lancer(base, "installer", MW_ARCHIVE=str(RACINE / "dist/mediwiki.ankiaddon"))
        assert e["installation"][1] == [] and e["version"] == "1.4.1"
        assert sorted(f.name for f in images.rglob("*") if f.is_file()) == memes_images
        apres, console = lancer(base, "parcours_suite", MW_WIKIMEDIA=faux.adresse)
        verifier_console(console)
    assert apres["base"] == avant["base"]  # chaque ligne de chaque table
    assert apres["ecran"] == avant["ecran"] and apres["progression"] == [100, 0, 0, 1]
    assert not (donnees / "essai").exists()
    assert "ERROR" not in journal(base)


def test_15_ankiweb_remplace_la_copie_locale(tmp_path_factory, sans_proxy):  # noqa: F811
    """Même collection, dossier numéroté : une seule copie travaille, et rien n'est perdu."""
    archive = RACINE / "dist" / "mediwiki-ankiweb.ankiaddon"
    with zipfile.ZipFile(archive) as web, zipfile.ZipFile(RACINE / "dist/mediwiki.ankiaddon") as locale:
        assert web.namelist() == locale.namelist() and "LICENSE" in web.namelist()
        assert [n for n in web.namelist() if web.read(n) != locale.read(n)] == ["manifest.json"]
    base = anki_neuf(tmp_path_factory, PILOTE)
    lancer(base, "installer", MW_ARCHIVE=str(RACINE / "dist/mediwiki.ankiaddon"))
    avant, _ = lancer(base, "cle_en_main")
    e, console = lancer(base, "installer_ankiweb", MW_ARCHIVE=str(archive))
    verifier_console(console)
    assert e["resultat"] == ["InstallOk", ["mediwiki"], True]
    assert e["actifs"] == {"mediwiki": False, "1234567890": True}
    seule, console = lancer(base, "ankiweb", MW_DOSSIER="1234567890")
    verifier_console(console)
    assert seule["base"] == avant["base"] and seule["menus"] == 1 and seule["progression"] == [101, 1, 0, 1]
    assert "/_addons/1234567890/" in seule["style"] and "AGPL" in seule["licence"]
    # Réactiver l'ancienne dans Greffons désactive la nouvelle (Anki le fait et l'annonce).
    # Si les deux sont malgré tout actives, la seconde se tait : une réponse compte une fois.
    meta = base / "data/addons21/mediwiki/meta.json"
    meta.write_text(json.dumps(json.loads(meta.read_text()) | {"disabled": False}))
    double, console = lancer(base, "ankiweb", MW_DOSSIER="1234567890")
    assert double["menus"] == 1 and double["progression"] == [102, 2, 0, 1]
    assert "installé deux fois" in journal(base)
