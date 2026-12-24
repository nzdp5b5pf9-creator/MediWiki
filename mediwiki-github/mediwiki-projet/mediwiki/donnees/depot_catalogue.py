"""Lecture et écriture de catalogue.db."""

from __future__ import annotations

import json
import sqlite3
import unicodedata
from collections.abc import Iterable
from typing import Any

from .base import Base, maintenant

PAR_PAGE = 40
TRANCHE = 500


def cle(titre: str) -> str:
    """Forme de recherche : sans accent, sans majuscule, « œ » lu « oe »."""
    decompose = unicodedata.normalize("NFKD", titre.casefold())
    sans_accent = "".join(c for c in decompose if not unicodedata.combining(c))
    return sans_accent.replace("œ", "oe").replace("æ", "ae").replace("’", "'")


class DepotCatalogue:
    def __init__(self, base: Base) -> None:
        self._base = base

    # Repères
    # ------------------------------------------------------------------

    def meta(self, nom: str) -> str | None:
        ligne = self._base.connexion.execute(
            "SELECT valeur FROM meta WHERE cle = ?", (nom,)
        ).fetchone()
        return ligne[0] if ligne else None

    def noter(self, **valeurs: str | None) -> None:
        with self._base.transaction() as c:
            self._noter(c, valeurs)

    @staticmethod
    def _noter(c: sqlite3.Connection, valeurs: dict[str, str | None]) -> None:
        for nom, valeur in valeurs.items():
            if valeur is None:
                c.execute("DELETE FROM meta WHERE cle = ?", (nom,))
            else:
                c.execute(
                    "INSERT INTO meta VALUES(?, ?) ON CONFLICT(cle) DO UPDATE SET valeur = excluded.valeur",
                    (nom, valeur),
                )

    # Catégories
    # ------------------------------------------------------------------

    def ajouter_categories(
        self, categories: Iterable[tuple[int, str]], profondeur: int, origine: str,
        ignorees: Iterable[str] = (), **meta: str | None,
    ) -> None:
        with self._base.transaction() as c:
            c.executemany(
                "INSERT INTO categorie(categorie_id, titre, profondeur, origine, statut, decouverte_le)"
                " VALUES(?, ?, ?, ?, 'a_explorer', ?) ON CONFLICT(categorie_id) DO UPDATE SET"
                " titre = excluded.titre",
                [(i, t, profondeur, origine, maintenant()) for i, t in categories],
            )
            c.executemany("INSERT OR IGNORE INTO categorie_absente VALUES(?)", [(t,) for t in ignorees])
            self._noter(c, meta)

    def prochaine_categorie(self) -> sqlite3.Row | None:
        """Celle qui est commencée, sinon la moins profonde."""
        c = self._base.connexion
        return (
            c.execute("SELECT * FROM categorie WHERE statut = 'en_cours' LIMIT 1").fetchone()
            or c.execute(
                "SELECT * FROM categorie WHERE statut = 'a_explorer'"
                " ORDER BY profondeur, categorie_id LIMIT 1"
            ).fetchone()
        )

    def profondeur_atteinte(self) -> int:
        return self._base.connexion.execute(
            "SELECT coalesce(max(profondeur), 0) FROM categorie WHERE statut IN('exploree','en_cours')"
        ).fetchone()[0]

    def ecarter_categorie(self, categorie_id: int, motif: str) -> None:
        with self._base.transaction() as c:
            c.execute(
                "UPDATE categorie SET statut = 'ecartee', motif = ?, suite = NULL WHERE categorie_id = ?",
                (motif, categorie_id),
            )

    def rendement_parents(self, categorie_id: int) -> list[tuple[int, int]]:
        """Pour chaque catégorie parente : (articles jugés, articles médicaux)."""
        return [
            (ligne[0], ligne[1] or 0)
            for ligne in self._base.connexion.execute(
                "SELECT count(a.page_id), sum(a.statut IN('valide','a_revoir')) FROM categorie_lien l"
                " JOIN categorie p ON p.categorie_id = l.parent_id"
                " LEFT JOIN appartenance ap ON ap.titre = p.titre"
                " LEFT JOIN article a ON a.page_id = ap.page_id AND a.statut <> 'decouvert'"
                " WHERE l.enfant_id = ? GROUP BY l.parent_id",
                (categorie_id,),
            )
        ]

    def enregistrer_membres(
        self,
        categorie: sqlite3.Row,
        articles: list[tuple[int, str]],
        sous_categories: list[tuple[int, str, str | None]],
        suite: str | None,
    ) -> None:
        """Une page de résultats et le point de reprise, dans la même transaction."""
        date, parent = maintenant(), categorie["categorie_id"]
        with self._base.transaction() as c:
            c.executemany(
                "INSERT INTO article(page_id, titre, titre_cle, statut, decouvert_le)"
                " VALUES(?, ?, ?, 'decouvert', ?) ON CONFLICT(page_id) DO UPDATE SET"
                " titre = excluded.titre, titre_cle = excluded.titre_cle, a_traiter = 1"
                " WHERE titre <> excluded.titre",
                [(i, t, cle(t), date) for i, t in articles],
            )
            for enfant, titre, motif in sous_categories:
                c.execute(
                    "INSERT INTO categorie(categorie_id, titre, profondeur, origine, statut, motif, decouverte_le)"
                    " VALUES(?, ?, ?, 'sous_categorie', ?, ?, ?)"
                    " ON CONFLICT(categorie_id) DO UPDATE SET titre = excluded.titre",
                    (enfant, titre, categorie["profondeur"] + 1,
                     "ecartee" if motif else "a_explorer", motif, date),
                )
                nouveau = c.execute(
                    "INSERT OR IGNORE INTO categorie_lien VALUES(?, ?)", (parent, enfant)
                ).rowcount
                if nouveau:  # un autre chemin y mène : la branche mérite un nouvel examen
                    c.execute(
                        "UPDATE categorie SET statut = 'a_explorer', motif = NULL"
                        " WHERE categorie_id = ? AND motif = 'sans_rendement'",
                        (enfant,),
                    )
            c.execute(
                "UPDATE categorie SET statut = ?, suite = ?, exploree_le = ? WHERE categorie_id = ?",
                ("en_cours" if suite else "exploree", suite, None if suite else date, parent),
            )

    def connexes(self, minimum: int) -> list[str]:
        """Catégories partagées par des articles validés, encore inconnues."""
        return [
            ligne[0]
            for ligne in self._base.connexion.execute(
                "SELECT ap.titre FROM appartenance ap JOIN article a USING(page_id)"
                " WHERE a.statut = 'valide'"
                " AND NOT EXISTS(SELECT 1 FROM categorie c WHERE c.titre = ap.titre)"
                " AND NOT EXISTS(SELECT 1 FROM categorie_absente x WHERE x.titre = ap.titre)"
                " GROUP BY ap.titre HAVING count(*) >= ? ORDER BY count(*) DESC, ap.titre",
                (minimum,),
            )
        ]

    def graphe(self) -> tuple[dict[int, str], dict[int, list[int]]]:
        c = self._base.connexion
        enfants: dict[int, list[int]] = {}
        for parent, enfant in c.execute("SELECT parent_id, enfant_id FROM categorie_lien"):
            enfants.setdefault(parent, []).append(enfant)
        return dict(map(tuple, c.execute("SELECT categorie_id, titre FROM categorie"))), enfants

    # Articles à traiter
    # ------------------------------------------------------------------

    def nombre_a_traiter(self) -> int:
        return self._base.connexion.execute(
            "SELECT count(*) FROM article WHERE a_traiter = 1"
        ).fetchone()[0]

    def a_traiter(self, nombre: int) -> dict[int, str]:
        return dict(
            map(tuple, self._base.connexion.execute(
                "SELECT page_id, titre FROM article WHERE a_traiter = 1 ORDER BY page_id LIMIT ?",
                (nombre,),
            ))
        )

    def enregistrer_articles(self, articles: list[dict[str, Any]]) -> None:
        date = maintenant()
        with self._base.transaction() as c:
            for a in articles:
                c.execute(
                    "UPDATE article SET titre = ?, titre_cle = ?, url = coalesce(?, url),"
                    " description = ?, wikidata_id = ?, revision_id = ?, statut = ?, motif = ?,"
                    " preuves = ?, a_traiter = 0, traite_le = ? WHERE page_id = ?",
                    (a["titre"], cle(a["titre"]), a["url"], a["description"], a["wikidata_id"],
                     a["revision_id"], a["statut"], a["motif"],
                     json.dumps(a["preuves"], ensure_ascii=False), date, a["page_id"]),
                )
                c.execute("DELETE FROM appartenance WHERE page_id = ?", (a["page_id"],))
                c.executemany(
                    "INSERT OR IGNORE INTO appartenance VALUES(?, ?)",
                    [(a["page_id"], t) for t in a["categories"]],
                )
                self._classer(c, a["page_id"], a["specialites"])
                if a["image"]:
                    c.execute(
                        "INSERT INTO image(page_id, fichier, etat) VALUES(?, ?, 'attente')"
                        " ON CONFLICT(page_id) DO UPDATE SET fichier = excluded.fichier,"
                        " etat = 'attente', motif = NULL"
                        " WHERE fichier <> excluded.fichier",
                        (a["page_id"], a["image"]),
                    )
                else:
                    c.execute("DELETE FROM image WHERE page_id = ?", (a["page_id"],))

    @staticmethod
    def _classer(c: sqlite3.Connection, page_id: int, specialites: list[tuple[str, bool]]) -> None:
        c.execute("DELETE FROM article_specialite WHERE page_id = ?", (page_id,))
        c.executemany(
            "INSERT INTO article_specialite VALUES(?, ?, ?)",
            [(page_id, s, int(principale)) for s, principale in specialites],
        )

    def appartenances(self, apres: int) -> dict[int, list[str]]:
        """Catégories des articles validés, par tranches d'identifiants."""
        resultat: dict[int, list[str]] = {}
        for page_id, titre in self._base.connexion.execute(
            "SELECT a.page_id, ap.titre FROM (SELECT page_id FROM article"
            " WHERE page_id > ? AND statut = 'valide' ORDER BY page_id LIMIT ?) a"
            " LEFT JOIN appartenance ap USING(page_id) ORDER BY a.page_id",
            (apres, TRANCHE),
        ):
            resultat.setdefault(page_id, [])
            if titre is not None:
                resultat[page_id].append(titre)
        return resultat

    def reclasser(self, specialites: dict[int, list[tuple[str, bool]]]) -> None:
        with self._base.transaction() as c:
            for page_id, liste in specialites.items():
                self._classer(c, page_id, liste)

    def tout_reverifier(self) -> None:
        """Repart des mêmes catégories. Rien n'est effacé pendant la mise à jour."""
        with self._base.transaction() as c:
            c.execute(
                "UPDATE categorie SET statut = 'a_explorer', motif = NULL, suite = NULL"
                " WHERE statut = 'exploree' OR motif = 'sans_rendement'"
            )
            c.execute("UPDATE article SET a_traiter = 1")
            c.execute("DELETE FROM categorie_absente")
            # L'article anglais a pu être écrit entre-temps.
            c.execute("DELETE FROM traduction WHERE article IS NULL")
            self._noter(c, {"terminee_le": None, "campagne": None})

    # Avis de l'utilisateur
    # ------------------------------------------------------------------

    def appliquer_avis(self, page_id: int, avis: str | None) -> None:
        """« hors_sujet » retire l'article ; None le fait juger à nouveau."""
        with self._base.transaction() as c:
            if avis is None:  # le jugement automatique sera refait
                c.execute(
                    "UPDATE article SET statut = 'decouvert', motif = NULL, a_traiter = 1 WHERE page_id = ?",
                    (page_id,),
                )
            else:
                c.execute("UPDATE article SET statut = 'rejete', motif = 'avis' WHERE page_id = ?", (page_id,))

    # Images et introductions
    # ------------------------------------------------------------------

    def images_en_attente(self, nombre: int) -> dict[int, str]:
        return dict(
            map(tuple, self._base.connexion.execute(
                "SELECT page_id, fichier FROM image WHERE etat = 'attente' ORDER BY page_id LIMIT ?",
                (nombre,),
            ))
        )

    def nombre_images_en_attente(self) -> int:
        return self._base.connexion.execute(
            "SELECT count(*) FROM image WHERE etat = 'attente'"
        ).fetchone()[0]

    def enregistrer_images(self, images: dict[int, tuple[dict[str, Any] | None, str | None]]) -> None:
        """{article: (métadonnées, motif de refus)}"""
        date = maintenant()
        with self._base.transaction() as c:
            for page_id, (image, motif) in images.items():
                image = image or {}
                c.execute(
                    "UPDATE image SET etat = ?, motif = ?, depot = ?, url = ?, largeur = ?, hauteur = ?,"
                    " auteur = ?, licence = ?, licence_url = ?, source_url = ?, verifiee_le = ?"
                    " WHERE page_id = ?",
                    ("refusee" if motif else "admise", motif,
                     *(image.get(k) for k in ("depot", "url", "largeur", "hauteur", "auteur",
                                              "licence", "licence_url", "source_url")),
                     date, page_id),
                )

    def enregistrer_extrait(self, page_id: int, texte: str, revision: int) -> None:
        with self._base.transaction() as c:
            c.execute(
                "INSERT INTO extrait VALUES(?, ?, ?, ?) ON CONFLICT(page_id) DO UPDATE SET"
                " texte = excluded.texte, revision_id = excluded.revision_id,"
                " recupere_le = excluded.recupere_le",
                (page_id, texte, revision, maintenant()),
            )

    # Anglais
    # ------------------------------------------------------------------

    def a_traduire(self, nombre: int) -> dict[int, str]:
        """{article: fiche Wikidata} des articles validés jamais demandés en anglais."""
        return dict(
            map(tuple, self._base.connexion.execute(
                "SELECT page_id, wikidata_id FROM article a WHERE statut = 'valide'"
                " AND wikidata_id IS NOT NULL"
                " AND NOT EXISTS(SELECT 1 FROM traduction x WHERE x.page_id = a.page_id) LIMIT ?",
                (nombre,),
            ))
        )

    def traduites(self) -> set[int]:
        """Articles déjà demandés, traduits ou non."""
        return {l[0] for l in self._base.connexion.execute("SELECT page_id FROM traduction")}

    def titres_anglais(self) -> dict[int, tuple[str, str]]:
        """{article: (titre, clé)}"""
        return {
            l[0]: (l[1], l[2]) for l in self._base.connexion.execute(
                "SELECT page_id, titre, titre_cle FROM traduction WHERE titre IS NOT NULL")
        }

    def nombre_traductions(self) -> tuple[int, int]:
        """(articles demandés, articles à demander en tout)"""
        return tuple(self._base.connexion.execute(
            "SELECT count(x.page_id), count(*) FROM article LEFT JOIN traduction x USING(page_id)"
            " WHERE statut = 'valide' AND wikidata_id IS NOT NULL"
        ).fetchone())

    def traduction(self, page_id: int) -> dict[str, Any] | None:
        ligne = self._base.connexion.execute(
            "SELECT * FROM traduction WHERE page_id = ?", (page_id,)
        ).fetchone()
        return dict(ligne) if ligne else None

    def enregistrer_traductions(self, trouvees: dict[int, Any]) -> None:
        """{article: (titre, description, article anglais), ou None s'il n'y a rien}"""
        date = maintenant()
        with self._base.transaction() as c:
            for page_id, trouvee in trouvees.items():
                titre, description, article = trouvee or (None, None, None)
                c.execute(
                    "INSERT INTO traduction(page_id, titre, titre_cle, description, article, verifiee_le)"
                    " VALUES(?, ?, ?, ?, ?, ?) ON CONFLICT(page_id) DO UPDATE SET titre = excluded.titre,"
                    " titre_cle = excluded.titre_cle, description = excluded.description,"
                    " article = excluded.article, verifiee_le = excluded.verifiee_le",
                    (page_id, titre, cle(titre) if titre else None, description, article, date),
                )

    def enregistrer_extrait_anglais(self, page_id: int, texte: str) -> None:
        with self._base.transaction() as c:
            c.execute("UPDATE traduction SET extrait = ?, recupere_le = ? WHERE page_id = ?",
                      (texte, maintenant(), page_id))

    # Consultations de Wikipédia et raretés
    # ------------------------------------------------------------------

    def a_mesurer(self, fin: str, nombre: int) -> list[tuple[int, str]]:
        """Articles validés sans mesure pour cette période, dans un ordre mélangé."""
        return [
            tuple(ligne)
            for ligne in self._base.connexion.execute(
                "SELECT a.page_id, a.titre FROM article a WHERE a.statut = 'valide' AND NOT EXISTS("
                " SELECT 1 FROM consultation c WHERE c.page_id = a.page_id AND c.fin = ?)"
                " ORDER BY (a.page_id * 2654435761) % 4294967296 LIMIT ?",
                (fin, nombre),
            )
        ]

    def renommages(self, page_id: int) -> list[tuple[str, str, str]]:
        return [
            tuple(ligne)
            for ligne in self._base.connexion.execute(
                "SELECT le, ancien, nouveau FROM renommage WHERE page_id = ? ORDER BY le", (page_id,)
            )
        ]

    def enregistrer_renommages(
        self, trouves: list[tuple[int, str, str, str]], **meta: str | None
    ) -> None:
        with self._base.transaction() as c:
            c.executemany("INSERT OR REPLACE INTO renommage VALUES(?, ?, ?, ?)", trouves)
            self._noter(c, meta)

    def enregistrer_consultation(
        self, page_id: int, debut: str, fin: str, etat: str, total: int, mois: int, titres: list[str]
    ) -> None:
        with self._base.transaction() as c:
            c.execute(
                "INSERT OR REPLACE INTO consultation VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                (page_id, debut, fin, etat, total, mois,
                 json.dumps(titres, ensure_ascii=False), maintenant()),
            )

    def vues_par_mois(self, fin: str) -> dict[int, float]:
        """La population classée : articles validés, avec assez de données."""
        return dict(
            map(tuple, self._base.connexion.execute(
                "SELECT c.page_id, 1.0 * c.total / c.mois FROM consultation c JOIN article a USING(page_id)"
                " WHERE a.statut = 'valide' AND c.etat = 'ok' AND c.fin = ?", (fin,)
            ))
        )

    def nombre_mesures(self, fin: str) -> int:
        return self.etats_consultations(fin).get("ok", 0)

    def etats_consultations(self, fin: str) -> dict[str, int]:
        return dict(
            map(tuple, self._base.connexion.execute(
                "SELECT c.etat, count(*) FROM consultation c JOIN article a USING(page_id)"
                " WHERE a.statut = 'valide' AND c.fin = ? GROUP BY c.etat", (fin,)
            ))
        )

    def classement(self) -> dict[str, Any] | None:
        ligne = self._base.connexion.execute(
            "SELECT * FROM classement ORDER BY version DESC LIMIT 1"
        ).fetchone()
        return dict(ligne) | {"seuils": json.loads(ligne["seuils"])} if ligne else None

    def enregistrer_classement(
        self, entete: dict[str, Any], seuils: list[dict[str, Any]], niveaux: dict[int, int]
    ) -> None:
        with self._base.transaction() as c:
            # « version_min » : dernière version connue de la collection, au cas où ce
            # catalogue aurait été reconstruit.
            version = 1 + max(
                c.execute("SELECT coalesce(max(version), 0) FROM classement").fetchone()[0],
                int(self.meta("version_min") or 0),
            )
            c.execute(
                "INSERT INTO classement VALUES(?, ?, ?, ?, ?, ?, ?)",
                (version, entete["cree_le"], entete["debut"], entete["fin"], entete["population"],
                 int(entete["complet"]), json.dumps(seuils)),
            )
            c.execute("DELETE FROM rarete")
            c.executemany(
                "INSERT INTO rarete VALUES(?, ?, ?)", [(i, version, n) for i, n in niveaux.items()]
            )

    def candidats(self) -> list[tuple[int, int, str | None]]:
        """(article, niveau, fiche Wikidata) de tout ce qui peut être tiré."""
        return [
            tuple(ligne)
            for ligne in self._base.connexion.execute(
                "SELECT r.page_id, r.niveau, a.wikidata_id FROM rarete r JOIN article a USING(page_id)"
                " WHERE a.statut = 'valide'"
            )
        ]

    def entrees(self) -> list[tuple[int, str, str, int, float]]:
        """(article, titre, clé, niveau, vues par mois) de tout ce qui peut être tiré."""
        return [
            tuple(ligne)
            for ligne in self._base.connexion.execute(
                "SELECT r.page_id, a.titre, a.titre_cle, r.niveau, 1.0 * c.total / max(c.mois, 1)"
                " FROM rarete r JOIN article a USING(page_id) JOIN consultation c USING(page_id)"
                " WHERE a.statut = 'valide'"
            )
        ]

    def specialites_de_tous(self) -> dict[int, list[str]]:
        resultat: dict[int, list[str]] = {}
        for page_id, specialite in self._base.connexion.execute(
            "SELECT page_id, specialite_id FROM article_specialite ORDER BY page_id, principale DESC"
        ):
            resultat.setdefault(page_id, []).append(specialite)
        return resultat

    def membres_de(self, categorie: str) -> list[int]:
        return [
            ligne[0] for ligne in self._base.connexion.execute(
                "SELECT page_id FROM appartenance WHERE titre = ?", (categorie,))
        ]

    def nombre_candidats(self) -> int:
        return self._base.connexion.execute(
            "SELECT count(*) FROM rarete JOIN article USING(page_id) WHERE statut = 'valide'"
        ).fetchone()[0]

    def niveaux(self, articles: Iterable[int]) -> dict[int, tuple[int, int, int]]:
        """{article: (niveau, total, mois)} dans le classement en vigueur."""
        resultat = {}
        for page_id in articles:
            ligne = self._base.connexion.execute(
                "SELECT r.niveau, c.total, c.mois FROM rarete r JOIN consultation c USING(page_id)"
                " WHERE page_id = ?", (page_id,)
            ).fetchone()
            if ligne:
                resultat[page_id] = tuple(ligne)
        return resultat

    # Consultation
    # ------------------------------------------------------------------

    def statistiques(self) -> dict[str, Any]:
        c = self._base.connexion
        categories = dict(map(tuple, c.execute("SELECT statut, count(*) FROM categorie GROUP BY statut")))
        return {
            "valides": c.execute("SELECT count(*) FROM article WHERE statut = 'valide'").fetchone()[0],
            "a_traiter": self.nombre_a_traiter(),
            "categories_explorees": categories.get("exploree", 0),
            "categories_restantes": categories.get("a_explorer", 0) + categories.get("en_cours", 0),
            "categories_ecartees": categories.get("ecartee", 0),
            "images": c.execute("SELECT count(*) FROM image WHERE etat = 'admise'").fetchone()[0],
            "terminee_le": self.meta("terminee_le"),
        }

    def par_specialite(self) -> dict[str, int]:
        return dict(
            map(tuple, self._base.connexion.execute(
                "SELECT specialite_id, count(*) FROM article_specialite s"
                " JOIN article a USING(page_id) WHERE a.statut = 'valide' GROUP BY specialite_id"
            ))
        )

    def chercher(
        self, texte: str, specialite: str | None, page: int,
        niveau: int | None = None, par_page: int = PAR_PAGE, anglais: bool = False,
    ) -> tuple[int, list[dict[str, Any]]]:
        """anglais : titres anglais quand ils existent. Le titre français reste cherchable."""
        conditions, valeurs = ["statut = 'valide'"], []
        table, champs, ordre = "article", "titre, description", "titre_cle"
        if anglais:
            table = "article LEFT JOIN traduction x USING(page_id)"
            champs = ("coalesce(x.titre, article.titre) AS titre,"
                      " coalesce(x.description, article.description) AS description")
            ordre = "coalesce(x.titre_cle, article.titre_cle)"
        if texte := cle(texte.strip()):
            conditions.append(f"(instr({ordre}, ?) > 0 OR instr(article.titre_cle, ?) > 0)")
            valeurs += [texte, texte]
        if specialite:
            conditions.append(
                "page_id IN(SELECT page_id FROM article_specialite WHERE specialite_id = ?)"
            )
            valeurs.append(specialite)
        if niveau is not None:
            conditions.append("page_id IN(SELECT page_id FROM rarete WHERE niveau = ?)")
            valeurs.append(niveau)
        ou = " WHERE " + " AND ".join(conditions)
        c = self._base.connexion
        total = c.execute(f"SELECT count(*) FROM {table}" + ou, valeurs).fetchone()[0]
        lignes = c.execute(
            f"SELECT page_id, {champs},"
            f" (SELECT niveau FROM rarete r WHERE r.page_id = article.page_id) AS niveau FROM {table}" + ou
            # Les titres qui commencent par le texte cherché d'abord.
            + f" ORDER BY instr({ordre}, ?) <> 1, {ordre} LIMIT ? OFFSET ?",
            [*valeurs, texte or titre_vide, par_page, page * par_page],
        )
        return total, [dict(ligne) for ligne in lignes]

    def fiche(self, page_id: int) -> dict[str, Any] | None:
        c = self._base.connexion
        article = c.execute("SELECT * FROM article WHERE page_id = ?", (page_id,)).fetchone()
        if article is None:
            return None
        fiche = dict(article)
        fiche["preuves"] = json.loads(fiche["preuves"] or "[]")
        fiche["categories"] = [
            ligne[0] for ligne in c.execute(
                "SELECT titre FROM appartenance WHERE page_id = ? ORDER BY titre", (page_id,))
        ]
        fiche["specialites"] = [
            ligne[0] for ligne in c.execute(
                "SELECT specialite_id FROM article_specialite WHERE page_id = ?"
                " ORDER BY principale DESC, specialite_id", (page_id,))
        ]
        for table in ("image", "extrait", "consultation", "rarete"):
            ligne = c.execute(f"SELECT * FROM {table} WHERE page_id = ?", (page_id,)).fetchone()
            fiche[table] = dict(ligne) if ligne else None
        return fiche


titre_vide = "\x00"  # n'apparaît dans aucun titre : l'ordre reste alphabétique
