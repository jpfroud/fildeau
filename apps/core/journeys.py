"""Préproduction (spec 013) : règle des comptes fictifs, puis parcours essentiels (T021).

core n'importe aucune autre application (tests/test_boundaries.py) : les comptes sont lus par
get_user_model(), les pages par HTTP réel, les adresses par le nom de leurs routes.

Parcours (contracts/ops-preprod.md, « Commande manage.py essential_journeys », revue R6, R8) :
pour chaque rôle, connexion, code à usage unique (direction et bureau ; jamais demandé en
préproduction, D-863), accueil, liens des menus de l'accueil, feuilles de style et scripts, puis
demande fictive écrite et relue (bureau) ou suivi des interventions refusé (technicien), et
déconnexion. Une ligne « ok <rôle>:<étape> » par
étape réussie ; au premier échec, une dernière « failed <rôle>:<étape> status=<code> », et
arrêt. Rien d'autre n'est écrit : ni contenu de page, ni adresse, ni identifiant, ni secret.
"""

import base64
import http.client
import os
import secrets
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from html.parser import HTMLParser
from http.cookies import CookieError, SimpleCookie
from urllib.parse import urldefrag, urlencode, urljoin, urlsplit

import pyotp
from django.conf import settings
from django.contrib.auth import get_user_model
from django.urls import reverse

from apps.core.guards import PROTECTED_ENV, data_protected

# R8, FR-016 : un compte est fictif si son nom se termine par .demo, comme ceux des commandes
# seed_demo* ; toute autre fin (majuscules comprises) compte comme un compte réel.
FICTITIOUS_SUFFIX = ".demo"


def is_fictitious(username: str) -> bool:
    return username.endswith(FICTITIOUS_SUFFIX)


def account_counts() -> tuple[int, int]:
    """(nombre de comptes, nombre de comptes non fictifs), sans aucun nom."""
    users = get_user_model().objects
    field_name = get_user_model().USERNAME_FIELD
    total = users.count()
    fictitious = users.filter(**{f"{field_name}__endswith": FICTITIOUS_SUFFIX}).count()
    return total, total - fictitious


# --- Parcours essentiels ---------------------------------------------------------------------


@dataclass(frozen=True)
class Role:
    name: str
    username: str
    totp_variable: str = ""  # variable du secret de son code à usage unique
    writes: bool = False  # demande fictive écrite puis relue
    refused: str = ""  # route qui doit lui être refusée (403)


LOGIN_VARIABLE = "FILDEAU_DEMO_PASSWORD"  # mot de passe commun des comptes fictifs
# Comptes et variables de seed_demo (apps/accounts, DEMO_ACCOUNTS et TOTP_VARIABLES).
ROLES = (
    Role("direction", "direction.demo", totp_variable="FILDEAU_DEMO_TOTP_DIRECTION"),
    Role("bureau", "bureau.demo", totp_variable="FILDEAU_DEMO_TOTP_BUREAU", writes=True),
    Role("technicien", "technicien.demo", refused="billing:tracking"),
)
VARIABLES = (LOGIN_VARIABLE, *(role.totp_variable for role in ROLES if role.totp_variable))

PERIOD = 30  # RFC 6238 : périodes de 30 s, codes de 6 chiffres, SHA-1 (applications du marché)
TIMEOUT = 30  # secondes par échange
MAX_REDIRECTS = 10
REDIRECT_CODES = frozenset({301, 302, 303, 307, 308})

# Motifs d'échec sans code HTTP utile (motif court de RESULT check, data-model.md).
REFUSED = "refuse"  # formulaire réaffiché : mot de passe, code ou demande refusés
MISSING = "absent"  # page, formulaire, jeton, lien ou demande attendus absents
UNREACHABLE = "injoignable"  # aucune réponse
OFFSITE = "redirections"  # trop de redirections, ou redirection hors du site

# Demande fictive du bureau (aucune donnée réelle) : demandeur, immeuble et logement repris
# d'un contrôle à l'autre (D-023 à D-025), une demande de plus à chaque contrôle.
DEMO_REQUEST = {
    "requester_name": "Régie fictive des parcours",
    "requester_kind": "regie",
    "street": "Rue des Essais",
    "number": "1",
    "postal_code": "1200",
    "city": "Genève",
    "location_kind": "logement",
    "floor": "1er",
    "contact_role": "occupant",
    "priority": "normal",
    "subject": "",
    "work_order_ref": "",
}


class Refused(Exception):
    """Refus avant toute requête (code 2) ; le message ne contient aucune valeur."""


class StepFailed(Exception):
    def __init__(self, status):
        super().__init__(str(status))
        self.status = str(status)


class Clock:
    """Heure du système ; remplacée dans les tests (périodes simulées, sans attente)."""

    def now(self) -> float:
        return time.time()

    def sleep(self, seconds: float) -> None:
        time.sleep(max(0.0, seconds))


CLOCK = Clock()


def base32_ok(value: str) -> bool:
    cleaned = "".join(value.split()).upper().rstrip("=")
    try:
        return bool(base64.b32decode(cleaned + "=" * (-len(cleaned) % 8)))
    except ValueError:  # binascii.Error : signe hors base 32 ou longueur impossible
        return False


def prepare() -> dict[str, str]:
    """Variables des parcours, après les refus (R8, FR-016) : environnement aux données
    réelles, variable absente ou inutilisable, compte non fictif. Aucune requête avant."""
    if data_protected():
        raise Refused(f"environnement aux données réelles ({PROTECTED_ENV}=1)")
    values = {name: os.environ.get(name, "") for name in VARIABLES}
    missing = [name for name, value in values.items() if not value]
    if missing:
        raise Refused(f"variable(s) absente(s) : {', '.join(missing)}")
    unusable = [name for name in VARIABLES[1:] if not base32_ok(values[name])]
    if unusable:
        raise Refused(f"secret en base 32 attendu : {', '.join(unusable)}")
    total, others = account_counts()
    if others:
        raise Refused(
            f"{others} compte(s) non fictif(s) sur {total} : la préproduction ne contient que "
            "des comptes en .demo"
        )
    return values


# --- Client HTTP -----------------------------------------------------------------------------


class _Page(HTMLParser):
    """Ce que les parcours lisent d'une page : liens des <nav>, ressources, formulaires."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.nav_depth = 0
        self.nav_links: list[str] = []
        self.resources: list[str] = []
        self.forms: list[dict] = []
        self._form: dict | None = None

    def handle_starttag(self, tag, attrs):
        found = {name: value or "" for name, value in attrs}
        if tag == "nav":
            self.nav_depth += 1
        elif tag == "a" and self.nav_depth and found.get("href"):
            self.nav_links.append(found["href"])
        elif tag == "link" and "stylesheet" in found.get("rel", "").lower().split():
            if found.get("href"):
                self.resources.append(found["href"])
        elif tag == "script" and found.get("src"):
            self.resources.append(found["src"])
        elif tag == "form":
            self._form = {
                "action": found.get("action", ""),
                "method": found.get("method", "get").lower(),
                "csrf": "",
            }
            self.forms.append(self._form)
        elif tag == "input" and found.get("name") == "csrfmiddlewaretoken" and self._form:
            self._form["csrf"] = self._form["csrf"] or found.get("value", "")

    def handle_endtag(self, tag):
        if tag == "nav" and self.nav_depth:
            self.nav_depth -= 1
        elif tag == "form":
            self._form = None


@dataclass
class Response:
    status: int
    path: str  # chemin (et requête) demandé ; après une redirection suivie, celui d'arrivée
    location: str | None = None  # chemin de la redirection, None si absente ou hors du site
    html: _Page | None = None
    body: str = ""
    history: list[int] = field(default_factory=list)  # codes des redirections suivies

    @property
    def first_status(self) -> int:
        return self.history[0] if self.history else self.status


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Redirections rendues telles quelles : le client les suit une à une, en gardant les
    cookies de chaque réponse."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Client:
    """HTTP réel par le proxy (R5) ; cookies gardés par le client, sécurisés compris, même
    sur HTTP : la préproduction n'a ni domaine ni certificat (FR-002)."""

    def __init__(self, base_url: str, host: str | None = None):
        parts = urlsplit(base_url)
        self.base = f"{parts.scheme}://{parts.netloc}"
        self.netloc = parts.netloc
        self.host = host or parts.netloc
        self.site = f"{parts.scheme}://{self.host}"
        self.cookies: dict[str, str] = {}
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())

    def local_path(self, url: str, current: str = "/") -> str | None:
        """Chemin (et requête) d'une adresse du site, relative ou absolue ; None ailleurs."""
        parts = urlsplit(urljoin(self.site + current, urldefrag(url.strip()).url))
        if parts.scheme not in {"http", "https"} or parts.netloc not in {self.host, self.netloc}:
            return None
        return (parts.path or "/") + (f"?{parts.query}" if parts.query else "")

    def send(self, method: str, path: str, data: dict | None = None) -> Response:
        """Un seul échange, sans suivre de redirection."""
        body = urlencode(data).encode() if data is not None else None
        url = self.base + path  # http(s) seulement : --base-url contrôlée par la commande
        request = urllib.request.Request(url, data=body, method=method)  # noqa: S310
        request.add_header("Host", self.host)
        if body is not None:
            request.add_header("Content-Type", "application/x-www-form-urlencoded")
        if self.cookies:
            request.add_header("Cookie", "; ".join(f"{k}={v}" for k, v in self.cookies.items()))
        try:
            reply = self.opener.open(request, timeout=TIMEOUT)
        except urllib.error.HTTPError as error:
            reply = error  # redirection non suivie, 4xx, 5xx : une réponse quand même
        except OSError, http.client.HTTPException:  # URLError, délai dépassé, coupure
            raise StepFailed(UNREACHABLE) from None
        with reply:
            try:
                content = reply.read()
            except OSError, http.client.HTTPException:
                raise StepFailed(UNREACHABLE) from None
            headers = reply.headers
            status = reply.status
        self._keep_cookies(headers)
        response = Response(status=status, path=path)
        if headers.get("Location"):
            response.location = self.local_path(headers["Location"], urlsplit(path).path)
        if headers.get_content_type() == "text/html":
            response.body = content.decode(headers.get_content_charset() or "utf-8", "replace")
            response.html = _Page()
            response.html.feed(response.body)
        return response

    def get(self, path: str) -> Response:
        """GET, redirections du site suivies une à une."""
        response = self.send("GET", path)
        history = []
        while response.status in REDIRECT_CODES:
            if response.location is None or len(history) >= MAX_REDIRECTS:
                raise StepFailed(OFFSITE)
            history.append(response.status)
            response = self.send("GET", response.location)
        response.history = history
        return response

    def _keep_cookies(self, headers) -> None:
        for header in headers.get_all("Set-Cookie") or ():
            jar = SimpleCookie()
            try:
                jar.load(header)
            except CookieError:
                continue
            for name, morsel in jar.items():
                if morsel.value == "" or morsel["max-age"] == "0":
                    self.cookies.pop(name, None)  # cookie effacé (déconnexion)
                else:
                    self.cookies[name] = morsel.coded_value  # renvoyé tel que reçu


# --- Étapes ----------------------------------------------------------------------------------


@dataclass
class Run:
    write: object
    clock: Clock
    first_code: bool = True  # le premier code attend le début d'une nouvelle période (R8)


class Journey:
    """Parcours d'un rôle : chaque étape réussie s'écrit, la première en échec arrête tout."""

    def __init__(self, role: Role, client: Client, values: dict[str, str], run: Run):
        self.role, self.client, self.values, self.run = role, client, values, run
        self.current = ""
        self.login_path = reverse("accounts:login")
        self.code_path = reverse("accounts:login_code")
        self.logout_path = reverse("accounts:logout")
        self.home_path = reverse("home")

    def go(self) -> bool:
        try:
            self.steps()
        except StepFailed as failure:
            self.run.write(f"failed {self.role.name}:{self.current} status={failure.status}")
            return False
        return True

    def at(self, step: str) -> None:
        self.current = step

    def done(self) -> None:
        self.run.write(f"ok {self.role.name}:{self.current}")

    def page(self, path: str) -> Response:
        """Page servie (200), sans renvoi vers la connexion."""
        response = self.client.get(path)
        if response.history and urlsplit(response.path).path == self.login_path:
            raise StepFailed(response.first_status)
        if response.status != 200 or response.html is None:
            raise StepFailed(response.status)
        return response

    @staticmethod
    def token(response: Response, action: str | None = None) -> str:
        """Jeton CSRF d'un formulaire POST de la page : celui qui envoie à ``action`` (sans
        attribut action, à la page elle-même), sinon le premier."""
        here = urlsplit(response.path).path
        for form in response.html.forms:
            target = urlsplit(form["action"]).path if form["action"] else here
            if form["method"] == "post" and form["csrf"] and action in (None, target):
                return form["csrf"]
        raise StepFailed(MISSING)

    def submit(self, path: str, data: dict) -> str:
        """POST d'un formulaire, envoyé une seule fois : redirection attendue, dont le chemin
        est renvoyé ; formulaire réaffiché : refus."""
        reply = self.client.send("POST", path, data)
        if reply.status in REDIRECT_CODES and reply.location:
            return reply.location
        raise StepFailed(REFUSED if reply.status == 200 else reply.status)

    def steps(self) -> None:
        self.at("connexion")
        form = self.page(self.login_path)
        landing = self.submit(
            self.login_path,
            {
                "csrfmiddlewaretoken": self.token(form),
                "username": self.role.username,
                "password": self.values[LOGIN_VARIABLE],
            },
        )
        self.done()
        if self.role.totp_variable and not settings.PREPROD:
            self.at("code")
            if urlsplit(landing).path != self.code_path:
                raise StepFailed(MISSING)  # aucun code demandé : second facteur absent
            token = self.token(self.page(self.code_path))
            self.submit(self.code_path, {"csrfmiddlewaretoken": token, "code": self.code()})
            self.done()
        self.at("accueil")
        home = self.page(self.home_path)
        self.done()
        self.at("menu")
        visited = [home, *(self.page(path) for path in self.menu_paths(home))]
        self.done()
        self.at("ressources")
        self.resources(visited)
        self.done()
        if self.role.writes:
            self.write_request()
        if self.role.refused:
            self.at("refus")
            reply = self.client.send("GET", reverse(self.role.refused))
            if reply.status != 403:
                raise StepFailed(reply.status)
            self.done()
        self.at("deconnexion")
        home = self.page(self.home_path)
        self.submit(self.logout_path, {"csrfmiddlewaretoken": self.token(home, self.logout_path)})
        after = self.client.send("GET", self.home_path)
        if after.status not in REDIRECT_CODES or not after.location:
            raise StepFailed(after.status)
        if urlsplit(after.location).path != self.login_path:
            raise StepFailed(after.status)
        self.done()

    def code(self) -> str:
        """Code à usage unique (RFC 6238) de la période en cours ; le premier du contrôle est
        saisi au début d'une nouvelle période, pour ne jamais reprendre un code déjà accepté
        (revue R8). Un seul envoi : jamais de nouvel essai."""
        now = self.run.clock.now()
        step = int(now // PERIOD)
        if self.run.first_code:
            step += 1
            self.run.clock.sleep(step * PERIOD - now)
            self.run.first_code = False
        secret = "".join(self.values[self.role.totp_variable].split()).upper()
        return pyotp.HOTP(secret).at(step)

    def menu_paths(self, home: Response) -> list[str]:
        """Liens de même origine des <nav> de l'accueil (menu, barre du haut, onglets du
        téléphone, ceux de la page) : ni téléphone, ni courriel, ni ancre, ni déconnexion ;
        chacun une seule fois. Aucun lien : la page n'a plus de menu lisible."""
        paths = []
        for href in home.html.nav_links:
            scheme = urlsplit(href.strip()).scheme.lower()
            if href.strip().startswith("#") or scheme not in {"", "http", "https"}:
                continue
            path = self.client.local_path(href, urlsplit(home.path).path)
            if path and urlsplit(path).path != self.logout_path and path not in paths:
                paths.append(path)
        if not paths:
            raise StepFailed(MISSING)
        return paths

    def resources(self, pages: list[Response]) -> None:
        """Feuilles de style et scripts des pages visitées, chacun une seule fois."""
        seen = []
        for page in pages:
            for src in page.html.resources:
                path = self.client.local_path(src, urlsplit(page.path).path)
                if path and path not in seen:
                    seen.append(path)
        if not seen:
            raise StepFailed(MISSING)
        for path in seen:
            reply = self.client.get(path)
            if reply.status != 200:
                raise StepFailed(reply.status)

    def write_request(self) -> None:
        """Bureau : demande fictive écrite (un seul envoi), puis sa page relue."""
        self.at("ecriture")
        create = reverse("interventions:create")
        form = self.page(create)
        marker = secrets.token_hex(8)
        data = {
            **DEMO_REQUEST,
            "csrfmiddlewaretoken": self.token(form, create),
            "description": f"Demande fictive des parcours essentiels, repère {marker}.",
        }
        written = self.submit(create, data)
        self.done()
        self.at("relecture")
        if marker not in self.page(written).body:
            raise StepFailed(MISSING)
        self.done()


def run(base_url: str, values: dict[str, str], *, write, host: str | None = None) -> bool:
    """Parcours de chaque rôle, dans l'ordre ; faux au premier échec (déjà écrit)."""
    shared = Run(write=write, clock=CLOCK)
    return all(Journey(role, Client(base_url, host), values, shared).go() for role in ROLES)
