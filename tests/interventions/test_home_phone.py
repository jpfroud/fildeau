"""Accueil du téléphone (D-119 ; spec 007, US5, FR-040 à FR-043, SC-005 ; lot F1, T027).

Le bureau reçoit, dans la même page que le tableau de bord, l'accueil du téléphone : la feuille
de style montre l'un au téléphone, l'autre sur grand écran (contrôlé par les tests E2E). Le
technicien n'a que l'accueil du téléphone, sans aucun bloc du bureau : ces blocs ne sont pas
produits (tests négatifs).
"""

import re
from datetime import UTC, date, datetime, time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core import sections
from apps.core.audit import record
from apps.core.models import AuditEntry
from apps.interventions import activities, planning, timekeeping
from apps.interventions.models import Intervention, Priority, Status, TimeEntry
from apps.worksites import services as worksite_services
from tests import factories, pages
from tests.worksites import make

pytestmark = pytest.mark.django_db

# Pages et actions du bureau : jamais dans l'accueil d'un technicien (FR-042, SC-005).
OFFICE_ONLY = (
    "intake:inbox",
    "billing:tracking",
    "billing:to_invoice",
    "billing:to_reschedule",
    "planning:month",
    "interventions:list",
    "directory:index",
    "staff:list",
    "fleet:map",
    "fleet:vehicles",
    "tables:index",
    "site_settings",
    "interventions:create",
)
QUICK = {
    # Lot F8 (FR-001) : la tuile « Documents » suit « Employés », comme le menu du bureau.
    # Lot F9 (spec 017) : « Dépôt » après « Documents », « J'ai pris au dépôt » au terrain.
    "technicien": [
        "worksites:list",
        "field:planning",
        "documents:list",
        "stock:take",
        "chat:groups",
    ],
    "bureau": [
        "intake:inbox",
        "billing:tracking",
        "worksites:list",
        "planning:month",
        "staff:list",
        "documents:list",
        "stock:index",
        "fleet:map",
        "fleet:vehicles",
        "chat:groups",
        "tables:index",
    ],
    "direction": [
        "intake:inbox",
        "billing:tracking",
        "worksites:list",
        "planning:month",
        "staff:list",
        "documents:list",
        "stock:index",
        "fleet:map",
        "fleet:vehicles",
        "chat:groups",
        "tables:index",
        "site_settings",
    ],
}

# Contrat de non-régression du lot F12 (revue R8) : les tuiles de l'« Accès rapide » de chaque
# rôle, icône et adresse, dans l'ordre ; « Géolocalisation » garde son adresse et son libellé.
QUICK_BY_ROLE = {
    "technicien": [
        ("i-helmet", "/chantiers/"),
        ("i-calendar", "/mes-interventions/"),  # une icône par sens (T-A23)
        ("i-folder", "/documents/"),
        ("i-box", "/depot/pris/"),
        ("i-chat", "/discussions/"),
    ],
    "bureau": [
        ("i-clipboard", "/bons/"),
        ("i-wrench", "/suivi/"),
        ("i-helmet", "/chantiers/"),
        ("i-calendar", "/planning/mois/"),
        ("i-users", "/employes/"),
        ("i-folder", "/documents/"),
        ("i-box", "/depot/"),
        ("i-pin", "/geolocalisation/"),
        ("i-van", "/geolocalisation/vehicules/"),
        ("i-chat", "/discussions/"),
        ("i-chart", "/tableaux/"),
    ],
}
QUICK_BY_ROLE["direction"] = [*QUICK_BY_ROLE["bureau"], ("i-gear", "/reglages/")]


def _home(client) -> str:
    return client.get(reverse("home")).content.decode()


def _phone(page: str) -> str:
    """L'accueil du téléphone du bureau : après le tableau de bord, avant la barre d'onglets."""
    return page[page.index('<div class="home-phone">') : page.index('<nav class="tabbar"')]


def _block(page: str, pattern: str) -> str:
    return re.search(pattern, page, re.S).group(0)


def _hrefs(block: str) -> list[str]:
    return re.findall(r'href="([^"]+)"', block)


def _unique_ids(page: str) -> bool:
    ids = re.findall(r'\sid="([^"]+)"', page)
    return len(ids) == len(set(ids))


def test_office_gets_the_phone_home_after_the_dashboard(login_client, bureau, technicien):
    job = factories.planned(bureau, [technicien], planning.today())
    page = _home(login_client(bureau))
    desk = page[page.index('<div class="home-desk">') : page.index('<div class="home-phone">')]
    phone = _phone(page)
    assert "<h1>Tableau de bord</h1>" in desk and "Bonjour" not in desk
    markers = [
        "Bonjour Basile",
        'aria-label="Chiffres du bureau"',
        f'href="{reverse("interventions:create")}"',
        'id="acces-rapide"',
        'id="activites"',
    ]
    positions = [phone.index(marker) for marker in markers]
    assert positions == sorted(positions)
    assert "Nouvelle intervention" in phone
    # Ce compte du bureau n'intervient pas : ni « Mes interventions du jour », ni photos (FR-040).
    assert "Mes interventions du jour" not in phone and "Ajouter des photos" not in phone
    activity_list = _block(phone, r'<ul class="activity-list">.*?</ul>')
    assert reverse("interventions:detail", args=[job.number]) in _hrefs(activity_list)
    # Deux accueils dans une page : aucun identifiant en double (lecteurs d'écran, axe).
    assert _unique_ids(page)


@pytest.mark.parametrize(("who", "copies"), [("direction", 2), ("bureau", 2), ("technicien", 1)])
def test_the_date_of_a_home_is_written_in_full(monkeypatch, request, login_client, who, copies):
    """s1-07, s1-13 (D-604) : « Mardi 17 novembre 2026 » sous « Tableau de bord » et sous
    « Bonjour », jamais « Mardi 17.11.2026 » ; l'accueil du sous-traitant a son propre essai."""
    monkeypatch.setattr(planning, "today", lambda: date(2026, 11, 17))
    page = _home(login_client(request.getfixturevalue(who)))
    assert page.count('<p class="page-date">Mardi 17 novembre 2026</p>') == copies
    assert "Mardi 17.11.2026" not in page


def test_office_tiles_count_the_day_and_its_urgent_ones(login_client, bureau, technicien):
    today = planning.today()
    factories.planned(bureau, [technicien], today, "matin", priority=Priority.URGENT)
    factories.planned(bureau, [technicien], today, "apres_midi")
    factories.planned(bureau, [technicien], today + timedelta(days=7), priority=Priority.URGENT)
    factories.intervention(bureau)  # à planifier
    phone = _phone(_home(login_client(bureau)))
    tiles = _block(phone, r'<ul class="mini-tiles" aria-label="Chiffres du bureau">.*?</ul>')
    # Les compteurs du tableau de bord (lot F5, D-220) : « Chantiers en cours » en deuxième,
    # « À planifier » en troisième ; « À reprogrammer » passe en nombre rouge du menu.
    assert re.findall(r'<span class="count">(\d+)</span>', tiles) == ["2", "0", "1", "0"]
    assert '<span class="visually-hidden">dont </span>1 urgente</span>' in tiles
    assert _hrefs(tiles) == [
        reverse("planning:day"),
        reverse("worksites:list") + "?etat=en-cours",
        reverse("interventions:list"),
        reverse("billing:to_invoice"),
    ]
    # « À facturer » : le document coché du tableau de bord du bureau, pas un ticket (N-G4).
    assert f'<a class="mini-tile i-report" href="{reverse("billing:to_invoice")}">' in tiles
    assert "i-receipt" not in tiles


def test_office_tiles_show_no_urgent_flag_without_urgent_of_the_day(
    login_client, bureau, technicien
):
    factories.planned(bureau, [technicien], planning.today())
    factories.intervention(bureau, priority=Priority.URGENT)  # urgente, mais pas du jour
    assert "tile-flag" not in _phone(_home(login_client(bureau)))


@pytest.mark.parametrize("role", QUICK_BY_ROLE)
def test_quick_access_of_each_role_is_unchanged(role, request, login_client):
    quick = _block(
        _home(login_client(request.getfixturevalue(role))), r'<ul class="quick-grid">.*?</ul>'
    )
    tiles = re.findall(r'<a class="quick-link (i-[\w-]+)" href="([^"]+)">', quick)
    assert tiles == QUICK_BY_ROLE[role]
    # R-138 : « Carte » sur la tuile (décision 10) ; le menu garde « Géolocalisation ».
    assert ("Carte</a>" in quick) is (role != "technicien")


@pytest.mark.parametrize("role", ["technicien", "bureau", "direction"])
def test_quick_access_holds_only_what_the_role_may_open(role, request, login_client):
    user = request.getfixturevalue(role)
    views = [link.view for link in sections.quick_links(user)]
    assert views == QUICK[role]
    client = login_client(user)
    for name in views:
        # « Tableaux » (lot F15) mène à son premier tableau : la page finale doit répondre.
        assert client.get(reverse(name), follow=True).status_code == 200, name
    quick = _block(_home(client), r'<ul class="quick-grid">.*?</ul>')
    assert _hrefs(quick) == [reverse(name) for name in views]


def test_office_worker_in_the_field_has_one_depot_tile(login_client, make_user):
    """Lot F9 (revue R4) : une personne du bureau qui va sur le terrain n'a qu'une tuile
    « Dépôt », celle de la liste du bureau (« J'ai pris » est dans sa barre de liste)."""
    user = make_user("bureau.terrain.test", role="bureau", is_field_worker=True)
    views = [link.view for link in sections.quick_links(user)]
    assert views.count("stock:index") == 1 and "stock:take" not in views
    assert views.index("documents:list") + 1 == views.index("stock:index")
    quick = _block(_home(login_client(user)), r'<ul class="quick-grid">.*?</ul>')
    assert reverse("stock:index") in _hrefs(quick) and reverse("stock:take") not in _hrefs(quick)


def test_technician_home_has_no_office_block(login_client, bureau, technicien):
    job = factories.planned(bureau, [technicien], planning.today(), priority=Priority.URGENT)
    finished = factories.planned(bureau, [technicien], planning.today() + timedelta(days=7))
    factories.force_status(finished, Status.FACTUREE)
    response = login_client(technicien).get(reverse("home"))
    page = response.content.decode()
    assert "Accès rapide" in page and job.number in page
    for name in OFFICE_ONLY:
        assert f'href="{reverse(name)}"' not in page, name
    absent = (
        "Nouvelle intervention",
        "Dernières activités",
        "activity",
        "Demande reçue",
        "Intervention planifiée",
        "À facturer",
        "Facturée",
        "Suivi",
        "Répertoire",
        "home-desk",
        "home-phone",
        "tile-flag",
    )
    pages.assert_absent(page, absent)
    # Les blocs du bureau ne sont pas calculés pour lui (FR-042).
    assert "activities" not in response.context and "summary" not in response.context


def test_add_photos_leads_to_each_intervention_in_progress(
    login_client, bureau, technicien, technicien_b
):
    """FR-040 : « Ajouter des photos » dans la carte de chaque intervention en cours du jour, comme
    « Démarrer » dans la sienne (T-E1, D-359), « Terminer » si le rendez-vous est passé (R-26) ;
    plus rien entre les tuiles et la liste."""
    started = factories.planned(bureau, [technicien], planning.today(), "matin")
    factories.force_status(started, Status.EN_COURS)
    factories.planned(bureau, [technicien], planning.today(), "apres_midi")  # pas démarrée
    past = factories.planned(bureau, [technicien], planning.today() - timedelta(days=3))
    factories.force_status(past, Status.EN_COURS)  # rendez-vous passé, toujours en cours
    elsewhere = factories.planned(bureau, [technicien_b], planning.today(), "matin")
    factories.force_status(elsewhere, Status.EN_COURS)  # en cours, mais pas la sienne
    client = login_client(technicien)
    page = _home(client)
    cards = re.findall(r'<li class="job[^"]*">.*?</li>', page, flags=re.S)
    with_photos = [card for card in cards if "Ajouter des photos" in card]
    assert [_hrefs(card)[-1] for card in with_photos] == [
        reverse("field:photos", args=[started.number])
    ]
    # Rendez-vous passé, toujours en cours : « Terminer », comme dans « Mon planning » (R-26).
    finish = [card for card in cards if ">Terminer<" in card]
    assert [_hrefs(card)[-1] for card in finish] == [reverse("field:visit", args=[past.number])]
    assert started.number in with_photos[0] and past.number in finish[0]
    assert "home-actions" not in page
    assert client.get(reverse("field:photos", args=[started.number])).status_code == 200
    # Plus rien en cours : plus de bouton.
    for job in (started, past):
        factories.force_status(job, Status.TERMINEE)
    assert "Ajouter des photos" not in _home(client)


def test_office_worker_who_intervenes_sees_his_day_and_photos(login_client, make_user, bureau):
    worker = make_user("bureau.terrain.test", role="bureau", first_name="Bea", is_field_worker=True)
    job = factories.planned(bureau, [worker], planning.today())
    factories.force_status(job, Status.EN_COURS)
    page = _home(login_client(worker))
    phone = _phone(page)
    assert "Mes interventions du jour" in phone and job.number in phone
    assert reverse("field:photos", args=[job.number]) in _hrefs(phone)
    quick = _block(phone, r'<ul class="quick-grid">.*?</ul>')
    assert reverse("field:planning") in _hrefs(quick)
    assert _unique_ids(page)


def test_latest_activities_are_the_last_ten_events(bureau):
    jobs = [factories.intervention(bureau) for _ in range(activities.SIZE + 1)]
    found = activities.latest(Intervention.objects.all())
    assert [activity.intervention for activity in found] == jobs[::-1][: activities.SIZE]
    assert {(a.text, a.icon, a.who) for a in found} == {
        ("Demande reçue", "i-clipboard", "Basile Bureau")
    }


@pytest.mark.parametrize(
    ("action", "new", "text"),
    [
        ("intervention.status", "Planifiée", "Intervention planifiée"),
        ("intervention.status", "En cours", "Intervention démarrée"),
        ("intervention.status", "Terminée", "Intervention terminée"),
        ("intervention.status", "À poursuivre", "Mise « À poursuivre »"),
        ("intervention.status", "Facturée", "Intervention facturée"),
        ("intervention.status", "Statut inconnu", "Changement d'état"),
        (
            "visit.record",
            "Passage 1 · Intervention terminée · Signature du client · récapitulatif SHA-256 0",
            "Bon signé par le client",
        ),
        (
            "visit.record",
            "Passage 2 · À poursuivre · Client absent · récapitulatif SHA-256 0",
            "Passage noté, client absent",
        ),
        (
            "visit.record",
            "Passage 3 · À poursuivre · Refus de signer · récapitulatif SHA-256 0",
            "Passage noté, refus de signer",
        ),
    ],
)
def test_each_event_reads_as_a_short_sentence(bureau, action, new, text):
    job = factories.intervention(bureau)
    record(action, object_type="intervention", object_id=job.pk, field="status", new_value=new)
    latest = activities.latest(Intervention.objects.all())[0]
    assert (latest.text, latest.who, latest.intervention) == (text, "Système", job)


def _planned(job, actor, at):
    return AuditEntry.objects.create(
        action="intervention.status",
        actor=actor,
        object_type="intervention",
        object_id=str(job.pk),
        field="status",
        new_value="Planifiée",
        at=at,
    )


def test_created_and_planned_together_make_one_card(bureau, make_user):
    """R-137 : une demande créée avec son rendez-vous (même personne, même minute) fait une seule
    carte « Reçue et planifiée » ; planifiée plus tard, ou par une autre personne, deux cartes."""
    together, later, other = (factories.intervention(bureau) for _ in range(3))
    created = {
        entry.object_id: entry.at
        for entry in AuditEntry.objects.filter(action="intervention.create")
    }
    _planned(together, bureau, created[str(together.pk)] + timedelta(seconds=40))
    _planned(later, bureau, created[str(later.pk)] + timedelta(minutes=5))
    _planned(other, make_user("direction"), created[str(other.pk)] + timedelta(seconds=10))
    found = {
        (activity.intervention.pk, activity.text)
        for activity in activities.latest(Intervention.objects.all())
    }
    assert found == {
        (together.pk, "Reçue et planifiée"),
        (later.pk, "Intervention planifiée"),
        (later.pk, "Demande reçue"),
        (other.pk, "Intervention planifiée"),
        (other.pk, "Demande reçue"),
    }


def test_merged_cards_still_fill_the_ten_places(bureau):
    """Une carte réunie n'en retire pas une autre : toujours dix cartes quand il y a de quoi."""
    jobs = [factories.intervention(bureau) for _ in range(activities.SIZE)]
    for job in jobs:
        entry = AuditEntry.objects.get(action="intervention.create", object_id=str(job.pk))
        _planned(job, bureau, entry.at + timedelta(seconds=5))
    found = activities.latest(Intervention.objects.all())
    assert len(found) == activities.SIZE
    assert {activity.text for activity in found} == {"Reçue et planifiée"}


def test_other_journal_lines_are_not_activities(bureau):
    job = factories.intervention(bureau)
    record(
        "intervention.update",
        actor=bureau,
        object_type="intervention",
        object_id=job.pk,
        field="description",
        new_value="Autre description fictive.",
    )
    record("auth.login", actor=bureau)
    assert [a.text for a in activities.latest(Intervention.objects.all())] == ["Demande reçue"]


def test_back_to_invoicing_and_the_bexio_invoice_are_named(bureau):
    """R23-17 : « Remettre à facturer » n'est pas une intervention terminée, et la facture passée
    toute seule par bexio se lit aussi."""
    job = factories.intervention(bureau)
    for action, actor, old, new in (
        ("bexio.invoiced", None, Status.TERMINEE, Status.FACTUREE),
        ("intervention.status", bureau, Status.FACTUREE, Status.TERMINEE),
    ):
        record(
            action,
            actor=actor,
            object_type="intervention",
            object_id=job.pk,
            field="status",
            old_value=old.label,
            new_value=new.label,
        )
    found = activities.latest(Intervention.objects.all())
    assert [(a.text, a.who) for a in found[:2]] == [
        ("Remise à facturer", bureau.display_name),
        ("Intervention facturée", "Système"),
    ]


def test_without_the_hours_app_the_counter_shows_entered_minutes_without_link(
    login_client, bureau, technicien
):
    """Sans fournisseur des heures (lot F6, FR-007) : les minutes saisies du jour, sans lien,
    comme avant le lot."""
    job = factories.planned(bureau, [technicien], planning.today())
    TimeEntry.objects.create(
        intervention=job,
        worker=technicien,
        day=planning.today(),
        duration_minutes=90,
        entered_by=technicien,
    )
    with timekeeping.use():
        page = _home(login_client(technicien))
    assert '<li class="mini-tile i-clock"><span class="count">1 h 30</span>' in page
    assert 'href="/profil/heures/"' not in page


@pytest.fixture
def monday(monkeypatch):
    """Lundi 21 décembre 2026, 10 h à Genève : dates et heures fixes, objets créés compris."""
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 21, 9, 0, tzinfo=UTC))
    return date(2026, 12, 21)


def _steps_and_a_job_of_the_day(bureau, technicien, day):
    """Une étape « Toute la journée », une de 13:30 à 16:00 et un dépannage de 08:00 à 10:00."""
    site = make.worksite(bureau, name="Villa de la journée")
    make.step(site, bureau, label="Pose du jour", start=day, end=day, team=[technicien])
    worksite_services.add_step(
        site,
        actor=bureau,
        label="Raccords tardifs",
        start_date=day,
        end_date=day,
        team=[technicien],
        slot="heure",
        start_time=time(13, 30),
        end_time=time(16, 0),
    )
    return factories.planned(
        bureau, [technicien], day, "heure", start_time=time(8, 0), end_time=time(10, 0)
    )


def _names(items) -> list:
    return [
        item.span.step if isinstance(item, planning.SiteCard) else item.intervention.number
        for item in items
    ]


def test_the_day_of_a_technician_follows_the_order_of_the_day(
    monday, login_client, bureau, technicien
):
    """Spec 024 (R7, FR-012) et D-359 réunies (D-531) : aujourd'hui, le dépannage à démarrer
    en tête (s1-07), puis ses étapes et ses autres dépannages par la clé des rendez-vous :
    l'étape « Toute la journée » avant l'étape de 13:30 ; le moment écrit, rien pour la
    journée. Même ordre dans sa semaine ; un autre jour, sans tête : l'étape « Toute la
    journée », le dépannage de 08:00, puis l'étape de 13:30."""
    day = monday
    job = _steps_and_a_job_of_the_day(bureau, technicien, day)
    expected = [job.number, "Pose du jour", "Raccords tardifs"]
    assert _names(planning.worker_lists(technicien, today=day).today_items) == expected
    (monday,) = planning.worker_week(technicien, day, today=day).days
    assert _names(monday.items) == expected
    (other,) = planning.worker_week(technicien, day, today=day - timedelta(days=1)).days
    assert _names(other.items) == ["Pose du jour", job.number, "Raccords tardifs"]
    page = _home(login_client(technicien))
    assert page.index(job.number) < page.index("Pose du jour") < page.index("Raccords tardifs")
    # Sous son jour, l'horloge et l'heure comme un dépannage ; les dates sont lues (R10-15, D-820).
    assert page.count("ws-job-moment") == 1
    clock = '<span class="job-when i-clock"><span><span class="job-time ws-job-moment">'
    assert f"{clock}13:30 – 16:00</span>" in page


def test_a_step_comes_before_a_job_of_the_same_moment(monday, bureau, technicien):
    """R7 : à clé égale (deux « Matin »), l'étape passe avant le dépannage ; aujourd'hui, le
    dépannage à démarrer reste en tête (D-359, D-531)."""
    day = monday
    site = make.worksite(bureau)
    worksite_services.add_step(
        site,
        actor=bureau,
        label="Dépose",
        start_date=day,
        end_date=day,
        team=[technicien],
        slot="matin",
    )
    job = factories.planned(bureau, [technicien], day, "matin")
    lists = planning.worker_lists(technicien, today=day)
    assert _names(lists.today_items) == [job.number, "Dépose"]
    (other,) = planning.worker_week(technicien, day, today=day - timedelta(days=1)).days
    assert _names(other.items) == ["Dépose", job.number]
