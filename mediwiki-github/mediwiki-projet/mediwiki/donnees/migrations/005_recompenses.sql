-- Version 5 : récompenses. Une récompense gagnée ne se perd jamais, même si le
-- catalogue s'agrandit ensuite. Son titre est gardé avec elle.
CREATE TABLE recompense(
  code TEXT PRIMARY KEY,
  titre TEXT NOT NULL,
  description TEXT NOT NULL,
  obtenues INTEGER NOT NULL,
  requises INTEGER NOT NULL,
  obtenue_le TEXT NOT NULL,
  CHECK(obtenues >= requises));
CREATE TRIGGER recompense_sans_modif BEFORE UPDATE ON recompense
  BEGIN SELECT RAISE(ABORT,'une récompense est définitive'); END;
CREATE TRIGGER recompense_sans_suppr BEFORE DELETE ON recompense
  BEGIN SELECT RAISE(ABORT,'une récompense est définitive'); END;
