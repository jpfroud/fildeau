"""Vue de suivi : filtres, recherche, colonnes et pages (T148 ; US5-7, FR-045, FR-046, D-050).

Le filtre et les colonnes sont une seule fonction (``tracking``), que l'export de L5 reprendra :
le fichier aura exactement la liste et les colonnes affichées (CA-8).
"""

import re
from datetime import UTC, date, datetime, timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.directory.models import Occupancy
from apps.interventions import tracking, views_billing
from apps.interventions.models import Intervention
from tests import factories

pytestmark = pytest.mark.django_db

URL = "/suivi/"
# Le numéro de chaque ligne, après l'icône ronde des listes en rangées (M5, D-132) ; même gabarit
# que les autres listes, « Urgent » sous le numéro (D-452).
ROW_NUMBER = re.compile(
    r'<td class="number"><div class="row-lead">'
    r'<span class="row-icon [^"]+" aria-hidden="true"></span>'
    r'<span class="row-name"><a href="[^"]+">(\d{4}-\d{4,})</a>'
)


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _planned(bureau, worker, day, status, *, requester, street, number, closing=None, **extra):
    location = factories.location(factories.building(street=street, number=number))
    intervention = factories.planned(
        bureau, [worker], day, requester_=requester, location_=location, **extra
    )
    factories.force_status(intervention, status, **(closing or {}))
    intervention.refresh_from_db()
    return intervention


@pytest.fixture
def world(bureau, technicien):
    """Cinq interventions fictives, une par cas de filtre."""
    alpha = factories.requester("Régie Alpha")
    beta = factories.requester("Régie Beta SA")
    gamma = factories.requester("Gérance Gamma", kind="regie")
    lac = _planned(
        bureau,
        technicien,
        date(2026, 12, 14),
        "planifiee",
        requester=alpha,
        street="Rue du Lac",
        number="3",
        work_order_ref="BT-100",
    )
    past = factories.person("Camille Occupante")
    Occupancy.objects.create(
        location=lac.location,
        person=past,
        start_date=date(2020, 1, 1),
        end_date=date(2025, 6, 30),
    )
    contact = factories.person("Dominique Contact")
    pins = _planned(
        bureau,
        technicien,
        date(2026, 12, 7),
        "terminee",
        requester=beta,
        street="Avenue des Pins",
        number="12",
        priority="urgent",
        onsite_contact=contact,
        onsite_contact_role="concierge",
    )
    billed = _planned(
        bureau,
        technicien,
        date(2026, 12, 1),
        "facturee",
        requester=gamma,
        street="Chemin Vert",
        number="5",
        closing={"invoice_ref": "FA-555"},
    )
    warranty = _planned(
        bureau,
        technicien,
        date(2026, 11, 30),
        "non_facturable",
        requester=gamma,
        street="Chemin Vert",
        number="7",
    )
    cancelled = factories.intervention(
        bureau,
        requester_=alpha,
        location_=factories.location(factories.building(street="Rue Haute", number="1")),
    )
    # Reçue le 21.11 à Zurich (23 h 30 le 20.11 en UTC) : jamais planifiée, puis annulée.
    Intervention.objects.filter(pk=cancelled.pk).update(
        created_at=datetime(2026, 11, 20, 23, 30, tzinfo=UTC)
    )
    factories.force_status(cancelled, "annulee")
    return {
        "lac": lac.number,
        "pins": pins.number,
        "billed": billed.number,
        "warranty": warranty.number,
        "cancelled": cancelled.number,
    }


def _found(client, **params) -> list[str]:
    response = client.get(URL, params)
    assert response.status_code == 200
    return ROW_NUMBER.findall(response.content.decode())


def test_default_shows_what_is_still_to_process(office, world):
    response = office.get(URL)
    page = response.content.decode()
    assert ROW_NUMBER.findall(page) == [world["lac"], world["pins"]]
    assert "Facturée, Non facturable et Annulée sont masquées" in page


def test_all_states_most_recent_first(office, world):
    assert _found(office, etat="toutes") == [
        world["lac"],
        world["pins"],
        world["billed"],
        world["warranty"],
        world["cancelled"],
    ]


def test_today_first_then_the_coming_days_then_the_oldest(office, bureau, technicien):
    """Décision 27 : les interventions du jour, puis les jours suivants (la plus proche d'abord),
    puis les plus anciennes (la plus récente d'abord) ; l'export suit le même ordre (CA-8)."""
    today = timezone.localdate()
    requester = factories.requester("Régie Ordre")

    def planned(days, street):
        day = today + timedelta(days=days)
        return _planned(
            bureau, technicien, day, "planifiee", requester=requester, street=street, number="1"
        )

    later, yesterday = planned(3, "Rue Plus Tard"), planned(-1, "Rue Hier")
    tomorrow, now = planned(1, "Rue Demain"), planned(0, "Rue du Jour")
    received = factories.intervention(
        bureau,
        requester_=requester,
        location_=factories.location(factories.building(street="Rue Reçue", number="2")),
    )
    Intervention.objects.filter(pk=received.pk).update(
        created_at=timezone.now() - timedelta(days=5)
    )
    # Un rendez-vous de plusieurs jours commencé hier et fini demain compte pour aujourd'hui.
    ongoing = planned(-1, "Rue En Cours")
    Intervention.objects.filter(pk=ongoing.pk).update(
        appointment_start_date=today - timedelta(days=1),
        appointment_end_date=today + timedelta(days=1),
    )
    expected = [item.number for item in (now, ongoing, tomorrow, later, yesterday, received)]

    assert _found(office) == expected
    found = tracking.filter_interventions(Intervention.objects.all(), {"etat": tracking.ALL})
    assert [item.number for item in found] == expected
    page = office.get(URL).content.decode()
    assert "Aujourd'hui d'abord, puis les jours suivants" in page


@pytest.mark.parametrize(
    ("state", "key"),
    [
        ("planifiee", "lac"),
        ("terminee", "pins"),
        ("facturee", "billed"),
        ("non_facturable", "warranty"),
        ("annulee", "cancelled"),
    ],
)
def test_one_state(office, world, state, key):
    assert _found(office, etat=state) == [world[key]]


def test_requester_part_of_the_name_accents_ignored(office, world):
    assert _found(office, etat="toutes", demandeur="alpha") == [world["lac"], world["cancelled"]]
    assert _found(office, etat="toutes", demandeur="GERANCE") == [
        world["billed"],
        world["warranty"],
    ]


@pytest.mark.parametrize(
    ("params", "keys"),
    [
        ({"du": "2026-12-05", "au": "2026-12-10"}, ["pins"]),
        ({"du": "2026-12-01"}, ["lac", "pins", "billed"]),
        ({"au": "2026-11-30"}, ["warranty", "cancelled"]),
        ({"du": "2026-11-21", "au": "2026-11-21"}, ["cancelled"]),
        ({"du": "2026-11-20", "au": "2026-11-20"}, []),
        ({"du": "07.12.2026", "au": "07.12.2026"}, ["pins"]),
    ],
)
def test_period_uses_the_intervention_date_in_zurich(office, world, params, keys):
    assert _found(office, etat="toutes", **params) == [world[key] for key in keys]


def test_priority(office, world):
    assert _found(office, etat="toutes", priorite="urgent") == [world["pins"]]


@pytest.mark.parametrize("typed", ["pins", "Av. des Pins", "avenue des pins 12"])
def test_address_part_with_street_abbreviations(office, world, typed):
    assert _found(office, etat="toutes", adresse=typed) == [world["pins"]]


@pytest.mark.parametrize(
    ("typed", "key"),
    [
        ("FA-555", "billed"),
        ("fa-555", "billed"),
        ("BT-100", "lac"),
        ("camille", "lac"),
        ("Dominique", "pins"),
        ("beta", "pins"),
        ("rue haute", "cancelled"),
    ],
)
def test_search_numbers_addresses_people_and_references(office, world, typed, key):
    assert _found(office, etat="toutes", q=typed) == [world[key]]


def test_search_by_number(office, world):
    assert _found(office, etat="toutes", q=world["warranty"]) == [world["warranty"]]


def test_columns(office, world):
    page = office.get(URL, {"etat": "toutes"}).content.decode()
    headers = re.findall(r'<th scope="col">([^<]+)</th>', page)
    # N-G11 (liste t1 n° 5) : « Intervenant » à la place de « Référence de facture » à
    # l'écran ; les exports gardent la référence (SC-011, D-053).
    assert headers == list(tracking.PAGE_COLUMNS)
    assert tracking.PAGE_COLUMNS[:-1] == tracking.COLUMNS[:-1]
    assert tracking.PAGE_COLUMNS[-1] == "Intervenant"
    assert tracking.COLUMNS[-1] == "Référence de facture"
    assert "Urgent" in page and "Avenue des Pins 12" in page
    assert "FA-555" not in page


def test_the_page_reads_like_the_plan(office, world):
    """Liste t1 n° 5 et 10 (N-G11) : « Nouvelle intervention » en tête, une seule recherche
    (le champ des filtres, dans la barre de la liste et hors de « Filtrer », V8), « En cours et à
    venir » par défaut, la date dit rendez-vous ou réception, l'intervenant à la place de la
    référence de facture."""
    page = office.get(URL, {"etat": "toutes"}).content.decode()
    assert f'<a class="button i-plus" href="{reverse("interventions:create")}">' in page
    assert page.count('name="q"') == 1 and 'id="recherche-globale"' not in page
    # Visible sans rien ouvrir : dans la barre de la liste, avant le pli « Filtrer » (V8).
    bar = page.index('<div class="list-bar">')
    assert bar < page.index('name="q"') < page.index('<details class="filters-fold"')
    assert '<option value="a_traiter">En cours et à venir</option>' in page
    assert page.count('<span class="hint">Rendez-vous</span></td>') == 4
    assert '<td class="row-when">21.11.2026<span class="hint">Réception</span></td>' in page
    assert page.count('<td class="row-end">Tom Terrain<') == 4
    assert page.count('<td class="row-end"><span class="hint">Aucun</span>') == 1


@pytest.mark.parametrize(
    ("params", "opened", "count"),
    [
        ({}, False, ""),
        ({"etat": "toutes", "q": "Lac"}, False, ""),
        ({"priorite": "urgent"}, True, "1"),
        ({"demandeur": "Alpha", "adresse": "Lac"}, True, "2"),
        ({"priorite": "inconnue"}, True, "1"),  # invalide : ouvert sur son erreur
    ],
)
def test_more_filters_open_when_one_of_theirs_is_chosen(office, world, params, opened, count):
    """N-G11 : au bureau, la priorité, le demandeur et l'adresse sous « Plus de filtres »,
    ouverts à l'affichage dès que l'un a une valeur ; le bouton dit combien."""
    page = office.get(URL, params).content.decode()
    expanded = "true" if opened else "false"
    assert f'aria-expanded="{expanded}" aria-controls="more-filters" data-more-filters>' in page
    region = 'class="more-filters is-open"' if opened else 'class="more-filters"'
    assert f'<div {region} id="more-filters">' in page
    button = '>Plus de filtres<span id="more-filters-active">'
    if count:
        assert f'{button}<span aria-hidden="true"> ({count})</span>' in page
    else:
        assert f"{button}</span></button>" in page


@pytest.mark.parametrize(
    ("params", "field", "message"),
    [
        ({"du": "2026-13-45"}, "du", "Date"),
        ({"au": "hier"}, "au", "Date"),
        ({"du": "2026-12-10", "au": "2026-12-01"}, "au", "suivre"),
        ({"etat": "perdue"}, "etat", "choix"),
        ({"priorite": "haute"}, "priorite", "choix"),
    ],
)
def test_invalid_filter_shows_no_misleading_list(office, world, params, field, message):
    response = office.get(URL, params)
    page = response.content.decode()
    assert response.status_code == 200
    assert ROW_NUMBER.findall(page) == []
    assert message in page
    assert "Aucune liste" in page


def test_pages_of_fifty_with_count(office, world, monkeypatch):
    monkeypatch.setattr(views_billing, "PAGE_SIZE", 2)
    first = office.get(URL, {"etat": "toutes"}).content.decode()
    assert "5 interventions" in first
    assert len(ROW_NUMBER.findall(first)) == 2
    assert "etat=toutes" in first and "page=2" in first
    third = office.get(URL, {"etat": "toutes", "page": 3}).content.decode()
    assert ROW_NUMBER.findall(third) == [world["cancelled"]]


def test_no_result(office, world):
    page = office.get(URL, {"q": "introuvable"}).content.decode()
    assert "Aucune intervention ne correspond" in page


def _queries(client, params) -> int:
    with CaptureQueriesContext(connection) as queries:
        assert client.get(URL, params).status_code == 200
    return len(queries)


def test_bounded_number_of_queries(office, world, bureau, technicien):
    few = _queries(office, {"etat": "toutes"})
    for number in range(4):
        _planned(
            bureau,
            technicien,
            date(2026, 12, 2),
            "terminee",
            requester=factories.requester(f"Régie {number}"),
            street="Rue Neuve",
            number=str(number + 1),
        )
    assert _queries(office, {"etat": "toutes"}) == few


def test_one_filter_function_for_the_page_and_the_export(office, world):
    params = {"etat": "toutes", "demandeur": "regie"}
    form = tracking.TrackingForm(params)
    assert form.is_valid()
    found = list(tracking.filter_interventions(Intervention.objects.all(), form.cleaned_data))
    assert [i.number for i in found] == _found(office, **params)
    page = office.get(URL, params).content.decode()
    for intervention in found:
        cells = tracking.row(intervention)
        assert len(cells) == len(tracking.COLUMNS)
        # La page montre les mêmes valeurs, sauf la référence de facture (« Intervenant »).
        for cell in cells[:-1]:
            assert escape(str(cell).split("\n")[0]) in page


# Téléphone (D-354) : filtres repliés derrière « Filtrer (n) », n filtres choisis.


def test_active_filters_count_what_was_chosen():
    assert tracking.active_filters({}) == 0
    assert tracking.active_filters({"etat": tracking.TO_PROCESS, "q": "  "}) == 0
    assert tracking.active_filters({"etat": "toutes", "adresse": " Rue "}) == 2
    assert tracking.active_filters({"priorite": "inconnue"}) == 1  # invalide, mais choisi
    assert tracking.active_filters({"page": "2", "autre": "x"}) == 0  # hors des filtres
    # « Du » et « Au » : une seule période, comme son étiquette (recette, R22-11).
    assert tracking.active_filters({"du": "01.12.2026", "au": "21.12.2026"}) == 1
    assert tracking.active_filters({"au": "21.12.2026"}) == 1


def test_search_is_written_in_the_bar_not_under_filtrer(office, world):
    """Liste t1, V8 : « Filtrer (n) » ne compte pas la recherche, écrite dans la barre et non en
    pastille ; son « Effacer » garde les autres filtres, « Effacer les filtres » vide tout."""
    page = office.get(URL, {"q": "Rue", "etat": "toutes"}).content.decode()
    assert '<span aria-hidden="true"> (1)</span>' in page
    assert 'value="Rue" maxlength="100"' in page and "Rechercher : <strong>" not in page
    assert 'href="?etat=toutes">Effacer<span class="visually-hidden"> la recherche</span>' in page
    assert f'<a class="button secondary" href="{URL}">Effacer les filtres</a>' in page


def test_filter_button_tells_how_many_filters_are_chosen(office, world):
    page = office.get(URL).content.decode()
    assert '<details class="filters-fold">' in page
    # Le nombre suit la liste quand un choix agit seul (D-399).
    assert '>Filtrer<span id="filters-active"></span></summary>' in page

    page = office.get(URL, {"etat": "toutes", "adresse": "Rue"}).content.decode()
    assert '<span aria-hidden="true"> (2)</span>' in page
    assert '<span class="visually-hidden"> : 2 filtres choisis</span>' in page

    page = office.get(URL, {"adresse": "Rue"}).content.decode()
    assert '<span class="visually-hidden"> : 1 filtre choisi</span>' in page


def test_filters_open_when_one_is_invalid(office, world):
    page = office.get(URL, {"priorite": "inconnue"}).content.decode()
    assert '<details class="filters-fold" open>' in page
    assert "corrigez le filtre signalé" in page


# Lot L5 (I-4) : « Voir toutes » de la fiche d'un immeuble ou d'un lieu mène ici, filtré
# exactement sur cet immeuble ou ce lieu (le champ « Adresse » prend aussi les numéros voisins).


def _neighbours(bureau):
    one = factories.building(street="Chemin des Essais", number="1")
    ten = factories.building(street="Chemin des Essais", number="10")
    flat = factories.location(one, designation="A")
    here = factories.intervention(bureau, location_=flat)
    cellar = factories.location(one, kind="partie_commune", floor="", designation="Cave")
    common = factories.intervention(bureau, location_=cellar)
    there = factories.intervention(bureau, location_=factories.location(ten))
    return one, flat, here, common, there


def test_a_building_from_its_sheet_is_an_exact_filter(office, bureau):
    one, _, here, common, there = _neighbours(bureau)
    assert there.number in _found(office, etat="toutes", adresse=str(one))  # « 1 » prend le 10
    found = _found(office, etat="toutes", immeuble=one.pk)
    assert sorted(found) == sorted([here.number, common.number])
    page = office.get(URL, {"etat": "toutes", "immeuble": one.pk}).content.decode()
    assert (
        '<li class="shown-filter--place"><a href="/suivi/?etat=toutes">'
        '<span class="visually-hidden">Retirer le filtre </span><span class="shown-filter">'
        f'<span class="shown-filter-text">Immeuble : <strong>{escape(str(one))}</strong>'
    ) in page
    # Gardé quand on change un autre filtre, et dans les fichiers exportés.
    assert f'name="immeuble" value="{one.pk}"' in page
    exported = office.get("/exports/liste.csv", {"etat": "toutes", "immeuble": one.pk})
    assert here.number.encode() in exported.content and common.number.encode() in exported.content
    assert there.number.encode() not in exported.content


def test_a_place_from_its_sheet_is_an_exact_filter(office, bureau):
    _, flat, here, _, _ = _neighbours(bureau)
    assert _found(office, etat="toutes", lieu=flat.pk) == [here.number]
    page = office.get(URL, {"etat": "toutes", "lieu": flat.pk}).content.decode()
    assert f'<span class="shown-filter-text">Lieu : <strong>{escape(str(flat))}</strong>' in page
    assert page.count('<li class="shown-filter--place">') == 1


def test_each_chosen_filter_is_written_with_a_button_to_remove_it(office, bureau):
    """Relecture du Safari d'iPhone (R-20) : « Filtrer (3) » ne disait pas lesquels, et le nom
    d'une régie venue par « Voir toutes » n'était écrit nulle part. Chaque filtre a son
    étiquette ; la toucher l'enlève et garde les autres (recette, R22-11) ; l'état par défaut
    n'en est pas un."""
    query = {"etat": "terminee", "demandeur": "Régie Exemple", "du": "01.12.2026", "page": "2"}
    page = office.get(URL, query).content.decode()
    label = (
        r'<li><a href="(.*?)"><span class="visually-hidden">Retirer le filtre </span>'
        r'<span class="shown-filter"><span class="shown-filter-text">(.*?)</span></span></a></li>'
    )
    assert [(text, link) for link, text in re.findall(label, page)] == [
        (
            "État : <strong>Terminée</strong>",
            "/suivi/?demandeur=R%C3%A9gie+Exemple&amp;du=01.12.2026",
        ),
        ("Demandeur : <strong>Régie Exemple</strong>", "/suivi/?etat=terminee&amp;du=01.12.2026"),
        (
            "Dès le <strong>01.12.2026</strong>",
            "/suivi/?etat=terminee&amp;demandeur=R%C3%A9gie+Exemple",
        ),
    ]
    # « En cours et à venir » est l'état par défaut : aucune ligne, aucun filtre compté.
    page = office.get(URL, {"etat": "a_traiter"}).content.decode()
    assert "shown-filters" not in page
    # Un filtre invalide : la liste n'est pas montrée, ses lignes non plus.
    page = office.get(URL, {"du": "hier", "demandeur": "Régie Exemple"}).content.decode()
    assert "corrigez le filtre signalé" in page and "shown-filters" not in page


@pytest.mark.parametrize(
    ("start", "end", "written"),
    [
        ("01.12.2026", "21.12.2026", "Du <strong>01.12 au 21.12.2026</strong>"),
        ("15.12.2026", "10.01.2027", "Du <strong>15.12.2026 au 10.01.2027</strong>"),
        ("21.12.2026", "21.12.2026", "Le <strong>21.12.2026</strong>"),
        ("", "21.12.2026", "Jusqu&#x27;au <strong>21.12.2026</strong>"),
    ],
)
def test_a_period_is_one_label(office, bureau, start, end, written):
    """Recette, R22-11 : « Du » et « Au » faisaient deux étiquettes pour une seule période ; la
    toucher enlève les deux dates et garde le reste."""
    page = office.get(URL, {"etat": "toutes", "du": start, "au": end}).content.decode()
    assert f'<span class="shown-filter-text">{written}</span>' in page
    assert page.count('<span class="shown-filter">') == 2  # l'état et la période
    [link] = re.findall(r'<li><a href="([^"]*)">(?:(?!</a>).)*' + re.escape(written), page)
    assert link == "/suivi/?etat=toutes"


@pytest.mark.parametrize("value", ["999999", "abc"])
def test_a_building_gone_shows_no_list(office, bureau, value):
    _neighbours(bureau)
    page = office.get(URL, {"etat": "toutes", "immeuble": value}).content.decode()
    assert "corrigez le filtre signalé" in page
    assert f"<p>{escape(tracking.PLACE_GONE)}</p>" in page
    assert ROW_NUMBER.findall(page) == []


def test_an_empty_list_says_whether_filters_hide_it(office):
    # Cahier de recette : sans filtre, rien n'est en cours ; avec un filtre, rien n'y correspond.
    page = office.get(URL).content.decode()
    assert "Aucune intervention en cours ou à venir pour l'instant." in page
    assert "ne correspond à ces filtres" not in page
    page = office.get(URL, {"q": "introuvable"}).content.decode()
    assert "Aucune intervention ne correspond à ces filtres." in page
    assert "en cours ou à venir pour l'instant" not in page
