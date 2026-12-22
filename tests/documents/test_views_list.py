"""Page de la rubrique « Documents » (lot F8 ; contracts/routes.md `documents:list`, US2).

Bureau : tout, « Ajouter un document » et la pastille de visibilité ; technicien : ses
documents, sans ajout ni pastille. Filtres et pages dans l'adresse ; valeur inconnue ignorée ;
chaque rangée mène à sa place ; un titre piégé reste du texte.
"""

import pytest
from django.urls import reverse

from apps.interventions.attachments import add_attachment
from apps.interventions.models import AttachmentKind
from tests import factories, pages
from tests import files as test_files
from tests.worksites import make

pytestmark = pytest.mark.django_db
URL = reverse("documents:list")


@pytest.fixture
def mine(bureau, technicien):
    return factories.planned(bureau, [technicien], make.today())


def test_the_office_sees_every_document_with_its_pill_and_the_add_button(office, bureau, mine):
    shown = factories.document(bureau, label="Plan de la chaufferie", team_visible=True)
    prices = factories.document(bureau, label="Devis signé", has_prices=True)
    response = office.get(URL)
    page = response.content.decode()
    assert response.status_code == 200
    assert reverse("documents:add") in page
    assert "Plan de la chaufferie" in page and "Devis signé" in page
    assert "Montré à l&#x27;équipe" in page and "doc-price-mark" in page
    assert reverse("documents:detail", args=[shown.pk]) in page
    assert reverse("documents:detail", args=[prices.pk]) in page
    assert "2 documents" in page


def test_the_worker_sees_his_documents_without_add_button_or_pill(field, bureau, mine):
    factories.document(bureau, label="Notice de la pompe", intervention=mine, team_visible=True)
    factories.document(bureau, label="Devis caché", has_prices=True)
    factories.document(bureau, label="Note du bureau", intervention=mine)
    page = field.get(URL).content.decode()
    assert "Notice de la pompe" in page
    assert "Devis caché" not in page and "Note du bureau" not in page
    assert reverse("documents:add") not in page
    assert "Bureau seulement" not in page and "Montré à l&#x27;équipe" not in page
    assert "Contient des prix" not in page
    assert "1 document" in page


def test_both_views_and_the_bons_only_in_all_files(office, bureau, mine):
    add_attachment(mine, test_files.pdf("bon-du-jour.pdf"), kind=AttachmentKind.BON, actor=bureau)
    factories.document(bureau, label="Schéma rangé")
    filed = office.get(URL).content.decode()
    everything = office.get(URL, {"vue": "tous"}).content.decode()
    assert "Schéma rangé" in filed and "bon-du-jour.pdf" not in filed
    assert "Schéma rangé" in everything and "bon-du-jour.pdf" in everything
    assert "Bons de travail" not in filed and "Bons de travail" in everything
    assert "2 fichiers" in everything


def test_unknown_values_are_ignored(office, bureau):
    factories.document(bureau, label="Toujours là")
    response = office.get(
        URL, {"vue": "x", "nature": "gif", "rattachement": "?", "periode": "1an", "page": "abc"}
    )
    assert response.status_code == 200
    assert "Toujours là" in response.content.decode()
    assert office.get(URL, {"page": "9" * 40}).status_code == 200
    # « ² » passe str.isdigit() mais pas int() : jamais une erreur 500 (revue GStack).
    assert office.get(URL, {"page": "²"}).status_code == 200


def test_filters_stay_in_the_tabs_the_search_and_the_pages(office, bureau):
    for index in range(26):
        factories.document(bureau, name=f"plan-{index:02d}.pdf", is_plan=True)
    response = office.get(URL, {"nature": "plan", "q": "plan", "periode": "7j"})
    page = response.content.decode()
    assert "Page 1 sur 2" in page
    assert 'href="?nature=plan&amp;periode=7j&amp;q=plan&amp;page=2"' in page
    assert 'href="?vue=tous&amp;nature=plan&amp;periode=7j&amp;q=plan"' in page
    assert 'name="periode" value="7j"' in page  # gardé par la recherche
    second = office.get(URL, {"nature": "plan", "q": "plan", "periode": "7j", "page": "2"})
    text = second.content.decode()
    assert "Page 2 sur 2" in text
    # « ← Précédente » du gabarit commun des pages (D-606) : le numéro de la première page écrit.
    assert 'href="?nature=plan&amp;periode=7j&amp;q=plan&amp;page=1"' in text


def test_the_pages_are_also_above_the_list(office, bureau):
    """Décision 9, point 6 de f4 dans « décidé contre fait » : le même changement de page au-dessus
    de la liste, seulement s'il y a plus d'une page."""
    for index in range(26):
        factories.document(bureau, name=f"plan-{index:02d}.pdf", is_plan=True)
    response = office.get(URL, {"nature": "plan"})
    # Le gabarit commun des pages (D-606), celui des autres listes.
    assert "interventions/billing/_pages.html" in [used.name for used in response.templates]
    page = response.content.decode()
    top = page.index('aria-label="Pages, en haut de la liste"')
    assert top < page.index('<ul class="doc-list') < page.index('aria-label="Pages"')
    assert page.count("Page 1 sur 2") == 2
    one = office.get(URL, {"nature": "plan", "q": "plan-07"}).content.decode()
    assert "en haut de la liste" not in one and "Page 1 sur" not in one


def test_our_company_is_named_as_ours(office, bureau):
    """C-G12, décision 23, point 9 de f4 dans « décidé contre fait » : dans « Documents »,
    « Entreprise » voulait dire « chez nous » alors que le Répertoire et les sous-traitants
    l'emploient pour une autre société ; on écrit « Notre entreprise »."""
    factories.document(bureau, name="charte-fictive.pdf")
    listed = office.get(URL).content.decode()
    assert ">Notre entreprise<" in listed and ">Entreprise<" not in listed
    form = office.get(reverse("documents:add")).content.decode()
    assert "Notre entreprise</label>" in form


def test_each_row_opens_its_file(office, bureau, mine):
    attachment = add_attachment(
        mine, test_files.pdf("schema.pdf"), kind=AttachmentKind.DOCUMENT, actor=bureau
    )
    page = office.get(URL).content.decode()
    assert attachment.original_name in page
    assert f'href="{reverse("documents:attachment", args=[attachment.pk])}"' in page


def test_a_trapped_title_stays_text(office, bureau):
    factories.document(bureau, label='<script>alert("x")</script>', name="<b>gras</b>.pdf")
    page = office.get(URL).content.decode()
    assert "<script>alert" not in page
    assert "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;" in page


def test_empty_states(office, field):
    # Point 11 de f4 : la liste vide est une carte, avec le bouton pour le bureau seulement.
    add = f'<a class="button secondary" href="{reverse("documents:add")}">Ajouter un document</a>'
    assert add in office.get(URL).content.decode()
    shown = field.get(URL).content.decode()
    assert "Aucun document ne vous est montré" in shown and add not in shown
    filtered = office.get(URL, {"nature": "video"}).content.decode()
    # R52-6 : la même carte quand les filtres ne donnent rien, avec de quoi en sortir.
    assert '<div class="card empty-state">' in filtered
    assert "Aucun fichier ne correspond à ces filtres." in filtered
    assert '<a class="button secondary" href="?">Tout afficher</a></div>' in filtered


def test_the_lists_fold_behind_filter_with_their_count(office, bureau):
    """Passage final du lot L2 : au téléphone, les trois listes et « Tout afficher » sont rangés
    sous « Filtrer (n) », n listes choisies (le pli est caché au bureau par site.css) ; un choix
    met aussi à jour le nombre (hx-select-oob)."""
    page = office.get(URL).content.decode()
    fold = page.index('<details class="filters-fold doc-filters-fold">')
    form = page.index('<form method="get" class="doc-filters"', fold)
    assert fold < page.index('<summary class="button secondary">Filtrer', fold) < form
    assert form < page.index('<span id="doc-clear">', form) < page.index("</details>", form)
    assert '<span id="filters-active"></span>' in page
    oob = "#doc-clear,#filters-active,#doc-views,#doc-search-keep,#doc-search-clear"
    assert f'hx-select-oob="{oob}"' in page
    chosen = office.get(URL, {"nature": "plan", "periode": "7j", "q": "plan"}).content.decode()
    assert '<span aria-hidden="true"> (2)</span>' in chosen
    assert "2 filtres choisis" in chosen


def test_the_search_and_the_views_keep_the_chosen_lists(office, bureau):
    """Revue GStack du passage final de L2 : un choix fait sans rechargement (D-399) remet aussi à
    jour les champs gardés par la recherche, son « Effacer » et les onglets de vue ; sinon,
    chercher après avoir choisi « Plan » perdait le filtre."""
    page = office.get(URL, {"nature": "plan", "periode": "7j", "q": "plan"}).content.decode()
    keep = page[page.index('<span id="doc-search-keep">') :]
    keep = keep[: keep.index("</span>")]
    assert '<input type="hidden" name="nature" value="plan">' in keep
    assert '<input type="hidden" name="periode" value="7j">' in keep
    assert 'name="q"' not in keep
    views = page[page.index('<nav class="tabs doc-views" id="doc-views"') :]
    views = views[: views.index("</nav>")]
    assert 'href="?vue=tous&amp;nature=plan&amp;periode=7j&amp;q=plan"' in views
    clear = page[page.index('<span id="doc-search-clear">') :]
    assert clear.index('href="?nature=plan&amp;periode=7j"') < clear.index("</a>")
    bare = office.get(URL).content.decode()
    assert '<span id="doc-search-keep"></span>' in bare
    assert '<span id="doc-search-clear"></span>' in bare


def test_worksite_photos_have_a_thumbnail_and_a_clear_title(field, office, bureau, technicien):
    """Relecture iOS du groupe 2, R-7 (D-538) : dans « Tous les fichiers », une photo de chantier
    a sa vignette et un titre clair, l'étape ou le chantier (le chantier est écrit dessous),
    jamais le nom de son fichier ; R-8 : la colonne de la pastille n'existe que pour le bureau."""
    site = make.worksite(bureau, name="Villa des Vignettes", team=[technicien])
    step = make.step(site, bureau, label="Pose", team=[technicien])
    with_step = make.photo(site, technicien, step_=step, name="etape-2-1.png")
    alone = make.photo(site, bureau, name="sans-etape.png")
    page = field.get(URL, {"vue": "tous"}).content.decode()
    for photo in (with_step, alone):
        thumb = reverse("worksites:photo_thumb", args=[site.number, photo.pk])
        assert f'src="{thumb}"' in page
        assert field.get(thumb).status_code == 200
    assert "Photo de l&#x27;étape « Pose »" in page and "Photo du chantier" in page
    # Le rattachement sous le titre, son « · » dessiné (D-407) : la page comme on la lit.
    assert f"Chantier {site.number} · Villa des Vignettes" in pages.as_read(page)
    assert "etape-2-1" not in page and "sans-etape" not in page
    assert "doc-row--flags" not in page
    assert 'class="doc-row doc-row--flags"' in office.get(URL, {"vue": "tous"}).content.decode()
