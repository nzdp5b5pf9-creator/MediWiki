from __future__ import annotations

import pytest

from mediwiki.donnees.base import Base
from mediwiki.donnees.depots import DepotParametres
from mediwiki.metier.parametres import CARTES_PAR_BOOSTER, CONTACT, ErreurParametre, Parametres


@pytest.fixture
def reglages(tmp_path):
    base = Base(tmp_path).ouvrir()
    yield Parametres(DepotParametres(base))
    base.fermer()


def test_valeurs_par_defaut(reglages):
    assert reglages.tous() == {
        "langue": "fr",
        "langue_cartes": "fr",
        "reponses_par_booster": 100,
        "animations": True,
        "reseau_actif": True,
        "reseau_requetes_minute": 60,
        "reseau_delai_secondes": 20,
        "reseau_contact": CONTACT,
        "mode_developpeur": False,
    }
    assert CARTES_PAR_BOOSTER == 5


def test_modification_conservee(reglages):
    reglages.modifier({"reponses_par_booster": 150, "animations": False, "reseau_contact": " https://github.com/x/y "})
    assert reglages.tous()["reponses_par_booster"] == 150
    assert reglages.tous()["animations"] is False
    assert reglages.tous()["reseau_contact"] == "https://github.com/x/y"


@pytest.mark.parametrize(
    "cle, valeur",
    [
        ("reponses_par_booster", 29), ("reponses_par_booster", 1001), ("reponses_par_booster", 100.5),
        ("reponses_par_booster", True), ("reponses_par_booster", None), ("reponses_par_booster", "100"),
        ("animations", 1), ("reseau_requetes_minute", 200), ("reseau_delai_secondes", 0),
        ("reseau_contact", "http://exemple.org"), ("reseau_contact", "github"),
        ("reseau_contact", "https://a.b/\r\nX: y"), ("reseau_contact", "https://[a.b"),
        ("cartes_par_booster", 4), ("inconnu", 1),
        ("langue", "de"), ("langue_cartes", None),
    ],
)
def test_valeur_invalide_refusee_sans_ecriture_partielle(reglages, cle, valeur):
    avant = reglages.tous()
    with pytest.raises(ErreurParametre):
        reglages.modifier({"animations": False, cle: valeur})
    assert reglages.tous() == avant


def test_valeur_enregistree_invalide_ignoree(reglages):
    reglages._depot.ecrire({"reponses_par_booster": -3})
    assert reglages.tous()["reponses_par_booster"] == 100
