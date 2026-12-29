"""Deux équipes fictives qui ne travaillent pas ensemble, pour ``tests/test_two_teams.py``.

Chacune a un technicien, un sous-traitant et un objet de chaque sorte que leurs pages ouvrent.

- Chaque texte dit ce qu'il est et à quelle équipe (« CLIENT-B ») : l'essai reconnaît, dans
  n'importe quelle page, ce qu'une personne lit.
- Les objets d'une équipe portent les mêmes numéros dans toutes les tables, à partir de
  ``Team.first`` : l'essai ouvre ceux de l'autre équipe sans savoir quelle sorte d'objet attend
  une page. Une page nouvelle qui ouvre une sorte d'objet nouvelle demande d'en ajouter un ici ;
  l'essai le dit.
- Le compte bexio (faux service, ``tests/bexio_fake.py``) est commun aux deux équipes, comme dans
  l'entreprise ; chaque texte de ce compte contient le mot « bexio ».

Données fictives seulement.
"""

import re
import uuid
from dataclasses import dataclass, field
from datetime import time, timedelta
from decimal import Decimal

from django.apps import apps
from django.db import connection, models
from django.urls.converters import IntConverter
from django.utils import timezone

from apps.accounts.models import User
from apps.bexio import contacts, sync
from apps.bexio.connection import set_article
from apps.bexio.models import Draft, DraftState
from apps.chat import services as chat
from apps.directory.models import Occupancy
from apps.documents import services as documents
from apps.interventions import attachments, fieldwork, meetings
from apps.interventions import photos as field_photos
from apps.interventions.models import TimeEntry
from apps.notifications import urgent
from apps.notifications.models import Device
from apps.staff import documents as staff_documents
from apps.staff import leave, photos
from apps.stock import services as stock
from apps.subcontractors.models import WorksiteGroup
from apps.timesheets import corrections, overtime
from apps.worksites import extras, files, finance
from apps.worksites import services as worksites
from tests import factories
from tests import files as test_files
from tests.bexio.helpers import connect
from tests.subcontractors.conftest import activate_two_factor
from tests.worksites import make

# Ce que dit chaque texte. PRIX : montant, devis, facture, document « Contient des prix ».
# CLIENT : demandeur, destinataire de la facture, référence du bon. BUREAU : ce que le bureau
# garde pour lui (remarques, documents cachés). BEXIO : contact et factures relus dans bexio.
# SUPPLEMENT : travail supplémentaire d'un chantier. PERSONNEL : congés, heures, appareil,
# documents et coordonnées du technicien.
KINDS = (
    "PRIX",
    "CLIENT",
    "BUREAU",
    "BEXIO",
    "OCCUPANT",
    "INTERVENTION",
    "CHANTIER",
    "SUPPLEMENT",
    "GROUPE",
    "PERSONNEL",
)
QUOTE, DEPOSIT, HOURLY_RATE = Decimal("48763.20"), Decimal("6789.15"), Decimal("87.35")
READ_IN_BEXIO = Decimal("5432.10")  # facture d'un acompte, d'un autre montant dans bexio
# Premier numéro des objets communs, puis de ceux de chaque équipe : bien au-dessus de ce que les
# autres essais et les migrations ont pu créer.
SHARED, FIRST = 1_000_001, {"A": 3_000_001, "B": 2_000_001}
PER_KIND = 4  # l'essai ouvre les quatre premiers objets de chaque sorte : les utiles d'abord


@dataclass
class Team:
    letter: str
    first: int
    worker: User = None
    subcontractor: User = None
    numbers: list = field(default_factory=list)  # de ses interventions et de ses chantiers

    def says(self, kind: str) -> str:
        assert kind in KINDS
        return f"{kind}-{self.letter}"

    def values(self, converter) -> list:
        """Ses identifiants pour un paramètre d'adresse."""
        if isinstance(converter, IntConverter):
            return list(range(self.first, self.first + PER_KIND))
        return [number for number in self.numbers if re.fullmatch(converter.regex, number)]


def build(make_user, bexio) -> dict[str, Team]:
    """Les deux équipes, sous le même bureau. La seconde existe la première : une urgence proposée
    à toute l'équipe ne va ainsi qu'à son technicien. ``bexio`` : le faux service."""
    _number_from(SHARED)
    chief = make_user("direction.test", role="direction", first_name="Dana", last_name="Exemple")
    office = make_user("bureau.test", role="bureau", first_name="Basile", last_name="Exemple")
    finance.set_rate(HOURLY_RATE, actor=chief)
    account = _bexio_account(bexio, chief)
    article = factories.article(office, quantity="100")
    teams = {}
    for letter in ("B", "A"):
        _number_from(FIRST[letter])
        team = teams[letter] = Team(letter, FIRST[letter])
        _accounts(team, make_user, office)
        _own_file(team, chief)
        _group(team, office)
        _meetings(team, office)
        interventions, client = _interventions(team, office)
        sites = _worksites(team, office, client)
        intervention, site = interventions[0], sites[0]
        _documents(team, office, intervention, site)
        _in_bexio(team, office, bexio, account, client, interventions, sites)
        for target in ({"intervention": intervention}, {"worksite": site}):
            stock.take(
                actor=team.worker,
                article=article,
                quantity="1",
                unit=article.unit,
                token=uuid.uuid4(),
                **target,
            )
    sync.run(sync.NIGHT)
    return teams


def _number_from(first: int) -> None:
    """Le prochain objet de chaque table porte ce numéro (défait avec la transaction de l'essai)."""
    with connection.cursor() as cursor:
        for model in apps.get_models():
            key = model._meta.pk
            if model.__module__.startswith("apps.") and isinstance(key, models.AutoField):
                table = connection.ops.quote_name(model._meta.db_table)
                cursor.execute("SELECT pg_get_serial_sequence(%s, %s)", [table, key.column])
                (sequence,) = cursor.fetchone()
                cursor.execute(f"ALTER SEQUENCE {sequence} RESTART WITH {first:d}")


def _pdf(name: str):
    return test_files.pdf(f"{name}.pdf")


def _image(name: str):
    return test_files.image(name=f"{name}.png", size=(32, 24))


def _accounts(team, make_user, office) -> None:
    team.worker = make_user(
        f"technicien.{team.letter.lower()}",
        role="technicien",
        first_name="Tom",
        last_name="Terrain",
        phone=team.says("PERSONNEL"),
        email=f"{team.says('PERSONNEL')}@essai.test",
    )
    firm = factories.company(
        office,
        name=f"Entreprise Exemple {team.letter}",
        phone=team.says("BUREAU"),
        notes=team.says("BUREAU"),
    )
    team.subcontractor = factories.subcontractor(firm)
    activate_two_factor(team.subcontractor)


def _own_file(team, chief) -> None:
    """Ce que le technicien est seul à lire, avec ceux qui en décident."""
    worker, text = team.worker, team.says("PERSONNEL")
    today = timezone.localdate()
    for days, refused in ((30, False), (31, True)):
        day = today + timedelta(days=days)
        asked = leave.request_leave(
            {
                "kind": "conge",
                "start_date": day,
                "end_date": day,
                "period": "journee",
                "note": text,
            },
            actor=worker,
        )
        if refused:
            leave.refuse(asked.pk, actor=chief, note=text)
    overtime.add(worker, actor=worker, day=today, minutes=35, note=text)
    corrections.create(worker, day=today, message=text)
    photos.set_photo(worker, photos.reduce(_image("portrait")), actor=chief)
    staff_documents.add(worker, kind="contrat", uploaded=_pdf(text), actor=chief)
    staff_documents.add_payslip(
        worker, month=timezone.localdate(), uploaded=_pdf(text), actor=chief
    )
    Device.objects.create(
        user=worker,
        endpoint=f"https://push.example.test/{team.letter}",
        p256dh="x" * 87,
        auth="y" * 22,
        name=text,
    )


def _interventions(team, office):
    """Une intervention en cours et une facturée, avec tout ce qui s'y note, puis une urgence
    confiée au technicien et une autre proposée à toute l'équipe."""
    text = team.says("INTERVENTION")
    today = timezone.localdate()
    client = factories.requester(
        name=team.says("CLIENT"),
        phone=team.says("CLIENT"),
        email=f"{team.says('CLIENT')}@essai.test",
        address=team.says("CLIENT"),
        notes=team.says("BUREAU"),
    )
    flat = factories.location(
        factories.building(street=text, managing_agency=client), designation=text
    )
    occupant = factories.person(
        name=team.says("OCCUPANT"), phone=team.says("OCCUPANT"), notes=team.says("BUREAU")
    )
    Occupancy.objects.create(location=flat, person=occupant, start_date=today - timedelta(days=90))

    def request():
        return factories.intervention(
            office,
            client,
            flat,
            subject=text,
            description=text,
            work_order_ref=team.says("CLIENT"),
            invoice_recipient=client,
            onsite_contact=occupant,
            onsite_contact_role="occupant",
        )

    done = []
    for day in (today, today - timedelta(days=1)):
        item = factories.planned(office, [team.worker], day, intervention_=request())
        _work(team, office, item, day)
        done.append(item)
    current, billed = done
    # Sur une seule : un libellé employé sur deux interventions est proposé à tous (D-037).
    fieldwork.add_material(
        current, actor=team.worker, token=uuid.uuid4(), quantity="2", unit="pce", label=text
    )
    factories.force_status(billed, "facturee", invoice_ref=team.says("PRIX"))
    confided, offered = request(), request()
    urgent.send_designated(
        confided,
        worker=team.worker,
        start=time(14, 0),
        duration=60,
        message=text,
        version=confided.version,
        actor=office,
    )
    urgent.propose_to_team(
        offered, duration=60, message=text, version=offered.version, actor=office
    )
    team.numbers += [current.number, billed.number]
    return done, client


def _work(team, office, item, day) -> None:
    text = team.says("INTERVENTION")
    for name, kind, visible in (
        (text, "document", True),
        (team.says("PRIX"), "bon", False),
        (team.says("BUREAU"), "document", False),
    ):
        added = attachments.add_attachment(item, _pdf(name), kind=kind, actor=office)
        if added.visible_to_field != visible:
            attachments.set_visibility(added, visible, actor=office)
    fieldwork.add_photos(
        item, [field_photos.reduce(_image(text))], actor=team.worker, token=uuid.uuid4()
    )
    TimeEntry.objects.create(
        intervention=item,
        worker=team.worker,
        day=day,
        start_time=time(8, 10),
        end_time=time(9, 25),
        entered_by=team.worker,
    )
    item.refresh_from_db()
    fieldwork.save_report(
        item,
        actor=team.worker,
        token=uuid.uuid4(),
        text=text,
        base=fieldwork.fingerprint(item.report),
    )


def _worksites(team, office, client):
    """Un chantier en cours et un facturé, chacun avec une étape du technicien et une du
    sous-traitant, et ce qu'ils y ont ajouté."""
    text, price = team.says("CHANTIER"), team.says("PRIX")
    people = (team.worker, team.subcontractor)
    sites = []
    for invoiced in (False, True):
        site = worksites.create_worksite(
            actor=office,
            name=text,
            requester=client,
            building=factories.building(street=text),
            team=[team.worker],
            manager=None,
            contact_name=text,
            contact_phone="022 000 00 00",
            quote_reference=price,
            quote_amount=QUOTE,
            hours_budget=777,
        )
        steps = [make.step(site, office, label=text, team=[person]) for person in people]
        for person, step in zip(people, steps, strict=True):
            make.photo(site, person, step_=step, name=f"{text}.png")
            files.add_observation(site, actor=person, text=text, step=step)
        extras.add(site, actor=team.worker, text=team.says("SUPPLEMENT"), step=steps[0])
        # Le sien, qu'il peut retirer le jour même (D-804) : avant ceux du bureau.
        files.add_team_document(site, _pdf(text), actor=team.worker, step=steps[0], label=text)
        finance.add_deposit(site, actor=office, amount=DEPOSIT, day=make.today(), reference=price)
        for name, prices, visible in (
            (text, False, True),
            (price, True, False),
            (team.says("BUREAU"), False, False),
        ):
            files.add_document(
                site,
                _pdf(name),
                actor=office,
                kind="document",
                label=name,
                has_prices=prices,
                team_visible=visible,
            )
        if invoiced:
            for step in steps:
                make.finish(step, office)
            worksites.set_invoice(site, price, actor=office)
        sites.append(site)
    group = WorksiteGroup.objects.get(worksite=sites[0]).group
    chat.post(
        group,
        author=team.subcontractor,
        text=text,
        uploads=[_image(text)],
        token=uuid.uuid4(),
    )
    team.numbers += [site.number for site in sites]
    return sites


def _group(team, office) -> None:
    text = team.says("GROUPE")
    group = chat.create_group(actor=office, name=text, members=[team.worker])
    for author in (team.worker, office):
        chat.post(group, author=author, text=text, uploads=[_image(text)], token=uuid.uuid4())


def _meetings(team, office) -> None:
    """Un rendez-vous de son technicien, puis une offre à rendre que seul le bureau lit (spéc. 025,
    D-525) : la fiche d'un rendez-vous s'ouvre à ses personnes seulement (TM-100)."""
    today = timezone.localdate()
    common = {"end_date": None, "place": "", "note": ""}
    meetings.create_meeting(
        actor=office,
        people=[team.worker],
        title=team.says("PERSONNEL"),
        kind="visite",
        start_date=today,
        slot="heure",
        start_time=time(16, 0),  # après l'urgence de 14:00 : le technicien reste libre ce matin
        end_time=time(17, 0),
        **common,
    )
    meetings.create_meeting(
        actor=office,
        people=[],
        title=team.says("BUREAU"),
        kind="offre",
        start_date=today + timedelta(days=3),
        slot="",
        start_time=None,
        end_time=None,
        **common,
    )


def _bexio_account(bexio, chief):
    """Le compte de l'entreprise, relié par la Direction, et l'article des heures."""
    bexio.company["name"] = "Compte bexio fictif"
    account = connect(bexio, chief)
    set_article(chief, account, bexio.articles[501] | {"intern_name": "Heures bexio fictives"})
    return account


def _in_bexio(team, office, bexio, account, client, interventions, sites) -> None:
    """Le client relié à son contact ; dans bexio, une facture envoyée pour chaque intervention et
    chaque chantier, et celle de leurs acomptes, d'un autre montant. ``build`` les fait relire
    comme la nuit : c'est l'application qui note ce que le bureau verra."""
    text = team.says("BEXIO")
    contact = bexio.add_contact(text)
    contact["nr"] = text
    contacts.link(client, contacts.read(account, contact["id"]), connection=account, actor=office)
    for field_name, items in (("intervention", interventions), ("worksite", sites)):
        for item in items:
            invoice = bexio.add_invoice(document_nr=text, status=8)  # envoyée
            Draft.objects.create(
                **{field_name: item},
                api_reference=f"{text}-{invoice['id']}",
                company_id=account.company_id,
                state=DraftState.DRAFT,
                bexio_id=invoice["id"],
                document_nr=text,
                prepared_by=office,
                prepared_at=timezone.now(),
            )
    paid = bexio.add_invoice(  # payée en partie
        document_nr=team.says("PRIX"), status=16, total=str(READ_IN_BEXIO)
    )
    bexio.add_payment(paid["id"], make.today().isoformat())


def _documents(team, office, intervention, site) -> None:
    """Rubrique « Documents » : montrés à l'équipe, à prix, et gardés par le bureau."""
    for target, shown in ((intervention, "INTERVENTION"), (site.building, "CHANTIER")):
        for kind, visible, prices in (
            (shown, True, False),
            ("PRIX", False, True),
            ("BUREAU", False, False),
        ):
            documents.add(
                [_pdf(team.says(kind))],
                target=target,
                actor=office,
                label=team.says(kind),
                team_visible=visible,
                has_prices=prices,
            )
