"""Français et anglais : aucun texte oublié, et les bonnes cartes dans la bonne langue."""

from __future__ import annotations

import ast
import logging
import re
import string
from pathlib import Path

import pytest

pytest.importorskip("aqt")
from test_catalogue import attendre, base, client, explorer, monde  # noqa: E402, F401

from mediwiki import langue  # noqa: E402
from mediwiki.anki_adapter.hooks import MENU  # noqa: E402
from mediwiki.anki_adapter.profil import SANS_RARETE  # noqa: E402
from mediwiki.catalogue import consultation, regles  # noqa: E402
from mediwiki.catalogue.traduction import Traducteur  # noqa: E402
from mediwiki.donnees.depot_catalogue import DepotCatalogue  # noqa: E402
from mediwiki.metier import recompenses  # noqa: E402
from mediwiki.metier.galerie import Entree, Galerie  # noqa: E402
from mediwiki.metier.recompenses import ENSEMBLES  # noqa: E402
from mediwiki.wikimedia import client as reseau  # noqa: E402
from mediwiki.wikimedia import requetes  # noqa: E402

PAQUET = Path(langue.__file__).parent
WEB = PAQUET / "interface" / "web"
CHAINE = re.compile(r'"((?:[^"\\]|\\.)*)"')


@pytest.fixture(autouse=True)
def en_francais():
    yield
    langue.choisir("fr")


@pytest.fixture
def anglais(monde, monkeypatch):  # noqa: F811
    monkeypatch.setattr(reseau, "WIKIPEDIA_ANGLAIS", monde.adresse + "/anglais")
    return monde.peupler(130)


def premier_argument(source: str, debut: int) -> str:
    """Du caractère qui suit la parenthèse jusqu'à la virgule ou la parenthèse du même niveau."""
    niveau, i, dans = 0, debut, None
    while True:
        c = source[i]
        if dans:
            if c == "\\":
                i += 1
            elif c == dans:
                dans = None
        elif c in "\"`'":
            dans = c
        elif c in "([{":
            niveau += 1
        elif niveau == 0 and c in ",)":
            return source[debut:i]
        elif c in ")]}":
            niveau -= 1
        i += 1


def cles_js() -> set[str]:
    source = (WEB / "app.js").read_text(encoding="utf-8")
    cles = set()
    for appel in re.finditer(r"(?<![\w.$])t\(", source):
        argument = premier_argument(source, appel.end())
        # t(n > 1 ? "a" : "b") : les deux ; t(variable) : voir plus bas.
        argument = re.sub(r'(===|!==) "[^"]*"', "", argument)
        cles |= {c for c in CHAINE.findall(argument)}
    cles |= set(re.findall(r'pluriel\([^"]*?, "([^"]+)"\)', source))
    cles |= set(re.findall(r'histogramme\([^"]*"[^"]*"\), [\w.]+, "([^"]+)"', source))
    for liste in re.findall(r"(\[[^\[\]]*\])\.map\(\(m\) =>", source):
        cles |= set(CHAINE.findall(liste))
    cles |= set(CHAINE.findall(re.search(r"const RETOURS = (\{.*?\})", source)[1]))
    return cles - {""}


def cles_python() -> set[str]:
    cles = set()
    for fichier in PAQUET.rglob("*.py"):
        for noeud in ast.walk(ast.parse(fichier.read_text(encoding="utf-8"))):
            if isinstance(noeud, ast.Call) and getattr(noeud.func, "id", "") == "t":
                cles |= {n.value for n in ast.walk(noeud.args[0]) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
            # Libellés des réglages, et noms des deux tâches de l'exploration.
            if isinstance(noeud, ast.Call) and getattr(noeud.func, "id", "") in ("_entier", "_booleen") and noeud.args:
                if isinstance(noeud.args[0], ast.Constant):
                    cles.add(noeud.args[0].value)
    cles -= {"portail ", "etat", "ok"}
    cles |= {"La mesure des consultations", "L'exploration"}
    cles |= {libelle for libelle, _ in MENU} | set(SANS_RARETE.values()) | {t for _, t in ENSEMBLES.values()}
    cles |= {"Commun", "Peu commun", "Rare", "Épique", "Légendaire", "Mythique"}
    cles |= set(regles.LIBELLES.values()) | {"branche médicale du MeSH"}
    for table in (regles.PROPRIETES_MEDICALES, regles.NATURES_MEDICALES, regles.INDICES):
        cles |= set(table.values())
    cles |= {p.removeprefix("Catégorie:Portail:").removesuffix("/Articles liés") for p in regles.PORTAILS}
    return cles


def cles_page() -> set[str]:
    page = (WEB / "index.html").read_text(encoding="utf-8")
    return {m for m in langue.morceaux(page) if re.search(r"\w", m)}


# Identiques dans les deux langues : absents du fichier, exprès.
IDENTIQUES = {"English", "Français", "MediWiki", "https://github.com/…"}


def cles() -> set[str]:
    return (cles_js() | cles_python() | cles_page()) - IDENTIQUES


def test_tout_est_traduit_et_rien_n_est_en_trop():
    assert len(cles()) > 400
    assert sorted(cles() - langue.textes().keys()) == []
    assert sorted(langue.textes().keys() - cles()) == []


def test_memes_valeurs_dans_les_deux_langues():
    champs = lambda s: sorted({c for _, c, _, _ in string.Formatter().parse(s) if c})  # noqa: E731
    for francais, anglais in langue.textes().items():
        assert champs(francais) == champs(anglais), francais
        assert anglais.strip() and francais.startswith(" : ") or francais[:1].isspace() == anglais[:1].isspace(), francais
        assert francais[-1:].isspace() == anglais[-1:].isspace(), francais
        assert not re.search(r"[à-öø-ÿ«»]| [:;!?]", anglais), anglais


def test_langue_choisie_au_moment_de_l_affichage():
    assert langue.t("{n} cartes", n=3) == "3 cartes"
    langue.choisir("en")
    assert langue.t("{n} cartes", n=3) == "3 cards" and langue.francais("{n} cartes", n=3) == "3 cartes"
    assert langue.t("inconnu") == "inconnu" and langue.t("{cle}", cle="{x}") == "{x}"
    assert langue.preuve("portail Médecine") == "Medicine portal"
    assert langue.preuve("MeSH et UMLS") == "MeSH and UMLS" and langue.preuve("maladie") == "disease"
    langue.choisir("tlh")
    assert langue.courante() == "fr"


def test_page_traduite_sans_toucher_au_html():
    source = (WEB / "index.html").read_text(encoding="utf-8")
    assert langue.page(source) == source
    langue.choisir("en")
    page = langue.page(source)
    balises = lambda s: re.findall(r"<[a-z/][^>]*>", re.sub(r'(aria-label|placeholder)="[^"]*"', "", s))  # noqa: E731
    assert balises(page) == balises(source)
    assert ">Home</button>" in page and 'aria-label="MediWiki sections"' in page and "Réglages" not in page


def test_recompenses_enregistrees_en_francais():
    langue.choisir("en")
    g = Galerie([Entree(i, "x", "x", 4, 1.0, ("neurologie",), (), 1.0) for i in range(6)], True)
    niveaux = {1: "Commun", 2: "Peu commun", 3: "Rare", 4: "Épique", 5: "Légendaire", 6: "Mythique"}
    a = {r.code: r for r in recompenses.lister(g, {"neurologie": "Neurologie"}, niveaux)}
    f = {r.code: r for r in recompenses.lister(g, {"neurologie": "Neurologie"}, niveaux, langue.francais)}
    assert a.keys() == f.keys()
    assert a["premiere_4"].titre == "First epic card" and f["premiere_4"].titre == "Première carte épique"
    assert a["domaine_neurologie_50"].titre == "Neurology: 50%" and f["domaine_neurologie_50"].titre == "Neurologie : 50 %"


# Cartes en anglais
# ----------------------------------------------------------------------


def test_titres_demandes_a_wikidata(anglais, base):  # noqa: F811
    lire = lambda fiches: requetes.traductions(client(), fiches, None)  # noqa: E731
    r = lire({263: "Q35869", 9500008: "Q9500007", 9500009: "Q9500008", 5: "Q404"})
    assert r[263] == ("Asthma", "real medical topic", "Asthma")
    assert r[9500008] == ("Made-up disease 0008", "invented for the tests", None)  # nom seul
    assert r[9500009] is None and r[5] is None  # rien en anglais ; fiche supprimée
    # Une fiche refusée ne prive pas les quarante-neuf autres.
    anglais.inconnus = {"Q9500020"}
    lot = {9500001 + i: f"Q95{i:05d}" for i in range(50)}
    r = lire(lot)
    assert r.keys() == lot.keys() and r[9500021] is None and r[9500020 + 2].article == "Made-up disease 0022"


@pytest.mark.parametrize("nom, attendu", [("asthma", "Asthma"), ("mRNA", "mRNA"), ("pH", "pH"), ("p53", "p53"), ("DNA", "DNA"), ("5-HT", "5-HT")])
def test_majuscule(nom, attendu):
    assert requetes._majuscule(nom) == attendu


def test_traducteur(anglais, base):  # noqa: F811
    depot = explorer(base)
    appels = []
    ouvrier = Traducteur(base.dossier, client(), lambda: appels.append(1),
                         logging.getLogger("t"), attentes=(0.05,))
    anglais.journal.clear()
    anglais.pannes = [(500, {})] * 7  # coupure : il insiste
    # Une carte obtenue passe avant, même si son article a quitté le catalogue.
    ouvrier.demarrer({9500100: "Q9500099", 777: "Q35869"})
    attendre(lambda: not ouvrier.active)
    faits, total = depot.nombre_traductions()
    assert faits == total > 130 and len(appels) == 2  # après les cartes obtenues, puis à la fin
    assert depot.titres_anglais()[777] == ("Asthma", "asthma")
    demandes = [r["ids"].split("|") for r in anglais.journal if "sitelinks" in r.get("props", "")]
    assert demandes[0] == ["Q9500099", "Q35869"] and max(map(len, demandes)) == 50
    assert ouvrier.etat() == {"active": False, "probleme": None}
    # Relancé, il ne redemande rien.
    anglais.journal.clear()
    ouvrier.demarrer({9500100: "Q9500099"})
    attendre(lambda: not ouvrier.active)
    assert anglais.journal == []
    # « Rechercher les nouveautés » redemande seulement ce qui n'avait pas d'article.
    depot.tout_reverifier()
    restantes = depot.nombre_traductions()[0]
    assert 0 < restantes < faits and depot.traduction(263)["titre"] == "Asthma"


def test_traducteur_arrete(anglais, base):  # noqa: F811
    depot = explorer(base)
    anglais.delai = 0.3
    ouvrier = Traducteur(base.dossier, client(), lambda: None, logging.getLogger("t"))
    ouvrier.demarrer({})
    ouvrier.arreter()
    fige = depot.nombre_traductions()
    ouvrier._fil.join(5)
    assert not ouvrier.active and depot.nombre_traductions() == fige


def test_recherche_dans_les_deux_langues(anglais, base):  # noqa: F811
    depot = explorer(base)
    depot.enregistrer_traductions({263: ("Asthma", None, "Asthma"), 98465: ("Measles", "viral disease", "Measles"), 136577: None})
    chercher = lambda x, **k: [a["titre"] for a in depot.chercher(x, None, 0, **k)[1]]  # noqa: E731
    assert chercher("measles") == [] and chercher("rougeole") == ["Rougeole"]
    assert chercher("measles", anglais=True) == chercher("ROUGEOLE", anglais=True) == ["Measles"]
    assert chercher("neurologie", anglais=True)[0] == "Neurologie"  # pas de traduction : reste en français
    total, _ = depot.chercher("", None, 0)
    assert depot.chercher("", None, 0, anglais=True)[0] == total
    assert depot.chercher("measles", "infectiologie", 0, anglais=True)[1][0]["description"] == "viral disease"
    titres = [a["titre"] for a in depot.chercher("", None, 0, None, 500, True)[1]]
    assert titres.index("Asthma") < titres.index("Measles") < titres.index("Neurologie")


def test_introduction_a_la_demande(anglais, base, tmp_path):  # noqa: F811
    depot = explorer(base)

    def ouvrir(page_id, complet=True):
        fiche = depot.fiche(page_id) | {"traduction": depot.traduction(page_id)}
        besoins = consultation.manque(fiche, tmp_path, complet, anglais=True) | {"image": False}
        if not any(besoins.values()):
            return None
        r = consultation.telecharger(client(), fiche, besoins, tmp_path, complet=complet)
        assert r["erreur"] is None
        if r["traduction"]:
            depot.enregistrer_traductions(r["traduction"])
        if r["extrait_anglais"] is not None:
            depot.enregistrer_extrait_anglais(page_id, r["extrait_anglais"])
        if r["extrait"]:
            depot.enregistrer_extrait(page_id, *r["extrait"])
        return r

    r = ouvrir(263)
    assert r["extrait_anglais"] == "Asthma is a medical topic.\nSecond paragraph of the introduction." and r["extrait"] is None
    assert ouvrir(263) is None  # déjà lue
    # En galerie, la description suffit.
    r = ouvrir(98465, complet=False)
    assert r["traduction"] and r["extrait_anglais"] is None and r["extrait"] is None and ouvrir(98465, complet=False) is None
    assert ouvrir(98465)["extrait_anglais"].startswith("Measles")
    # Pas d'article anglais : l'introduction française.
    for page_id in (9500008, 9500009):
        r = ouvrir(page_id)
        assert r["extrait_anglais"] is None and "sujet médical" in r["extrait"][0] and ouvrir(page_id) is None
    # Un titre redemandé ne fait pas perdre l'introduction déjà lue.
    depot.enregistrer_traductions({263: ("Asthma", "x", "Asthma")})
    assert depot.traduction(263)["extrait"].startswith("Asthma is")


def test_adresse():
    assert requetes.adresse_anglaise("Crohn's disease (ileum)") == "https://en.wikipedia.org/wiki/Crohn's_disease_(ileum)"
    assert requetes.adresse_anglaise("Sjögren?") == "https://en.wikipedia.org/wiki/Sj%C3%B6gren%3F"
