-- Version 2 : déblocage des boosters et ouvertures avec cartes de test.

-- Un déblocage est définitif : numéro unique, jamais modifié ni supprimé.
CREATE TABLE deblocage(
  numero INTEGER PRIMARY KEY CHECK(numero > 0),
  origine TEXT NOT NULL CHECK(origine IN('revisions','manuel')),
  -- Réponses dépensées pour ce booster (0 pour un déblocage manuel).
  reponses INTEGER NOT NULL CHECK(reponses >= 0),
  debloque_le TEXT NOT NULL,
  CHECK((origine = 'manuel') = (reponses = 0)));
CREATE TRIGGER deblocage_sans_modif BEFORE UPDATE ON deblocage
  BEGIN SELECT RAISE(ABORT,'un déblocage est définitif'); END;
CREATE TRIGGER deblocage_sans_suppr BEFORE DELETE ON deblocage
  BEGIN SELECT RAISE(ABORT,'un déblocage est définitif'); END;

-- Ouverture avec des cartes de test. Rien n'est écrit dans carte, booster ou
-- acquisition : effacer ces lignes rendra les boosters disponibles.
CREATE TABLE ouverture_test(
  numero INTEGER PRIMARY KEY REFERENCES deblocage,
  ouverte_le TEXT NOT NULL,
  terminee_le TEXT);
CREATE TABLE carte_test(
  numero INTEGER NOT NULL REFERENCES ouverture_test ON DELETE CASCADE,
  position INTEGER NOT NULL CHECK(position BETWEEN 1 AND 5),
  titre TEXT NOT NULL CHECK(titre LIKE 'Carte de test %'),
  niveau INTEGER NOT NULL REFERENCES niveau_rarete,
  revelee_le TEXT,
  PRIMARY KEY(numero, position)) WITHOUT ROWID;
CREATE TRIGGER ouverture_test_complete BEFORE UPDATE OF terminee_le ON ouverture_test
  WHEN NEW.terminee_le IS NOT NULL AND (
    SELECT count(*) FROM carte_test
    WHERE numero = NEW.numero AND revelee_le IS NOT NULL) <> 5
  BEGIN SELECT RAISE(ABORT,'cinq cartes doivent être révélées'); END;
