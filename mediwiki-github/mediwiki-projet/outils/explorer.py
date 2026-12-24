"""Construit un catalogue sans Anki : python outils/explorer.py DOSSIER [--pas N]

Ctrl+C interrompt ; relancer la même commande reprend où l'exploration en était.
"""

import argparse
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mediwiki.catalogue.explorateur import Explorateur  # noqa: E402
from mediwiki.donnees.base import BaseCatalogue  # noqa: E402
from mediwiki.donnees.depot_catalogue import DepotCatalogue  # noqa: E402
from mediwiki.metier.parametres import CONTACT  # noqa: E402
from mediwiki.version import VERSION  # noqa: E402
from mediwiki.wikimedia.client import Client, Reglages  # noqa: E402

if __name__ == "__main__":
    analyse = argparse.ArgumentParser(description=__doc__)
    analyse.add_argument("dossier", type=Path)
    analyse.add_argument("--pas", type=int, default=0, help="s'arrêter après N étapes")
    choix = analyse.parse_args()
    base = BaseCatalogue(choix.dossier).ouvrir()
    depot = DepotCatalogue(base)
    explorateur = Explorateur(
        depot, Client(VERSION, lambda: Reglages(CONTACT, 60, 20, True)), threading.Event(), {}
    )
    pas = 0
    try:
        while explorateur.pas() and (not choix.pas or pas < choix.pas):
            pas += 1
            if pas % 20 == 0:
                print(explorateur.activite, depot.statistiques(), flush=True)
    except KeyboardInterrupt:
        pass
    print(depot.statistiques())
    base.fermer()
