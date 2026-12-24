# MediWiki

An Anki add-on that turns your reviews into a collection of medical cards from Wikipedia.
[Version française](#français)

![An open booster](mediwiki-github/mediwiki-projet/captures/booster.png)

Every 100 answers in Anki unlock a booster with five real medical articles you have never
had before. Each card shows its introduction, its rarity and, when a freely licensed one
exists, an image. The interface and the cards are available in English and in French.

## Installation

Requires Anki 26.09.4 or later, on a computer.

1. Download [`mediwiki-ankiweb.ankiaddon`](mediwiki-ankiweb.ankiaddon).
2. In Anki, open **Tools > Add-ons > Install from file…** and choose it.
3. Quit Anki and open it again. **MediWiki** appears at the top of the main window.

## Source code

Everything is in [`mediwiki-github`](mediwiki-github). The documentation is in French:
[user guide](mediwiki-github/README.md), [known limitations](mediwiki-github/mediwiki-projet/LIMITATIONS.md),
[development notes](mediwiki-github/mediwiki-projet/DEVELOPPEMENT.md).

## Use of Wikimedia data

MediWiki uses the Wikipedia, Wikidata, Wikimedia Commons and Pageviews APIs to fetch
articles, images and page view statistics. It sends one API request at a time, 60 per minute
by default, identifies itself with this page as its contact address, caches what it
receives and credits every text and image.

## Contact

For any question about MediWiki or its automated requests, please open an
[issue](https://github.com/nzdp5b5pf9-creator/MediWiki/issues).

## Licence

Code: [AGPL 3 or later](mediwiki-github/mediwiki-projet/LICENSE). Texts: Wikipedia, CC BY-SA 4.0. MediWiki is
an independent project, not affiliated with the Wikimedia Foundation or Anki. It is not a
clinical reference.

---

## Français

MediWiki est une extension pour Anki, destinée aux étudiants en médecine. Toutes les 100
réponses, un booster se débloque, avec cinq vrais articles médicaux de Wikipédia.

- **Installer :** télécharger [`mediwiki-ankiweb.ankiaddon`](mediwiki-ankiweb.ankiaddon), puis
  dans Anki **Outils > Greffons > Installer à partir d'un fichier…**, et redémarrer Anki.
- **Passer en français :** MediWiki s'ouvre en anglais. Aller dans **Settings**, choisir
  « Français » pour l'interface et pour les cartes sous **Language**, puis **Save**.
- **En savoir plus :** [mode d'emploi](mediwiki-projet/README.md).
- **Contact, y compris pour les requêtes automatisées :** les
  [issues](https://github.com/nzdp5b5pf9-creator/MediWiki/issues) de ce dépôt.
