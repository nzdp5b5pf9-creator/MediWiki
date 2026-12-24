"""Le seul module qui ouvre une connexion à Internet.

Règles de Wikimedia appliquées ici : une requête à la fois, débit limité, contact
dans le User-Agent, attente demandée par Retry-After, paramètre maxlag.
https://www.mediawiki.org/wiki/Wikimedia_APIs/Rate_limits
https://wikitech.wikimedia.org/wiki/Robot_policy
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from email.utils import parsedate_to_datetime
from typing import Any, NamedTuple
from urllib.parse import quote, urlsplit

import requests

from ..langue import t

WIKIPEDIA = "https://fr.wikipedia.org/w/api.php"
WIKIPEDIA_ANGLAIS = "https://en.wikipedia.org/w/api.php"
WIKIDATA = "https://www.wikidata.org/w/api.php"
CONSULTATIONS = (
    "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/fr.wikipedia/all-access/user"
)

ATTENTE_PAR_DEFAUT = 5.0  # sans Retry-After, minimum demandé par Wikimedia
ESSAIS = 5
IMAGE_MAX = 5 * 1024 * 1024


class ErreurReseau(Exception):
    """Pas de réponse : hors connexion, délai dépassé, serveur en panne."""


class ErreurHTTP(ErreurReseau):
    """Le serveur répond, mais refuse cette demande."""

    def __init__(self, code: int) -> None:
        super().__init__(t("Wikipédia ne répond pas correctement (erreur {code}).", code=code))
        self.code = code


class Ralenti(ErreurReseau):
    """Wikimedia demande d'attendre."""

    def __init__(self, secondes: float) -> None:
        super().__init__(t("Wikipédia demande d'attendre {n} s.", n=max(1, round(secondes))))
        self.secondes = secondes


class ErreurAPI(Exception):
    def __init__(self, code: str, info: str) -> None:
        super().__init__(f"{code} : {info}")
        self.code = code


class Interrompu(Exception):
    """Arrêt demandé par l'utilisateur ou par la fermeture d'Anki."""


class Reglages(NamedTuple):
    contact: str
    requetes_minute: int
    delai: int
    actif: bool


def lire_retry_after(valeur: str | None) -> float | None:
    """Un nombre de secondes, ou une date HTTP."""
    if not valeur:
        return None
    try:
        return max(0.0, float(valeur))
    except ValueError:
        pass
    try:
        return max(0.0, parsedate_to_datetime(valeur).timestamp() - time.time())
    except (TypeError, ValueError):
        return None


class Client:
    def __init__(self, version: str, reglages: Callable[[], Reglages]) -> None:
        self._version = version
        self._reglages = reglages
        self._session = requests.Session()
        self._session_images = requests.Session()
        self._verrou = threading.Lock()
        # Règle propre aux fichiers : deux téléchargements à la fois, hors débit des API.
        self._verrou_images = threading.BoundedSemaphore(2)
        self._prochaine = 0.0  # débit
        self._pause = 0.0  # attente imposée par Wikimedia
        self.requetes = 0

    # Requêtes
    # ------------------------------------------------------------------

    def api(
        self, adresse: str, parametres: dict[str, Any], arret: threading.Event | None = None
    ) -> dict[str, Any]:
        """Avec `arret`, l'appel patiente et réessaie : c'est l'exploration.
        Sans `arret`, il échoue vite : quelqu'un attend devant l'écran."""
        parametres = parametres | {
            "format": "json", "formatversion": "2", "errorformat": "plaintext", "maxlag": "5",
        }

        def lire(reponse: requests.Response) -> dict[str, Any]:
            try:
                donnees = reponse.json()
            except ValueError as erreur:
                raise ErreurReseau(t("Réponse illisible de Wikipédia.")) from erreur
            if not isinstance(donnees, dict):
                raise ErreurReseau(t("Réponse illisible de Wikipédia."))
            if erreurs := donnees.get("errors"):
                code = erreurs[0].get("code", "inconnue")
                if code in ("maxlag", "ratelimited", "readonly"):
                    raise Ralenti(
                        lire_retry_after(reponse.headers.get("Retry-After")) or ATTENTE_PAR_DEFAUT
                    )
                raise ErreurAPI(code, erreurs[0].get("text", ""))
            return donnees

        return self._insister(adresse, parametres, lire, arret)

    def consultations(
        self, titre: str, debut: str, fin: str, arret: threading.Event | None = None
    ) -> list[dict[str, Any]] | None:
        """Consultations par mois, ou None si Wikimedia n'a rien pour ce titre.

        debut et fin : premier et dernier jour, « 20251201 ».
        """
        nom = quote(titre.replace(" ", "_"), safe="")

        def lire(reponse: requests.Response) -> list[dict[str, Any]]:
            try:
                lignes = reponse.json()["items"]
                # Un seul élément mal formé rend toute la mesure douteuse.
                return [{"timestamp": str(l["timestamp"]), "views": int(l["views"])} for l in lignes]
            except (ValueError, KeyError, TypeError) as erreur:
                raise ErreurReseau(t("Réponse illisible de Wikimedia.")) from erreur

        try:
            return self._insister(f"{CONSULTATIONS}/{nom}/monthly/{debut}/{fin}", None, lire, arret)
        except ErreurHTTP as erreur:
            if erreur.code == 404:
                return None
            raise

    def image(self, adresse: str) -> tuple[bytes, str]:
        """(contenu, type). Uniquement depuis les serveurs de Wikimedia."""
        if not self._adresse_admise(adresse):
            raise ErreurReseau(t("Adresse d'image inattendue."))

        def lire(reponse: requests.Response) -> tuple[bytes, str]:
            genre = reponse.headers.get("Content-Type", "").split(";")[0].strip().lower()
            if not self._adresse_admise(reponse.url) or not genre.startswith("image/"):
                raise ErreurReseau(t("La réponse n'est pas une image."))
            contenu = bytearray()
            for morceau in reponse.iter_content(65536):
                contenu += morceau
                if len(contenu) > IMAGE_MAX:
                    raise ErreurReseau(t("Image trop lourde."))
            return bytes(contenu), genre

        return self._insister(adresse, None, lire, None, fichier=True)

    @staticmethod
    def _adresse_admise(adresse: str) -> bool:
        morceaux = urlsplit(adresse)
        return morceaux.scheme == "https" and (morceaux.hostname or "").endswith(".wikimedia.org")

    def _insister(
        self,
        adresse: str,
        parametres: dict[str, Any] | None,
        lire: Callable[[requests.Response], Any],
        arret: threading.Event | None,
        fichier: bool = False,
    ) -> Any:
        essai = 0
        while True:
            try:
                return self._une_fois(adresse, parametres, lire, arret, fichier)
            except ErreurReseau as erreur:
                if isinstance(erreur, ErreurHTTP) and erreur.code < 500:
                    raise  # insister ne changerait rien
                essai += 1
                if arret is None or essai >= ESSAIS:
                    raise
                if not isinstance(erreur, Ralenti):  # sinon la pause est déjà fixée
                    self._dormir(ATTENTE_PAR_DEFAUT * 2 ** (essai - 1), arret)

    def _une_fois(
        self,
        adresse: str,
        parametres: dict[str, Any] | None,
        lire: Callable[[requests.Response], Any],
        arret: threading.Event | None,
        fichier: bool,
    ) -> Any:
        reglages = self._reglages()
        if not reglages.actif:
            raise ErreurReseau(t("L'accès à Wikipédia est désactivé dans les réglages."))
        self._attendre_mon_tour(reglages, arret, fichier)
        try:
            # Une seule requête d'API à la fois.
            with self._verrou_images if fichier else self._verrou:
                if arret is not None and arret.is_set():
                    raise Interrompu
                self.requetes += 1
                with (self._session_images if fichier else self._session).get(
                    adresse,
                    params=parametres,
                    headers={
                        "User-Agent": f"MediWiki/{self._version} ({reglages.contact})"
                        f" python-requests/{requests.__version__}",
                        "Accept-Encoding": "gzip",
                    },
                    timeout=reglages.delai,
                    stream=True,
                ) as reponse:
                    if reponse.status_code in (429, 503):
                        raise Ralenti(
                            lire_retry_after(reponse.headers.get("Retry-After"))
                            or ATTENTE_PAR_DEFAUT
                        )
                    if reponse.status_code != 200:
                        raise ErreurHTTP(reponse.status_code)
                    return lire(reponse)
        except Ralenti as erreur:
            self._pause = max(self._pause, time.monotonic() + erreur.secondes)
            raise
        except requests.RequestException as erreur:
            raise ErreurReseau(t("Wikipédia est injoignable.")) from erreur

    # Attentes
    # ------------------------------------------------------------------

    def _attendre_mon_tour(
        self, reglages: Reglages, arret: threading.Event | None, fichier: bool
    ) -> None:
        if arret is None and (reste := self._pause - time.monotonic()) > 0:
            raise Ralenti(reste)
        while (reste := self._pause - time.monotonic()) > 0:
            self._dormir(reste, arret)
        if fichier:
            return
        with self._verrou:
            tour = max(self._prochaine, time.monotonic())
            self._prochaine = tour + 60 / reglages.requetes_minute
        self._dormir(tour - time.monotonic(), arret)

    @staticmethod
    def _dormir(secondes: float, arret: threading.Event | None) -> None:
        if secondes <= 0:
            return
        if arret is None:
            time.sleep(secondes)
        elif arret.wait(secondes):
            raise Interrompu

    def attente_restante(self) -> float:
        return max(0.0, self._pause - time.monotonic())

    def fermer(self) -> None:
        self._session.close()
        self._session_images.close()
