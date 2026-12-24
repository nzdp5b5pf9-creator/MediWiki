# Limitations connues, version 1.4.1

## Non vérifié pendant le développement

- **macOS.** Les tests automatiques ont tourné sous Linux, avec les mêmes versions
  d'Anki, de Python et de Qt. L'auteur utilise MediWiki sur Mac ; la 1.4.1 reste à y
  essayer.
- **Échange direct avec Wikipédia et Wikidata.** L'environnement de test le bloque. Les
  tests emploient un serveur local qui rejoue des formats relevés sur les vrais sites, y
  compris ceux des titres et introductions anglais (24 décembre 2026).

## Catalogue

- La validation est automatique. Un article hors sujet peut passer ; sa fiche
  permet de le retirer.
- Seuls les articles validés existent dans MediWiki. De vrais sujets médicaux mal
  référencés sur Wikidata peuvent donc manquer.
- Un article retiré à la main ne peut être rétabli que tant que sa fiche est ouverte.
- Les spécialités viennent des catégories de Wikipédia et en ont les défauts.
- Les consultations mesurent la popularité, pas l'importance médicale.
- Le catalogue fourni date du 24 décembre 2026. « Rechercher les nouveautés » le met à
  jour, mais relit tout : compter plusieurs heures.
- Une nouvelle version de MediWiki ne remplace pas le catalogue déjà en place.
- Les textes viennent de Wikipédia et peuvent contenir des erreurs. Ils ne remplacent
  ni un cours ni une recommandation.

## Anglais

- Faute d'article anglais, 1 303 cartes ou articles sur 16 477 gardent leur introduction en
  français (8 %). 32 d'entre eux gardent aussi leur titre français.
- L'article anglais peut avoir un périmètre un peu différent de l'article français.
- L'image, sa légende et les catégories restent celles de l'article français.
- La rareté mesure la popularité en français, même pour une carte lue en anglais.

## Compteur

- Un historique étranger importé sur le téléphone n'est repéré que s'il chevauche le vôtre.
- Les révisions faites avec MediWiki désactivé attendent une décision sur l'accueil.

## Collection

- Un seul ordinateur : la collection n'est pas synchronisée entre plusieurs Mac, ni sur
  AnkiMobile.
- Elle n'est pas dans les sauvegardes d'Anki.
- Supprimer un profil dans Anki met aussi sa collection MediWiki à la corbeille.
- Les 1 à 4 dernières cartes inédites attendent que le catalogue grandisse.

## Divers

- Interface en thème clair seulement.
- Le diagnostic et le journal restent en français.
- Une future version d'Anki peut demander une adaptation.
