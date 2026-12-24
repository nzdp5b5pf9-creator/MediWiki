-- catalogue.db : reconstructible depuis Wikipédia.

CREATE TABLE meta(cle TEXT PRIMARY KEY, valeur TEXT NOT NULL);

CREATE TABLE categorie(
  categorie_id INTEGER PRIMARY KEY,         -- identifiant Wikipédia
  titre TEXT NOT NULL,
  profondeur INTEGER NOT NULL CHECK(profondeur >= 0),
  origine TEXT NOT NULL CHECK(origine IN('depart','sous_categorie','connexe')),
  statut TEXT NOT NULL CHECK(statut IN('a_explorer','en_cours','exploree','ecartee')),
  motif TEXT,                               -- pourquoi elle est écartée
  suite TEXT,                               -- page suivante à demander
  decouverte_le TEXT NOT NULL,
  exploree_le TEXT);
CREATE INDEX ix_categorie_file ON categorie(statut, profondeur, categorie_id);
CREATE INDEX ix_categorie_titre ON categorie(titre);
CREATE TABLE categorie_lien(
  parent_id INTEGER NOT NULL REFERENCES categorie ON DELETE CASCADE,
  enfant_id INTEGER NOT NULL REFERENCES categorie ON DELETE CASCADE,
  PRIMARY KEY(parent_id, enfant_id)) WITHOUT ROWID;
CREATE INDEX ix_lien_enfant ON categorie_lien(enfant_id);
-- Catégories connexes citées par des articles mais sans page sur Wikipédia.
CREATE TABLE categorie_absente(titre TEXT PRIMARY KEY);

CREATE TABLE article(
  page_id INTEGER PRIMARY KEY,              -- identifiant Wikipédia, stable
  titre TEXT NOT NULL,                      -- peut changer : non unique
  titre_cle TEXT NOT NULL,                  -- sans accent ni majuscule
  url TEXT, description TEXT, wikidata_id TEXT, revision_id INTEGER,
  statut TEXT NOT NULL CHECK(statut IN('decouvert','valide','a_revoir','rejete')),
  motif TEXT,
  preuves TEXT CHECK(preuves IS NULL OR json_valid(preuves)),
  a_traiter INTEGER NOT NULL DEFAULT 1 CHECK(a_traiter IN(0,1)),
  decouvert_le TEXT NOT NULL,
  traite_le TEXT,
  CHECK((statut IN('decouvert','valide')) OR motif IS NOT NULL));
CREATE INDEX ix_article_file ON article(page_id) WHERE a_traiter = 1;
CREATE INDEX ix_article_liste ON article(statut, titre_cle);
CREATE TABLE appartenance(                  -- catégories visibles de l'article
  page_id INTEGER NOT NULL REFERENCES article ON DELETE CASCADE,
  titre TEXT NOT NULL,
  PRIMARY KEY(page_id, titre)) WITHOUT ROWID;
CREATE INDEX ix_appartenance_titre ON appartenance(titre);

CREATE TABLE article_specialite(
  page_id INTEGER NOT NULL REFERENCES article ON DELETE CASCADE,
  specialite_id TEXT NOT NULL,
  principale INTEGER NOT NULL CHECK(principale IN(0,1)),
  PRIMARY KEY(page_id, specialite_id)) WITHOUT ROWID;
CREATE INDEX ix_specialite_article ON article_specialite(specialite_id);
CREATE UNIQUE INDEX ux_specialite_principale ON article_specialite(page_id)
  WHERE principale = 1;

CREATE TABLE image(
  page_id INTEGER PRIMARY KEY REFERENCES article ON DELETE CASCADE,
  fichier TEXT NOT NULL,
  etat TEXT NOT NULL CHECK(etat IN('attente','admise','refusee')),
  motif TEXT,
  depot TEXT CHECK(depot IN('commons','frwiki')),
  url TEXT, largeur INTEGER, hauteur INTEGER,
  auteur TEXT, licence TEXT, licence_url TEXT, source_url TEXT,
  fichier_local TEXT, verifiee_le TEXT,
  CHECK(etat <> 'admise' OR (depot IS NOT NULL AND url IS NOT NULL
    AND auteur IS NOT NULL AND licence IS NOT NULL AND source_url IS NOT NULL)),
  CHECK(etat <> 'refusee' OR motif IS NOT NULL));
CREATE INDEX ix_image_attente ON image(page_id) WHERE etat = 'attente';

CREATE TABLE extrait(
  page_id INTEGER PRIMARY KEY REFERENCES article ON DELETE CASCADE,
  texte TEXT NOT NULL, revision_id INTEGER, recupere_le TEXT NOT NULL);
