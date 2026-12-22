"""L'horloge figée des essais atteint aussi les valeurs par défaut des modèles.

``default=timezone.now`` garde la fonction prise à l'import ; ``tests/conftest.py``
(``_model_defaults_follow_the_clock``) fait calculer ces valeurs avec ``timezone.now`` relu à
chaque appel, sans changer les champs. Sans cela, une demande créée sous une horloge figée était
« reçue » le vrai jour : 13 essais datés ont échoué dès le 22.12.2026, la semaine qu'ils figent
(celle du lundi 21.12.2026) étant alors avant la demande.
"""

from datetime import UTC, datetime

from django.apps import apps
from django.utils import timezone

from apps.interventions.models import Intervention

FROZEN = datetime(2020, 2, 29, 9, 30, tzinfo=UTC)


def _now_fields() -> list:
    """Champs dont la valeur par défaut est ``timezone.now`` (à appeler hors horloge figée)."""
    return [
        field
        for model in apps.get_models(include_auto_created=True)
        for field in model._meta.local_fields
        if field.default is timezone.now
    ]


def test_every_now_default_follows_the_frozen_clock(monkeypatch):
    fields = _now_fields()
    assert Intervention._meta.get_field("created_at") in fields
    monkeypatch.setattr(timezone, "now", lambda: FROZEN)
    late = [
        f"{field.model._meta.label}.{field.name}"
        for field in fields
        if field.get_default() != FROZEN
    ]
    assert late == []
    assert Intervention().created_at == FROZEN


def test_without_a_frozen_clock_the_defaults_keep_the_real_time():
    field = Intervention._meta.get_field("created_at")
    before = timezone.now()
    value = field.get_default()
    assert before <= value <= timezone.now()


def test_the_fields_still_declare_the_original_function():
    """Les migrations comparent ``field.default`` : il reste ``timezone.now``."""
    field = Intervention._meta.get_field("created_at")
    assert field.default is timezone.now
    assert field.deconstruct()[3]["default"] is timezone.now
