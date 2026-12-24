from __future__ import annotations

import random
import sqlite3

import pytest

from mediwiki.donnees.base import Base
from mediwiki.donnees.depot_cartes import DepotCartes
from mediwiki.donnees.depots import DepotProgression
from mediwiki.metier.compteur import INCONNUE, LOCALE, SYNCHRO, Compteur, Revision


class Historique:
    def __init__(self):
        self.r = {}

    def lister(self, depart):
        return [Revision(i, d) for i, d in sorted(self.r.items()) if i >= depart]

    def compter(self, depart):
        return len(self.lister(depart))


class Jeu:
    """Un profil : base réelle sur disque, historique simulé."""

    def __init__(self, dossier):
        self.dossier, self.h, self.seuil, self.t = dossier, Historique(), 100, 1_000_000
        self.demarrer()

    def demarrer(self):
        self.base = Base(self.dossier).ouvrir()
        self.c = Compteur(DepotProgression(self.base), self.h, lambda: self.seuil)
        self.gagnes = self.c.demarrer(maintenant_ms=1_000_000)
        self.cartes = DepotCartes(self.base)

    def redemarrer(self):
        self.base.fermer()
        self.demarrer()

    def nouvelle(self, duree=4000):
        self.t += 10_000
        self.h.r[self.t] = duree
        return self.t

    def repondre(self, n=1):
        return sum(self.c.reponse_locale(self.nouvelle()) for _ in range(n))

    def etat(self):
        e = self.c.etat()
        return e["total"], e["avancement"], e["restantes"], self.cartes.compter()[0]


@pytest.fixture
def jeu(tmp_path):
    j = Jeu(tmp_path)
    yield j
    j.base.fermer()


@pytest.mark.parametrize(
    "n, attendu",
    [(0, (0, 0, 100, 0)), (99, (99, 99, 1, 0)), (100, (100, 0, 100, 1)),
     (101, (101, 1, 99, 1)), (200, (200, 0, 100, 2)), (250, (250, 50, 50, 2))],
)
def test_seuils(jeu, n, attendu):
    assert jeu.repondre(n) == attendu[3]
    assert jeu.etat() == attendu
    jeu.redemarrer()
    assert jeu.etat() == attendu and jeu.gagnes == 0


def test_meme_resultat_en_un_seul_releve(jeu):
    for _ in range(250):
        jeu.nouvelle()
    assert jeu.c.relever(SYNCHRO) == 2
    assert jeu.etat() == (250, 50, 50, 2)


def test_evenement_duplique(jeu):
    jeu.repondre(99)
    dernier = jeu.nouvelle()
    assert [jeu.c.reponse_locale(dernier) for _ in range(5)] == [1, 0, 0, 0, 0]
    for origine in (LOCALE, SYNCHRO, INCONNUE) * 3:
        assert jeu.c.relever(origine) == 0
    assert jeu.etat() == (100, 0, 100, 1)


def test_doublon_refuse_par_la_base(jeu):
    jeu.repondre(1)
    with pytest.raises(sqlite3.IntegrityError):
        jeu.base.connexion.execute(
            "INSERT INTO revision_vue VALUES(?, 'locale', 'comptee', NULL, 'x')", (jeu.t,)
        )


def test_annulation_avant_le_seuil(jeu):
    jeu.repondre(75)
    del jeu.h.r[jeu.t]
    assert jeu.c.a_change()
    jeu.c.relever(INCONNUE)
    assert jeu.etat() == (74, 74, 26, 0)


def test_annulation_apres_deblocage_ne_redonne_rien(jeu):
    jeu.repondre(100)
    for _ in range(10):  # annuler puis répondre, dix fois
        del jeu.h.r[jeu.t]
        jeu.c.relever(INCONNUE)
        assert jeu.etat() == (99, 0, 101, 1)
        assert jeu.repondre(1) == 0
        assert jeu.etat() == (100, 0, 100, 1)
    assert jeu.repondre(99) == 0 and jeu.repondre(1) == 1


def test_retablir_une_reponse_annulee(jeu):
    jeu.repondre(50)
    duree = jeu.h.r.pop(jeu.t)
    jeu.c.relever(INCONNUE)
    jeu.h.r[jeu.t] = duree  # même identifiant : déjà connu, donc recompté sans quarantaine
    jeu.c.relever(INCONNUE)
    assert jeu.etat()[0] == 50 and jeu.c.quarantaine() == []


def test_historique_anterieur_ignore(jeu):
    for i in range(300):
        jeu.h.r[1000 + i] = 10
    assert jeu.c.relever(SYNCHRO) == 0 and jeu.etat()[0] == 0


def test_revision_du_telephone_arrivee_tard(jeu):
    jeu.repondre(10)
    jeu.h.r[1_000_000 + 15_000] = 500  # plus ancienne que la dernière connue
    jeu.c.relever(SYNCHRO)
    assert jeu.etat()[0] == 11


def test_import_en_quarantaine_puis_refuse(jeu):
    jeu.repondre(20)
    for _ in range(500):
        jeu.nouvelle()
    assert jeu.c.relever(INCONNUE) == 0
    assert jeu.etat() == (20, 20, 80, 0)
    (lot,) = jeu.c.quarantaine()
    assert lot["nombre"] == 500
    jeu.redemarrer()
    assert jeu.c.trancher(lot["lot"], False) == 0
    assert jeu.c.quarantaine() == [] and jeu.etat() == (20, 20, 80, 0)
    assert jeu.c.trancher(lot["lot"], True) == 0  # décision définitive


def test_quarantaine_acceptee(jeu):
    for _ in range(250):
        jeu.nouvelle()
    jeu.c.relever(INCONNUE)
    assert jeu.c.trancher(jeu.c.quarantaine()[0]["lot"], True) == 2
    assert jeu.etat() == (250, 50, 50, 2)


def test_reponse_locale_juste_apres_un_import(jeu):
    for _ in range(40):
        jeu.nouvelle()
    assert jeu.repondre(1) == 0
    assert jeu.etat()[0] == 1 and jeu.c.quarantaine()[0]["nombre"] == 40


def test_synchro_invraisemblable(jeu):
    jeu.repondre(50)
    for i in list(jeu.h.r):  # réponses données pendant les miennes
        jeu.h.r[i - 2000] = 3000
    jeu.c.relever(SYNCHRO)
    assert jeu.etat()[0] == 50 and jeu.c.quarantaine()[0]["origine"] == "synchro"


def test_changement_de_seuil(jeu):
    jeu.repondre(250)
    jeu.seuil = 50  # 50 réponses non dépensées : un seul booster de plus
    assert jeu.c.relever(LOCALE) == 1
    assert jeu.etat() == (250, 0, 50, 3)
    jeu.seuil = 200
    jeu.c.relever(LOCALE)
    assert jeu.etat() == (250, 0, 200, 3)


def test_echec_d_ecriture_ne_perd_ni_ne_double(jeu, monkeypatch):
    jeu.repondre(99)
    vrai = DepotProgression.debloquer
    monkeypatch.setattr(DepotProgression, "debloquer", staticmethod(lambda *a: 1 / 0))
    identifiant = jeu.nouvelle()
    with pytest.raises(ZeroDivisionError):
        jeu.c.reponse_locale(identifiant)
    assert jeu.base.connexion.execute("SELECT count(*) FROM revision_vue").fetchone()[0] == 99
    monkeypatch.setattr(DepotProgression, "debloquer", staticmethod(vrai))
    assert jeu.c.reponse_locale(identifiant) == 1
    assert jeu.etat() == (100, 0, 100, 1)


def test_suite_aleatoire_contre_un_modele(jeu):
    """2000 événements au hasard : le compte suit toujours un modèle indépendant."""
    alea, actives, max_boosters = random.Random(7), [], 0
    for _ in range(2000):
        action = alea.random()
        if action < 0.8:
            jeu.repondre(1)
            actives.append(jeu.t)
        elif action < 0.9 and actives:
            del jeu.h.r[actives.pop()]
            jeu.c.relever(INCONNUE)
        elif action < 0.97:
            jeu.c.relever(alea.choice([LOCALE, SYNCHRO, INCONNUE]))
        else:
            jeu.redemarrer()
        max_boosters = max(max_boosters, len(actives) // 100)
        assert jeu.c.total == len(actives)
        assert jeu.cartes.compter()[0] == max_boosters


def test_verrous_de_la_base(jeu):
    jeu.repondre(100)
    for sql in (
        "DELETE FROM deblocage", "UPDATE deblocage SET reponses = 1",
        "INSERT INTO deblocage VALUES(1,'revisions',100,'x')",
    ):
        with pytest.raises(sqlite3.IntegrityError):
            jeu.base.connexion.execute(sql)
