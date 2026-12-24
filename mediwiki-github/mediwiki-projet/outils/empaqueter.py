"""Fabrique dist/mediwiki.ankiaddon et dist/mediwiki.zip, prêts à installer dans Anki."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
SOURCE = RACINE / "mediwiki"


def empaqueter(cible: Path, catalogue: bool = True, ankiweb: bool = False) -> Path:
    """ankiweb=True : désactive la copie locale « mediwiki » à l'installation. Elle ne peut
    pas le déclarer elle-même : elle se désactiverait à chaque mise à jour.
    catalogue=False : sans le catalogue fourni, pour tester une exploration complète."""
    manifeste = json.loads((SOURCE / "manifest.json").read_text(encoding="utf-8"))
    if ankiweb:
        manifeste["conflicts"] = ["mediwiki"]
    cible.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(cible, "w", zipfile.ZIP_DEFLATED) as archive:
        for fichier in sorted(SOURCE.rglob("*")):
            # AnkiWeb refuse les archives qui contiennent __pycache__.
            if (
                fichier.is_file()
                and "__pycache__" not in fichier.parts
                and fichier.name != ".DS_Store"
                and (catalogue or "catalogue_initial" not in fichier.parts)
                and "images" not in fichier.parts  # cache personnel
            ):
                nom = fichier.relative_to(SOURCE).as_posix()
                if ankiweb and nom == "manifest.json":
                    archive.writestr(nom, json.dumps(manifeste, ensure_ascii=False, indent=2))
                else:
                    archive.write(fichier, nom)
    return cible


if __name__ == "__main__":
    # Le contenu est le même : Anki accepte les deux extensions.
    for nom in ("mediwiki.ankiaddon", "mediwiki.zip"):
        print(empaqueter(RACINE / "dist" / nom))
    print(empaqueter(RACINE / "dist" / "mediwiki-ankiweb.ankiaddon", ankiweb=True))
