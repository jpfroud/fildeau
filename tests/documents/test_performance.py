"""Données de taille réelle (T042, research.md R9, D-288, SC-001) : ``seed_volume`` crée chaque
sorte de lignes, en proportion et dans les règles de la base ; les deux commandes sont refusées
sur des données réelles ; ``measure_search`` tourne sur les petites données et n'écrit que des
nombres. Aucune durée n'est vérifiée ici : la mesure se lit dans ses lignes RESULT, sur une base
locale de taille réelle."""

import io
import re
from collections import Counter
from datetime import date

import pytest
from django.core.management import CommandError, call_command

from apps.accounts.models import User
from apps.directory import normalize
from apps.directory.models import Building, Location, Occupancy, Person, Requester
from apps.documents.management.commands.seed_volume import ACCOUNTS, COUNTS, SUMMARY, scaled
from apps.documents.models import Document
from apps.interventions import services as intervention_services
from apps.interventions.models import (
    IN_PLANNING,
    Assignment,
    Attachment,
    AttachmentKind,
    Intervention,
)
from apps.worksites import services as worksite_services
from apps.worksites.models import Document as WorksiteDocument
from apps.worksites.models import Photo as WorksitePhoto
from apps.worksites.models import Step, Worksite

pytestmark = pytest.mark.django_db

SCALE = 0.002
NUMBER = r"[0-9]+(?:\.[0-9]+)?"
MODELS = {
    "accounts": User,
    "requesters": Requester,
    "buildings": Building,
    "locations": Location,
    "persons": Person,
    "occupancies": Occupancy,
    "interventions": Intervention,
    "assignments": Assignment,
    "attachments": Attachment,
    "worksites": Worksite,
    "steps": Step,
    "worksite_documents": WorksiteDocument,
    "worksite_photos": WorksitePhoto,
    "documents": Document,
}
SEARCH_LINE = rf"RESULT measure_search searches=50 p50={NUMBER} p95={NUMBER} max={NUMBER}"
LIST_LINE = (
    r"RESULT measure_list view=(documents|tous) page=(1|10) text=(0|1) runs=1 "
    rf"p50={NUMBER} max={NUMBER} files=[0-9]+"
)


def _run(*args, **options) -> str:
    out = io.StringIO()
    call_command(*args, stdout=out, stderr=io.StringIO(), **options)
    return out.getvalue()


def _counts() -> dict[str, int]:
    return {kind: model.objects.count() for kind, model in MODELS.items()}


@pytest.fixture
def seeded(monkeypatch) -> dict[str, int]:
    """Les petites données ; rend les nombres de la ligne RESULT, dans son ordre."""
    monkeypatch.delenv("FILDEAU_DATA_PROTECTED", raising=False)
    line = _run("seed_volume", "--scale", str(SCALE)).strip()
    found = re.fullmatch(rf"RESULT seed_volume ((?:[a-z_]+=[0-9]+ )+)seconds={NUMBER}", line)
    assert found, line
    return {kind: int(count) for kind, count in (pair.split("=") for pair in found[1].split())}


def test_tiny_scale_creates_every_kind_in_proportion(seeded):
    assert list(seeded) == list(SUMMARY)
    assert _counts() == seeded
    assert seeded["accounts"] == sum(scaled(count, SCALE) for count in ACCOUNTS.values())
    for kind, count in COUNTS.items():
        assert seeded[kind] == scaled(count, SCALE), kind
    # Trois lieux par immeuble, trois pièces jointes par intervention (research.md R9) : surtout
    # des photos et des bons, quelques documents.
    assert seeded["locations"] == 3 * seeded["buildings"]
    assert seeded["attachments"] == 3 * seeded["interventions"]
    kinds = Counter(Attachment.objects.values_list("kind", flat=True))
    assert kinds == {AttachmentKind.BON: 45, AttachmentKind.PHOTO: 90, AttachmentKind.DOCUMENT: 15}
    steps = Counter(Step.objects.values_list("worksite", flat=True))
    assert set(steps) == set(Worksite.objects.values_list("pk", flat=True))
    assert all(2 <= count <= 6 for count in steps.values())
    assert Occupancy.objects.filter(end_date__isnull=True).exists()
    assert not Intervention.objects.filter(status__in=IN_PLANNING, assignments=None).exists()
    assert len(set(Intervention.objects.values_list("status", flat=True))) >= 2
    with pytest.raises(CommandError, match="base neuve"):
        call_command("seed_volume", "--scale", str(SCALE))
    assert _counts() == seeded


def test_tiny_scale_keeps_the_rules_of_save_and_of_the_base(seeded):
    """``bulk_create`` n'appelle pas ``save()`` : les clés sont celles que ``save()`` calcule,
    les lignes passent la validation des modèles et les numéros suivants restent libres."""
    for requester in Requester.objects.all():
        assert requester.name_key == normalize.name_key(requester.name)
    for person in Person.objects.all():
        assert person.name_key == normalize.name_key(person.name)
    for building in Building.objects.all():
        assert building.normalized_key == normalize.building_key(
            building.street, building.number, building.postal_code, building.city
        )
    for location in Location.objects.all():
        assert location.floor_key == normalize.floor_key(location.floor)
        assert location.designation_key == normalize.designation_key(location.designation)
    for model in MODELS.values():
        for row in model.objects.order_by("pk")[:5]:
            row.full_clean()
    for model, services in (
        (Intervention, intervention_services),
        (Worksite, worksite_services),
    ):
        numbers = model.objects.values_list("number", flat=True)
        for year in {int(re.search(r"[0-9]{4}", number)[0]) for number in numbers}:
            following = services.allocate_number(date(year, 6, 1))
            assert not model.objects.filter(number=following).exists(), following


@pytest.mark.parametrize("command", ["seed_volume", "measure_search"])
def test_commands_are_refused_on_real_data(monkeypatch, command):
    monkeypatch.setenv("FILDEAU_DATA_PROTECTED", "1")
    with pytest.raises(CommandError, match="Refusé"):
        call_command(command)
    assert not any(_counts().values())


@pytest.mark.parametrize("scale", [0.0, -1.0, float("nan"), float("inf"), 21.0])
def test_seed_refuses_a_scale_out_of_bounds(monkeypatch, scale):
    monkeypatch.delenv("FILDEAU_DATA_PROTECTED", raising=False)
    with pytest.raises(CommandError, match="--scale"):
        call_command("seed_volume", scale=scale)
    assert not any(_counts().values())


def test_measure_needs_runs_and_an_office_account(monkeypatch):
    monkeypatch.delenv("FILDEAU_DATA_PROTECTED", raising=False)
    with pytest.raises(CommandError, match="--list-runs"):
        call_command("measure_search", list_runs=0)
    with pytest.raises(CommandError, match="Aucun compte du bureau"):
        call_command("measure_search")


def test_measure_prints_numbers_only(seeded):
    lines = _run("measure_search", "--list-runs", "1").splitlines()
    assert len(lines) == 10, lines
    assert re.fullmatch(SEARCH_LINE, lines[0]), lines[0]
    # Chaque recherche trouve l'objet cherché, chaque faute de frappe ne trouve rien.
    assert lines[1] == "RESULT measure_found checked=50 present=50"
    cases = [re.fullmatch(LIST_LINE, line) for line in lines[2:]]
    assert all(cases), lines[2:]
    assert sorted(case.groups() for case in cases) == sorted(
        (view, page, text)
        for view in ("documents", "tous")
        for page in ("1", "10")
        for text in ("0", "1")
    )
