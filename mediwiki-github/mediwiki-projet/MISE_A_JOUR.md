# Mettre MediWiki à jour

1. Par précaution : **Réglages > Enregistrer une copie…** (à partir de la 1.0.0). Depuis
   une version 0.x : **Réglages > Ouvrir le dossier des données**, quitter Anki, puis
   copier `collection.db` ailleurs.
2. **Outils > Greffons > Installer à partir d'un fichier…** et choisir le nouveau
   `mediwiki.ankiaddon`. **Ne pas supprimer l'ancienne version avant.**
3. Quitter Anki avec **⌘Q**, puis le rouvrir.
4. Vérifier **Réglages > Version** et le nombre de cartes sur l'accueil.

## Ce qui est gardé

Cartes, boosters, compteur, récompenses, réglages, décisions, catalogue et images. La
collection est hors du dossier de l'extension : la mise à jour n'y touche pas. Si son
format change, une copie `avant-migration-….db` est faite d'abord dans `sauvegardes/`.
Si la conversion échoue, la collection reste comme avant.

## Passer à la version d'AnkiWeb

L'installer avec son numéro, puis redémarrer Anki. L'ancienne copie locale est désactivée
d'elle-même et peut être supprimée dans Greffons. La collection est reprise telle quelle ;
seules les images se téléchargent à nouveau.

## De la 1.4.0 à la 1.4.1

- Une nouvelle installation démarre en anglais, interface et cartes. Une mise à jour ne
  change pas la langue déjà en place.
- Les titres anglais sont fournis avec l'extension.

## De la 1.3 à la 1.4.0

- MediWiki et ses cartes peuvent passer en anglais : **Réglages > Langue**. Rien ne change
  sans le demander : une collection existante reste en français.
- Le catalogue en place est gardé, avec une table de plus pour les titres anglais.

## De la 1.2.0 à la 1.3.0

- Un catalogue complet est fourni. Il s'installe seulement si l'exploration n'a jamais
  commencé, ou si le catalogue en place est endommagé.

## De la 1.1.0 à la 1.2.0

- Plusieurs cartes peuvent être étiquetées ensemble.
- Le texte « Sans image libre » disparaît.

## De la 1.0.0 à la 1.1.0

- Les probabilités reprennent leurs valeurs d'origine et ne se règlent plus.
- Un seuil inférieur à 30 réponses passe à 30.
- Les articles « à revoir » et « rejetés » disparaissent du catalogue.
- Les étiquettes et les gravures s'ajoutent.

## De la 0.6.0 à la 1.0.0

- Le banc d'essai, ses données simulées et les cartes de test sont supprimés.
- Le mode développeur affiche désormais un contrôle technique.
- Deux boutons s'ajoutent : enregistrer et restaurer une copie.

## Revenir en arrière

Une version ancienne refuse d'ouvrir une collection plus récente, pour ne pas l'abîmer.
Anki fermé, remplacer `collection.db` par la copie `sauvegardes/avant-migration-v….db`,
puis installer l'ancienne version. Les cartes obtenues depuis sont perdues.

## Quand Anki change de version

MediWiki dépend d'Anki. Après une grande mise à jour d'Anki, faire une copie avant de
continuer. En cas de souci, désactiver MediWiki dans Greffons : la collection attend.
