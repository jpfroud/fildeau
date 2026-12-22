"""Données piégées (spec 018, T050 ; SC-002, FR-021) : prix, montants, client, occupant et mots
de la facturation posés partout autour de ses chantiers ; aucune page ni aucun fichier ouvert
au sous-traitant n'en montre un seul, et chaque lien ou formulaire de ces pages mène à une route
de la liste fermée. Données fictives.
"""

import re
from datetime import timedelta
from urllib.parse import urlsplit

import pytest
from django.urls import resolve, reverse
from django.utils import timezone

from apps.directory.models import Occupancy
from apps.subcontractors.models import WorksiteGroup
from apps.subcontractors.scope import OPEN_TO_SUBCONTRACTORS
from apps.worksites import files as worksite_files
from apps.worksites.models import DocumentKind, Worksite
from tests import factories
from tests import files as test_files
from tests.worksites import make

pytestmark = pytest.mark.django_db

MONDAY = (2026, 12, 21)
INVOICE = "FA-PIEGE-0042"
OTHER_CLIENT = "Gérance Piège SA"
OCCUPANT = "Occupante Piégée"
CONTACT = "Contact Piégé"
JOB_TEXT = "Intervention piégée sous l'évier"
BEFORE = "Message piégé d'avant son arrivée"
PRICED = "Métré piégé"
RESERVED = "Interne piégé"
TRAPS = (
    *make.QUOTE_AMOUNT_TEXTS,
    make.QUOTE_REFERENCE,
    make.CLIENT,
    INVOICE,
    OTHER_CLIENT,
    OCCUPANT,
    CONTACT,
    JOB_TEXT,
    BEFORE,
    PRICED,
    RESERVED,
)
WORDS = ("factur", "devis")
TABS = ("photos", "plans", "documents")


@pytest.fixture
def trapped(geneva, bureau, technicien, firm, subcontractor):
    """Son chantier et tout ce qui l'entoure ; il arrive en dernier, dans une seconde étape."""
    geneva.set(*MONDAY, 10)
    day = make.today()
    first = factories.subcontractor(
        firm, first_name="Lou", last_name="Essai", ends_on=day + timedelta(days=90)
    )
    site = make.worksite(bureau, name="Villa Une")
    make.step(site, bureau, label="Démolition", start=day, team=[technicien, first])
    group = WorksiteGroup.objects.get(worksite=site).group
    factories.chat_message(group, bureau, text=f"{BEFORE} : {make.QUOTE_AMOUNT} CHF")
    # Il arrive après ce message : l'horloge figée avance (un message de l'instant même de
    # l'arrivée lui serait visible).
    geneva.set(*MONDAY, 10, 5)
    step = make.step(site, bureau, label="Carrelage", start=day, team=[subcontractor])
    files = {}
    for key, label, prices, team in (
        ("priced", PRICED, True, False),
        ("reserved", RESERVED, False, False),
        ("clean", "Plan de pose", False, True),
    ):
        files[key] = worksite_files.add_document(
            site,
            test_files.pdf(f"{key}.pdf"),
            actor=bureau,
            kind=DocumentKind.PLAN,
            label=label,
            has_prices=prices,
            team_visible=team,
        )
    make.photo(site, bureau)
    location = factories.location(site.building)
    Occupancy.objects.create(
        location=location, person=factories.person(name=OCCUPANT), start_date=day
    )
    job = factories.planned(
        bureau,
        [technicien],
        day,
        location_=location,
        requester_=factories.requester(name=OTHER_CLIENT),
        description=JOB_TEXT,
        onsite_contact=factories.person(name=CONTACT),
    )
    factories.document(bureau, name=f"{PRICED}.pdf", building=site.building, has_prices=True)
    factories.document(bureau, name=f"{RESERVED}.pdf", building=site.building)
    # Facturé en dernier : un chantier facturé ne change plus d'étapes.
    Worksite.objects.filter(pk=site.pk).update(
        invoice_reference=INVOICE, invoiced_at=timezone.now(), invoiced_by=bureau
    )
    return {"site": site, "step": step, "group": group, "job": job, "files": files}


def pages(trapped) -> list[tuple[str, int]]:
    number = trapped["site"].number
    group = trapped["group"].pk
    home = reverse("subcontractors:home")
    return [
        (home, 200),
        (f"{home}?vue=a-venir", 200),
        (reverse("worksites:list"), 200),
        (f"{reverse('worksites:list')}?etat=tous", 200),
        (reverse("worksites:detail", args=[number]), 200),
        *((f"{reverse('worksites:detail', args=[number])}?onglet={tab}", 200) for tab in TABS),
        (reverse("worksites:photo_add", args=[number]), 200),
        (reverse("worksites:observation_add", args=[number]), 200),
        # Chantier facturé : rien ne s'y ajoute plus, sans un mot de la facturation (rang 17).
        (reverse("worksites:document_send", args=[number]), 302),
        (reverse("worksites:step_announce", args=[number, trapped["step"].pk]), 200),
        (reverse("chat:groups"), 200),
        (reverse("chat:conversation", args=[group]), 200),
        (reverse("chat:members", args=[group]), 200),
        (reverse("notifications:list"), 200),
        (reverse("accounts:profile"), 200),
        (reverse("interventions:detail", args=[trapped["job"].number]), 403),
        (reverse("worksites:invoice", args=[number]), 403),
    ]


def leaks(content: str) -> list[str]:
    lowered = content.lower()
    return [trap for trap in TRAPS if trap.lower() in lowered] + [
        word for word in WORDS if word in lowered
    ]


def test_no_trap_on_any_page_he_can_open(trapped, login_client, subcontractor):
    client = login_client(subcontractor)
    for url, status in pages(trapped):
        response = client.get(url)
        assert response.status_code == status, url
        assert leaks(response.content.decode().replace("&#x27;", "'")) == [], url


def test_every_link_and_form_leads_to_the_closed_list(trapped, login_client, subcontractor):
    client = login_client(subcontractor)
    for url, _status in pages(trapped):
        page = client.get(url).content.decode()
        for target in re.findall(r'\s(?:href|action|hx-get|hx-post)="([^"#][^"]*)"', page):
            parts = urlsplit(target.replace("&amp;", "&"))
            if parts.scheme or parts.path.startswith("/static/"):
                continue
            # « ?apres=… » : la page elle-même.
            name = resolve(parts.path or urlsplit(url).path).view_name
            # « / » : l'intergiciel le mène à son accueil (scope.py).
            assert name in OPEN_TO_SUBCONTRACTORS or name == "home", (url, target)


def test_only_the_file_shown_to_the_team_opens(trapped, login_client, subcontractor):
    client = login_client(subcontractor)
    number = trapped["site"].number
    for key, status in (("clean", 200), ("priced", 403), ("reserved", 403)):
        url = reverse("worksites:document_file", args=[number, trapped["files"][key].pk])
        response = client.get(url)
        assert response.status_code == status, key
        if status == 403:
            assert leaks(response.content.decode()) == [], key


def test_the_traps_are_really_there(trapped, login_client, bureau, subcontractor):
    """Contrôle : le bureau voit les pièges, le sous-traitant voit son chantier sans eux."""
    number = trapped["site"].number
    office = login_client(bureau)
    detail = office.get(reverse("worksites:detail", args=[number])).content.decode()
    for trap in (make.CLIENT, make.QUOTE_REFERENCE, INVOICE, PRICED, RESERVED):
        assert trap in detail.replace("&#x27;", "'"), trap
    talk = office.get(reverse("chat:conversation", args=[trapped["group"].pk])).content.decode()
    assert BEFORE in talk.replace("&#x27;", "'")
    mine = login_client(subcontractor)
    plans = mine.get(reverse("worksites:detail", args=[number]), {"onglet": "plans"})
    assert "Villa Une" in plans.content.decode() and "Plan de pose" in plans.content.decode()
