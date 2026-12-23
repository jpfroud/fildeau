"""« J'ai pris au dépôt » tel qu'on s'en sert (recette du 22.12.2026, R50-2 à R50-4, D-688) :
le travail d'où l'on vient tient sur une ligne, un refus se lit en rouge avec le bandeau commun, et
une prise annulée laisse la page sur le même travail. Données fictives."""

import re
import uuid
from datetime import timedelta

import pytest
from django.db import connection
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.stock import forms, queries, services
from apps.stock.models import Article, Kind, Movement
from tests import factories, field_ends
from tests.pages import as_read
from tests.worksites import make

pytestmark = pytest.mark.django_db

URL = reverse("stock:take")
BANNER = "Rien n'est enregistré : corrigez les éléments signalés."


def page(response) -> str:
    assert response.status_code == 200
    return as_read(response.content.decode())


def send(client, article, *, pour="", quantity="2", **extra):
    data = {
        "token": str(uuid.uuid4()),
        "article": article.pk,
        "unit": article.unit,
        "quantity": quantity,
        "pour": pour,
    }
    return client.post(URL, data, **extra)


def block(html: str, start: str, end: str) -> str:
    begin = html.index(start)
    return html[begin : html.index(end, begin) + len(end)]


def target(html: str) -> str:
    """Le bloc « Pour » du formulaire."""
    return block(html, '<details class="take-for', "</details>")


def summary(html: str) -> str:
    """Ce que dit la ligne « Pour », sans ses balises."""
    text = re.sub(r"<[^>]+>", "", block(target(html), "<summary", "</summary>"))
    return " ".join(text.split())


def choices(html: str) -> list[str]:
    return re.findall(r'name="pour" value="([^"]+)"', target(html))


# Pour quoi (R50-2) ------------------------------------------------------------------------------


def test_from_a_job_what_the_take_is_for_holds_on_one_line(field, item, job):
    html = page(field.get(URL, {"article": item.pk, "intervention": job.number}))
    assert target(html).startswith('<details class="take-for">')
    assert summary(html) == escape(f"Pour : {job.title} · Changer")
    assert f'value="intervention-{job.number}" checked' in target(html)
    # La ligne le dit déjà, et suit un autre choix : le titre ne le répète pas.
    assert 'class="head-context"' not in html
    assert 'class="head-context"' in page(field.get(URL, {"intervention": job.number}))


def test_from_a_worksite_too(field, item, site):
    html = page(field.get(URL, {"article": item.pk, "chantier": site.number}))
    assert summary(html) == escape(f"Pour : {site.name} · Changer")


def test_from_the_menu_the_list_is_open_and_asks(field, item, job):
    html = page(field.get(URL, {"article": item.pk}))
    assert target(html).startswith('<details class="take-for" open>')
    assert " checked" not in target(html)


def test_a_target_outside_his_lists_leaves_the_list_open(field, item, technicien_b, bureau):
    other = factories.planned(bureau, [technicien_b], timezone.localdate())
    html = page(field.get(URL, {"article": item.pk, "intervention": other.number}))
    assert target(html).startswith('<details class="take-for" open>')
    assert other.number not in html


def test_the_work_of_the_day_comes_first(field, bureau, technicien, item):
    """Aujourd'hui (dépannages puis chantiers), puis les autres : ceux à venir avant ceux dont la
    date est passée, le jour le plus proche d'abord."""
    today = timezone.localdate()

    def planned(days, **extra):
        return factories.planned(bureau, [technicien], today + timedelta(days=days), **extra)

    past, yesterday, later, tomorrow = (planned(days) for days in (-9, -1, 5, 1))
    afternoon, morning = planned(0, slot="apres_midi"), planned(0)
    several_days = planned(-2, end=today + timedelta(days=2))
    waiting = make.worksite(bureau, name="Villa A d'essai", team=[technicien])
    make.step(waiting, bureau, start=today + timedelta(days=3))
    running = make.worksite(bureau, name="Villa B d'essai", team=[technicien])
    make.step(running, bureau, start=today)
    html = page(field.get(URL, {"article": item.pk}))
    assert choices(html) == [
        *(
            f"intervention-{job.number}"
            for job in sorted((morning, several_days), key=lambda job: job.number)
        ),
        f"intervention-{afternoon.number}",
        f"chantier-{running.number}",
        *(f"intervention-{job.number}" for job in (tomorrow, later, yesterday, past)),
        f"chantier-{waiting.number}",
        forms.NOTHING,
    ]
    assert html.index(escape("Aujourd'hui")) < html.index("Autres travaux")


def test_without_work_today_no_group_is_named(field, bureau, technicien, item):
    factories.planned(bureau, [technicien], timezone.localdate() + timedelta(days=1))
    html = target(page(field.get(URL, {"article": item.pk})))
    assert escape("Aujourd'hui") not in html and "Autres travaux" not in html


def finished(job, worker, *, yesterday=False):
    field_ends.finish(job, actor=worker, token=uuid.uuid4())
    if yesterday:  # un passage ne se modifie pas par le code (D-191) : la date, en base seulement
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE interventions_visit SET recorded_at = recorded_at - interval '1 day' "
                "WHERE intervention_id = %s",
                [job.pk],
            )
    return job


def test_a_job_finished_today_is_offered_with_its_state(
    field, bureau, technicien, technicien_b, item
):
    """Recette R60-1 (D-809) : le siphon pris et oublié se note encore, après la signature. Ni
    celui d'hier, ni celui d'un collègue seul, ni une fin faite au bureau."""
    today = timezone.localdate()
    mine = finished(factories.planned(bureau, [technicien], today), technicien)
    # Prévu hier, signé aujourd'hui par le collègue du même travail : du jour aussi.
    late = factories.planned(bureau, [technicien, technicien_b], today - timedelta(days=1))
    finished(late, technicien_b)
    still_open = factories.planned(bureau, [technicien], today, slot="apres_midi")
    old = factories.planned(bureau, [technicien], today - timedelta(days=1))
    finished(old, technicien, yesterday=True)
    finished(factories.planned(bureau, [technicien_b], today), technicien_b)
    factories.force_status(factories.planned(bureau, [technicien], today), "terminee")
    html = page(field.get(URL, {"article": item.pk}))
    offered = sorted((mine, late), key=lambda job: job.number)
    assert choices(html) == [
        f"intervention-{still_open.number}",
        *(f"intervention-{job.number}" for job in offered),
        forms.NOTHING,
    ]
    assert target(html).count("<span>Terminée</span>") == 2
    said = page(send(field, item, pour=f"intervention-{mine.number}", follow=True))
    assert escape(f"d'essai 40 mm, pour l'intervention {mine.number}.") in said


@pytest.mark.parametrize("status", ["facturee", "non_facturable"])
def test_the_list_never_tells_that_the_office_closed_the_job(
    field, bureau, technicien, item, status
):
    job = finished(factories.planned(bureau, [technicien], timezone.localdate()), technicien)
    before = target(page(field.get(URL, {"article": item.pk})))
    factories.force_status(job, status)
    assert target(page(field.get(URL, {"article": item.pk}))) == before
    html = page(send(field, item, pour=f"intervention-{job.number}"))
    assert "Cette intervention est close : dites-le au bureau." in html
    assert "factur" not in html.lower() and "CHF" not in html
    assert not Movement.objects.filter(kind=Kind.TAKE).exists()


# Refus (R50-3) ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"quantity": ""}, "nombre"),
        ({"quantity": "abc"}, "nombre"),
        ({"quantity": "0"}, "La quantité doit être plus grande que 0."),
        ({"pour": ""}, forms.CHOOSE_TARGET),
        ({"pour": "facture-12"}, forms.CHOOSE_TARGET),
        ({"pour": "intervention-1999-9999"}, services.GONE_INTERVENTION),
    ],
)
def test_a_refusal_is_red_with_the_common_banner(field, item, values, message):
    html = page(send(field, item, **({"pour": forms.NOTHING} | values)))
    assert f"<p>{BANNER}</p>" in block(html, '<div class="errors" role="alert">', "</div>")
    # Près de son champ, comme sur toutes les pages : la liste d'erreurs rouge de Django.
    assert message in html[html.index('<ul class="errorlist"') :].replace("&#x27;", "'")
    assert "field-error" not in html
    assert not Movement.objects.filter(kind=Kind.TAKE).exists()


def test_a_refused_target_shows_the_whole_list(field, item, job):
    """Le message est dans la liste : elle s'ouvre, même si un travail était choisi."""
    factories.force_status(job, "a_poursuivre")
    html = page(send(field, item, pour=f"intervention-{job.number}"))
    assert target(html).startswith('<details class="take-for has-error" open>')
    assert 'class="errorlist"' in target(html)


def test_a_refused_quantity_keeps_the_target_on_its_line(field, item, job):
    html = page(send(field, item, pour=f"intervention-{job.number}", quantity="abc"))
    assert target(html).startswith('<details class="take-for">')
    assert summary(html) == escape(f"Pour : {job.title} · Changer")
    assert 'value="abc"' in html and "Quantité (pce)" in html


def test_an_article_that_can_no_longer_be_taken_says_so_in_the_banner(field, bureau, item):
    Article.objects.filter(pk=item.pk).update(archived_at=timezone.now(), archived_by=bureau)
    html = page(send(field, item, pour=forms.NOTHING))
    banner = block(html, '<div class="errors" role="alert">', "</div>")
    assert escape(BANNER) in banner or BANNER in banner
    assert services.ARCHIVED in banner


# Annuler une prise (R50-4) ----------------------------------------------------------------------


def taken(actor, article, **where) -> Movement:
    return services.take(
        actor=actor, article=article, quantity="2", unit=article.unit, token=uuid.uuid4(), **where
    ).movement


def test_cancelling_asks_first_and_never_says_annuler_alone(field, technicien, item, job):
    movement = taken(technicien, item, intervention=job)
    html = page(field.get(URL))
    today = block(html, '<section class="take-today"', "</section>")
    url = reverse("stock:take_cancel", args=[movement.pk])
    assert today.index("<details") < today.index(f'action="{url}"') < today.index("</details>")
    question = re.sub(r"<[^>]+>", "", block(today, "<form", "</form>"))
    assert escape(f"Annuler la prise de 2 pce {item.name}") in question
    assert "Le matériel revient au dépôt" in question and job.number in question
    assert "Garder la prise" in question
    words = [" ".join(word.split()) for word in re.findall(r">([^<>]+)<", today)]
    assert "Annuler" not in words


@pytest.mark.parametrize("kind", ["intervention", "chantier"])
def test_after_a_cancelled_take_the_page_stays_on_the_same_job(
    field, technicien, item, job, site, kind
):
    """Prise par erreur : on l'annule et l'on prend le bon article, pour le même travail."""
    work = job if kind == "intervention" else site
    movement = taken(technicien, item)
    html = page(field.get(URL, {kind: work.number}))
    form = block(html[html.index("take-today") :], "<form", "</form>")
    assert f'<input type="hidden" name="{kind}" value="{work.number}">' in form
    url, stays = reverse("stock:take_cancel", args=[movement.pk]), f"{URL}?{kind}={work.number}"
    response = field.post(url, {kind: work.number})
    assert (response.status_code, response["Location"]) == (302, stays)
    # Refusée (déjà annulée), la page y reste aussi ; envoyée par HTMX de même.
    response = field.post(url, {kind: work.number}, HTTP_HX_REQUEST="true")
    assert response["HX-Redirect"] == stays


def test_the_cancelled_take_says_it_is_back(field, technicien, item):
    movement = taken(technicien, item)
    html = page(field.post(reverse("stock:take_cancel", args=[movement.pk]), follow=True))
    assert escape(f"Prise annulée : 2 pce {item.name}, de retour au dépôt.") in html
    assert queries.todays_takes(technicien) == []
