"""Pages de Fildeau dans le vrai Safari d'iOS (simulateur d'Xcode), mesurées dans la page.

Outil de la passe d'affichage au téléphone (D-350), lancé par .github/workflows/ios-safari.yml
sur un exécuteur macOS de GitHub Actions : jamais contre le dev partagé, seulement contre le
serveur jetable du workflow, avec les comptes et données fictifs de ``seed_demo`` et des
commandes qui la suivent. Le mot de passe des comptes fictifs (FILDEAU_DEMO_PASSWORD) est tiré
au hasard par le workflow et n'est jamais écrit.

    safari.py device "iPhone 17 Pro Max"   simulateur prêt (français, barre d'état fixe)
    safari.py logo                         logo et nom d'entreprise fictifs, sur une ligne
    safari.py seed-subcontractor           sous-traitant fictif, second facteur, deux étapes
    safari.py run --out DOSSIER            inventaire, puis chaque page dans Safari

Les parcours avec de vrais gestes (menu, clavier, sélecteurs, erreurs) : parcours.py.

« run » : chaque rôle se connecte et suit les liens (une adresse par route et par jeu de
paramètres). Safari ouvre ensuite http://localhost:8080, un relais vers gunicorn qui ajoute à
chaque page la sonde probe.js (même origine : la CSP l'accepte) et retire « Secure » des cookies
(http://localhost). La sonde mesure la page dans le moteur d'iOS et demande des captures de
l'écran (haut, titre juste sous la barre d'état, milieu écran par écran, bas), prises par
``xcrun simctl io``. Avant la première page, Safari défile une page longue : sa bulle d'aide
(« Afficher les signets… ») se ferme et ne couvre plus le bas des captures.
"""

import argparse
import http.client
import io
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from collections import Counter
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PROBE = HERE / "probe.js"
APP = ("127.0.0.1", 8000)
PORT = 8080
ORIGIN = f"http://localhost:{PORT}"
ROLES = ("direction.demo", "bureau.demo", "technicien.demo", "soustraitant.demo")
# Sous-traitant fictif (lot F11) : second facteur dès la première connexion (D-307), secret
# tiré au hasard par le workflow et masqué, jamais écrit ; codes calculés ici.
SUBCONTRACTOR = "soustraitant.demo"
TOTP_VARIABLES = {SUBCONTRACTOR: "FILDEAU_DEMO_TOTP_SOUSTRAITANT"}
SKIP = ("/static/", "/media/", "/deconnexion", "/__ios/")
MAX_FETCH = 500
MAX_PAGES = 170
STALL = 45  # secondes sans nouvelle de la sonde : la page suivante
# Premier démarrage de Safari dans un simulateur neuf : plus de 45 s avant son premier message.
START = 240
LOGIN_TRIES = 3  # une connexion sans réponse est refaite : elle porte toutes les pages du rôle
ENOUGH = 0.9  # part des pages à mesurer en dessous de laquelle le contrôle échoue
RESUME = "/__ios/resume"
TOKEN = re.compile(r'name="csrfmiddlewaretoken" value="([^"]+)"')
TAG = b'<script src="/__ios/probe.js" defer></script>'
# En-têtes propres à une connexion, jamais relayés ; sans Accept-Encoding, gunicorn répond en
# clair et la sonde s'ajoute au HTML.
HOP = {
    "accept-encoding",
    "connection",
    "content-length",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
}
# Pages des six captures de JP (21.12.2026), mesurées en premier : congé, absence, horaires,
# fermetures, suivi, planning du jour.
FIRST = (
    "staff:my_leave_new",
    "planning:absences",
    "working_hours",
    "staff:holidays",
    "billing:tracking",
    "planning:day",
)
# Captures d'une page : le haut, le titre sous la barre d'état, le milieu écran par écran
# (« milieu-1 » à « milieu-8 »), le bas.
SHOT_NAME = re.compile(r"haut|titre|bas|milieu-[1-8]")
CHECKS = (
    "spill",
    "misaligned",
    "orphans",
    "stuck",
    "inputs",
    "small",
    "wide",
    "cut",
    "under",
    "overlap",
    "broken",
)


def tool(*command: str, check: bool = True) -> subprocess.CompletedProcess:
    """Outil fixe de l'exécuteur macOS (xcrun, sips, safaridriver), jamais une entrée de page."""
    return subprocess.run(  # noqa: S603
        list(command), check=check, capture_output=True, text=True, timeout=600
    )


def xcrun(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return tool("xcrun", *args, check=check)


# ---------------------------------------------------------------- simulateur


def device(name: str) -> None:
    """Le simulateur demandé, sur le dernier iOS installé : créé au besoin, démarré en français
    de Suisse, barre d'état figée (9:41, batterie pleine) pour des captures comparables."""
    listing = json.loads(xcrun("simctl", "list", "-j").stdout)
    runtimes = sorted(
        (
            runtime
            for runtime in listing["runtimes"]
            if runtime.get("isAvailable") and ".SimRuntime.iOS-" in runtime["identifier"]
        ),
        key=lambda runtime: tuple(int(part) for part in runtime["version"].split(".")),
    )
    if not runtimes:
        raise SystemExit("aucun iOS dans le simulateur")
    runtime = runtimes[-1]
    found = [
        item
        for item in listing["devices"].get(runtime["identifier"], [])
        if item["name"] == name and item.get("isAvailable", True)
    ]
    if found:
        udid = found[0]["udid"]
    else:
        kinds = [kind for kind in listing["devicetypes"] if kind["name"] == name]
        if not kinds:
            raise SystemExit(f"modèle inconnu du simulateur : {name}")
        created = xcrun("simctl", "create", name, kinds[0]["identifier"], runtime["identifier"])
        udid = created.stdout.strip()
    xcrun("simctl", "boot", udid, check=False)  # déjà démarré : sans effet
    xcrun("simctl", "bootstatus", udid, "-b")
    for key, kind, value in (
        ("AppleLanguages", "-array", "fr-CH"),
        ("AppleLocale", "-string", "fr_CH"),
    ):
        xcrun("simctl", "spawn", udid, "defaults", "write", "-g", key, kind, value)
    # Bulles d'aide d'iOS (TipKit) cachées, comme avec l'argument de test
    # « -com.apple.TipKit.HideAllTips 1 » : celle de Safari (« Afficher les signets… ») couvrait
    # le bas de captures.
    for domain in ("-g", "com.apple.mobilesafari"):
        xcrun(
            "simctl", "spawn", udid, "defaults", "write", domain,
            "com.apple.TipKit.HideAllTips", "-bool", "YES", check=False,
        )  # fmt: skip
    xcrun("simctl", "shutdown", udid)
    xcrun("simctl", "boot", udid)
    xcrun("simctl", "bootstatus", udid, "-b")
    xcrun(
        "simctl",
        "status_bar",
        udid,
        "override",
        "--time",
        "9:41",
        "--dataNetwork",
        "wifi",
        "--wifiMode",
        "active",
        "--wifiBars",
        "3",
        "--cellularMode",
        "active",
        "--cellularBars",
        "4",
        "--batteryState",
        "charged",
        "--batteryLevel",
        "100",
    )
    print(f"{name} : iOS {runtime['version']}, {udid}")
    env = os.environ.get("GITHUB_ENV")
    if env:
        with open(env, "a", encoding="utf-8") as handle:
            handle.write(f"IOS_UDID={udid}\nIOS_RUNTIME={runtime['version']}\n")


def screenshot(udid: str, target: Path) -> None:
    """L'écran entier (barre d'état et barres de Safari comprises), en JPEG à mi-résolution."""
    raw = target.with_suffix(".png")
    xcrun("simctl", "io", udid, "screenshot", "--type=png", str(raw))
    tool("sips", "-s", "format", "jpeg", "-s", "formatOptions", "72", "-Z", "1800", str(raw),
         "--out", str(target), check=False)  # fmt: skip
    if target.exists():
        raw.unlink()


# ---------------------------------------------------------------- données fictives


def setup_django() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    sys.path.insert(0, str(ROOT))
    import django

    django.setup()


def logo() -> None:
    """Logo fictif d'une ligne (nom et goutte), aux proportions d'un logo réel téléversé : l'en-tête
    se compare à ce que voient les utilisateurs, jamais avec le logo d'une vraie entreprise."""
    setup_django()
    from django.core.files.base import ContentFile
    from PIL import Image, ImageDraw, ImageFont

    from apps.core.models import SiteSettings

    face = ImageFont.load_default(size=96)
    image = Image.new("RGBA", (820, 130), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.text((10, 108), "EXEMPLE", font=face, fill=(255, 255, 255, 255), anchor="ls")
    x = 10 + draw.textlength("EXEMPLE", font=face) + 34
    draw.polygon([(x + 28, 20), (x + 4, 70), (x + 52, 70)], fill=(16, 132, 255, 255))
    draw.ellipse((x + 2, 46, x + 54, 98), fill=(16, 132, 255, 255))
    image = image.crop(image.getbbox())
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    row, _ = SiteSettings.objects.get_or_create(
        pk=1, defaults={"company_name": "Exemple Sanitaire SA"}
    )
    row.company_name = "Exemple Sanitaire SA"
    row.logo.save("logo-exemple.png", ContentFile(buffer.getvalue()), save=True)
    print(f"logo fictif : {image.width}×{image.height}")


def seed_subcontractor() -> None:
    """Sous-traitant fictif (lot F11) : entreprise, compte, second facteur, deux étapes.

    Mêmes règles que le bureau : rôle « Sous-traitant », fin d'accès dans 60 jours, ajouté par
    bureau.demo à l'équipe de la première étape en cours ou à venir de deux chantiers (le groupe
    du chantier suit). Mot de passe des comptes fictifs ; secret du second facteur donné par le
    workflow, jamais écrit.
    """
    setup_django()
    from datetime import timedelta

    from django.core.exceptions import ValidationError
    from django.db import transaction
    from django.utils import timezone

    from apps.accounts import two_factor
    from apps.accounts.models import Company, Role, User
    from apps.subcontractors.services import open_steps
    from apps.worksites.services import update_step

    secret = two_factor.demo_secret(os.environ.get(TOTP_VARIABLES[SUBCONTRACTOR], ""))
    if secret is None:
        raise SystemExit(f"{TOTP_VARIABLES[SUBCONTRACTOR]} : secret en base 32 attendu")
    office = User.objects.get(username="bureau.demo")
    today = timezone.localdate()
    firm = Company.objects.for_name("Exemple Carrelage SA", "Carrelage", actor=office)
    person, _ = User.objects.get_or_create(
        username=SUBCONTRACTOR,
        defaults={
            "role": Role.SOUS_TRAITANT,
            "first_name": "Démo",
            "last_name": "Sous-traitant",
            "company": firm,
            "access_ends_on": today + timedelta(days=60),
        },
    )
    person.must_change_password = False
    person.is_active = True
    person.set_password(os.environ["FILDEAU_DEMO_PASSWORD"])
    person.save()
    two_factor.enroll_demo(person, secret)
    added, seen = 0, set()
    steps = open_steps().filter(end_date__gte=today, done_at__isnull=True)
    for step in steps.order_by("start_date", "pk"):
        if added >= 2 or step.worksite_id in seen:
            continue
        seen.add(step.worksite_id)
        try:
            # Hors d'une requête, personne n'ouvre la transaction que le verrou du chantier exige.
            with transaction.atomic():
                update_step(step, actor=office, team=[*step.team.all(), person])
        except ValidationError:
            continue  # chantier facturé : ses étapes ne changent plus (D-224)
        added += 1
    print(f"{SUBCONTRACTOR} : {added} étapes, second facteur actif")


# ---------------------------------------------------------------- inventaire


class Client:
    """Client HTTP minimal vers gunicorn : cookies tenus à la main (« Secure » compris)."""

    def __init__(self) -> None:
        self.cookies: dict[str, str] = {}

    def send(self, method: str, target: str, body: str | None = None, headers=None):
        connection = http.client.HTTPConnection(*APP, timeout=120)
        head = {"Host": "localhost", **(headers or {})}
        if self.cookies:
            head["Cookie"] = "; ".join(f"{key}={value}" for key, value in self.cookies.items())
        try:
            connection.request(method, target, body=body, headers=head)
            response = connection.getresponse()
            data = response.read()
        finally:
            connection.close()
        for key, value in response.getheaders():
            if key.lower() == "set-cookie":
                name, _, rest = value.partition("=")
                self.cookies[name.strip()] = rest.split(";", 1)[0]
        return response.status, {key.lower(): value for key, value in response.getheaders()}, data

    def get(self, target: str):
        status, headers, data = 0, {}, b""
        for _ in range(6):
            status, headers, data = self.send("GET", target)
            location = headers.get("location")
            if status in (301, 302, 303, 307, 308) and location:
                parts = urlsplit(urljoin("http://localhost" + target, location))
                target = parts.path + (f"?{parts.query}" if parts.query else "")
                continue
            break
        return target, status, headers, data


class Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[str] = []
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and attrs.get("href"):
            self.hrefs.append(attrs["href"])
        self._in_title = tag == "title"

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


_PERIODS: dict[str, int] = {}


def totp_code(username: str) -> str | None:
    """Code à 6 chiffres d'un compte fictif à second facteur, sinon ``None``.

    Le serveur refuse une période déjà acceptée et accepte la suivante (VALID_WINDOW = 1) :
    une seconde connexion dans la même période prend la suivante, ou attend.
    """
    secret = os.environ.get(TOTP_VARIABLES.get(username, ""), "")
    if not secret:
        return None
    import pyotp

    period = int(time.time() // 30)
    last = _PERIODS.get(username, -1)
    if period <= last:
        period = last + 1
        if period > int(time.time() // 30) + 1:
            time.sleep(30 - time.time() % 30 + 1)
            period = int(time.time() // 30)
    _PERIODS[username] = period
    return pyotp.TOTP(secret).at(period * 30)


def _post_form(client: Client, target: str, values: dict) -> tuple[int, dict]:
    _, _, _, page = client.get(target)
    found = TOKEN.search(page.decode("utf-8", "replace"))
    if not found:
        raise SystemExit(f"formulaire sans jeton ({target})")
    body = urlencode({"csrfmiddlewaretoken": found.group(1), **values})
    status, headers, _ = client.send(
        "POST", target, body, {"Content-Type": "application/x-www-form-urlencoded"}
    )
    return status, headers


def sign_in(client: Client, username: str, password: str) -> str:
    _, _, _, page = client.get("/connexion/")
    found = TOKEN.search(page.decode("utf-8", "replace"))
    if not found:
        raise SystemExit("page de connexion sans jeton")
    body = urlencode(
        {
            "csrfmiddlewaretoken": found.group(1),
            "username": username,
            "password": password,
            "next": "",
        }
    )
    status, headers, _ = client.send(
        "POST", "/connexion/", body, {"Content-Type": "application/x-www-form-urlencoded"}
    )
    if status != 302:
        raise SystemExit(f"connexion refusée pour {username} ({status})")
    where = urlsplit(headers["location"]).path
    if where.startswith("/connexion/code/"):
        code = totp_code(username)
        if code is None:
            raise SystemExit(f"second facteur demandé pour {username}, sans secret fictif")
        status, headers = _post_form(client, "/connexion/code/", {"code": code})
        if status != 302:
            raise SystemExit(f"code refusé pour {username} ({status})")
        where = urlsplit(headers["location"]).path
    return where


def crawl(role: str, password: str) -> list[dict]:
    """Une adresse par route (nom Django) et par jeu de paramètres, en suivant les liens."""
    from django.urls import Resolver404, resolve

    def key_of(url: str):
        parts = urlsplit(url)
        try:
            match = resolve(parts.path)
        except Resolver404:
            return None
        return match.view_name, tuple(sorted({name for name, _ in parse_qsl(parts.query)}))

    client = Client()
    queue = [sign_in(client, role, password)]
    seen: set[str] = set()
    pages: dict = {}
    fetched = 0
    while queue and fetched < MAX_FETCH and len(pages) < MAX_PAGES * 2:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        key = key_of(url)
        if key is None or key in pages:
            continue
        final, status, headers, data = client.get(url)
        fetched += 1
        if final.startswith("/connexion/"):
            raise SystemExit(f"session perdue ({role}, {url})")
        if status != 200 or "text/html" not in headers.get("content-type", ""):
            pages[key] = None  # téléchargement, refus ou absence : pas une page à mesurer
            continue
        parser = Links()
        parser.feed(data.decode("utf-8", "replace"))
        pages[key] = {
            "role": role,
            "name": key[0],
            "params": list(key[1]),
            "url": url,
            "title": " ".join(parser.title.split())[:80],
        }
        for href in parser.hrefs:
            parts = urlsplit(urljoin("http://localhost" + url, href))
            if parts.scheme != "http" or parts.netloc != "localhost":
                continue
            if parts.path.startswith(SKIP):
                continue
            target = parts.path + (f"?{parts.query}" if parts.query else "")
            if target not in seen:
                queue.append(target)
    found = sorted((page for page in pages.values() if page), key=lambda page: page["name"])
    print(f"{role} : {len(found)} pages ({fetched} lues)")
    return found[:MAX_PAGES]


# ---------------------------------------------------------------- parcours dans Safari


class Run:
    """Le parcours de Safari, tâche par tâche : se connecter, puis mesurer chaque page."""

    def __init__(self, tasks: list[dict], udid: str, out: Path, password: str) -> None:
        self.tasks = tasks
        self.index = 0
        self.udid = udid
        self.out = out
        self.password = password
        self.lock = threading.Lock()
        self.fresh = False  # session retirée des requêtes jusqu'à la prochaine connexion
        self.finished = threading.Event()
        self.beat = self.started = time.monotonic()
        self.heard = False  # la sonde a déjà parlé
        self.stalls = 0
        self.environments: dict[str, dict] = {}
        self.reported = 0

    def current(self) -> dict | None:
        return self.tasks[self.index] if self.index < len(self.tasks) else None

    def advance(self) -> None:
        self.index += 1

    def hear(self) -> None:
        """La sonde a parlé (verrou déjà pris) : le compte à rebours repart."""
        self.beat = time.monotonic()
        if not self.heard:
            self.heard = True
            print(f"première réponse de Safari : {self.beat - self.started:.0f} s", flush=True)

    def silent(self) -> bool:
        """La sonde se tait trop longtemps ; le premier démarrage a sa propre limite."""
        return time.monotonic() - self.beat > (STALL if self.heard else START)

    def skip_role(self, role: str, reason: str) -> None:
        while (task := self.current()) is not None and task["role"] == role:
            task.setdefault("state", "failed")
            task.setdefault("error", reason)
            self.advance()

    def step(self, payload: dict) -> dict:
        with self.lock:
            self.hear()
            parts = urlsplit(payload.get("href", ""))
            here = parts.path + (f"?{parts.query}" if parts.query else "")
            for _ in range(len(self.tasks) + 2):
                task = self.current()
                if task is None:
                    self.finished.set()
                    return {"do": "done"}
                action = self.decide(task, here, payload)
                if action is not None:
                    return action
            return {"do": "wait"}

    def decide(self, task: dict, here: str, payload: dict) -> dict | None:
        state = task.get("state")
        # La page de reprise n'est jamais mesurée : elle renvoie à la page en cours, même deux fois.
        resumed = here == RESUME and state == "going"
        if task["kind"] == "login":
            if state is None or resumed:
                task["state"] = "going"
                self.fresh = True
                return {"do": "go", "url": "/connexion/"}
            if state == "going" and here.startswith("/connexion/") and not payload.get("error"):
                task["state"] = "sent"
                return {"do": "login", "username": task["role"], "password": self.password}
            if state == "sent" and here.startswith("/connexion/code/"):
                code = totp_code(task["role"])
                if code is not None and not payload.get("error"):
                    task["state"] = "code"
                    return {"do": "code", "code": code}
            if state in ("sent", "code") and not here.startswith("/connexion/"):
                task["state"] = "done"
                self.advance()
                return None
            task["state"] = "failed"
            task["error"] = payload.get("error") or f"connexion impossible ({here})"
            self.advance()
            self.skip_role(task["role"], "connexion impossible")
            return None
        if state is None or resumed:
            task["state"] = "going"
            return {"do": "go", "url": task["url"]}
        if state == "going":
            task["state"] = "measuring"
            task["final"] = here
            first = task["role"] not in self.environments
            if first:
                self.environments[task["role"]] = {}
            return {"do": "measure", "id": task["id"], "env": first}
        if state == "measuring":
            task["state"] = "failed"
            task["error"] = "page quittée pendant la mesure"
        self.advance()
        return None

    def report(self, payload: dict) -> dict:
        with self.lock:
            self.hear()
            self.stalls = 0
            task = next((task for task in self.tasks if task["id"] == payload.get("id")), None)
            if task is None or task.get("state") != "measuring":
                return {"ok": False}
            data = payload.get("data") or {}
            if data.get("env"):
                self.environments[task["role"]] = data.pop("env")
            task.update(
                state="reported",
                data=data,
                error=payload.get("error") or "",
                shots=payload.get("shots") or [],
            )
            self.reported += 1
            line = " ".join(f"{key}={len(data.get(key) or [])}" for key in CHECKS[:5])
            print(f"[{task['id']}] {task['role']} {task['name']} {line}", flush=True)
            if self.reported % 15 == 0:
                self.save()
            return {"ok": True}

    def shot(self, payload: dict) -> dict:
        if payload.get("id") == "echauffement":
            # Après l'échauffement (bulle d'aide de Safari fermée) : la preuve à l'écran.
            with self.lock:
                self.hear()
            screenshot(self.udid, self.out / "captures" / "000-apres-echauffement.jpg")
            with self.lock:
                self.beat = time.monotonic()
            return {"ok": True}
        with self.lock:
            self.hear()
            task = next((task for task in self.tasks if task["id"] == payload.get("id")), None)
        if task is None:
            return {"ok": False}
        name = str(payload.get("name"))
        name = name if SHOT_NAME.fullmatch(name) else "ecran"
        screenshot(self.udid, self.out / "captures" / f"{task['slug']}-{name}.jpg")
        with self.lock:
            self.beat = time.monotonic()
        return {"ok": True}

    def stalled(self) -> None:
        """Silence trop long : la page échoue et Safari reprend à la suivante ; une connexion, qui
        porte toutes les pages du rôle, est refaite avant d'être abandonnée."""
        with self.lock:
            task = self.current()
            if task is not None:
                task["tries"] = task.get("tries", 0) + 1
                if task["kind"] == "login" and task["tries"] < LOGIN_TRIES:
                    task.pop("state", None)
                else:
                    task["state"] = "failed"
                    task["error"] = task.get("error") or "délai dépassé"
                    self.advance()
                    if task["kind"] == "login":
                        self.skip_role(task["role"], "connexion impossible")
            self.stalls += 1
            self.beat = time.monotonic()

    def save(self) -> None:
        document = {
            "device": os.environ.get("IOS_DEVICE", ""),
            "runtime": os.environ.get("IOS_RUNTIME", ""),
            "environments": self.environments,
            "tasks": self.tasks,
        }
        (self.out / "report.json").write_text(
            json.dumps(document, ensure_ascii=False, indent=1), encoding="utf-8"
        )


class Relay(BaseHTTPRequestHandler):
    """Relais de Safari vers gunicorn : la sonde dans chaque page, « Secure » hors des cookies."""

    protocol_version = "HTTP/1.1"
    server_version = "relais"

    def log_message(self, format, *args):
        return

    def do_GET(self):
        self.dispatch()

    def do_HEAD(self):
        self.dispatch()

    def do_POST(self):
        self.dispatch()

    def dispatch(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        if self.path.startswith("/__ios/"):
            self.local(body)
        else:
            self.relay(body)

    def reply(self, status: int, data: bytes, kind: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def local(self, body: bytes) -> None:
        run: Run = self.server.run
        path = urlsplit(self.path).path
        if path == "/__ios/probe.js":
            self.reply(200, PROBE.read_bytes(), "text/javascript; charset=utf-8")
            return
        if path == RESUME:
            page = (
                b"<!doctype html><html lang=fr><meta charset=utf-8>"
                b"<meta name=viewport content='width=device-width, initial-scale=1'>"
                b"<title>Reprise</title>" + TAG + b"<p>Reprise du parcours</p>"
                # Page longue : la sonde la fait défiler une fois (bulle d'aide de Safari).
                b"<div style='height:250vh'></div><p>Fin</p></html>"
            )
            self.reply(200, page, "text/html; charset=utf-8")
            return
        try:
            payload = json.loads(body or b"{}")
        except ValueError:
            payload = {}
        if path == "/__ios/step":
            result = run.step(payload)
        elif path == "/__ios/report":
            result = run.report(payload)
        elif path == "/__ios/shot":
            result = run.shot(payload)
        else:
            self.reply(404, b"{}", "application/json")
            return
        self.reply(200, json.dumps(result).encode(), "application/json")

    def relay(self, body: bytes) -> None:
        run: Run = self.server.run
        headers = {}
        for key, value in self.headers.items():
            if key.lower() in HOP:
                continue
            if key.lower() == "cookie" and run.fresh:
                kept = [
                    part
                    for part in value.split(";")
                    if part.strip() and not part.strip().startswith("sessionid=")
                ]
                if not kept:
                    continue
                value = ";".join(kept)
            headers[key] = value
        connection = http.client.HTTPConnection(*APP, timeout=120)
        try:
            connection.request(self.command, self.path, body=body or None, headers=headers)
            response = connection.getresponse()
            data = response.read()
        except OSError as failure:
            print(f"relais : {self.command} {urlsplit(self.path).path} : {failure}", flush=True)
            self.reply(502, b"relais indisponible", "text/plain; charset=utf-8")
            return
        finally:
            connection.close()
        kept_headers = []
        html = False
        for key, value in response.getheaders():
            low = key.lower()
            if low in HOP:
                continue
            if low == "set-cookie":
                value = re.sub(r";\s*secure(?=\s*(;|$))", "", value, flags=re.IGNORECASE)
                if value.startswith("sessionid="):
                    run.fresh = False
            if low == "content-type" and value.startswith("text/html"):
                html = True
            kept_headers.append((key, value))
        if html:
            data = data.replace(b"</head>", TAG + b"</head>", 1)
        self.send_response(response.status, response.reason)
        for key, value in kept_headers:
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)


class Relay6(ThreadingHTTPServer):
    address_family = socket.AF_INET6


def plan(inventory: dict[str, list[dict]], only: list[str]) -> list[dict]:
    """Une connexion par rôle, puis ses pages : celles des captures de JP d'abord (FIRST)."""
    tasks: list[dict] = []
    for role, pages in inventory.items():
        chosen = [page for page in pages if not only or any(part in page["name"] for part in only)]
        chosen.sort(key=lambda page: page["name"] not in FIRST)
        if not chosen:
            continue
        tasks.append({"kind": "login", "role": role, "id": f"{role}-login"})
        for page in chosen:
            number = len(tasks)
            slug = re.sub(r"[^a-z0-9]+", "-", f"{role.split('.')[0]} {page['name']}")
            tasks.append(
                {
                    **page,
                    "kind": "visit",
                    "id": f"t{number:03d}",
                    "slug": f"{number:03d}-{slug.strip('-')}",
                }
            )
    return tasks


def serve(state: Run) -> list[ThreadingHTTPServer]:
    """Le relais sur localhost:8080, en IPv4 et en IPv6 quand l'exécuteur l'a."""
    servers = []
    for server_class, host in ((ThreadingHTTPServer, "127.0.0.1"), (Relay6, "::1")):
        try:
            server = server_class((host, PORT), Relay)
        except OSError as failure:  # pas d'IPv6 : Safari prend alors 127.0.0.1
            print(f"relais sur {host} impossible : {failure}")
            continue
        server.run = state
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
    return servers


def run(out: Path) -> None:
    setup_django()
    password = os.environ["FILDEAU_DEMO_PASSWORD"]
    udid = os.environ["IOS_UDID"]
    only = [part.strip() for part in os.environ.get("IOS_ONLY", "").split(",") if part.strip()]
    roles = [r.strip() for r in (os.environ.get("IOS_ROLES") or ",".join(ROLES)).split(",")]
    roles = [role for role in roles if role]
    (out / "captures").mkdir(parents=True, exist_ok=True)
    inventory = {role: crawl(role, password) for role in roles}
    (out / "inventory.json").write_text(
        json.dumps(inventory, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    tasks = plan(inventory, only)
    visits = sum(task["kind"] == "visit" for task in tasks)
    print(f"{visits} pages à mesurer dans Safari", flush=True)
    state = Run(tasks, udid, out, password)
    servers = serve(state)
    # Premier lancement de Safari : un écran pour le journal, puis le parcours.
    xcrun(
        "simctl", "launch", udid, "com.apple.mobilesafari",
        "-com.apple.TipKit.HideAllTips", "1", check=False,
    )  # fmt: skip
    time.sleep(6)
    screenshot(udid, out / "captures" / "000-safari-au-lancement.jpg")
    # Un échec du simulateur ici n'arrête rien : la boucle ci-dessous renvoie l'adresse, et une
    # course qui n'a presque rien mesuré échoue toujours à la fin.
    opened = xcrun("simctl", "openurl", udid, f"{ORIGIN}{RESUME}", check=False)
    state.beat = time.monotonic()
    result = "ouvert" if opened.returncode == 0 else f"pas ouvert (code {opened.returncode})"
    waited = state.beat - state.started
    print(f"Safari {result} sur la page de reprise : {waited:.0f} s", flush=True)
    deadline = time.monotonic() + float(os.environ.get("IOS_MINUTES", "50")) * 60
    while not state.finished.wait(5):
        if time.monotonic() > deadline:
            print("durée maximale atteinte", flush=True)
            break
        if state.silent():
            task = state.current()
            print(f"sans nouvelle de Safari : {task and task.get('id')}", flush=True)
            screenshot(udid, out / "captures" / f"zz-bloque-{int(time.time())}.jpg")
            if state.stalls >= 8:
                print("Safari ne répond plus : arrêt", flush=True)
                break
            state.stalled()
            if state.current() is None:
                break
            xcrun("simctl", "openurl", udid, f"{ORIGIN}{RESUME}", check=False)
    for server in servers:
        server.shutdown()
    state.save()
    summarize(state, out)
    visits = [task for task in state.tasks if task["kind"] == "visit"]
    missing = sum(task.get("state") != "reported" for task in visits)
    if not visits or missing > len(visits) * (1 - ENOUGH):
        # Une course qui n'a presque rien mesuré ne doit jamais passer pour réussie.
        raise SystemExit(f"contrôle incomplet : {missing} pages sans mesure sur {len(visits)}")


def summarize(state: Run, out: Path) -> None:
    """Résumé du run (GitHub) : pages, constats par contrôle, champs de date, d'heure et menus."""
    visits = [task for task in state.tasks if task["kind"] == "visit"]
    measured = [task for task in visits if task.get("state") == "reported"]
    phone, system = os.environ.get("IOS_DEVICE", ""), os.environ.get("IOS_RUNTIME", "")
    lines = [
        f"## Safari d'iOS : {phone} (iOS {system})",
        "",
        f"{len(measured)} pages mesurées sur {len(visits)}.",
        "",
    ]
    for role, env in state.environments.items():
        if env:
            lines.append(
                f"- {role} : fenêtre {env.get('inner')}, zones sûres {env.get('insets')}, "
                f"densité {env.get('dpr')}, langue {env.get('lang')}"
            )
    lines += ["", "| Contrôle | Pages | Constats |", "|---|---|---|"]
    signatures: Counter = Counter()
    for check in CHECKS:
        pages = [task for task in measured if task["data"].get(check)]
        total = sum(len(task["data"][check]) for task in pages)
        lines.append(f"| {check} | {len(pages)} | {total} |")
        for task in pages:
            for item in task["data"][check]:
                signatures[f"{check} {item.split('«')[0].split(' +')[0].strip()}"] += 1
    lines += ["", "### Constats les plus fréquents", ""]
    lines += [f"- {count} × `{name}`" for name, count in signatures.most_common(40)]
    natives: dict[tuple, set] = {}
    for task in measured:
        for control in task["data"].get("controls") or []:
            if control["kind"] in ("date", "time", "datetime-local", "month", "select"):
                key = (
                    control["kind"],
                    control["w"],
                    control["h"],
                    control["box"],
                    control["over"],
                    control["overFrame"],
                )
                natives.setdefault(key, set()).add(task["name"])
    lines += [
        "",
        "### Champs natifs (date, heure, menus déroulants)",
        "",
        "| Sorte | Largeur | Hauteur | Boîte | Dépasse son parent | Dépasse son cadre | Pages |",
        "|---|---|---|---|---|---|---|",
    ]
    for key, names in sorted(natives.items(), key=lambda item: (item[0][0], -item[0][4])):
        shown = ", ".join(sorted(names)[:4]) + (" …" if len(names) > 4 else "")
        lines.append("| " + " | ".join(str(value) for value in key) + f" | {shown} |")
    failed = [task for task in state.tasks if task.get("state") == "failed"]
    if failed:
        lines += ["", "### Échecs", ""]
        lines += [
            f"- {task['id']} {task.get('name', task['role'])} : {task['error']}" for task in failed
        ]
    (out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:12]))


# ---------------------------------------------------------------- commandes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("device").add_argument("name")
    sub.add_parser("logo")
    sub.add_parser("seed-subcontractor")
    sub.add_parser("run").add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "device":
        device(args.name)
    elif args.command == "logo":
        logo()
    elif args.command == "seed-subcontractor":
        seed_subcontractor()
    else:
        run(args.out)


if __name__ == "__main__":
    main()
