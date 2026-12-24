"""Prépare le catalogue fourni avec l'extension à partir d'un catalogue.db complet.

    python outils/preparer_catalogue.py CATALOGUE.db

Garde les articles validés, leurs catégories, images, consultations et raretés. Retire
tout ce qui est personnel (introductions lues, décisions, identifiant d'appareil) ou
inutile aux autres (articles écartés, renommages, anciens classements).
"""

from __future__ import annotations

import lzma
import sqlite3
import sys
import tempfile
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

from mediwiki.donnees.base import BaseCatalogue  # noqa: E402

CIBLE = RACINE / "mediwiki" / "catalogue_initial" / "catalogue.xz"


def preparer(source: Path, cible: Path = CIBLE) -> dict[str, int]:
    with tempfile.TemporaryDirectory() as dossier:
        copie = Path(dossier) / "catalogue.db"
        origine = sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro", uri=True)
        destination = sqlite3.connect(copie)
        origine.backup(destination)
        origine.close()
        destination.close()
        base = BaseCatalogue(Path(dossier)).ouvrir()  # contrôle l'intégrité, met à niveau
        c = base.connexion
        lire = lambda sql: c.execute(sql).fetchone()[0]  # noqa: E731
        dernier = c.execute("SELECT * FROM classement ORDER BY version DESC LIMIT 1").fetchone()
        manque = lire("SELECT count(*) FROM article a WHERE statut = 'valide' AND NOT EXISTS("
                      " SELECT 1 FROM consultation x WHERE x.page_id = a.page_id)")
        if dernier is None or not dernier["complet"] or manque:
            raise SystemExit(f"Catalogue incomplet : {manque} articles sans mesure.")
        if lire("SELECT count(*) FROM image WHERE etat = 'attente'") or lire(
                "SELECT count(*) FROM article WHERE statut = 'decouvert'"):
            raise SystemExit("Catalogue incomplet : des articles ou des images attendent encore.")
        fini = c.execute("SELECT valeur FROM meta WHERE cle = 'terminee_le'").fetchone()
        with base.transaction():
            for table in ("extrait", "renommage", "categorie_absente"):
                c.execute(f"DELETE FROM {table}")
            c.execute("DELETE FROM article WHERE statut <> 'valide'")
            c.execute("DELETE FROM classement WHERE version <> ?", (dernier["version"],))
            c.execute("UPDATE image SET fichier_local = NULL")
            # Les titres anglais sont gardés ; les introductions lues, non.
            c.execute("UPDATE traduction SET extrait = NULL, recupere_le = NULL")
            c.execute("DELETE FROM traduction WHERE page_id NOT IN (SELECT page_id FROM article)")
            # « Rechercher les nouveautés » a pu être lancé après coup : revenir à l'état
            # terminé. Une catégorie jamais lue avait été écartée faute de rendement.
            c.execute("UPDATE article SET a_traiter = 0")
            c.execute("UPDATE categorie SET suite = NULL, statut = 'exploree'"
                      " WHERE statut IN('a_explorer','en_cours') AND exploree_le IS NOT NULL")
            c.execute("UPDATE categorie SET suite = NULL, statut = 'ecartee', motif = 'sans_rendement'"
                      " WHERE statut IN('a_explorer','en_cours')")
            gardes = ("depart_le", "specialites", "specialites_le")
            c.execute(f"DELETE FROM meta WHERE cle NOT IN({','.join('?' * len(gardes))})", gardes)
            c.executemany("INSERT INTO meta VALUES(?, ?)", [
                ("terminee_le", fini[0] if fini else dernier["cree_le"]),
                ("campagne", f"{dernier['debut']}/{dernier['fin']}"),
                ("souhaitee", "1"),  # les mesures se renouvellent seules après trois mois
            ])
        resume = {
            "articles": lire("SELECT count(*) FROM article"), "cartes": lire("SELECT count(*) FROM rarete"),
            "images": lire("SELECT count(*) FROM image WHERE etat = 'admise'"),
            "titres_anglais": lire("SELECT count(*) FROM traduction WHERE titre IS NOT NULL"),
        }
        c.execute("PRAGMA journal_mode = DELETE")
        c.execute("VACUUM")
        base.fermer()
        donnees = copie.read_bytes()
        cible.parent.mkdir(exist_ok=True)
        cible.write_bytes(lzma.compress(donnees, preset=9 | lzma.PRESET_EXTREME))
    return resume | {"octets": len(donnees), "compresse": cible.stat().st_size}


if __name__ == "__main__":
    print(preparer(Path(sys.argv[1])))
