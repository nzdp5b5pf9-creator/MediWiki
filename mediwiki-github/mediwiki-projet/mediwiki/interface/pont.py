"""Messages échangés entre la page et Python.

La page envoie « mediwiki:<action>:<json> » et reçoit toujours un objet : soit
les données, soit {"erreur": message}.
"""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import date, datetime, timedelta
from typing import Any

from ..anki_adapter import profil
from ..anki_adapter.journal import journal
from ..catalogue import consultation, consultations, regles
from ..donnees import sauvegarde
from ..donnees.depot_catalogue import PAR_PAGE
from ..donnees.depot_catalogue import cle as _cle
from ..donnees.erreurs import ErreurBase
from .. import langue
from ..langue import t
from ..metier import galerie as vue_densemble
from ..metier.parametres import CARTES_PAR_BOOSTER, ErreurParametre
from ..metier.tirage import ErreurBooster
from ..version import VERSION

PREFIXE = "mediwiki:"
CARTES_PAR_PAGE = 24


def etat() -> dict[str, Any]:
    session = profil.session
    if session is None:
        return {"erreur": "Aucun profil Anki n'est ouvert."}
    commun = {
        "version": VERSION,
        "profil": session.nom_profil,
        "dossier": str(session.dossier),
    }
    if session.erreur is not None:
        copie = sauvegarde.derniere(session.dossier)
        return commun | {
            "base": {
                "prete": False,
                "message": str(session.erreur),
                "restaurable": session.erreur.restaurable and copie is not None,
            }
        }
    copie = sauvegarde.derniere(session.dossier)
    boosters = session.boosters.etat()
    # Calcul inutile tant qu'il n'y a rien à ouvrir.
    boosters["empechement"] = session.empechement() if boosters["disponibles"] else None
    return commun | {
        "base": {
            "prete": True,
            "schema": session.base.version,
            "creee_le": session.collection.cree_le(),
            "sauvegarde": copie.stem.removeprefix("collection-") if copie else None,
        },
        "cartes": session.cartes.nombre_visibles(),
        "cartes_par_booster": CARTES_PAR_BOOSTER,
        "parametres": session.parametres.tous(),
        "progression": session.compteur.etat(),
        "quarantaine": session.compteur.quarantaine(),
        "boosters": boosters,
        "chances": _chances(session),
        "domaines": {
            "principaux": [{"id": i, "libelle": t(regles.LIBELLES[i])} for i in regles.DOMAINES],
            "autres": [
                {"id": i, "libelle": t(l)} for i, l in regles.LIBELLES.items() if i not in regles.DOMAINES
            ],
        },
    }


def _chances(session: profil.Session) -> list[dict[str, Any]]:
    niveaux = session.niveaux()
    return [
        {"niveau": n, "code": niveaux[n][0], "libelle": niveaux[n][1], "pourcent": p / 100}
        for n, p in session.cartes.chances()
    ]


def _session_prete() -> profil.Session:
    if profil.session is None or not profil.session.prete:
        raise ErreurBase(t("La base n'est pas disponible."))
    return profil.session


def _dictionnaire(donnees: Any) -> dict[str, Any]:
    if not isinstance(donnees, dict):
        raise ErreurBase(t("Demande illisible."))
    return donnees


def _entier(donnees: dict[str, Any], cle: str) -> int:
    valeur = donnees.get(cle)
    if type(valeur) is not int:
        raise ErreurBase(t("Demande illisible."))
    return valeur


def _ouvrir(_donnees: Any) -> dict[str, Any]:
    session = _session_prete()
    booster = session.boosters.ouvrir()
    journal.info("Booster nº %d ouvert", booster["numero"])
    # Les images arrivent pendant que les cartes sont encore cachées.
    for _, page_id, _ in session.cartes.booster(booster["numero"])["positions"]:
        _completer(session, page_id, complet=False)
    return {"booster": booster, "etat": etat()}


def _reveler(donnees: Any) -> dict[str, Any]:
    donnees = _dictionnaire(donnees)
    position = None if donnees.get("position") is None else _entier(donnees, "position")
    session = _session_prete()
    session.galerie  # noqa: B018  décerne ce qui l'était déjà avant cette carte
    avant = set(session.cartes.recompenses())
    booster = session.boosters.reveler(_entier(donnees, "numero"), position)
    session.galerie  # noqa: B018
    if booster["terminee_le"]:
        session.sauvegarder()  # cinq cartes de plus : elles méritent une copie tout de suite
    nouvelles = {code: r for code, r in session.cartes.recompenses().items() if code not in avant}
    # Le texte enregistré est en français : reprendre celui de la langue choisie.
    textes = {r.code: r for r in session.liste_recompenses(session.galerie)} if nouvelles else {}
    gagnees = [
        r | ({"titre": textes[code].titre, "description": textes[code].description} if code in textes else {})
        for code, r in nouvelles.items()
    ]
    return {"booster": booster, "etat": etat(), "recompenses": gagnees}


def _booster(donnees: Any) -> dict[str, Any]:
    return {"booster": _session_prete().boosters.detail(_entier(_dictionnaire(donnees), "numero"))}


def _trancher(donnees: Any) -> dict[str, Any]:
    donnees = _dictionnaire(donnees)
    lot, accepter = donnees.get("lot"), donnees.get("accepter")
    if not isinstance(lot, str) or type(accepter) is not bool:
        raise ErreurBase(t("Demande illisible."))
    _session_prete().compteur.trancher(lot, accepter)
    return etat()


def _enregistrer(donnees: Any) -> dict[str, Any]:
    if not isinstance(donnees, dict):
        raise ErreurParametre(t("Réglages illisibles."))
    session = _session_prete()
    langues = lambda: [session.parametres.tous()[c] for c in ("langue", "langue_cartes")]  # noqa: E731
    avant = langues()
    session.parametres.modifier(donnees)
    session.reglages_modifies()
    if langues() != avant:
        _changer_de_langue(session)
    return etat()


def _changer_de_langue(session: profil.Session) -> None:
    """Toute la page est refaite, une fois la réponse rendue."""
    import aqt
    from aqt.qt import QTimer

    from ..anki_adapter import hooks

    hooks.traduire_menu()
    message = t("Réglages enregistrés.")
    suivi = _traduction(session)
    if suivi and suivi["active"] and suivi["faits"] < suivi["total"]:
        message += " " + t("Les titres anglais arrivent en arrière-plan, en quelques minutes.")

    def refaire() -> None:
        fenetre = aqt.dialogs.getInstance("MediWiki")
        if fenetre is not None:
            fenetre.charger("parametres", message)

    QTimer.singleShot(0, refaire)


def _restaurer(_donnees: Any) -> dict[str, Any]:
    if profil.session is None:
        raise ErreurBase(t("Aucun profil Anki n'est ouvert."))
    profil.session.restaurer()
    return etat()


def _ouvrir_dossier(_donnees: Any) -> dict[str, Any]:
    from aqt.utils import openFolder

    if profil.session is None:
        raise ErreurBase(t("Aucun profil Anki n'est ouvert."))
    openFolder(str(profil.session.dossier))
    return {}


def _diagnostic(donnees: Any) -> dict[str, Any]:
    import aqt

    if profil.session is None:
        raise ErreurBase(t("Aucun profil Anki n'est ouvert."))
    texte = profil.session.diagnostic()
    if not (isinstance(donnees, dict) and donnees.get("afficher")):
        aqt.mw.app.clipboard().setText(texte)
    return {"texte": texte}


def _copie(donnees: Any) -> dict[str, Any]:
    """Ouvre une fenêtre du système, une fois la réponse rendue à la page."""
    import aqt
    from aqt.qt import QTimer

    from . import copies

    action = _dictionnaire(donnees).get("action")
    if action not in ("enregistrer", "restaurer"):
        raise ErreurBase(t("Demande illisible."))

    def ouvrir() -> None:
        fenetre = aqt.dialogs.getInstance("MediWiki")
        if fenetre is None:
            return
        if action == "enregistrer":
            copies.enregistrer(fenetre)
        elif copies.restaurer(fenetre):
            fenetre.recharger()

    QTimer.singleShot(0, ouvrir)
    return {}


# Catalogue
# ----------------------------------------------------------------------


def _session_catalogue() -> profil.Session:
    session = _session_prete()
    if session.erreur_catalogue is not None:
        raise ErreurBase(t("Le catalogue ne peut pas être ouvert : {erreur}", erreur=session.erreur_catalogue))
    return session


def _catalogue(_donnees: Any) -> dict[str, Any]:
    session = _session_catalogue()
    return {
        "articles": session.catalogue.statistiques(),
        "exploration": session.exploration.etat(),
        "commencee": session.catalogue.meta("depart_le") is not None,
        "reseau": session.reseau_actif,
        "reconstruit": session.catalogue_reconstruit,
        "specialites": sorted(
            (
                {"id": i, "libelle": t(regles.LIBELLES[i]), "nombre": n}
                for i, n in session.catalogue.par_specialite().items()
                if i in regles.LIBELLES
            ),
            key=lambda s: (s["id"] == regles.NON_CLASSE, _cle(s["libelle"])),
        ),
        "consultations": consultations.etat(session.catalogue),
        "travail": session.travail_restant(),
        "niveaux": _chances(session),
        "traduction": _traduction(session),
    }


def _traduction(session: profil.Session) -> dict[str, Any] | None:
    """Avancement des titres anglais, ou None si les cartes sont en français."""
    if not session.cartes_en_anglais:
        return None
    faits, total = session.catalogue.nombre_traductions()
    return session.traducteur.etat() | {"faits": faits, "total": total}


def _explorer(donnees: Any) -> dict[str, Any]:
    marche = _dictionnaire(donnees).get("marche")
    if type(marche) is not bool:
        raise ErreurBase(t("Demande illisible."))
    _session_catalogue().explorer(marche)
    return _catalogue(None)


def _reverifier(_donnees: Any) -> dict[str, Any]:
    _session_catalogue().reverifier_catalogue()
    return _catalogue(None)


def _chercher(donnees: Any) -> dict[str, Any]:
    donnees = _dictionnaire(donnees)
    texte = donnees.get("texte")
    specialite, page = donnees.get("specialite"), _entier(donnees, "page")
    niveau, en_cartes = donnees.get("niveau"), donnees.get("format") == "cartes"
    if (
        not isinstance(texte, str)
        or not (specialite is None or specialite in regles.LIBELLES)
        or not (niveau is None or (type(niveau) is int and 1 <= niveau <= 6))
        or page < 0
    ):
        raise ErreurBase(t("Demande illisible."))
    session = _session_catalogue()
    par_page = CARTES_PAR_PAGE if en_cartes else PAR_PAGE
    total, articles = session.catalogue.chercher(
        texte, specialite, page, niveau, par_page, session.cartes_en_anglais
    )
    resultat = {"total": total, "page": page, "par_page": par_page}
    if en_cartes:
        return resultat | {"cartes": [session.carte(a["page_id"]).page() for a in articles]}
    niveaux = session.niveaux()
    for article in articles:
        article["rarete"] = niveaux[article["niveau"]][1] if article["niveau"] else None
    return resultat | {"articles": articles}


# Accueil, collection, statistiques
# ----------------------------------------------------------------------


def _domaines(galerie: vue_densemble.Galerie) -> dict[str, list[dict[str, Any]]]:
    """Les domaines demandés, toujours tous présents, puis les autres spécialités."""

    def page(i: str) -> dict[str, Any]:
        compte = galerie.specialites.get(i) or vue_densemble.Compte.vide()
        return {"id": i, "libelle": t(regles.LIBELLES[i])} | compte.page()

    autres = [i for i in regles.LIBELLES if i not in regles.DOMAINES and i in galerie.specialites]
    autres.sort(key=lambda i: (i == regles.NON_CLASSE, _cle(t(regles.LIBELLES[i]))))
    return {"principaux": [page(i) for i in regles.DOMAINES], "autres": [page(i) for i in autres]}


def _accueil(_donnees: Any) -> dict[str, Any]:
    session = _session_prete()
    galerie = session.galerie
    domaines = _domaines(galerie)
    return {
        "total": galerie.total.page(),
        "complet": galerie.complet,
        "classe": bool(galerie.entrees),
        "dernieres": [session.carte(i).page() for i in session.cartes.visibles(0, 5)],
        "domaines": domaines["principaux"],
        "recompenses": len(session.cartes.recompenses()),
    }


def _galerie(donnees: Any) -> dict[str, Any]:
    donnees = _dictionnaire(donnees)
    texte, specialite, niveau = donnees.get("texte"), donnees.get("specialite"), donnees.get("niveau")
    possession, tri, etiquette = donnees.get("possession"), donnees.get("tri"), donnees.get("etiquette")
    depuis, page = donnees.get("depuis"), _entier(donnees, "page")
    if (
        not isinstance(texte, str)
        or not (specialite is None or specialite in regles.LIBELLES)
        or not (niveau is None or (type(niveau) is int and 1 <= niveau <= 6))
        or possession not in vue_densemble.POSSESSIONS
        or tri not in vue_densemble.TRIS
        or not (etiquette is None or type(etiquette) is int)
        or not (depuis is None or type(depuis) in (int, float))
        or page < 0
    ):
        raise ErreurBase(t("Demande illisible."))
    session = _session_prete()
    galerie = session.galerie
    forme = _cle(texte.strip())
    if forme or etiquette is not None:
        possession = "obtenues"  # chercher un titre révélerait les cartes manquantes
    if tri == "alphabetique" and possession == "manquantes":
        tri = "rarete"
    trouvees = galerie.chercher(
        forme, specialite, niveau, possession, depuis, tri,
        None if etiquette is None else session.etiquettes.cartes(etiquette),
        session.etiquettes.contenant(forme) if forme else (),
    )
    page = min(page, max(0, (len(trouvees) - 1) // CARTES_PAR_PAGE))
    niveaux = session.niveaux()
    cartes = []
    for e in trouvees[page * CARTES_PAR_PAGE : (page + 1) * CARTES_PAR_PAGE]:
        if e.obtenue_ms is not None:
            cartes.append(session.carte(e.page_id).page())
            continue
        code, libelle = niveaux[e.niveau]
        cartes.append({
            "manquante": True,  # ni titre ni identifiant : c'est une surprise
            "rarete": {"niveau": e.niveau, "code": code, "libelle": libelle},
            "specialites": [t(regles.LIBELLES[s]) for s in e.specialites if s in regles.LIBELLES and s != regles.NON_CLASSE],
        })
    domaine = None
    if specialite is not None:
        compte = galerie.specialites.get(specialite) or vue_densemble.Compte.vide()
        domaine = {"id": specialite, "libelle": t(regles.LIBELLES[specialite])} | compte.page()
    return {
        "total": len(trouvees),
        "page": page,
        "par_page": CARTES_PAR_PAGE,
        "cartes": cartes,
        "possedees": sum(galerie.total.obtenues),
        "domaine": domaine,
        "etiquettes": session.etiquettes.toutes(),
        "recherche_obtenues": bool(forme) and donnees["possession"] != "obtenues",
        "complet": galerie.complet,
        "raretes_nouvelles": len(session.raretes_nouvelles()),
        # Pour « Tout sélectionner » : toutes les pages, jamais une carte manquante.
        "identifiants": [e.page_id for e in trouvees if e.obtenue_ms is not None]
        if donnees.get("identifiants") is True else None,
    }


def _liste_domaines(_donnees: Any) -> dict[str, Any]:
    galerie = _session_prete().galerie
    return _domaines(galerie) | {"complet": galerie.complet}


def _recompenses(_donnees: Any) -> dict[str, Any]:
    session = _session_prete()
    galerie = session.galerie
    acquises = session.cartes.recompenses()
    liste = []
    for r in session.liste_recompenses(galerie):
        gagnee = acquises.pop(r.code, None)
        liste.append({
            "code": r.code, "groupe": r.groupe, "titre": r.titre, "description": r.description,
            "marque": r.marque, "obtenues": min(r.obtenues, r.requises), "requises": r.requises,
            "attend": r.attend_classement, "obtenue_le": gagnee["obtenue_le"] if gagnee else None,
        })
    # Gagnées autrefois, sur un catalogue qui a changé depuis : elles restent.
    for r in acquises.values():
        liste.append({
            "code": r["code"], "groupe": "collection", "titre": r["titre"], "description": r["description"],
            "marque": r["titre"][0], "obtenues": r["requises"], "requises": r["requises"],
            "attend": False, "obtenue_le": r["obtenue_le"],
        })
    return {"recompenses": liste, "complet": galerie.complet}


def _statistiques(_donnees: Any) -> dict[str, Any]:
    session = _session_prete()
    galerie = session.galerie
    aujourd_hui = date.today()
    jours = [aujourd_hui - timedelta(days=i) for i in reversed(range(30))]
    debut = datetime.combine(jours[0], datetime.min.time()).timestamp() * 1000
    reponses = dict.fromkeys(jours, 0)
    for instant in session.compteur.comptees_depuis(int(debut)):
        if (jour := date.fromtimestamp(instant / 1000)) in reponses:
            reponses[jour] += 1
    lundi = aujourd_hui - timedelta(days=aujourd_hui.weekday())
    semaines = dict.fromkeys([lundi - timedelta(weeks=i) for i in reversed(range(12))], 0)
    obtenues = [e for e in galerie.entrees if e.obtenue_ms is not None]
    for e in obtenues:
        jour = date.fromtimestamp(e.obtenue_ms / 1000)
        if (semaine := jour - timedelta(days=jour.weekday())) in semaines:
            semaines[semaine] += 1
    classees = sorted(obtenues, key=lambda e: e.vues)
    extremes = [classees[-1], classees[0]] if len(classees) > 1 else []
    return {
        "progression": session.compteur.etat(),
        "boosters": {k: v for k, v in session.boosters.etat().items() if k != "historique"},
        "total": galerie.total.page(),
        "complet": galerie.complet,
        "recompenses": len(session.cartes.recompenses()),
        "reponses": [{"jour": j.isoformat(), "nombre": n} for j, n in reponses.items()],
        "semaines": [{"jour": j.isoformat(), "nombre": n} for j, n in semaines.items()],
        "tirages": session.cartes.tirees_par_niveau(),
        "chances": _chances(session),
        "domaines": _domaines(galerie)["principaux"],
        "extremes": [{"page_id": e.page_id, "titre": e.titre, "vues": round(e.vues)} for e in extremes],
    }


def _actualiser_raretes(_donnees: Any) -> dict[str, Any]:
    _session_prete().actualiser_raretes()
    return {}


def _completer_cartes(donnees: Any) -> dict[str, Any]:
    """Demande les images des cartes affichées. Chacune arrive par ficheCompletee."""
    articles = _dictionnaire(donnees).get("articles")
    if (
        not isinstance(articles, list)
        or len(articles) > CARTES_PAR_PAGE
        or any(type(i) is not int for i in articles)
    ):
        raise ErreurBase(t("Demande illisible."))
    session = _session_prete()
    return {"lances": sum(_completer(session, i, complet=False) for i in articles)}


def _fiche(donnees: Any) -> dict[str, Any]:
    """La fiche telle qu'elle est connue ; le reste arrive par ficheCompletee."""
    donnees = _dictionnaire(donnees)
    session, page_id = _session_prete(), _entier(donnees, "page_id")
    fiche = session.fiche(page_id)
    chargement = donnees.get("completer") is True and _completer(session, page_id, complet=True)
    textes = session.textes(fiche)
    return {
        "carte": session.carte_de(fiche).page(),
        "retire": fiche["statut"] != "valide",
        "preuves": [langue.preuve(p) for p in fiche["preuves"]],
        "avis": session.avis_de(page_id),
        "etiquettes": session.etiquettes.toutes(),
        "decouvert_le": fiche["decouvert_le"],
        "categories": [c.removeprefix("Catégorie:") for c in fiche["categories"]],
        "extrait": textes["extrait"]["texte"] if textes["extrait"] else None,
        "secours": textes["secours"],
        "anglais": session.cartes_en_anglais and not textes["secours"] and fiche["traduction"] is not None,
        "chargement": chargement,
        "reseau": session.reseau_actif,
    }


def _completer(session: profil.Session, page_id: int, complet: bool) -> bool:
    """Télécharge en arrière-plan ce qui manque à une carte. Faux si rien ne manque."""
    demande = session.reserver_telechargement(page_id, complet)
    if demande is None:
        return False
    fiche = demande["fiche"]

    def fini(resultat: dict[str, Any] | None) -> None:
        import aqt

        if profil.session is not session or not session.prete:
            return  # le profil a changé entre-temps
        erreur = resultat["erreur"] if resultat else t("Le téléchargement a échoué.")
        try:
            session.ranger_telechargement(fiche, resultat)
        except (ErreurBase, sqlite3.Error):
            journal.exception("Fiche %s non enregistrée", page_id)
            erreur = t("L'article n'a pas pu être enregistré.")
        fenetre = aqt.dialogs.getInstance("MediWiki")
        if fenetre is not None and fenetre.web is not None:
            fenetre.web.eval(f"MediWiki.ficheCompletee({page_id}, {json.dumps(erreur)})")

    session.telechargeur.ajouter(
        lambda: consultation.telecharger(
            session.client, fiche, demande["besoins"], profil.DOSSIER_IMAGES, demande["proteges"], complet
        ),
        fini,
    )
    return True


def _etiqueter(donnees: Any) -> dict[str, Any]:
    """Pose une étiquette par son nom, ou en retire une par son identifiant."""
    donnees = _dictionnaire(donnees)
    session, page_id = _session_prete(), _entier(donnees, "page_id")
    if session.cartes.carte(page_id) is None:
        raise ErreurBase(t("Seules les cartes obtenues peuvent être étiquetées."))
    if "retirer" in donnees:
        session.etiquettes.retirer(page_id, _entier(donnees, "retirer"))
    else:
        session.etiquettes.poser(page_id, donnees.get("nom"))
    return {"carte": session.etiquettes.de(page_id), "toutes": session.etiquettes.toutes()}


def _etiqueter_selection(donnees: Any) -> dict[str, Any]:
    """Pose ou retire une étiquette sur plusieurs cartes, puis dit ce qu'elles portent."""
    donnees = _dictionnaire(donnees)
    articles = donnees.get("articles")
    if not isinstance(articles, list) or any(type(i) is not int for i in articles):
        raise ErreurBase(t("Demande illisible."))
    session = _session_prete()
    obtenues = {e.page_id for e in session.galerie.entrees if e.obtenue_ms is not None}
    if not obtenues.issuperset(articles):
        raise ErreurBase(t("Seules les cartes obtenues peuvent être étiquetées."))
    if "retirer" in donnees:
        session.etiquettes.retirer_de(articles, _entier(donnees, "retirer"))
    elif "nom" in donnees:
        if not articles:
            raise ErreurBase(t("Sélectionner au moins une carte."))
        session.etiquettes.poser_sur(articles, donnees["nom"])
    return {"portees": session.etiquettes.portees(articles), "toutes": session.etiquettes.toutes()}


def _modifier_etiquette(donnees: Any) -> dict[str, Any]:
    """Renomme une étiquette, ou la supprime si aucun nom n'est donné."""
    donnees = _dictionnaire(donnees)
    session, etiquette = _session_prete(), _entier(donnees, "id")
    if donnees.get("nom") is None:
        session.etiquettes.supprimer(etiquette)
    else:
        session.etiquettes.renommer(etiquette, donnees["nom"])
    return {"toutes": session.etiquettes.toutes()}


def _avis(donnees: Any) -> dict[str, Any]:
    donnees = _dictionnaire(donnees)
    avis, page_id = donnees.get("avis"), _entier(donnees, "page_id")
    if avis not in ("hors_sujet", None):
        raise ErreurBase(t("Demande illisible."))
    _session_catalogue().donner_avis(page_id, avis)
    return _fiche({"page_id": page_id})


ACTIONS = {
    "catalogue": _catalogue,
    "explorer": _explorer,
    "reverifier": _reverifier,
    "chercher": _chercher,
    "fiche": _fiche,
    "avis": _avis,
    "etiqueter": _etiqueter,
    "etiqueter_selection": _etiqueter_selection,
    "modifier_etiquette": _modifier_etiquette,
    "accueil": _accueil,
    "galerie": _galerie,
    "domaines": _liste_domaines,
    "recompenses": _recompenses,
    "statistiques": _statistiques,
    "completer": _completer_cartes,
    "actualiser_raretes": _actualiser_raretes,
    "etat": lambda _donnees: etat(),
    "enregistrer": _enregistrer,
    "restaurer": _restaurer,
    "dossier": _ouvrir_dossier,
    "diagnostic": _diagnostic,
    "copie": _copie,
    "ouvrir": _ouvrir,
    "reveler": _reveler,
    "booster": _booster,
    "trancher": _trancher,
}


def traiter(message: str) -> dict[str, Any] | None:
    if not message.startswith(PREFIXE):
        return None
    action, _, corps = message.removeprefix(PREFIXE).partition(":")
    if action not in ACTIONS:
        return {"erreur": t("Action inconnue.")}
    debut = time.perf_counter()
    try:
        return ACTIONS[action](json.loads(corps) if corps else None)
    except (ErreurParametre, ErreurBase, ErreurBooster) as erreur:
        return {"erreur": str(erreur)}
    except (sqlite3.Error, OSError, ValueError) as erreur:
        journal.exception("Action %s en échec", action)
        return {"erreur": t("L'opération a échoué : {erreur}", erreur=erreur)}
    except Exception as erreur:
        # Bogue de MediWiki : noté en entier, et montré, plutôt qu'un écran muet.
        journal.exception("Action %s : erreur inattendue", action)
        return {"erreur": t("Erreur inattendue ({nom}). Réglages > Copier le diagnostic.", nom=type(erreur).__name__)}
    finally:
        journal.debug("Action %s : %.0f ms", action, 1000 * (time.perf_counter() - debut))
