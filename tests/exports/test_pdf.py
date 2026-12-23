"""Mise en page du rapport PDF, sans base (T160 ; US6-2, FR-049, D-052, D-055).

Le rendu reçoit des données déjà choisies (``apps.exports.report``) : ces tests vérifient
qu'il les écrit toutes, lisiblement, avec la police embarquée, et qu'une saisie n'est jamais
interprétée comme une balise.
"""

import dataclasses
import io
from concurrent.futures import ThreadPoolExecutor

import pytest
from PIL import Image
from pypdf import PdfReader

from apps.exports import pdf

SWISS = ["Zürich", "Neuchâtel", "Genève", "« œ »", "č", "ć", "ł", "ş", "½", "ø", "’", "–"]
MARKUP = (
    '<b>gras</b> <font color="red" size="40">rouge</font> <img src="/etc/hostname" '
    'width="50" height="50"/> &amp; <a href="https://exemple.invalid">lien</a> <para>'
)


def jpeg(size=(640, 480), color=(200, 120, 40)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="JPEG")
    return buffer.getvalue()


def png(size=(300, 120)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGBA", size, (20, 60, 120, 128)).save(buffer, format="PNG")
    return buffer.getvalue()


def photo(number=1, size=(640, 480), image=None) -> pdf.Photo:
    return pdf.Photo(
        caption=f"Photo {number} · ajoutée le 14.12.2026 par Tom Terrain",
        # Une couleur par numéro : un PDF n'embarque qu'une fois une image identique.
        image=jpeg(size, (40 * number % 256, 120, 40)) if image is None else image,
        width=size[0],
        height=size[1],
    )


BASE = pdf.Report(
    number="2026-0042",
    produced_on="16.12.2026 à 10:05",
    company="Sanitaires Fictifs Sàrl",
    status="Terminée",
    requester="Régie Zürich & Fils",
    building="Rue de Neuchâtel 3, 1000 Genève",
    place="App. 21, étage 2",
    work_order_ref="BT-100",
    appointment="lundi 14.12.2026, le matin",
    workers=("Lou Lavabo", "Tom Terrain"),
    description="Fuite sous l’évier – « œ », č, ć, ł, ş, ½, ø.\nDeuxième ligne.",
    hours=(
        pdf.HoursRow("lundi 14.12.2026", "Lou Lavabo", "—", "1 h 30"),
        pdf.HoursRow("lundi 14.12.2026", "Tom Terrain", "08:00–10:30, 13:00–14:00", "3 h 30"),
    ),
    hour_totals=(pdf.Total("Lou Lavabo", "1 h 30"), pdf.Total("Tom Terrain", "3 h 30")),
    hours_total="5 h",
    material=(pdf.MaterialRow("1,5", "m", "Tube cuivre ø 15 mm"),),
    report="Joint changé, essai d’étanchéité concluant.",
    photos=(photo(),),
)


def report(**changes) -> pdf.Report:
    return dataclasses.replace(BASE, **changes)


def read(data: bytes) -> PdfReader:
    assert data.startswith(b"%PDF-")
    assert b"%%EOF" in data[-32:]
    return PdfReader(io.BytesIO(data))


def text(reader: PdfReader) -> str:
    return "\n".join(page.extract_text() for page in reader.pages)


def images(reader: PdfReader) -> list:
    return [image for page in reader.pages for image in page.images]


def test_the_report_has_its_title_details_and_sections():
    content = text(read(pdf.render(BASE)))
    for expected in (
        "Sanitaires Fictifs Sàrl",
        "Rapport d'intervention",
        "2026-0042",
        "Terminée",
        "Régie Zürich & Fils",
        "Rue de Neuchâtel 3, 1000 Genève",
        "App. 21, étage 2",
        "BT-100",
        "lundi 14.12.2026, le matin",
        "Lou Lavabo, Tom Terrain",
        "Deuxième ligne.",
        "Description",
        "Heures",
        "Matériel",
        "Compte rendu",
        "Photos",
        "Joint changé, essai d’étanchéité concluant.",
        "Photo 1 · ajoutée le 14.12.2026 par Tom Terrain",
    ):
        assert expected in content, expected


def test_hours_are_given_per_day_and_worker_with_totals():
    content = text(read(pdf.render(BASE)))
    for expected in (
        "lundi 14.12.2026",
        "08:00–10:30, 13:00–14:00",
        "3 h 30",
        "1 h 30",
        "Total Lou Lavabo : 1 h 30",
        "Total Tom Terrain : 3 h 30",
        "Total : 5 h",
        "1,5",
        "Tube cuivre ø 15 mm",
    ):
        assert expected in content, expected


@pytest.mark.parametrize("word", SWISS)
def test_accents_and_swiss_characters_are_printed(word):
    assert word in text(read(pdf.render(BASE)))


def test_the_font_is_embedded_and_used_everywhere():
    data = pdf.render(BASE)
    assert b"/FontFile2" in data
    assert b"DejaVuSans" in data
    assert b"/Helvetica" not in data  # aucune police standard, limitée au jeu latin de base


def test_typed_markup_is_printed_never_interpreted():
    data = pdf.render(
        report(
            company=MARKUP,
            requester=MARKUP,
            place=MARKUP,
            description=MARKUP,
            report=MARKUP,
            workers=(MARKUP,),
            material=(pdf.MaterialRow("1", MARKUP[:20], MARKUP),),
            photos=(),
        )
    )
    reader = read(data)
    content = text(reader)
    assert '<b>gras</b> <font color="red" size="40">rouge</font>' in content
    assert '<img src="/etc/hostname"' in content
    assert "&amp; <a href=" in content
    assert images(reader) == []
    assert b"/URI" not in data
    assert b"/Annots" not in data


def test_line_breaks_are_kept_and_control_characters_dropped():
    reader = read(
        pdf.render(
            report(description="Ligne une\nLigne deux\r\nLigne trois\rFin\x00\x1b\x07 💧 réparée")
        )
    )
    lines = text(reader).splitlines()
    assert any(line.strip() == "Ligne une" for line in lines)
    assert any(line.strip() == "Ligne deux" for line in lines)
    assert any(line.strip() == "Ligne trois" for line in lines)
    assert any(line.startswith("Fin") and "réparée" in line for line in lines)


def _clock(minute: int) -> str:
    return f"{minute // 60 % 24:02d}:{minute % 60:02d}"


def test_a_day_with_very_many_time_ranges_runs_over_pages():
    """Revue de sécurité de L6, B1 : une cellule plus haute qu'une page se coupe entre deux
    pages au lieu de faire échouer le rapport (1440 plages d'une minute le même jour)."""
    spans = ", ".join(f"{_clock(m)}–{_clock(m + 1)}" for m in range(1440))
    row = pdf.HoursRow("lundi 14.12.2026", "Tom Terrain", spans, "24 h")
    reader = read(pdf.render(report(hours=(row,), photos=())))
    assert len(reader.pages) > 2
    content = text(reader)
    for expected in ("00:00–00:01", "12:00–12:01", "23:59–00:00", "Total : 5 h"):
        assert expected in content, expected


def test_a_long_report_runs_over_pages_with_the_footer_on_each():
    long = "\n".join(f"Ligne {n} de la description, assez longue pour remplir." for n in range(200))
    reader = read(pdf.render(report(description=long, report=long)))
    total = len(reader.pages)
    assert total >= 3
    for number, page in enumerate(reader.pages, start=1):
        footer = page.extract_text()
        assert f"page {number} sur {total}" in footer
        assert "Intervention 2026-0042" in footer
        assert "Rapport établi le 16.12.2026 à 10:05" in footer


def test_the_logo_and_each_photo_are_embedded_photos_as_jpeg():
    data = pdf.render(report(logo=png(), photos=(photo(1), photo(2), photo(3))))
    assert len(images(read(data))) == 4
    assert b"/DCTDecode" in data
    assert len(images(read(pdf.render(report(logo=None))))) == 1


def test_wide_tall_and_small_photos_fit_the_page():
    photos = (photo(1, (4000, 500)), photo(2, (300, 3000)), photo(3, (40, 30)), photo(4))
    assert len(images(read(pdf.render(report(photos=photos))))) == 4


def test_a_photo_that_could_not_be_read_leaves_a_mention():
    broken = pdf.Photo("Photo 1 · ajoutée le 14.12.2026 par Tom Terrain", None, 0, 0)
    reader = read(pdf.render(report(photos=(broken,))))
    assert "Photo 1 · ajoutée le 14.12.2026 par Tom Terrain" in text(reader)
    assert "Photo illisible" in text(reader)
    assert images(reader) == []


def test_empty_parts_say_so():
    empty = pdf.Report(number="2026-0007", produced_on="16.12.2026 à 10:05")
    content = text(read(pdf.render(empty)))
    for expected in (
        "Pas encore fixé",
        "Aucun",
        "Aucune heure saisie.",
        "Aucun matériel.",
        "Pas de compte rendu.",
        "Aucune photo.",
    ):
        assert expected in content, expected
    assert "Référence du bon" not in content


def test_the_document_properties_name_no_person():
    metadata = read(pdf.render(BASE)).metadata
    assert metadata.title == "Rapport d'intervention 2026-0042"
    assert metadata.creator == "Fildeau"
    assert metadata.author == "Sanitaires Fictifs Sàrl"
    values = " ".join(str(value) for value in metadata.values())
    for private in ("Régie", "Tom", "Lou", "Neuchâtel"):
        assert private not in values


def test_reports_are_written_one_at_a_time(monkeypatch):
    """Les polices de ReportLab servent à tous les fils, et l'écriture d'un PDF lit leur fichier
    avec une position commune : chaque rapport s'écrit sous le verrou du module (D-375). Sans
    lui, deux rapports simultanés mêlaient leurs lectures (IndexError dans makeSubset)."""
    held = []
    save = pdf._NumberedCanvas.save

    def watched(canvas):
        held.append(pdf._BUILD_LOCK.locked())
        save(canvas)

    monkeypatch.setattr(pdf._NumberedCanvas, "save", watched)
    assert "2026-0145" in text(read(pdf.render(report(number="2026-0145"))))
    assert held == [True]
    assert not pdf._BUILD_LOCK.locked()


def test_reports_made_at_the_same_time_stay_apart():
    numbers = [f"2026-{n:04d}" for n in range(1, 7)]
    with ThreadPoolExecutor(max_workers=3) as pool:
        made = list(pool.map(lambda number: pdf.render(report(number=number)), numbers))
    for number, data in zip(numbers, made, strict=True):
        assert f"Intervention {number}" in text(read(data))


# Bon de travail signé (F1, FR-016, FR-026, FR-027 ; revue T7) ---------------------------------


def signature_png(size=(500, 200)) -> bytes:
    buffer = io.BytesIO()
    image = Image.new("L", size, 255)
    for x in range(40, 460):
        image.putpixel((x, 100 + (x % 40) - 20), 40)
    image.save(buffer, format="PNG")
    return buffer.getvalue()


SIGNED = pdf.Visit(
    recorded="14.12.2026 à 11:40",
    outcome="Travaux à poursuivre",
    signer="Camille Exemple",
    signature=signature_png(),
    width=500,
    height=200,
)
ABSENT = pdf.Visit(
    recorded="15.12.2026 à 16:05",
    outcome="Travaux terminés",
    mention="Client absent",
    correction="Corrigé par le bureau après la signature, le 16.12.2026.",
)


def test_the_title_follows_the_number():
    content = " ".join(text(read(pdf.render(report(title="Fuite sous l’évier")))).split())
    assert "Rapport d'intervention 2026-0042 · Fuite sous l’évier" in content


def test_the_visits_are_listed_with_signature_or_mention_and_mark():
    reader = read(pdf.render(report(visits=(SIGNED, ABSENT))))
    content = text(reader)
    assert content.index("Photos") < content.index("Passages et signatures")
    assert "Passage du 14.12.2026 à 11:40 · Travaux à poursuivre" in content
    assert "Signé par Camille Exemple" in content
    assert "Passage du 15.12.2026 à 16:05 · Travaux terminés" in content
    assert "Client absent" in content
    assert "Corrigé par le bureau après la signature, le 16.12.2026." in content
    assert len(images(reader)) == len(images(read(pdf.render(BASE)))) + 1


def test_the_visits_follow_on_the_same_page_when_they_fit():
    """Constat R10-4 : la section des passages partait toujours sur une nouvelle page (la
    signature seule en page 3, alors que la page 2 était à moitié vide)."""
    assert len(read(pdf.render(report(photos=()))).pages) == 1
    reader = read(pdf.render(report(photos=(), visits=(SIGNED, ABSENT))))
    assert len(reader.pages) == 1
    assert "Signé par Camille Exemple" in reader.pages[0].extract_text()


def _signature_page(reader: PdfReader) -> str:
    pages = [" ".join(page.extract_text().split()) for page in reader.pages]
    return next(page for page in pages if "Passages et signatures" in page)


@pytest.mark.parametrize("lines", range(0, 60, 2))
def test_without_photos_the_signature_stays_with_the_end_of_the_report(lines):
    """R10-4 (D-818) : à toute longueur, la signature suit la fin du compte rendu, et rien ne
    manque ni ne se répète."""
    words = "\n".join(f"Ligne n{n:02d}." for n in range(lines)) or "Joint changé."
    reader = read(pdf.render(report(photos=(), report=words, visits=(SIGNED,))))
    page = _signature_page(reader)
    assert "Signé par Camille Exemple" in page
    assert page.index(words.splitlines()[-1]) < page.index("Passages et signatures")
    whole = text(reader)
    assert all(whole.count(f"n{n:02d}.") == 1 for n in range(lines))
    if lines <= 8:
        assert len(reader.pages) == 1


def test_a_small_job_without_photos_fits_on_one_sheet():
    """R10-4 (D-818) : logo, deux ouvriers, trois articles, cinq lignes et la signature."""
    small = report(
        logo=jpeg((900, 360)),
        photos=(),
        material=BASE.material * 3,
        report="\n".join(["Ligne de compte rendu."] * 5),
        visits=(SIGNED,),
    )
    assert len(read(pdf.render(small)).pages) == 1


@pytest.mark.parametrize("many", range(1, 8))
def test_with_photos_the_signature_stays_with_the_last_ones(many):
    photos = tuple(photo(number) for number in range(1, many + 1))
    reader = read(pdf.render(report(photos=photos, visits=(SIGNED, ABSENT))))
    page = _signature_page(reader)
    assert f"Photo {many} ·" in page
    assert "Signé par Camille Exemple" in page
    assert len(images(reader)) == many + 1


def test_a_visit_is_never_cut_between_two_pages():
    visits = tuple(
        dataclasses.replace(SIGNED, recorded=f"14.12.2026 à 11:{n:02d}", signer=f"Personne {n}")
        for n in range(12)
    )
    reader = read(pdf.render(report(visits=visits)))
    pages = [" ".join(page.extract_text().split()) for page in reader.pages]
    assert len(pages) > 1
    for n in range(12):
        page = next(page for page in pages if f"11:{n:02d} ·" in page)
        assert f"Signé par Personne {n}" in page
    title = next(page for page in pages if "Passages et signatures" in page)
    assert "11:00 ·" in title


def test_without_visits_there_is_no_section():
    assert "Passages et signatures" not in text(read(pdf.render(BASE)))


LATE = "Ajouté après la signature"


def test_lines_added_after_the_last_visit_are_marked():
    rows = (
        pdf.HoursRow("lundi 14.12.2026", "Lou Lavabo", "—", "1 h 30"),
        pdf.HoursRow("mardi 15.12.2026", "Lou Lavabo", "08:00–09:00", "1 h", LATE),
    )
    material = (
        pdf.MaterialRow("1", "pce", "Vanne", f"{LATE} par Lou Lavabo, le 15.12.2026 à 17:20"),
        pdf.MaterialRow("2", "m", "Tube"),
    )
    content = text(read(pdf.render(report(hours=rows, material=material, visits=(ABSENT,)))))
    assert content.count(LATE) == 2
    assert f"{LATE} par Lou Lavabo, le 15.12.2026 à 17:20" in content


def test_a_report_changed_after_the_last_visit_is_marked():
    marked = text(read(pdf.render(report(visits=(ABSENT,), report_changed=True))))
    assert "Modifié après le dernier passage." in marked
    assert "Modifié après" not in text(read(pdf.render(report(visits=(ABSENT,)))))


def test_characters_the_font_cannot_draw_print_as_question_marks():
    visit = dataclasses.replace(SIGNED, signer="李雷 Exemple あ")
    content = text(read(pdf.render(report(visits=(visit,)))))
    assert "Signé par ?? Exemple ?" in content
    assert "李" not in content and "あ" not in content
