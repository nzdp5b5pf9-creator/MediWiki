# MediWiki 1.4.1

MediWiki transforme les révisions Anki en collection de cartes médicales tirées de
Wikipédia, en anglais ou en français. Toutes les 100 réponses, un booster se débloque. Il contient
cinq vrais articles, jamais obtenus auparavant, avec leur image, leur introduction et
une rareté calculée à partir de leurs consultations réelles.

MediWiki lit l'historique d'Anki et n'y écrit jamais.

![Un booster ouvert](captures/booster-fr.png)

**Il faut** Anki 26.09.4 ou plus récent. Internet ne sert qu'aux images et aux textes.

Sommaire : [Installation](#installation) · [Premier lancement](#premier-lancement) ·
[Révisions](#ce-qui-est-compté) · [Boosters](#boosters) · [Rareté](#rareté) ·
[Collection](#collection) · [Domaines et récompenses](#domaines-et-récompenses) ·
[Langue](#langue) · [Paramètres](#paramètres) · [Hors connexion](#hors-connexion) ·
[Sauvegarde](#sauvegarde-et-restauration) · [Dépannage](#dépannage)

## Installation

Depuis AnkiWeb : **Outils > Greffons > Acquérir des greffons…**, coller le numéro de l'add-on,
puis redémarrer Anki.

Depuis un fichier, sur macOS :

1. Dans Anki, menu **Anki > À propos** : la version doit être 26.09.4 ou plus.
2. Menu **Outils > Greffons**.
3. Cliquer sur **Installer à partir d'un fichier…**
4. Choisir `mediwiki.ankiaddon`, puis confirmer.
5. Quitter Anki avec **⌘Q**, puis le rouvrir. Fermer la fenêtre ne suffit pas.

« MediWiki » apparaît dans la barre de menus et en haut de la fenêtre principale.

`mediwiki.zip` a le même contenu et s'installe de la même façon. Il ne faut pas le
décompresser. Si Safari l'a déjà fait, utiliser `mediwiki.ankiaddon`.

Pour mettre à jour, voir `MISE_A_JOUR.md`. Pour désinstaller : **Outils > Greffons**,
sélectionner MediWiki, **Supprimer**. La collection reste dans le dossier du profil.

## Premier lancement

MediWiki s'ouvre en anglais. Pour le français, voir [Langue](#langue).

Rien à attendre : MediWiki est livré avec son catalogue, soit 16 477 articles, dont
16 172 classés par rareté (24 décembre 2026). Réviser suffit : le premier booster peut
s'ouvrir dès 100 réponses, même sans Internet. Les images et les introductions arrivent
à l'affichage, avec une connexion.

Les consultations sont mesurées à nouveau tous les trois mois, en arrière-plan. Pour
l'empêcher, décocher **Réglages > Accès à Wikipédia**.

Un catalogue déjà commencé n'est jamais remplacé. Pour adopter celui qui est fourni :
quitter Anki, puis mettre `catalogue.db` à la corbeille dans le dossier des données. Ne
pas toucher à `collection.db`.

Le compteur part de zéro à l'installation : les révisions plus anciennes ne comptent pas.

## Ce qui est compté

Le compteur part de zéro au premier lancement de la version 0.2.0. Il lit
l'historique d'Anki, sans jamais y écrire, et note chaque ligne une seule fois.

| Situation | Effet |
| --- | --- |
| Révision, apprentissage, réapprentissage | 1 par réponse, même sur la même carte |
| Paquet filtré avec replanification | Compte |
| Paquet filtré sans replanification, aperçu dans le navigateur | Ne compte pas |
| Oublier une carte, fixer une échéance | Ne compte pas |
| Annuler une réponse | Le total baisse de 1 |
| Annuler la réponse qui a débloqué un booster | Le booster reste ; répondre à nouveau n'en donne pas un second |
| Supprimer une note déjà révisée | Le total ne change pas |
| Réponses du téléphone | Comptées à la synchronisation, même si elles arrivent tard |
| Changement de seuil | S'applique aux réponses pas encore converties |
| Paquet importé avec son historique | En attente, avec une question sur l'accueil |
| Réponses données avec MediWiki désactivé, ou par une autre extension | En attente aussi |

Limite : un historique étranger importé sur le téléphone arrive par
synchronisation. Il n'est arrêté que si ses réponses chevauchent les vôtres.

## Boosters

Un booster se débloque toutes les 100 réponses. Ce nombre se règle de 30 à 1 000.

**Boosters > Ouvrir un booster**, puis révéler les cartes une par une ou toutes
ensemble. Fermer la fenêtre au milieu ne perd rien : l'ouverture reprend où elle en était.

- Cinq cartes différentes, jamais obtenues. Aucun doublon n'est possible.
- Pour chaque carte, un niveau est tiré selon les probabilités, puis un article au
  hasard dans ce niveau.
- Les probabilités sont fixes. Un niveau épuisé laisse ses chances aux autres, en proportion.
- S'il reste moins de cinq cartes inédites, le booster reste en réserve.

## Rareté

Source : Wikimedia Pageviews, lecteurs humains, tous appareils, douze derniers mois
complets. Il faut une requête par article : les mesures avancent en arrière-plan,
avec l'exploration, et reprennent où elles s'étaient arrêtées.

| Niveau | Part des articles classés | Chance par carte |
| --- | --- | --- |
| Commun | 40 % les moins consultés | 60 % |
| Peu commun | 25 % | 22 % |
| Rare | 15 % | 10 % |
| Épique | 10 % | 5 % |
| Légendaire | 8 % | 2,5 % |
| Mythique | 2 % les plus consultés | 0,5 % |

- Classés : les articles validés avec au moins 6 mois de statistiques. Les autres
  sont « Non classés » et ne sont jamais tirés.
- Le rang vient de la moyenne mensuelle : un article de 8 mois n'est pas défavorisé.
- À égalité, tous reçoivent le même niveau, le plus courant.
- Renommage : les visites de chaque ancien titre comptent pour les mois où il
  désignait l'article, et seulement ceux-là. Le mois du renommage compte pour les deux.
- Premier classement, provisoire, à 300 articles classables, puis à chaque doublement.
  Classement complet quand l'exploration et les mesures sont finies.
- Nouvelle mesure après trois mois, ou avec « Rechercher les nouveautés ».
- Chaque classement a un numéro, inscrit sur les cartes.

Une carte obtenue garde sa rareté. Si un classement plus récent en donne une autre,
la Collection propose « Actualiser les raretés » ; l'ancienne valeur est archivée.

## Collection

- **Trier** par date, alphabet, rareté ou consultations.
- **Filtrer** par domaine, rareté et période, ou rechercher un titre.
- **Étiqueter** : ouvrir une carte, puis « Ajouter une étiquette ». Le nom est libre, une
  carte peut en porter plusieurs. Elles se retrouvent avec le filtre « Étiquette » ou la
  recherche. « Gérer les étiquettes » permet de les renommer ou de les supprimer ; les
  cartes restent.
- **Étiqueter plusieurs cartes** : « Sélectionner des cartes », cliquer sur chacune ou
  « Tout sélectionner », puis donner l'étiquette. La sélection se garde d'une page et d'un
  filtre à l'autre. Le même bandeau retire une étiquette.
- **Manquantes** montre les cartes à découvrir, sans leur titre.
- **Cliquer sur une carte** l'ouvre en grand : image et crédit, introduction,
  consultations, rareté, date, lien vers l'article.

Une carte obtenue reste lisible même si l'article change ou si le catalogue disparaît.

## Domaines et récompenses

Les 24 domaines (anatomie, cardiologie, neurologie…) sont suivis des autres
spécialités. Une carte compte dans chacun de ses domaines, mais n'est possédée qu'une fois.

Les récompenses marquent des paliers de cartes, des raretés, des ensembles
(neurotransmetteurs, hormones, nerfs crâniens…), puis 50 % et 100 % de chaque domaine.
Elles sont définitives. Celles de complétion attendent le classement complet, car le
total augmente encore avant. Un domaine de moins de cinq cartes n'en donne pas.

## Langue

**Réglages > Langue** a deux choix indépendants. On peut garder l'interface en français et
lire les cartes en anglais, ou l'inverse.

| Choix | Ce qui change |
| --- | --- |
| Interface | Menus, réglages, domaines, raretés, récompenses, dates et nombres |
| Cartes | Titre, résumé, introduction et lien vers l'article |

- La collection est la même dans les deux langues : mêmes cartes, mêmes raretés, mêmes
  étiquettes. On peut changer d'avis à tout moment.
- Les cartes anglaises ne sont pas des traductions automatiques : elles viennent de
  l'article correspondant de Wikipédia en anglais, trouvé par Wikidata.
- Les titres et résumés anglais sont fournis avec l'extension : ils s'affichent même sans
  Internet. L'introduction arrive à l'ouverture de la carte.
- Un catalogue installé avant la 1.4.1 ne les a pas toujours. Il les demande alors en
  arrière-plan, au premier passage en anglais, en six minutes environ.
- Sur 16 477 articles, 15 174 ont un article anglais, 1 271 n'ont qu'un nom anglais et 32
  n'ont ni l'un ni l'autre (24 décembre 2026).
- Sans article anglais, la carte prend le nom anglais de Wikidata et garde son introduction
  française ; c'est indiqué. Sans nom anglais non plus, elle reste en français.
- Cartes en anglais, la recherche trouve aussi les titres français.
- Les raretés viennent toujours des consultations de Wikipédia en français.
- À la première installation, tout est en anglais. Pour passer en français : **Settings >
  Language**, choisir « Français » deux fois, puis **Save**. Une collection créée avant la
  1.4.0 reste en français.

## Paramètres

| Réglage | Effet |
| --- | --- |
| Langue de l'interface, langue des cartes | Voir [Langue](#langue) |
| Réponses par booster | De 30 à 1 000. S'applique aux réponses pas encore converties |
| Animations | Décoché : aucun mouvement, y compris à l'ouverture |
| Accès à Wikipédia | Décoché : aucune requête |
| Requêtes par minute, délai d'attente | Rythme et patience du réseau. Les valeurs d'origine conviennent |
| Page de contact | Adresse envoyée à Wikimedia, qui la demande |
| Mode développeur | Désactivé par défaut. Ajoute une page technique : contrôle de la collection, état du catalogue, fin du journal. Ne modifie rien |

Les changements ne sont gardés qu'après **Enregistrer**.

## Catalogue médical

Le catalogue est fourni. « Rechercher les nouveautés » relance l'exploration ; dans ce cas,
elle avance en arrière-plan, s'arrête avec Anki et reprend seule au lancement
suivant, sauf si elle a été mise en pause.

1. Départ de 28 catégories, puis sous-catégories, niveau par niveau (10 au plus).
2. Les branches hors périmètre sont écartées par leur nom : personnes, pays,
   histoire, hôpitaux, œuvres, lois, médecine vétérinaire ou non conventionnelle.
3. Une branche est abandonnée si moins de 10 % des articles de ses catégories
   parentes sont médicaux.
4. À la fin, les catégories partagées par au moins 5 articles validés sont
   ajoutées à l'exploration.

Un article est validé avec deux preuves indépendantes : un portail médical sur
Wikipédia, et une référence médicale sur Wikidata (CIM, ATC, OMIM, Orphanet,
Terminologia Anatomica, branche médicale du MeSH…). Les autres articles ne
sont ni affichés, ni mesurés, ni tirés. Un article hors sujet peut être retiré depuis sa
fiche.

Un article peut avoir plusieurs spécialités. Elles sont déduites des catégories.

« Rechercher les nouveautés » reprend tout l'examen, sans rien effacer pendant ce
temps : nouveaux articles, renommages, fusions, suppressions.

### Réseau

- Une seule requête à la fois, 60 par minute par défaut (Wikimedia en autorise 200).
- Chaque requête porte le nom, la version et la page de contact de MediWiki.
- 429, 503 et `maxlag` : attente demandée par Wikimedia, puis reprise.
- Hors connexion : nouvel essai après 30 s, 1, 2, 5, puis 10 minutes.
- L'introduction et l'image d'un article ne sont téléchargées qu'à la consultation.
- Images : licences libres d'une liste fermée, avec auteur et lien vers la source.

## Hors connexion

| Sans Internet | |
| --- | --- |
| Compter les révisions, débloquer des boosters | Oui |
| Ouvrir un booster | Oui |
| Voir la collection, les domaines, les statistiques | Oui |
| Images et introductions déjà affichées | Oui |
| Images et introductions jamais affichées | Non, elles arrivent au retour du réseau |
| Titres anglais déjà reçus | Oui |
| Explorer, mesurer les consultations | Non, cela reprend tout seul |

## Sauvegarde et restauration

### Où sont les données

`~/Library/Application Support/Anki2/<profil>/mediwiki/`

Bouton direct : **Réglages > Ouvrir le dossier des données**. Dans le Finder : ⇧⌘G.

| Fichier | Contenu | À sauvegarder |
| --- | --- | --- |
| `collection.db` | Cartes, boosters, compteur, récompenses, étiquettes, réglages, décisions | **Oui** |
| `sauvegardes/` | Copies automatiques de `collection.db` | Utile |
| `catalogue.db` | Articles, consultations, titres anglais | Non : celui fourni reprend sa place, titres anglais compris |

Les images sont dans le dossier de l'extension, `user_files/images/`, limité à 500 Mo.
Elles se téléchargent à nouveau au besoin.

**Les sauvegardes d'Anki (`.colpkg`) et AnkiWeb ne contiennent pas MediWiki.**

### Copies automatiques

MediWiki copie la collection après chaque booster terminé et à chaque fermeture. Il
garde 7 copies quotidiennes et 4 hebdomadaires, plus une copie avant chaque
changement de format. Elles sont sur le même disque : elles ne protègent pas d'une
panne du Mac.

### Faire une copie ailleurs

**Réglages > Enregistrer une copie…**, puis choisir un disque externe ou iCloud Drive.
Un seul fichier contient toute la collection. Time Machine convient aussi.

### Restaurer

**Réglages > Restaurer une copie…**, puis choisir le fichier. MediWiki contrôle la
copie, annonce ce qu'elle contient et demande confirmation. La collection remplacée est
gardée dans `sauvegardes/`, sous le nom `avant-restauration-….db`.

Les révisions faites après la copie passent « en attente » : l'accueil propose de les
compter ou de les ignorer.

Si la collection est abîmée ou a disparu, MediWiki le dit et propose de reprendre la
dernière copie saine. Il ne repart jamais de zéro sans prévenir.

### Changer de Mac

1. Ancien Mac : **Enregistrer une copie…**
2. Nouveau Mac : installer Anki, synchroniser, installer MediWiki, relancer.
3. **Restaurer une copie…**

## Dépannage

| Problème | Que faire |
| --- | --- |
| MediWiki n'apparaît pas | Quitter Anki avec ⌘Q et le rouvrir. Vérifier qu'il est activé dans Outils > Greffons |
| L'installation est refusée, ou MediWiki est signalé incompatible | Mettre Anki à jour : 26.09.4 au minimum |
| Le compteur n'augmente pas | Un paquet filtré sans replanification et l'aperçu ne comptent pas |
| Des révisions sont « en attente » | Répondre à la question affichée sur l'accueil |
| Le booster ne s'ouvre pas | La raison est écrite sous le bouton : classement pas encore prêt, ou moins de cinq cartes inédites |
| L'exploration est arrêtée | Catalogue : le motif est affiché. Hors connexion, elle réessaie seule |
| Une image manque | Certains articles n'ont pas d'image, ou pas sous licence libre |
| Un réglage n'est pas gardé | Cliquer sur Enregistrer |
| « La collection ne peut pas être ouverte » | Cliquer sur « Restaurer la dernière sauvegarde » |

Pour signaler un problème : **Réglages > Copier le diagnostic**, puis coller le texte.
Il ne contient ni titres de cartes ni contenu d'Anki.

Journal complet : `~/Library/Application Support/Anki2/logs/addons/mediwiki/mediwiki.log`
(depuis AnkiWeb, « mediwiki » y est remplacé par le numéro de l'add-on)

## Sources et licences

MediWiki est un logiciel libre, sous licence [AGPL 3 ou ultérieure](LICENSE), comme Anki.
Chacun peut l'utiliser, le modifier et le partager, à condition de garder cette licence et
de fournir le code source. Il est fourni sans garantie.

Cette licence couvre le code, pas les contenus. Le catalogue fourni reprend des titres,
des catégories et de courtes descriptions de Wikipédia (CC BY-SA 4.0), et des données de
Wikidata (CC0). Projet indépendant, sans lien avec la Fondation Wikimedia ni avec Anki.

Les gravures de fond viennent de *Gray's Anatomy* (édition de 1918, dessins de Henry
Vandyke Carter), dans le domaine public.

Les textes viennent de Wikipédia en français et en anglais (CC BY-SA 4.0) ; les noms et
descriptions anglais courts, de Wikidata (CC0). Chaque image affiche son auteur, sa
licence et un lien vers sa source. MediWiki n'est pas un outil de référence clinique.
