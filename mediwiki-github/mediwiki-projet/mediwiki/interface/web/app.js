"use strict";

const MediWiki = (() => {
  const $ = (selecteur) => document.querySelector(selecteur);
  const tous = (selecteur, racine = document) => [...racine.querySelectorAll(selecteur)];
  const VUES = ["accueil", "collection", "boosters", "catalogue", "statistiques", "parametres", "developpeur", "ouverture", "article"];

  let vueCourante = "accueil";
  let etatCourant = null;
  let formulaireModifie = false;
  const ouvertureGains = []; // récompenses à annoncer à la fin du booster
  let ouverture = null; // { booster } pendant l'ouverture

  // Toutes les réponses de Python sont des objets, avec « erreur » en cas d'échec.
  function demander(action, donnees) {
    const corps = donnees === undefined ? "" : ":" + JSON.stringify(donnees);
    return new Promise((resoudre) => pycmd("mediwiki:" + action + corps, resoudre));
  }

  function creer(balise, proprietes = {}, ...enfants) {
    const element = Object.assign(document.createElement(balise), proprietes);
    element.append(...enfants);
    return element;
  }

  // Langue : le texte français sert de clé, langues/en.json donne l'anglais.
  let langue = "fr";
  let textes = {};
  const region = () => (langue === "en" ? "en-GB" : "fr");

  function t(texte, valeurs) {
    texte = textes[texte] ?? texte;
    return valeurs ? texte.replace(/\{(\w+)\}/g, (tout, nom) => valeurs[nom] ?? tout) : texte;
  }

  // « 0 carte », mais « 0 cards ».
  const plusieurs = (n) => (langue === "en" ? n !== 1 : n > 1);
  const pluriel = (n, mot) => `${n.toLocaleString(region())} ${t(mot)}${plusieurs(n) ? "s" : ""}`;

  function date(texte) {
    if (!texte) return t("Aucune");
    // Une date seule est locale : midi évite tout décalage de jour.
    const valeur = new Date(texte.length === 10 ? texte + "T12:00:00" : texte);
    return valeur.toLocaleDateString(region(), { day: "numeric", month: "long", year: "numeric" });
  }

  function ecrire(champ, valeur) {
    for (const element of tous(`[data-champ="${champ}"]`)) element.textContent = valeur;
  }

  // La carte, en trois formats : « mini » (booster), « petit » (galerie), « grand »
  // ------------------------------------------------------------------

  const nombreLu = (n) => n.toLocaleString(region());
  const mois = (texte) => new Date(texte + "-15T12:00:00").toLocaleDateString(region(), { month: "long", year: "numeric" });

  function lien(texte, adresse) {
    // Seules les adresses web sont cliquables.
    return /^https?:\/\//.test(adresse ?? "") ? creer("a", { href: adresse, textContent: texte }) : document.createTextNode(texte);
  }

  // Six traits, dont autant de pleins que le niveau.
  function marqueRarete(r) {
    const echelle = creer("span", { className: "echelle" }, ...[1, 2, 3, 4, 5, 6].map((n) => creer("i", { className: r && n <= r.niveau ? "plein" : "" })));
    echelle.setAttribute("aria-hidden", "true");
    return creer("span", { className: "rarete" }, echelle, creer("span", { textContent: r ? r.libelle : t("Non classée") }));
  }

  function planche(c, erreur) {
    const cadre = creer("span", { className: "planche" });
    const image = c.image;
    if (image?.adresse) {
      const rapport = image.largeur && image.hauteur ? image.largeur / image.hauteur : 1;
      // Une photo remplit la vignette ; un schéma ou un format très allongé reste entier.
      const entiere = image.schema || rapport < 0.6 || rapport > 2.2;
      cadre.append(creer("img", { src: image.adresse, alt: t("Illustration : {titre}", { titre: c.titre }), className: entiere ? "entiere" : "", loading: "lazy", decoding: "async", draggable: false }));
      return cadre;
    }
    cadre.classList.add("sans-image");
    const initiale = creer("span", { className: "initiale", textContent: (c.titre.match(/\p{L}/u) ?? c.titre)[0].toUpperCase() });
    initiale.setAttribute("aria-hidden", "true");
    const raison = c.sans_image ? "" : erreur || !etatCourant?.parametres?.reseau_actif ? t("Image non téléchargée") : "";
    cadre.append(initiale, creer("span", { className: "raison", textContent: raison }));
    return cadre;
  }

  const creditTexte = (i) => t("Image : {auteur}, {licence}", { auteur: t(i.auteur), licence: t(i.licence) });

  // marquer : ce que la page ajoute à la carte, même quand son image arrive après coup.
  function carte(c, format, { ouvrir, erreur, marquer } = {}) {
    if (c.manquante) return carteManquante(c);
    const classes = `fiche-carte ${format} r-${c.rarete?.code ?? "aucune"}`;
    const element = format === "grand" ? grandeCarte(c, classes, erreur) : petiteCarte(c, classes, format, ouvrir, erreur);
    element.dataset.page = c.page_id;
    // Pour remplacer la carte quand son image arrive.
    element.refaire = (nouvelle, probleme) => element.replaceWith(carte(nouvelle, format, { ouvrir, marquer, erreur: probleme }));
    marquer?.(element);
    return element;
  }

  // Une carte pas encore obtenue : la même silhouette, fermée.
  // Son titre reste secret : seuls son domaine et sa rareté sont connus.
  function carteManquante(c) {
    const cadenas = creer("span", { className: "cadenas" });
    cadenas.setAttribute("aria-hidden", "true");
    return creer("div", { className: `fiche-carte petit manquante r-${c.rarete.code}` },
      creer("span", { className: "planche sans-image" }, cadenas),
      creer("span", { className: "credit" }),
      creer("span", { className: "cartel" },
        creer("span", { className: "nom", textContent: t("Carte à découvrir") }),
        creer("span", { className: "specialite", textContent: c.specialites[0] ?? "" })),
      creer("span", { className: "pied" }, marqueRarete(c.rarete), creer("span", { className: "vues", textContent: t("Pas encore obtenue") })));
  }

  function petiteCarte(c, classes, format, ouvrir, erreur) {
    const vues = c.consultations ? t("{n} vues", { n: nombreLu(c.consultations.total) }) : "";
    const element = creer(ouvrir ? "button" : "span", { className: classes },
      planche(c, erreur),
      creer("span", { className: "credit", textContent: c.image?.adresse ? creditTexte(c.image) : "" }),
      creer("span", { className: "cartel" },
        creer("span", { className: "nom", textContent: c.titre }),
        creer("span", { className: "resume", textContent: c.resume }),
        creer("span", { className: "specialite", textContent: c.specialites[0] ?? "" }),
        c.etiquettes.length ? creer("span", { className: "etiquettes" }, ...c.etiquettes.map((e) => creer("span", { textContent: e.nom }))) : ""),
      creer("span", { className: "pied" }, marqueRarete(c.rarete), creer("span", { className: "vues", textContent: vues })));
    if (ouvrir) element.addEventListener("click", ouvrir);
    return element;
  }

  function grandeCarte(c, classes, erreur) {
    const figure = creer("figure", {}, planche(c, erreur));
    const image = c.image;
    if (image?.auteur) {
      figure.append(creer("figcaption", {}, lien(t("Image"), image.source_url), t(" : {auteur}, ", { auteur: t(image.auteur) }), lien(t(image.licence), image.licence_url), "."));
    }

    const liste = creer("dl");
    const ligne = (terme, ...contenu) => liste.append(creer("div", {}, creer("dt", { textContent: terme }), creer("dd", {}, ...contenu)));
    const r = c.rarete;
    ligne(t("Rareté"), marqueRarete(r), creer("small", {
      textContent: r ? t(r.provisoire ? "Classement nº {n}, provisoire, du {date}" : "Classement nº {n} du {date}", { n: r.classement, date: date(r.classement_le) }) : c.sans_rarete }));
    const v = c.consultations;
    if (v) {
      ligne(t("Consultations"), t("{n} vues", { n: nombreLu(v.total) }), creer("small", {
        textContent: t("De {debut} à {fin}", { debut: mois(v.debut), fin: mois(v.fin) }) + (v.mois < 12 ? t(", dont {n} mois de données", { n: v.mois }) : "")
          + (langue === "en" ? t(", Wikipédia en français") : "") }));
    }
    if (c.specialites.length) ligne(t(c.specialites.length > 1 ? "Spécialités" : "Spécialité"), c.specialites.join(", "));
    ligne(t("Collection"), c.obtenue_le ? t("Obtenue le {date}", { date: date(c.obtenue_le) }) : t("Pas encore obtenue"));
    return creer("div", { className: classes }, figure,
      creer("div", { className: "cartel" },
        creer("h1", { className: "nom", textContent: c.titre }),
        creer("p", { className: "resume", textContent: c.resume }),
        liste,
        creer("p", { className: "source" }, lien(t("Lire l'article sur Wikipédia"), c.url))));
  }

  // Demande ce qui manque aux cartes affichées ; chacune revient par ficheCompletee.
  function completer(cartes) {
    const articles = cartes.filter((c) => !c.manquante && ((c.image && !c.image.adresse) || !c.resume)).map((c) => c.page_id);
    if (articles.length) demander("completer", { articles });
  }

  function galerie(conteneur, cartes, origine, options = {}) {
    conteneur.replaceChildren(...cartes.map((c) => carte(c, "petit", { ouvrir: () => ouvrirArticle(c.page_id, origine), ...options })));
    completer(cartes);
  }

  function pagination(nav, { total, page, par_page: parPage }) {
    const pages = Math.ceil(total / parPage);
    nav.hidden = pages < 2;
    nav.querySelector("span").textContent = t("Page {n} sur {total}", { n: nombreLu(page + 1), total: nombreLu(pages) });
    const [avant, apres] = tous("button", nav);
    avant.disabled = page === 0;
    apres.disabled = page + 1 >= pages;
  }

  // Accueil
  // ------------------------------------------------------------------

  const part = (c) => (c.disponibles ? (100 * c.obtenues) / c.disponibles : 0);
  // Jamais « 100 % » ni « 0 % » par arrondi.
  function partTexte(c) {
    const p = part(c);
    if (p > 0 && p < 0.1) return t("< 0,1 %");
    if (p > 99.9 && p < 100) return t("> 99,9 %");
    return pourcent(Math.round(p * 10) / 10);
  }

  const surTotal = (c) => t("{n} sur {total}", { n: nombreLu(c.obtenues), total: nombreLu(c.disponibles) });

  function jauge(c) {
    const barre = creer("span", { className: "jauge" }, creer("i"));
    barre.firstChild.style.width = Math.min(100, part(c)) + "%";
    barre.setAttribute("aria-hidden", "true");
    return barre;
  }

  // Une entrée d'index : le nom, un filet qui se remplit, le compte.
  function entreeDomaine(d) {
    const bouton = creer("button", { disabled: !d.disponibles },
      creer("span", { className: "nom", textContent: d.libelle }),
      creer("span", { className: "compteur", textContent: d.disponibles ? surTotal(d) : t("Aucune carte") }),
      d.disponibles ? jauge(d) : "",
      creer("span", { className: "part", textContent: d.disponibles ? partTexte(d) : "" }));
    bouton.addEventListener("click", () => ouvrirDomaine(d.id));
    return creer("li", {}, bouton);
  }

  async function afficherAccueil() {
    if (!etatCourant?.base.prete) return;
    const a = await demander("accueil");
    if (a.erreur) return;
    const total_ = a.total;
    $("#accueil-chiffres").replaceChildren(...definitions([
      [t("Boosters disponibles"), etatCourant.boosters.disponibles],
      [t("Cartes possédées"), total_.obtenues],
      [t("Complétion"), a.classe ? t("{part} de {cartes}", { part: partTexte(total_), cartes: pluriel(total_.disponibles, "carte") }) + (a.complet ? "" : t(", total provisoire")) : t("Attend le premier classement")],
      [t("Récompenses"), a.recompenses],
      [t("Révisions effectuées"), etatCourant.progression.total]]));
    $("#accueil-dernieres").hidden = !a.dernieres.length;
    galerie($("#accueil-cartes"), a.dernieres, { vue: "accueil" });
    $("#accueil-domaines-bloc").hidden = !a.classe;
    // Les plus avancés d'abord ; à égalité, l'ordre habituel.
    const avances = [...a.domaines].filter((d) => d.disponibles).sort((x, y) => part(y) - part(x)).slice(0, 8);
    $("#accueil-domaines").replaceChildren(...avances.map(entreeDomaine));
  }

  // Collection : cartes, domaines, récompenses
  // ------------------------------------------------------------------

  let partie = "cartes";
  let pageCollection = 0;
  let demandeGalerie = 0;

  function montrerPartie(nom) {
    partie = nom;
    if (nom !== "cartes") selectionner(false);
    for (const p of ["cartes", "domaines", "recompenses"]) $("#partie-" + p).hidden = p !== nom;
    for (const bouton of tous(".sousnav button")) {
      if (bouton.dataset.partie === nom) bouton.setAttribute("aria-current", "page");
      else bouton.removeAttribute("aria-current");
    }
    return { cartes: afficherCollection, domaines: afficherDomaines, recompenses: afficherRecompenses }[nom]();
  }

  function aller(nom) {
    partie = nom;
    montrer("collection");
  }

  function ouvrirDomaine(id) {
    const champs = $("#filtres").elements;
    $("#filtres").reset();
    champs.specialite.value = id;
    champs.possession.value = "toutes";
    pageCollection = 0;
    aller("cartes");
  }

  function depuis(periode) {
    if (!periode) return null;
    const jour = new Date();
    jour.setHours(0, 0, 0, 0);
    if (periode === "annee") jour.setMonth(0, 1);
    else jour.setDate(jour.getDate() - Number(periode));
    return jour.getTime();
  }

  function remplirFiltres() {
    const { niveau, specialite } = $("#filtres").elements;
    if (niveau.options.length) return;
    const option = (valeur, texte) => creer("option", { value: valeur, textContent: texte });
    niveau.replaceChildren(option("", t("Toutes")), ...etatCourant.chances.map((c) => option(c.niveau, c.libelle)));
    const groupe = (nom, liste) => creer("optgroup", { label: nom }, ...liste.map((d) => option(d.id, d.libelle)));
    specialite.replaceChildren(option("", t("Tous")), groupe(t("Collections"), etatCourant.domaines.principaux), groupe(t("Autres"), etatCourant.domaines.autres));
  }

  function criteresCollection() {
    const champs = $("#filtres").elements;
    // Une date d'obtention n'a de sens que pour les cartes obtenues.
    champs.periode.disabled = champs.possession.value !== "obtenues";
    return {
      texte: champs.texte.value, specialite: champs.specialite.value || null,
      niveau: champs.niveau.value ? Number(champs.niveau.value) : null,
      possession: champs.possession.value, tri: champs.tri.value,
      etiquette: champs.etiquette.value ? Number(champs.etiquette.value) : null,
      depuis: champs.periode.disabled ? null : depuis(champs.periode.value), page: pageCollection };
  }

  // Sélection de plusieurs cartes. Elle se garde d'une page et d'un filtre à l'autre.
  let selection = null; // Set d'articles, ou null hors du mode sélection
  let demandeSelection = 0;

  function selectionner(active) {
    if (active === Boolean(selection)) return;
    selection = active ? new Set() : null;
    $("#selection").hidden = !active;
    $("#selectionner").setAttribute("aria-pressed", active);
    $("#collection-cartes").classList.toggle("choix-cartes", active);
    $("#selection form").reset();
    retour("#selection-retour", "", false);
    for (const element of tous("#collection-cartes .fiche-carte[data-page]")) marquerChoix(element);
    if (active) suivreSelection();
  }

  function marquerChoix(element) {
    if (selection) element.setAttribute("aria-pressed", selection.has(Number(element.dataset.page)));
    else element.removeAttribute("aria-pressed");
  }

  // Dans la collection, un clic ouvre la carte ou la choisit.
  function toucher(pageId) {
    if (!selection) return ouvrirArticle(pageId, { vue: "collection" });
    if (!selection.delete(pageId)) selection.add(pageId);
    suivreSelection();
  }

  async function suivreSelection(demande = {}) {
    for (const element of tous("#collection-cartes .fiche-carte[data-page]")) marquerChoix(element);
    const n = selection.size;
    $("#selection-nombre").textContent = n ? t(n > 1 ? "{n} cartes sélectionnées" : "1 carte sélectionnée", { n: nombreLu(n) }) : t("Cliquer sur les cartes à sélectionner");
    $("#selection-rien").hidden = !n;
    $("#selection form button").disabled = !n;
    const numero = ++demandeSelection;
    const r = await demander("etiqueter_selection", { articles: [...selection], ...demande });
    if (numero !== demandeSelection || !selection) return r;
    if (r.erreur) return retour("#selection-retour", r.erreur, true), r;
    const choix = $("#selection-retirer");
    choix.disabled = !r.portees.length;
    choix.replaceChildren(creer("option", { value: "", textContent: t("Retirer une étiquette…") }),
      ...r.portees.map((e) => creer("option", { value: e.id, textContent: `${e.nom} (${nombreLu(e.nombre)})` })));
    $("#selection-connues").replaceChildren(...r.toutes.map((e) => creer("option", { value: e.nom })));
    return r;
  }

  function brancherSelection() {
    $("#selectionner").addEventListener("click", () => selectionner(!selection));
    $("#selection-terminer").addEventListener("click", () => { selectionner(false); $("#selectionner").focus(); });
    $("#selection-rien").addEventListener("click", () => { selection.clear(); retour("#selection-retour", "", false); suivreSelection(); });
    $("#selection-tout").addEventListener("click", async () => {
      const r = await demander("galerie", { ...criteresCollection(), identifiants: true });
      if (r.erreur) return retour("#selection-retour", r.erreur, true);
      if (!selection) return;
      for (const i of r.identifiants) selection.add(i);
      suivreSelection();
    });
    $("#selection form").addEventListener("submit", async (evenement) => {
      evenement.preventDefault();
      const champ = evenement.target.elements.nom;
      const nom = champ.value.trim(), n = selection.size;
      if (!nom || !n) return;
      const r = await suivreSelection({ nom });
      if (r.erreur) return;
      champ.value = "";
      retour("#selection-retour", t("« {nom} » ajoutée à {cartes}.", { nom, cartes: pluriel(n, "carte") }), false);
      afficherCollection();
    });
    $("#selection-retirer").addEventListener("change", async (evenement) => {
      const { value: id, selectedOptions: [option] } = evenement.target;
      if (!id) return;
      const texte = option.textContent.replace(/ \([^(]*\)$/, "");
      const r = await suivreSelection({ retirer: Number(id) });
      if (r.erreur) return;
      retour("#selection-retour", t("« {nom} » retirée de la sélection.", { nom: texte }), false);
      afficherCollection();
    });
    document.addEventListener("keydown", (evenement) => {
      if (evenement.key === "Escape" && selection) selectionner(false);
    });
  }

  async function afficherCollection() {
    if (!etatCourant?.base.prete) return;
    remplirFiltres();
    const champs = $("#filtres").elements;
    const numero = ++demandeGalerie;
    const c = await demander("galerie", criteresCollection());
    if (numero !== demandeGalerie) return; // une recherche plus récente est partie
    if (c.erreur) return void ($("#collection-resultats").textContent = c.erreur);
    pageCollection = c.page;
    const filtree = champs.etiquette.value;
    afficherFiltreEtiquettes(c.etiquettes);
    if (filtree && !champs.etiquette.value) return afficherCollection(); // l'étiquette choisie n'existe plus
    galerie($("#collection-cartes"), c.cartes, { vue: "collection" }, { marquer: (element) => {
      marquerChoix(element);
      element.onclick = () => toucher(Number(element.dataset.page));
    }, ouvrir: () => {} });
    $("#selectionner").hidden = !c.possedees || champs.possession.value === "manquantes";
    $("#selection-tout").textContent = t("Tout sélectionner") + (c.total > c.cartes.length ? t(", toutes pages") : "");
    pagination($("#collection-pages"), c);
    $("#collection-resultats").textContent = (c.total ? pluriel(c.total, "carte") : "")
      + (c.recherche_obtenues ? (c.total ? ". " : "") + t("La recherche ne porte que sur les cartes obtenues.") : "");
    $("#collection-vide").hidden = c.total > 0;
    const manquantes = champs.possession.value === "manquantes";
    $("#collection-vide").textContent = !c.possedees && champs.possession.value === "obtenues"
      ? t("Aucune carte pour l'instant. Elles arrivent en ouvrant des boosters.")
      : manquantes && c.complet && !champs.texte.value && !champs.niveau.value ? t("Il ne manque aucune carte ici.") : t("Aucune carte ne correspond à ces critères.");
    $("#raretes-nouvelles").hidden = !c.raretes_nouvelles;
    $("#raretes-texte").textContent = t("Le classement a changé depuis le tirage de {cartes}.", { cartes: pluriel(c.raretes_nouvelles, "carte") });
    const d = c.domaine;
    $("#domaine-tete").hidden = !d;
    if (!d) return;
    $("#domaine-nom").textContent = d.libelle;
    $("#domaine-obtenues").textContent = nombreLu(d.obtenues);
    $("#domaine-sur").textContent = t("sur {cartes}, soit {part}.", { cartes: pluriel(d.disponibles, "carte"), part: partTexte(d) }) + " "
      + (d.disponibles - d.obtenues ? t("Il en manque {n}", { n: nombreLu(d.disponibles - d.obtenues) }) : t("Collection terminée")) + (c.complet ? "." : t(" (total provisoire)."));
    const barre = $("#domaine-tete .barre");
    barre.setAttribute("aria-valuenow", Math.round(part(d)));
    barre.firstElementChild.style.width = part(d) + "%";
    $("#domaine-raretes").replaceChildren(...d.niveaux.map((n, i) => {
      const r = etatCourant.chances[i];
      return creer("div", { className: "r-" + r.code }, marqueRarete(r), creer("span", { textContent: surTotal(n) }), jauge(n));
    }));
  }

  async function afficherDomaines() {
    const d = await demander("domaines");
    if (d.erreur) return;
    $("#domaines-intro").textContent = t("Une carte peut appartenir à plusieurs domaines. Elle compte dans chacun, mais n'est possédée qu'une fois.")
      + (d.complet ? "" : " " + t("Les totaux augmenteront tant que le classement du catalogue est provisoire."));
    $("#domaines-principaux").replaceChildren(...d.principaux.map(entreeDomaine));
    $("#domaines-autres-titre").hidden = !d.autres.length;
    $("#domaines-autres").replaceChildren(...d.autres.map(entreeDomaine));
  }

  function medaillon(r) {
    const element = creer("li", { className: r.obtenue_le ? "gagnee" : "" });
    const sceau = creer("span", { className: "sceau", textContent: r.marque });
    sceau.setAttribute("aria-hidden", "true");
    const suite = r.obtenue_le ? t("Obtenue le {date}", { date: date(r.obtenue_le) })
      : surTotal({ obtenues: r.obtenues, disponibles: r.requises }) + (r.attend ? t(". Attend le classement complet") : "");
    element.append(sceau, creer("div", {}, creer("strong", { textContent: r.titre }), creer("p", { textContent: r.description }),
      r.obtenue_le ? "" : jauge({ obtenues: r.obtenues, disponibles: r.requises }), creer("small", { textContent: suite })));
    return element;
  }

  async function afficherRecompenses() {
    const { recompenses, erreur } = await demander("recompenses");
    if (erreur) return;
    const gagnees = recompenses.filter((r) => r.obtenue_le);
    $("#recompenses-intro").textContent = t("{recompenses} sur {total}. Une récompense obtenue ne se perd pas.", { recompenses: pluriel(gagnees.length, "récompense"), total: nombreLu(recompenses.length) });
    const groupes = [[t("Obtenues"), gagnees], ...[["collection", t("Collection")], ["rarete", t("Raretés")], ["ensemble", t("Ensembles")], ["domaine", t("Domaines")]]
      .map(([code, nom]) => [nom, recompenses.filter((r) => !r.obtenue_le && r.groupe === code)
        .sort((a, b) => b.obtenues / b.requises - a.obtenues / a.requises)])];
    $("#recompenses-liste").replaceChildren(...groupes.filter(([, liste]) => liste.length).map(([nom, liste]) =>
      creer("section", {}, creer("h2", { textContent: nom }), creer("ul", { className: "medailles" }, ...liste.map(medaillon)))));
  }

  // Statistiques
  // ------------------------------------------------------------------

  function histogramme(conteneur, points, mot, etiquette) {
    conteneur.hidden = !points.some((p) => p.nombre);
    const maximum = Math.max(1, ...points.map((p) => p.nombre));
    conteneur.replaceChildren(...points.map((p, i) => {
      const jour = new Date(p.jour + "T12:00:00");
      const colonne = creer("div", { title: t("{nom} : {valeur}", { nom: etiquette(jour), valeur: pluriel(p.nombre, mot) }) }, creer("i"));
      colonne.firstChild.style.height = (100 * p.nombre) / maximum + "%";
      const pas = Math.ceil(points.length / 6);
      if (i % pas === 0) colonne.append(creer("span", { textContent: jour.toLocaleDateString(region(), { day: "numeric", month: "short" }) }));
      return colonne;
    }));
    conteneur.setAttribute("role", "img");
    conteneur.setAttribute("aria-label", points.filter((p) => p.nombre).map((p) => `${p.jour} : ${p.nombre}`).join(", ") || t("Aucune donnée"));
  }

  function tableau(conteneur, entetes, lignes) {
    conteneur.replaceChildren(creer("table", {},
      creer("thead", {}, creer("tr", {}, ...entetes.map((m) => creer("th", { textContent: m })))),
      creer("tbody", {}, ...lignes.map((l) => creer("tr", {}, ...l.map((c) => creer("td", {}, c)))))));
  }

  async function afficherStatistiques() {
    if (!etatCourant?.base.prete) return;
    const s = await demander("statistiques");
    if (s.erreur) return;
    const possede = s.total;
    $("#stats-releve").replaceChildren(...[
      [t("Révisions"), nombreLu(s.progression.total)], [t("Boosters ouverts"), nombreLu(s.boosters.ouverts)],
      [t("Cartes possédées"), nombreLu(possede.obtenues)], [t("Complétion"), possede.disponibles ? partTexte(possede) : pourcent(0)],
      [t("Récompenses"), nombreLu(s.recompenses)],
    ].map(([nom, valeur]) => creer("div", {}, creer("dt", { textContent: nom }), creer("dd", { textContent: valeur }))));
    const somme = (liste) => liste.reduce((n, p) => n + p.nombre, 0);
    $("#stats-reponses-note").textContent = t("{reponses} en 30 jours, soit {n} par jour en moyenne.", { reponses: pluriel(somme(s.reponses), "réponse"), n: nombreLu(Math.round(somme(s.reponses) / 30)) });
    histogramme($("#stats-reponses"), s.reponses, "réponse", (j) => j.toLocaleDateString(region(), { weekday: "long", day: "numeric", month: "long" }));
    $("#stats-semaines-note").textContent = t("{cartes} en 12 semaines.", { cartes: pluriel(somme(s.semaines), "carte") });
    histogramme($("#stats-semaines"), s.semaines, "carte", (j) => t("Semaine du {date}", { date: j.toLocaleDateString(region(), { day: "numeric", month: "long" }) }));
    const tirees = s.tirages.reduce((a, b) => a + b, 0);
    $("#stats-raretes-note").textContent = tirees
      ? t(tirees > 1 ? "Le hasard s'écarte normalement des chances annoncées, surtout au début : {n} cartes tirées jusqu'ici." : "Le hasard s'écarte normalement des chances annoncées, surtout au début : 1 carte tirée jusqu'ici.", { n: nombreLu(tirees) })
      : t("Aucune carte tirée pour l'instant.");
    tableau($("#stats-raretes"), ["Rareté", "Obtenues", "Complétion", "Part des tirages", "Chances"].map((m) => t(m)), s.chances.map((c, i) => {
      const n = possede.niveaux[i];
      const marque = marqueRarete(c);
      marque.classList.add("r-" + c.code);
      return [marque, surTotal(n), n.disponibles ? partTexte(n) : "",
        tirees ? pourcent(Math.round((1000 * s.tirages[i]) / tirees) / 10) : "", pourcent(c.pourcent)];
    }));
    tableau($("#stats-domaines"), ["Domaine", "Obtenues", "", "Complétion"].map((m) => t(m)), s.domaines.filter((d) => d.disponibles).map((d) => {
      const nom = creer("button", { className: "lien", textContent: d.libelle });
      nom.addEventListener("click", () => ouvrirDomaine(d.id));
      return [nom, surTotal(d), jauge(d), partTexte(d)];
    }));
    $("#stats-extremes-bloc").hidden = !s.extremes.length;
    $("#stats-extremes").replaceChildren(...s.extremes.map((e, i) => {
      const nom = creer("button", { className: "lien", textContent: e.titre });
      nom.addEventListener("click", () => ouvrirArticle(e.page_id, { vue: "statistiques" }));
      return creer("p", {}, t(i ? "Carte la moins consultée : " : "Carte la plus consultée : "), nom, t(", {vues} par mois.", { vues: pluriel(e.vues, "vue") }));
    }));
  }

  // État général
  // ------------------------------------------------------------------

  function afficherErreur(message, restaurable) {
    $("#alerte").hidden = false;
    $("#alerte-message").textContent = message;
    $("#restaurer").hidden = !restaurable;
  }

  function afficher(etat) {
    if (etat.erreur) return afficherErreur(etat.erreur, false);
    etatCourant = etat;
    const prete = etat.base.prete;
    $("#alerte").hidden = prete;
    if (!prete) afficherErreur(etat.base.message, etat.base.restaurable);

    ecrire("version", etat.version);
    ecrire("profil", etat.profil);
    ecrire("dossier", etat.dossier);
    ecrire("base", prete ? t("Prête (schéma {n})", { n: etat.base.schema }) : t("Indisponible"));
    ecrire("creee_le", prete ? date(etat.base.creee_le) : t("Inconnue"));
    ecrire("sauvegarde", prete ? date(etat.base.sauvegarde) : t("Inconnue"));
    ecrire("cartes", prete ? etat.cartes : t("Inconnu"));
    ecrire("cartes_par_booster", etat.cartes_par_booster ?? 5);
    ecrire("seuil", prete ? etat.parametres.reponses_par_booster : 100);

    for (const champ of $("#formulaire").elements) champ.disabled = !prete;
    for (const bloc of tous("[data-booster]")) bloc.hidden = !prete;
    $("#bouton-developpeur").hidden = !(prete && etat.parametres.mode_developpeur);
    if (!prete) return;

    document.body.classList.toggle("anime", etat.parametres.animations);
    if (!formulaireModifie) remplirFormulaire(etat.parametres);
    afficherBoosters(etat);
    afficherChances(etat.chances);
    afficherQuarantaine(etat.quarantaine);
    if (vueCourante === "developpeur" && !etat.parametres.mode_developpeur) montrer("parametres");
  }

  const pourcent = (n) => n.toLocaleString(region(), { maximumFractionDigits: 2 }) + (langue === "en" ? "%" : " %");

  function afficherChances(chances) {
    $("#chances").replaceChildren(...chances.map((c) => creer("li", { className: "r-" + c.code }, marqueRarete(c), creer("span", { textContent: pourcent(c.pourcent) }))));
  }

  function phrase(p, b) {
    if (b.disponibles) return t("{boosters} à ouvrir. Encore {reponses} pour le suivant.", { boosters: pluriel(b.disponibles, "booster"), reponses: pluriel(p.restantes, "réponse") });
    return t("Encore {reponses} avant le prochain booster.", { reponses: pluriel(p.restantes, "réponse") });
  }

  function afficherBoosters({ progression: p, boosters: b }) {
    const valeurs = { ...p, ...b, phrase: phrase(p, b) };
    for (const bloc of tous("[data-booster]")) {
      for (const element of tous("[data-p]", bloc)) {
        const valeur = valeurs[element.dataset.p];
        element.textContent = typeof valeur === "number" ? valeur.toLocaleString(region()) : valeur;
      }
      const barre = bloc.querySelector(".barre");
      if (barre) {
        barre.setAttribute("aria-valuemax", p.seuil);
        barre.setAttribute("aria-valuenow", p.avancement);
        barre.firstElementChild.style.width = Math.min(100, (100 * p.avancement) / p.seuil) + "%";
      }
      if (bloc.classList.contains("comptoir")) bloc.replaceChildren(...("court" in bloc.dataset && !b.disponibles && b.a_reprendre === null ? [] : comptoir(b)));
      if (bloc.classList.contains("historique")) bloc.replaceChildren(historique(b));
    }
  }

  function comptoir(b) {
    if (b.a_reprendre !== null) {
      const bouton = creer("button", { className: "bouton", textContent: t("Reprendre le booster nº {n}", { n: b.a_reprendre }) });
      bouton.addEventListener("click", () => consulter(b.a_reprendre));
      return [bouton];
    }
    if (!b.disponibles) return [creer("p", { className: "vide", textContent: t("Aucun booster à ouvrir pour l'instant.") })];
    if (b.empechement) {
      const vers = creer("button", { className: "lien", textContent: t("Voir le catalogue") });
      vers.addEventListener("click", () => montrer("catalogue"));
      return [creer("p", { className: "vide", textContent: `${t("{boosters} en réserve.", { boosters: pluriel(b.disponibles, "booster") })} ${b.empechement}` }), vers];
    }
    const bouton = creer("button", { className: "bouton", textContent: t("Ouvrir un booster") });
    bouton.addEventListener("click", () => presenter());
    return [bouton];
  }

  function historique(b) {
    if (!b.historique.length) return creer("p", { className: "vide", textContent: t("Aucun booster débloqué.") });
    const corps = creer("tbody");
    for (const ligne of b.historique) {
      const derniere = creer("td");
      if (ligne.ouverte_le) {
        const bouton = creer("button", { className: "lien", textContent: t(ligne.terminee_le ? "Revoir" : "Reprendre") });
        bouton.setAttribute("aria-label", t("{action} le booster nº {n}", { action: bouton.textContent, n: ligne.numero }));
        bouton.addEventListener("click", () => consulter(ligne.numero));
        derniere.append(bouton);
      } else derniere.textContent = t("À ouvrir");
      corps.append(creer("tr", {},
        creer("td", { textContent: t("Nº {n}", { n: ligne.numero }) }),
        creer("td", { textContent: date(ligne.debloque_le) }),
        creer("td", { textContent: ligne.ouverte_le ? date(ligne.ouverte_le) : "" }),
        derniere));
    }
    const entete = creer("tr", {}, ...["Booster", "Débloqué", "Ouvert", "Cartes"].map((m) => creer("th", { textContent: t(m) })));
    const bloc = creer("div", {}, creer("table", {}, creer("thead", {}, entete), corps));
    if (b.debloques > b.historique.length) {
      bloc.append(creer("p", { className: "note", textContent: t("Les {n} plus récents sont affichés, sur {total}.", { n: b.historique.length, total: b.debloques }) }));
    }
    return bloc;
  }

  function afficherQuarantaine(lots) {
    $("#quarantaine").hidden = !lots.length;
    $("#lots").replaceChildren(...lots.map((lot) => {
      const jour = (ms) => new Date(ms).toLocaleDateString(region(), { day: "numeric", month: "long", year: "numeric" });
      const quand = jour(lot.debut) === jour(lot.fin) ? t("le {date}", { date: jour(lot.debut) }) : t("du {debut} au {fin}", { debut: jour(lot.debut), fin: jour(lot.fin) });
      const raison = lot.origine === "synchro"
        ? t("Reçues par synchronisation, elles se chevauchent dans le temps : elles viennent peut-être d'une autre personne.")
        : t("Elles viennent peut-être d'un paquet importé, ou d'une période où MediWiki était désactivé.");
      const choix = (texte, accepter, classe) => {
        const bouton = creer("button", { className: classe, textContent: texte });
        bouton.addEventListener("click", async () => {
          for (const autre of tous("button", bouton.parentElement)) autre.disabled = true;
          afficher(await demander("trancher", { lot: lot.lot, accepter }));
        });
        return bouton;
      };
      return creer("div", {},
        creer("p", { textContent: t("{revisions}, {quand}, en attente.", { revisions: pluriel(lot.nombre, "révision"), quand }) }),
        creer("p", { textContent: `${raison} ${t("Le choix est définitif.")}` }),
        creer("div", { className: "actions" }, choix(t("Ce sont les miennes, les compter"), true, "bouton second"), choix(t("Ne pas les compter"), false, "lien")));
    }));
  }

  // Navigation
  // ------------------------------------------------------------------

  function montrer(vue) {
    if (!VUES.includes(vue)) return;
    vueCourante = vue;
    if (vue !== "ouverture") ouverture = null;
    if (vue !== "collection") selectionner(false);
    for (const nom of VUES) $("#vue-" + nom).hidden = nom !== vue;
    const onglets = tous('[role="tab"]');
    const section = vue === "article" ? { ouverture: "boosters" }[origineArticle.vue] ?? origineArticle.vue : vue;
    const unOngletActif = onglets.some((o) => o.dataset.vue === section);
    onglets.forEach((onglet, i) => {
      const actif = onglet.dataset.vue === section;
      onglet.setAttribute("aria-selected", actif);
      onglet.tabIndex = actif || (!unOngletActif && i === 0) ? 0 : -1;
    });
    for (const bouton of tous(".outils button")) {
      if (bouton.dataset.vue === vue) bouton.setAttribute("aria-current", "page");
      else bouton.removeAttribute("aria-current");
    }
    // Une planche par onglet ; aucune derrière une carte ou un booster ouvert.
    document.body.dataset.vue = vue;
    window.scrollTo(0, 0);
    if (vue === "catalogue") suivreCatalogue();
    if (vue === "accueil") afficherAccueil();
    if (vue === "developpeur") afficherDeveloppement();
    if (vue === "statistiques") afficherStatistiques();
    return vue === "collection" ? montrerPartie(partie) : undefined;
  }

  // Catalogue
  // ------------------------------------------------------------------

  let minuterie = null;
  let articleOuvert = null;
  let origineArticle = { vue: "catalogue" };
  let criteres = { texte: "", specialite: null, niveau: null, format: "cartes", page: 0 };
  let demandeEnCours = 0;
  let dernierNombre = null;

  // Tant que la vue est affichée et que l'exploration avance, on relit les chiffres.
  async function suivreCatalogue() {
    clearTimeout(minuterie);
    if (vueCourante !== "catalogue" || !etatCourant?.base.prete) return;
    const reponse = await demander("catalogue");
    afficherCatalogue(reponse);
    if (reponse.exploration?.active || reponse.traduction?.active) {
      clearTimeout(minuterie);
      minuterie = setTimeout(suivreCatalogue, 2500);
    }
  }

  function definitions(paires) {
    return paires.flatMap(([terme, valeur]) => [
      creer("dt", { textContent: terme }),
      creer("dd", { textContent: typeof valeur === "number" ? valeur.toLocaleString(region()) : valeur })]);
  }

  function afficherCatalogue(c) {
    if (c.erreur) {
      $("#exploration-etat").textContent = c.erreur;
      $("#exploration-etat").classList.add("erreur");
      return;
    }
    const { articles: a, exploration: e } = c;
    const etat = $("#exploration-etat");
    etat.classList.toggle("erreur", Boolean(e.probleme));
    const bouton = $("#explorer");
    bouton.hidden = !c.travail;
    bouton.disabled = !c.reseau;
    bouton.classList.toggle("second", e.active);
    bouton.textContent = t(e.active ? "Mettre en pause" : c.commencee ? "Reprendre" : "Commencer l'exploration");
    bouton.dataset.marche = String(!e.active);
    $("#reverifier").hidden = c.travail || !c.reseau;
    if (e.probleme) etat.textContent = e.probleme;
    else if (e.active && e.attente > 1) etat.textContent = t("Wikipédia demande une pause de {secondes}.", { secondes: pluriel(e.attente, "seconde") });
    else if (e.active) etat.textContent = e.activite ? e.activite + "…" : t("Démarrage…");
    else if (a.terminee_le) etat.textContent = t("Exploration terminée le {date}.", { date: date(a.terminee_le) }) + (c.travail ? " " + t("Mesures en pause.") : "");
    else etat.textContent = t(c.commencee ? "Exploration en pause." : "Le catalogue est vide.");

    let note = "";
    if (c.reconstruit && a.terminee_le) note = t("Le catalogue précédent était endommagé et a été mis de côté. Celui fourni avec MediWiki l'a remplacé. La collection n'est pas touchée.");
    else if (c.reconstruit && !a.valides) note = t("Le catalogue précédent était endommagé et a été mis de côté. La collection n'est pas touchée : relancer l'exploration suffit.");
    else if (!c.reseau) note = t("L'accès à Wikipédia est désactivé dans les réglages.");
    else if (a.terminee_le) note = t("Ce catalogue couvre les catégories explorées ce jour-là. Des articles mal classés sur Wikipédia peuvent manquer.");
    else if (c.commencee) note = t("Catalogue incomplet. Le nombre total d'articles médicaux est inconnu tant que l'exploration n'est pas terminée.");
    else note = t("MediWiki parcourt les catégories médicales de Wikipédia, en arrière-plan. Cela prend plusieurs heures, en une ou plusieurs fois : l'exploration reprend où elle s'était arrêtée.");
    const v = c.consultations, k = v.classement;
    if (a.terminee_le && !k) note += " " + t("Raretés : {n} articles mesurés sur {total}.", { n: nombreLu(v.mesures), total: nombreLu(a.valides) });
    else if (c.commencee && !k) note += " " + t("Raretés : {n} articles mesurés, il en faut {total} pour un premier classement.", { n: nombreLu(v.classables), total: nombreLu(v.necessaires) });
    else if (k && !k.complet) note += " " + t("Raretés provisoires, calculées sur {n} articles.", { n: nombreLu(k.population) });
    if (c.traduction?.probleme) note += ` ${t("Titres anglais : {probleme}", { probleme: c.traduction.probleme })}`;
    $("#exploration-note").textContent = note;

    const connues = a.categories_explorees + a.categories_restantes;
    $("#chiffres").replaceChildren(...definitions([
      [t("Articles"), a.valides], [t("En cours de vérification"), a.a_traiter],
      [t("Catégories explorées"), connues ? t("{n} sur {total} connues", { n: nombreLu(a.categories_explorees), total: nombreLu(connues) }) : "0"],
      [t("Catégories écartées"), a.categories_ecartees], [t("Images libres"), a.images],
      [t("Consultations mesurées"), surTotal({ obtenues: v.mesures, disponibles: a.valides })],
      [t("Trop récents ou sans données"), v.trop_recents + v.sans_donnees],
      [t("Classement"), k ? t(k.complet ? "Nº {n}, complet, {articles}" : "Nº {n}, provisoire, {articles}", { n: k.version, articles: pluriel(k.population, "article") }) : t("Pas encore")],
      ...(c.traduction ? [[t("Titres anglais demandés"), surTotal({ obtenues: c.traduction.faits, disponibles: c.traduction.total })]] : [])]));
    $("#seuils").hidden = !k;
    if (k) {
      $("#seuils dl").replaceChildren(...definitions(c.niveaux.map((n, i) => {
        const s = k.seuils[i];
        return [n.libelle, s.nombre ? t("{articles}, dès {n} vues par mois", { articles: pluriel(s.nombre, "article"), n: nombreLu(Math.round(s.minimum)) }) : t("Aucun article")];
      })));
    }

    $("#recherche").hidden = !a.valides;
    const choix = $("#recherche").elements.specialite;
    if (document.activeElement !== choix) {
      const option = (valeur, texte) => creer("option", { value: valeur, textContent: texte });
      choix.replaceChildren(option("", t("Toutes")),
        ...c.specialites.map((s) => option(s.id, `${s.libelle} (${s.nombre.toLocaleString(region())})`)));
      choix.value = criteres.specialite ?? "";
      if (choix.selectedIndex < 0) choix.value = "";
    }
    const rarete = $("#recherche").elements.niveau;
    if (!rarete.options.length) {
      rarete.replaceChildren(creer("option", { value: "", textContent: t("Toutes") }),
        ...c.niveaux.map((n) => creer("option", { value: n.niveau, textContent: n.libelle })));
    }
    // Ne pas remplacer les cartes sous les yeux pendant l'exploration : seulement la
    // première fois, ou quand le classement change.
    const repere = `${Math.min(a.valides, 24)}/${k?.version}`;
    if (a.valides && repere !== dernierNombre) {
      dernierNombre = repere;
      chercher();
    }
  }

  async function chercher() {
    const numero = ++demandeEnCours;
    const r = await demander("chercher", criteres);
    if (numero !== demandeEnCours) return; // une recherche plus récente est partie
    if (r.erreur) return void ($("#resultats").textContent = r.erreur);
    $("#resultats").textContent = r.total ? pluriel(r.total, "article") : t("Aucun article ne correspond.");
    galerie($("#articles-cartes"), r.cartes ?? [], { vue: "catalogue" });
    $("#articles").replaceChildren(...(r.articles ?? []).map((article) => {
      const bouton = creer("button", { className: "entree" },
        creer("span", { className: "nom", textContent: article.titre }),
        creer("span", { className: "note", textContent: [article.rarete, article.description].filter(Boolean).join(". ") }));
      bouton.addEventListener("click", () => ouvrirArticle(article.page_id, { vue: "catalogue" }));
      return creer("li", {}, bouton);
    }));
    pagination($("#pages"), r);
  }

  const RETOURS = { accueil: "Retour à l'accueil", statistiques: "Retour aux statistiques", catalogue: "Retour au catalogue", collection: "Retour à la collection", ouverture: "Retour au booster" };

  async function ouvrirArticle(pageId, origine) {
    articleOuvert = pageId;
    const f = await demander("fiche", { page_id: pageId, completer: true });
    if (articleOuvert !== pageId) return;
    origineArticle = { ...origine, defilement: window.scrollY };
    montrer("article");
    $("#quitter-article").textContent = t(RETOURS[origine.vue]);
    afficherArticle(f);
    $("#article-carte").focus();
  }

  function quitterArticle() {
    articleOuvert = null;
    const { vue, numero, defilement } = origineArticle;
    if (vue === "ouverture") consulter(numero);
    else Promise.resolve(montrer(vue)).then(() => window.scrollTo(0, defilement));
  }

  async function ficheCompletee(pageId, erreur) {
    const affichees = tous(`.fiche-carte[data-page="${pageId}"]`);
    const ouvert = articleOuvert === pageId && vueCourante === "article";
    if (!affichees.length && !ouvert) return;
    const f = await demander("fiche", { page_id: pageId });
    if (f.erreur) return;
    if (ouvert && articleOuvert === pageId) afficherArticle(f, erreur);
    for (const element of affichees) if (element.isConnected) element.refaire(f.carte, erreur);
  }

  function afficherArticle(f, erreur) {
    if (f.erreur) {
      $("#article-etat").textContent = f.erreur;
      for (const id of ["#article-carte", "#article-texte", "#article-source", "#article-fiche"]) $(id).replaceChildren();
      return;
    }
    const c = f.carte;
    $("#article-carte").replaceChildren(carte(c, "grand", { erreur }));
    $("#article-texte").replaceChildren(...(f.extrait ?? "").split("\n").filter((p) => p.trim())
      .map((p) => creer("p", { textContent: p })));
    let etat = "";
    if (f.chargement) etat = t("Chargement depuis Wikipédia…");
    else if (erreur) etat = erreur;
    else if (!f.extrait) etat = f.extrait === "" ? t("Cet article n'a pas d'introduction.") : f.reseau ? "" : t("Introduction non téléchargée : l'accès à Wikipédia est désactivé.");
    else if (f.secours) etat = t("Pas d'article en anglais : l'introduction reste en français.");
    $("#article-etat").textContent = etat;
    const source = $("#article-source");
    source.replaceChildren();
    if (f.extrait && c.url) {
      source.append(t("Introduction de l'article "), lien(c.titre, c.url), t(", par les "),
        lien(t("contributeurs de Wikipédia"), c.url + "?action=history"), t(", sous licence "),
        lien("CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0/deed." + langue), ".");
    }

    afficherEtiquettes(c.obtenue_le ? c.etiquettes : null, f.etiquettes);
    const fiche = $("#article-fiche");
    fiche.replaceChildren();
    const lignes = f.retire && !c.obtenue_le ? [[t("État"), t(f.avis ? "Retiré du catalogue par vous" : "En cours de vérification")]] : [];
    if (f.preuves.length) lignes.push([t("Éléments retenus"), f.preuves.join(", ")]);
    if (f.categories.length) lignes.push([t("Catégories"), f.categories.join(", ")]);
    if (f.decouvert_le) lignes.push([t("Découvert le"), date(f.decouvert_le)]);
    lignes.push([t("Identifiant"), String(c.page_id)]);
    fiche.append(creer("h2", { textContent: t("Catalogue") }), creer("dl", {}, ...definitions(lignes)));
    // Une carte obtenue le reste : son statut ne se décide plus ici.
    if (c.obtenue_le) return;

    const decider = (texte, avis) => {
      const bouton = creer("button", { className: "lien", textContent: texte });
      bouton.addEventListener("click", async () => {
        const reponse = await demander("avis", { page_id: c.page_id, avis });
        dernierNombre = null;
        afficherArticle(reponse);
      });
      return bouton;
    };
    const choix = creer("div", { className: "choix" });
    choix.append(f.avis ? decider(t("Annuler ma décision"), null) : f.retire ? "" : decider(t("Hors sujet : retirer du catalogue"), "hors_sujet"));
    fiche.append(choix);
  }

  // Étiquettes de la carte ouverte. null : carte pas encore obtenue.
  function afficherEtiquettes(etiquettes, toutes) {
    const bloc = $("#article-etiquettes");
    bloc.hidden = !etiquettes;
    if (!etiquettes) return;
    bloc.querySelector(".erreur").textContent = "";
    bloc.querySelector("ul").replaceChildren(...etiquettes.map((e) => {
      const retirer = creer("button", { textContent: "×" });
      retirer.setAttribute("aria-label", t("Retirer l'étiquette {nom}", { nom: e.nom }));
      retirer.addEventListener("click", () => etiqueter({ retirer: e.id }));
      return creer("li", {}, creer("span", { textContent: e.nom }), retirer);
    }));
    const posees = new Set(etiquettes.map((e) => e.id));
    $("#etiquettes-connues").replaceChildren(...toutes.filter((e) => !posees.has(e.id)).map((e) => creer("option", { value: e.nom })));
  }

  async function etiqueter(demande) {
    const pageId = articleOuvert;
    const r = await demander("etiqueter", { page_id: pageId, ...demande });
    if (articleOuvert !== pageId) return;
    if (r.erreur) return void ($("#article-etiquettes .erreur").textContent = r.erreur);
    $("#etiquette-nom").value = "";
    afficherEtiquettes(r.carte, r.toutes);
    $("#etiquette-nom").focus();
  }

  // Filtre et gestion, dans la collection.
  function afficherFiltreEtiquettes(toutes) {
    const choix = $("#filtres").elements.etiquette;
    const valeur = choix.value;
    choix.replaceChildren(creer("option", { value: "", textContent: t("Toutes") }),
      ...toutes.map((e) => creer("option", { value: e.id, textContent: `${e.nom} (${nombreLu(e.nombre)})` })));
    choix.value = valeur;
    if (choix.selectedIndex < 0) choix.value = "";
    choix.disabled = !toutes.length;
    const gestion = $("#etiquettes-gestion");
    gestion.hidden = !toutes.length;
    if (gestion.contains(document.activeElement) && document.activeElement.tagName === "INPUT") return;
    gestion.querySelector("ul").replaceChildren(...toutes.map((e) => {
      const modifier = async (nom) => {
        const r = await demander("modifier_etiquette", { id: e.id, nom });
        gestion.querySelector(".erreur").textContent = r.erreur ?? "";
        if (!r.erreur) { document.activeElement?.blur(); afficherCollection(); }
      };
      const champ = creer("input", { type: "text", value: e.nom, maxLength: 40 });
      champ.setAttribute("aria-label", t("Nom de l'étiquette {nom}", { nom: e.nom }));
      const renommer = creer("form", { className: "groupe" }, champ, creer("button", { className: "lien", textContent: t("Renommer") }));
      renommer.addEventListener("submit", (evenement) => { evenement.preventDefault(); modifier(champ.value); });
      const supprimer = creer("button", { className: "lien", textContent: t("Supprimer") });
      supprimer.addEventListener("click", () => {
        if (supprimer.dataset.sur) return modifier(null);
        supprimer.dataset.sur = "1";
        supprimer.textContent = t("Confirmer : retirer de {cartes}", { cartes: pluriel(e.nombre, "carte") });
      });
      return creer("li", {}, renommer, supprimer);
    }));
  }

  function brancherCatalogue() {
    $("#article-etiquettes form").addEventListener("submit", (evenement) => {
      evenement.preventDefault();
      etiqueter({ nom: $("#etiquette-nom").value });
    });
    $("#explorer").addEventListener("click", async (evenement) => {
      const bouton = evenement.currentTarget;
      bouton.disabled = true;
      afficherCatalogue(await demander("explorer", { marche: bouton.dataset.marche === "true" }));
      bouton.disabled = false;
      minuterie = setTimeout(suivreCatalogue, 600);
    });
    $("#reverifier").addEventListener("click", async () => {
      afficherCatalogue(await demander("reverifier"));
      minuterie = setTimeout(suivreCatalogue, 600);
    });
    const formulaire = $("#recherche");
    let frappe = null;
    const relancer = () => {
      const { texte, specialite, niveau, format } = formulaire.elements;
      criteres = { texte: texte.value, specialite: specialite.value || null, page: 0,
        niveau: niveau.value ? Number(niveau.value) : null, format: format.value };
      chercher();
    };
    formulaire.addEventListener("input", (evenement) => {
      clearTimeout(frappe);
      frappe = setTimeout(relancer, evenement.target.name === "texte" ? 200 : 0);
    });
    formulaire.addEventListener("submit", (evenement) => { evenement.preventDefault(); relancer(); });
    const tourner = (pas) => () => { criteres = { ...criteres, page: criteres.page + pas }; chercher(); $("#recherche").scrollIntoView(); };
    $("#page-avant").addEventListener("click", tourner(-1));
    $("#page-apres").addEventListener("click", tourner(1));
    $("#quitter-article").addEventListener("click", quitterArticle);
    for (const bouton of tous("#collection-pages button")) {
      bouton.addEventListener("click", async () => { pageCollection += Number(bouton.dataset.pas); await afficherCollection(); $("#filtres").scrollIntoView(); });
    }
    for (const bouton of tous(".sousnav button")) bouton.addEventListener("click", () => montrerPartie(bouton.dataset.partie));
    for (const bouton of tous("[data-aller]")) bouton.addEventListener("click", () => aller(bouton.dataset.aller));
    const filtres = $("#filtres");
    let attente = null;
    filtres.addEventListener("input", (evenement) => {
      clearTimeout(attente);
      attente = setTimeout(() => { pageCollection = 0; afficherCollection(); }, evenement.target.name === "texte" ? 120 : 0);
    });
    filtres.addEventListener("submit", (evenement) => evenement.preventDefault());
    $("#domaine-quitter").addEventListener("click", () => { filtres.reset(); pageCollection = 0; montrerPartie("domaines"); });
    $("#actualiser-raretes").addEventListener("click", async () => { await demander("actualiser_raretes"); pageCollection = 0; afficherCollection(); });
  }

  // Ouverture d'un booster
  // ------------------------------------------------------------------

  const animations = () => document.body.classList.contains("anime") && !matchMedia("(prefers-reduced-motion: reduce)").matches;
  const attendre = (ms) => new Promise((fin) => setTimeout(fin, ms));

  // Le temps de chaque retournement, en ms : les plus rares prennent leur temps.
  const DUREES = { mythique: 2400, legendaire: 1300, epique: 1000 };

  function preparer(titre, consigne) {
    montrer("ouverture");
    ouverture = { booster: null };
    $("#titre-ouverture").textContent = titre;
    $("#consigne").textContent = consigne;
    $("#recapitulatif").hidden = true;
    $("#ouvrir-suivant").hidden = true;
    $("#tout-reveler").hidden = true;
    $("#reveler-suivante").hidden = true;
    $("#titre-ouverture").focus();
  }

  function echec(message) {
    $("#consigne").textContent = message;
  }

  // Le booster n'est ouvert en base qu'au clic sur le paquet.
  function presenter() {
    preparer(t("Booster fermé"), t("Cliquer sur le paquet pour l'ouvrir."));
    const paquet = creer("button", { className: "paquet" },
      creer("span", { className: "haut" }),
      creer("span", { className: "bas" }, creer("b", { textContent: "MediWiki" }), creer("span", { textContent: pluriel(5, "carte") })));
    paquet.setAttribute("aria-label", t("Ouvrir le booster"));
    paquet.addEventListener("click", async () => {
      paquet.disabled = true;
      const reponse = await demander("ouvrir");
      if (reponse.erreur) return echec(reponse.erreur);
      afficher(reponse.etat);
      if (animations()) {
        paquet.classList.add("dechire");
        await attendre(650);
      }
      if (ouverture) poser(reponse.booster, true);
    });
    $("#table").replaceChildren(paquet);
  }

  async function consulter(numero) {
    const reponse = await demander("booster", { numero });
    preparer(t("Booster nº {n}", { n: numero }), "");
    if (reponse.erreur) return echec(reponse.erreur);
    poser(reponse.booster, false);
  }

  function poser(booster, distribuer) {
    $("#titre-ouverture").textContent = t("Booster nº {n}", { n: booster.numero });
    $("#table").replaceChildren(...booster.cartes.map((c, i) => {
      const element = creer("button", { className: "carte" + (distribuer ? " distribuee" : "") },
        creer("span", { className: "corps" },
          creer("span", { className: "face dos" }, creer("b", { textContent: "M" })),
          creer("span", { className: "face recto" })));
      element.style.animationDelay = i * 70 + "ms";
      element.addEventListener("click", () => (element.voir ?? (() => reveler(c.position)))());
      return element;
    }));
    suivre(booster);
  }

  function retourner(booster) {
    const elements = tous("#table .carte");
    booster.cartes.forEach((c, i) => {
      const element = elements[i];
      element.setAttribute("aria-label", c.carte ? `${c.carte.titre}, ${c.carte.rarete.libelle}. ${t("Voir la carte")}` : t("Révéler la carte {n}", { n: c.position }));
      if (!c.carte || element.classList.contains("revelee")) return;
      const recto = element.querySelector(".recto");
      recto.replaceChildren(carte(c.carte, "mini"));
      element.voir = () => ouvrirArticle(c.carte.page_id, { vue: "ouverture", numero: booster.numero });
      completer([c.carte]);
      element.classList.add("revelee", "n-" + (c.carte.rarete.code));
    });
  }

  function suivre(booster) {
    ouverture.booster = booster;
    retourner(booster);
    const restantes = booster.cartes.filter((c) => !c.carte).length;
    $("#tout-reveler").hidden = $("#reveler-suivante").hidden = restantes === 0;
    $("#reveler-suivante").textContent = t(restantes === 5 ? "Révéler la première" : restantes === 1 ? "Révéler la dernière" : "Révéler la suivante");
    $("#consigne").textContent = restantes ? t("{cartes} à découvrir.", { cartes: pluriel(restantes, "carte") }) : t("Booster terminé. Cliquer sur une carte pour la voir en grand.");
    if (!restantes) recapituler(booster);
  }

  function annoncer(recompenses) {
    if (!recompenses.length) return;
    const nom = t(recompenses.length > 1 ? "Nouvelles récompenses" : "Nouvelle récompense");
    const bloc = $("#recapitulatif .gains") ?? creer("div", { className: "gains" });
    if (!bloc.isConnected) $("#recapitulatif").append(bloc);
    bloc.replaceChildren(creer("h2", { textContent: nom }), creer("ul", { className: "medailles" },
      ...recompenses.map((r) => medaillon({ ...r, requises: r.requises, marque: r.titre.match(/\d+ ?%?/)?.[0].trim() ?? r.titre[0] }))));
  }

  function recapituler(booster) {
    const stock = etatCourant.boosters;
    $("#recapitulatif").replaceChildren(
      creer("h2", { textContent: t("Récapitulatif") }),
      creer("ol", {}, ...booster.cartes.map((c) => {
        const { titre, rarete } = c.carte;
        return creer("li", { className: "r-" + rarete.code }, creer("span", { textContent: titre }), marqueRarete(rarete));
      })),
      creer("p", { className: "note", textContent: t("Ces cartes ont rejoint la collection.") }));
    $("#recapitulatif").hidden = false;
    $("#ouvrir-suivant").hidden = !stock.disponibles || Boolean(stock.empechement);
  }

  let revelation = false;

  // Une carte après l'autre, même pour « Tout révéler » : chacune a son moment.
  async function reveler(position) {
    if (!ouverture?.booster || revelation) return;
    const { booster } = ouverture;
    const suivante = () => ouverture?.booster?.cartes.find((c) => !c.carte)?.position;
    revelation = true;
    const boutons = [$("#reveler-suivante"), $("#tout-reveler")];
    for (const b of boutons) b.disabled = true;
    try {
      const positions = position ? [position] : null;
      for (let p = positions ? position : suivante(); p; p = positions ? null : suivante()) {
        const reponse = await demander("reveler", { numero: booster.numero, position: p });
        if (reponse.erreur) return echec(reponse.erreur);
        afficher(reponse.etat);
        ouvertureGains.push(...reponse.recompenses);
        if (ouverture?.booster?.numero !== booster.numero) return;
        ouverture.booster = reponse.booster;
        const element = tous("#table .carte")[p - 1];
        const c = reponse.booster.cartes[p - 1];
        const code = c.carte.rarete.code;
        const fini = reponse.booster.cartes.every((x) => x.carte);
        if (animations()) {
          $("#table").classList.toggle("retenue", code === "mythique");
          retourner(reponse.booster);
          element.classList.add("vient");
          await attendre(DUREES[code] ?? 620);
          element.classList.remove("vient");
          $("#table").classList.remove("retenue");
        }
        if (ouverture?.booster?.numero !== booster.numero) return;
        suivre(reponse.booster);
        if (fini) annoncer(ouvertureGains.splice(0));
      }
    } finally {
      revelation = false;
      for (const b of boutons) b.disabled = false;
    }
  }

  // Réglages
  // ------------------------------------------------------------------

  function remplirFormulaire(parametres) {
    for (const [cle, valeur] of Object.entries(parametres)) {
      const champ = $("#formulaire").elements[cle];
      if (!champ) continue; // réglage sans champ dans cette version
      if (champ.type === "checkbox") champ.checked = valeur;
      else champ.value = valeur;
    }
  }

  const nombre = (champ) => (champ.value === "" ? null : Number(champ.value));

  function lireFormulaire() {
    const valeurs = {};
    for (const champ of $("#formulaire").elements) {
      if (!champ.name) continue;
      if (champ.type === "checkbox") valeurs[champ.name] = champ.checked;
      else valeurs[champ.name] = champ.type === "number" ? nombre(champ) : champ.value;
    }
    return valeurs;
  }

  function retour(selecteur, message, erreur) {
    $(selecteur).textContent = message;
    $(selecteur).classList.toggle("erreur", erreur);
  }

  async function afficherDeveloppement() {
    const r = await demander("diagnostic", { afficher: true });
    $("#developpeur-texte").textContent = r.texte ?? r.erreur;
  }

  function brancher() {
    brancherCatalogue();
    brancherSelection();
    for (const bouton of tous("button[data-vue]")) {
      bouton.addEventListener("click", () => montrer(bouton.dataset.vue));
    }
    $(".onglets").addEventListener("keydown", (evenement) => {
      const pas = { ArrowRight: 1, ArrowLeft: -1 }[evenement.key];
      if (!pas) return;
      const onglets = tous('[role="tab"]');
      const suivant = onglets[(onglets.indexOf(document.activeElement) + pas + onglets.length) % onglets.length];
      montrer(suivant.dataset.vue);
      suivant.focus();
      evenement.preventDefault();
    });
    $("#formulaire").addEventListener("input", () => {
      formulaireModifie = true;
      retour("#retour", t("Modifications non enregistrées."), false);
    });
    $("#formulaire").addEventListener("submit", async (evenement) => {
      evenement.preventDefault();
      const etat = await demander("enregistrer", lireFormulaire());
      if (etat.erreur) return retour("#retour", etat.erreur, true);
      formulaireModifie = false;
      afficher(etat);
      retour("#retour", t("Réglages enregistrés."), false);
    });
    for (const bouton of tous('[data-action="dossier"]')) {
      bouton.addEventListener("click", () => demander("dossier"));
    }
    for (const bouton of tous('[data-action="diagnostic"]')) {
      bouton.addEventListener("click", async () => {
        const r = await demander("diagnostic");
        bouton.nextElementSibling.textContent = r.erreur ?? t("Diagnostic copié. Il suffit de le coller dans un message.");
      });
    }
    $("#restaurer").addEventListener("click", async () => {
      const etat = await demander("restaurer");
      if (etat.erreur) $("#alerte-message").textContent = etat.erreur;
      else afficher(etat);
    });
    $("#tout-reveler").addEventListener("click", () => reveler(null));
    $("#reveler-suivante").addEventListener("click", () => reveler(ouverture?.booster?.cartes.find((c) => !c.carte)?.position));
    $("#ouvrir-suivant").addEventListener("click", () => presenter());
    $("#quitter-ouverture").addEventListener("click", () => montrer("boosters"));
    $("#developpeur-actualiser").addEventListener("click", afficherDeveloppement);
    for (const bouton of tous("[data-copie]")) bouton.addEventListener("click", () => demander("copie", { action: bouton.dataset.copie }));
  }

  async function actualiser() {
    afficher(await demander("etat"));
    if (vueCourante === "catalogue") suivreCatalogue();
    // Une révision ne change ni la collection ni les récompenses : inutile de les refaire.
    if (vueCourante === "accueil") afficherAccueil();
    if (vueCourante === "statistiques") afficherStatistiques();
    if (vueCourante === "collection" && !$("#collection-cartes").childElementCount) montrerPartie(partie);
  }

  // Après une restauration : rien de ce qui est affiché n'est encore vrai.
  async function recharger() {
    formulaireModifie = false;
    pageCollection = 0;
    afficher(await demander("etat"));
    montrer("accueil");
  }

  // Des titres anglais viennent d'arriver : relire les cartes de la vue affichée.
  function titresArrives() {
    if (vueCourante === "accueil") return afficherAccueil();
    if (vueCourante === "statistiques") return afficherStatistiques();
    if (vueCourante === "collection" && partie === "cartes") return afficherCollection();
    if (vueCourante !== "catalogue") return void (dernierNombre = null);
    chercher();
    return suivreCatalogue();
  }

  // Appelé par Python une fois le canal Qt prêt : pycmd n'existe pas avant.
  // message : à montrer dans les réglages, après un changement de langue.
  function demarrer(vue, code, traductions, message) {
    langue = code;
    textes = traductions;
    document.documentElement.lang = code;
    brancher();
    montrer(vue);
    if (message) retour("#retour", message, false);
    return actualiser();
  }

  return { demarrer, montrer, actualiser, recharger, ficheCompletee, titresArrives };
})();
