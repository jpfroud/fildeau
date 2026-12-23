"""Pages du bureau pour les sous-traitants (spec 018, T018 et T021 ; FR-003, FR-004, FR-007,
FR-008, TM-074, D-304).

Liste au style de s1-16 (filtres, recherche, pages de 50), ajout, fiche et modification ; un
employé n'y existe pas (404) ; un POST forgé ne donne aucun droit ; technicien et
sous-traitant → 403 ; lectures de la liste bornées ; onglets « Chantiers » et
« Sous-traitants ». Noms, entreprises et numéros fictifs.
"""

import html
import re
from datetime import timedelta
from html.parser import HTMLParser

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import resolve, reverse
from django.utils import timezone

from apps.accounts.models import Company, Role, User
from apps.core.models import AuditEntry
from apps.core.sections import TABS, Tab, section_of
from apps.subcontractors.forms import SubcontractorCreateForm, SubcontractorForm
from apps.worksites import services as worksite_services
from tests import factories, pages
from tests.accounts.test_account_management import PROVISIONAL
from tests.subcontractors.conftest import activate_two_factor
from tests.worksites import make

pytestmark = pytest.mark.django_db

LIST = "/chantiers/sous-traitants/"
CREATE = f"{LIST}nouveau/"
ROW = re.compile(r'href="/chantiers/sous-traitants/(\d+)/"')
TRAP = "<b>Piège</b>"


def detail(user) -> str:
    return f"{LIST}{user.pk}/"


def edit(user) -> str:
    return f"{LIST}{user.pk}/modifier/"


def day(offset: int):
    return timezone.localdate() + timedelta(days=offset)


def shown(value) -> str:
    return value.strftime("%d.%m.%Y")


def page_text(response) -> str:
    """Texte de la page, entités décodées : Django échappe l'apostrophe des messages."""
    return pages.as_read(html.unescape(response.content.decode()))


def rows(response) -> list[int]:
    return [int(pk) for pk in ROW.findall(response.content.decode())]


def form_data(**changes) -> dict:
    data = {
        "prenom": "Alex",
        "nom": "Essai",
        "identifiant": "alex.essai",
        "telephone": "000 000 00 01",
        "email": "alex.essai@example.test",
        "entreprise": "",
        "nouvelle_entreprise": "",
        "metier": "",
        "fin_acces": day(90).isoformat(),
        "mot_de_passe1": PROVISIONAL,
        "mot_de_passe2": PROVISIONAL,
    }
    data.update(changes)
    return data


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def ended(firm):
    return factories.subcontractor(firm, first_name="Noa", last_name="Termine", ends_on=day(-1))


# --- Liste -----------------------------------------------------------------------------------


def test_the_list_shows_the_active_ones_by_default(office, subcontractor, ended):
    page = office.get(LIST)
    assert page.status_code == 200
    assert rows(page) == [subcontractor.pk]
    text = page_text(page)
    assert f"Actif jusqu'au {shown(subcontractor.access_ends_on)}" in text
    assert (
        f'href="{CREATE}"' in text
        and 'Ajouter<span class="visually-hidden"> un sous-traitant' in text
    )
    for wanted, pks in (("termines", [ended.pk]), ("tous", sorted([subcontractor.pk, ended.pk]))):
        page = office.get(LIST, {"etat": wanted})
        assert sorted(rows(page)) == pks
    assert f"Accès terminé le {shown(ended.access_ends_on)}" in page_text(
        office.get(LIST, {"etat": "termines"})
    )
    # Un filtre inconnu revient au filtre par défaut.
    assert rows(office.get(LIST, {"etat": "n-importe-quoi"})) == [subcontractor.pk]


def test_a_row_shows_company_trade_two_factor_and_worksites(office, bureau, subcontractor, firm):
    newcomer = factories.subcontractor(firm, first_name="Lou", last_name="Nouveau")
    first, second = (
        make.worksite(bureau, name="Villa Une"),
        make.worksite(bureau, name="Villa Deux"),
    )
    make.step(first, bureau, label="Carrelage", team=[subcontractor])
    make.step(first, bureau, label="Joints", team=[subcontractor])
    make.step(second, bureau, label="Faïence", team=[subcontractor])
    removed = make.step(make.worksite(bureau, name="Villa Retirée"), bureau, team=[subcontractor])
    worksite_services.remove_step(removed, actor=bureau)
    cancelled = make.worksite(bureau, name="Villa Annulée")
    make.step(cancelled, bureau, team=[subcontractor])
    worksite_services.cancel(cancelled, actor=bureau)
    text = page_text(office.get(LIST))
    row = text[text.index(detail(subcontractor)) :]
    row = row[: row.index("</li>")]
    assert "Sam Exemple" in row
    assert f"{firm.name} · {firm.trade}" in row
    assert "2 chantiers" in row
    # Écrite seulement quand elle manque (relecture iPad R-121, D-539).
    assert "Double authentification" not in row
    other = text[text.index(detail(newcomer)) :]
    other = other[: other.index("</li>")]
    assert "Aucun chantier" in other
    assert "Double authentification à activer" in other


def test_trapped_labels_are_shown_as_text(office, bureau):
    trapped = factories.company(bureau, name=TRAP, trade=TRAP)
    person = factories.subcontractor(trapped, first_name=TRAP)
    for url in (LIST, detail(person)):
        text = office.get(url).content.decode()
        assert TRAP not in text
        assert "&lt;b&gt;Piège&lt;/b&gt;" in text


def test_search_by_name_first_name_or_company_from_a_word_start(office, bureau, subcontractor):
    tiles = factories.company(bureau, name="Carrelage Évian Essai", trade="Carrelage")
    lea = factories.subcontractor(tiles, first_name="Léa", last_name="Dürr")
    for typed, found in (
        ("lea", [lea.pk]),
        ("DURR", [lea.pk]),
        ("evian", [lea.pk]),
        ("carrel", [lea.pk]),
        ("sam", [subcontractor.pk]),
        ("sanitaire exemple", [subcontractor.pk]),
        ("ea", []),
        ("durr sanitaire", []),
    ):
        assert rows(office.get(LIST, {"q": typed})) == found, typed
    text = page_text(office.get(LIST, {"q": "personne"}))
    assert "Aucun sous-traitant ne correspond à « personne »." in text


def test_pages_of_fifty_and_odd_page_numbers_are_ignored(office, firm):
    for index in range(51):
        factories.subcontractor(firm, last_name=f"Essai{index:02d}")
    assert len(rows(office.get(LIST))) == 50
    second = office.get(LIST, {"page": "2"})
    assert len(rows(second)) == 1
    assert "Page 2 sur 2" in second.content.decode()
    # « ٢ » et « ² » sont des chiffres pour Python : jamais lus (règle de directory/pickers.py).
    for odd in ("٢", "²", "-2", "deux", "2.0", "9" * 40):
        page = office.get(LIST, {"page": odd})
        assert page.status_code == 200, odd
        assert "Page 1 sur 2" in page.content.decode(), odd


def test_the_pages_are_also_above_the_list(office, firm):
    """Décision 9, point 6 de f4 dans « décidé contre fait » : le même changement de page au-dessus
    de la liste, seulement s'il y a plus d'une page."""
    for index in range(51):
        factories.subcontractor(firm, last_name=f"Essai{index:02d}")
    page = office.get(LIST).content.decode()
    top = page.index('aria-label="Pages, en haut de la liste"')
    assert top < page.index('class="staff-list"') < page.index('aria-label="Pages"')
    assert page.count("Page 1 sur 2") == 2
    one = office.get(LIST, {"q": "Essai07"}).content.decode()
    assert "en haut de la liste" not in one and "Page 1 sur" not in one


# --- Ajout -----------------------------------------------------------------------------------


def test_create_with_a_company_of_the_directory(office, bureau, firm):
    response = office.post(CREATE, form_data(entreprise=str(firm.pk)))
    person = User.objects.get(username="alex.essai")
    assert response.status_code == 302 and response.url == detail(person)
    assert person.role == Role.SOUS_TRAITANT
    assert person.company == firm
    assert person.access_ends_on == day(90)
    assert (person.phone, person.email) == ("000 000 00 01", "alex.essai@example.test")
    assert person.must_change_password and person.check_password(PROVISIONAL)
    assert not (person.is_field_worker or person.is_staff or person.is_superuser)
    entry = AuditEntry.objects.get(action="subcontractor.create")
    assert (entry.actor, entry.object_id) == (bureau, str(person.pk))
    assert "alex.essai" in entry.new_value and firm.name in entry.new_value
    assert shown(day(90)) in entry.new_value
    for entry in AuditEntry.objects.all():
        assert PROVISIONAL not in f"{entry.field}{entry.old_value}{entry.new_value}"
    assert f"{firm.name} · {firm.trade}" in page_text(office.get(LIST))


def test_create_with_a_new_company_by_its_name_and_trade(office, bureau):
    office.post(CREATE, form_data(nouvelle_entreprise=" Électricité  Essai ", metier="Électricité"))
    company = Company.objects.get(name="Électricité Essai")  # espaces en trop retirés
    assert company.trade == "Électricité"
    assert User.objects.get(username="alex.essai").company == company
    assert AuditEntry.objects.filter(action="company.create", object_id=str(company.pk)).exists()


def test_a_known_name_key_takes_the_existing_company(office, bureau):
    known = factories.company(bureau, name="Électricité Essai SA", trade="Électricité")
    office.post(CREATE, form_data(nouvelle_entreprise="  electricite   ESSAI sa ", metier="Autre"))
    assert User.objects.get(username="alex.essai").company == known
    assert Company.objects.count() == 1
    known.refresh_from_db()
    assert known.trade == "Électricité"


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"entreprise": "1", "nouvelle_entreprise": "Autre Essai"},
        {"nouvelle_entreprise": "   "},
    ],
    ids=["aucune", "les deux", "nom vide"],
)
def test_a_company_is_required_once(office, firm, changes):
    if changes.get("entreprise"):
        changes["entreprise"] = str(firm.pk)
    response = office.post(CREATE, form_data(**changes))
    assert response.status_code == 200
    assert "Choisissez une entreprise du répertoire ou tapez le nom d'une nouvelle" in (
        page_text(response)
    )
    assert not User.objects.filter(username="alex.essai").exists()


def _cards(page: str) -> dict[str, str]:
    """Titre de chaque carte du formulaire, et son contenu."""
    found = re.findall(
        r'<section class="card sub-form-card"[^>]*>\s*<h2[^>]*>([^<]+)</h2>(.*?)</section>',
        page,
        re.S,
    )
    return dict(found)


def test_the_form_has_three_cards_person_company_access(office, firm, subcontractor):
    """C-F11, point 7 de f4 dans « décidé contre fait » : onze champs sans groupes ; on
    remplissait les deux entreprises et c'était refusé. Trois cartes ; dans « Entreprise »,
    deux ronds disent laquelle compte (le CSS cache l'autre)."""
    cards = _cards(office.get(CREATE).content.decode())
    assert list(cards) == ["Personne", "Entreprise", "Accès"]
    for title, names in (
        ("Personne", ["prenom", "nom", "identifiant", "telephone", "email"]),
        ("Entreprise", ["entreprise_choix", "entreprise", "nouvelle_entreprise", "metier"]),
        ("Accès", ["fin_acces", "mot_de_passe1", "mot_de_passe2"]),
    ):
        for name in names:
            assert f'name="{name}"' in cards[title], (title, name)
    company = cards["Entreprise"]
    assert "Déjà dans le répertoire" in company and "Nouvelle entreprise" in company
    assert re.search(r'<input[^>]*value="repertoire"[^>]*checked', company)
    cards = _cards(office.get(edit(subcontractor)).content.decode())
    assert list(cards) == ["Personne", "Entreprise", "Accès"]
    assert 'name="identifiant"' not in cards["Personne"]


def test_without_any_company_the_new_one_is_chosen(office):
    company = _cards(office.get(CREATE).content.decode())["Entreprise"]
    assert re.search(r'<input[^>]*value="nouvelle"[^>]*checked', company)


def test_the_chosen_round_decides_and_the_other_part_is_ignored(office, firm):
    both = {"entreprise": str(firm.pk), "nouvelle_entreprise": "Autre Essai", "metier": "Chauffage"}
    response = office.post(CREATE, form_data(entreprise_choix="repertoire", **both))
    assert response.status_code == 302
    assert User.objects.get(username="alex.essai").company == firm
    assert not Company.objects.filter(name="Autre Essai").exists()
    data = form_data(identifiant="sam.essai", entreprise_choix="nouvelle", **both)
    assert office.post(CREATE, data).status_code == 302
    assert User.objects.get(username="sam.essai").company.name == "Autre Essai"


@pytest.mark.parametrize(
    ("changes", "field", "message"),
    [
        (
            {"entreprise_choix": "repertoire"},
            "entreprise",
            "Choisissez l'entreprise dans la liste.",
        ),
        (
            {"entreprise_choix": "nouvelle", "nouvelle_entreprise": "  "},
            "nouvelle_entreprise",
            "Tapez le nom de la nouvelle entreprise.",
        ),
    ],
    ids=["répertoire vide", "nom vide"],
)
def test_the_chosen_part_must_be_filled(office, firm, changes, field, message):
    response = office.post(CREATE, form_data(**changes))
    assert response.status_code == 200
    assert message.replace("'", "&#x27;") in response.content.decode()
    assert not User.objects.filter(username="alex.essai").exists()


@pytest.mark.parametrize("value", ["", "pas-une-date", "yesterday", "beyond"])
def test_the_access_end_rule_is_said(office, firm, value):
    typed = {"yesterday": day(-1).isoformat(), "beyond": day(367).isoformat()}.get(value, value)
    response = office.post(CREATE, form_data(entreprise=str(firm.pk), fin_acces=typed))
    assert response.status_code == 200
    rule = f"Choisissez une fin d'accès entre aujourd'hui et le {shown(day(366))}"
    assert rule in page_text(response)
    assert not User.objects.filter(username="alex.essai").exists()


@pytest.mark.parametrize("offset", [0, 366])
def test_the_access_end_may_be_today_or_in_366_days(office, firm, offset):
    office.post(CREATE, form_data(entreprise=str(firm.pk), fin_acces=day(offset).isoformat()))
    assert User.objects.get(username="alex.essai").access_ends_on == day(offset)


def test_username_and_password_follow_the_account_rules(office, firm, technicien):
    taken = office.post(CREATE, form_data(entreprise=str(firm.pk), identifiant=technicien.username))
    assert "Cet identifiant existe déjà." in taken.content.decode()
    different = office.post(
        CREATE, form_data(entreprise=str(firm.pk), mot_de_passe2=PROVISIONAL + "x")
    )
    assert "Les deux mots de passe ne sont pas les mêmes." in different.content.decode()
    both = office.post(CREATE, form_data(entreprise=str(firm.pk), mot_de_passe1="court"))
    errors = both.context["form"].errors
    assert "trop court" in errors["mot_de_passe1"][0] and "mot_de_passe2" in errors
    weak = office.post(
        CREATE, form_data(entreprise=str(firm.pk), mot_de_passe1="12345", mot_de_passe2="12345")
    )
    assert weak.status_code == 200
    assert not User.objects.filter(username="alex.essai").exists()
    office.post(CREATE, form_data(entreprise=str(firm.pk), identifiant="  Alex.ESSAI "))
    assert User.objects.filter(username="alex.essai").exists()


def test_the_username_is_proposed_from_the_names_like_an_employee(office, firm):
    """Recette P50-10 : le champ restait vide, et l'ajout était refusé. Il suit le prénom et le nom
    pendant la saisie (accounts/propose_username.js) ; laissé vide, le serveur le propose."""
    page = office.get(CREATE).content.decode()
    assert 'data-username-from="id_prenom id_nom"' in page
    assert "accounts/propose_username" in page
    person = {"prenom": "Zoé", "nom": "Carrel d'Exemple", "identifiant": "", "email": ""}
    office.post(CREATE, form_data(entreprise=str(firm.pk), **person))
    office.post(CREATE, form_data(entreprise=str(firm.pk), **person))
    added = User.objects.filter(last_name="Carrel d'Exemple").order_by("pk")
    assert [account.username for account in added] == [
        "zoe.carrel-d-exemple",
        "zoe.carrel-d-exemple2",
    ]


def test_names_without_latin_letters_ask_for_the_username(office, firm):
    count = User.objects.count()
    data = form_data(entreprise=str(firm.pk), prenom="Ж", nom="字", identifiant="")
    page = page_text(office.post(CREATE, data))
    assert "Indiquez l'identifiant, par exemple prenom.nom." in page
    assert User.objects.count() == count


def test_a_missing_name_never_blames_the_username(office, firm):
    page = page_text(
        office.post(CREATE, form_data(entreprise=str(firm.pk), nom="", identifiant=""))
    )
    assert page.count("Indiquez le nom de famille.") == 1
    assert "Ce champ est obligatoire." not in page


def test_an_email_longer_than_the_column_is_refused(office, firm, subcontractor):
    """Le validateur de Django admet 320 caractères, la colonne 254 : refus, pas d'erreur."""
    long_email = "a" * 290 + "@example.test"
    created = office.post(CREATE, form_data(entreprise=str(firm.pk), email=long_email))
    assert created.status_code == 200
    assert not User.objects.filter(username="alex.essai").exists()
    changed = office.post(edit(subcontractor), form_data(entreprise=str(firm.pk), email=long_email))
    assert changed.status_code == 200
    subcontractor.refresh_from_db()
    assert subcontractor.email != long_email


def test_the_company_can_be_chosen_from_the_address(office, firm):
    text = office.get(CREATE, {"entreprise": str(firm.pk)}).content.decode()
    assert f'<option value="{firm.pk}" selected>' in text
    for odd in ("٣", "²", "-1", "abc", "9" * 40, "999999"):
        page = office.get(CREATE, {"entreprise": odd})
        assert page.status_code == 200, odd
        assert f'<option value="{firm.pk}" selected>' not in page.content.decode(), odd


def test_forged_rights_have_no_effect(office, firm, subcontractor):
    forged = {"role": Role.DIRECTION, "is_field_worker": "on", "is_staff": "on"}
    forged["is_superuser"] = "on"
    office.post(CREATE, form_data(entreprise=str(firm.pk), **forged))
    office.post(edit(subcontractor), form_data(entreprise=str(firm.pk), prenom="Sami", **forged))
    for person in User.objects.filter(username__in=["alex.essai", subcontractor.username]):
        assert person.role == Role.SOUS_TRAITANT
        assert not (person.is_field_worker or person.is_staff or person.is_superuser)
    assert User.objects.get(pk=subcontractor.pk).first_name == "Sami"


# --- Fiche et modification ---------------------------------------------------------------------


def test_the_record_shows_contact_company_access_two_factor_and_steps(office, bureau, firm):
    person = factories.subcontractor(
        firm, ends_on=day(20), phone="000 000 00 09", email="sam.essai@example.test"
    )
    site = make.worksite(bureau, name="Villa des Essais")
    make.step(site, bureau, label="Carrelage", start=day(2), end=day(5), team=[person])
    make.step(site, bureau, label="Finitions", start=day(18), end=day(25), team=[person])
    text = page_text(office.get(detail(person)))
    for wanted in (
        "Sam Exemple",
        person.username,
        "000 000 00 09",
        "sam.essai@example.test",
        f'href="/repertoire/entreprises/{firm.pk}/"',
        firm.name,
        f"Actif jusqu'au {shown(day(20))}",
        "Double authentification à activer",
        "Villa des Essais",
        f'href="/chantiers/{site.number}/"',
        "Carrelage",
        f"du {shown(day(2))} au {shown(day(5))}",
        "Finitions",
    ):
        assert wanted in text, wanted
    assert text.count("Finit après la fin de son accès") == 1
    later = text.index("Finitions")
    assert text.index("Finit après la fin de son accès") > later


def test_edit_records_the_changed_fields_and_both_access_ends(office, bureau, subcontractor, firm):
    before = subcontractor.access_ends_on
    response = office.post(
        edit(subcontractor),
        form_data(
            entreprise=str(firm.pk),
            prenom="Samuel",
            telephone="000 000 00 07",
            fin_acces=day(200).isoformat(),
        ),
    )
    assert response.status_code == 302 and response.url == detail(subcontractor)
    subcontractor.refresh_from_db()
    assert (subcontractor.first_name, subcontractor.phone) == ("Samuel", "000 000 00 07")
    assert subcontractor.access_ends_on == day(200)
    assert subcontractor.username != "alex.essai"  # l'identifiant ne change pas
    entry = AuditEntry.objects.get(action="subcontractor.update")
    assert entry.actor == bureau and entry.object_id == str(subcontractor.pk)
    assert set(entry.field.split(", ")) == {
        "first_name",
        "last_name",
        "phone",
        "email",
        "access_ends_on",
    }
    assert (entry.old_value, entry.new_value) == (before.isoformat(), day(200).isoformat())


def test_an_unchanged_past_access_end_does_not_block_an_edit(office, ended, firm):
    data = form_data(entreprise=str(firm.pk), prenom="Noa", nom="Termine", telephone="000")
    data.update(email="", fin_acces=ended.access_ends_on.isoformat())
    response = office.post(edit(ended), data)
    assert response.status_code == 302
    ended.refresh_from_db()
    assert ended.phone == "000" and ended.access_ends_on == day(-1)


def test_an_employee_or_an_absent_account_is_not_found(office, technicien, bureau, firm):
    for person in (technicien, bureau):
        assert office.get(detail(person)).status_code == 404
        assert office.get(edit(person)).status_code == 404
        before = (person.first_name, person.role)
        response = office.post(edit(person), form_data(entreprise=str(firm.pk), prenom="X"))
        assert response.status_code == 404
        person.refresh_from_db()
        assert (person.first_name, person.role) == before
    assert office.get(f"{LIST}999999/").status_code == 404


@pytest.mark.parametrize("viewer", ["technicien", "subcontractor"])
def test_field_and_subcontractors_are_forbidden(request, login_client, subcontractor, viewer):
    client = login_client(request.getfixturevalue(viewer))
    for url in (LIST, CREATE, detail(subcontractor), edit(subcontractor)):
        assert client.get(url).status_code == 403, url
        assert client.post(url, form_data()).status_code in (403, 405), url
    assert not User.objects.filter(username="alex.essai").exists()


def test_list_reads_do_not_grow_with_the_rows(office, bureau, firm):
    def reads() -> int:
        with CaptureQueriesContext(connection) as queries:
            assert office.get(LIST).status_code == 200
        return len(queries)

    factories.subcontractor(firm)
    reads()
    before = reads()
    site = make.worksite(bureau)
    for index in range(5):
        person = factories.subcontractor(factories.company(bureau, name=f"Essai {index} SA"))
        activate_two_factor(person)
        make.step(site, bureau, label=f"Étape {index}", team=[person])
    assert reads() == before


# --- Onglets de la rubrique « Chantiers » (T021, D-304) ------------------------------------------


def test_the_worksites_section_has_two_tabs_for_the_office(office, login_client, technicien):
    assert TABS["chantiers"] == (
        Tab("worksites:list", "Chantiers"),
        Tab("subcontractors:list", "Sous-traitants"),
    )
    assert section_of(resolve(LIST)) == "chantiers"
    assert section_of(resolve(CREATE)) == "chantiers"
    assert section_of(resolve("/sous-traitant/")) == "home"
    tabs = re.compile(r'<nav class="tabs section-tabs" aria-label="Chantiers">(.*?)</nav>', re.S)
    for url, current in (("/chantiers/", "/chantiers/"), (LIST, LIST)):
        found = tabs.search(office.get(url).content.decode())
        assert found, url
        assert f'href="{current}" aria-current="page"' in found.group(1)
        assert 'href="/chantiers/"' in found.group(1) and f'href="{LIST}"' in found.group(1)
    assert "section-tabs" not in login_client(technicien).get("/chantiers/").content.decode()


class _FieldRows(HTMLParser):
    """Noms des champs de chaque rangée « field-row » de la page, dans l'ordre."""

    def __init__(self):
        super().__init__()
        self.depth, self.open, self.rows = 0, [], []

    def handle_starttag(self, tag, attrs):
        found = dict(attrs)
        if tag == "div":
            self.depth += 1
            if "field-row" in (found.get("class") or "").split():
                self.open.append(self.depth)
                self.rows.append([])
        elif tag in ("input", "select", "textarea") and self.open and found.get("name"):
            self.rows[-1].append(found["name"])

    def handle_endtag(self, tag):
        if tag == "div":
            if self.open and self.open[-1] == self.depth:
                self.open.pop()
            self.depth -= 1


def field_rows(page: str) -> list[list[str]]:
    parser = _FieldRows()
    parser.feed(page)
    return parser.rows


def test_the_list_button_is_short_and_keeps_its_full_name(office):
    """Relecture iPad R-121 (D-539) : « Ajouter » tient à droite des filtres et de la recherche ;
    le nom complet reste pour les lecteurs d'écran."""
    page = office.get(LIST).content.decode()
    assert 'Ajouter<span class="visually-hidden"> un sous-traitant</span></a>' in page


def test_the_form_pairs_names_contacts_and_passwords(office, subcontractor):
    """Relecture iPad R-122 (D-539) : prénom et nom, téléphone et e-mail, nouvelle entreprise et
    métier, les deux mots de passe, côte à côte dès que la place suffit ; chaque champ une fois."""
    page = office.get(CREATE).content.decode()
    rows = field_rows(page)
    for pair in (
        ["prenom", "nom"],
        ["telephone", "email"],
        ["nouvelle_entreprise", "metier"],
        ["mot_de_passe1", "mot_de_passe2"],
    ):
        assert pair in rows, rows
    for name in SubcontractorCreateForm.base_fields:
        assert page.count(f'name="{name}"') == (2 if name == "entreprise_choix" else 1), name
    page = office.get(edit(subcontractor)).content.decode()
    assert ["prenom", "nom"] in field_rows(page) and ["telephone", "email"] in field_rows(page)
    for name in SubcontractorForm.base_fields:
        assert page.count(f'name="{name}"') == (2 if name == "entreprise_choix" else 1), name


def test_ending_access_and_resetting_two_factor_ask_first(office, firm, ended):
    """Décision 11 du plan (D-392), point 18 de f4 dans « décidé contre fait » : « Mettre fin à
    l'accès » et « Réinitialiser la double authentification » ouvrent un encadré qui dit ce qui
    part ; le bouton rouge confirme, « Annuler » referme. Accès déjà fini : rien à finir. Ce qui
    coupe l'accès est rouge dès la fiche, comme « Désactiver le compte » d'un employé (D-614)."""
    person = factories.subcontractor(firm, ends_on=day(20))
    page = page_text(office.get(detail(person)))
    for verb, look, name, said in (
        (
            "Réinitialiser la double authentification",
            "secondary",
            "subcontractors:two_factor_reset",
            "Réinitialiser la double authentification de Sam Exemple ? Son application et ses "
            "codes de secours ne fonctionneront plus",
        ),
        (
            "Mettre fin à l'accès",
            "danger",
            "subcontractors:end_access",
            "Mettre fin à l'accès de Sam Exemple ? Ses sessions sont fermées tout de suite",
        ),
    ):
        url = reverse(name, args=[person.pk])
        box = re.search(
            rf'<details class="remove">\s*<summary class="button {look}[^"]*">{re.escape(verb)}'
            rf'</summary>\s*<form method="post" action="{re.escape(url)}">(.*?)</details>',
            page,
            re.S,
        )
        assert box, verb
        assert said in box.group(1)
        assert f'<button type="submit" class="danger">{verb}</button>' in box.group(1)
        assert ">Annuler</a>" in box.group(1)
    assert "Mettre fin à l'accès" not in page_text(office.get(detail(ended)))


def test_a_record_without_contact_details_says_so(office, firm):
    """Relecture iOS R-109 (D-539) : la phrase de la fiche d'un client ou d'une régie, au lieu de
    « Téléphone : — » et « E-mail : — » ; « Modifier », sur la même fiche, les ajoute (D-615).
    Ses cartes vont par deux (R-123)."""
    person = factories.subcontractor(firm)
    page = page_text(office.get(detail(person)))
    assert "<p>Aucune coordonnée.</p>" in page
    assert page.count(f'href="{edit(person)}"') == 1 and "Les ajouter" not in page
    assert "Téléphone : —" not in page and "E-mail : —" not in page
    assert '<div class="sheet-cards">' in page
