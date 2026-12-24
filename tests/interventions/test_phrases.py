"""Phrases types du compte rendu (F1, US3, D-196 ; FR-019 à FR-022, SC-005, SC-007).

La Direction seule les gère, dans « Paramètres » ; 100 actives au plus ; tout passe au journal.
Au téléphone, un toucher ajoute la phrase active à la fin du texte, sur une nouvelle ligne, et
enregistre par la règle de D-039 ; une phrase retirée ou un texte trop long n'ajoutent rien.
"""

import re
import threading
import uuid

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.core.models import AuditEntry
from apps.core.submissions import ALREADY
from apps.interventions import corrections, fieldwork, phrases
from apps.interventions.models import MAX_PHRASE, StockPhrase
from tests import factories

pytestmark = pytest.mark.django_db

LIST = "/reglages/phrases-types/"


@pytest.fixture
def boss(login_client, direction):
    return login_client(direction)


def _add(*texts, actor=None):
    return [phrases.create(text, actor=actor) for text in texts]


def _texts(active_only=False) -> list[str]:
    found = StockPhrase.objects.filter(active=True) if active_only else StockPhrase.objects.all()
    return [phrase.text for phrase in found]


# Gestion par la Direction (FR-019, FR-031) ----------------------------------------------------


def test_the_direction_adds_phrases_in_order(boss, direction):
    page = boss.get(LIST).content.decode()
    assert "Aucune phrase pour l'instant" in page  # aucune fournie d'avance
    for text in ("Joint remplacé.", "  Essai   d'étanchéité concluant.  "):
        response = boss.post(LIST, {"text": text})
        assert response.status_code == 302 and response.url == LIST
    assert _texts() == ["Joint remplacé.", "Essai d'étanchéité concluant."]
    page = boss.get(LIST).content.decode()
    assert page.index("Joint remplacé.") < page.index("Essai d&#x27;étanchéité concluant.")
    assert "2 actives sur 100 au plus" in page
    entry = AuditEntry.objects.filter(action="phrase.create").latest("pk")
    assert (entry.object_type, entry.new_value, entry.actor) == (
        "phrase",
        "Essai d'étanchéité concluant.",
        direction,
    )


@pytest.mark.parametrize(
    ("text", "error"),
    [("", phrases.EMPTY), ("   ", phrases.EMPTY), ("x" * (MAX_PHRASE + 1), phrases.TOO_LONG)],
)
def test_empty_or_too_long_phrases_are_refused(boss, text, error):
    response = boss.post(LIST, {"text": text})
    assert response.status_code == 200
    assert escape(error) in response.content.decode()
    assert not StockPhrase.objects.exists()
    assert boss.post(LIST, {"text": "y" * MAX_PHRASE}).status_code == 302


def test_at_most_100_active_phrases(boss, direction):
    _add(*(f"Phrase {number}" for number in range(phrases.MAX_ACTIVE)), actor=direction)
    response = boss.post(LIST, {"text": "Une de trop"})
    assert response.status_code == 200
    assert escape(phrases.TOO_MANY) in response.content.decode()
    assert StockPhrase.objects.count() == phrases.MAX_ACTIVE
    first = StockPhrase.objects.first()
    boss.post(reverse("phrases:deactivate", args=[first.pk]))
    assert boss.post(LIST, {"text": "Une de plus"}).status_code == 302
    # Réactiver au-delà de la limite : refusé, avec le message.
    response = boss.post(reverse("phrases:reactivate", args=[first.pk]), follow=True)
    assert escape(phrases.TOO_MANY) in response.content.decode()
    first.refresh_from_db()
    assert not first.active
    assert StockPhrase.objects.filter(active=True).count() == phrases.MAX_ACTIVE


def test_change_move_deactivate_and_reactivate_are_journalised(boss, direction):
    one, two, three = _add("Une", "Deux", "Trois", actor=direction)
    url = reverse("phrases:update", args=[two.pk])
    assert 'value="Deux"' in boss.get(url).content.decode()
    assert boss.post(url, {"text": "Deux bis"}).status_code == 302
    assert boss.post(url, {"text": "Deux bis"}).status_code == 302  # rien ne change
    move = reverse("phrases:move", args=[three.pk])
    assert boss.post(move, {"direction": "up"}).status_code == 302
    assert _texts() == ["Une", "Trois", "Deux bis"]
    boss.post(reverse("phrases:move", args=[one.pk]), {"direction": "up"})  # déjà en tête
    boss.post(move, {"direction": "sideways"})  # direction inconnue : rien
    assert _texts() == ["Une", "Trois", "Deux bis"]
    boss.post(reverse("phrases:deactivate", args=[one.pk]))
    assert _texts(active_only=True) == ["Trois", "Deux bis"]
    page = boss.get(LIST).content.decode()
    assert page.count("Désactivée") == 1 and "Réactiver" not in page
    page = boss.get(reverse("phrases:update", args=[one.pk])).content.decode()
    assert "Réactiver la phrase" in page and "Désactiver la phrase" not in page
    boss.post(reverse("phrases:reactivate", args=[one.pk]))
    assert _texts(active_only=True) == ["Une", "Trois", "Deux bis"]
    actions = list(
        AuditEntry.objects.filter(object_type="phrase")
        .order_by("pk")
        .values_list("action", "old_value", "new_value")
    )
    assert actions[3:] == [
        ("phrase.update", "Deux", "Deux bis"),
        ("phrase.move", "3", "2"),
        ("phrase.deactivate", "", ""),
        ("phrase.reactivate", "", ""),
    ]


def test_a_phrase_is_one_line_with_its_two_arrows(boss, direction):
    """B-G18 (D-428) : la phrase ouvre sa page, où elle se désactive ; deux flèches la déplacent,
    et l'on revient à elle dans la liste."""
    one, two = _add("Une", "Deux", actor=direction)
    page = boss.get(LIST).content.decode()
    for phrase in (one, two):
        link = f'<a class="phrase-open" href="{reverse("phrases:update", args=[phrase.pk])}">'
        assert page.count(link) == 1
    assert "Désactiver" not in page
    # La première ne monte pas, la dernière ne descend pas.
    assert "Descendre&nbsp;: Une" in page and "Monter&nbsp;: Deux" in page
    assert "Monter&nbsp;: Une" not in page and "Descendre&nbsp;: Deux" not in page
    move = reverse("phrases:move", args=[one.pk])
    assert boss.post(move, {"direction": "down"}).url == f"{LIST}#phrase-{one.pk}"
    assert f'<li id="phrase-{one.pk}">' in boss.get(LIST).content.decode()
    page = boss.get(reverse("phrases:update", args=[one.pk])).content.decode()
    assert f'action="{reverse("phrases:deactivate", args=[one.pk])}"' in page
    assert "Désactiver la phrase" in page


def test_ranks_stay_distinct_after_moves(direction):
    found = _add("A", "B", "C", "D", actor=direction)
    StockPhrase.objects.update(position=1)  # rangs abîmés : le prochain déplacement les refait
    phrases.move(found[3].pk, phrases.UP, actor=direction)
    positions = list(StockPhrase.objects.values_list("position", flat=True))
    assert positions == [1, 2, 3, 4]
    assert _texts() == ["A", "B", "D", "C"]


@pytest.mark.parametrize("role", ["bureau", "technicien"])
def test_only_the_direction_manages_phrases(request, login_client, direction, role):
    (phrase,) = _add("Joint remplacé.", actor=direction)
    client = login_client(request.getfixturevalue(role))
    assert client.get(LIST).status_code == 403
    assert client.post(LIST, {"text": "Intrus"}).status_code == 403
    for name in ("update", "move", "deactivate", "reactivate"):
        url = reverse(f"phrases:{name}", args=[phrase.pk])
        assert client.post(url, {"text": "Intrus", "direction": "down"}).status_code == 403
    assert _texts(active_only=True) == ["Joint remplacé."]
    assert (
        not AuditEntry.objects.exclude(action="phrase.create").filter(object_type="phrase").exists()
    )


def test_an_unknown_phrase_is_not_found(boss):
    for name in ("update", "move", "deactivate", "reactivate"):
        assert boss.post(reverse(f"phrases:{name}", args=[999999])).status_code == 404


def test_the_settings_section_has_a_phrases_tab(boss):
    page = boss.get(reverse("site_settings")).content.decode()
    assert f'href="{LIST}"' in page and "Phrases types" in page
    page = boss.get(LIST).content.decode()
    assert f'<a href="{LIST}" aria-current="page">Phrases types</a>' in page


@pytest.mark.django_db(transaction=True)
def test_two_simultaneous_adds_never_pass_the_limit(direction):
    """Deux ajouts en même temps pour la dernière place : un seul passe (verrou, FR-019)."""
    _add(*(f"Phrase {number}" for number in range(phrases.MAX_ACTIVE - 1)), actor=direction)
    start = threading.Barrier(2)
    results, errors = [], []

    def add(text):
        try:
            start.wait(timeout=10)
            with transaction.atomic():
                phrases.create(text, actor=direction)
            results.append(text)
        except ValidationError as error:
            errors.append(error.messages[0])
        finally:
            connection.close()

    threads = [threading.Thread(target=add, args=(text,)) for text in ("Gauche", "Droite")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert len(results) == 1 and errors == [phrases.TOO_MANY]
    assert StockPhrase.objects.filter(active=True).count() == phrases.MAX_ACTIVE


# Au compte rendu, sur le téléphone (FR-020 à FR-022, SC-007) ---------------------------------


@pytest.fixture
def planned(bureau, technicien):
    return factories.planned(bureau, [technicien], timezone.localdate())


@pytest.fixture
def field(login_client, technicien):
    return login_client(technicien)


def _report_url(intervention):
    return reverse("field:report", args=[intervention.number])


def _base(page) -> str:
    return re.search(r'name="base" value="([0-9a-f]{64})"', page).group(1)


def _send(client, intervention, text, phrase=None, base=None):
    page = client.get(_report_url(intervention)).content.decode()
    data = {"token": str(uuid.uuid4()), "text": text, "base": base or _base(page)}
    if phrase is not None:
        data["phrase"] = phrase
    return client.post(_report_url(intervention), data)


def test_the_report_offers_active_phrases_and_the_dictation_reminder(field, planned, direction):
    one, two, off = _add("Joint remplacé.", "Essai concluant.", "Ancienne", actor=direction)
    phrases.set_active(off.pk, False, actor=direction)
    response = field.get(_report_url(planned))
    page = response.content.decode()
    buttons = re.findall(r'<button type="submit" name="phrase" value="(\d+)"', page)
    assert buttons == [str(one.pk), str(two.pk)]
    assert "Ancienne" not in page
    # « Dicter » est un bouton qui met le curseur dans le texte (T-A5).
    assert '<label for="id_text" class="button secondary i-mic">Dicter</label>' in page
    # Aucun accès au micro : la dictée passe par le clavier du téléphone.
    assert "microphone=()" in response["Permissions-Policy"]
    assert "getUserMedia" not in page


def test_a_phrase_is_added_on_a_new_line_and_saved(field, planned, direction):
    (phrase,) = _add("Joint remplacé.", actor=direction)
    response = _send(field, planned, "Fuite réparée.\n", phrase=phrase.pk)
    assert response.status_code == 302 and response.url == _report_url(planned)
    planned.refresh_from_db()
    assert planned.report == "Fuite réparée.\nJoint remplacé."
    page = field.get(response.url).content.decode()
    assert "Phrase ajoutée au compte rendu." in page
    assert "Fuite réparée.\nJoint remplacé.</textarea>" in page


def test_a_phrase_keeps_the_way_back_to_the_signed_report(field, planned, direction):
    """Recette R10-2 (D-816) : ouvert depuis le rapport d'intervention, le compte rendu y ramène
    encore après une phrase type : « ‹ », « Annuler » et « Enregistrer »."""
    (phrase,) = _add("Joint remplacé.", actor=direction)
    url, signed = _report_url(planned), reverse("field:visit", args=[planned.number])
    page = field.get(f"{url}?retour=fin").content.decode()
    for text in ("", "Joint remplacé."):
        data = {"token": str(uuid.uuid4()), "text": text, "base": _base(page), "retour": "fin"}
        response = field.post(url, data | {"phrase": phrase.pk})
        assert response.url == f"{url}?retour=fin"
        page = field.get(response.url).content.decode()
        assert page.count(f'href="{signed}"') == 2  # « ‹ » et « Annuler »
        assert '<input type="hidden" name="retour" value="fin">' in page
    data = {"token": str(uuid.uuid4()), "text": "Fini.", "base": _base(page), "retour": "fin"}
    assert field.post(url, data).url == signed
    # Ouvert depuis la fiche : rien ne change.
    data = {"token": str(uuid.uuid4()), "text": "Fini.", "base": _base(_page_of(field, url))}
    assert field.post(url, data | {"phrase": phrase.pk, "retour": "ailleurs"}).url == url


def _page_of(client, url) -> str:
    return client.get(url).content.decode()


def test_a_phrase_sent_again_is_added_once(field, planned, direction):
    """Renvoyée (D-040, D-566), elle ramène au compte rendu, qui montre le texte enregistré."""
    (phrase,) = _add("Joint remplacé.", actor=direction)
    base = _base(field.get(_report_url(planned)).content.decode())
    data = {"token": str(uuid.uuid4()), "text": "Fuite réparée.", "base": base}
    responses = [field.post(_report_url(planned), data | {"phrase": phrase.pk}) for _ in "ab"]
    assert [response.url for response in responses] == [_report_url(planned)] * 2
    page = field.get(_report_url(planned)).content.decode()
    assert ALREADY in page
    assert "Fuite réparée.\nJoint remplacé.</textarea>" in page


def test_a_phrase_on_an_empty_report_is_its_first_line(field, planned, direction):
    (phrase,) = _add("Joint remplacé.", actor=direction)
    assert _send(field, planned, "", phrase=phrase.pk).status_code == 302
    planned.refresh_from_db()
    assert planned.report == "Joint remplacé."


@pytest.mark.parametrize("which", ["inactive", "unknown", "garbage"])
def test_a_phrase_no_longer_offered_adds_nothing(field, planned, direction, which):
    (phrase,) = _add("Joint remplacé.", actor=direction)
    phrases.set_active(phrase.pk, False, actor=direction)
    chosen = {"inactive": phrase.pk, "unknown": 999999, "garbage": "1 OR 1=1"}[which]
    response = _send(field, planned, "Mon texte.", phrase=chosen)
    assert response.status_code == 200
    page = response.content.decode()
    assert escape(phrases.NOT_OFFERED) in page
    assert "Mon texte.</textarea>" in page
    planned.refresh_from_db()
    assert planned.report == ""


def test_a_phrase_that_would_make_the_report_too_long_adds_nothing(field, planned, direction):
    (phrase,) = _add("Joint remplacé.", actor=direction)
    written = "x" * (fieldwork.MAX_REPORT - 5)
    response = _send(field, planned, written, phrase=phrase.pk)
    assert response.status_code == 200
    assert escape(phrases.REPORT_TOO_LONG) in response.content.decode()
    planned.refresh_from_db()
    assert planned.report == ""


def test_a_phrase_follows_the_rule_of_simultaneous_changes(field, planned, direction, bureau):
    (phrase,) = _add("Joint remplacé.", actor=direction)
    page = field.get(_report_url(planned)).content.decode()
    base = _base(page)
    planned.refresh_from_db()
    corrections.save_report(
        planned, actor=bureau, version=planned.version, text="Version du bureau."
    )
    response = _send(field, planned, "Ma version.", phrase=phrase.pk, base=base)
    assert response.status_code == 200
    page = response.content.decode()
    assert "Version du bureau." in page
    assert "Ma version.\nJoint remplacé.</textarea>" in page  # rien de perdu, rien d'écrasé
    planned.refresh_from_db()
    assert planned.report == "Version du bureau."


def test_a_changed_or_deactivated_phrase_leaves_written_reports(field, planned, direction):
    (phrase,) = _add("Joint remplacé.", actor=direction)
    _send(field, planned, "", phrase=phrase.pk)
    phrases.update(phrase.pk, "Joint changé.", actor=direction)
    phrases.set_active(phrase.pk, False, actor=direction)
    planned.refresh_from_db()
    assert planned.report == "Joint remplacé."
