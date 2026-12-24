-- Version 3 : décisions de l'utilisateur sur le catalogue. Elles sont ici, et non
-- dans catalogue.db, pour être sauvegardées et survivre à sa reconstruction.
CREATE TABLE avis_article(
  page_id INTEGER PRIMARY KEY,
  avis TEXT NOT NULL CHECK(avis IN('medical','hors_sujet')),
  titre TEXT NOT NULL,
  donne_le TEXT NOT NULL);
