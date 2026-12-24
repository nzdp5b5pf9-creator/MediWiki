"""Extension de test : pilote un vrai Anki, puis écrit un rapport JSON.

Copiée dans addons21 par test_anki_reel.py. Elle n'est jamais livrée.
"""

import json
import os
import traceback

import aqt
from aqt import gui_hooks
from aqt.qt import QTimer

SCENARIO = os.environ["MW_SCENARIO"]
SORTIE = os.environ["MW_SORTIE"]
PAQUET = os.environ.get("MW_DOSSIER", "mediwiki")  # un numéro quand l'add-on vient d'AnkiWeb
# Les scénarios écrits en français partent d'une collection française.
# Si l'extension n'est pas installée, ne pas importer celle du dossier de travail.
_profil = os.path.join(os.path.dirname(os.path.dirname(__file__)), PAQUET, "anki_adapter", "profil.py")
if "MW_LANGUE_LIVREE" not in os.environ and os.path.exists(_profil):
    import importlib as _importlib

    _importlib.import_module(PAQUET + ".anki_adapter.profil").LANGUE_INITIALE = "fr"
rapport = {"etapes": [], "consoles": []}


def mediwiki():
    import importlib

    return importlib.import_module(PAQUET + ".anki_adapter.profil")


def noter(nom, valeur=True):
    rapport["etapes"].append([nom, valeur])


def fenetre():
    return aqt.dialogs.getInstance("MediWiki")


def js(code):
    """Exécute du JavaScript et attend le résultat, sans bloquer Qt."""
    recu = []
    fenetre().web.evalWithCallback(code, recu.append)
    while not recu:
        yield 30
    return recu[0]


def image(nom):
    yield 350
    fenetre().grab().save(os.path.join(SORTIE, nom + ".png"))


def premier():
    menus = [a.text() for a in aqt.mw.form.menubar.actions()]
    noter("menus", menus)
    noter("lien_barre", "MediWiki" in (yield from js_principal("document.body.innerText")))
    session = mediwiki().session
    noter("base_ouverte", session.base.ouverte)
    noter("aucune_fenetre_au_demarrage", fenetre() is None)
    # Ouverture par le vrai lien de la barre d'outils.
    aqt.mw.toolbar.web.eval("document.getElementById('mediwiki').click()")
    while fenetre() is None:
        yield 30
    yield 700
    noter("fond", (yield from js("getComputedStyle(document.body).backgroundColor")))
    noter("onglets", (yield from js("[...document.querySelectorAll('[role=tab]')].map(e=>e.textContent)")))
    for vue in ("accueil", "collection", "boosters", "catalogue", "statistiques", "parametres"):
        yield from js(f"document.querySelector('[data-vue={vue}]').click()")
        visibles = yield from js("[...document.querySelectorAll('.vue:not([hidden])')].map(e=>e.id)")
        noter("vue_" + vue, visibles)
        noter("gravure_" + vue, (yield from js("new Promise(r => { const u = getComputedStyle(document.querySelector('#gravure')).backgroundImage.slice(5, -2); const i = new Image(); i.onload = () => window._g = [u.split('/').pop(), i.naturalWidth]; i.onerror = () => window._g = [u, 0]; i.src = u; }) && 1")))
        yield 300
        rapport["etapes"][-1][1] = yield from js("window._g")
        yield from image(vue)
        taille = fenetre().size()
        fenetre().resize(1600, 950)
        yield from image(vue + "_large")
        fenetre().resize(taille)
    yield from js("document.querySelector('[data-vue=accueil]').click()")
    yield 400
    noter("fiche", (yield from js("document.querySelector('#vue-accueil dl').textContent")))
    # Réglage refusé, puis accepté, par le vrai formulaire.
    for valeur in (29, 120):
        yield from js(
            f"document.forms.formulaire.reponses_par_booster.value={valeur};"
            "document.forms.formulaire.animations.checked=false;"
            "document.querySelector('#formulaire [type=submit]').click()"
        )
        yield 400
        noter(f"retour_{valeur}", (yield from js("document.querySelector('#retour').textContent")))
        if valeur == 29:
            yield from image("reglage_refuse")
    # Une seule fenêtre, même après plusieurs ouvertures.
    une = fenetre()
    aqt.dialogs.open("MediWiki", aqt.mw, "collection")
    noter("fenetre_unique", fenetre() is une)
    une.resize(680, 700)
    yield from image("etroite")
    une.close()
    yield 200
    noter("fermee", fenetre() is None)
    noter("anki_utilisable", aqt.mw.isEnabled() and aqt.mw.col is not None)
    # Réouverture, puis Anki se ferme avec la fenêtre encore ouverte.
    aqt.dialogs.open("MediWiki", aqt.mw, "accueil")
    yield 400
    noter("rouverte", fenetre() is not None)


def redemarrage():
    noter("parametres", mediwiki().session.parametres.tous())
    aqt.dialogs.open("MediWiki", aqt.mw, "parametres")
    yield 700
    noter("champ", (yield from js("document.forms.formulaire.reponses_par_booster.value")))
    noter("seuil_affiche", (yield from js("document.querySelector('#vue-boosters [data-champ=seuil]').textContent")))
    # Révision normale pendant que MediWiki est ouvert.
    col = aqt.mw.col
    note = col.new_note(col.models.by_name("Basic") or col.models.all()[0])
    note.fields[0] = "q"
    note.fields[1] = "r"
    col.add_note(note, 1)
    col.decks.select(1)
    aqt.mw.moveToState("review")
    yield 900
    aqt.mw.reviewer._showAnswer()
    yield 300
    aqt.mw.reviewer._answerCard(3)
    yield 500
    noter("revision_native", col.db.scalar("select count() from revlog"))
    aqt.mw.undo()
    yield 500
    noter("annulation_native", col.db.scalar("select count() from revlog"))
    aqt.mw.moveToState("deckBrowser")
    # Changement de profil.
    premier_dossier = str(mediwiki().session.dossier)
    fini = []
    aqt.mw.unloadProfile(lambda: fini.append(1))
    while not fini:
        yield 50
    noter("fenetre_fermee_avec_profil", fenetre() is None)
    noter("session_fermee", mediwiki().session is None)
    aqt.mw.pm.load("Second")
    aqt.mw.loadProfile()
    yield 500
    session = mediwiki().session
    noter("autre_dossier", str(session.dossier) != premier_dossier)
    noter("autre_profil_par_defaut", session.parametres.tous()["reponses_par_booster"])


def corrompue():
    session = mediwiki().session
    noter("erreur", str(session.erreur))
    aqt.dialogs.open("MediWiki", aqt.mw, "accueil")
    yield 700
    noter("alerte", (yield from js("!document.querySelector('#alerte').hidden")))
    noter("bouton_restaurer", (yield from js("!document.querySelector('#restaurer').hidden")))
    yield from image("base_abimee")
    yield from js("document.querySelector('#restaurer').click()")
    yield 500
    noter("alerte_apres", (yield from js("!document.querySelector('#alerte').hidden")))
    noter("parametres", session.parametres.tous())


def progression():
    session = mediwiki().session
    e, b = session.compteur.etat(), session.boosters.etat()
    return [e["total"], e["avancement"], b["disponibles"], b["ouverts"]]


def cartes(nombre):
    col = aqt.mw.col
    modele = col.models.by_name("Basique") or col.models.all()[0]
    for i in range(nombre):
        note = col.new_note(modele)
        note.fields[0], note.fields[1] = f"q{i}", "r"
        col.add_note(note, 1)
    conf = col.decks.config_dict_for_deck_id(1)
    conf["new"]["perDay"] = 9999
    conf["new"]["delays"] = []
    col.decks.update_config(conf)


def repondre(nombre, note=4):
    """Répond avec le vrai écran de révision."""
    revue = aqt.mw.reviewer
    if aqt.mw.state != "review":
        aqt.mw.moveToState("review")
        yield 300
    # Anki le fait quand sa fenêtre reprend le focus, absent sans écran.
    revue.refresh_if_needed()
    # Un humain ne répond pas avant que la page d'Anki soit chargée.
    for vue, fonction in ((aqt.mw.web, "_showAnswer"), (aqt.mw.bottomWeb, "showAnswer")):
        pret = [False]
        while not pret[-1]:
            assert len(pret) < 200, (fonction, revue.state, aqt.mw.state, progression(), aqt.mw.col.sched.counts(), aqt.mw.col.decks.current()["name"], [str(w) for w in aqt.mw.app.topLevelWidgets() if w.isVisible()])
            vue.page().runJavaScript(f"typeof {fonction} === 'function'", pret.append)
            yield 30
    for _ in range(nombre):
        patience = 1000
        while revue.state != "question":
            patience -= 1
            assert patience, (revue.state, aqt.mw.state, len(revue._answeredIds), aqt.mw.col.sched.counts(), [str(w) for w in aqt.mw.app.topLevelWidgets() if w.isVisible()], aqt.mw.progress.busy())
            yield 5
        precedente = len(revue._answeredIds)
        revue._showAnswer()
        revue._answerCard(note)
        patience = 1000
        while len(revue._answeredIds) == precedente:
            patience -= 1
            assert patience, ("réponse", revue.state, aqt.mw.state, len(revue._answeredIds), [str(w) for w in aqt.mw.app.topLevelWidgets() if w.isVisible()], aqt.mw.progress.busy())
            yield 5
    yield 50


def revisions():
    col = aqt.mw.col
    cartes(130)
    noter("depart", progression())
    yield from repondre(75)
    noter("a75", progression())
    aqt.dialogs.open("MediWiki", aqt.mw, "accueil")
    yield 600
    noter("texte75", (yield from js("document.querySelector('.progres[data-booster] .compte').textContent")))
    noter("barre75", (yield from js("document.querySelector('.progres[data-booster] i').style.width")))
    yield from image("accueil_75")
    yield from repondre(24)
    noter("a99", progression())
    yield 200
    noter("texte99", (yield from js("document.querySelector('.progres[data-booster] .compte').textContent")))
    yield from repondre(1)
    noter("a100", progression())
    aqt.mw.undo()
    yield 400
    noter("annulee", progression())
    aqt.mw.redo()
    yield 400
    noter("retablie", progression())
    aqt.mw.undo()
    yield 400
    yield from repondre(1)
    noter("repondue_a_nouveau", progression())
    # Ce qui n'est pas une réponse.
    cid = col.find_cards("is:review")[0]
    col.sched.set_due_date([cid], "3")
    col.sched.schedule_cards_as_new([cid])
    col.remove_notes([col.get_card(col.find_cards("is:review")[1]).nid])
    # Paquet filtré sans replanification, puis avec.
    for replanifier in (False, True):
        paquet = col.sched.get_or_create_filtered_deck(0)
        paquet.name = f"filtre{replanifier}"
        paquet.config.reschedule = replanifier
        paquet.config.search_terms[0].search = "is:review -is:due"
        paquet.config.search_terms[0].limit = 2
        did = col.sched.add_or_update_filtered_deck(paquet).id
        aqt.mw.moveToState("deckBrowser")
        yield 700
        col.decks.select(did)
        yield from repondre(1, 3)
        noter(f"filtre_{replanifier}", progression())
        noter(f"revlog_{replanifier}", col.db.first("select type, factor > 0 from revlog order by id desc limit 1"))
        aqt.mw.moveToState("deckBrowser")
        yield 700
        col.sched.empty_filtered_deck(did)
    # Paquet étranger avec son historique.
    from anki.collection import ImportAnkiPackageOptions, ImportAnkiPackageRequest
    from aqt.operations import CollectionOp

    demande = ImportAnkiPackageRequest(
        package_path=os.environ["MW_PAQUET"],
        options=ImportAnkiPackageOptions(with_scheduling=True),
    )
    CollectionOp(aqt.mw, lambda c: c.import_anki_package(demande)).run_in_background()
    yield 800
    noter("import", progression())
    noter("quarantaine", mediwiki().session.compteur.quarantaine()[0]["nombre"])
    yield from js("MediWiki.montrer('accueil')")
    noter("avis", (yield from js("document.querySelector('#quarantaine').innerText")))
    yield from image("quarantaine")
    yield from js("[...document.querySelectorAll('#lots button')][1].click()")
    yield 400
    noter("refuse", [progression(), mediwiki().session.compteur.quarantaine()])


def clic(selecteur):
    yield from js(f"document.querySelector({json.dumps(selecteur)}).click()")
    yield 300


def boosters():
    noter("apres_redemarrage", progression())
    aqt.dialogs.open("MediWiki", aqt.mw, "boosters")
    yield 600
    # Sans classement, pas de vraies cartes : le booster reste en réserve.
    noter("empechement", (yield from texte(".comptoir[data-booster]")))
    yield from image("boosters")
    noter("refus", (yield from js_attendre("mediwiki:ouvrir:null")))
    noter("toujours_la", progression())
    session = mediwiki().session
    noter("collection_vide", session.cartes.nombre_visibles())
    # Probabilités fixes : plus aucun champ, et la demande n'existe plus.
    noter("proba", [(yield from js("document.querySelectorAll('#vue-parametres input[name^=p]').length")),
                    (yield from js_attendre('mediwiki:probabilites:{"valeurs":[0,0,0,0,0,100]}')), session.cartes.chances()])
    yield from js("MediWiki.montrer('parametres')")
    # Mode développeur.
    noter("dev_cache", (yield from js("document.querySelector('#bouton-developpeur').hidden")))
    noter("simulation", (yield from js_attendre("mediwiki:essai_simuler:{\"nombre\":500}")))
    session.parametres.modifier({"mode_developpeur": True})
    session.reglages_modifies()
    yield from js("MediWiki.actualiser()")
    yield 400
    yield from clic("#bouton-developpeur")
    yield 500
    noter("dev_texte", (yield from texte("#developpeur-texte")))
    yield from image("developpeur")
    session.parametres.modifier({"mode_developpeur": False})
    session.reglages_modifies()
    yield from js("MediWiki.actualiser()")
    yield 400
    noter("dev_ferme", (yield from js("[document.querySelector('#bouton-developpeur').hidden, document.querySelector('#vue-parametres').hidden]")))
    # Animations désactivées.
    session.parametres.modifier({"animations": False})
    yield from js("MediWiki.actualiser()")
    yield 300
    noter("sans_animation", (yield from js(
        "[document.body.classList.contains('anime'), getComputedStyle(document.querySelector('.barre i')).transitionDuration]")))


NOMS = "[...document.querySelectorAll('{} .fiche-carte .nom')].map(e=>e.textContent)"
IMAGES = "[...document.querySelectorAll('{} .fiche-carte img')].filter(i=>i.naturalWidth>0).length"


def debloquer(session):
    """Des boosters sans révisions, écrits directement dans la base du test."""
    with session.base.transaction() as c:
        c.execute("INSERT INTO deblocage(numero,origine,reponses,debloque_le)"
                  " SELECT coalesce(max(numero),0)+1,'manuel',0,datetime('now') FROM deblocage")


def cartes_reelles():
    """Vraies cartes : tirage, collection, fiche, hors connexion, actualisation des raretés."""
    session = mediwiki().session
    session.parametres.modifier({"reseau_actif": True})
    session.reglages_modifies()
    for _ in range(2):
        debloquer(session)
    aqt.dialogs.open("MediWiki", aqt.mw, "collection")
    yield 700
    noter("collection_vide", (yield from texte("#vue-collection article")))
    yield from js("MediWiki.montrer('catalogue')")
    yield 3500
    noter("chiffres", (yield from texte("#chiffres")))
    noter("galerie", [len((yield from js(NOMS.format("#articles-cartes")))), (yield from js(IMAGES.format("#articles-cartes")))])
    fenetre().resize(1100, 900)
    yield from image("catalogue_cartes")
    yield from js("document.querySelector('#articles-cartes').scrollIntoView(); 1")
    yield from image("galerie")
    yield from js("const n=document.querySelector('#recherche').elements.niveau; n.value='6'; n.dispatchEvent(new Event('input',{bubbles:true})); 1")
    yield 700
    noter("mythiques", (yield from js("[...document.querySelectorAll('#articles-cartes .rarete')].map(e=>e.textContent)")))
    # Booster.
    yield from js("MediWiki.montrer('boosters')")
    yield 200
    yield from image("boosters")
    yield from clic(".comptoir[data-booster] .bouton")
    yield from clic(".paquet")
    yield 1500
    tirees = [i for _, i, _ in session.cartes.booster(session.cartes.en_cours())["positions"]]
    titres = [session.fiche(i, True)["titre"] for i in tirees]
    page = yield from js("document.querySelector('#table').innerHTML")
    noter("secret", not any(t in page for t in titres))
    noter("collection_avant", session.cartes.nombre_visibles())
    yield from clic("#table .carte:nth-child(3)")
    yield 700
    noter("une", [session.cartes.nombre_visibles(), (yield from js(NOMS.format("#table")))])
    noter("titres", titres)
    yield from image("une_carte")
    # Fermer au milieu, puis reprendre.
    fenetre().close()
    yield 300
    aqt.dialogs.open("MediWiki", aqt.mw, "boosters")
    yield 700
    noter("reprendre", (yield from texte("#vue-boosters .comptoir")))
    yield from clic("#vue-boosters .comptoir .bouton")
    noter("toujours_revelee", (yield from js("document.querySelectorAll('#table .revelee').length")))
    fenetre().resize(1100, 900)
    yield from clic("#tout-reveler")
    while (yield from js("document.querySelector('#recapitulatif').hidden")):
        yield 100
    noter("cinq", (yield from js(NOMS.format("#table"))))
    yield from image("booster_ouvert")
    yield from clic("#table .carte:nth-child(1)")
    yield 1200
    noter("grande", (yield from texte("#article-carte")))
    noter("retour", (yield from texte("#quitter-article")))
    yield from clic("#quitter-article")
    noter("revenu", (yield from texte("#titre-ouverture")))
    yield from js("MediWiki.montrer('collection')")
    yield 900
    noter("collection", sorted((yield from js(NOMS.format("#collection-cartes")))))
    yield from image("collection")
    # Carte sans image, puis carte réelle en grand.
    yield from js("MediWiki.montrer('catalogue')")
    for nom, recherche in (("sans_image", "maladie simulee 0001"), ("rougeole", "rougeole")):
        yield from js(f"const e{nom}=document.querySelector('#recherche').elements; e{nom}.niveau.value=''; e{nom}.texte.value={json.dumps(recherche)}; e{nom}.texte.dispatchEvent(new Event('input',{{bubbles:true}})); 1")
        yield 1200
        yield from clic("#articles-cartes .fiche-carte")
        yield 1300
        noter(nom, (yield from texte("#article-carte")))
        yield from image(nom)
        if nom == "rougeole":
            fenetre().resize(680, 900)
            yield from image("rougeole_etroite")
            fenetre().resize(1100, 900)
        yield from clic("#quitter-article")
    # Un nouveau classement : la collection ne bouge pas, puis change sur demande.
    k = depot().classement()
    avant = session.cartes.raretes()
    depot().enregistrer_classement(k | {"complet": True}, k["seuils"], {i: 7 - n for i, n, _ in depot().candidats()})
    yield from js("MediWiki.montrer('collection')")
    yield 600
    noter("propose", (yield from texte("#raretes-nouvelles")))
    noter("conservees", session.cartes.raretes() == avant)
    yield from clic("#actualiser-raretes")
    noter("actualisees", session.cartes.raretes() == {i: 7 - n for i, n in avant.items()})
    noter("plus_propose", (yield from js("document.querySelector('#raretes-nouvelles').hidden")))
    # Hors connexion et catalogue disparu : la collection reste lisible, images comprises.
    session.parametres.modifier({"reseau_actif": False})
    session.reglages_modifies()
    session.erreur_catalogue = "simulée"
    yield from js("MediWiki.montrer('collection')")
    yield 700
    noter("sans_catalogue", [sorted((yield from js(NOMS.format("#collection-cartes")))), (yield from js(IMAGES.format("#collection-cartes")))])
    session.erreur_catalogue = None


def changer(formulaire, **valeurs):
    for nom, valeur in valeurs.items():
        yield from js(f"(() => {{ const c = document.querySelector('{formulaire}').elements['{nom}']; c.value = {json.dumps(valeur)}; c.dispatchEvent(new Event('input', {{bubbles: true}})); }})()")
    yield 450


def interface():
    """Phase 6 : la vraie application, de l'accueil aux statistiques."""
    import time

    session = mediwiki().session
    session.parametres.modifier({"reseau_actif": True, "animations": True})
    for _ in range(13):
        debloquer(session)
    aqt.dialogs.open("MediWiki", aqt.mw, "accueil")
    fenetre().resize(1100, 900)
    yield 1500
    noter("accueil", (yield from texte("#accueil-chiffres")))
    fenetre().resize(1600, 950)
    for vue in ("collection", "boosters", "catalogue", "statistiques", "accueil"):
        yield from js(f"document.querySelector('#onglet-{vue}').click()")
        yield 900
        yield from image(vue + "_large")
    fenetre().resize(1100, 900)
    yield 500
    noter("dernieres", (yield from js(NOMS.format("#accueil-cartes"))))
    noter("domaines_accueil", (yield from js("document.querySelectorAll('#accueil-domaines li').length")))
    yield from image("accueil")
    # Chaque bouton visible agit : on relève ceux qu'aucun code n'écoute.
    # Un booster avec une carte mythique garantie, révélé carte par carte.
    session.cartes.chances = lambda: [(1, 0), (2, 0), (3, 0), (4, 0), (5, 0), (6, 10_000)]
    yield from js("MediWiki.montrer('boosters')")
    yield 200
    yield from clic(".comptoir[data-booster] .bouton")
    yield from clic(".paquet")
    yield 1500
    del session.cartes.chances
    boutons, comptes = [], []
    for i in range(5):
        while (yield from js("document.querySelector('#reveler-suivante').disabled")):
            yield 40
        boutons.append((yield from texte("#reveler-suivante")))
        yield from js("document.querySelector('#reveler-suivante').click()")
        if i == 0:
            yield 500
            noter("mythique", (yield from js("[document.querySelector('#table').classList.contains('retenue') && document.querySelector('.vient').classList.contains('n-mythique'), getComputedStyle(document.querySelector('.vient .fiche-carte')).boxShadow]")))
            yield 1000
            fenetre().grab().save(os.path.join(SORTIE, "mythique.png"))
        if i < 4:
            while (yield from js("document.querySelector('.vient') !== null")):
                yield 60
            comptes.append((yield from js("document.querySelectorAll('#table .revelee').length")))
    while (yield from js("document.querySelector('#recapitulatif').hidden")):
        yield 60
    noter("boutons", list(dict.fromkeys(boutons)))
    noter("une_par_une", comptes)
    noter("fin", [(yield from js("document.querySelectorAll('#table .revelee').length")), (yield from js("document.querySelector('#reveler-suivante').hidden"))])
    yield 200
    yield from js("window.scrollTo(0, 500)")
    yield from image("recapitulatif")
    # Sans animation.
    session.parametres.modifier({"animations": False})
    yield from js("MediWiki.actualiser()")
    yield 300
    yield from clic("#ouvrir-suivant")
    yield from clic(".paquet")
    yield 200
    yield from clic("#tout-reveler")
    yield 700
    noter("sans_animation", (yield from js("[document.querySelectorAll('#table .revelee').length, getComputedStyle(document.querySelector('.carte .corps')).transitionDuration, document.querySelector('#recapitulatif').hidden]")))
    # Galerie : recherche, tris, filtres.
    yield from js("document.querySelector('#onglet-collection').click()")
    yield 700
    resultats = "#collection-resultats"
    noter("obtenues", (yield from texte(resultats)))
    yield from image("collection")
    par_id = {e.titre: e for e in session.galerie.entrees}
    noms = lambda: js(NOMS.format("#collection-cartes"))  # noqa: E731
    titre = (yield from noms())[3]
    yield from changer("#filtres", texte=titre.upper().replace("É", "e"))
    noter("recherche", (yield from noms()))
    noter("attendue", [titre])
    # Étiquettes : poser, retrouver, renommer, supprimer, tout par les vrais écrans.
    yield from clic("#collection-cartes .fiche-carte")
    yield 700
    for nom in ("Examen de juin", "à relire", "examen de juin"):
        yield from js(f"document.querySelector('#etiquette-nom').value = {json.dumps(nom)}; document.querySelector('#article-etiquettes button.second').click()")
        yield 300
    noter("posees", (yield from js("[...document.querySelectorAll('#article-etiquettes li span')].map(e=>e.textContent)")))
    yield from image("etiquettes")
    yield from clic("#article-etiquettes li:first-child button")
    noter("retiree", (yield from js("[...document.querySelectorAll('#article-etiquettes li span')].map(e=>e.textContent)")))
    yield from clic("#quitter-article")
    yield 500
    yield from changer("#filtres", texte="JUIN")
    noter("par_texte", (yield from noms()))
    yield from changer("#filtres", texte="")
    noter("choix_etiquettes", (yield from js("[...document.querySelector('#filtres [name=etiquette]').options].map(o=>o.textContent)")))
    yield from js("(() => { const c = document.querySelector('#filtres [name=etiquette]'); c.selectedIndex = 1; c.dispatchEvent(new Event('input', {bubbles: true})); document.querySelector('#etiquettes-gestion').open = true; })()")
    yield 500
    noter("par_filtre", [(yield from noms()), (yield from js("[...document.querySelectorAll('#collection-cartes .etiquettes > *')].map(e=>e.textContent)"))])
    yield from image("gestion_etiquettes")
    yield from js("document.querySelector('#etiquettes-gestion input').value = 'Partiel'; document.querySelector('#etiquettes-gestion form button').click()")
    yield 600
    noter("renommee", [x["nom"] for x in session.etiquettes.toutes()])
    yield from clic("#etiquettes-gestion li > button")
    noter("confirmation", [(yield from texte("#etiquettes-gestion li > button")), len(session.etiquettes.toutes())])
    yield from clic("#etiquettes-gestion li > button")
    yield 700
    noter("supprimee", [session.etiquettes.toutes(), (yield from texte(resultats))])
    # Sélection de plusieurs cartes.
    presses = "[...document.querySelectorAll('#collection-cartes .fiche-carte')].map(e => e.getAttribute('aria-pressed'))"
    noter("hors_selection", (yield from js(presses)))
    yield from clic("#selectionner")
    for i in (1, 2, 3, 2):  # la deuxième est choisie, puis retirée
        yield from clic(f"#collection-cartes .fiche-carte:nth-child({i})")
    noter("choisies", [(yield from js(presses)), (yield from texte("#selection-nombre")), (yield from js("document.querySelector('#vue-collection').hidden"))])
    yield from js("document.querySelector('#selection input').value = 'Cardio S2'; document.querySelector('#selection form button').click()")
    yield 600
    noter("etiquetees", [session.etiquettes.toutes(), (yield from texte("#selection-retour")), (yield from js(presses))])
    yield from image("selection")
    # La sélection survit à un filtre ; « Tout sélectionner » prend toutes les cartes trouvées.
    yield from changer("#filtres", texte="maladie")
    yield from clic("#selection-tout")
    yield from js("document.querySelector('#selection input').value = 'cardio s2'; document.querySelector('#selection form button').click()")
    yield 600
    noter("toutes_etiquetees", [session.etiquettes.toutes(), (yield from texte("#selection-nombre"))])
    yield from js("(() => { const c = document.querySelector('#selection-retirer'); c.selectedIndex = 1; c.dispatchEvent(new Event('change', {bubbles: true})); })()")
    yield 600
    noter("toutes_retirees", [session.etiquettes.toutes(), (yield from texte("#selection-retour"))])
    manquante = next(e.page_id for e in session.galerie.entrees if e.obtenue_ms is None)
    noter("manquante_refusee", (yield from js_attendre('mediwiki:etiqueter_selection:{"articles":[%d],"nom":"x"}' % manquante)))
    yield from clic("#selection-terminer")
    noter("terminee", [(yield from js("document.querySelector('#selection').hidden")), (yield from js(presses))])
    yield from changer("#filtres", texte="")
    noter("sans_texte", (yield from js("document.querySelector('#collection-cartes').innerText.includes('Sans image')")))
    yield from changer("#filtres", texte="", tri="alphabetique")
    noter("alphabetique", (yield from noms()))
    yield from changer("#filtres", tri="rarete")
    noter("rarete", [par_id[t].niveau for t in (yield from noms())])
    yield from changer("#filtres", tri="popularite")
    noter("popularite", [par_id[t].vues for t in (yield from noms())])
    yield from changer("#filtres", periode="0")
    noter("aujourd_hui", (yield from texte(resultats)))
    yield from changer("#filtres", periode="", niveau="4", texte="rougeole")
    noter("vieilles", (yield from texte("#collection-vide")))
    yield from changer("#filtres", texte="", niveau="", possession="manquantes")
    noter("manquantes", [(yield from js("document.querySelectorAll('#collection-cartes .manquante').length")),
                         (yield from js("document.querySelectorAll('#collection-cartes img').length")),
                         (yield from js("document.querySelectorAll('#collection-cartes .fiche-carte').length"))])
    noter("manquantes_total", (yield from texte(resultats)))
    yield from image("manquantes")
    yield from clic("#collection-pages [data-pas='1']")
    yield 300
    noter("page2", (yield from texte("#collection-pages span")))
    # Titres masqués, jusque dans la page et dans la recherche.
    page = yield from js("document.querySelector('#collection-cartes').innerHTML")
    manquants = [e.titre for e in session.galerie.entrees if e.obtenue_ms is None]
    noter("titres_masques", set((yield from js(NOMS.format("#collection-cartes")))) == {"Carte à découvrir"}
          and not any(t in page for t in manquants if t != "Neurologie")  # aussi un nom de domaine, affiché
          and "data-page" not in page)
    yield from changer("#filtres", texte=manquants[0])
    noter("recherche_muette", (yield from texte(resultats)))
    yield from changer("#filtres", texte="", possession="obtenues")
    yield from js("window.scrollTo(0, 400)")
    yield from clic("#collection-cartes .fiche-carte:nth-child(9)")
    yield 900
    noter("ouverte", (yield from texte("#article-carte")))
    yield from clic("#quitter-article")
    yield 400
    noter("retour_position", (yield from js("window.scrollY")))
    # Domaines, puis récompenses.
    yield from clic("[data-partie=domaines]")
    yield 300
    noter("domaines", (yield from js("[...document.querySelectorAll('#domaines-principaux .nom')].map(e=>e.textContent)")))
    yield from image("domaines")
    battements = [time.monotonic()]
    horloge = QTimer(aqt.mw)
    horloge.timeout.connect(lambda: battements.append(time.monotonic()))
    horloge.start(10)
    for _ in range(11):  # assez de cartes pour passer 50 % d'un domaine
        booster = session.boosters.ouvrir()
        yield from js_attendre('mediwiki:reveler:{"numero":%d,"position":null}' % booster["numero"])
    horloge.stop()
    noter("silence", max(b - a for a, b in zip(battements, battements[1:])))
    yield from js("[...document.querySelectorAll('#domaines-principaux button')].find(b => b.textContent.includes('Cardiologie')).click()")
    yield 700
    noter("domaine", (yield from texte("#partie-cartes")))
    yield from image("domaine")
    yield from clic("[data-partie=recompenses]")
    yield 500
    noter("recompenses", (yield from texte("#recompenses-liste")))
    yield from image("recompenses")
    import sqlite3
    noter("recompenses_base", len(session.cartes.recompenses()))
    try:
        session.base.connexion.execute("DELETE FROM recompense")
        noter("definitives", False)
    except sqlite3.IntegrityError:
        noter("definitives", True)
    yield from js("document.querySelector('#onglet-statistiques').click()")
    yield 700
    noter("barres", [(yield from js("document.querySelectorAll('#stats-reponses > div').length")), (yield from js("document.querySelectorAll('#stats-semaines > div').length"))])
    noter("stats", (yield from texte("#vue-statistiques")))
    yield from image("statistiques")
    yield from js("window.scrollTo(0, 760)")
    yield from image("statistiques_bas")
    # Aucun bouton décoratif : chacun a un écouteur, vérifié en instrumentant une page neuve.
    noter("boutons_muets", (yield from boutons_sans_action()))
    fenetre().resize(680, 900)
    yield from js("document.querySelector('#onglet-accueil').click()")
    yield 500
    yield from image("accueil_etroit")


def boutons_sans_action():
    """Clique chaque bouton fixe et note ceux qui ne changent rien et n'envoient rien."""
    muets = []
    selecteurs = ["#onglet-collection", "#onglet-boosters", "#onglet-catalogue", "#onglet-statistiques", "#onglet-accueil",
                  "[data-aller=cartes]", "#onglet-accueil", "[data-aller=domaines]", "[data-partie=recompenses]", "[data-partie=cartes]",
                  "#bouton-parametres"]
    for selecteur in selecteurs:
        trace = "document.querySelector('.vue:not([hidden])').id + (document.querySelector('.sousnav [aria-current]')?.dataset.partie ?? '')"
        avant = yield from js(trace)
        yield from clic(selecteur)
        if (yield from js(trace)) == avant:
            muets.append(selecteur)
    return muets


def etat_complet():
    """Tout ce qui doit survivre à un redémarrage."""
    session = mediwiki().session
    tables = [l[0] for l in session.base.connexion.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY 1")]
    return {t: sorted(map(str, map(tuple, session.base.connexion.execute(f"SELECT * FROM {t}")))) for t in tables}


def ecran():
    """Ce que l'utilisateur voit dans chaque onglet."""
    vu = {}
    for vue, selecteur in (("accueil", "#accueil-chiffres"), ("collection", "#collection-cartes"),
                           ("boosters", ".historique[data-booster] tbody"), ("statistiques", "#vue-statistiques")):
        yield from js(f"document.querySelector('#onglet-{vue}').click()")
        yield 700
        vu[vue] = yield from texte(selecteur)
    yield from js("document.querySelector('#onglet-collection').click()")
    yield from clic("[data-partie=domaines]")
    vu["domaines"] = yield from texte("#domaines-principaux")
    yield from clic("[data-partie=recompenses]")
    vu["recompenses"] = yield from texte("#recompenses-liste")
    yield from clic("[data-partie=cartes]")
    return vu


def parcours():
    """De l'installation au premier booster, uniquement par les vrais écrans."""
    noter("1_installe", mediwiki().session.base.ouverte)
    cartes(130)
    aqt.dialogs.open("MediWiki", aqt.mw, "catalogue")
    yield 700
    yield from clic("#explorer")
    yield from attendre(lambda: (depot().classement() or {}).get("complet") and not mediwiki().session.exploration.active, 3000)
    yield from js("document.querySelector('#onglet-accueil').click()")
    noter("2_depart", progression())
    yield from repondre(1)
    noter("3_premiere", [progression(), (yield from texte(".progres[data-booster] .compte"))])
    yield from repondre(98)
    noter("4_a99", [progression(), (yield from texte(".progres[data-booster] .compte"))])
    yield from repondre(1)
    yield 200
    noter("5_a100", progression())
    noter("6_bouton", (yield from texte("#vue-accueil .comptoir")))
    yield from clic("#vue-accueil .comptoir .bouton")
    yield from clic(".paquet")
    yield 1500
    yield from clic("#tout-reveler")
    while (yield from js("document.querySelector('#recapitulatif').hidden")):
        yield 100
    noter("cadre", (yield from js("(() => { const r = getComputedStyle(document.querySelector('#table .recto')); return [r.padding, r.borderTopWidth, r.borderLeftWidth]; })()")))
    noter("8_cinq", (yield from js(NOMS.format("#table"))))
    yield 150
    noter("gain", (yield from js("document.querySelector('.gains')?.innerText ?? ''")))
    yield 500
    vu = yield from ecran()
    noter("ecran", vu)
    noter("base", etat_complet())
    import importlib
    noter("controle", importlib.import_module(PAQUET + ".donnees.controle").verifier(mediwiki().session.base))
    noter("diagnostic", (yield from js_attendre("mediwiki:diagnostic"))["texte"])


def parcours_suite():
    noter("base", etat_complet())
    noter("progression", progression())
    aqt.dialogs.open("MediWiki", aqt.mw, "accueil")
    yield 900
    noter("ecran", (yield from ecran()))
    # Changement de profil, puis retour.
    for nom in ("Second", "Premier"):
        fini = []
        aqt.mw.unloadProfile(lambda: fini.append(1))
        while not fini:
            yield 50
        aqt.mw.pm.load(nom)
        aqt.mw.loadProfile()
        yield 700
        noter("profil_" + nom, progression())
    noter("base_apres_profils", etat_complet())


def cle_en_main():
    """Un nouvel utilisateur, sans réseau : rien à attendre."""
    session = mediwiki().session
    c = session.catalogue
    noter("depart", {"valides": c.statistiques()["valides"], "requetes": session.client.requetes,
                     "active": session.exploration.active, "travail": session.travail_restant(),
                     "candidats": c.nombre_candidats(), "complet": c.classement()["complet"]})
    session.parametres.modifier({"reseau_actif": False})
    session.reglages_modifies()
    cartes(100)
    aqt.dialogs.open("MediWiki", aqt.mw, "catalogue")
    yield 1200
    noter("catalogue", (yield from texte("#exploration-etat")))
    noter("chiffres", (yield from texte("#vue-catalogue")))
    yield from image("catalogue")
    yield from js("document.querySelector('#onglet-accueil').click()")
    yield from repondre(100)
    yield 300
    yield from clic("#vue-accueil .comptoir .bouton")
    yield from clic(".paquet")
    yield 1500
    yield from clic("#tout-reveler")
    while (yield from js("document.querySelector('#recapitulatif').hidden")):
        yield 100
    noter("cinq", (yield from js(NOMS.format("#table"))))
    yield from image("booster")
    yield from js("document.querySelector('#onglet-collection').click()")
    yield 900
    yield from image("collection")
    yield from clic("[data-partie=domaines]")
    yield 600
    yield from image("domaines")
    obtenues = {e.page_id for e in session.galerie.entrees if e.obtenue_ms is not None}
    session.donner_avis(next(i for i, _, _ in c.candidats() if i not in obtenues), "hors_sujet")
    noter("progression", progression())
    noter("requetes", session.client.requetes)
    noter("base", etat_complet())
    import importlib
    noter("controle", importlib.import_module(PAQUET + ".donnees.controle").verifier(session.base))


FRANCAIS = r"[àâçéèêîïôùû«»]|\\b(le|la|les|des|une|est|pour|cartes?|sur|avec|dans|aucune?|ouvrir)\\b"


def visible():
    """Tout le texte affiché, sans ce qui vient de Wikipédia en français, info-bulles comprises."""
    return (yield from js("""(() => {
      const vue = document.body.cloneNode(true);
      const cachees = [...document.body.querySelectorAll('*')], copies = [...vue.querySelectorAll('*')];
      copies.forEach((e, i) => { if (cachees[i].closest('[hidden], script, style') || cachees[i].closest('[data-francais]')) e.dataset.oter = 1; });
      vue.querySelectorAll('[data-oter], #developpeur-texte, option[lang=fr], [data-champ=dossier]').forEach(e => e.remove());
      const attributs = [...vue.querySelectorAll('[aria-label], [placeholder], [title], [alt]')]
        .flatMap(e => ['aria-label', 'placeholder', 'title', 'alt'].map(a => e.getAttribute(a) ?? ''));
      return [...vue.querySelectorAll('*')].filter(e => !e.children.length).map(e => e.textContent).concat(attributs).join('\\n');
    })()"""))


def en_anglais():
    """Le changement de langue, par le vrai formulaire, puis chaque écran."""
    import re

    session = mediwiki().session
    session.parametres.modifier({"animations": False})
    restes = {}

    def controler(nom):
        texte_ = yield from visible()
        # Les cartes sans nom anglais (« …9 », « Trouble… ») gardent leur titre français.
        lignes = [l for l in texte_.split("\n") if not re.search(r"\d9\b|Trouble du sommeil|Trouvé par|simulé|Maladie|Endonèvre", l)]
        restes[nom] = [l.strip() for l in lignes if re.search(FRANCAIS, l, re.I)]
        yield from image(nom)

    aqt.dialogs.open("MediWiki", aqt.mw, "collection")
    yield 700
    fenetre().resize(1100, 900)
    noter("avant", [sorted((yield from js(NOMS.format("#collection-cartes")))), etat_complet()["carte"], etat_complet()["recompense"]])
    fr = progression()
    yield from js("MediWiki.montrer('parametres')")
    yield 300
    yield from image("reglages_fr")
    for champ in ("langue", "langue_cartes"):
        yield from js(f"document.forms.formulaire.elements.{champ}.value = 'en'; 1")
    yield from clic("#formulaire [type=submit]")
    yield 1500
    noter("retour", (yield from texte("#retour")))
    noter("lang", (yield from js("document.documentElement.lang")))
    noter("menu", [a.text() for m in aqt.mw.form.menubar.actions() if m.text() == "MediWiki" for a in m.menu().actions()])
    yield from controler("reglages")
    yield from attendre(lambda: not session.traducteur.active)
    noter("traductions", depot().nombre_traductions())
    yield 500
    for vue in ("accueil", "collection", "boosters", "catalogue", "statistiques"):
        yield from js(f"document.querySelector('#onglet-{vue}').click()")
        yield 900
        yield from controler(vue)
    yield from js("document.querySelector('#onglet-collection').click()")
    yield 700
    titres = yield from js(NOMS.format("#collection-cartes"))
    noter("titres", sorted(titres))
    for partie in ("domaines", "recompenses", "cartes"):
        yield from clic(f"[data-partie={partie}]")
        yield 400
        yield from controler("partie_" + partie)
    # La recherche trouve la carte par l'un ou l'autre titre.
    tirees = {e.page_id: e.titre for e in session.galerie.entrees if e.obtenue_ms is not None}
    page_id = next(i for i, x in tirees.items() if x.startswith("Made-up") and (session.catalogue.traduction(i) or {})["article"])
    noter("choisie", [tirees[page_id], session.cartes.carte(page_id)["titre"]])
    trouvees = []
    for x in (tirees[page_id], session.cartes.carte(page_id)["titre"]):
        yield from changer("#filtres", texte=x)
        trouvees.append((yield from js(NOMS.format("#collection-cartes"))))
    noter("bilingue", trouvees)
    yield from clic("#collection-cartes .fiche-carte")
    yield 1200
    noter("article", (yield from texte("#vue-article")))
    noter("liens", (yield from js("[...document.querySelectorAll('#vue-article a')].map(a => a.href)")))
    yield from js("[...document.querySelectorAll('#article-fiche dd')].forEach(e => e.dataset.francais = 1)")
    yield from controler("article")
    yield from clic("#quitter-article")
    # Sans article anglais : titre anglais, introduction française, et c'est dit.
    yield from js("MediWiki.montrer('catalogue')")
    yield from changer("#recherche", texte="made-up disease 0018")
    yield 500
    yield from clic("#articles-cartes .fiche-carte")
    yield 1200
    noter("secours", (yield from texte("#vue-article")))
    yield from js("MediWiki.montrer('catalogue')")
    yield from changer("#recherche", texte="rougeole", format="liste")
    yield 400
    noter("liste", (yield from texte("#articles")))
    # Un booster ouvert en anglais s'enregistre en français, comme les autres.
    debloquer(session)
    yield from js("MediWiki.actualiser(); MediWiki.montrer('boosters')")
    yield 500
    yield from clic(".comptoir[data-booster] .bouton")
    yield from controler("paquet")
    yield from clic(".paquet")
    yield 700
    yield from clic("#tout-reveler")
    while (yield from js("document.querySelector('#recapitulatif').hidden")):
        yield 100
    yield 900
    yield from controler("ouverture")
    noter("refus", (yield from js_attendre("mediwiki:ouvrir:null")))
    noter("apres", [etat_complet()["carte"], etat_complet()["recompense"]])
    noter("progression", [fr, progression()])
    noter("restes", restes)
    noter("dossier_revlog", aqt.mw.col.db.scalar("select count() from revlog"))


def en_anglais_suite():
    """Redémarrage hors connexion, puis retour au français."""
    session = mediwiki().session
    session.parametres.modifier({"reseau_actif": False})
    session.reglages_modifies()
    noter("requetes", session.client.requetes)
    aqt.dialogs.open("MediWiki", aqt.mw, "collection")
    yield 900
    noter("onglets", (yield from js("[...document.querySelectorAll('[role=tab]')].map(e=>e.textContent)")))
    noter("titres", (yield from js(NOMS.format("#collection-cartes"))))
    yield from js("MediWiki.montrer('parametres')")
    yield 300
    # Interface en français, cartes toujours en anglais.
    yield from js("document.forms.formulaire.elements.langue.value = 'fr'; 1")
    yield from clic("#formulaire [type=submit]")
    yield 1200
    noter("mixte_retour", (yield from texte("#retour")))
    yield from js("document.querySelector('#onglet-collection').click()")
    yield 700
    noter("mixte", [(yield from texte("#onglet-accueil")), (yield from js(NOMS.format("#collection-cartes")))])
    yield from js("MediWiki.montrer('parametres'); document.forms.formulaire.elements.langue_cartes.value = 'fr'; 1")
    yield from clic("#formulaire [type=submit]")
    yield 1200
    yield from js("document.querySelector('#onglet-collection').click()")
    yield 700
    noter("francais", (yield from js(NOMS.format("#collection-cartes"))))
    yield from clic("[data-partie=recompenses]")
    noter("recompenses", (yield from texte("#recompenses-liste")))


def cle_en_main_anglais():
    """L'archive livrée, sans réseau : anglais partout, sans rien télécharger."""
    session = mediwiki().session
    noter("reglages", [session.parametres.tous()[c] for c in ("langue", "langue_cartes")])
    yield from attendre(lambda: not session.traducteur.active)
    noter("traductions", list(depot().nombre_traductions()))
    debloquer(session)
    aqt.dialogs.open("MediWiki", aqt.mw, "boosters")
    yield 700
    yield from clic(".comptoir[data-booster] .bouton")
    yield from clic(".paquet")
    yield 900
    yield from clic("#tout-reveler")
    while (yield from js("document.querySelector('#recapitulatif').hidden")):
        yield 100
    yield 500
    titres = yield from js("[...document.querySelectorAll('#recapitulatif li')].map(e => e.textContent)")
    noter("recapitulatif", titres)
    noter("cartes", [[session.textes(session.fiche(i))["titre"], (session.catalogue.traduction(i) or {}).get("titre")]
                     for i in session.cartes.raretes()])
    yield from js("MediWiki.montrer('catalogue')")
    yield from changer("#recherche", texte="myocardial infarction")
    yield 500
    noter("recherche", (yield from js(NOMS.format("#articles-cartes"))))
    # Retour au français, puis à l'anglais : tout est déjà là, rien à attendre.
    for code in ("fr", "en"):
        yield from js("MediWiki.montrer('parametres')")
        yield 300
        for champ in ("langue", "langue_cartes"):
            yield from js(f"document.forms.formulaire.elements.{champ}.value = '{code}'; 1")
        yield from clic("#formulaire [type=submit]")
        yield 1500
        yield from js("MediWiki.montrer('catalogue')")
        yield from changer("#recherche", texte="infarctus du myocarde")
        yield 500
        noter("en_" + code, [(yield from texte("#retour")), (yield from texte("#onglet-accueil")),
                             (yield from js(NOMS.format("#articles-cartes")))])
    noter("requetes", session.client.requetes)


def langue_par_defaut():
    session = mediwiki().session
    noter("reglages", [session.parametres.tous()[c] for c in ("langue", "langue_cartes")])
    aqt.dialogs.open("MediWiki", aqt.mw, "accueil")
    yield 700
    noter("onglets", (yield from js("[...document.querySelectorAll('[role=tab]')].map(e=>e.textContent)")))


def cle_suite():
    noter("valides", mediwiki().session.catalogue.statistiques()["valides"])
    noter("base", etat_complet())
    yield 100


def installer():
    """Comme « Installer depuis un fichier… », dans un Anki ouvert. Effet au redémarrage."""
    noter("installation", aqt.mw.addonManager.processPackages([os.environ["MW_ARCHIVE"]]))
    noter("version", aqt.mw.addonManager.addon_meta("mediwiki").human_version)
    yield 200


def installer_ankiweb():
    """Ce que fait Anki après un téléchargement : le dossier porte un numéro."""
    m = aqt.mw.addonManager
    r = m.install(os.environ["MW_ARCHIVE"], manifest={
        "package": "1234567890", "name": "MediWiki", "mod": 1, "min_point_version": 260904,
        "max_point_version": 0, "branch_index": 1}, force_enable=True)
    noter("resultat", [type(r).__name__, sorted(r.conflicts), r.compatible])
    noter("actifs", {d: m.isEnabled(d) for d in ("mediwiki", "1234567890")})
    yield 200


def ankiweb():
    noter("base", etat_complet())
    noter("menus", [a.text() for a in aqt.mw.form.menubar.actions()].count("MediWiki"))
    aqt.dialogs.open("MediWiki", aqt.mw, "parametres")
    yield 900
    noter("licence", (yield from texte("#vue-parametres")))
    noter("style", (yield from js("getComputedStyle(document.querySelector('#gravure')).backgroundImage")))
    yield from image("parametres")
    cartes(3)
    yield from repondre(1)
    noter("progression", progression())


def copies():
    """Copie choisie par l'utilisateur, puis restauration, par les vrais boutons."""
    import importlib

    copies = importlib.import_module(PAQUET + ".interface.copies")
    session = mediwiki().session
    fichier = os.path.join(SORTIE, "copie.db")
    messages, questions, reponse = [], [], [True]

    class Fichiers:
        choix = fichier

        @classmethod
        def getSaveFileName(cls, *a):
            return cls.choix, ""

        getOpenFileName = getSaveFileName

    copies.QFileDialog = Fichiers
    copies.showInfo = copies.showWarning = lambda t, **k: messages.append(t)
    copies.askUser = lambda t, **k: questions.append(t) or reponse[0]
    aqt.dialogs.open("MediWiki", aqt.mw, "parametres")
    yield 700
    fenetre().resize(1100, 900)
    yield from image("donnees")
    avant = etat_complet()
    yield from clic("[data-copie=enregistrer]")
    yield 300
    noter("copie", os.path.getsize(fichier) > 0)
    # La collection avance après la copie : révisions, booster, cartes.
    yield from repondre(3)
    debloquer(session)
    numero = session.boosters.ouvrir()["numero"]
    session.boosters.reveler(numero)
    noter("avance", [progression(), session.cartes.nombre_visibles()])
    apres = etat_complet()
    # Refus, fichier étranger, fichier abîmé, annulation du choix : rien ne change.
    reponse[0] = False
    yield from clic("#vue-parametres [data-copie=restaurer]")
    yield 300
    reponse[0] = True
    import sqlite3
    if os.path.exists(fichier + ".autre"):  # reste d'un lancement précédent
        os.remove(fichier + ".autre")
    c = sqlite3.connect(fichier + ".autre")
    c.execute("CREATE TABLE x(y)")
    c.commit()
    c.close()
    with open(fichier + ".abime", "wb") as f:
        f.write(open(fichier, "rb").read()[:9000])
    for mauvais in (fichier + ".autre", fichier + ".abime", ""):
        Fichiers.choix = mauvais
        yield from clic("#vue-parametres [data-copie=restaurer]")
        yield 300
    noter("intacte", etat_complet() == apres and session.prete)
    # Panne d'écriture au pire moment : la collection revient.
    sauvegarde = importlib.import_module(PAQUET + ".donnees.sauvegarde")
    vraie = sauvegarde.remplacer

    def panne(*a):
        raise OSError("disque plein")

    sauvegarde.remplacer = panne
    Fichiers.choix = fichier
    yield from clic("#vue-parametres [data-copie=restaurer]")
    yield 500
    sauvegarde.remplacer = vraie
    noter("apres_panne", etat_complet() == apres and session.prete)
    yield from clic("#vue-parametres [data-copie=restaurer]")
    yield 1200
    noter("questions", questions)
    noter("messages", messages)
    restauree = etat_complet()
    noter("differences", [t for t in avant if restauree[t] != avant[t]])
    noter("restauree", [progression(), session.cartes.nombre_visibles(), session.compteur.quarantaine()])
    noter("accueil", (yield from texte("#accueil-chiffres")))
    noter("mises_de_cote", len([f for f in os.listdir(session.dossier / "sauvegardes") if f.startswith("avant-restauration")]))
    # Tout fonctionne encore après coup.
    yield from repondre(1)
    noter("reprise", progression())


def charge():
    """Gros volumes : ouverture, onglets, et surtout durée d'une réponse."""
    import time

    session = mediwiki().session
    noter("volumes", [session.compteur.total, session.cartes.nombre_visibles(), session.catalogue.nombre_candidats()])
    debut = time.perf_counter()
    session._galerie = None
    session.galerie  # noqa: B018
    noter("galerie_ms", 1000 * (time.perf_counter() - debut))
    durees = []
    from aqt import gui_hooks as gh
    import importlib
    hooks = importlib.import_module(PAQUET + ".anki_adapter.hooks")
    for nom, liste in (("_reponse", gh.reviewer_did_answer_card), ("_operation", gh.operation_did_execute)):
        f = getattr(hooks, nom)
        liste.remove(f)

        def mesuree(*a, f=f, **k):
            t = time.perf_counter()
            f(*a, **k)
            durees.append(1000 * (time.perf_counter() - t))

        liste.append(mesuree)
    cartes(60)
    yield from repondre(20)
    noter("sans_fenetre_ms", sorted(durees))
    durees.clear()
    aqt.dialogs.open("MediWiki", aqt.mw, "accueil")
    yield 1500
    # Requêtes de la page comprises : c'est ce que le fil principal subit.
    pont = importlib.import_module(PAQUET + ".interface.pont")
    actions = {}
    for nom, action in list(pont.ACTIONS.items()):
        def chronometree(d, action=action, nom=nom):
            t = time.perf_counter()
            try:
                return action(d)
            finally:
                actions.setdefault(nom, []).append(1000 * (time.perf_counter() - t))
        pont.ACTIONS[nom] = chronometree
    yield from repondre(20)
    yield 500
    noter("avec_fenetre_ms", sorted(durees))
    for vue in ("collection", "boosters", "catalogue", "statistiques", "accueil"):
        yield from js(f"document.querySelector('#onglet-{vue}').click()")
        yield 900
    yield from js("document.querySelector('#onglet-collection').click()")
    for t in ("malad", "maladie 1", "9"):
        yield from changer("#filtres", texte=t)
    noter("actions_ms", {k: max(v) for k, v in actions.items()})


def reseau_bloque():
    """Le serveur ne répond plus du tout : réviser et quitter restent immédiats."""
    import time

    aqt.dialogs.open("MediWiki", aqt.mw, "catalogue")
    yield 700
    yield from clic("#explorer")
    yield 600
    cartes(20)
    debut = time.perf_counter()
    yield from repondre(10)
    noter("dix_reponses_s", time.perf_counter() - debut)
    noter("total", progression()[0])
    debut = time.perf_counter()
    yield from clic("#explorer")  # pause
    noter("pause_s", time.perf_counter() - debut)
    yield from clic("#explorer")
    yield 300
    noter("fin_a", time.time())


def js_attendre(message):
    yield from js(f"window._r = null; pycmd({json.dumps(message)}, r => window._r = r); 1")
    yield 300
    return (yield from js("window._r"))


def synchro():
    yield 1500
    noter("apres_ouverture", progression())
    noter("quarantaine", mediwiki().session.compteur.quarantaine())
    if os.environ.get("MW_ATTENDRE"):
        # Le « téléphone » révise pendant qu'Anki est ouvert.
        open(os.path.join(SORTIE, "pret"), "w").close()
        while not os.path.exists(os.path.join(SORTIE, "continuer")):
            yield 50


def vide():
    yield 100


def erreur_js():
    """Contre-épreuve : une erreur de la page doit apparaître dans la console."""
    aqt.dialogs.open("MediWiki", aqt.mw, "accueil")
    yield 500
    fenetre().web.eval("setTimeout(() => { throw new Error('contre-epreuve') }, 0)")
    yield 400


def depot():
    return mediwiki().session.catalogue


def attendre(condition, patience=1500):
    while not condition():
        patience -= 1
        assert patience, (depot().statistiques(), mediwiki().session.exploration.etat())
        yield 20


def texte(selecteur):
    return (yield from js(f"document.querySelector({json.dumps(selecteur)}).innerText"))


def catalogue():
    """Premier lancement : vide, exploration, pause, puis Anki fermé en pleine exploration."""
    noter("rien_sans_demande", [mediwiki().session.exploration.active, depot().meta("depart_le")])
    aqt.dialogs.open("MediWiki", aqt.mw, "catalogue")
    yield 700
    noter("vide", (yield from texte("#exploration")))
    yield from image("vide")
    # Aucun blocage de l'écran : on mesure le plus long silence de la boucle de Qt.
    import time
    battements = [time.monotonic()]
    horloge = QTimer(aqt.mw)
    horloge.timeout.connect(lambda: battements.append(time.monotonic()))
    horloge.start(10)
    yield from clic("#explorer")
    yield from attendre(lambda: depot().statistiques()["valides"])
    horloge.stop()
    noter("silence", max(b - a for a, b in zip(battements, battements[1:])))
    yield 2700
    noter("en_cours", (yield from texte("#exploration")))
    yield from image("en_cours")
    yield from clic("#explorer")
    yield 400
    noter("en_pause", (yield from texte("#exploration")))
    gel = depot().statistiques()
    yield 600
    noter("pause_reelle", depot().statistiques() == gel and gel["terminee_le"] is None)
    yield from clic("#explorer")
    yield 200
    noter("reprise", mediwiki().session.exploration.active)
    noter("inachevee", depot().meta("terminee_le") is None)


def catalogue_suite():
    """Second lancement : reprise automatique jusqu'au bout, puis consultation."""
    import aqt.url_schemes
    # Personne n'a cliqué : la reprise vient du démarrage d'Anki.
    yield from attendre(lambda: (depot().classement() or {}).get("complet") and not mediwiki().session.exploration.active)
    aqt.dialogs.open("MediWiki", aqt.mw, "catalogue")
    yield 900
    noter("termine", (yield from texte("#exploration")))
    noter("chiffres", (yield from texte("#chiffres")))
    noter("liste", (yield from js(NOMS.format("#articles-cartes"))))
    yield from image("termine")
    yield from js("const l=document.querySelector('#recherche').elements.format; l.value='liste'; l.dispatchEvent(new Event('input',{bubbles:true})); 1")
    yield 400
    noter("en_liste", (yield from js("document.querySelectorAll('.entree').length")))
    yield from js("const c=document.querySelector('#recherche [name=texte]'); c.value='ROUGEOLE'; c.dispatchEvent(new Event('input',{bubbles:true})); 1")
    yield 600
    noter("recherche", (yield from js("[...document.querySelectorAll('.entree .nom')].map(e=>e.textContent)")))
    yield from clic(".entree")
    yield 1500
    noter("article", (yield from texte("#vue-article")))
    noter("image_affichee", (yield from js("document.querySelector('#article-carte img')?.naturalWidth")))
    yield from image("article")
    # Un lien s'ouvre dans le navigateur, pas dans la fenêtre.
    ouverts = []
    original = aqt.url_schemes.openLink
    aqt.url_schemes.openLink = lambda lien: ouverts.append(lien if isinstance(lien, str) else lien.toString())
    yield from clic("#article-source a")
    yield 300
    aqt.url_schemes.openLink = original
    noter("lien", [ouverts, (yield from texte("#article-carte h1"))])
    # Décision de l'utilisateur.
    yield from clic("#article-fiche .choix button")
    noter("avis", [depot().fiche(98465)["statut"], (yield from texte("#article-fiche"))])
    yield from clic("#article-fiche .choix button")
    yield from attendre(lambda: depot().fiche(98465)["statut"] == "valide")
    yield from clic("#quitter-article")
    noter("sans_statut", (yield from js("[document.querySelector('#recherche [name=statut]'), document.querySelector('#motifs')]")))
    noter("refuse_freud", [a["titre"] for a in depot().chercher("freud", None, 0)[1]])
    fenetre().resize(680, 760)
    yield from image("etroite")
    fenetre().resize(1000, 720)
    # Hors connexion : ce qui est téléchargé reste lisible, le reste l'explique.
    open(os.path.join(SORTIE, "pret"), "w").close()
    while not os.path.exists(os.path.join(SORTIE, "continuer")):
        yield 50
    for page_id in (98465, 263):
        yield from js(f"document.querySelector('#recherche').elements.texte.value={json.dumps('rougeole' if page_id == 98465 else 'asthme')}; document.querySelector('#recherche').elements.texte.dispatchEvent(new Event('input',{{bubbles:true}})); 1")
        yield 500
        yield from clic(".entree")
        yield 1500
        noter(f"hors_connexion_{page_id}", (yield from texte("#vue-article")))
        noter(f"hors_connexion_image_{page_id}", (yield from js("document.querySelector('#article-carte img')?.naturalWidth ?? 0")))
        if page_id == 263:
            yield from image("hors_connexion")
        yield from clic("#quitter-article")
    # Accès coupé dans les réglages.
    session = mediwiki().session
    session.parametres.modifier({"reseau_actif": False})
    session.reglages_modifies()
    yield from js("MediWiki.actualiser()")
    yield 500
    noter("reseau_coupe", (yield from texte("#exploration")))


def diriger_vers_le_faux_wikimedia():
    """À la place des adresses de Wikimedia, celles du serveur de test."""
    import importlib

    client = importlib.import_module(PAQUET + ".wikimedia.client")
    adresse = os.environ["MW_WIKIMEDIA"]
    client.CONSULTATIONS = adresse + "/vues"
    client.WIKIPEDIA, client.WIKIDATA = adresse + "/wikipedia", adresse + "/wikidata"
    client.WIKIPEDIA_ANGLAIS = adresse + "/anglais"
    client.Client._adresse_admise = staticmethod(lambda a: a.startswith(adresse))
    Session = mediwiki().Session
    lire = Session._lire_reglages_reseau

    def rapide(self):
        lire(self)
        self._reseau = self._reseau._replace(requetes_minute=60_000)

    Session._lire_reglages_reseau = rapide


def js_principal(code):
    recu = []
    aqt.mw.toolbar.web.evalWithCallback(code, recu.append)
    while not recu:
        yield 30
    return recu[0]


def terminer():
    with open(os.path.join(SORTIE, "rapport.json"), "w") as f:
        json.dump(rapport, f, ensure_ascii=False)
    aqt.mw.unloadProfileAndExit()


def avancer(generateur):
    try:
        delai = next(generateur)
    except StopIteration:
        return terminer()
    except Exception:
        rapport["exception"] = traceback.format_exc()
        return terminer()
    QTimer.singleShot(delai, lambda: avancer(generateur))


def lancer():
    gui_hooks.profile_did_open.remove(lancer)
    QTimer.singleShot(1200, lambda: avancer(globals()[SCENARIO]()))


if "MW_WIKIMEDIA" in os.environ:
    diriger_vers_le_faux_wikimedia()
gui_hooks.profile_did_open.append(lancer)
