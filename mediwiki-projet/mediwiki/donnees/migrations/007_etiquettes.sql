-- Version 7 : étiquettes libres, probabilités fixes, seuil de 30 réponses au moins.
CREATE TABLE etiquette(
  etiquette_id INTEGER PRIMARY KEY,
  nom TEXT NOT NULL,
  cle TEXT NOT NULL UNIQUE);                -- sans accent ni majuscule
CREATE TABLE carte_etiquette(
  page_id INTEGER NOT NULL REFERENCES carte ON DELETE CASCADE,
  etiquette_id INTEGER NOT NULL REFERENCES etiquette ON DELETE CASCADE,
  PRIMARY KEY(page_id, etiquette_id)) WITHOUT ROWID;
CREATE INDEX ix_ce_etiquette ON carte_etiquette(etiquette_id);
-- Une étiquette que plus aucune carte ne porte disparaît.
CREATE TRIGGER etiquette_orpheline AFTER DELETE ON carte_etiquette
  WHEN NOT EXISTS(SELECT 1 FROM carte_etiquette WHERE etiquette_id = OLD.etiquette_id)
  BEGIN DELETE FROM etiquette WHERE etiquette_id = OLD.etiquette_id; END;

-- Les chances d'origine reviennent et ne changent plus. Les anciens réglages
-- restent, pour savoir avec quelles chances chaque booster a été tiré.
UPDATE profil_drop SET actif = 0 WHERE actif = 1;
UPDATE profil_drop SET actif = 1 WHERE profil_id = 1;
CREATE TRIGGER chances_fixes BEFORE UPDATE ON profil_drop
  BEGIN SELECT RAISE(ABORT,'les probabilités sont fixes'); END;
CREATE TRIGGER chances_fixes_ajout BEFORE INSERT ON profil_drop
  BEGIN SELECT RAISE(ABORT,'les probabilités sont fixes'); END;
CREATE TRIGGER chances_fixes_valeur BEFORE UPDATE ON probabilite_drop
  BEGIN SELECT RAISE(ABORT,'les probabilités sont fixes'); END;

UPDATE parametre SET valeur_json = '30'
  WHERE cle = 'reponses_par_booster' AND CAST(valeur_json AS INTEGER) BETWEEN 1 AND 29;
