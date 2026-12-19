"""Mesure de la recherche globale et de la liste réunie sur les données de ``seed_volume`` (lot F8,
T042 ; research.md R9, D-288, SC-001).

Cinquante recherches types du bureau : numéros d'intervention et de chantier, rues et adresses,
noms de chantier, libellés et noms de fichiers, personnes et demandeurs, avec une faute de
frappe par sorte, qui ne doit rien trouver. Elles sont tirées toujours de la même façon des
données (lignes réparties sur toute la table, dans l'ordre des identifiants) et lancées en
alternant les sortes. Puis la liste réunie de la rubrique : première et dixième page de chaque
vue (« Documents », « Tous les fichiers »), sans et avec un texte (le mot le plus fréquent des
libellés), chaque page plusieurs fois.

Chaque page est chronométrée de la requête à la réponse rendue : intergiciels (session, droits,
double authentification…), transaction de la requête, vue, lectures de la base et gabarit. Le
client de test de Django plutôt que ``RequestFactory`` : il passe par le même gestionnaire que
le serveur, tous les intergiciels compris, sans réseau ni second processus ; ``RequestFactory``
sauterait les intergiciels. Le nom d'hôte de la requête est l'un de ceux qu'admettent les
réglages (``DJANGO_ALLOWED_HOSTS``, « localhost » par défaut) : la vérification de l'hôte reste
celle du service, rien n'est élargi. Le compte du bureau (le premier compte actif du bureau,
celui de ``seed_volume`` sur une base neuve) est connecté par ``force_login`` : les comptes
fictifs n'ont pas de mot de passe ; la session porte le repère d'une double authentification
réglée, comme dans les tests. Pendant la mesure, ``DEBUG`` est coupé (aucun relevé des requêtes
SQL en mémoire, comme en service) et les adresses des fichiers statiques se calculent sans
manifeste, car le poste local ne lance pas ``collectstatic`` (même réglage que les tests).

Une page de chauffe, non comptée, charge d'abord le code et les gabarits. Les centiles sont
ceux du rang le plus proche (p95 de 50 mesures : la 48e). Chaque recherche vérifie aussi que
l'objet cherché est dans son groupe (son adresse quand elle est sûre d'y figurer : numéro,
adresse complète) et qu'une faute de frappe ne trouve rien (ligne ``measure_found``). Les lignes
``RESULT`` ne contiennent que des nombres, jamais une donnée. Refusé sur un environnement qui
contient des données réelles.
"""

import math
import re
import time
import warnings
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import PurePosixPath

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.http.request import validate_host
from django.test import Client
from django.test.utils import override_settings
from django.urls import reverse

from apps.accounts import two_factor
from apps.accounts.models import Role, User
from apps.core import search
from apps.core.guards import refuse_if_protected
from apps.directory.models import Building, Person, Requester
from apps.interventions.models import Attachment, Intervention
from apps.worksites.models import Document as WorksiteDocument
from apps.worksites.models import Photo as WorksitePhoto
from apps.worksites.models import Worksite

from ... import catalog
from ...models import Document

LIST_RUNS = 5
LIST_PAGES = (1, 10)
MISS_MARK = 'class="search-empty"'
PLAIN_STATIC = {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}


@dataclass(frozen=True)
class Case:
    """Une recherche ; ``group`` : le groupe qui doit montrer l'objet cherché (vide : la page doit
    dire « Aucun résultat ») ; ``url`` : l'adresse de l'objet, attendue dans ce groupe."""

    text: str
    group: str = ""
    url: str = ""


def _typo(word: str) -> str:
    """Faute de frappe qui ne trouve rien : aucun mot des données fictives ne contient « qz »."""
    return f"{word}qz"


def _first_words(text: str, count: int = 2) -> str:
    return " ".join([word for word in re.findall(r"\w+", text) if len(word) >= 3][:count])


def _spread(queryset, count: int) -> list:
    """``count`` lignes réparties sur toute la table, dans l'ordre des identifiants : les mêmes
    pour les mêmes données ; une table plus petite que ``count`` donne des répétitions."""
    ids = list(queryset.order_by("pk").values_list("pk", flat=True))
    if not ids:
        return []
    chosen = [ids[index * len(ids) // count] for index in range(count)]
    found = queryset.in_bulk(set(chosen))
    return [found[pk] for pk in chosen]


def _intervention_cases() -> list[Case]:
    rows = _spread(Intervention.objects.all(), 8)
    cases = []
    for index, item in enumerate(rows):
        if index < 4:  # numéro complet : la seule intervention trouvée
            url = reverse("interventions:detail", args=[item.number])
            cases.append(Case(item.number, "interventions", url))
        elif index < 6:  # début du numéro, « 2019-03 » : une centaine d'interventions
            cases.append(Case(item.number[:7], "interventions"))
        else:  # premiers mots de l'objet, ou de la description
            cases.append(Case(_first_words(item.title) or item.number, "interventions"))
    if rows:
        cases.append(Case(_typo(_first_words(rows[0].title, 1) or "Fuite")))
    return cases


def _street_cases() -> list[Case]:
    rows = _spread(Building.objects.all(), 7)
    cases = []
    for index, building in enumerate(rows):
        if index < 3:  # la rue seule
            cases.append(Case(building.street, "immeubles"))
        elif index < 5:  # dernier mot de la rue et numéro : « Essais 12 »
            text = f"{building.street.split()[-1]} {building.number}".strip()
            cases.append(Case(text, "immeubles"))
        else:  # adresse complète : l'immeuble vient en tête de son groupe
            url = reverse("directory:building", args=[building.pk])
            cases.append(Case(str(building), "immeubles", url))
    if rows:
        *head, last = rows[0].street.split()
        cases.append(Case(" ".join([*head, _typo(last)])))
    return cases


def _worksite_cases() -> list[Case]:
    rows = _spread(Worksite.objects.select_related("building"), 7)
    cases = []
    for index, site in enumerate(rows):
        name = site.name.split(" – ")[0]
        if index < 3:  # numéro complet : le seul chantier trouvé
            url = reverse("worksites:detail", args=[site.number])
            cases.append(Case(site.number, "chantiers", url))
        elif index < 6:  # le nom, sans la nature des travaux
            cases.append(Case(name, "chantiers"))
        else:  # un mot du nom et la localité
            cases.append(Case(f"{name.split()[-1]} {site.building.city}", "chantiers"))
    if rows:
        cases.append(Case(_typo(rows[0].name.split()[-1])))
    return cases


def _document_cases() -> list[Case]:
    alive = {"removed_at__isnull": True}
    labelled = _spread(Document.objects.filter(**alive).exclude(label=""), 3)
    attached = _spread(Attachment.objects.filter(**alive), 2)
    plans = _spread(WorksiteDocument.objects.filter(**alive).exclude(label=""), 2)
    photos = _spread(WorksitePhoto.objects.filter(**alive), 1)
    cases = [Case(row.label, "documents") for row in [*labelled, *plans]]
    cases += [
        Case(PurePosixPath(row.original_name).stem, "documents") for row in [*attached, *photos]
    ]
    if labelled:
        cases.append(Case(_typo(labelled[0].label.split()[0])))
    return cases


def _person_cases() -> list[Case]:
    rows = _spread(Person.objects.all(), 7)
    cases = []
    for index, person in enumerate(rows):
        first, _, last = person.name.partition(" ")
        if index < 4:  # nom complet
            cases.append(Case(person.name, "personnes"))
        elif index < 6:  # nom de famille seul
            cases.append(Case(last or first, "personnes"))
        else:  # prénom et début du nom
            cases.append(Case(f"{first} {last[:3]}".strip(), "personnes"))
    if rows:
        first, _, last = rows[0].name.partition(" ")
        cases.append(Case(f"{first} {_typo(last)}"))
    return cases


def _requester_cases() -> list[Case]:
    rows = _spread(Requester.objects.all(), 7)
    cases = []
    for index, requester in enumerate(rows):
        if index < 4:  # nom complet
            cases.append(Case(requester.name, "demandeurs"))
        else:  # le mot le plus long du nom
            cases.append(Case(max(requester.name.split(), key=len), "demandeurs"))
    if rows:
        cases.append(Case(_typo(max(rows[0].name.split(), key=len))))
    return cases


def _padded(cases: list[Case], size: int) -> list[Case]:
    """Exactement ``size`` recherches par sorte : une table vide laisse des fautes de frappe."""
    return cases[:size] + [Case(_typo("Robinet"))] * (size - len(cases[:size]))


def search_cases() -> list[Case]:
    """Les 50 recherches, en alternant les sortes (9 + 8 + 8 + 9 + 8 + 8)."""
    groups = [
        _padded(_intervention_cases(), 9),
        _padded(_street_cases(), 8),
        _padded(_worksite_cases(), 8),
        _padded(_document_cases(), 9),
        _padded(_person_cases(), 8),
        _padded(_requester_cases(), 8),
    ]
    longest = max(len(group) for group in groups)
    return [group[index] for index in range(longest) for group in groups if index < len(group)]


def _shows(html: str, case: Case) -> bool:
    """L'objet cherché est dans son groupe (ou la page dit « Aucun résultat »)."""
    if not case.group:
        return MISS_MARK in html
    start = html.find(f'id="groupe-{case.group}"')
    if start < 0:
        return False
    end = html.find("</section>", start)
    section = html[start:] if end < 0 else html[start:end]
    return not case.url or f'href="{case.url}"' in section


def _common_word() -> str:
    """Le mot le plus fréquent des libellés de la rubrique (quatre lettres au moins) : un texte
    qui trouve beaucoup de fichiers, pour que la dixième page existe."""
    counted = Counter()
    labels = Document.objects.filter(removed_at__isnull=True).exclude(label="")
    for label in labels.values_list("label", flat=True).iterator():
        counted.update(word for word in search.words(label) if len(word) >= 4)
    if not counted:
        return "plan"
    return min(counted.items(), key=lambda item: (-item[1], item[0]))[0]


def _rank(values: list[float], share: float) -> float:
    """Centile du rang le plus proche."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)]


def _ms(value: float) -> str:
    return f"{value:.1f}"


def _host() -> str:
    """Un nom d'hôte que les réglages admettent : jamais affiché, rien n'est élargi."""
    allowed = settings.ALLOWED_HOSTS
    for host in ("localhost", "127.0.0.1", *(entry.lstrip(".") for entry in allowed)):
        if host and host != "*" and validate_host(host, allowed):
            return host
    raise CommandError("Aucun nom d'hôte admis par DJANGO_ALLOWED_HOSTS : rien n'est mesuré.")


@contextmanager
def _measuring():
    """Réglages de la mesure : ``DEBUG`` coupé, fichiers statiques sans manifeste ; rend le
    client connecté au compte du bureau, et le déconnecte à la fin."""
    user = User.objects.filter(role=Role.BUREAU, is_active=True).order_by("pk").first()
    if user is None:
        raise CommandError("Aucun compte du bureau actif : lancez d'abord seed_volume.")
    storages = {**settings.STORAGES, "staticfiles": PLAIN_STATIC}
    with override_settings(DEBUG=False, STORAGES=storages), warnings.catch_warnings():
        # WhiteNoise signale l'absence de collectstatic, normale ici (stockage simple).
        warnings.filterwarnings("ignore", message="No directory at", category=UserWarning)
        client = Client(HTTP_HOST=_host())
        client.force_login(user)
        session = client.session
        two_factor.mark_deadline(session, None)
        session.save()
        try:
            yield client, user
        finally:
            client.logout()


def _timed(client: Client, path: str, params: dict) -> tuple[float, str]:
    """Durée de la page (millisecondes) et son contenu ; une autre réponse que 200 arrête tout."""
    started = time.perf_counter()
    response = client.get(path, params)
    elapsed = (time.perf_counter() - started) * 1000
    if response.status_code != 200:
        raise CommandError(f"Réponse {response.status_code} au lieu de 200 : mesure arrêtée.")
    return elapsed, response.content.decode()


class Command(BaseCommand):
    help = (
        "Chronomètre 50 recherches types et la liste réunie de la rubrique « Documents » sur les "
        "données fictives de seed_volume. Refusé sur un environnement qui contient des données "
        "réelles."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--list-runs",
            type=int,
            default=LIST_RUNS,
            help=f"Mesures de chaque page de la liste réunie ({LIST_RUNS} par défaut).",
        )

    def handle(self, *args, list_runs: int, **options):
        refuse_if_protected("la mesure de la recherche (measure_search)")
        if list_runs < 1:
            raise CommandError("--list-runs : au moins 1.")
        cases = search_cases()
        word = _common_word()
        with _measuring() as (client, user):
            self.searches(client, cases)
            self.lists(client, user, word, list_runs)

    def searches(self, client: Client, cases: list[Case]) -> None:
        path = reverse("search")
        _timed(client, path, {"q": "eau"})  # chauffe, non comptée
        timings, shown = [], 0
        for case in cases:
            elapsed, html = _timed(client, path, {"q": case.text})
            timings.append(elapsed)
            shown += _shows(html, case)
        self.stdout.write(
            f"RESULT measure_search searches={len(timings)} p50={_ms(_rank(timings, 0.5))} "
            f"p95={_ms(_rank(timings, 0.95))} max={_ms(max(timings))}"
        )
        self.stdout.write(f"RESULT measure_found checked={len(cases)} present={shown}")

    def lists(self, client: Client, user, word: str, runs: int) -> None:
        path = reverse("documents:list")
        _timed(client, path, {})  # chauffe, non comptée
        for view in catalog.VIEWS:
            for text in ("", word):
                files = catalog.count(user, catalog.Filters(view=view, text=text))
                for page in LIST_PAGES:
                    params = {
                        "vue": "" if view == catalog.VIEW_DOCUMENTS else view,
                        "q": text,
                        "page": "" if page == 1 else str(page),
                    }
                    params = {name: value for name, value in params.items() if value}
                    timings = [_timed(client, path, params)[0] for _ in range(runs)]
                    self.stdout.write(
                        f"RESULT measure_list view={view} page={page} text={int(bool(text))} "
                        f"runs={runs} p50={_ms(_rank(timings, 0.5))} max={_ms(max(timings))} "
                        f"files={files}"
                    )
