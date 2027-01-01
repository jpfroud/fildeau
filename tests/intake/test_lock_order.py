"""Rattacher et détacher un bon prennent leurs verrous dans le même ordre (D-909) : l'intervention,
puis le bon. Dans l'ordre inverse, deux gestes croisés se bloquaient. Données fictives."""

import threading

import pytest
from django.db import connection, transaction

from apps.intake import services
from apps.intake.models import OrderStatus, ReceivedOrder
from apps.interventions.models import Intervention
from tests import factories
from tests.locks import wait_until_a_connection_waits_for_a_lock


@pytest.mark.django_db(transaction=True)
def test_attaching_waits_for_the_intervention_before_holding_the_bon(deposit, bureau):
    order, job = deposit(), factories.intervention(bureau)
    held, release, errors = threading.Event(), threading.Event(), []

    def run(action):
        try:
            action()
        except Exception as error:  # remonté par l'assertion ci-dessous
            errors.append(error)
        finally:
            connection.close()

    def hold():
        with transaction.atomic():
            Intervention.objects.select_for_update().get(pk=job.pk)
            held.set()
            release.wait(timeout=20)

    holder = threading.Thread(target=run, args=(hold,))
    holder.start()
    assert held.wait(timeout=10)
    attaching = threading.Thread(
        target=run, args=(lambda: services.attach(order, job, "BT-1", actor=bureau),)
    )
    attaching.start()
    try:
        wait_until_a_connection_waits_for_a_lock()
        # Comme « Détacher » : l'intervention est prise, le bon doit encore être libre.
        with transaction.atomic():
            ReceivedOrder.objects.select_for_update(nowait=True).get(pk=order.pk)
    finally:
        release.set()
        for thread in (holder, attaching):
            thread.join(timeout=30)
    assert errors == []
    order.refresh_from_db()
    assert order.status == OrderStatus.RATTACHE
