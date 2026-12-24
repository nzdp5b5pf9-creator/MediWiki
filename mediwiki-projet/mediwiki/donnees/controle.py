"""Contrôle de cohérence de la collection, au-delà de ce que SQLite vérifie seul."""

from __future__ import annotations

from .base import Base

# (ce qui ne va pas, requête qui doit rendre zéro)
REGLES = [
    ("booster sans exactement cinq cartes",
     "SELECT count(*) FROM (SELECT b.booster_id FROM booster b LEFT JOIN acquisition a USING(booster_id)"
     " GROUP BY b.booster_id HAVING count(a.acquisition_id) <> 5)"),
    ("booster non scellé", "SELECT count(*) FROM booster WHERE etat <> 'scelle'"),
    ("booster ouvert sans avoir été débloqué",
     "SELECT count(*) FROM booster WHERE numero NOT IN (SELECT numero FROM deblocage)"),
    ("carte obtenue plusieurs fois",
     "SELECT count(*) FROM (SELECT page_id FROM acquisition GROUP BY page_id HAVING count(*) > 1)"),
    ("carte sans acquisition",
     "SELECT count(*) FROM carte WHERE page_id NOT IN (SELECT page_id FROM acquisition)"),
    ("carte sans classement", "SELECT count(*) FROM carte WHERE classement IS NULL"),
    ("booster terminé avec une carte cachée",
     "SELECT count(*) FROM booster b WHERE revele_le IS NOT NULL AND 5 <>"
     " (SELECT count(*) FROM revelation r WHERE r.booster_id = b.booster_id)"),
    ("numéro de booster manquant",
     "SELECT coalesce(max(numero), 0) - count(*) FROM deblocage"),
]


def verifier(base: Base) -> list[str]:
    """Les anomalies trouvées, vides si tout est cohérent."""
    c = base.connexion
    anomalies = [
        f"{nombre} × {nom}" for nom, requete in REGLES if (nombre := c.execute(requete).fetchone()[0])
    ]
    if (etat := c.execute("PRAGMA integrity_check").fetchone()[0]) != "ok":
        anomalies.append(f"SQLite : {etat}")
    if rompus := len(c.execute("PRAGMA foreign_key_check").fetchall()):
        anomalies.append(f"{rompus} × lien rompu")
    return anomalies
