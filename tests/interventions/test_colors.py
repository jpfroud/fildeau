"""Couleurs et initiales des intervenants (T002, T007 ; FR-009 à FR-011, SC-003, D-073, R5)."""

import re
import threading
from pathlib import Path

import pytest
from django.db import connection, transaction

from apps.interventions import colors
from apps.interventions.colors import PALETTE, colors_for, markers, short_name
from apps.interventions.models import WorkerColor
from tests.locks import wait_until_a_connection_waits_for_a_lock

SITE_CSS = Path(__file__).resolve().parents[2] / "apps" / "core" / "static" / "core" / "site.css"


def _people(make_user, count):
    return [
        make_user(f"intervenant.{n:02d}", role="technicien", first_name="Prénom", last_name=f"N{n}")
        for n in range(count)
    ]


# Palette et contrastes (SC-003) ------------------------------------------------------------


def _css() -> str:
    return SITE_CSS.read_text(encoding="utf-8")


def _root_color(name: str) -> str:
    """Valeur d'une variable du thème sombre : le premier bloc :root (pas celui de l'impression)."""
    root = re.search(r":root \{(.*?)\n\}", _css(), re.S).group(1)
    return re.search(rf"--{name}: (#[0-9a-f]{{6}});", root).group(1)


def _chip_colors() -> dict[str, str]:
    return dict(re.findall(r"\.chip--([a-z]+) \{ --chip: (#[0-9a-f]{6}); \}", _css()))


def _luminance(color: str) -> float:
    def channel(value: int) -> float:
        value /= 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    red, green, blue = (int(color[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(red) + 0.7152 * channel(green) + 0.0722 * channel(blue)


def _contrast(first: str, second: str) -> float:
    light, dark = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def test_every_palette_key_has_its_color_in_the_stylesheet():
    assert len(PALETTE) == len(set(PALETTE)) == 12
    assert set(_chip_colors()) == set(PALETTE)
    assert len(set(_chip_colors().values())) == 12


def test_palette_contrast():
    """Texte sombre sur le repère : 4,5:1 ; repère et texte d'un repère d'absence sur les fonds."""
    text = _root_color("bg")
    backgrounds = [_root_color("surface"), _root_color("surface-2")]
    for key, chip in _chip_colors().items():
        assert _contrast(text, chip) >= 4.5, key
        for background in backgrounds:
            # Le repère d'absence écrit dans sa couleur : 4,5:1, donc aussi 3:1 pour le repère.
            assert _contrast(chip, background) >= 4.5, (key, background)


# Attribution --------------------------------------------------------------------------------


def test_a_color_is_given_once_then_kept(make_user):
    first, second = _people(make_user, 2)
    assert colors_for([first]) == {first.pk: "blue"}
    assert colors_for([second, first]) == {first.pk: "blue", second.pk: "orange"}
    assert colors_for([first, second]) == {first.pk: "blue", second.pk: "orange"}
    assert WorkerColor.objects.count() == 2


def test_twelve_workers_get_twelve_different_colors_in_palette_order(make_user):
    workers = _people(make_user, 12)
    given = colors_for(workers)
    assert [given[worker.pk] for worker in workers] == list(PALETTE)


def test_beyond_twelve_the_least_used_color_is_repeated(make_user):
    workers = _people(make_user, 12)
    colors_for(workers)
    thirteenth = make_user("intervenant.13", role="technicien", first_name="Treize", last_name="N")
    fourteenth = make_user(
        "intervenant.14", role="technicien", first_name="Quatorze", last_name="N"
    )
    assert colors_for([thirteenth])[thirteenth.pk] == "blue"
    assert colors_for([fourteenth])[fourteenth.pk] == "orange"


def test_a_deactivated_worker_frees_their_color_for_a_newcomer(make_user):
    old, kept = _people(make_user, 2)
    colors_for([old, kept])
    old.is_active = False
    old.save()
    newcomer = make_user("nouveau", role="technicien", first_name="Nouvel", last_name="Arrivant")
    assert colors_for([newcomer])[newcomer.pk] == "blue"
    # L'ancien garde la sienne, montrée s'il est encore affecté quelque part.
    assert colors_for([old])[old.pk] == "blue"


def test_an_office_person_in_the_planning_keeps_her_color_apart(make_user):
    """Relecture de f4 n° 14 : la Direction, au planning pour un rendez-vous, a sa couleur ; le
    technicien suivant en reçoit une autre."""
    chief = make_user("chef", role="direction", first_name="Dana", last_name="Exemple")
    assert colors_for([chief])[chief.pk] == "blue"
    (worker,) = _people(make_user, 1)
    assert colors_for([worker])[worker.pk] == "orange"


def test_known_colors_are_read_in_one_query(make_user, django_assert_num_queries):
    workers = _people(make_user, 3)
    colors_for(workers)
    with django_assert_num_queries(1):
        colors_for(workers)


def test_markers_never_give_a_color_without_initials_and_name(make_user):
    worker = make_user("tom", role="technicien", first_name="Tom", last_name="Terrain")
    marker = markers([worker, worker])[worker.pk]
    assert (marker.color, marker.initials, marker.name, marker.short_name) == (
        "blue",
        "TT",
        "Tom Terrain",
        "Tom T.",
    )
    assert marker.note == ""


@pytest.mark.django_db(transaction=True)
def test_two_simultaneous_readings_never_give_the_same_free_color(make_user):
    """Deux pages ouvertes en même temps : la seconde attend le verrou, puis relit (R5)."""
    first, second = _people(make_user, 2)
    inside, release = threading.Event(), threading.Event()
    given, errors = {}, []

    def read(worker, hold):
        try:
            with transaction.atomic():
                given[worker.pk] = colors_for([worker])[worker.pk]
                if hold:
                    inside.set()
                    release.wait(timeout=10)
        except Exception as error:  # remonté par l'assertion ci-dessous
            errors.append(error)
        finally:
            connection.close()

    holder = threading.Thread(target=read, args=(first, True))
    holder.start()
    assert inside.wait(timeout=10)
    latecomer = threading.Thread(target=read, args=(second, False))
    latecomer.start()
    wait_until_a_connection_waits_for_a_lock()
    release.set()
    for thread in (holder, latecomer):
        thread.join(timeout=30)

    assert errors == []
    assert given == {first.pk: "blue", second.pk: "orange"}
    assert dict(WorkerColor.objects.values_list("worker_id", "color")) == given


def test_the_lock_key_is_two_named_integers():
    assert isinstance(colors.LOCK_NAMESPACE, int) and isinstance(colors.LOCK_COLORS, int)
    assert 0 < colors.LOCK_NAMESPACE < 2**31


# Noms courts (les initiales : tests/core/test_initials.py) ----------------------------------


class Person:
    def __init__(self, pk, first="", last="", username=None):
        self.pk, self.first_name, self.last_name = pk, first, last
        self.username = username or f"compte{pk}"


def test_short_name():
    assert short_name(Person(1, "Tom", "terrain")) == "Tom T."
    assert short_name(Person(2, username="compte.seul")) == "compte.seul"
    assert short_name(Person(3, last="Seul")) == "Seul"
