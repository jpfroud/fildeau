"""Ce qu'Excel écrit de travers dans un fichier importé (D-890)."""

import io
import re
import zipfile
from datetime import datetime
from decimal import Decimal

import pytest

from apps.directory import services
from apps.directory.forms import RequesterForm
from apps.tables.imports import reading, values, worksites
from tests.tables import files
from tests.tables.test_import_kinds import WORKSITE, _line, _reasons


@pytest.mark.parametrize("size", ["A1", "A1:B3"])
def test_a_wrong_sheet_size_loses_no_line(size):
    content = files.xlsx([["Famille", "Article"], *[["Joints", f"Joint {n}"] for n in range(10)]])
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(content)) as source, zipfile.ZipFile(out, "w") as target:
        for name in source.namelist():
            body = source.read(name)
            if name.endswith("sheet1.xml"):
                new = f'<dimension ref="{size}"'.encode()
                body, done = re.subn(rb'<dimension ref="[^"]+"', new, body)
                assert done == 1
            target.writestr(name, body)
    sheet = reading.read("import.xlsx", out.getvalue())
    assert sheet.headings == ("Famille", "Article") and len(sheet.rows) == 10


def test_a_number_turned_into_a_date_is_refused():
    line = _line(worksites.KIND, {**WORKSITE, "Numéro": datetime(2026, 5, 3)})
    assert _reasons(line) == {("Numéro", values.AS_DATE)}


def test_a_giant_number_is_refused_with_its_reason():
    line = _line(worksites.KIND, {**WORKSITE, "Budget d'heures": "9" * 5000})
    assert _reasons(line) == {("Budget d'heures", values.BAD_WHOLE)}


def test_the_noise_of_a_formula_is_dropped():
    assert values.amount(1250.5000000000002) == Decimal("1250.50")
    assert values.quantity(0.1 + 0.2) == Decimal("0.3")
    with pytest.raises(values.ValidationError):
        values.amount(12.345)  # une vraie troisième décimale se refuse toujours


@pytest.mark.django_db
def test_two_names_without_latin_letters_stay_two_clients(bureau):
    first, _ = services.find_or_create_requester(kind="particulier", name="Иван", actor=bureau)
    second, created = services.find_or_create_requester(
        kind="particulier", name="Ольга", actor=bureau
    )
    assert created and first.pk != second.pk
    again, created = services.find_or_create_requester(
        kind="particulier", name="ИВАН", actor=bureau
    )
    assert again == first and not created


@pytest.mark.django_db
@pytest.mark.parametrize(("name", "accepted"), [("Иван", True), ("?", False)])
def test_a_name_without_latin_letters_is_a_name(name, accepted):
    """D-893 et D-901 ensemble : des lettres de n'importe quel alphabet, jamais un signe seul."""
    assert ("name" in RequesterForm({"name": name}).errors) is not accepted
