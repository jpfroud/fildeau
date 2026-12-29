"""Parcours dans le vrai Safari d'iOS, avec de vrais gestes (passe d'affichage, D-350, partie D).

safaridriver pilote Safari dans le simulateur du workflow .github/workflows/ios-safari.yml : pour
chaque rôle, des pages de son travail quotidien, et sur chacune des gestes qui montrent ce que
la simple ouverture d'une page ne montre pas : le menu ☰ ouvert, le clavier sur un champ, le
sélecteur de date ou d'heure et la liste d'un menu déroulant d'iOS, le formulaire envoyé vide
(les erreurs), le bas de la page. Après chaque geste, l'écran entier est capturé (``simctl``) et
la page mesurée par la sonde (probe.js, ``window.__iosMeasure``).

Comme ``safari.py run`` : serveur jetable, comptes et données fictifs, mot de passe tiré au
hasard par le workflow et jamais écrit ; la connexion passe par fetch (aucune feuille « Enregistrer
le mot de passe » de Safari sur les captures suivantes).

    parcours.py --out DOSSIER
"""

import argparse
import http.client
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import safari  # noqa: E402  (relais, captures, inventaire)

ELEMENT = "element-6066-11e4-a52e-4f735466cecf"
# Un envoi qui efface ou refuse quelque chose n'est jamais fait, même vide.
DESTRUCTIVE = re.compile(r"supprim|retir|annul|refus|archiv|déconnect|effac|révoqu", re.IGNORECASE)
TEXT = (
    "input:not([type]), input[type=text], input[type=search], input[type=email], "
    "input[type=tel], input[type=number], input[type=url], input[type=password], textarea"
)

# Pages du travail quotidien de chaque rôle (noms de routes de l'inventaire) et gestes.
SCENES = {
    "technicien.demo": [
        ("home", ("menu", "bas")),
        ("field:detail", ("haut", "bas")),
        ("field:visit", ("clavier", "erreurs", "bas")),
        ("field:report", ("clavier", "bas")),
        ("field:hours", ("clavier", "heure", "erreurs")),
        ("field:material", ("clavier", "erreurs")),
        ("staff:my_leave_new", ("date", "erreurs")),
        ("staff:my_documents", ("haut",)),
        ("staff:my_payslips", ("haut",)),
        ("timesheets:mine", ("haut", "bas")),
        ("timesheets:my_request_new", ("date", "liste", "erreurs")),
        ("stock:take", ("clavier", "liste", "erreurs")),
        ("worksites:detail", ("haut", "bas")),
        ("worksites:observation_add", ("clavier", "erreurs")),
        ("notifications:list", ("haut",)),
    ],
    "bureau.demo": [
        ("home", ("menu", "bas")),
        ("search", ("clavier",)),
        ("intake:inbox", ("haut", "clavier")),
        ("interventions:create", ("clavier", "liste", "erreurs", "bas")),
        ("interventions:plan", ("date", "liste", "erreurs")),
        ("planning:week", ("haut", "bas")),
        ("planning:absences", ("date", "liste", "erreurs")),
        ("billing:tracking", ("filtres", "liste", "date")),
        ("billing:to_invoice", ("clavier", "bas")),
        ("worksites:create", ("clavier", "date", "erreurs")),
        ("worksites:step_add", ("date", "erreurs")),
        ("documents:add", ("liste", "erreurs")),
        ("staff:payslips", ("liste", "erreurs")),
        ("directory:index", ("clavier",)),
        ("stock:article_new", ("clavier", "erreurs")),
        ("chat:create", ("clavier", "erreurs")),
    ],
    "direction.demo": [
        ("home", ("menu", "bas")),
        ("staff:leave", ("haut", "bas")),
        ("staff:leave_add", ("date", "liste", "erreurs")),
        ("staff:documents", ("haut", "erreurs")),
        ("staff:departure", ("date", "erreurs")),
        ("timesheets:requests", ("haut",)),
        ("timesheets:overtime_add", ("date", "heure", "erreurs")),
        ("site_settings", ("clavier", "erreurs")),
        ("working_hours", ("heure", "erreurs")),
        ("staff:holidays", ("date", "liste", "erreurs")),
        ("hourly_cost:settings", ("clavier", "erreurs")),
        ("staff:new", ("clavier", "date", "liste", "erreurs")),
        ("subcontractors:create", ("clavier", "date", "erreurs")),
    ],
    "soustraitant.demo": [
        ("subcontractors:home", ("menu", "bas")),
        ("worksites:detail", ("haut", "bas")),
        ("worksites:photo_add", ("haut", "erreurs")),
        ("worksites:observation_add", ("clavier", "erreurs")),
        ("chat:conversation", ("clavier",)),
        ("notifications:list", ("haut",)),
    ],
}

# Code du second facteur (sous-traitant fictif), envoyé comme le mot de passe.
CODE = """
const [code, done] = arguments;
const form = document.querySelector('form input[name=code]')?.form;
if (!form) { done('champ du code absent'); return; }
const data = new FormData(form);
data.set('code', code);
fetch(form.getAttribute('action') || location.pathname, {
  method: 'POST', body: new URLSearchParams(data), credentials: 'same-origin', redirect: 'follow',
}).then((response) => {
  const url = new URL(response.redirected ? response.url : location.href);
  done(url.pathname + url.search);
}, (failure) => done(String(failure)));
"""

LOGIN = """
const [username, password, done] = arguments;
const form = document.querySelector('form input[name=password]')?.form;
if (!form) { done('formulaire absent'); return; }
const data = new FormData(form);
data.set('username', username);
data.set('password', password);
fetch(form.getAttribute('action') || location.pathname, {
  method: 'POST', body: new URLSearchParams(data), credentials: 'same-origin', redirect: 'follow',
}).then((r) => done(r.redirected ? new URL(r.url).pathname : 'refusée'), (e) => done(String(e)));
"""
FIRST_SHOWN = """
const [selector] = arguments;
const shown = (el) => {
  const s = getComputedStyle(el), r = el.getBoundingClientRect();
  return s.display !== 'none' && s.visibility !== 'hidden' && r.width > 0 && r.height > 0;
};
const root = document.querySelector('main') || document.body;
const usable = (el) => shown(el) && !el.readOnly && !el.disabled;
const found = [...root.querySelectorAll(selector)].find(usable);
if (!found) return null;
found.scrollIntoView({block: 'center'});
return found;
"""
MAIN_FORM = """
const root = document.querySelector('main') || document.body;
for (const form of root.querySelectorAll('form')) {
  if ((form.getAttribute('method') || 'get').toLowerCase() !== 'post') continue;
  const submit = form.querySelector(
    'button:not([type=button]):not([type=reset]), input[type=submit]');
  if (!submit) continue;
  const label = (submit.textContent || submit.value || '').trim();
  const fields = form.querySelectorAll('input:not([type=hidden]), select, textarea');
  if (!fields.length) continue;
  return [submit, label];
}
return null;
"""
EMPTY_FORM = """
const [submit] = arguments;
const form = submit.form;
// Sans la vérification du navigateur (bulle native) : le serveur répond avec ses messages.
form.noValidate = true;
const typed = 'input:not([type=hidden]):not([type=checkbox]):not([type=radio]), textarea';
for (const el of form.querySelectorAll(typed)) {
  if (!el.readOnly && !el.disabled) el.value = '';
}
for (const el of form.querySelectorAll('select')) {
  if ([...el.options].some((o) => o.value === '')) el.value = '';
}
window.__iosMark = performance.now();
return true;
"""
# Champ touché : actif ou non, et hauteur cachée par le clavier (fenêtre visible réduite).
KEYBOARD = """
const [el] = arguments;
const vv = window.visualViewport;
return {focus: document.activeElement === el,
        keyboard: vv ? Math.max(0, Math.round(window.innerHeight - vv.height)) : 0};
"""
# Page chargée : nouveau document, ou même document (HTMX) sans requête en cours depuis 3 s.
LOADED = """
return document.readyState === 'complete' && !document.querySelector('.htmx-request')
  && (window.__iosMark === undefined || performance.now() - window.__iosMark > 3000);
"""


class Driver:
    """Client W3C WebDriver minimal de safaridriver (Safari du simulateur)."""

    def __init__(self, udid: str) -> None:
        print(safari.tool("sudo", "safaridriver", "--enable", check=False).stderr[-300:])
        self.server: subprocess.Popen | None = None
        capabilities = {
            "capabilities": {
                "alwaysMatch": {
                    "browserName": "Safari",
                    "platformName": "iOS",
                    "safari:useSimulator": True,
                    "safari:deviceUDID": udid,
                }
            }
        }
        # Safari du simulateur parfois lent pour safaridriver : « The host application never
        # became ready » (Safari resté ouvert après l'étape des pages), « The session timed out
        # while connecting to a Safari instance » (premier lancement). Safari lancé une fois
        # puis fermé avant chaque essai, safaridriver relancé, quatre essais.
        safari.xcrun("simctl", "launch", udid, "com.apple.mobilesafari", check=False)
        time.sleep(10)
        for attempt in range(4):
            safari.xcrun("simctl", "terminate", udid, "com.apple.mobilesafari", check=False)
            self.start()
            time.sleep(3 + 5 * attempt)
            try:
                status, value = self.raw("POST", "/session", capabilities)
            except OSError as failure:  # safaridriver pas encore à l'écoute
                status, value = 0, str(failure)
            if status == 200:
                break
            print(f"safaridriver, essai {attempt + 1} : {status} {str(value)[:200]}", flush=True)
        else:
            self.stop()
            raise SystemExit(f"safaridriver refuse la session : {status} {str(value)[:300]}")
        self.session = value["sessionId"]

    def start(self) -> None:
        self.stop()
        self.server = subprocess.Popen(  # noqa: S603
            ["safaridriver", "-p", "4444"],  # noqa: S607
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        time.sleep(2)

    def stop(self) -> None:
        if self.server is None:
            return
        self.server.terminate()
        try:
            self.server.wait(10)
        except subprocess.TimeoutExpired:
            self.server.kill()
        self.server = None

    def raw(self, method: str, path: str, payload=None):
        # Une connexion par commande : safaridriver ferme une connexion restée sans usage (« Remote
        # end closed connection without response » après une pause), et une connexion rompue
        # n'empêche pas l'essai suivant.
        body = json.dumps(payload) if payload is not None else None
        connection = http.client.HTTPConnection("127.0.0.1", 4444, timeout=300)
        try:
            connection.request(method, path, body, {"Content-Type": "application/json"})
            reply = connection.getresponse()
            data = json.loads(reply.read().decode("utf-8", "replace") or "{}")
        finally:
            connection.close()
        return reply.status, data.get("value")

    def call(self, method: str, path: str, payload=None):
        return self.raw(method, f"/session/{self.session}{path}", payload)

    def go(self, path: str) -> None:
        self.call("POST", "/url", {"url": f"{safari.ORIGIN}{path}"})
        self.wait()

    def script(self, source: str, *args, asynchronous: bool = False):
        kind = "async" if asynchronous else "sync"
        status, value = self.call(
            "POST", f"/execute/{kind}", {"script": source, "args": list(args)}
        )
        return value if status == 200 else None

    def click(self, element: dict) -> bool:
        status, _ = self.call("POST", f"/element/{element[ELEMENT]}/click", {})
        return status == 200

    def press(self, element: dict) -> None:
        """Clic donné par la page (element.click()) : menu, filtres, envoi d'un formulaire. Le
        clic de safaridriver devient un appui long dans le simulateur (loupe et texte
        sélectionné sur les captures du 22.12.2026) : rien ne s'ouvre ni ne part."""
        self.script("arguments[0].click();", element)

    def tap(self, element: dict) -> str:
        """Toucher bref (doigt posé et levé aussitôt, actions W3C) sur un champ : seul un vrai
        toucher ouvre le clavier ou un sélecteur d'iOS. Sinon, le clic de safaridriver."""
        finger = {
            "type": "pointer",
            "id": "doigt",
            "parameters": {"pointerType": "touch"},
            "actions": [
                {"type": "pointerMove", "duration": 0, "origin": element, "x": 0, "y": 0},
                {"type": "pointerDown", "button": 0},
                {"type": "pointerUp", "button": 0},
            ],
        }
        status, _ = self.call("POST", "/actions", {"actions": [finger]})
        self.call("DELETE", "/actions")
        if status == 200:
            return "toucher bref"
        return "clic de safaridriver" if self.click(element) else "aucun toucher"

    def type(self, element: dict, text: str) -> None:
        self.call("POST", f"/element/{element[ELEMENT]}/value", {"text": text})

    def wait(self, limit: float = 12.0) -> None:
        deadline = time.monotonic() + limit
        while time.monotonic() < deadline:
            if self.script(LOADED):
                break
            time.sleep(0.3)
        time.sleep(0.6)

    def quit(self) -> None:
        try:
            self.call("DELETE", "")
        except (OSError, ValueError) as failure:  # safaridriver déjà arrêté
            print(f"safaridriver : fin de session impossible ({failure})", flush=True)
        finally:
            self.stop()


class Journey:
    def __init__(self, driver: Driver, udid: str, out: Path) -> None:
        self.driver = driver
        self.udid = udid
        self.out = out
        self.records: list[dict] = []

    def capture(self, role: str, scene: str, gesture: str, note: str = "") -> None:
        number = len(self.records) + 1
        slug = re.sub(r"[^a-z0-9]+", "-", f"{role.split('.')[0]} {scene} {gesture}").strip("-")
        name = f"p{number:03d}-{slug}.jpg"
        safari.screenshot(self.udid, self.out / "captures" / name)
        data = self.driver.script("return window.__iosMeasure ? window.__iosMeasure() : null;")
        here = self.driver.script("return location.pathname + location.search;") or ""
        self.records.append(
            {
                "role": role,
                "scene": scene,
                "gesture": gesture,
                "url": here,
                "shot": name,
                "note": note,
                "data": data or {},
            }
        )
        line = " ".join(
            f"{key}={len((data or {}).get(key) or [])}" for key in ("wide", "spill", "under")
        )
        print(f"[{name}] {here} {note} {line}", flush=True)

    def field(self, selector: str):
        return self.driver.script(FIRST_SHOWN, selector)

    def gesture(self, role: str, scene: str, url: str, gesture: str) -> None:
        driver = self.driver
        driver.go(url)
        if gesture == "haut":
            self.capture(role, scene, gesture)
        elif gesture == "bas":
            driver.script("window.scrollTo(0, document.documentElement.scrollHeight);")
            time.sleep(0.8)
            self.capture(role, scene, gesture)
        elif gesture == "menu":
            button = driver.script("return document.querySelector('button.menu-button');")
            if not button:
                self.capture(role, scene, gesture, "pas de bouton ☰")
                return
            driver.press(button)
            time.sleep(1.0)
            opened = driver.script("return !!document.querySelector('#site-nav:popover-open');")
            self.capture(role, scene, gesture, "menu ouvert" if opened else "menu fermé")
            driver.script("document.getElementById('site-nav')?.hidePopover?.();")
        elif gesture == "filtres":
            summary = driver.script(
                "return document.querySelector('details.filters-fold > summary');"
            )
            note = "filtres déjà ouverts"
            if summary:
                driver.press(summary)
                time.sleep(0.8)
                shown = driver.script("return arguments[0].parentElement.open;", summary)
                note = "filtres ouverts" if shown else "filtres fermés"
            self.capture(role, scene, gesture, note)
        elif gesture in ("clavier", "date", "heure", "liste"):
            selector = {
                "clavier": TEXT,
                "date": "input[type=date]",
                "heure": "input[type=time]",
                "liste": "select",
            }[gesture]
            element = self.field(selector)
            if not element:
                self.capture(role, scene, gesture, "aucun champ de cette sorte")
                return
            time.sleep(0.5)
            how = driver.tap(element)
            time.sleep(1.6)  # clavier ou sélecteur d'iOS ouvert
            state = driver.script(KEYBOARD, element) or {}
            focus = "champ actif" if state.get("focus") else "champ inactif"
            self.capture(
                role, scene, gesture, f"{how} : {focus}, clavier {state.get('keyboard', 0)} px"
            )
            driver.script("document.activeElement?.blur?.();")  # clavier ou sélecteur refermé
        elif gesture == "erreurs":
            found = driver.script(MAIN_FORM)
            if not found:
                self.capture(role, scene, gesture, "aucun formulaire à envoyer")
                return
            submit, label = found
            if DESTRUCTIVE.search(label or ""):
                self.capture(role, scene, gesture, f"envoi évité ({label})")
                return
            driver.script(EMPTY_FORM, submit)
            driver.script("arguments[0].scrollIntoView({block: 'center'});", submit)
            time.sleep(0.4)
            driver.press(submit)
            driver.wait()
            errors = driver.script(
                "return document.querySelectorAll('.errorlist, .errors, [role=alert]').length;"
            )
            self.capture(role, scene, gesture, f"« {label} » : {errors or 0} message(s)")

    def login(self, role: str, password: str, relay_state) -> bool:
        driver = self.driver
        relay_state.fresh = True  # aucune session jusqu'à la connexion de ce rôle
        driver.go("/connexion/")
        username = self.field("input[name=username]")
        if username:
            driver.tap(username)
            time.sleep(1.6)
            driver.type(username, role)
            time.sleep(0.5)
            self.capture(role, "connexion", "clavier")
        where = driver.script(LOGIN, role, password, asynchronous=True)
        if not where or not str(where).startswith("/"):
            print(f"connexion impossible pour {role} : {where}", flush=True)
            return False
        driver.go(str(where))
        if str(where).startswith("/connexion/code/"):
            code = safari.totp_code(role)
            where = driver.script(CODE, code, asynchronous=True) if code else "secret absent"
            if not str(where).startswith("/") or str(where).startswith("/connexion/"):
                print(f"second facteur refusé pour {role} : {where}", flush=True)
                return False
            driver.go(str(where))
        return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out: Path = args.out
    (out / "captures").mkdir(parents=True, exist_ok=True)
    safari.setup_django()
    password = os.environ["FILDEAU_DEMO_PASSWORD"]
    udid = os.environ["IOS_UDID"]
    roles = [r.strip() for r in (os.environ.get("IOS_ROLES") or ",".join(SCENES)).split(",")]
    inventory_file = out / "inventory.json"
    if inventory_file.exists():
        inventory = json.loads(inventory_file.read_text(encoding="utf-8"))
    else:
        inventory = {}
    # Inventaire d'abord : aucune longue pause entre deux commandes de safaridriver.
    pages_of = {
        role: inventory.get(role) or safari.crawl(role, password)
        for role in roles
        if role in SCENES
    }
    if not pages_of:
        print("aucun geste prévu pour : " + ", ".join(roles), flush=True)
        return
    state = safari.Run([], udid, out, password)
    servers = safari.serve(state)
    driver = Driver(udid)
    journey = Journey(driver, udid, out)
    started = time.monotonic()
    limit = float(os.environ.get("IOS_PARCOURS_MINUTES", "25")) * 60
    try:
        for role, pages in pages_of.items():
            urls = {}
            for page in pages:
                urls.setdefault(page["name"], page["url"])
            try:
                logged = journey.login(role, password, state)
            except (OSError, ValueError) as failure:
                print(f"{role} : connexion impossible ({failure})", flush=True)
                logged = False
            if not logged:
                continue
            for scene, gestures in SCENES[role]:
                url = urls.get(scene)
                if url is None:
                    print(f"{role} : {scene} absente de l'inventaire", flush=True)
                    continue
                for gesture in gestures:
                    if time.monotonic() - started > limit:
                        raise TimeoutError
                    try:
                        journey.gesture(role, scene, url, gesture)
                    except (OSError, ValueError) as failure:
                        print(f"{role} {scene} {gesture} : {failure}", flush=True)
    except TimeoutError:
        print("durée maximale des parcours atteinte", flush=True)
    finally:
        # Relevés écrits d'abord : ils restent même si safaridriver s'est arrêté en route.
        (out / "parcours.json").write_text(
            json.dumps(journey.records, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        for server in servers:
            server.shutdown()
        driver.quit()
    summarize(journey.records, out)
    # Un rôle sans un seul relevé après sa connexion ne doit jamais passer pour contrôlé.
    seen = {record["role"] for record in journey.records if record["scene"] != "connexion"}
    if missing := [role for role in pages_of if role not in seen]:
        raise SystemExit("contrôle incomplet : aucun geste relevé pour " + ", ".join(missing))


def summarize(records: list[dict], out: Path) -> None:
    lines = [
        "",
        "## Parcours avec de vrais gestes (safaridriver)",
        "",
        "| Capture | Rôle | Page | Geste | Note | wide | spill | under | overlap |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for record in records:
        data = record["data"]
        counts = " | ".join(
            str(len(data.get(key) or [])) for key in ("wide", "spill", "under", "overlap")
        )
        lines.append(
            f"| {record['shot']} | {record['role'].split('.')[0]} | {record['scene']} "
            f"| {record['gesture']} | {record['note']} | {counts} |"
        )
    with (out / "summary.md").open("a", encoding="utf-8") as summary:
        summary.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
