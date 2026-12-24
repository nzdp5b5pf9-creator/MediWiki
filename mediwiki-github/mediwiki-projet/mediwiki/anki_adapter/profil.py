"""Données MediWiki du profil Anki ouvert."""

from __future__ import annotations

import logging
import platform
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import aqt

from .. import langue
from ..langue import t
from ..catalogue import consultation, consultations, regles
from ..catalogue.exploration import Exploration
from ..catalogue.traduction import Traducteur
from ..donnees import controle, sauvegarde
from ..donnees.base import CATALOGUE_INITIAL, NOM_FICHIER, Base, BaseCatalogue
from ..donnees.depot_cartes import DepotCartes
from ..donnees.depot_catalogue import DepotCatalogue, cle
from ..donnees.depot_etiquettes import DepotEtiquettes
from ..donnees.depots import (
    DepotAvis,
    DepotCollection,
    DepotParametres,
    DepotProgression,
)
from ..donnees.erreurs import ErreurBase
from ..metier import cartes as modele
from ..metier import recompenses
from ..metier.galerie import Entree, Galerie
from ..metier.compteur import INCONNUE, SYNCHRO, Compteur
from ..metier.parametres import Parametres
from ..metier.tirage import Boosters
from ..version import VERSION
from ..wikimedia import requetes
from ..wikimedia.client import Client, Reglages
from .historique import HistoriqueAnki
from .journal import journal
from .telechargeur import Telechargeur


DOSSIER_IMAGES = Path(__file__).resolve().parents[1] / "user_files" / "images"
# Adresse sous laquelle Anki sert ce dossier (voir setWebExports).
ADRESSE_IMAGES = f"/_addons/{__name__.split('.')[0]}/user_files/images/"

SANS_RARETE = {
    # Clés de langues/en.json, traduites à l'affichage.
    None: "Consultations pas encore mesurées",
    "peu": "Article récent : moins de {n} mois de consultations",
    "aucune": "Wikimedia n'a pas de statistiques pour cet article",
    "indisponible": "Statistiques indisponibles pour le moment",
    "ok": "Classement en attente",
}


class Session:
    """Ouverte avec un profil, fermée avec lui. Un profil = une base."""

    def __init__(self, nom_profil: str, dossier_profil: Path) -> None:
        self.nom_profil = nom_profil
        self.dossier = dossier_profil / "mediwiki"
        self.base = Base(self.dossier)
        self.erreur: ErreurBase | None = None
        self.parametres = Parametres(DepotParametres(self.base))
        self.collection = DepotCollection(self.base)
        self.historique = HistoriqueAnki()
        self.compteur = Compteur(
            DepotProgression(self.base),
            self.historique,
            lambda: self.parametres.tous()["reponses_par_booster"],
        )
        self.en_synchro = False
        # Anki annonce la fermeture avant sa dernière synchronisation.
        self.en_fermeture = False

        self._base_catalogue = BaseCatalogue(
            self.dossier, CATALOGUE_INITIAL, lambda: self.cartes.version_connue()
        )
        self.catalogue = DepotCatalogue(self._base_catalogue)
        self.erreur_catalogue: str | None = None
        self.cartes = DepotCartes(self.base)
        self.etiquettes = DepotEtiquettes(self.base)
        self.boosters = Boosters(self.cartes, self.catalogue, lambda i: self.carte(i).page())
        self._en_telechargement: set[int] = set()
        self._galerie: tuple[Any, Galerie] | None = None
        self.avis = DepotAvis(self.base)
        self._avis_connus: dict[int, str] = {}  # lu aussi par l'exploration
        # Copie des réglages : l'exploration ne peut pas lire collection.db.
        self._reseau = Reglages("", 60, 20, False)
        self.client = Client(VERSION, lambda: self._reseau)
        self.exploration = Exploration(self.dossier, self.client, self._avis_connus, journal)
        self.telechargeur = Telechargeur(lambda f: aqt.mw.taskman.run_on_main(f))
        self.traducteur = Traducteur(
            self.dossier, self.client, lambda: aqt.mw.taskman.run_on_main(self._titres_arrives), journal
        )
        self._cartes_en_anglais = False
        self._titres_vus = 0  # change quand des titres anglais arrivent

    @property
    def prete(self) -> bool:
        return self.erreur is None and self.base.ouverte

    def ouvrir(self) -> None:
        self.erreur = None
        nouvelle = not self.base.chemin.exists()
        try:
            self.base.ouvrir()
        except ErreurBase as erreur:
            # L'erreur s'affiche dans la fenêtre MediWiki ; Anki continue.
            self.erreur = erreur
            journal.error("Base inutilisable : %s", erreur, exc_info=True)
            # Réglage illisible : l'erreur s'affiche dans la langue d'Anki.
            langue.choisir(langue.FRANCAIS if langue_d_anki() == langue.FRANCAIS else langue.ANGLAIS)
            return
        if nouvelle and LANGUE_INITIALE != langue.FRANCAIS:
            # Une collection plus ancienne, sans ce réglage, reste en français.
            self.parametres.modifier({"langue": LANGUE_INITIALE, "langue_cartes": LANGUE_INITIALE})
        self._lire_langues()
        self.regler_journal()
        self.compteur.demarrer()
        self._ouvrir_catalogue()
        self._retirer_ancien_banc_d_essai()
        journal.info(
            "Profil ouvert : MediWiki %s, schéma %s, %d révisions, %d cartes, %d boosters débloqués",
            VERSION, self.base.version, self.compteur.total, self.cartes.nombre_visibles(),
            self.cartes.compter()[0],
        )

    def _retirer_ancien_banc_d_essai(self) -> None:
        """Les versions 0.x gardaient des données simulées dans ce dossier."""
        ancien = self.dossier / "essai"
        if ancien.is_dir():
            shutil.rmtree(ancien, ignore_errors=True)
            journal.info("Données simulées d'une ancienne version supprimées")

    def _ouvrir_catalogue(self) -> None:
        """Un catalogue illisible ne doit jamais bloquer la collection."""
        self._lire_reglages_reseau()
        self.erreur_catalogue = None
        try:
            self._base_catalogue.ouvrir()
            if self._base_catalogue.reconstruite:
                journal.error("Le catalogue était endommagé : mis de côté, un nouveau commence")
            self._avis_connus.update(self.avis.tous())
            if self._base_catalogue.echec_amorcage:
                journal.error("Catalogue fourni inutilisable : %s", self._base_catalogue.echec_amorcage)
            if self._base_catalogue.amorcee:
                journal.info("Catalogue fourni installé : %s", self.catalogue.statistiques())
                for page_id, avis in self._avis_connus.items():
                    if avis == "hors_sujet" and self.catalogue.fiche(page_id):
                        self.catalogue.appliquer_avis(page_id, avis)
            version = str(self.cartes.version_connue())
            if self.catalogue.meta("version_min") != version:
                self.catalogue.noter(version_min=version)
            self._reprendre_exploration()
            if self.catalogue.meta("depart_le") and (
                self.catalogue.meta("specialites") != regles.VERSION_SPECIALITES
            ):
                self.exploration.demarrer(reclasser_seulement=True)
            self._traduire()
        except (ErreurBase, sqlite3.Error, OSError) as erreur:
            self.erreur_catalogue = str(erreur)
            journal.error("Catalogue inutilisable : %s", erreur, exc_info=True)

    def restaurer(self) -> str:
        if self.erreur is None or not self.erreur.restaurable:
            raise ErreurBase(t("Aucune restauration n'est nécessaire."))
        self.base.fermer()
        fichier = sauvegarde.restaurer(self.dossier, NOM_FICHIER)
        journal.warning("Collection restaurée depuis %s", fichier.name)
        self.ouvrir()
        return fichier.name

    # Événements d'Anki. Chacun rend le nombre de boosters gagnés.
    # ------------------------------------------------------------------

    def reponse(self, carte: int) -> int:
        # Une réponse à l'écran prouve qu'aucune synchronisation n'est en cours.
        self.en_synchro = False
        if not self.prete:
            return 0
        identifiant = self.historique.derniere_reponse(carte)
        if identifiant is None:  # prévisualisation
            return 0
        return self.compteur.reponse_locale(identifiant)

    def changement(self) -> int | None:
        """Annulation, rétablissement, import… None si l'historique est inchangé."""
        if not self.prete or self.en_synchro or not self.compteur.a_change():
            return None
        return self.compteur.relever(INCONNUE)

    def synchro_debut(self) -> None:
        if self.prete:
            # Classer d'abord ce qui était déjà là : ce ne sera pas « synchronisé ».
            self.compteur.relever(INCONNUE)
            self.en_synchro = True

    def synchro_fin(self) -> int:
        if not self.en_synchro:
            return 0
        self.en_synchro = False
        return self.compteur.relever(SYNCHRO) if self.prete else 0

    def reglages_modifies(self) -> int:
        self.regler_journal()
        self._lire_reglages_reseau()
        self._lire_langues()
        if not self._reseau.actif:
            self.exploration.arreter(0)
        self._traduire()
        if self._reseau.actif and self.erreur_catalogue is None:
            self._reprendre_exploration()
        return self.compteur.relever(INCONNUE)

    # Langue
    # ------------------------------------------------------------------

    @property
    def cartes_en_anglais(self) -> bool:
        return self._cartes_en_anglais and self.erreur_catalogue is None

    def _lire_langues(self) -> None:
        p = self.parametres.tous()
        langue.choisir(p["langue"])
        self._cartes_en_anglais = p["langue_cartes"] == langue.ANGLAIS

    def _traduire(self) -> None:
        """Demande les titres anglais qui manquent, ou arrête si on n'en veut plus."""
        if self._cartes_en_anglais and self._reseau.actif:
            self.traducteur.demarrer(self.cartes.fiches_wikidata())
        else:
            self.traducteur.arreter(0)

    def _titres_arrives(self) -> None:
        self._titres_vus += 1
        fenetre = aqt.dialogs.getInstance("MediWiki")
        if self is session and self.prete and fenetre is not None and fenetre.web is not None:
            fenetre.web.eval("MediWiki.titresArrives()")

    def textes(self, fiche: dict[str, Any]) -> dict[str, Any]:
        """Titre, description, introduction et adresse dans la langue des cartes.

        secours : cartes en anglais, mais introduction française faute d'article anglais.
        """
        textes = {k: fiche[k] for k in ("titre", "description", "extrait", "url")} | {"secours": False}
        traduction = fiche["traduction"]
        if not self.cartes_en_anglais or traduction is None:
            return textes
        if traduction["titre"]:
            textes["titre"] = traduction["titre"]
            textes["description"] = traduction["description"]
        if traduction["article"]:
            textes["url"] = requetes.adresse_anglaise(traduction["article"])
            textes["extrait"] = consultation.extrait_anglais(traduction)
        else:
            textes["description"] = traduction["description"] or fiche["description"]
            textes["secours"] = True
        return textes

    # Catalogue
    # ------------------------------------------------------------------

    def _lire_reglages_reseau(self) -> None:
        p = self.parametres.tous()
        self._reseau = Reglages(
            p["reseau_contact"], p["reseau_requetes_minute"],
            p["reseau_delai_secondes"], p["reseau_actif"],
        )

    @property
    def catalogue_reconstruit(self) -> bool:
        return self._base_catalogue.reconstruite

    @property
    def reseau_actif(self) -> bool:
        return self._reseau.actif

    def _reprendre_exploration(self) -> None:
        """Seulement si l'utilisateur l'a lancée et ne l'a pas mise en pause."""
        if (
            self._reseau.actif
            and self.catalogue.meta("souhaitee")
            and self.travail_restant()
        ):
            self.exploration.demarrer()

    def travail_restant(self) -> bool:
        return consultations.travail_restant(
            self.catalogue, datetime.now(timezone.utc).date()
        )

    def explorer(self, marche: bool) -> None:
        if marche and not self._reseau.actif:
            raise ErreurBase(t("L'accès à Wikipédia est désactivé dans les réglages."))
        if not marche:
            self.exploration.arreter()
        self.catalogue.noter(souhaitee="1" if marche else None)
        if marche:
            self._reprendre_exploration()

    def reverifier_catalogue(self) -> None:
        if not self._reseau.actif:
            raise ErreurBase(t("L'accès à Wikipédia est désactivé dans les réglages."))
        self.exploration.arreter()
        self.catalogue.tout_reverifier()
        self.explorer(True)
        self._traduire()

    def donner_avis(self, page_id: int, avis: str | None) -> None:
        fiche = self.catalogue.fiche(page_id)
        if fiche is None:
            raise ErreurBase(t("Cet article n'est plus dans le catalogue."))
        # La décision d'abord : le catalogue peut toujours être reconstruit.
        if avis is None:
            self.avis.retirer(page_id)
            self._avis_connus.pop(page_id, None)
        else:
            self.avis.donner(page_id, avis, fiche["titre"])
            self._avis_connus[page_id] = avis
        self.catalogue.appliquer_avis(page_id, avis)
        if avis is None:
            # Il faut le juger à nouveau, même si l'exploration était terminée.
            self.catalogue.noter(terminee_le=None)
        self._reprendre_exploration()

    def avis_de(self, page_id: int) -> str | None:
        return self._avis_connus.get(page_id)

    # Cartes
    # ------------------------------------------------------------------

    def fiche(self, page_id: int, meme_cachee: bool = False) -> dict[str, Any]:
        """L'article tel qu'on le connaît : catalogue, et collection s'il est obtenu.

        La rareté et les consultations d'une carte obtenue sont celles du tirage.
        Une carte reste lisible même si le catalogue a disparu.
        """
        possedee = self.cartes.carte(page_id, meme_cachee)
        fiche = self.catalogue.fiche(page_id) if self.erreur_catalogue is None else None
        if fiche is None:
            if possedee is None:
                raise ErreurBase(t("Cet article n'est plus dans le catalogue."))
            fiche = {k: possedee[k] for k in ("page_id", "titre", "description", "url", "wikidata_id")} | {
                "statut": "valide", "motif": None, "preuves": [], "categories": [],
                "decouvert_le": None, "specialites": [], "consultation": None, "rarete": None,
                "extrait": {"texte": possedee["extrait"], "recupere_le": possedee["obtenue_le"]}
                if possedee["extrait"] else None,
                "image": None,
            }
        if possedee is not None:
            fiche["specialites"] = fiche["specialites"] or possedee["specialites"]
            image = possedee["image"]
            # Une carte obtenue garde son image, même si l'article en change.
            if image and (fiche["image"] is None or image["etat"] == "ok"):
                etat = {"ok": "admise"}.get(image["etat"], image["etat"])
                fiche["image"] = image | {"etat": etat, "motif": "Licence non acceptée"}
        fiche["possedee"] = possedee
        fiche["traduction"] = self.catalogue.traduction(page_id) if self.cartes_en_anglais else None
        return fiche

    def niveaux(self) -> dict[int, tuple[str, str]]:
        """{niveau: (code, libellé)} dans la langue de l'interface."""
        return {n: (code, t(libelle)) for n, (code, libelle) in self.cartes.niveaux().items()}

    def carte(self, page_id: int) -> modele.Carte:
        return self.carte_de(self.fiche(page_id))

    def carte_de(self, fiche: dict[str, Any]) -> modele.Carte:
        possedee, image = fiche["possedee"], fiche["image"]
        rarete = mesure = sans_rarete = None
        if possedee is not None:
            code, libelle = self.niveaux()[possedee["niveau"]]
            rarete = modele.Rarete(
                possedee["niveau"], code, libelle, possedee["classement"],
                possedee["classement_le"], not possedee["complet"],
            )
            mesure = modele.Consultations(
                possedee["vues_12m"], possedee["mois"], possedee["debut"], possedee["fin"]
            )
        else:
            c = fiche["consultation"]
            if c and c["mois"]:
                mesure = modele.Consultations(c["total"], c["mois"], c["debut"], c["fin"])
            if fiche["statut"] != "valide":
                sans_rarete = t("Article retiré du catalogue")
            elif fiche["rarete"]:
                classement = self.catalogue.classement()
                niveau = fiche["rarete"]["niveau"]
                rarete = modele.Rarete(
                    niveau, *self.niveaux()[niveau], classement["version"],
                    classement["cree_le"], not classement["complet"],
                )
            else:
                sans_rarete = t(SANS_RARETE[c["etat"] if c else None], n=consultations.MOIS_MIN)
        montree = sans_image = None
        if image is None:
            sans_image = "Aucune image libre"
        elif image["etat"] == "refusee":
            sans_image = f"Image non affichée. {image['motif']}"
        else:
            locale = consultation.locale(image, DOSSIER_IMAGES)
            montree = modele.Image(
                ADRESSE_IMAGES + locale if locale else None,
                *(image[k] for k in ("largeur", "hauteur", "auteur", "licence", "licence_url", "source_url")),
                modele.est_schema(image["fichier"]),
            )
        textes = self.textes(fiche)
        extrait = textes["extrait"]
        return modele.Carte(
            page_id=fiche["page_id"],
            titre=textes["titre"],
            resume=modele.resumer(textes["description"], extrait["texte"] if extrait else None),
            specialites=tuple(
                t(regles.LIBELLES.get(s, s)) for s in fiche["specialites"] if s != regles.NON_CLASSE
            ),
            url=textes["url"],
            image=montree,
            sans_image=sans_image,
            consultations=mesure,
            rarete=rarete,
            sans_rarete=sans_rarete,
            obtenue_le=possedee["obtenue_le"] if possedee else None,
            etiquettes=tuple(self.etiquettes.de(fiche["page_id"])) if possedee else (),
        )

    def reserver_telechargement(self, page_id: int, complet: bool) -> dict[str, Any] | None:
        """La fiche et ce qui lui manque, ou None s'il n'y a rien à lancer."""
        if not self._reseau.actif or page_id in self._en_telechargement:
            return None
        fiche = self.fiche(page_id, meme_cachee=True)
        besoins = consultation.manque(fiche, DOSSIER_IMAGES, complet, self.cartes_en_anglais)
        if not any(besoins.values()):
            return None
        self._en_telechargement.add(page_id)
        return {"fiche": fiche, "besoins": besoins, "proteges": frozenset(
            consultation.empreinte(*image) for image in self.cartes.images()
        )}

    def ranger_telechargement(self, fiche: dict[str, Any], resultat: dict[str, Any] | None) -> None:
        page_id = fiche["page_id"]
        self._en_telechargement.discard(page_id)
        if resultat is None:
            return
        if self.erreur_catalogue is None:
            if resultat["traduction"]:
                self.catalogue.enregistrer_traductions(resultat["traduction"])
                self._titres_vus += 1
            if resultat["extrait_anglais"] is not None:
                self.catalogue.enregistrer_extrait_anglais(page_id, resultat["extrait_anglais"])
        if self.erreur_catalogue is None and self.catalogue.fiche(page_id):
            if resultat["extrait"]:
                self.catalogue.enregistrer_extrait(page_id, *resultat["extrait"])
            if resultat["image"]:
                self.catalogue.enregistrer_images({page_id: resultat["image"]})
        if (possedee := self.cartes.carte(page_id, meme_cachee=True)) is None:
            return
        image = None
        if resultat["image"]:
            trouvee, motif = resultat["image"]
            image = (trouvee or {}) | {
                "fichier": fiche["image"]["fichier"], "etat": "refusee" if motif else "admise",
            }
        elif possedee["image"] and possedee["image"]["etat"] == "attente" and (
            fiche["image"] and fiche["image"]["etat"] == "admise"
        ):
            image = fiche["image"]
        extrait = resultat["extrait"][0] if resultat["extrait"] else None
        self.cartes.completer(page_id, extrait, image)

    def empechement(self) -> str | None:
        if self.erreur_catalogue is not None:
            return t("Le catalogue ne peut pas être ouvert.")
        return self.boosters.empechement()

    def raretes_nouvelles(self) -> dict[int, tuple[int, int, int]]:
        """Cartes obtenues dont le classement en vigueur donne une autre rareté."""
        if self.erreur_catalogue is not None or self.catalogue.classement() is None:
            return {}
        actuelles = self.cartes.raretes()
        nouvelles = self.catalogue.niveaux(actuelles)
        return {i: v for i, v in nouvelles.items() if v[0] != actuelles[i]}

    def actualiser_raretes(self) -> None:
        if self.raretes_nouvelles():
            self.cartes.actualiser_raretes(
                self.catalogue.classement(), self.catalogue.niveaux(self.cartes.raretes())
            )

    # Vue d'ensemble et récompenses
    # ------------------------------------------------------------------

    @property
    def galerie(self) -> Galerie:
        """Gardée en mémoire tant que ni la collection ni le classement ne changent."""
        catalogue = self.catalogue if self.erreur_catalogue is None else None
        classement = catalogue.classement() if catalogue else None
        repere = (
            classement and (classement["version"], catalogue.nombre_candidats(), catalogue.meta("specialites_le")),
            self.cartes.nombre_visibles(),
            self.cartes.nombre_changements(),
            self.cartes_en_anglais and self._titres_vus,
        )
        if self._galerie is None or self._galerie[0] != repere:
            self._galerie = (repere, self._construire_galerie(catalogue, classement))
            self._decerner(self._galerie[1])
        return self._galerie[1]

    def _construire_galerie(self, catalogue: DepotCatalogue | None, classement: Any) -> Galerie:
        lignes = catalogue.entrees() if classement else []
        specialites = catalogue.specialites_de_tous() if classement else {}
        ensembles: dict[int, list[str]] = {}
        if classement:
            for code, (categorie, _) in recompenses.ENSEMBLES.items():
                for page_id in catalogue.membres_de(categorie):
                    ensembles.setdefault(page_id, []).append(code)
        entrees = {
            i: Entree(i, titre, forme, niveau, vues, tuple(specialites.get(i, ())), tuple(ensembles.get(i, ())), None)
            for i, titre, forme, niveau, vues in lignes
        }
        # Les cartes manquantes n'ont pas de titre à l'écran : seules les obtenues sont traduites.
        anglais = self.catalogue.titres_anglais() if self.cartes_en_anglais else {}
        # Une carte obtenue garde sa rareté, et reste même si l'article a disparu.
        for i, titre, niveau, vues, le, anciennes in self.cartes.entrees():
            forme = cle(titre)
            if i in anglais:
                # La recherche trouve les deux titres ; l'ordre alphabétique suit l'anglais.
                titre, forme = anglais[i][0], f"{anglais[i][1]}\n{forme}"
            entrees[i] = Entree(
                i, titre, forme, niveau, vues, tuple(specialites.get(i) or anciennes),
                tuple(ensembles.get(i, ())), datetime.fromisoformat(le).timestamp() * 1000,
            )
        return Galerie(list(entrees.values()), bool(classement and classement["complet"]))

    def liste_recompenses(self, galerie: Galerie, traduire: Any = t) -> list[recompenses.Recompense]:
        domaines = {i: regles.LIBELLES[i] for i in regles.DOMAINES} | {
            i: l for i, l, _ in regles.SPECIALITES
        }
        niveaux = {n: libelle for n, (_, libelle) in self.cartes.niveaux().items()}
        return recompenses.lister(galerie, domaines, niveaux, traduire)

    def _decerner(self, galerie: Galerie) -> None:
        deja = self.cartes.recompenses()
        # Toujours enregistrées en français : la langue peut changer ensuite.
        nouvelles = [r for r in self.liste_recompenses(galerie, langue.francais) if r.gagnee and r.code not in deja]
        if nouvelles:
            self.cartes.ajouter_recompenses(
                [(r.code, r.titre, r.description, r.obtenues, r.requises) for r in nouvelles]
            )

    # Données et diagnostic
    # ------------------------------------------------------------------

    def restaurer_copie(self, fichier: Path) -> None:
        """Remplace la collection. En cas d'échec, la précédente est remise en place."""
        sauvegarde.examiner(fichier, self.base.version_attendue)
        self.exploration.arreter()
        self.traducteur.arreter()
        self._base_catalogue.fermer()
        self.base.fermer()
        try:
            cote = sauvegarde.mettre_de_cote(self.base.chemin, self.dossier)
            sauvegarde.remplacer(self.base.chemin, fichier)
        except OSError:
            self._rouvrir()  # disque plein, par exemple : la collection n'a pas bougé
            raise
        self._rouvrir()
        if self.erreur is not None:
            erreur = self.erreur
            if cote is not None:
                sauvegarde.remplacer(self.base.chemin, cote)
                self._rouvrir()
            raise erreur
        journal.warning("Collection remplacée par la copie %s", fichier.name)

    def _rouvrir(self) -> None:
        self._base_catalogue.fermer()
        self._galerie = None
        self._avis_connus.clear()
        self.ouvrir()

    def regler_journal(self) -> None:
        """Le mode développeur note chaque étape dans le journal."""
        detaille = self.parametres.tous()["mode_developpeur"]
        journal.setLevel(logging.DEBUG if detaille else logging.INFO)

    def sauvegarder(self) -> None:
        """Copie du jour. Un échec est noté et n'empêche rien d'autre."""
        try:
            sauvegarde.quotidienne(self.base.connexion, self.dossier)
        except (sqlite3.Error, OSError):
            journal.exception("La sauvegarde a échoué")

    def diagnostic(self) -> str:
        """Texte à copier dans un message : ni titres de cartes, ni contenu d'Anki."""
        from anki.buildinfo import version as version_anki
        from aqt.qt import PYQT_VERSION_STR, qVersion

        lignes = [
            f"MediWiki {VERSION}, Anki {version_anki}, Python {platform.python_version()},"
            f" Qt {qVersion()}, PyQt {PYQT_VERSION_STR}, SQLite {sqlite3.sqlite_version}",
            f"Système : {platform.platform()}",
        ]
        if not self.prete:
            lignes.append(f"Collection : {self.erreur}")
        else:
            anomalies = controle.verifier(self.base)
            debloques, ouverts = self.cartes.compter()
            lignes += [
                f"Collection : schéma {self.base.version}, " + ("cohérente" if not anomalies else "; ".join(anomalies)),
                f"Compteur : {self.compteur.etat()}, {len(self.compteur.quarantaine())} lot en attente",
                f"Boosters : {debloques} débloqués, {ouverts} ouverts ; {self.cartes.nombre_visibles()} cartes",
            ]
        copie = sauvegarde.derniere(self.dossier)
        lignes.append(f"Dernière sauvegarde : {copie.name if copie else 'aucune'}")
        if self.erreur_catalogue is not None:
            lignes.append(f"Catalogue : {self.erreur_catalogue}")
        elif self._base_catalogue.ouverte:
            lignes += [
                f"Catalogue : {self.catalogue.statistiques()}",
                f"Classement : { {k: v for k, v in (self.catalogue.classement() or {}).items() if k != 'seuils'} }",
                f"Exploration : {self.exploration.etat()}, {self.client.requetes} requêtes depuis l'ouverture",
                f"Langues : interface {langue.courante()}, cartes {'en' if self._cartes_en_anglais else 'fr'},"
                f" titres anglais {self.catalogue.nombre_traductions()}, {self.traducteur.etat()}",
            ]
        journal_anki = aqt.mw.addonManager.logs_folder(__name__) / f"{__name__.split('.')[0]}.log"
        try:
            dernieres = journal_anki.read_text(encoding="utf-8", errors="replace").splitlines()[-40:]
        except OSError as erreur:
            dernieres = [f"journal illisible : {erreur}"]
        # Le nom du compte de l'ordinateur n'a pas à circuler.
        return "\n".join([*lignes, "", "Journal :", *dernieres]).replace(str(Path.home()), "~")

    def fermer(self) -> None:
        """La collection d'abord : rien de ce qui suit ne doit pouvoir l'en empêcher."""
        try:
            if self.base.ouverte:
                self.sauvegarder()
        finally:
            self.base.fermer()
            self.telechargeur.fermer()
            self.exploration.arreter()
            self.traducteur.arreter()
            self._base_catalogue.fermer()
            self.client.fermer()
        journal.info("Profil fermé")


def langue_d_anki() -> str:
    from anki.lang import current_lang

    return current_lang[:2]


# Langue d'une collection neuve, quelle que soit celle d'Anki.
LANGUE_INITIALE = langue.ANGLAIS

session: Session | None = None


def ouvrir_session(nom_profil: str, dossier_profil: str) -> None:
    global session
    fermer_session()
    session = Session(nom_profil, Path(dossier_profil))
    session.ouvrir()


def fermer_session() -> None:
    global session
    if session is not None:
        session.fermer()
        session = None
