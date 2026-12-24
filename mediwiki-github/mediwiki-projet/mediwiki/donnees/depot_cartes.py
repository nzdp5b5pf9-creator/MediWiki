"""Vraies cartes : probabilités, tirages, collection. Tout est dans collection.db."""

from __future__ import annotations

import uuid
from typing import Any

from .base import Base, maintenant

CHAMPS_IMAGE = ("fichier", "depot", "url", "largeur", "hauteur", "auteur", "licence", "licence_url", "source_url")
# Seules les cartes révélées sont visibles : les autres restent une surprise.
VISIBLE = (
    " JOIN acquisition q USING(page_id) JOIN revelation v"
    " ON v.booster_id = q.booster_id AND v.position = q.position"
)


class DepotCartes:
    def __init__(self, base: Base) -> None:
        self._base = base

    # Probabilités
    # ------------------------------------------------------------------

    def chances(self) -> list[tuple[int, int]]:
        return [
            tuple(ligne)
            for ligne in self._base.connexion.execute(
                "SELECT niveau, dix_milliemes FROM probabilite_drop"
                " JOIN profil_drop USING(profil_id) WHERE actif = 1 ORDER BY niveau"
            )
        ]

    def niveaux(self) -> dict[int, tuple[str, str]]:
        return {
            l[0]: (l[1], l[2])
            for l in self._base.connexion.execute("SELECT niveau, code, libelle FROM niveau_rarete")
        }

    # Boosters
    # ------------------------------------------------------------------

    def compter(self) -> tuple[int, int]:
        return tuple(self._base.connexion.execute(
            "SELECT (SELECT count(*) FROM deblocage), (SELECT count(*) FROM booster)"
        ).fetchone())

    def prochain(self) -> int | None:
        return self._base.connexion.execute(
            "SELECT min(numero) FROM deblocage WHERE numero NOT IN (SELECT numero FROM booster)"
        ).fetchone()[0]

    def en_cours(self) -> int | None:
        return self._base.connexion.execute(
            "SELECT min(numero) FROM booster WHERE revele_le IS NULL"
        ).fetchone()[0]

    def possedees(self) -> tuple[set[int], set[str]]:
        """(articles, fiches Wikidata) déjà obtenus, même si la carte n'est pas révélée."""
        lignes = self._base.connexion.execute("SELECT page_id, wikidata_id FROM carte").fetchall()
        return {l[0] for l in lignes}, {l[1] for l in lignes if l[1]}

    def enregistrer_booster(
        self, numero: int, classement: dict[str, Any], cartes: list[dict[str, Any]]
    ) -> None:
        """Booster, cartes et acquisitions ensemble, ou rien."""
        instant, booster = maintenant(), str(uuid.uuid4())
        with self._base.transaction() as c:
            self._copier_classement(c, classement)
            c.execute(
                "INSERT INTO booster(booster_id, appareil_id, numero, ouvert_le, catalogue_version, profil_id)"
                " VALUES(?, (SELECT valeur FROM meta WHERE cle = 'appareil_id'), ?, ?, ?,"
                " (SELECT profil_id FROM profil_drop WHERE actif = 1))",
                (booster, numero, instant, classement["version"]),
            )
            for position, carte in enumerate(cartes, 1):
                page_id = carte["page_id"]
                c.execute(
                    "INSERT INTO carte(page_id, wikidata_id, titre, description, extrait, url,"
                    " revision_id, niveau, vues_12m, mois, classement, obtenue_le)"
                    " VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (page_id, carte["wikidata_id"], carte["titre"], carte["description"],
                     carte["extrait"], carte["url"], carte["revision_id"], carte["niveau"],
                     carte["vues"], carte["mois"], classement["version"], instant),
                )
                c.executemany(
                    "INSERT INTO carte_specialite VALUES(?, ?, ?)",
                    [(page_id, s, int(rang == 0)) for rang, s in enumerate(carte["specialites"])],
                )
                if carte["image"]:
                    self._ecrire_image(c, page_id, carte["image"])
                c.execute(
                    "INSERT INTO acquisition VALUES(?, ?, ?, ?, ?)",
                    (str(uuid.uuid4()), booster, page_id, position, instant),
                )
            # Un déclencheur refuse de sceller autre chose que cinq cartes.
            c.execute("UPDATE booster SET etat = 'scelle' WHERE booster_id = ?", (booster,))

    @staticmethod
    def _copier_classement(c: Any, classement: dict[str, Any]) -> None:
        c.execute(
            "INSERT OR IGNORE INTO classement VALUES(?, ?, ?, ?, ?, ?)",
            tuple(classement[k] for k in ("version", "cree_le", "debut", "fin", "population", "complet")),
        )

    def reveler(self, numero: int, positions: list[int]) -> None:
        instant = maintenant()
        with self._base.transaction() as c:
            c.executemany(
                "INSERT OR IGNORE INTO revelation SELECT booster_id, ?, ? FROM booster WHERE numero = ?",
                [(p, instant, numero) for p in positions],
            )
            c.execute(
                "UPDATE booster SET revele_le = ? WHERE numero = ? AND revele_le IS NULL AND 5 ="
                " (SELECT count(*) FROM revelation r WHERE r.booster_id = booster.booster_id)",
                (instant, numero),
            )

    def booster(self, numero: int) -> dict[str, Any] | None:
        """Le booster et ses cinq positions : [(position, article, révélée)]."""
        c = self._base.connexion
        entete = c.execute(
            "SELECT b.booster_id, numero, d.origine, d.debloque_le, b.ouvert_le AS ouverte_le,"
            " b.revele_le AS terminee_le FROM booster b JOIN deblocage d USING(numero) WHERE numero = ?",
            (numero,),
        ).fetchone()
        if entete is None:
            return None
        entete = dict(entete)
        positions = c.execute(
            "SELECT q.position, q.page_id, v.position IS NOT NULL FROM acquisition q"
            " LEFT JOIN revelation v USING(booster_id, position)"
            " WHERE q.booster_id = ? ORDER BY q.position", (entete.pop("booster_id"),)
        )
        return entete | {"positions": [(p, i, bool(r)) for p, i, r in positions]}

    def historique(self, limite: int = 200) -> list[dict[str, Any]]:
        return [
            dict(ligne)
            for ligne in self._base.connexion.execute(
                "SELECT numero, origine, debloque_le, b.ouvert_le AS ouverte_le, b.revele_le AS terminee_le"
                " FROM deblocage LEFT JOIN booster b USING(numero) ORDER BY numero DESC LIMIT ?",
                (limite,),
            )
        ]

    # Collection
    # ------------------------------------------------------------------

    def nombre_visibles(self) -> int:
        return self._base.connexion.execute("SELECT count(*) FROM carte" + VISIBLE).fetchone()[0]

    def visibles(self, debut: int, nombre: int) -> list[int]:
        """Les cartes obtenues, des plus récentes aux plus anciennes."""
        return [
            l[0]
            for l in self._base.connexion.execute(
                "SELECT page_id FROM carte" + VISIBLE + " ORDER BY v.revelee_le DESC, q.rowid DESC LIMIT ? OFFSET ?",
                (nombre, debut),
            )
        ]

    def carte(self, page_id: int, meme_cachee: bool = False) -> dict[str, Any] | None:
        """Une carte obtenue, telle qu'elle a été enregistrée, avec sa rareté figée."""
        c = self._base.connexion
        ligne = c.execute(
            "SELECT carte.*, k.debut, k.fin, k.cree_le AS classement_le, k.complet FROM carte"
            + ("" if meme_cachee else VISIBLE)
            + " LEFT JOIN classement k ON k.version = carte.classement WHERE carte.page_id = ?",
            (page_id,),
        ).fetchone()
        if ligne is None:
            return None
        carte = dict(ligne)
        carte["specialites"] = [
            l[0] for l in c.execute(
                "SELECT specialite_id FROM carte_specialite WHERE page_id = ?"
                " ORDER BY principale DESC, specialite_id", (page_id,))
        ]
        image = c.execute("SELECT * FROM image_cache WHERE page_id = ?", (page_id,)).fetchone()
        carte["image"] = dict(image) if image else None
        return carte

    def _ecrire_image(self, c: Any, page_id: int, image: dict[str, Any]) -> None:
        etat = {"admise": "ok", "refusee": "refusee"}.get(image["etat"], "attente")
        c.execute(
            "INSERT OR REPLACE INTO image_cache(page_id, etat, chemin_local, fichier, depot, url, largeur,"
            " hauteur, auteur, licence, licence_url, source_url) VALUES(?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (page_id, etat, *(image.get(k) for k in CHAMPS_IMAGE)),
        )

    def completer(self, page_id: int, extrait: str | None, image: dict[str, Any] | None) -> None:
        """Ce qui est arrivé après le tirage : introduction, licence de l'image."""
        with self._base.transaction() as c:
            if not c.execute("SELECT 1 FROM carte WHERE page_id = ?", (page_id,)).fetchone():
                return
            if extrait:
                c.execute("UPDATE carte SET extrait = ? WHERE page_id = ?", (extrait, page_id))
            if image:
                self._ecrire_image(c, page_id, image)

    def images(self) -> list[tuple[str, str]]:
        """(dépôt, fichier) des images de la collection, à garder dans le cache."""
        return [
            tuple(l) for l in self._base.connexion.execute(
                "SELECT depot, fichier FROM image_cache WHERE etat = 'ok'")
        ]

    def fiches_wikidata(self) -> dict[int, str]:
        """{carte: fiche Wikidata}, y compris les cartes pas encore révélées."""
        return dict(map(tuple, self._base.connexion.execute(
            "SELECT page_id, wikidata_id FROM carte WHERE wikidata_id IS NOT NULL")))

    # Raretés
    # ------------------------------------------------------------------

    def raretes(self) -> dict[int, int]:
        return dict(map(tuple, self._base.connexion.execute("SELECT page_id, niveau FROM carte")))

    def version_connue(self) -> int:
        return self._base.connexion.execute(
            "SELECT coalesce(max(version), 0) FROM classement"
        ).fetchone()[0]

    def actualiser_raretes(
        self, classement: dict[str, Any], nouveaux: dict[int, tuple[int, int, int]]
    ) -> None:
        """nouveaux : {carte: (niveau, vues, mois)}. L'ancienne rareté est conservée à part."""
        instant, version = maintenant(), classement["version"]
        with self._base.transaction() as c:
            self._copier_classement(c, classement)
            for page_id, (niveau, vues, mois) in nouveaux.items():
                c.execute(
                    "INSERT INTO changement_rarete SELECT page_id, niveau, ?, classement, ?, ?"
                    " FROM carte WHERE page_id = ? AND niveau <> ?",
                    (niveau, version, instant, page_id, niveau),
                )
                c.execute(
                    "UPDATE carte SET niveau = ?, vues_12m = ?, mois = ?, classement = ? WHERE page_id = ?",
                    (niveau, vues, mois, version, page_id),
                )

    # Vue d'ensemble, récompenses, statistiques
    # ------------------------------------------------------------------

    def entrees(self) -> list[tuple[int, str, int, float, str, list[str]]]:
        """(article, titre, niveau, vues par mois, révélée le, spécialités) des cartes visibles."""
        c = self._base.connexion
        specialites: dict[int, list[str]] = {}
        for page_id, s in c.execute("SELECT page_id, specialite_id FROM carte_specialite"):
            specialites.setdefault(page_id, []).append(s)
        return [
            (*tuple(l), specialites.get(l[0], []))
            for l in c.execute(
                "SELECT page_id, titre, niveau, 1.0 * vues_12m / max(coalesce(mois, 12), 1), v.revelee_le"
                " FROM carte" + VISIBLE
            )
        ]

    def nombre_changements(self) -> int:
        return self._base.connexion.execute("SELECT count(*) FROM changement_rarete").fetchone()[0]

    def recompenses(self) -> dict[str, dict[str, Any]]:
        return {
            l["code"]: dict(l)
            for l in self._base.connexion.execute("SELECT * FROM recompense ORDER BY obtenue_le, code")
        }

    def ajouter_recompenses(self, nouvelles: list[tuple[str, str, str, int, int]]) -> None:
        with self._base.transaction() as c:
            c.executemany(
                "INSERT OR IGNORE INTO recompense VALUES(?, ?, ?, ?, ?, ?)",
                [(*n, maintenant()) for n in nouvelles],
            )

    def tirees_par_niveau(self) -> list[int]:
        """Raretés au moment du tirage, même si elles ont été actualisées depuis."""
        comptes = [0] * 6
        for (niveau,) in self._base.connexion.execute(
            "SELECT coalesce((SELECT ancien FROM changement_rarete h WHERE h.page_id = carte.page_id"
            " ORDER BY nouveau_classement LIMIT 1), niveau) FROM carte" + VISIBLE
        ):
            comptes[niveau - 1] += 1
        return comptes
