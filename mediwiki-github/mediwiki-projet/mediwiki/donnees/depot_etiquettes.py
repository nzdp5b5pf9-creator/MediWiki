"""Étiquettes posées par l'utilisateur sur ses cartes."""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection
from typing import Any

from ..langue import t
from .base import Base
from .depot_catalogue import cle
from .erreurs import ErreurBase

NOM_MAX = 40


def nettoyer(nom: Any) -> str:
    if not isinstance(nom, str):
        raise ErreurBase(t("Étiquette illisible."))
    nom = " ".join(nom.split())
    if not nom or not nom.isprintable():
        raise ErreurBase(t("Donner un nom à l'étiquette."))
    if len(nom) > NOM_MAX:
        raise ErreurBase(t("Étiquette : {n} caractères au plus.", n=NOM_MAX))
    return nom


class DepotEtiquettes:
    def __init__(self, base: Base) -> None:
        self._base = base

    def toutes(self) -> list[dict[str, Any]]:
        return [
            dict(l) for l in self._base.connexion.execute(
                "SELECT etiquette_id AS id, nom, (SELECT count(*) FROM carte_etiquette x"
                " WHERE x.etiquette_id = e.etiquette_id) AS nombre FROM etiquette e ORDER BY cle")
        ]

    def de(self, page_id: int) -> list[dict[str, Any]]:
        return [
            dict(l) for l in self._base.connexion.execute(
                "SELECT etiquette_id AS id, nom FROM carte_etiquette JOIN etiquette USING(etiquette_id)"
                " WHERE page_id = ? ORDER BY cle", (page_id,))
        ]

    def cartes(self, etiquette_id: int) -> set[int]:
        return {l[0] for l in self._base.connexion.execute(
            "SELECT page_id FROM carte_etiquette WHERE etiquette_id = ?", (etiquette_id,))}

    def contenant(self, forme: str) -> set[int]:
        """Cartes dont une étiquette contient ce texte, déjà ramené à sa forme de recherche."""
        return {l[0] for l in self._base.connexion.execute(
            "SELECT page_id FROM carte_etiquette JOIN etiquette USING(etiquette_id) WHERE instr(cle, ?) > 0",
            (forme,))}

    def portees(self, pages: Collection[int]) -> list[dict[str, Any]]:
        """Étiquettes présentes sur ces cartes, avec le nombre de cartes concernées."""
        pages = set(pages)
        comptes = Counter(
            etiquette for page_id, etiquette in self._base.connexion.execute(
                "SELECT page_id, etiquette_id FROM carte_etiquette")
            if page_id in pages
        )
        return [e | {"nombre": comptes[e["id"]]} for e in self.toutes() if comptes[e["id"]]]

    def poser(self, page_id: int, nom: Any) -> None:
        self.poser_sur([page_id], nom)

    def poser_sur(self, pages: Collection[int], nom: Any) -> None:
        """Toutes les cartes, ou aucune. « Examen » et « examen » sont la même
        étiquette : le premier nom donné reste."""
        nom = nettoyer(nom)
        with self._base.transaction() as c:
            c.execute("INSERT OR IGNORE INTO etiquette(nom, cle) VALUES(?, ?)", (nom, cle(nom)))
            c.executemany(
                "INSERT OR IGNORE INTO carte_etiquette SELECT ?, etiquette_id FROM etiquette WHERE cle = ?",
                [(page_id, cle(nom)) for page_id in pages],
            )

    def retirer(self, page_id: int, etiquette_id: int) -> None:
        self.retirer_de([page_id], etiquette_id)

    def retirer_de(self, pages: Collection[int], etiquette_id: int) -> None:
        with self._base.transaction() as c:
            c.executemany(
                "DELETE FROM carte_etiquette WHERE page_id = ? AND etiquette_id = ?",
                [(page_id, etiquette_id) for page_id in pages],
            )

    def renommer(self, etiquette_id: int, nom: Any) -> None:
        nom = nettoyer(nom)
        with self._base.transaction() as c:
            if c.execute("SELECT 1 FROM etiquette WHERE cle = ? AND etiquette_id <> ?", (cle(nom), etiquette_id)).fetchone():
                raise ErreurBase(t("L'étiquette « {nom} » existe déjà.", nom=nom))
            c.execute("UPDATE etiquette SET nom = ?, cle = ? WHERE etiquette_id = ?", (nom, cle(nom), etiquette_id))

    def supprimer(self, etiquette_id: int) -> None:
        """Les cartes restent, seule l'étiquette s'en va."""
        with self._base.transaction() as c:
            c.execute("DELETE FROM carte_etiquette WHERE etiquette_id = ?", (etiquette_id,))
