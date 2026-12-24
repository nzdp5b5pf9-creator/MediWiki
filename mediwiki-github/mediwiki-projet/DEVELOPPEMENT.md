# Développement

L'extension n'a aucune dépendance en dehors de ce qu'Anki fournit.

## Tests

```
python3.13 -m venv venv
venv/bin/pip install "aqt[qt]==26.11" pytest
venv/bin/python outils/empaqueter.py
venv/bin/python -m pytest
```

Les tests d'intégration installent les archives de `dist/` avec le gestionnaire d'Anki,
dans un dossier temporaire, puis pilotent un vrai Anki sans écran. Ils ne touchent
jamais au profil réel.

- `MW_ANCIENNE=dossier` : projet en version 1.3.1, pour le test de mise à jour. Sans
  lui, ce test est sauté.
- `MW_CAPTURES=dossier` : captures d'écran.

`tests/integration/faux_wikimedia.py` remplace Wikipédia pendant les tests. Il n'est
pas dans l'extension.

## Commandes

- Archives : `python3 outils/empaqueter.py`
- Catalogue sans Anki : `python3 outils/explorer.py DOSSIER`
- Catalogue fourni : `python3 outils/preparer_catalogue.py CATALOGUE.db`, à partir d'un
  catalogue terminé. Retire les introductions lues et les articles écartés. Mettre à jour
  les nombres attendus dans `tests/unitaires/test_catalogue_fourni.py` et le README.
- Console d'Anki sur macOS : `/Applications/Anki.app/Contents/MacOS/anki`

## Langues

Le texte français du code sert de clé. Dans Python et dans `app.js`, écrire
`t("Bonjour {nom}", …)`, puis ajouter la ligne dans `mediwiki/langues/en.json`. La page
`index.html` est traduite sans marquage particulier. `tests/unitaires/test_langue.py`
échoue si une traduction manque ou ne sert plus.

La collection (`collection.db`) est toujours écrite en français. L'anglais des cartes est
dans la table `traduction` de `catalogue.db`, et s'applique à l'affichage. La langue d'une
collection neuve est `LANGUE_INITIALE`, dans `anki_adapter/profil.py`.

Pour livrer les titres anglais avec l'extension, passer MediWiki en anglais, attendre la
fin, puis lancer `outils/preparer_catalogue.py` sur ce `catalogue.db` : il les conserve.

## Publier une version

1. Changer le numéro dans `mediwiki/version.py` et `mediwiki/manifest.json`.
2. Changement de schéma : ajouter un fichier numéroté dans `donnees/migrations/`. Ne
   jamais modifier ceux qui existent.
3. Fabriquer les archives, puis lancer tous les tests.

## Fichiers

```
mediwiki/                     extension livrée
  __init__.py                 branchement sur Anki
  manifest.json               nom et version minimale d'Anki
  version.py
  langue.py                   traduction de l'interface : t("texte français")
  langues/en.json             {français: anglais}
  anki_adapter/hooks.py       branchement sur les événements d'Anki
  anki_adapter/profil.py      une base par profil, événements d'Anki
  anki_adapter/historique.py  lecture de l'historique d'Anki
  anki_adapter/telechargeur.py  file de téléchargements
  donnees/controle.py         contrôle de cohérence de la collection
  anki_adapter/journal.py     journal d'Anki, erreurs contenues
  donnees/base.py             ouverture, contrôles, transactions, migrations
  donnees/migrations/001_initial.sql, 002_progression.sql, 003_avis.sql, 004_cartes.sql, 005_recompenses.sql, 006_sans_cartes_de_test.sql
  donnees/sauvegarde.py       copies, rotation, restauration
  donnees/depots.py           requêtes
  donnees/erreurs.py
  donnees/depot_catalogue.py  requêtes du catalogue
  donnees/migrations_catalogue/  schéma de catalogue.db
  wikimedia/client.py         seul accès à Internet : débit, attentes, erreurs
  wikimedia/requetes.py       demandes à MediaWiki et Wikidata
  catalogue/regles.py         catégories de départ, preuves, exclusions, spécialités
  catalogue/validateur.py     médical, à revoir ou rejeté
  catalogue/explorateur.py    parcours étape par étape
  catalogue/exploration.py    arrière-plan, pause, reprise
  catalogue/consultation.py   introduction et image d'un article
  catalogue/traduction.py     titres anglais, en arrière-plan
  catalogue/licences.py, specialites.py
  catalogue/consultations.py  mesures, renommages, campagnes
  catalogue/classement.py     calcul des raretés
  donnees/depot_cartes.py     boosters, cartes obtenues, probabilités
  metier/galerie.py           vue d'ensemble, filtres, comptes par domaine
  metier/recompenses.py       définitions des récompenses
  metier/cartes.py            modèle de carte
  metier/tirage.py            tirage de vraies cartes
  metier/parametres.py        valeurs par défaut et validation
  metier/compteur.py          origine des réponses, total, déblocage
  interface/fenetre.py        fenêtre
  interface/pont.py           messages entre la page et Python
  interface/copies.py         enregistrer ou restaurer une copie
  interface/web/              index.html, style.css, app.js
outils/empaqueter.py          fabrique les deux archives
outils/explorer.py            construit un catalogue sans Anki
tests/unitaires/              base, paramètres, compteur, catalogue, cartes, galerie, audit, langue
tests/integration/            vrai Anki piloté, archives livrées, mise à jour
```
