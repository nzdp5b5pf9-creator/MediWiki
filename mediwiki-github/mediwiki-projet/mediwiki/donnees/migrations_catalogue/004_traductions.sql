-- Version 4 : cartes en anglais. Une ligne par article déjà demandé à Wikidata, même
-- sans traduction (titre vide), pour ne pas le redemander. Pas de lien vers « article » :
-- une carte obtenue garde son titre anglais même si l'article quitte le catalogue.
CREATE TABLE traduction(
  page_id INTEGER PRIMARY KEY,              -- article de Wikipédia en français
  titre TEXT, titre_cle TEXT,               -- cle : sans accent ni majuscule
  description TEXT,
  article TEXT,                             -- titre sur Wikipédia en anglais, s'il existe
  verifiee_le TEXT NOT NULL,
  extrait TEXT, recupere_le TEXT,
  CHECK((titre IS NULL) = (titre_cle IS NULL)),
  CHECK(article IS NULL OR titre IS NOT NULL),
  CHECK((extrait IS NULL) = (recupere_le IS NULL)));
