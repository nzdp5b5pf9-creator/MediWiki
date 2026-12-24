"""Ce qui est médical et ce qui ne l'est pas : les données, sans le code.

Identifiants Wikidata et noms de catégories vérifiés sur les sites le 23/12/2026.
"""

from __future__ import annotations

import re

# Points de départ. L'exploration suit ensuite les sous-catégories.
DEPART = [
    "Médecine", "Maladie", "Syndrome", "Terme médical", "Spécialité médicale",
    "Spécialité chirurgicale", "Anatomie", "Anatomie humaine", "Neuroanatomie",
    "Neurologie", "Neurosciences", "Physiologie", "Physiologie humaine", "Biochimie",
    "Pharmacologie", "Médicament", "Microbiologie", "Bactériologie", "Virologie",
    "Parasitologie", "Génétique", "Génétique humaine", "Biologie moléculaire",
    "Embryologie", "Histologie", "Immunologie", "Cancérologie", "Psychiatrie",
]
PROFONDEUR_MAX = 10

# Première preuve : l'article est suivi par un portail médical ou biomédical.
PORTAILS = [
    f"Catégorie:Portail:{nom}/Articles liés"
    for nom in (
        "Médecine", "Anatomie", "Pharmacie", "Neurosciences", "Biochimie", "Microbiologie",
        "Virologie", "Biologie cellulaire et moléculaire", "Maladies infectieuses",
    )
]

# Seconde preuve : Wikidata le relie à une référence médicale.
PROPRIETES_MEDICALES = {
    "P494": "CIM-10", "P4229": "CIM-10-CM", "P493": "CIM-9", "P7329": "CIM-11",
    "P7807": "CIM-11", "P699": "Disease Ontology", "P492": "OMIM", "P1550": "Orphanet",
    "P604": "MedlinePlus", "P673": "eMedicine", "P557": "DiseasesDB",
    "P267": "ATC", "P2275": "dénomination commune internationale", "P715": "DrugBank",
    "P1402": "Foundational Model of Anatomy", "P1323": "Terminologia Anatomica",
    "P7173": "Terminologia Anatomica", "P1554": "Uberon",
    "P352": "UniProt", "P353": "gène humain", "P351": "Entrez Gene",
}
NATURES_MEDICALES = {
    "Q12136": "maladie", "Q112193867": "type de maladie", "Q18123741": "maladie infectieuse",
    "Q727028": "maladie bactérienne", "Q55788864": "anomalie du développement",
    "Q169872": "symptôme", "Q1441305": "signe clinique", "Q112965645": "symptôme ou signe",
    "Q12140": "médicament", "Q28885102": "produit pharmaceutique",
    "Q930752": "spécialité médicale", "Q796194": "procédure médicale", "Q179661": "thérapie",
    "Q4936952": "structure anatomique", "Q103812529": "type d'organe",
    "Q8054": "protéine", "Q7187": "gène", "Q2826767": "agent pathogène",
}
# Un identifiant MeSH ne prouve rien (la Suisse en a un) ; sa branche, oui :
# anatomie, bactéries, virus, maladies, substances, techniques, troubles
# mentaux, phénomènes biologiques.
BRANCHES_MESH = ("A", "B03", "B04", "C", "D", "E", "F03", "G")
# Indices trop larges pour suffire seuls ; deux ensemble valent une preuve.
INDICES = {"P1995": "spécialité médicale", "P486": "MeSH", "P2892": "UMLS", "P5806": "SNOMED CT"}

# Exclusions par Wikidata.
NATURES_EXCLUES = {
    "personne": {"Q5"},
    "fiction": {"Q15632617", "Q95074", "Q3658341"},
    "organisation": {
        "Q16917", "Q43229", "Q4830453", "Q6881511", "Q783794", "Q3918", "Q31855",
        "Q955824", "Q163740", "Q484652", "Q157031",
    },
    "oeuvre": {
        "Q5633421", "Q737498", "Q571", "Q7725634", "Q47461344", "Q11424", "Q5398426",
    },
    "prix": {"Q618779", "Q11448906"},
    "lieu": {"Q486972", "Q515", "Q6256"},
    "evenement": {"Q1656682"},
    "loi": {"Q820655"},
    "homonymie": {"Q4167410"},
    "liste": {"Q13406463"},
    "categorie": {"Q4167836"},
}

_i = re.IGNORECASE

# Exclusions par les catégories de l'article. L'ordre compte : premier motif trouvé.
CATEGORIES_EXCLUES = [
    ("homonymie", re.compile(r"^homonymie", _i)),
    ("personne", re.compile(r"^(naissance|décès) (en|à|dans|au|aux) |^personnalité |^mort (d'un|d'une|du|de la) ", _i)),
    ("veterinaire", re.compile(r"vétérinaire|maladie (animale|du chien|du chat|équine|bovine|aviaire|porcine|canine|féline|des poissons|des abeilles|de l'abeille)|maladie des plantes|maladie cryptogamique|phytopatholog", _i)),
    ("non_conventionnelle", re.compile(r"non conventionnelle|homéopathi|naturopathi|médecine (traditionnelle|alternative|chinoise|ayurvédique)|ayurv|acupuncture|aromathérapi|phytothérapi|pseudo-?science|réflexolog|ostéopathi|chiropra", _i)),
    ("organisation", re.compile(r"^(hôpital|hôpitaux|centre hospitalier|clinique (en|au|à)|établissement|association(?! médicament)|organisme|organisation|entreprise|laboratoire pharmaceutique|société savante|faculté|école|université|fondation|institut|syndicat|ordre professionnel)\b|^groupe pharmaceutique", _i)),
    ("oeuvre", re.compile(r"^(film|roman|livre|série télévisée|téléfilm|chanson|album|revue|presse|jeu vidéo|essai (?:français|québécois|américain|britannique|suisse|belge|paru|sur)|documentaire|manga|bande dessinée|magazine|podcast)\b|de fiction$|dans (l'art|la fiction|la littérature|la culture)", _i)),
    ("prix", re.compile(r"^(prix|distinction|récompense|décoration)\b", _i)),
    ("loi", re.compile(r"^(loi (?!de )|droit (de|du|des|en|à|et|médical|pénal|pharmaceutique)\b|règlement\b|code (civil|pénal|de|du)\b|traité\b|jurisprudence\b)", _i)),
]

# Branches jamais explorées. Les motifs ci-dessus s'y ajoutent.
BRANCHES_EXCLUES = [
    ("maintenance", re.compile(r"^(wikipédia|portail|projet|modèle|article|page|image|utilisateur|bon article)\b|ébauche", _i)),
    ("liste", re.compile(r"^liste\b", _i)),
    ("personne", re.compile(
        r"^(médecin|chirurgien|clinicien|pharmacien|infirmi\w*|psychiatre|psychanalyste|psychologue|neurologue|"
        r"biologiste|biochimiste|généticien|anatomiste|physiologiste|virologue|bactériologiste|immunologiste|"
        r"microbiologiste|pharmacologue|cardiologue|pédiatre|dentiste|sage-femme|patient|scientifique|"
        r"neuroscientifique|embryologiste|histologiste|cancérologue|oncologue|épidémiologiste|lauréat|chercheur|membre (de|du|d))\b", _i)),
    ("pays", re.compile(r"\bpar (pays|continent|ville|région|nationalité|siècle|année|décennie)\b|"
                        r"\b(en|au|aux) (france|europe|afrique|asie|amérique|océanie|suisse|belgique|canada|québec|"
                        r"états-unis|royaume-uni|allemagne|italie|espagne|chine|japon|inde|russie|algérie|maroc|tunisie)\b", _i)),
    ("histoire", re.compile(r"^histoire\b|^chronologie\b|\bdans l'antiquité\b", _i)),
    ("societe", re.compile(r"^(assurance|métier|profession|études|enseignement|éthique|philosophie|controverse|"
                           r"scandale|affaire|place des femmes|économie|politique|industrie|journée)\b|sécurité sociale", _i)),
    ("biologie_generale", re.compile(r"^(biologiste|zoologie|botanique|écologie|agronomie|élevage|agriculture|"
                                     r"physiologie (végétale|fongique)|génétique des (animaux|végétaux)|anatomie (végétale|animale|du cheval|des (plantes|oiseaux|insectes|poissons|arthropodes|mollusques))|taxon|"
                                     r"espèce)\b|\bvégétale?s?\b", _i)),
]

TITRE_LISTE = re.compile(r"^(liste|listes|chronologie) (de|des|d'|du)\b|^\d{4} en ", _i)

# Spécialités : (identifiant, libellé, catégories dont elle est la racine).
SPECIALITES = [
    ("anatomie", "Anatomie", r"^(anatomie|neuroanatomie|muscle|os |artère|veine|nerf|articulation|ligament)"),
    ("anesthesie", "Anesthésie et réanimation", r"anesthési|réanimation"),
    ("bacteriologie", "Bactériologie", r"^bactériolog|^bactérie|^maladie bactérienne"),
    ("biochimie", "Biochimie", r"^biochimie|^protéine|^enzyme|métabolisme"),
    ("biologie_moleculaire", "Biologie moléculaire", r"^biologie (moléculaire|cellulaire)"),
    ("cancerologie", "Oncologie", r"cancérolog|oncolog|^cancer|^tumeur"),
    ("cardiologie", "Cardiologie", r"cardiolog|cardiovascul|cardiaque"),
    ("chirurgie", "Chirurgie", r"chirurgi"),
    ("dermatologie", "Dermatologie", r"dermatolog"),
    ("embryologie", "Embryologie", r"embryolog"),
    ("endocrinologie", "Endocrinologie", r"endocrin|diabét|^hormone"),
    ("genetique", "Génétique", r"^génétique|génétique (humaine|médicale)|maladie (génétique|chromosomique)"),
    ("geriatrie", "Gériatrie", r"gériatri"),
    ("gynecologie", "Gynécologie et obstétrique", r"gynécolog|obstétri|grossesse"),
    ("hematologie", "Hématologie", r"hématolog|^sang$"),
    ("gastro", "Gastroentérologie", r"gastro-?entérolog|hépatolog|appareil digestif|système digestif"),
    ("histologie", "Histologie", r"histolog"),
    ("imagerie", "Imagerie et radiologie", r"radiolog|imagerie médicale|médecine nucléaire"),
    ("immunologie", "Immunologie", r"immunolog|auto-?immun|allergolog|allergie"),
    ("infectiologie", "Infectiologie", r"infecti|^maladie (bactérienne|virale|parasitaire)"),
    ("microbiologie", "Microbiologie", r"^microbiolog|^bactériolog|^bactérie|parasitolog|mycolog"),
    ("nephrologie", "Néphrologie", r"néphrolog|\burolog|appareil urinaire"),
    ("neuroanatomie", "Neuroanatomie",
     r"^neuroanatom|^anatomie du système nerveux|^cerveau|^nerf|^cortex|^tronc cérébral|^moelle"),
    ("neurologie", "Neurologie", r"neurolog|neuroanatom"),
    ("neurosciences", "Neurosciences", r"^neurosciences|neurophysiolog|neurotransmet|neuropsycholog"),
    ("odontologie", "Odontologie", r"odonto|stomatolog|dentaire"),
    ("ophtalmologie", "Ophtalmologie", r"ophtalmolog"),
    ("orl", "ORL", r"oto-?rhino"),
    ("pediatrie", "Pédiatrie", r"pédiatri|néonat"),
    ("pharmacologie", "Pharmacologie", r"pharmacolog|^médicament|toxicolog|^antibiotique|^vaccin"),
    ("physiologie", "Physiologie", r"^physiologie"),
    ("pneumologie", "Pneumologie", r"pneumolog|respiratoire"),
    ("psychiatrie", "Psychiatrie", r"psychiatri|maladie mentale|trouble mental|psychopatholog"),
    ("rhumatologie", "Rhumatologie et orthopédie", r"rhumatolog|orthopéd|traumatolog|ostéo-articulaire"),
    ("semiologie", "Sémiologie", r"sémiologie|signe clinique|^symptôme"),
    ("urgences", "Urgences", r"urgence"),
    ("virologie", "Virologie", r"virolog|^virus"),
]
SPECIALITES = [(i, l, re.compile(m, _i)) for i, l, m in SPECIALITES]
# À augmenter quand les spécialités changent : les articles sont alors reclassés.
VERSION_SPECIALITES = "2"
# Une spécialité comprend toute la branche de celles-ci.
COMPREND = {
    "anatomie": {"neuroanatomie"},
    "neurosciences": {"neuroanatomie"},
    "microbiologie": {"bacteriologie", "virologie"},
}
# Les collections par domaine, dans l'ordre demandé.
DOMAINES = [
    "anatomie", "neuroanatomie", "neurologie", "neurosciences", "physiologie", "biochimie",
    "biologie_moleculaire", "genetique", "embryologie", "histologie", "pharmacologie",
    "microbiologie", "bacteriologie", "virologie", "immunologie", "cardiologie", "pneumologie",
    "gastro", "endocrinologie", "nephrologie", "hematologie", "cancerologie", "infectiologie",
    "ophtalmologie",
]
LIBELLES = {i: l for i, l, _ in SPECIALITES}
NON_CLASSE = "non_classe"
LIBELLES[NON_CLASSE] = "Non classé"
# Au-delà, une sous-catégorie s'est trop éloignée de la spécialité.
DISTANCE_MAX = 4
