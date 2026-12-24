from __future__ import annotations

import contextlib
import logging
import threading
import time
from email.utils import formatdate

import pytest
from faux_wikimedia import FauxWikimedia

from mediwiki.catalogue import consultation, licences, regles, specialites, validateur
from mediwiki.catalogue.exploration import Exploration
from mediwiki.catalogue.explorateur import Explorateur
from mediwiki.donnees.base import BaseCatalogue
from mediwiki.donnees.depot_catalogue import DepotCatalogue, cle
from mediwiki.wikimedia import client as reseau
from mediwiki.wikimedia import requetes
from mediwiki.wikimedia.client import Client, ErreurReseau, Interrompu, Ralenti, Reglages, lire_retry_after
from mediwiki.wikimedia.requetes import Entite

RAPIDE = Reglages("https://github.com/exemple/MediWiki", 60_000, 5, True)


@pytest.fixture
def monde(monkeypatch):
    for cle_env in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(cle_env, raising=False)
    with FauxWikimedia().monde() as faux:
        monkeypatch.setattr(reseau, "WIKIPEDIA", faux.adresse + "/wikipedia")
        monkeypatch.setattr(reseau, "WIKIDATA", faux.adresse + "/wikidata")
        monkeypatch.setattr(reseau, "CONSULTATIONS", faux.adresse + "/vues")
        monkeypatch.setattr(reseau, "ATTENTE_PAR_DEFAUT", 0.05)
        monkeypatch.setattr(Client, "_adresse_admise", staticmethod(lambda _a: True))
        yield faux


@pytest.fixture
def base(tmp_path):
    b = BaseCatalogue(tmp_path / "mediwiki").ouvrir()
    yield b
    b.fermer()


def client(**changements):
    return Client("0.3.0", lambda: RAPIDE._replace(**changements))


def explorer(base, avis=None, pas=10_000):
    e = Explorateur(DepotCatalogue(base), client(), threading.Event(), avis or {})
    while pas and e.pas():
        pas -= 1
    return DepotCatalogue(base)


def statuts(base):
    return {l[0]: (l[1], l[2]) for l in base.connexion.execute("SELECT titre, statut, motif FROM article")}


# Exploration complète
# ----------------------------------------------------------------------


def test_exploration_complete(monde, base):
    depot = explorer(base)
    s = statuts(base)
    for titre in ("Asthme", "Rougeole", "Neurologie", "Cardiologie", "Endonèvre", "Logo simulé"):
        assert s[titre] == ("valide", None), titre
    assert s["Sigmund Freud"] == ("rejete", "personne")
    assert s["American Heart Association"] == ("rejete", "organisation")
    assert s["Institut Guttmann"] == ("rejete", "organisation")
    assert s["Fondation ARSEP pour la recherche sur la sclérose en plaques"] == ("rejete", "organisation")
    assert s["FROG (format)"] == ("rejete", "non_medical")
    assert s["Effet Mozart"] == ("a_revoir", "wikipedia_seul")
    assert s["Syndrome simulé"] == ("a_revoir", "wikidata_seul")
    assert s["Homonymie simulée"] == ("rejete", "homonymie")
    assert s["Ancien titre"] == ("rejete", "redirection")
    assert s["Liste de maladies simulée"] == ("rejete", "liste")
    assert s["Suisse simulée"] == ("rejete", "lieu")
    assert s["Maladie du chien simulée"] == ("rejete", "veterinaire")
    # Catégories
    c = dict(map(tuple, base.connexion.execute("SELECT titre, coalesce(motif, statut) FROM categorie")))
    assert c["Catégorie:Encore plus loin"] == "sans_rendement" and "Jamais lu" not in s
    assert c["Catégorie:Maladie animale"] == "veterinaire"
    assert c["Catégorie:Mort d'une maladie"] == "personne"
    assert c["Catégorie:Association ou organisme lié à une maladie"] == "organisation"
    assert c["Catégorie:Trouble simulé du sommeil"] == "exploree"
    assert s["Trouvé par une catégorie connexe"] == ("valide", None)
    chiffres = depot.statistiques()
    assert chiffres["valides"] == sum(statut == "valide" for statut, _ in s.values()) < len(s)
    assert not {"a_revoir", "rejetes", "decouverts"} & set(chiffres)
    assert chiffres["a_traiter"] == chiffres["categories_restantes"] == 0 and chiffres["terminee_le"]


def test_donnees_conservees(monde, base):
    depot = explorer(base)
    f = depot.fiche(263)
    assert f["titre"] == "Asthme" and f["url"] == "https://fr.wikipedia.org/wiki/Asthme"
    assert f["description"].startswith("maladie") and f["wikidata_id"] == "Q35869"
    assert f["categories"] == ["Catégorie:Asthme"] and f["decouvert_le"]
    assert f["specialites"] == ["pneumologie"]
    assert "CIM-10" in f["preuves"] and "portail Médecine" in f["preuves"]
    assert f["image"]["auteur"] == "Hosse" and f["image"]["licence"] == "CC BY-SA 3.0"
    logo = depot.fiche(9100006)["image"]
    assert logo["etat"] == "refusee" and "marque déposée" in logo["motif"]
    # Les catégories réparties sur deux pages de réponse sont toutes là.
    assert len(depot.fiche(2770)["categories"]) == 4
    # Une seule spécialité principale par article gardé.
    assert not base.connexion.execute(
        "SELECT page_id FROM article a WHERE statut = 'valide' AND 1 <> (SELECT count(*)"
        " FROM article_specialite s WHERE s.page_id = a.page_id AND principale = 1)").fetchall()
    # Des articles écartés, rien d'autre que le verdict.
    for table in ("article_specialite", "image", "extrait", "consultation", "rarete"):
        assert not base.connexion.execute(
            f"SELECT 1 FROM {table} JOIN article USING(page_id) WHERE statut <> 'valide'").fetchall(), table


def test_pagination_et_reprise_a_chaque_pas(monde, tmp_path):
    """Arrêt brutal après chaque étape : même résultat, aucune page redemandée."""
    monde.page_max = 3
    attendu = BaseCatalogue(tmp_path / "a").ouvrir()
    explorer(attendu)
    monde.journal.clear()
    pas = 0
    while True:
        b = BaseCatalogue(tmp_path / "b").ouvrir()
        e = Explorateur(DepotCatalogue(b), client(), threading.Event(), {})
        continuer = e.pas()
        if not continuer:
            break
        b.fermer()
        pas += 1
    assert pas > 20 and statuts(b) == statuts(attendu)
    demandes = [(r["cmpageid"], r.get("cmcontinue")) for r in monde.journal if r.get("list") == "categorymembers"]
    assert len(demandes) == len(set(demandes))
    assert any(suite for _, suite in demandes)
    classement = "SELECT * FROM article_specialite ORDER BY 1, 2"
    assert list(map(tuple, b.connexion.execute(classement))) == list(map(tuple, attendu.connexion.execute(classement)))


def test_coupure_pendant_l_ecriture(monde, base, monkeypatch):
    explorer(base, pas=2)
    depot = DepotCatalogue(base)
    avant = list(base.connexion.iterdump())
    monkeypatch.setattr(DepotCatalogue, "_classer", lambda *_: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        explorer(base)
    apres = [l for l in base.connexion.execute("SELECT count(*) FROM article WHERE a_traiter = 0")]
    assert apres[0][0] == 0 and avant  # rien n'a été enregistré à moitié
    monkeypatch.undo()
    assert depot.nombre_a_traiter() > 0


def test_arret_demande_pendant_une_requete(monde, base):
    explorer(base, pas=2)
    arret = threading.Event()
    e = Explorateur(DepotCatalogue(base), client(), arret, {})
    monde.delai = 0.3
    threading.Timer(0.1, arret.set).start()
    avant = list(base.connexion.iterdump())
    with pytest.raises(Interrompu):
        e.pas()
    assert list(base.connexion.iterdump()) == avant


# Doublons, renommages, mise à jour
# ----------------------------------------------------------------------


def test_mise_a_jour(monde, base):
    explorer(base)
    nombre = len(statuts(base))
    monde.pages[263]["titre"] = "Asthme bronchique"
    del monde.pages[106373]  # supprimé
    for c in monde.categories.values():
        if 106373 in c["membres"]:
            c["membres"].remove(106373)
    monde.pages[136577]["info"]["redirect"] = True  # fusionné
    monde.article(9400000, "Nouvelle maladie", [99387], "Q9400", ["Médecine"], ["Q12136"])
    depot = DepotCatalogue(base)
    depot.tout_reverifier()
    # Rien ne disparaît pendant la mise à jour.
    assert depot.fiche(263)["statut"] == "valide" and depot.statistiques()["terminee_le"] is None
    explorer(base)
    s = statuts(base)
    assert len(s) == nombre + 1 and s["Nouvelle maladie"][0] == "valide"
    assert "Asthme" not in s and depot.fiche(263)["titre"] == "Asthme bronchique"
    assert s["Cardiologie"] == ("rejete", "supprime")
    assert s["Neurologie"] == ("rejete", "redirection")


def test_identifiants_uniques(monde, base):
    explorer(base)
    assert base.connexion.execute("SELECT count(*) = count(DISTINCT page_id) FROM article").fetchone()[0]
    lues = [r["pageids"] for r in monde.journal if "pageids" in r and "info" in r["prop"] and "clcontinue" not in r]
    identifiants = [i for l in lues for i in l.split("|")]
    assert len(identifiants) == len(set(identifiants))  # aucun article demandé deux fois


def test_avis_prioritaire_et_annulable(monde, base):
    avis = {12411868: "medical", 263: "hors_sujet", 9100003: "medical"}
    depot = explorer(base, avis)
    assert depot.fiche(12411868)["statut"] == "valide"
    assert depot.fiche(263)["motif"] == "avis"
    assert depot.fiche(9100003)["motif"] == "redirection"  # une redirection reste exclue
    depot.appliquer_avis(263, None)
    depot.noter(terminee_le=None)
    explorer(base)
    assert depot.fiche(263)["statut"] == "valide"


# Consultation
# ----------------------------------------------------------------------


def test_recherche(monde, base):
    depot = explorer(base)
    assert cle("Œdème du Cœur") == "oedeme du coeur"
    chercher = lambda *a: [x["titre"] for x in depot.chercher(*a)[1]]  # noqa: E731
    assert chercher("ENDONEVRE", None, 0) == ["Endonèvre"]
    assert chercher("freud", None, 0) == [] and chercher("mozart", None, 0) == []  # rejeté, à revoir
    assert chercher("", "pneumologie", 0) == ["Asthme"]
    assert chercher("100%", None, 0) == [] and chercher("_", None, 0) == []


def test_fiche_puis_hors_connexion(monde, base, tmp_path):
    depot = explorer(base)
    dossier = tmp_path / "images"
    fiche = depot.fiche(98465)
    besoins = consultation.manque(fiche, dossier)
    assert besoins == {"extrait": True, "image": True}
    r = consultation.telecharger(client(), fiche, besoins, dossier)
    assert r["erreur"] is None and "sujet médical" in r["extrait"][0]
    depot.enregistrer_extrait(98465, *r["extrait"])
    nom = consultation.locale(fiche["image"], dossier)
    assert (dossier / nom).read_bytes().startswith(b"\x89PNG")
    monde.pannes = [(500, {})] * 50
    fiche = depot.fiche(98465)
    assert consultation.manque(fiche, dossier) == {"extrait": False, "image": False}
    assert fiche["extrait"]["texte"]
    # Une autre fiche, hors connexion : une erreur claire, rien d'enregistré.
    autre = depot.fiche(263)
    r = consultation.telecharger(client(), autre, consultation.manque(autre, dossier), dossier)
    assert r["erreur"] and r["extrait"] is None and consultation.locale(autre["image"], dossier) is None
    # Une image refusée n'est jamais téléchargée.
    logo = depot.fiche(9100006)
    assert consultation.manque(logo, dossier)["image"] is False


def test_cache_d_images_limite(tmp_path, monkeypatch):
    monkeypatch.setattr(consultation, "CACHE_MAX", 25)
    for i in range(5):
        consultation._ranger(bytes([i]) * 10, "image/png", f"i{i}", tmp_path, frozenset({"i0"}))
        time.sleep(0.01)
    # Les deux dernières, plus celle d'une carte obtenue.
    assert sorted(f.stem for f in tmp_path.iterdir()) == ["i0", "i3", "i4"]
    with pytest.raises(ErreurReseau):
        consultation._ranger(b"<svg/>", "image/svg+xml", "x", tmp_path, frozenset())


# Réseau
# ----------------------------------------------------------------------


@pytest.mark.parametrize("verrou", [True, False])
def test_huit_fils_mais_une_seule_requete(monde, verrou):
    """Serveur lent, débit libre : seul le verrou empêche le chevauchement. Sans lui, on doit le voir."""
    c = client()
    if not verrou:
        c._verrou = contextlib.nullcontext()
    monde.delai = 0.05
    fils = [threading.Thread(target=requetes.membres, args=(c, 99377, None, None)) for _ in range(8)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    assert (monde.maximum == 1) is verrou


def test_identification_debit_et_une_requete_a_la_fois(monde):
    c = client(requetes_minute=600)  # une toutes les 100 ms
    fils = [threading.Thread(target=requetes.membres, args=(c, 99377, None, None)) for _ in range(6)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    heures = sorted(r["heure"] for r in monde.journal)
    assert monde.maximum == 1 and heures[-1] - heures[0] >= 0.45
    assert monde.journal[0]["ua"].startswith("MediWiki/0.3.0 (https://github.com/exemple/MediWiki) python-requests/")
    assert monde.journal[0]["maxlag"] == "5"


def test_429_et_retry_after(monde):
    monde.pannes = [(429, {"Retry-After": "1"})]
    c = client()
    debut = time.monotonic()
    assert requetes.membres(c, 99377, None, threading.Event()).articles
    assert time.monotonic() - debut >= 1 and len(monde.journal) == 2
    # Devant l'écran, on n'attend pas : message immédiat, et aucune requête pendant la pause.
    monde.pannes = [(429, {"Retry-After": "30"})]
    for _ in range(2):
        with pytest.raises(Ralenti, match="attendre"):
            requetes.extrait(c, 263)
    assert len(monde.journal) == 3 and c.attente_restante() > 25


def test_maxlag_et_pannes_passageres(monde):
    monde.maxlag = 1
    monde.pannes = [(503, {}), (500, {})]
    assert requetes.membres(client(), 99377, None, threading.Event()).articles
    monde.pannes = [(500, {})] * 5
    with pytest.raises(ErreurReseau):
        requetes.membres(client(), 99377, None, threading.Event())


def test_lire_retry_after():
    assert lire_retry_after("12") == 12 and lire_retry_after(None) is None and lire_retry_after("x") is None
    assert 50 < lire_retry_after(formatdate(time.time() + 60, usegmt=True)) <= 60


def test_delai_depasse_reseau_coupe_et_desactive(monde, monkeypatch):
    monde.delai = 1.5
    with pytest.raises(ErreurReseau, match="injoignable"):
        requetes.extrait(client(delai=1), 263)
    with pytest.raises(ErreurReseau, match="désactivé"):
        requetes.extrait(client(actif=False), 263)
    monkeypatch.setattr(reseau, "WIKIPEDIA", "http://127.0.0.1:9/")
    with pytest.raises(ErreurReseau, match="injoignable"):
        requetes.extrait(client(), 263)


def test_images_seulement_depuis_wikimedia():
    c = Client("x", lambda: RAPIDE)
    for adresse in ("http://upload.wikimedia.org/a", "https://exemple.org/a.jpg", "https://wikimedia.org.exemple.com/a", "file:///etc/passwd"):
        with pytest.raises(ErreurReseau, match="inattendue"):
            c.image(adresse)


# Arrière-plan
# ----------------------------------------------------------------------


def attendre(condition, delai=10):
    fin = time.monotonic() + delai
    while not condition():
        assert time.monotonic() < fin
        time.sleep(0.01)


def test_arriere_plan_pause_coupure_et_reprise(monde, base):
    x = Exploration(base.dossier, client(), {}, logging.getLogger("t"), attentes=(0.05,))
    depot = DepotCatalogue(base)
    monde.delai = 0.02
    x.demarrer()
    x.demarrer()  # sans effet
    attendre(lambda: depot.statistiques()["valides"])
    x.arreter()
    assert not x.active
    gel = depot.statistiques()
    time.sleep(0.2)
    assert depot.statistiques() == gel
    monde.pannes = [(500, {})] * 12  # coupure plus longue que les essais d'une requête
    x.demarrer()
    attendre(lambda: x.etat()["probleme"])
    assert "Nouvel essai automatique" in x.etat()["probleme"]
    attendre(lambda: depot.statistiques()["terminee_le"], 30)
    attendre(lambda: not x.active)
    assert x.etat()["probleme"] is None and statuts(base)["Asthme"][0] == "valide"


def test_image_sans_auteur_ni_licence(monde, base):
    """Panne vue en vrai : MediaWiki envoie alors une liste vide."""
    depot = explorer(base)
    image = depot.fiche(106373)["image"]
    assert image["etat"] == "refusee" and image["motif"] == "Licence non indiquée"
    assert depot.statistiques()["terminee_le"]
    # Les anciennes versions des fichiers ne sont pas demandées.
    assert not any("iistart" in r for r in monde.journal)


def test_une_tache_en_panne_n_arrete_pas_l_autre(monde, base, monkeypatch):
    from mediwiki.catalogue.consultations import Mesureur

    x = Exploration(base.dossier, client(), {}, logging.getLogger("t"), attentes=(0.05,))
    monkeypatch.setattr(Mesureur, "_renommages", lambda *_: [][1])
    x.demarrer()
    attendre(lambda: not x.active, 30)
    probleme = x.etat()["probleme"]
    assert "La mesure des consultations est suspendue" in probleme and "IndexError" in probleme
    assert DepotCatalogue(base).statistiques()["terminee_le"]  # l'exploration est allée au bout


def test_catalogue_abime_reconstruit(tmp_path):
    b = BaseCatalogue(tmp_path).ouvrir()
    b.fermer()
    b.chemin.write_bytes(b"abime" * 2000)
    b.ouvrir()
    assert DepotCatalogue(b).statistiques()["valides"] == 0
    assert list(tmp_path.glob("catalogue-endommage-*.db"))
    b.fermer()


# Règles
# ----------------------------------------------------------------------


@pytest.mark.parametrize("titre, attendu", [
    ("Maladie en neurologie", None), ("Maladie par organe", None), ("Syndrome", None), ("Anatomie du cou", None),
    ("Classification CIM-10", None), ("Urgence médicale", None), ("Terme médical", None), ("Laboratoire de biologie médicale", None),
    ("Loi française relative à la santé", "loi"), ("Loi de Mendel", None), ("Essai clinique", None), ("Droit de la santé", "loi"), ("Infirmier français", "personne"), ("Médecine par pays", "pays"), ("Maladie de fiction", "oeuvre"),
    ("Médecin français", "personne"), ("Histoire de la médecine", "histoire"), ("Hôpital français", "organisation"), ("Hôpital en France", "pays"),
    ("Médecine non conventionnelle", "non_conventionnelle"), ("Médecine vétérinaire", "veterinaire"),
    ("Liste de maladies", "liste"), ("Assurance maladie", "societe"), ("Membre inférieur", None), ("Membre de la Royal Society", "personne"),
    ("Muscle du membre supérieur", None), ("Code génétique", None), ("Traitement médical", None),
])
def test_branches(titre, attendu):
    assert validateur.branche_exclue("Catégorie:" + titre) == attendu


def test_une_seule_preuve_ne_suffit_pas():
    portail = {regles.PORTAILS[0]}
    vide = Entite(frozenset(), frozenset(), frozenset())
    assert validateur.juger(portail, vide).statut == "a_revoir"
    assert validateur.juger(set(), vide).statut == "rejete"
    assert validateur.juger(portail, vide._replace(mesh=frozenset({"Z01.542"}))).statut == "a_revoir"
    assert validateur.juger(portail, vide._replace(mesh=frozenset({"C01.925"}))).statut == "valide"
    assert validateur.juger(portail, vide._replace(proprietes=frozenset({"P1995"}))).statut == "a_revoir"
    assert validateur.juger(portail, vide._replace(proprietes=frozenset({"P1995", "P2892"}))).statut == "valide"


@pytest.mark.parametrize("licence, admise", [
    ("Public domain", True), ("CC0", True), ("CC BY 4.0", True), ("CC BY-SA 3.0", True), ("CC BY-SA 3.0 de", True),
    ("GFDL", True), ("marque déposée", False), ("CC BY-NC 2.0", False), ("CC BY-NC-SA 4.0", False), ("CC BY-ND 4.0", False), ("Fair use", False), ("", False),
])
def test_licences(licence, admise):
    image = {"licence": licence, "url": "u", "source_url": "s", "auteur": "Anne"}
    assert (licences.examiner(image) is None) is admise


def test_auteur_obligatoire():
    image = {"licence": "CC BY 4.0", "url": "u", "source_url": "s", "auteur": ""}
    assert licences.examiner(image) == "Auteur non indiqué"
    assert licences.examiner(image | {"licence": "Public domain"}) is None


def test_specialites_boucle_et_distance():
    titres = {1: "Catégorie:Neurologie", 2: "Catégorie:Épilepsie", 3: "Catégorie:Cardiologie", 4: "Catégorie:X"}
    d = specialites.distances(titres, {1: [2], 2: [1, 4], 3: [4]})
    assert d[2]["neurologie"] == 1 and d[4] == {"neurologie": 2, "cardiologie": 1}
    assert specialites.classer([d[4]]) == [("cardiologie", True), ("neurologie", False)]
    assert specialites.classer([]) == [("non_classe", True)]


# Échantillon réel : les 49 premiers articles de « Catégorie:Neurologie », avec leurs
# portails et leurs références Wikidata relevés le 23/12/2026.
# titre : (portails, preuve Wikidata, statut attendu)
NEUROLOGIE = {
    "Neurologie": ("MN", {"p31": "Q930752"}, "valide"), "Glycorachie": ("MN", {}, "a_revoir"),
    "Négligence spatiale unilatérale": ("MN", {"prop": "P494"}, "valide"), "Épileptologie": ("MN", {"p31": "Q930752"}, "valide"),
    "Neurite": ("N", {"prop": "P1402"}, "valide"), "Neuro-ingénierie": ("N", {}, "a_revoir"), "Battement binaural": ("MN", {}, "a_revoir"),
    "Neurologie comportementale": ("N", {"p31": "Q930752"}, "valide"), "Neuroimmunologie": ("N", {"p31": "Q930752"}, "valide"),
    "Neuroaid": ("M", {}, "a_revoir"), "Facteur neurotrophe": ("M", {}, "a_revoir"),
    "Facteur neurotrophe dérivé de la glie": ("MN", {"prop": "P352"}, "valide"), "Neurodiversité": ("MN", {}, "a_revoir"),
    "Angiopathie amyloïde cérébrale": ("M", {"p31": "Q12136"}, "valide"), "Institut Guttmann": ("M", {"prop": "P625"}, "rejete"),
    "Neuromodulation cérébrale": ("MN", {}, "a_revoir"), "Céphalée provoquée par le froid": ("M", {"prop": "P494"}, "valide"),
    "Coordination œil-main": ("", {}, "rejete"), "Désafférentation": ("MN", {}, "a_revoir"), "Neurotypique": ("N", {}, "a_revoir"),
    "Fondation ARSEP": ("M", {"p31": "Q157031"}, "rejete"), "Débit sanguin cérébral": ("M", {}, "a_revoir"),
    "Cellule de grille": ("N", {"mesh": "A08.675.324"}, "valide"), "Adipsie": ("N", {"p31": "Q169872"}, "valide"),
    "Atteintes neurologiques post-AVC": ("M", {}, "a_revoir"), "Neurotechnologie": ("MN", {}, "a_revoir"), "Champ de vue": ("", {}, "rejete"),
    "L'Erreur de Descartes": ("N", {"p31": "Q7725634"}, "rejete"), "Myotome": ("AN", {"prop": "P1402"}, "valide"),
    "Neuroatypie": ("N", {}, "a_revoir"), "Effet Mozart": ("M", {}, "a_revoir"),
    "Bande oligoclonale": ("MN", {"mesh": "D12.776.124.486.485.114.715"}, "valide"), "FROG (format)": ("", {}, "rejete"),
    "Endonèvre": ("A", {"prop": "P1323"}, "valide"), "Neuroprotection": ("MN", {"mesh": "G11.561.645"}, "valide"),
    "Compression intrapartum de la tête du fœtus": ("M", {}, "a_revoir"), "Neuro-oncologie": ("M", {}, "a_revoir"),
    "Oligodendrogliome anaplasique": ("M", {"prop": "P699"}, "valide"), "Allochirie": ("MN", {}, "a_revoir"),
    "Fascicule longitudinal supérieur": ("A", {"prop": "P1323"}, "valide"), "Dissociation (neuropsychologie)": ("MN", {}, "a_revoir"),
    "Neuroinflammation": ("N", {"prop": "P699"}, "valide"), "Complexe K": ("N", {}, "a_revoir"), "Hyperphantasie": ("N", {}, "a_revoir"),
    "Bradyphémie": ("MN", {}, "a_revoir"), "Centre Jean Abadie": ("MN", {"prop": "P625"}, "rejete"),
    "Microcéphalie primaire autosomique récessive": ("M", {"p31": "Q112193867"}, "valide"),
    "Maladie d'Alpers": ("M", {"p31": "Q112193867"}, "valide"), "Neuropelvéologie": ("M", {"p31": "Q930752"}, "valide"),
}


def test_echantillon_reel_de_neurologie():
    noms = {"M": "Médecine", "N": "Neurosciences", "A": "Anatomie"}
    comptes: dict[str, int] = {}
    for titre, (portails, p, attendu) in NEUROLOGIE.items():
        entite = Entite(*(frozenset({p[c]} if c in p else ()) for c in ("p31", "prop", "mesh")))
        verdict = validateur.juger({f"Catégorie:Portail:{noms[x]}/Articles liés" for x in portails}, entite)
        assert verdict.statut == attendu, titre
        comptes[attendu] = comptes.get(attendu, 0) + 1
    assert comptes == {"valide": 21, "a_revoir": 21, "rejete": 7}
