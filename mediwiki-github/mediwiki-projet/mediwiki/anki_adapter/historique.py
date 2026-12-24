"""Lecture du revlog d'Anki. MediWiki n'y écrit jamais."""

from __future__ import annotations

import aqt

from ..metier.compteur import Revision

# ease 1 à 4 : une réponse a été donnée (0 = échéance changée à la main).
# type 0 apprentissage, 1 révision, 2 réapprentissage, 3 paquet filtré.
# type 3 et factor 0 : paquet filtré sans replanification, donc simple
# prévisualisation. C'est la définition d'Anki (RevlogEntry::is_cramming).
_FILTRE = (
    "ease between 1 and 4 and type in (0, 1, 2, 3)"
    " and not (type = 3 and factor = 0)"
)


class HistoriqueAnki:
    def lister(self, depart: int) -> list[Revision]:
        return [
            Revision(identifiant, duree)
            for identifiant, duree in aqt.mw.col.db.all(
                f"select id, time from revlog where id >= ? and {_FILTRE}", depart
            )
        ]

    def compter(self, depart: int) -> int:
        return aqt.mw.col.db.scalar(
            f"select count() from revlog where id >= ? and {_FILTRE}", depart
        )

    def derniere_reponse(self, carte: int) -> int | None:
        """La dernière ligne de cette carte, si c'est bien une réponse qui compte."""
        return aqt.mw.col.db.scalar(
            f"select id from revlog where id = (select max(id) from revlog where cid = ?)"
            f" and {_FILTRE}",
            carte,
        )
