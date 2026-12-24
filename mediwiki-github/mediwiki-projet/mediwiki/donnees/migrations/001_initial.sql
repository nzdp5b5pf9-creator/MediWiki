-- Version 1 : schéma validé avec l'architecture version 2.

CREATE TABLE meta(cle TEXT PRIMARY KEY, valeur TEXT NOT NULL);

CREATE TABLE progression(
  id INTEGER PRIMARY KEY CHECK(id=1),
  depart_revlog_id INTEGER NOT NULL,        -- installation, en ms
  dernier_total INTEGER NOT NULL DEFAULT 0 CHECK(dernier_total>=0),
  max_total INTEGER NOT NULL DEFAULT 0 CHECK(max_total>=dernier_total),
  maj_le TEXT NOT NULL);

CREATE TABLE booster(
  booster_id TEXT PRIMARY KEY,              -- UUID
  appareil_id TEXT NOT NULL, numero INTEGER NOT NULL,
  ouvert_le TEXT NOT NULL, catalogue_version INTEGER NOT NULL,
  etat TEXT NOT NULL DEFAULT 'tirage' CHECK(etat IN('tirage','scelle')),
  profil_id INTEGER NOT NULL REFERENCES profil_drop,
  revele_le TEXT,                           -- NULL = à montrer
  UNIQUE(appareil_id, numero));

CREATE TABLE carte(
  page_id INTEGER PRIMARY KEY,              -- jamais deux fois le même article
  wikidata_id TEXT,
  titre TEXT NOT NULL, description TEXT, extrait TEXT,
  url TEXT NOT NULL, revision_id INTEGER,
  niveau INTEGER NOT NULL CHECK(niveau BETWEEN 1 AND 6), -- figé au tirage
  vues_12m INTEGER NOT NULL, obtenue_le TEXT NOT NULL,
  favorite INTEGER NOT NULL DEFAULT 0 CHECK(favorite IN(0,1)));
CREATE UNIQUE INDEX ux_carte_wikidata ON carte(wikidata_id)
  WHERE wikidata_id IS NOT NULL;
CREATE INDEX ix_carte_niveau ON carte(niveau, obtenue_le);
CREATE INDEX ix_carte_date ON carte(obtenue_le);

CREATE TABLE carte_specialite(
  page_id INTEGER NOT NULL REFERENCES carte ON DELETE CASCADE,
  specialite_id TEXT NOT NULL, principale INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(page_id, specialite_id)) WITHOUT ROWID;
CREATE INDEX ix_cs_specialite ON carte_specialite(specialite_id);

CREATE TABLE acquisition(                   -- journal en ajout seul
  acquisition_id TEXT PRIMARY KEY,          -- UUID
  booster_id TEXT NOT NULL REFERENCES booster,
  page_id INTEGER NOT NULL REFERENCES carte,
  position INTEGER NOT NULL CHECK(position BETWEEN 1 AND 5),
  acquise_le TEXT NOT NULL,
  UNIQUE(booster_id, position));
CREATE INDEX ix_acq_page ON acquisition(page_id);
CREATE TRIGGER acq_sans_modif BEFORE UPDATE ON acquisition
  BEGIN SELECT RAISE(ABORT,'journal en ajout seul'); END;
CREATE TRIGGER acq_sans_suppr BEFORE DELETE ON acquisition
  BEGIN SELECT RAISE(ABORT,'journal en ajout seul'); END;

CREATE TABLE parametre(
  cle TEXT PRIMARY KEY,
  valeur_json TEXT NOT NULL CHECK(json_valid(valeur_json)),
  maj_le TEXT NOT NULL);

CREATE TABLE image_cache(
  page_id INTEGER PRIMARY KEY REFERENCES carte ON DELETE CASCADE,
  fichier TEXT NOT NULL, chemin_local TEXT UNIQUE, sha256 TEXT,
  depot TEXT CHECK(depot IN('commons','frwiki')),
  auteur TEXT, licence TEXT, licence_url TEXT, source_url TEXT,
  etat TEXT NOT NULL CHECK(etat IN('attente','ok','absente','refusee','erreur')),
  essais INTEGER NOT NULL DEFAULT 0, prochain_essai_le TEXT,
  CHECK(etat<>'ok' OR (depot IS NOT NULL AND auteur IS NOT NULL
    AND licence IS NOT NULL AND source_url IS NOT NULL)));
CREATE INDEX ix_img_attente ON image_cache(prochain_essai_le)
  WHERE etat IN('attente','erreur');

CREATE TABLE niveau_rarete(
  niveau INTEGER PRIMARY KEY CHECK(niveau BETWEEN 1 AND 6),
  code TEXT NOT NULL UNIQUE, libelle TEXT NOT NULL UNIQUE);
-- 1 Commun, 2 Peu commun, 3 Rare, 4 Épique, 5 Légendaire, 6 Mythique

CREATE TABLE profil_drop(                   -- jeu de probabilités
  profil_id INTEGER PRIMARY KEY, nom TEXT NOT NULL,
  cree_le TEXT NOT NULL,
  actif INTEGER NOT NULL DEFAULT 0 CHECK(actif IN(0,1)));
CREATE UNIQUE INDEX ux_drop_actif ON profil_drop(actif) WHERE actif=1;

CREATE TABLE probabilite_drop(
  profil_id INTEGER NOT NULL REFERENCES profil_drop ON DELETE CASCADE,
  niveau INTEGER NOT NULL REFERENCES niveau_rarete,
  dix_milliemes INTEGER NOT NULL CHECK(dix_milliemes BETWEEN 0 AND 10000),
  PRIMARY KEY(profil_id, niveau)) WITHOUT ROWID;

CREATE TRIGGER drop_somme BEFORE UPDATE OF actif ON profil_drop
  WHEN NEW.actif=1 AND (
    SELECT count(*)<>6 OR sum(dix_milliemes)<>10000
    FROM probabilite_drop WHERE profil_id=NEW.profil_id)
  BEGIN SELECT RAISE(ABORT,'six niveaux, total 100 %'); END;

CREATE TRIGGER booster_nait_ouvert BEFORE INSERT ON booster
  WHEN NEW.etat<>'tirage'
  BEGIN SELECT RAISE(ABORT,'un booster commence en tirage'); END;

CREATE TRIGGER booster_complet BEFORE UPDATE OF etat ON booster
  WHEN NEW.etat='scelle' AND (
    SELECT count(*) FROM acquisition
    WHERE booster_id=NEW.booster_id)<>5
  BEGIN SELECT RAISE(ABORT,'exactement 5 cartes'); END;

CREATE TABLE revision_vue(                  -- origine de chaque révision
  revlog_id INTEGER PRIMARY KEY,
  origine TEXT NOT NULL CHECK(origine IN('locale','synchro','inconnue')),
  statut TEXT NOT NULL CHECK(statut IN('comptee','quarantaine','refusee')),
  lot_id TEXT, vue_le TEXT NOT NULL);
CREATE INDEX ix_rv_statut ON revision_vue(statut, lot_id);

INSERT INTO niveau_rarete(niveau, code, libelle) VALUES
  (1,'commun','Commun'),(2,'peu_commun','Peu commun'),(3,'rare','Rare'),
  (4,'epique','Épique'),(5,'legendaire','Légendaire'),(6,'mythique','Mythique');

-- Chances d'obtention par défaut, en dix-millièmes.
INSERT INTO profil_drop(profil_id, nom, cree_le, actif)
  VALUES(1, 'Par défaut', strftime('%Y-%m-%dT%H:%M:%SZ','now'), 0);
INSERT INTO probabilite_drop(profil_id, niveau, dix_milliemes) VALUES
  (1,1,6000),(1,2,2200),(1,3,1000),(1,4,500),(1,5,250),(1,6,50);
UPDATE profil_drop SET actif = 1 WHERE profil_id = 1;
