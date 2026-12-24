"""Parcourt les catégories de Wikipédia et juge les articles trouvés.

Un « pas » = une étape courte, entièrement enregistrée avant la suivante. Une
coupure à n'importe quel moment ne perd que le pas en cours.
"""

from __future__ import annotations

import threading
from typing import Any

from ..donnees.base import maintenant
from ..donnees.depot_catalogue import DepotCatalogue
from ..langue import t
from ..wikimedia import requetes
from ..wikimedia.client import Client, Interrompu
from . import licences, regles, specialites, validateur

# Une branche dont les parents contiennent moins de 10 % d'articles médicaux
# s'est éloignée du sujet. Sous 5 articles jugés, on ne conclut pas.
RENDEMENT_MIN = 0.10
ECHANTILLON_MIN = 5
CONNEXES_MIN = 5
CONNEXES_PROFONDEUR = regles.PROFONDEUR_MAX - 2


class Explorateur:
    def __init__(
        self,
        depot: DepotCatalogue,
        client: Client,
        arret: threading.Event,
        avis: dict[int, str],
    ) -> None:
        self._depot = depot
        self._client = client
        self._arret = arret
        self._avis = avis
        self._distances: dict[str, dict[str, int]] | None = None
        self.activite = ""

    def pas(self) -> bool:
        """Avance d'une étape. Faux quand tout est exploré."""
        depot = self._depot
        if self.reclasser_si_besoin():
            return True
        if depot.meta("terminee_le"):
            if not depot.nombre_images_en_attente():
                return False
            self._images()
            return True
        if not depot.meta("depart_le"):
            self._partir()
            return True
        en_attente = depot.nombre_a_traiter()
        categorie = depot.prochaine_categorie()
        # Juger un niveau entier avant de descendre : c'est ce qui permet
        # d'abandonner les branches hors sujet.
        descend = categorie is None or categorie["profondeur"] > depot.profondeur_atteinte()
        if en_attente >= requetes.LOT or (en_attente and descend):
            self._juger()
        elif depot.nombre_images_en_attente() >= requetes.LOT or (
            categorie is None and depot.nombre_images_en_attente()
        ):
            self._images()
        elif categorie is not None:
            if descend:
                self._distances = None
            self._explorer(categorie)
        elif not self._connexes():
            self._reclasser()
            self._ecriture_permise()
            depot.noter(terminee_le=maintenant())
            return False
        return True

    def _ecriture_permise(self) -> None:
        """Après une demande d'arrêt, plus rien n'est écrit."""
        if self._arret.is_set():
            raise Interrompu

    # Catégories
    # ------------------------------------------------------------------

    def _partir(self) -> None:
        self.activite = t("Recherche des catégories de départ")
        trouvees = requetes.categories_par_titre(
            self._client, [f"Catégorie:{nom}" for nom in regles.DEPART], self._arret
        )
        self._ecriture_permise()
        self._depot.ajouter_categories(
            [(i, t) for t, i in trouvees.items()], 0, "depart",
            depart_le=maintenant(), specialites=regles.VERSION_SPECIALITES,
        )

    def _explorer(self, categorie: Any) -> None:
        identifiant = categorie["categorie_id"]
        self.activite = t("Exploration de « {nom} »", nom=validateur.nom_categorie(categorie["titre"]))
        if categorie["profondeur"] > regles.PROFONDEUR_MAX:
            self._ecriture_permise()
            return self._depot.ecarter_categorie(identifiant, "trop_profonde")
        if not categorie["suite"] and self._sterile(identifiant):
            self._ecriture_permise()
            return self._depot.ecarter_categorie(identifiant, "sans_rendement")
        membres = requetes.membres(self._client, identifiant, categorie["suite"], self._arret)
        self._ecriture_permise()
        if membres is None:
            return self._depot.ecarter_categorie(identifiant, "supprimee")
        self._depot.enregistrer_membres(
            categorie,
            membres.articles,
            [(i, t, validateur.branche_exclue(t)) for i, t in membres.categories],
            membres.suite,
        )

    def _sterile(self, categorie_id: int) -> bool:
        parents = self._depot.rendement_parents(categorie_id)
        return bool(parents) and all(
            juges >= ECHANTILLON_MIN and medicaux < RENDEMENT_MIN * juges
            for juges, medicaux in parents
        )

    def _connexes(self) -> bool:
        """Ajoute les catégories que des articles validés ont en commun."""
        self.activite = t("Recherche de catégories connexes")
        candidates = self._depot.connexes(CONNEXES_MIN)
        if not candidates:
            return False
        ignorees = [t for t in candidates if validateur.branche_exclue(t)]
        retenues = [t for t in candidates if t not in set(ignorees)][: requetes.LOT]
        trouvees = (
            requetes.categories_par_titre(self._client, retenues, self._arret) if retenues else {}
        )
        ignorees += [t for t in retenues if t not in trouvees]
        self._ecriture_permise()
        self._depot.ajouter_categories(
            [(i, t) for t, i in trouvees.items()], CONNEXES_PROFONDEUR, "connexe", ignorees
        )
        return True

    # Articles
    # ------------------------------------------------------------------

    def _juger(self) -> None:
        lot = self._depot.a_traiter(requetes.LOT)
        self.activite = t("Vérification de {n} articles", n=len(lot))
        pages = requetes.pages(self._client, list(lot), self._arret)
        verdicts: dict[int, validateur.Verdict] = {}
        for page_id in lot:
            page = pages[page_id]
            if motif := validateur.exclure_sans_wikidata(page):
                verdicts[page_id] = validateur.Verdict(validateur.REJETE, motif)
        restants = [i for i in lot if i not in verdicts]
        if restants:
            portails = requetes.portails(self._client, restants, regles.PORTAILS, self._arret)
            elements = {i: pages[i].get("pageprops", {}).get("wikibase_item") for i in restants}
            identifiants = sorted({q for q in elements.values() if q})
            entites = (
                requetes.entites(self._client, identifiants, self._arret) if identifiants else {}
            )
            for i in restants:
                verdicts[i] = validateur.juger(portails.get(i, set()), entites.get(elements[i]))
        fiches = [
            self._fiche(i, titre, pages[i], self._avec_avis(i, verdicts[i]))
            for i, titre in lot.items()
        ]
        self._ecriture_permise()
        self._depot.enregistrer_articles(fiches)

    def _avec_avis(self, page_id: int, verdict: validateur.Verdict) -> validateur.Verdict:
        avis = self._avis.get(page_id)
        # Une page disparue ou fusionnée ne peut plus devenir une carte.
        if avis is None or verdict.motif in ("supprime", "redirection"):
            return verdict
        if avis == "medical":
            return validateur.Verdict(validateur.VALIDE, None, verdict.preuves)
        return validateur.Verdict(validateur.REJETE, "avis", verdict.preuves)

    def _fiche(
        self, page_id: int, titre: str, page: dict[str, Any], verdict: validateur.Verdict
    ) -> dict[str, Any]:
        categories = [c["title"] for c in page.get("categories", [])]
        garde = verdict.statut == validateur.VALIDE
        return {
            "page_id": page_id,
            "titre": page.get("title", titre),
            "url": page.get("canonicalurl") or page.get("fullurl"),
            "description": page.get("description"),
            "wikidata_id": page.get("pageprops", {}).get("wikibase_item"),
            "revision_id": page.get("lastrevid"),
            "statut": verdict.statut,
            "motif": verdict.motif,
            "preuves": list(verdict.preuves),
            "categories": categories,
            "specialites": self._classer(categories) if garde else [],
            "image": page.get("pageimage", "").replace(" ", "_") if garde else None,
        }

    # Spécialités
    # ------------------------------------------------------------------

    def _classer(self, categories: list[str]) -> list[tuple[str, bool]]:
        if self._distances is None:
            titres, enfants = self._depot.graphe()
            par_id = specialites.distances(titres, enfants)
            self._distances = {titres[i]: d for i, d in par_id.items()}
        rattachements = []
        for titre in categories:
            # Une catégorie toute récente n'est pas encore dans le graphe calculé.
            connue = self._distances.get(titre) or specialites.directes(titre)
            if connue:
                rattachements.append(connue)
        return specialites.classer(rattachements)

    def reclasser_si_besoin(self) -> bool:
        """Après une mise à jour de l'extension qui change les spécialités."""
        if not self._depot.meta("depart_le") or (
            self._depot.meta("specialites") == regles.VERSION_SPECIALITES
        ):
            return False
        self._reclasser()
        return True

    def _reclasser(self) -> None:
        """Le graphe est complet : toutes les spécialités sont recalculées."""
        self.activite = t("Classement par spécialité")
        self._distances = None
        apres = 0
        while tranche := self._depot.appartenances(apres):
            self._ecriture_permise()
            self._depot.reclasser({i: self._classer(c) for i, c in tranche.items()})
            apres = max(tranche)
        self._ecriture_permise()
        self._depot.noter(specialites=regles.VERSION_SPECIALITES, specialites_le=maintenant())

    # Images
    # ------------------------------------------------------------------

    def _images(self) -> None:
        lot = self._depot.images_en_attente(requetes.LOT)
        self.activite = t("Vérification des licences de {n} images", n=len(lot))
        trouvees = requetes.images(self._client, sorted(set(lot.values())), self._arret)
        resultat: dict[int, tuple[dict[str, Any] | None, str | None]] = {}
        for page_id, fichier in lot.items():
            image = trouvees.get(fichier)
            motif = licences.examiner(image) if image else "Fichier introuvable"
            resultat[page_id] = (image, motif)
        self._ecriture_permise()
        self._depot.enregistrer_images(resultat)
