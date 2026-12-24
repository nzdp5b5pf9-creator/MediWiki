-- Version 4 : vraies cartes. Les boosters ouverts avec des cartes de test
-- redeviennent disponibles, comme annoncé.
DELETE FROM carte_test;
DELETE FROM ouverture_test;

CREATE TABLE classement(                    -- copie des classements utilisés
  version INTEGER PRIMARY KEY,
  cree_le TEXT NOT NULL, debut TEXT NOT NULL, fin TEXT NOT NULL,
  population INTEGER NOT NULL, complet INTEGER NOT NULL CHECK(complet IN(0,1)));

ALTER TABLE carte ADD COLUMN classement INTEGER REFERENCES classement;
ALTER TABLE carte ADD COLUMN mois INTEGER;
ALTER TABLE image_cache ADD COLUMN url TEXT;
ALTER TABLE image_cache ADD COLUMN largeur INTEGER;
ALTER TABLE image_cache ADD COLUMN hauteur INTEGER;

CREATE TABLE revelation(
  booster_id TEXT NOT NULL REFERENCES booster,
  position INTEGER NOT NULL CHECK(position BETWEEN 1 AND 5),
  revelee_le TEXT NOT NULL,
  PRIMARY KEY(booster_id, position)) WITHOUT ROWID;

-- Une rareté ne change que sur demande, et l'ancienne reste connue.
CREATE TABLE changement_rarete(
  page_id INTEGER NOT NULL REFERENCES carte,
  ancien INTEGER NOT NULL, nouveau INTEGER NOT NULL,
  ancien_classement INTEGER, nouveau_classement INTEGER NOT NULL REFERENCES classement,
  change_le TEXT NOT NULL,
  PRIMARY KEY(page_id, nouveau_classement)) WITHOUT ROWID;
CREATE TRIGGER rarete_conservee BEFORE UPDATE OF niveau ON carte
  WHEN NEW.niveau <> OLD.niveau AND NOT EXISTS(
    SELECT 1 FROM changement_rarete c
    WHERE c.page_id = NEW.page_id AND c.ancien = OLD.niveau
      AND c.nouveau = NEW.niveau AND c.nouveau_classement = NEW.classement)
  BEGIN SELECT RAISE(ABORT,'la rareté ne change que sur demande'); END;
