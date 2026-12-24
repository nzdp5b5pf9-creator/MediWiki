-- Version 2 : consultations de Wikipédia, renommages et classement des raretés.

CREATE TABLE renommage(                     -- journal des renommages de Wikipédia
  page_id INTEGER NOT NULL,
  le TEXT NOT NULL,
  ancien TEXT NOT NULL,
  nouveau TEXT NOT NULL,
  PRIMARY KEY(page_id, le)) WITHOUT ROWID;

CREATE TABLE consultation(
  page_id INTEGER PRIMARY KEY REFERENCES article ON DELETE CASCADE,
  debut TEXT NOT NULL, fin TEXT NOT NULL,   -- mois inclus, « 2026-11 »
  etat TEXT NOT NULL CHECK(etat IN('ok','peu','aucune','indisponible')),
  total INTEGER NOT NULL CHECK(total >= 0),
  mois INTEGER NOT NULL CHECK(mois BETWEEN 0 AND 12), -- depuis la première donnée
  titres TEXT NOT NULL CHECK(json_valid(titres)),     -- noms additionnés
  mesuree_le TEXT NOT NULL,
  CHECK((etat IN('ok','peu')) = (mois > 0)));
CREATE INDEX ix_consultation_etat ON consultation(etat, fin);

CREATE TABLE classement(
  version INTEGER PRIMARY KEY,
  cree_le TEXT NOT NULL,
  debut TEXT NOT NULL, fin TEXT NOT NULL,
  population INTEGER NOT NULL CHECK(population > 0),
  complet INTEGER NOT NULL CHECK(complet IN(0,1)),
  seuils TEXT NOT NULL CHECK(json_valid(seuils)));    -- par niveau : part et vues par mois
CREATE TABLE rarete(                        -- seulement le dernier classement
  page_id INTEGER PRIMARY KEY REFERENCES article ON DELETE CASCADE,
  version INTEGER NOT NULL REFERENCES classement,
  niveau INTEGER NOT NULL CHECK(niveau BETWEEN 1 AND 6));
CREATE INDEX ix_rarete_niveau ON rarete(niveau);

-- Les cartes demandent des images plus grandes : leurs adresses sont à relire.
UPDATE image SET etat = 'attente', url = NULL, fichier_local = NULL WHERE etat = 'admise';
