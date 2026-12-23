"""Fiche et rapport de l'intervenant comme les maquettes (s1-08, s1-09 ; D-147, D-148).

Fiche : la nature en titre et le numéro en petit, l'objet court, « À réaliser », les collègues
seulement s'il y en a, la rue puis le lieu exact, les photos en vignettes. Rapport : le
récapitulatif, « Modifier » qui ramène au rapport (comme les photos et le matériel ouverts
depuis lui), une corbeille sur ses propres photos, le matériel « × », la place de la
signature au doigt (F1) et « Terminer et envoyer le rapport ». Aucun écran du téléphone ne
montre de prix
ni de facturation, même par la teinte d'un statut (FR-004, D-031).
"""

import re
import uuid

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.interventions import attachments, fieldwork, photos
from apps.interventions.models import Intervention
from tests import factories, files, pages

pytestmark = pytest.mark.django_db

# Jamais au téléphone : facturation, prix, tiers payeur, référence du bon, teinte « facturée ».
BILLING = (
    "factur",
    "Factur",
    "prix",
    "Prix",
    "CHF",
    "status--off",
    "status--due",
    "Régie Facture SA",
    "BT-4521",
)
SUBJECT = escape("Chasse d'eau bloquée")
# Texte du gabarit, pas une donnée : écrit tel quel, sans échappement.
REPORT_TITLE = "Rapport d'intervention"


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def today():
    return timezone.localdate()


@pytest.fixture
def field(login_client, technicien):
    return login_client(technicien)


@pytest.fixture
def mine(bureau, technicien, today):
    """Intervention du jour, seul, facturée à un tiers, avec la référence du bon."""
    request_ = factories.intervention(
        bureau,
        description="Chasse d'eau bloquée ! Elle coule sans arrêt depuis hier soir.",
        invoice_recipient=factories.requester(name="Régie Facture SA"),
        work_order_ref="BT-4521",
    )
    return factories.planned(bureau, [technicien], today, intervention_=request_)


def _url(name, intervention, *args):
    return reverse(f"field:{name}", args=[intervention.number, *args])


def _page(client, url):
    response = client.get(url)
    assert response.status_code == 200, url
    return response.content.decode()


def _photo(intervention, actor, name="evier.jpg"):
    reduced = photos.reduce(files.image(name, "JPEG", (64, 48)))
    return fieldwork.add_photos(intervention, [reduced], actor=actor, token=uuid.uuid4()).added[0]


def _back_to(url):
    return f'<a class="back" href="{url}">'


# Fiche (s1-08) ------------------------------------------------------------------------------


def test_fiche_reads_like_the_mockup(field, mine):
    page = _page(field, _url("detail", mine))
    number = mine.number
    assert (
        # Sans icône, comme s1-08 : la carte du dessous a la clé (D-404).
        f'<h1><span aria-hidden="true">Dépannage</span>'
        f'<span class="visually-hidden">Dépannage, intervention {number}</span></h1>'
    ) in page
    assert f'<span class="head-number" aria-hidden="true">{number}</span>' in page
    assert f'<h2 id="objet">{SUBJECT}</h2>' in page
    assert ">À réaliser</span>" in page
    building = mine.location.building
    assert f"<span>{escape(building.street_line)}, {escape(building.city)}</span>" in page
    assert f'<span class="route-place">{escape(mine.location.place)}</span>' in page
    # Seul : personne d'autre à nommer ; le retour mène à l'accueil.
    assert "job-people" not in page
    assert _back_to(reverse("home")) in page


def test_fiche_names_the_colleagues_only(field, bureau, technicien, technicien_b, today):
    both = factories.planned(bureau, [technicien, technicien_b], today)
    page = _page(field, _url("detail", both))
    assert '<p class="job-people i-users">Avec Lou Lavabo</p>' in page
    assert "(vous)" not in page


def test_fiche_shows_field_photos_as_thumbnails(field, bureau, technicien, mine):
    photo = _photo(mine, technicien)
    # Plan montré au technicien par le bureau (D-643).
    plan = attachments.add_attachment(
        mine, files.image("plan.png"), kind="document", actor=bureau, shown=True
    )
    page = _page(field, _url("detail", mine))
    thumb = reverse("attachments:thumb", args=[photo.pk])
    assert f'<img src="{thumb}" alt="Photo evier.jpg" loading="lazy" decoding="async">' in page
    assert reverse("attachments:serve", args=[photo.pk]) in page
    # Un document garde sa tuile à icône et son nom, sans vignette.
    assert reverse("attachments:thumb", args=[plan.pk]) not in page
    assert '<span class="media-name">plan.png</span>' in page


# Rapport (s1-09) ----------------------------------------------------------------------------


def test_report_reads_like_the_mockup(field, technicien, mine):
    # Le récapitulatif montré au client est titré par l'objet seul (F1, FR-006).
    Intervention.objects.filter(pk=mine.pk).update(
        report="Joint changé.", subject="Chasse d'eau bloquée"
    )
    for quantity, unit, label in (("2", "pce", "Joint"), ("2.5", "m", "Tube cuivre")):
        fieldwork.add_material(
            mine, actor=technicien, token=uuid.uuid4(), quantity=quantity, unit=unit, label=label
        )
    page = _page(field, _url("visit", mine))
    assert f'<h1 class="i-report">{REPORT_TITLE}</h1>' in page
    assert f'<p class="recap-title">{SUBJECT}</p>' in page
    assert ">Travaux effectués</h2>" in page  # comme s1-09, ce que lit le client (D-404)
    assert "Joint changé." in page
    edit = (
        f'<a class="report-edit i-pen" href="{_url("report", mine)}?retour=fin" data-worker-only>'
    )
    assert edit in page  # caché pendant que le client signe (recette R13-4)
    material = _url("material", mine)
    assert f'href="{material}?retour=fin">Joint × 2<span' in page
    assert f'href="{material}?retour=fin">Tube cuivre × 2,5 m<span' in page
    assert f'href="{_url("photos", mine)}?retour=fin">Ajouter une photo</a>' in page
    assert "Signature du client" in page
    assert "Le client signe dans le cadre, au doigt." in page
    # Le texte montré suit l'issue (recette R12-5, D-811) : essais du navigateur.
    assert ">Terminer et envoyer le rapport</span>" in page and ">Envoyer le rapport</span>" in page
    # « À poursuivre » est l'autre issue du même envoi (F1, D-194).
    assert 'name="outcome" value="a_poursuivre"' in page
    # Le retour du rapport mène à la fiche.
    assert _back_to(_url("detail", mine)) in page


def test_report_offers_the_trash_on_my_own_photos_only(
    field, bureau, technicien, technicien_b, today
):
    both = factories.planned(bureau, [technicien, technicien_b], today)
    own, theirs = _photo(both, technicien, "mienne.jpg"), _photo(both, technicien_b, "sienne.jpg")
    page = _page(field, _url("visit", both))
    for photo in (own, theirs):
        assert reverse("attachments:thumb", args=[photo.pk]) in page
    assert _url("photo_remove", both, own.pk) in page
    assert "Retirer la photo mienne.jpg" in page
    assert _url("photo_remove", both, theirs.pk) not in page
    assert '<input type="hidden" name="retour" value="fin">' in page


def test_the_trash_of_the_report_comes_back_to_it(field, technicien, mine):
    first, second = _photo(mine, technicien), _photo(mine, technicien)
    response = field.post(_url("photo_remove", mine, first.pk), {"retour": "fin"})
    assert response.status_code == 302
    assert response.url == _url("visit", mine)
    assert "Photo retirée." in _page(field, response.url)
    response = field.post(
        _url("photo_remove", mine, second.pk), {"retour": "fin"}, HTTP_HX_REQUEST="true"
    )
    assert response["HX-Redirect"] == _url("visit", mine)


@pytest.mark.parametrize(
    "sent", ["https://ailleurs.example/", "//ailleurs.example", "detail", "FIN", ""]
)
def test_the_return_is_a_closed_list(field, technicien, mine, sent):
    photo = _photo(mine, technicien)
    response = field.post(_url("photo_remove", mine, photo.pk), {"retour": sent})
    assert response.url == _url("detail", mine)
    page = _page(field, f"{_url('report', mine)}?retour={sent}")
    assert 'name="retour"' not in page
    assert _back_to(_url("detail", mine)) in page


def test_a_closed_intervention_goes_back_to_the_fiche(field, technicien, mine):
    photo = _photo(mine, technicien)
    factories.force_status(mine, "terminee")
    response = field.post(_url("photo_remove", mine, photo.pk), {"retour": "fin"})
    assert response.url == _url("detail", mine)
    response = field.get(f"{_url('report', mine)}?retour=fin")
    assert response.url == _url("detail", mine)


def test_edits_opened_from_the_report_come_back_to_it(field, mine):
    for name in ("report", "photos", "material"):
        page = _page(field, f"{_url(name, mine)}?retour=fin")
        assert '<input type="hidden" name="retour" value="fin">' in page, name
        assert _back_to(_url("visit", mine)) in page, name
    sent = {
        "token": str(uuid.uuid4()),
        "text": "Joint changé.",
        "base": fieldwork.fingerprint(""),
        "retour": "fin",
    }
    response = field.post(_url("report", mine), sent)
    assert response.url == _url("visit", mine)
    sent = {"token": str(uuid.uuid4()), "quantity": "1", "unit": "pce", "label": "Joint"}
    response = field.post(_url("material", mine), {**sent, "retour": "fin"})
    assert response.url == _url("visit", mine)
    # Ouvert depuis la fiche : retour à la fiche, comme avant.
    sent["token"] = str(uuid.uuid4())
    assert field.post(_url("material", mine), sent).url == _url("detail", mine)


def test_the_report_has_one_drawing_everywhere(field, mine):
    """Une icône par sens (T-A23, look-c n° 14) : le compte rendu garde la plume de son entrée du
    menu, sur sa page et dans le rapport ; le rapport garde le document coché."""
    page = _page(field, _url("report", mine))
    assert '<h1 class="i-pen">Compte rendu</h1>' in page
    visit = _page(field, _url("visit", mine))
    # « Travaux effectués » (D-404) avec le dessin du compte rendu (D-598).
    assert '<h2 id="travaux" class="card-title i-pen">Travaux effectués</h2>' in visit
    assert f'<h1 class="i-report">{REPORT_TITLE}</h1>' in visit


def test_dictation_goes_through_the_phone_keyboard(field, mine):
    """T-A5 : « Dicter » est un libellé du texte (le curseur s'y place, le clavier s'ouvre), en
    bouton, avec une seule consigne ; « Enregistrer » dans la barre collée en bas de l'écran."""
    page = _page(field, _url("report", mine))
    assert re.search(r'<label for="id_text" class="button secondary i-mic">Dicter</label>', page)
    assert page.count("micro du clavier") == 1
    assert "micro du clavier du téléphone" not in page  # TAB-F9 (L1) : aussi la tablette
    bar = page.index('<div class="field-actions">')
    assert bar < page.index("Enregistrer le compte rendu") < page.index("</form>", bar)


# Jamais de facturation au téléphone ---------------------------------------------------------


@pytest.mark.parametrize(
    "status", ["planifiee", "en_cours", "terminee", "facturee", "non_facturable"]
)
def test_no_phone_screen_shows_billing(field, mine, status):
    factories.force_status(mine, status)
    home = reverse("home")
    urls = [home, f"{home}?vue=a-venir", reverse("field:planning"), reverse("field:week")]
    urls.append(_url("detail", mine))
    if status in ("planifiee", "en_cours"):
        urls += [_url(name, mine) for name in ("visit", "report", "photos", "material", "hours")]
    for url in urls:
        pages.assert_absent(_page(field, url), BILLING, url)
    if status in ("terminee", "facturee", "non_facturable"):
        detail = _page(field, _url("detail", mine))
        assert '<span class="status status--ok status--check">Terminée</span>' in detail
