"""Petit serveur local qui répond comme les API de Wikipédia et de Wikidata.

La forme des réponses, les identifiants, les titres et les catégories des
articles réels ont été relevés sur les vrais sites le 23/12/2026. Les articles
marqués « simulé » n'existent que pour les tests.
"""

from __future__ import annotations

import json
import struct
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit


def png(teinte: int = 0) -> bytes:
    def bloc(nom, corps):
        return struct.pack(">I", len(corps)) + nom + corps + struct.pack(">I", zlib.crc32(nom + corps))

    r, v, b = [(143, 181, 196), (201, 168, 150), (160, 184, 150), (190, 178, 205)][teinte % 4]
    disque = lambda x, y: 0 if (x - 25) ** 2 + (y - 34) ** 2 > 300 else 45  # noqa: E731
    lignes = b"".join(
        b"\0" + b"".join(bytes((r - d - y // 2, v - d - y // 2, b - d)) for x in range(50) for d in [disque(x, y)])
        for y in range(76)
    )
    return (b"\x89PNG\r\n\x1a\n" + bloc(b"IHDR", struct.pack(">IIBBBBB", 50, 76, 8, 2, 0, 0, 0))
            + bloc(b"IDAT", zlib.compress(lignes)) + bloc(b"IEND", b""))


M, N, A = "Médecine", "Neurosciences", "Anatomie"


class FauxWikimedia:
    def __init__(self) -> None:
        self.categories: dict[int, dict] = {}
        self.pages: dict[int, dict] = {}
        self.entites: dict[str, dict] = {}
        self.fichiers: dict[str, dict] = {}
        self.vues: dict[str, dict[str, int]] = {}  # {titre: {« 2026-11 »: consultations}}
        self.renommages: list[dict] = []
        self.pannes_vues: set[str] = set()
        self.inconnus: set[str] = set()  # fiches que Wikidata refuse
        self.page_max = 500  # taille d'une page de categorymembers
        self.pannes: list[tuple[int, dict]] = []  # (code HTTP, en-têtes) à servir d'abord
        self.maxlag = 0
        self.delai = 0.0
        self.journal: list[dict] = []  # une entrée par requête
        self.simultanees = self.maximum = 0
        self._verrou = threading.Lock()
        self._serveur: ThreadingHTTPServer | None = None

    # Contenu
    # ------------------------------------------------------------------

    def categorie(self, i: int, titre: str, *parents: int) -> int:
        self.categories[i] = {"titre": "Catégorie:" + titre, "membres": []}
        for parent in parents:
            self.categories[parent]["membres"].append(i)
        return i

    def article(self, i, titre, dans, q=None, portails=(), p31=(), props=(), mesh=(), image=None,
                visibles=(), **info) -> int:
        for c in dans:
            self.categories[c]["membres"].append(i)
        self.pages[i] = {
            "titre": titre, "q": q, "portails": [f"Catégorie:Portail:{p}/Articles liés" for p in portails],
            "visibles": [self.categories[c]["titre"] for c in dans] + ["Catégorie:" + v for v in visibles],
            "image": image, "info": info,
        }
        if q:
            valeur = lambda v: {"rank": "normal", "mainsnak": {"snaktype": "value", "datavalue": {"value": v}}}  # noqa: E731
            self.entites[q] = {"claims": {
                **{p: [valeur("x")] for p in props},
                **({"P31": [valeur({"id": n}) for n in p31]} if p31 else {}),
                **({"P672": [valeur(b) for b in mesh]} if mesh else {}),
            }}
        return i

    def monde(self) -> FauxWikimedia:
        """Un petit Wikipédia : vrais articles, plus des cas limites simulés."""
        medecine = self.categorie(82499, "Médecine")
        neuro = self.categorie(99377, "Neurologie", medecine)
        cardio = self.categorie(99387, "Cardiologie", medecine)
        self.categorie(135688, "Embryologie")
        pneumo = self.categorie(9000001, "Pneumologie", medecine)
        self.categories[9000001]["membres"].append(medecine)  # boucle, comme sur Wikipédia
        infect = self.categorie(1537375, "Pathologie en maladie infectieuse", medecine)
        asthme = self.categorie(9000002, "Asthme", pneumo)
        rougeole = self.categorie(9000003, "Rougeole", infect)
        psy = self.categorie(99323, "Psychiatrie")
        self.categorie(7637484, "Association ou organisme lié à une maladie", medecine)
        self.categorie(11635623, "Maladie animale", medecine)
        self.categorie(4499804, "Mort d'une maladie", medecine)

        self.article(263, "Asthme", [asthme], "Q35869", [M], ["Q12136"], ["P494", "P486", "P492"], ["C08.127"],
                     "Two_Peak_Flow_Meters.jpg", description="maladie inflammatoire des voies respiratoires")
        self.article(98465, "Rougeole", [rougeole], "Q79793", [M, "Virologie"], ["Q12136"], ["P494", "P486"],
                     ["C01.925"], "RougeoleDP.jpg", description="maladie infectieuse virale")
        self.article(2770, "Sigmund Freud", [psy], "Q9215", [M], ["Q5"], ["P569"],
                     visibles=["Naissance en mai 1856", "Neurologue autrichien", "Décès en septembre 1939"])
        self.article(136577, "Neurologie", [neuro], "Q83042", [M, N], ["Q930752"], ["P486"])
        self.article(106373, "Cardiologie", [cardio], "Q10379", [M], ["Q930752"], image="Muette.jpg")
        self.article(4024387, "American Heart Association", [cardio], "Q466587", [M], ["Q163740"], ["P159"])
        self.article(6822882, "Institut Guttmann", [neuro], "Q3152113", [M], ["Q16917"], ["P625"])
        self.article(13712392, "Endonèvre", [neuro], "Q1341001", [A], (), ["P1323", "P1402"])
        self.article(9225412, "Fondation ARSEP pour la recherche sur la sclérose en plaques", [neuro], "Q3075440", [M], ["Q157031"])
        self.article(13559242, "FROG (format)", [neuro], None)
        self.article(12411868, "Effet Mozart", [neuro], "Q1127810", [M])
        # Simulés
        self.article(9100001, "Syndrome simulé", [neuro], "Q900001", (), ["Q12136"], ["P494"])
        self.article(9100002, "Homonymie simulée", [neuro], "Q900002", [M], ["Q4167410"], disambiguation=True)
        self.article(9100003, "Ancien titre", [neuro], None, redirect=True)
        self.article(9100004, "Liste de maladies simulée", [neuro], "Q900004", [M])
        self.article(9100005, "Suisse simulée", [neuro], "Q900005", [M], (), ["P486", "P625"], ["Z01.542.883"])
        self.article(9100006, "Logo simulé", [cardio], "Q900006", [M], ["Q12136"], (), (), "Logo.png")
        self.article(9100007, "Maladie du chien simulée", [cardio], "Q900007", [M], ["Q12136"], ["P699"],
                     visibles=["Médecine vétérinaire"])
        # Une branche qui s'éloigne du sujet, puis une catégorie qui ne devrait jamais être lue.
        derive = self.categorie(9200001, "Dérive", medecine)
        for i in range(8):
            self.article(9210000 + i, f"Hors sujet {i}", [derive], f"Q91{i}")
        plus_loin = self.categorie(9200002, "Encore plus loin", derive)
        self.article(9220000, "Jamais lu", [plus_loin], "Q9200")
        # Une catégorie connexe : aucun chemin n'y mène, sauf les articles qu'elle partage.
        connexe = self.categorie(9300001, "Trouble simulé du sommeil")
        for i in range(6):
            self.article(9310000 + i, f"Trouble du sommeil {i}", [neuro], f"Q93{i}", [M], ["Q12136"])
            self.pages[9310000 + i]["visibles"].append("Catégorie:Trouble simulé du sommeil")
            self.categories[connexe]["membres"].append(9310000 + i)
        self.article(9310010, "Trouvé par une catégorie connexe", [connexe], "Q9310", [M], ["Q12136"])

        image = lambda licence, auteur, **k: {"licence": licence, "auteur": auteur} | k  # noqa: E731
        self.fichiers = {
            "RougeoleDP.jpg": image("Public domain", "CDC/NIP/Barbara Rice"),
            "Two_Peak_Flow_Meters.jpg": image("CC BY-SA 3.0", '<a href="https://x">Hosse</a>',
                                              url="https://creativecommons.org/licenses/by-sa/3.0/"),
            "Muette.jpg": image("", ""),
            "Logo.png": image("marque déposée", "Société", local=True),
        }
        return self

    def peupler(self, nombre: int, debut: str = "2025-01") -> FauxWikimedia:
        """Des maladies simulées, de la moins à la plus consultée."""
        groupe = self.categorie(9500000, "Maladie simulée", 99387)
        for i in range(nombre):
            titre = f"Maladie simulée {i + 1:04d}"
            image = f"Photo {i % 40}.jpg".replace(" ", "_") if i % 3 else None
            self.article(9500001 + i, titre, [groupe], f"Q95{i:05d}", [M], ["Q12136"], image=image,
                         description="affection fictive, créée pour les tests" if i % 2 else None)
            if image:
                self.fichiers[image] = {"licence": "CC BY-SA 4.0", "auteur": f"Autrice {i % 40}",
                                        "url": "https://creativecommons.org/licenses/by-sa/4.0"}
            self.consulter(titre, 10 * (i + 1), debut)
        return self

    def consulter(self, titre: str, par_mois: int, debut: str = "2025-01", fin: str = "2027-12") -> None:
        rang = lambda m: int(m[:4]) * 12 + int(m[5:]) - 1  # noqa: E731
        self.vues.setdefault(titre, {}).update(
            {f"{r // 12}-{r % 12 + 1:02d}": par_mois for r in range(rang(debut), rang(fin) + 1)})

    # Serveur
    # ------------------------------------------------------------------

    @property
    def adresse(self) -> str:
        return f"http://127.0.0.1:{self._serveur.server_address[1]}"

    def __enter__(self) -> FauxWikimedia:
        faux = self

        class Reponses(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                self.finie = False
                with faux._verrou:
                    faux.simultanees += 1
                    faux.maximum = max(faux.maximum, faux.simultanees)
                try:
                    self._servir()
                except BrokenPipeError:
                    pass
                finally:
                    self._terminer()

            def _terminer(self):
                if not self.finie:
                    self.finie = True
                    with faux._verrou:
                        faux.simultanees -= 1

            def _servir(self):
                url = urlsplit(self.path)
                p = {k: v[0] for k, v in parse_qs(url.query).items()}
                faux.journal.append({"heure": time.monotonic(), "chemin": url.path, "ua": self.headers["User-Agent"], **p})
                time.sleep(faux.delai)
                if faux.pannes:
                    code, entetes = faux.pannes.pop(0)
                    return self._envoyer(code, b"", "text/plain", entetes)
                if url.path.startswith("/image"):
                    return self._envoyer(200, png(sum(url.path.encode())), "image/png")
                if url.path.startswith("/vues/"):
                    return self._consultations(url.path)
                if faux.maxlag:
                    faux.maxlag -= 1
                    corps, entetes = {"errors": [{"code": "maxlag", "text": "Waiting"}]}, {"Retry-After": "1"}
                else:
                    corps, entetes = {"/wikidata": faux.wikidata, "/anglais": faux.wikipedia_anglais}.get(url.path, faux.wikipedia)(p), {}
                self._envoyer(200, json.dumps(corps).encode(), "application/json", entetes)

            def _consultations(self, chemin):
                nom, granularite, debut, fin = chemin.removeprefix("/vues/").split("/")
                titre = unquote(nom).replace("_", " ")
                assert granularite == "monthly" and " " not in unquote(nom)
                if titre in faux.pannes_vues:
                    return self._envoyer(500, b"", "text/plain")
                items = [{"article": titre.replace(" ", "_"), "timestamp": m.replace("-", "") + "0100", "views": v}
                         for m, v in sorted(faux.vues.get(titre, {}).items())
                         if debut <= m.replace("-", "") + "01" <= fin]
                if not items:
                    return self._envoyer(404, b'{"title":"Not Found","status":404}', "application/json")
                self._envoyer(200, json.dumps({"items": items}).encode(), "application/json")

            def _envoyer(self, code, corps, genre, entetes=()):
                # Avant l'envoi : après, le client peut déjà avoir légitimement enchaîné.
                self._terminer()
                self.send_response(code)
                self.send_header("Content-Type", genre)
                self.send_header("Content-Length", str(len(corps)))
                for nom, valeur in dict(entetes).items():
                    self.send_header(nom, valeur)
                self.end_headers()
                self.wfile.write(corps)

            def log_message(self, *_):
                pass

        self._serveur = ThreadingHTTPServer(("127.0.0.1", 0), Reponses)
        self._serveur.daemon_threads = True
        threading.Thread(target=self._serveur.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_) -> None:
        self._serveur.shutdown()
        self._serveur.server_close()

    # Réponses
    # ------------------------------------------------------------------

    def wikidata(self, p):
        ids = p["ids"].split("|")
        assert len(ids) <= 50
        if "sitelinks" in p["props"]:
            return self._traductions(ids, p)
        return {"entities": {q: {"id": q, **self.entites[q]} if q in self.entites else {"id": q, "missing": True} for q in ids}}

    def _traductions(self, ids, p):
        """Format relevé sur wikidata.org le 24/12/2026, refus d'un lot entier compris."""
        assert p["sitefilter"] == "enwiki" and p["languages"] == "en|mul"
        if inconnus := [q for q in ids if q in self.inconnus]:
            return {"errors": [{"code": "no-such-entity", "text": f"Could not find an entity with the ID \"{inconnus[0]}\"."}]}
        titres = {page["q"]: page["titre"] for page in self.pages.values() if page["q"]}
        reponse = {}
        for q in ids:
            nom, description, article = self.anglais(titres[q]) if q in titres else (None, None, None)
            if q not in titres:
                reponse[q] = {"id": q, "missing": ""}
                continue
            valeur = lambda v: {"en": {"language": "en", "value": v}} if v else {}  # noqa: E731
            reponse[q] = {"type": "item", "id": q, "labels": valeur(nom), "descriptions": valeur(description),
                          "sitelinks": {"enwiki": {"site": "enwiki", "title": article, "badges": []}} if article else {}}
        return {"entities": reponse, "success": 1}

    @staticmethod
    def anglais(titre):
        """(nom, description, article). « …8 » : aucun article ; « …9 » : rien en anglais."""
        connus = {"Asthme": "Asthma", "Rougeole": "Measles", "Neurologie": "Neurology", "Cardiologie": "Cardiology"}
        if titre in connus:
            return connus[titre].lower(), "real medical topic", connus[titre]
        numero = titre.rsplit(" ", 1)[-1]
        if not titre.startswith("Maladie simulée") or numero.endswith("9"):
            return None, None, None
        nom = f"made-up disease {numero}"
        return nom, "invented for the tests", None if numero.endswith("8") else nom.capitalize()

    def wikipedia_anglais(self, p):
        assert p["prop"] == "extracts" and p["redirects"] == "1" and "|" not in p["titles"]
        return {"batchcomplete": True, "query": {"pages": [
            {"pageid": 7, "ns": 0, "title": p["titles"],
             "extract": f"{p['titles']} is a medical topic.\nSecond paragraph of the introduction.\n\n"}]}}

    def wikipedia(self, p):
        if p.get("list") == "categorymembers":
            return self._membres(p)
        if p.get("list") == "logevents":
            assert p["letype"] == "move"
            debut = int(p.get("lecontinue", 0))
            tous = sorted((e for e in self.renommages if e["timestamp"] >= p["leend"]), key=lambda e: e["timestamp"], reverse=True)
            reponse = {"query": {"logevents": tous[debut:debut + 2]}}
            if debut + 2 < len(tous):
                reponse["continue"] = {"lecontinue": str(debut + 2), "continue": "-||"}
            return reponse
        if "titles" in p:
            titres = p["titles"].split("|")
            assert len(titres) <= 50
            if p.get("prop") == "imageinfo":
                # La suite mène aux anciennes versions du fichier, comme sur Wikipédia.
                return {"query": {"pages": [self._fichier(t) for t in titres]},
                        "continue": {"iistart": "2007-01-23T20:51:16Z", "continue": "||"}}
            connus = {c["titre"]: i for i, c in self.categories.items()}
            return {"query": {"pages": [
                {"pageid": connus[t], "ns": 14, "title": t} if t in connus else {"ns": 14, "title": t, "missing": True}
                for t in titres]}}
        ids = [int(i) for i in p["pageids"].split("|")]
        assert len(ids) <= 50
        return self._pages(ids, p)

    def _membres(self, p):
        i = int(p["cmpageid"])
        if i not in self.categories:
            return {"errors": [{"code": "nosuchpageid", "text": "There is no page"}]}
        membres = self.categories[i]["membres"]
        debut = int(p.get("cmcontinue", "page|0").split("|")[1])
        fin = debut + self.page_max
        reponse = {"query": {"categorymembers": [
            {"pageid": m, "ns": 14, "title": self.categories[m]["titre"]} if m in self.categories
            else {"pageid": m, "ns": 0, "title": self.pages[m]["titre"]}
            for m in membres[debut:fin]]}}
        if fin < len(membres):
            reponse["continue"] = {"cmcontinue": f"page|{fin}", "continue": "-||"}
        return reponse

    def _pages(self, ids, p):
        props = p["prop"].split("|")
        pages, reponse = [], {}
        for i in ids:
            source = self.pages.get(i)
            if source is None:
                pages.append({"pageid": i, "missing": True})
                continue
            page = {"pageid": i, "ns": 0, "title": source["titre"]}
            if "info" in props:
                page |= {"lastrevid": 1000 + i, "canonicalurl": "https://fr.wikipedia.org/wiki/" + source["titre"].replace(" ", "_")}
                if source["info"].get("redirect"):
                    page["redirect"] = True
            if "description" in props and source["info"].get("description"):
                page["description"] = source["info"]["description"]
            if "pageprops" in props:
                page["pageprops"] = ({"wikibase_item": source["q"]} if source["q"] else {}) | (
                    {"disambiguation": ""} if source["info"].get("disambiguation") else {})
            if "pageimages" in props and source["image"]:
                page["pageimage"] = source["image"]
            if "extracts" in props:
                page["extract"] = f"{source['titre']} est un sujet médical.\nSecond paragraphe de l'introduction."
            if "categories" in props:
                if "clcategories" in p:
                    page["categories"] = [{"ns": 14, "title": t} for t in source["portails"] if t in p["clcategories"].split("|")]
                else:
                    # Paginé en deux morceaux, comme Wikipédia le fait pour de gros lots.
                    moitie = (len(source["visibles"]) + 1) // 2
                    morceau = source["visibles"][moitie:] if "clcontinue" in p else source["visibles"][:moitie]
                    page["categories"] = [{"ns": 14, "title": t} for t in morceau]
                    if "clcontinue" not in p:
                        reponse["continue"] = {"clcontinue": "x|y", "continue": "||info|pageprops"}
            pages.append(page)
        return {"query": {"pages": pages}} | reponse

    def _fichier(self, titre):
        nom = titre.split(":", 1)[1]
        f = self.fichiers.get(nom)
        if f is None:
            return {"ns": 6, "title": titre, "missing": True}
        local = f.get("local", False)
        if not f["licence"] and not f["auteur"]:
            meta = []  # réponse réelle de MediaWiki quand rien n'est renseigné
        else:
            meta = {"LicenseShortName": {"value": f["licence"]}, "Artist": {"value": f["auteur"]}}
        if "url" in f:
            meta["LicenseUrl"] = {"value": f["url"]}
        return {"ns": 6, "title": titre.replace("_", " "), "missing": True, "known": True,
                "imagerepository": "local" if local else "shared",
                "imageinfo": [{"thumburl": self.adresse + "/image/" + nom, "thumbwidth": 500, "thumbheight": 767,
                               "url": "https://upload.wikimedia.org/x", "descriptionurl": "https://commons.wikimedia.org/wiki/File:" + nom,
                               "mime": "image/jpeg", "extmetadata": meta}]}
