"""Requêtes SQL, regroupées par sujet."""

from __future__ import annotations

import json
from typing import Any

from .base import Base, maintenant


class DepotParametres:
    def __init__(self, base: Base) -> None:
        self._base = base

    def lire(self) -> dict[str, Any]:
        lignes = self._base.connexion.execute("SELECT cle, valeur_json FROM parametre")
        return {cle: json.loads(valeur) for cle, valeur in lignes}

    def ecrire(self, valeurs: dict[str, Any]) -> None:
        instant = maintenant()
        with self._base.transaction() as connexion:
            connexion.executemany(
                "INSERT INTO parametre(cle, valeur_json, maj_le) VALUES(?, ?, ?)"
                " ON CONFLICT(cle) DO UPDATE SET"
                " valeur_json = excluded.valeur_json, maj_le = excluded.maj_le",
                [
                    (cle, json.dumps(valeur, ensure_ascii=False), instant)
                    for cle, valeur in valeurs.items()
                ],
            )


class DepotCollection:
    def __init__(self, base: Base) -> None:
        self._base = base

    def cree_le(self) -> str:
        return self._base.connexion.execute(
            "SELECT valeur FROM meta WHERE cle = 'cree_le'"
        ).fetchone()[0]


class DepotProgression:
    """Origine des révisions, totaux et déblocages.

    Les méthodes d'écriture reçoivent la connexion d'une transaction ouverte par
    le compteur : révisions, totaux et boosters changent ensemble ou pas du tout.
    """

    def __init__(self, base: Base) -> None:
        self._base = base

    def transaction(self) -> Any:
        return self._base.transaction()

    def depart(self) -> int | None:
        ligne = self._base.connexion.execute(
            "SELECT depart_revlog_id FROM progression WHERE id = 1"
        ).fetchone()
        return ligne[0] if ligne else None

    def creer(self, depart: int) -> None:
        with self._base.transaction() as connexion:
            connexion.execute(
                "INSERT INTO progression(id, depart_revlog_id, maj_le) VALUES(1, ?, ?)",
                (depart, maintenant()),
            )

    def statuts(self) -> dict[int, str]:
        return dict(
            tuple(ligne)
            for ligne in self._base.connexion.execute(
                "SELECT revlog_id, statut FROM revision_vue"
            )
        )

    def dernier_total(self) -> int:
        return self._base.connexion.execute(
            "SELECT dernier_total FROM progression WHERE id = 1"
        ).fetchone()[0]

    def comptees_depuis(self, debut_ms: int) -> list[int]:
        """Instants des réponses comptées, en millisecondes."""
        return [
            l[0] for l in self._base.connexion.execute(
                "SELECT revlog_id FROM revision_vue WHERE statut = 'comptee' AND revlog_id >= ?",
                (debut_ms,),
            )
        ]

    def reponses_depensees(self) -> int:
        return self._base.connexion.execute(
            "SELECT coalesce(sum(reponses), 0) FROM deblocage"
        ).fetchone()[0]

    def lot_inconnu(self) -> str | None:
        """Le lot d'origine inconnue encore en attente, pour n'en montrer qu'un."""
        ligne = self._base.connexion.execute(
            "SELECT lot_id FROM revision_vue"
            " WHERE statut = 'quarantaine' AND origine = 'inconnue' LIMIT 1"
        ).fetchone()
        return ligne[0] if ligne else None

    def quarantaine(self) -> list[tuple[str, str, int]]:
        return [
            tuple(ligne)
            for ligne in self._base.connexion.execute(
                "SELECT lot_id, origine, revlog_id FROM revision_vue"
                " WHERE statut = 'quarantaine' ORDER BY revlog_id"
            )
        ]

    @staticmethod
    def ajouter_revisions(
        connexion: Any, identifiants: list[int], origine: str, statut: str, lot: str | None
    ) -> None:
        instant = maintenant()
        # Clé primaire = identifiant Anki : un même événement ne peut entrer deux fois.
        connexion.executemany(
            "INSERT INTO revision_vue(revlog_id, origine, statut, lot_id, vue_le)"
            " VALUES(?, ?, ?, ?, ?)",
            [(i, origine, statut, lot, instant) for i in identifiants],
        )

    @staticmethod
    def trancher_lot(connexion: Any, lot: str, statut: str) -> int:
        return connexion.execute(
            "UPDATE revision_vue SET statut = ?"
            " WHERE lot_id = ? AND statut = 'quarantaine'",
            (statut, lot),
        ).rowcount

    @staticmethod
    def ecrire_total(connexion: Any, total: int) -> None:
        connexion.execute(
            "UPDATE progression SET dernier_total = ?,"
            " max_total = max(max_total, ?), maj_le = ? WHERE id = 1",
            (total, total, maintenant()),
        )

    @staticmethod
    def debloquer(connexion: Any, origine: str, reponses: int) -> int:
        numero = connexion.execute(
            "SELECT coalesce(max(numero), 0) + 1 FROM deblocage"
        ).fetchone()[0]
        connexion.execute(
            "INSERT INTO deblocage(numero, origine, reponses, debloque_le)"
            " VALUES(?, ?, ?, ?)",
            (numero, origine, reponses, maintenant()),
        )
        return numero


class DepotAvis:
    """Décisions de l'utilisateur sur les articles, toujours prioritaires."""

    def __init__(self, base: Base) -> None:
        self._base = base

    def tous(self) -> dict[int, str]:
        return dict(
            tuple(ligne)
            for ligne in self._base.connexion.execute(
                "SELECT page_id, avis FROM avis_article"
            )
        )

    def donner(self, page_id: int, avis: str, titre: str) -> None:
        with self._base.transaction() as connexion:
            connexion.execute(
                "INSERT INTO avis_article(page_id, avis, titre, donne_le)"
                " VALUES(?, ?, ?, ?) ON CONFLICT(page_id) DO UPDATE SET"
                " avis = excluded.avis, titre = excluded.titre, donne_le = excluded.donne_le",
                (page_id, avis, titre, maintenant()),
            )

    def retirer(self, page_id: int) -> None:
        with self._base.transaction() as connexion:
            connexion.execute("DELETE FROM avis_article WHERE page_id = ?", (page_id,))
