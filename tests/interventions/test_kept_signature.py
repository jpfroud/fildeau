"""Liste C2, R10-3 et R05-1 (D-662) : la signature est gardée sur l'appareil tant que l'onglet vit
(seul champ caché du rapport marqué pour l'être) ; chaque sélecteur dit où redemander son choix."""

import pytest
from django.urls import reverse

from apps.directory import pickers
from apps.interventions.forms_field import VisitForm


def test_only_the_signature_is_marked_to_be_kept():
    kept = [
        name for name, field in VisitForm.base_fields.items() if "data-kept" in field.widget.attrs
    ]
    assert kept == ["strokes"]


@pytest.mark.django_db
def test_each_picker_says_where_its_choice_comes_back_from(client, bureau):
    client.force_login(bureau)
    page = client.get(reverse("interventions:create")).content.decode()
    for prefix in ("requester", "building", "location", "contact"):
        url = pickers.choose_url(prefix).replace("&", "&amp;")
        assert f'id="picker-{prefix}"' in page
        assert f'data-kept-choose="{url}"' in page
