"""L'adresse d'un client privé n'est plus perdue à l'import (constat R56-1, D-731).

La ligne d'un particulier, d'un propriétaire ou d'une administration porte son adresse : elle va
aussi sur sa fiche, jamais par-dessus une adresse déjà écrite, et l'aperçu le dit. Pour une régie,
l'adresse est celle d'un immeuble géré : sa fiche ne la reçoit pas.
"""

import pytest

from apps.core.models import AuditEntry
from apps.directory.models import Building, Requester
from apps.tables.imports import directory, flow
from tests import factories
from tests.tables import files

pytestmark = pytest.mark.django_db

HEAD = (
    "Type de client",
    "Nom du client",
    "Téléphone",
    "E-mail",
    "Rue",
    "Numéro",
    "NPA",
    "Localité",
)
WRITTEN = "Chemin du Modèle 3\n1212 Exempleville"


def _row(name, kind="Particulier", street="Chemin du Modèle", number="3"):
    place = (street, number, "1212", "Exempleville") if street else ("", "", "", "")
    return (kind, name, "", "", *place)


def _file(*rows) -> bytes:
    return files.xlsx([HEAD, *rows])


def _verify(content, user) -> flow.Preview:
    return flow.verify(directory.KIND, "clients.xlsx", content, user)


def _import(content, user) -> flow.Done:
    done = flow.run(directory.KIND, "clients.xlsx", content, user, _verify(content, user).token)
    assert isinstance(done, flow.Done), done
    return done


def _address(name) -> str:
    return Requester.objects.get(name=name).address


@pytest.mark.parametrize("kind", ["Particulier", "Propriétaire", "Administration publique"])
def test_the_address_of_the_line_goes_on_the_sheet_of_a_private_client(direction, kind):
    _import(_file(_row("Mme Exemple", kind)), direction)
    assert _address("Mme Exemple") == WRITTEN
    # L'immeuble est toujours créé, sans gérance.
    assert str(Building.objects.get()) == "Chemin du Modèle 3, 1212 Exempleville"
    assert Building.objects.get().managing_agency is None


def test_the_sheet_of_an_agency_never_takes_the_address_of_a_building(direction):
    preview = _verify(_file(_row("Exemple Gérance SA", "Régie")), direction)
    assert preview.announced == []
    _import(_file(_row("Exemple Gérance SA", "Régie")), direction)
    assert _address("Exemple Gérance SA") == ""
    assert Building.objects.get().managing_agency.name == "Exemple Gérance SA"


def test_a_line_without_an_address_leaves_the_sheet_without_one(direction):
    _import(_file(_row("Mme Exemple", street="")), direction)
    assert _address("Mme Exemple") == ""


def test_an_address_already_written_is_kept_and_the_preview_says_so(direction):
    factories.requester(name="Mme Exemple", kind="particulier", address="Rue Gardée 1\n1200 Genève")
    content = _file(_row("Mme Exemple"))
    preview = _verify(content, direction)
    assert preview.announced == [
        "Ligne 2 : le client a déjà une adresse sur sa fiche, elle n'est pas changée."
    ]
    assert _import(content, direction).summary == "1 ligne du répertoire créée, 0 déjà présentes"
    assert _address("Mme Exemple") == "Rue Gardée 1\n1200 Genève"


def test_the_same_address_written_differently_is_not_announced(direction):
    """« ch. du modèle 3, 1212 EXEMPLEVILLE » est la même adresse : rien n'est perdu."""
    factories.requester(
        name="Mme Exemple", kind="particulier", address="ch. du modèle 3, 1212 EXEMPLEVILLE"
    )
    assert _verify(_file(_row("Mme Exemple")), direction).announced == []


def test_several_buildings_for_one_owner_keep_the_first_address(direction):
    content = _file(
        _row("M. Modèle", "Propriétaire"),
        _row("M. Modèle", "Propriétaire", street="Rue des Essais", number="8"),
        _row("M. Modèle", "Propriétaire", street="Rue des Essais", number="9"),
    )
    preview = _verify(content, direction)
    assert preview.announced == [
        "Lignes 3 et 4 : le client a déjà une adresse sur sa fiche, elle n'est pas changée."
    ]
    _import(content, direction)
    assert _address("M. Modèle") == WRITTEN
    assert Building.objects.count() == 3


def test_a_client_already_there_without_an_address_receives_it_once(direction):
    """Le fichier importé hier, quand l'adresse se perdait : importé de nouveau, il complète les
    fiches sans rien créer ; une troisième fois, il ne change plus rien."""
    factories.requester(name="Mme Exemple", kind="particulier", phone="022 000 00 01")
    factories.building(
        street="Chemin du Modèle", number="3", postal_code="1212", city="Exempleville"
    )
    content = _file(_row("Mme Exemple"))
    preview = _verify(content, direction)
    assert (len(preview.new), len(preview.completed), len(preview.present)) == (0, 1, 0)
    assert preview.announced == [
        "1 client déjà présent n'a pas d'adresse sur sa fiche : celle du fichier y est ajoutée "
        "(ligne 2)."
    ]
    done = _import(content, direction)
    assert done.summary == (
        "0 lignes du répertoire créées, 1 déjà présente, 1 fiche complétée par son adresse"
    )
    assert _address("Mme Exemple") == WRITTEN
    # Le journal note l'élément changé, jamais l'adresse (D-027).
    entry = AuditEntry.objects.get(action="requester.update", field="address")
    assert (entry.old_value, entry.new_value) == ("", "")
    again = _verify(content, direction)
    assert (len(again.new), len(again.completed), len(again.present)) == (0, 0, 1)
    assert again.announced == []
    assert (Requester.objects.count(), Building.objects.count()) == (1, 1)


def test_an_address_completed_since_the_preview_brings_the_preview_back(direction):
    client = factories.requester(name="Mme Exemple", kind="particulier")
    factories.building(
        street="Chemin du Modèle", number="3", postal_code="1212", city="Exempleville"
    )
    content = _file(_row("Mme Exemple"))
    token = _verify(content, direction).token
    Requester.objects.filter(pk=client.pk).update(address="Rue Gardée 1\n1200 Genève")
    back = flow.run(directory.KIND, "clients.xlsx", content, direction, token)
    assert isinstance(back, flow.Preview) and back.refusal == flow.CHANGED
    assert _address("Mme Exemple") == "Rue Gardée 1\n1200 Genève"
