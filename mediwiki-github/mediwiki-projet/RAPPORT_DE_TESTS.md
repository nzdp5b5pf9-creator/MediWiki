# Rapport de tests, MediWiki 1.4.1

24 décembre 2026, sous Linux.

| Anki | Python | Résultat |
| --- | --- | --- |
| 26.11 | 3.13 | **253 réussis sur 253** |
| 26.09.4 | 3.13 | **253 réussis sur 253** |

235 tests portent sur les modules, 18 pilotent un vrai Anki sans écran. Les archives
testées sont exactement celles livrées (même empreinte SHA-256 pour les deux, seul le nom change) :
`d0cbf2a09f716277539300556e7512fcb11960c0823f1f56e85cb52f3b3f2b2e`

Archive pour AnkiWeb (seul `manifest.json` diffère) :
`7a8b7b3c9480a9006473f5c6bc31205f9aba9ba1d38d373ac76df9719579ab59`

**Pas testé : macOS, ni l'échange direct avec le vrai Wikipédia.** Un serveur local
rejoue des formats relevés sur les vrais sites. Voir `LIMITATIONS.md`.

## Installation des archives livrées

| Vérification | Résultat |
| --- | --- |
| Structure : `manifest.json` et `__init__.py` à la racine, aucun fichier de test, cache ou donnée | Conforme |
| Contenu de l'archive identique au code source | Identique |
| `mediwiki.ankiaddon` dans un Anki neuf, par la fonction d'installation d'Anki | Installée, sans erreur |
| `mediwiki.zip` dans un autre Anki neuf | Installée, sans erreur |
| Pour chacune, profil neuf **sans réseau** : catalogue fourni posé, 100 révisions, booster, cinq vraies cartes, redémarrage | Aucune requête, rien de perdu |
| Puis, sans le catalogue fourni : exploration, 100 révisions, booster, cinq cartes, redémarrage | Tables identiques ligne par ligne |
| Mise à jour de la 1.3.1 avec une collection | Cartes, compteur, récompenses et images identiques |
| Archive AnkiWeb, dossier numéroté, par-dessus une copie locale | Copie locale désactivée, collection reprise à l'identique |
| Les deux copies actives de force | Une seule travaille, une réponse compte une fois |

## Sauvegarde et restauration

| Situation | Résultat |
| --- | --- |
| Enregistrer une copie, avancer de 3 révisions et 5 cartes, restaurer | État de la copie retrouvé |
| Les 3 révisions faites depuis | En attente d'une décision |
| Refus, fichier étranger, fichier abîmé, choix annulé | Collection inchangée |
| Panne d'écriture pendant la restauration | Collection précédente intacte |
| Collection abîmée ou disparue | Signalée, dernière copie saine proposée |

## Fonctionnement

| Domaine | Vérifié |
| --- | --- |
| Compteur | 99, 100, 200, 250 révisions ; annulation ; doublons ; 2 000 événements au hasard comparés à un calcul indépendant |
| Synchronisation | Vrai serveur Anki, réponses d'un second appareil |
| Boosters | Cinq cartes inédites, jamais de doublon, reprise après fermeture |
| Probabilités | Plus aucun champ ; la base refuse toute modification |
| Seuil | 29 refusé, 30 à 1 000 acceptés ; un ancien réglage trop bas passe à 30 |
| Articles écartés | Absents de la recherche, des chiffres, des mesures et des tirages |
| Étiquettes | Poser, retirer, chercher, filtrer, renommer, supprimer, par les vrais écrans |
| Sélection multiple | Choisir, tout sélectionner, étiqueter, retirer ; toutes les cartes ou aucune ; une carte manquante est refusée |
| Raretés | Parts exactes ; 200 000 cartes tirées, fréquences conformes |
| Catalogue fourni | 16 477 articles, raretés recalculées à l'identique, aucune donnée personnelle ; ne remplace jamais un catalogue commencé ; fichier abîmé toléré |
| Langues | Aucune traduction manquante ni inutile ; chaque écran parcouru en anglais, à la recherche de français restant ; interface et cartes réglées séparément |
| Cartes en anglais | Titres par lots de 50, cartes obtenues d'abord, coupure et reprise ; introduction anglaise à l'ouverture ; retour au français si l'article anglais n'existe pas ; recherche dans les deux langues ; hors connexion |
| Installation neuve | Anglais partout, même dans un Anki français, sans réseau et sans rien télécharger ; passage au français et retour |
| Changement de langue | La collection enregistrée ne change pas ; retour au français à l'identique |
| Catalogue | Pagination, boucles, renommages, fusions, reprise après arrêt |
| Réseau | Une seule requête à la fois, attentes demandées par Wikimedia, 16 réponses invalides refusées |
| Hors connexion | Collection, images et introductions déjà vues lisibles |
| Collection | Recherche, filtres, tris, pages, domaines, récompenses |
| Arrêts brutaux | Processus tué 20 fois en pleine écriture : collection cohérente |
| Mode développeur | Désactivé par défaut ; plus aucune simulation possible |

## Vitesse

Avec 100 000 révisions, 3 000 cartes et 20 000 articles :

| Action | Durée |
| --- | --- |
| Travail ajouté à chaque réponse | 8 ms, 12 ms au plus |
| Afficher la collection | 25 ms |
| Afficher les statistiques | 138 ms |

## À vérifier sur le Mac

| Étape | Résultat attendu |
| --- | --- |
| Installer par-dessus la version actuelle, ⌘Q, rouvrir | Même nombre de cartes ; Réglages indique 1.4.1 |
| Répondre à 3 cartes | Le compteur augmente de 3 |
| Ouvrir un booster | Cinq cartes |
| Sélectionner trois cartes, les étiqueter, filtrer par cette étiquette | Les trois cartes sont retrouvées |
| Réglages > Langue : tout passer en English, Enregistrer | L'écran change aussitôt ; les cartes obtenues prennent leur titre anglais |
| Ouvrir une carte | Introduction en anglais, lien vers en.wikipedia.org |
| Revenir au français | Mêmes cartes qu'avant |
| Parcourir les onglets | Une gravure différente à droite de chacun |
| Réglages > Enregistrer une copie… | Un fichier `.db` à l'endroit choisi |
| Réglages > Restaurer une copie…, choisir ce fichier | Même nombre de cartes |
