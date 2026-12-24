"""Fournisseur des chantiers (D-225) : étapes par intervenant, chiffres du bureau, accueil du
terrain ; requêtes bornées ; rien qui porte un prix, une facture ou un client (D-221)."""

from datetime import timedelta

import pytest

from apps.worksites import extras, services
from apps.worksites.provider import PROVIDER, deadlines
from tests.worksites import make

pytestmark = pytest.mark.django_db


@pytest.fixture
def week(bureau, technicien, technicien_b):
    """Trois chantiers de deux étapes, chacune pour deux intervenants."""
    today = make.today()
    for n in range(3):
        site = make.worksite(bureau, name=f"Villa {n}", team=[technicien, technicien_b])
        make.step(
            site,
            bureau,
            label="Dépose",
            start=today,
            end=today + timedelta(days=2),
            team=[technicien, technicien_b],
        )
        make.step(
            site,
            bureau,
            label="Pose",
            start=today + timedelta(days=3),
            team=[technicien, technicien_b],
        )
    return today


def test_spans_read_two_queries_whatever_their_number(week, django_assert_num_queries):
    with django_assert_num_queries(2):
        spans = PROVIDER.spans(week, week + timedelta(days=6), today=week)
    assert len(spans) == 12
    assert {span.rank for span in spans} == {"Étape 1 sur 2", "Étape 2 sur 2"}
    assert all(span.worker is not None for span in spans)


def test_spans_of_one_worker(week, technicien):
    spans = PROVIDER.spans(week, week, worker=technicien, today=week)
    assert {span.worker_id for span in spans} == {technicien.pk}
    assert {span.step for span in spans} == {"Dépose"}


def test_field_reads_two_queries(week, technicien, django_assert_num_queries):
    with django_assert_num_queries(2):
        found = PROVIDER.field(technicien, week)
    assert len(found.ahead) == 6 and found.late == ()


def test_field_late_steps_are_his_unfinished_past_steps(bureau, technicien, technicien_b):
    today = make.today()
    site = make.worksite(bureau)
    old = make.step(
        site,
        bureau,
        label="Ancienne",
        start=today - timedelta(days=9),
        end=today - timedelta(days=8),
        team=[technicien],
    )
    older = make.step(
        site,
        bureau,
        label="Plus ancienne",
        start=today - timedelta(days=12),
        end=today - timedelta(days=10),
        team=[technicien],
    )
    done = make.step(
        site, bureau, label="Finie", start=today - timedelta(days=5), team=[technicien]
    )
    make.finish(done, technicien)
    make.step(
        site, bureau, label="Autre équipe", start=today - timedelta(days=5), team=[technicien_b]
    )
    found = PROVIDER.field(technicien, today)
    assert [span.step for span in found.late] == [older.label, old.label]
    assert all(span.late for span in found.late)


def test_office_counts(bureau):
    today = make.today()
    running = make.worksite(bureau, name="En cours")
    make.step(running, bureau, start=today - timedelta(days=1), end=today + timedelta(days=1))
    finished = make.worksite(bureau, name="Terminé")
    make.finish(make.step(finished, bureau, start=today - timedelta(days=2)), bureau)
    invoiced = make.worksite(bureau, name="Facturé")
    make.finish(make.step(invoiced, bureau, start=today - timedelta(days=2)), bureau)
    services.set_invoice(invoiced, "FA-1", actor=bureau)
    cancelled = make.worksite(bureau, name="Annulé")
    make.step(cancelled, bureau, start=today - timedelta(days=1))
    services.cancel(cancelled, actor=bureau)
    found = PROVIDER.office(today, boxes=False)
    assert (found.running, found.to_invoice, found.active) == (1, 1, True)
    assert found.running_url.endswith("?etat=en-cours")
    assert found.deadlines_box is None


def test_office_without_boxes_reads_one_query(bureau, django_assert_num_queries):
    make.step(make.worksite(bureau), bureau)
    with django_assert_num_queries(1):
        PROVIDER.office(make.today(), boxes=False)


def test_extra_work_counts_are_read_only_when_the_billing_box_is_shown(
    bureau, django_assert_num_queries
):
    """Lot F7 (constat 4.1) : le tableau de bord reçoit la boîte sans l'afficher, aucune
    requête de plus ; « À facturer » la rend et lit les nombres en une requête groupée."""
    site = make.worksite(bureau)
    make.finish(make.step(site, bureau), bureau)
    extras.add(site, actor=bureau, text="Vanne fictive")
    # Échéances (étapes, offres à rendre de la spécification 025, R8, entretiens en retard,
    # D-780) et boîte du lot F7.
    with django_assert_num_queries(4):
        found = PROVIDER.office(make.today())
    lines = found.invoice_box.context["lines"]
    with django_assert_num_queries(1):
        rows, late = lines.rows, lines.after_invoice
    assert (rows[0].billable, rows[0].to_classify, late) == (0, 1, [])


def test_deadlines_ignore_done_steps_and_cancelled_worksites(bureau):
    # Un chantier facturé n'a que des étapes terminées : il n'y paraît donc jamais.
    today = make.today()
    site = make.worksite(bureau)
    open_step = make.step(site, bureau, label="Ouverte", start=today)
    make.finish(make.step(site, bureau, label="Finie", start=today), bureau)
    cancelled = make.worksite(bureau, name="Annulé")
    make.step(cancelled, bureau, label="Annulée", start=today)
    services.cancel(cancelled, actor=bureau)
    assert [line.step for line in deadlines(today)] == [open_step.label]


def test_nothing_for_the_field_carries_quote_or_client(week, technicien):
    texts = [
        str(value)
        for span in (
            *PROVIDER.spans(week, week + timedelta(days=6), today=week),
            *PROVIDER.field(technicien, week).ahead,
        )
        for value in vars(span).values()
    ]
    for secret in (make.QUOTE_REFERENCE, make.CLIENT, *make.QUOTE_AMOUNT_TEXTS):
        assert not any(secret in text for text in texts), secret
