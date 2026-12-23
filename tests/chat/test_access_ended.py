"""« Accès terminé » dans un groupe (recette finale, R40-3 ; D-704). La règle est celle de la
connexion : compte fermé, ou lendemain de la fin d'accès d'un sous-traitant. Le bureau le lit dans
la liste des membres et au-dessus du champ ; un ouvrier ou un sous-traitant ne voit rien de plus
qu'avant (un compte fermé, jamais la fin d'accès d'une entreprise). Personnes fictives."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from tests import factories

pytestmark = pytest.mark.django_db

TAG = '<span class="chat-tag">Accès terminé</span>'
ALONE = "Carlo C. ne lit plus ce groupe : son accès est terminé."


@pytest.fixture
def firm(bureau):
    return factories.company(bureau)


def _subcontractor(group, firm, days, first, last):
    """Sous-traitant du groupe, dont l'accès finit dans ``days`` jours."""
    person = factories.subcontractor(
        firm,
        ends_on=timezone.localdate() + timedelta(days=days),
        first_name=first,
        last_name=last,
    )
    factories.chat_member(group, person, added_by=group.created_by)
    return person


@pytest.fixture
def carlo(group, firm):
    """Son accès a pris fin hier ; il est encore dans le groupe de ses chantiers."""
    return _subcontractor(group, firm, -1, "Carlo", "Coquille")


def _conversation(client, group) -> str:
    return client.get(reverse("chat:conversation", args=[group.pk])).content.decode()


def _member(client, group, person) -> str:
    """Rangée de cette personne dans la liste des membres."""
    page = client.get(reverse("chat:members", args=[group.pk])).content.decode()
    rows = [row for row in page.split('<li class="chat-member')[1:] if person.last_name in row]
    assert len(rows) == 1
    return rows[0].split("</li>")[0]


@pytest.mark.parametrize("role", ["bureau", "direction"])
def test_the_office_reads_whose_access_is_over(request, login_client, group, carlo, role):
    """Le constat : le groupe comptait encore « 4 membres » et la liste ne disait rien."""
    user = request.getfixturevalue(role)
    factories.chat_member(group, user, added_by=group.created_by)
    client = login_client(user)
    page = _conversation(client, group)
    assert page.count(ALONE) == 1
    # Dans la zone d'écriture, avant le champ.
    assert page.index("data-compose") < page.index("Carlo C. ne lit plus") < page.index("<textarea")
    row = _member(client, group, carlo)
    assert TAG in row and row.startswith(" chat-member--off")


def test_a_worker_and_a_subcontractor_learn_nothing_more(login_client, technicien, group, firm):
    """La fin d'accès d'un sous-traitant se lit sur sa fiche, au bureau seul : ni sa ligne, ni son
    état, ni une couleur différente pour les autres membres."""
    carlo = _subcontractor(group, firm, -1, "Carlo", "Coquille")
    sasha = _subcontractor(group, firm, 5, "Sasha", "Laine")
    for user in (technicien, sasha):
        client = login_client(user)
        page = _conversation(client, group)
        assert "ne lit plus ce groupe" not in page and "accès est terminé" not in page
        row = _member(client, group, carlo)
        assert "terminé" not in row and "chat-member--off" not in row


def test_a_closed_account_is_marked_for_everyone_as_before(
    login_client, bureau, technicien, technicien_b, group
):
    """Compte fermé : déjà dit à tous les membres (« compte désactivé ») ; le mot change, la ligne
    au-dessus du champ reste au bureau, seul à pouvoir retirer cette personne."""
    technicien_b.is_active = False
    technicien_b.save(update_fields=["is_active"])
    for user in (bureau, technicien):
        assert TAG in _member(login_client(user), group, technicien_b)
    line = f"{technicien_b.first_name} {technicien_b.last_name[0]}. ne lit plus ce groupe"
    assert line in _conversation(login_client(bureau), group)
    assert line not in _conversation(login_client(technicien), group)


def test_the_last_day_still_reads_and_a_gone_member_never_counts(login_client, bureau, group, firm):
    """Fin d'accès incluse (D-303) : rien le dernier jour ; rien non plus pour une personne qui
    n'est plus dans le groupe."""
    _subcontractor(group, firm, 0, "Dora", "Filet")
    gone = _subcontractor(group, firm, -3, "Hugo", "Siphon")
    group.memberships.filter(user=gone).delete()
    assert "ce groupe : " not in _conversation(login_client(bureau), group)


def test_several_people_share_one_line(login_client, bureau, group, firm):
    client = login_client(bureau)
    for first, last in (("Sasha", "Laine"), ("Carlo", "Coquille")):
        _subcontractor(group, firm, -1, first, last)
    line = "Carlo C. et Sasha L. ne lisent plus ce groupe : leur accès est terminé."
    assert _conversation(client, group).count(line) == 1
    _subcontractor(group, firm, -9, "Nino", "Raccord")
    line = "Carlo C., Nino R. et 1 autre ne lisent plus ce groupe : leur accès est terminé."
    assert _conversation(client, group).count(line) == 1
    _subcontractor(group, firm, -9, "Alba", "Joint")
    line = "Alba J., Carlo C. et 2 autres ne lisent plus ce groupe : leur accès est terminé."
    assert _conversation(client, group).count(line) == 1


def test_an_archived_group_has_no_field_and_no_line(login_client, bureau, group, carlo):
    group.archived_at = timezone.now()
    group.archived_by = bureau
    group.save(update_fields=["archived_at", "archived_by"])
    assert "ne lit plus ce groupe" not in _conversation(login_client(bureau), group)
