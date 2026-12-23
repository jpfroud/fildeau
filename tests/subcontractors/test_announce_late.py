"""Fin annoncée après la fin prévue (cahier de recette, V7 ; D-534).

Quand un sous-traitant annonce une fin qui dépasse la fin prévue de son étape, la Direction est
prévenue comme pour un retard (D-223) : cloche et téléphone, le numéro du chantier, le rang de
l'étape et les deux dates, jamais un nom, une adresse ou un prix. La fiche montre l'écart sur
l'étape. Une fin annoncée à la date prévue ou avant ne prévient personne. Données fictives.
"""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.notifications import push
from apps.notifications.models import Kind, Notification
from apps.worksites import services as worksite_services
from tests.worksites import make

pytestmark = pytest.mark.django_db


def today():
    return timezone.localdate()


@pytest.fixture
def site(bureau, technicien):
    return make.worksite(bureau, name="Villa Une", team=[technicien])


@pytest.fixture
def steps(site, bureau, subcontractor):
    """Deux étapes : la deuxième, celle du sous-traitant, finit dans cinq jours."""
    first = make.step(site, bureau, label="Démolition", start=today(), end=today())
    planned = today() + timedelta(days=5)
    his = make.step(
        site,
        bureau,
        label="Carrelage",
        start=today() + timedelta(days=1),
        end=planned,
        team=[subcontractor],
    )
    return first, his


def test_an_end_after_the_planned_one_warns_the_direction_with_both_dates(
    site, steps, subcontractor, direction, bureau, technicien
):
    _, his = steps
    planned, announced = his.end_date, his.end_date + timedelta(days=3)
    worksite_services.announce_end(his, actor=subcontractor, end=announced, note="Livraison")
    notes = list(Notification.objects.filter(kind=Kind.WORKSITE_LATE))
    assert [note.recipient for note in notes] == [direction]
    assert notes[0].worksite == site
    assert notes[0].text == (
        f"Chantier n° {site.number} : étape 2, fin annoncée le {announced:%d.%m.%Y} "
        f"(fin prévue le {planned:%d.%m.%Y})"
    )
    # Sur le téléphone, jamais « en retard » : la date prévue n'est pas encore passée (R39-11).
    assert push._device(notes[0], site.number) == f"Fin de chantier repoussée n° {site.number}"
    # Ni nom, ni adresse, ni libellé, ni remarque (D-095, D-223).
    for word in ("Villa", "Carrelage", "Livraison", "Sam", "Exemple"):
        assert word not in notes[0].text


def test_an_end_on_or_before_the_planned_one_warns_nobody(steps, subcontractor, direction):
    _, his = steps
    worksite_services.announce_end(his, actor=subcontractor, end=his.end_date)
    worksite_services.announce_end(his, actor=subcontractor, end=his.end_date - timedelta(days=1))
    assert not Notification.objects.filter(kind=Kind.WORKSITE_LATE).exists()


def test_changing_only_the_remark_does_not_warn_again(steps, subcontractor, direction):
    """Revue GStack du lot (D-539) : la même fin avec une autre remarque ne prévient pas la
    Direction une deuxième fois ; une autre date au-delà de la fin prévue, si."""
    _, his = steps
    late = his.end_date + timedelta(days=3)
    worksite_services.announce_end(his, actor=subcontractor, end=late, note="Livraison")
    worksite_services.announce_end(his, actor=subcontractor, end=late, note="Livraison lundi")
    assert Notification.objects.filter(kind=Kind.WORKSITE_LATE).count() == 1
    worksite_services.announce_end(his, actor=subcontractor, end=late + timedelta(days=1))
    assert Notification.objects.filter(kind=Kind.WORKSITE_LATE).count() == 2


def test_the_step_shows_the_gap_to_its_planned_end(
    site, steps, subcontractor, subcontractor_client, login_client, bureau
):
    _, his = steps
    worksite_services.announce_end(his, actor=subcontractor, end=his.end_date + timedelta(days=3))
    gap = "3 jours après la fin prévue"
    for viewer in (subcontractor_client, login_client(bureau)):
        assert gap in viewer.get(reverse("worksites:detail", args=[site.number])).content.decode()
    worksite_services.announce_end(his, actor=subcontractor, end=his.end_date)
    page = login_client(bureau).get(reverse("worksites:detail", args=[site.number]))
    assert "après la fin prévue" not in page.content.decode()
