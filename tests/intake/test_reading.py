"""Lecture du texte des PDF reçus, dans un processus à part et borné (FR-009, D-170, R2, R8).

Un PDF est un fichier non fiable : chiffré, fabriqué, bombe de décompression, lecteur bloqué ou
bavard, rien ne doit bloquer la réception ni faire tomber l'application. Le résultat est alors
« illisible », et le bon est reçu quand même.
"""

import ast
import contextlib
import sys
import textwrap
import time

import pytest
from django.core.exceptions import ValidationError

from apps.intake import pdftext, reading
from apps.interventions import photos

from . import samples


def test_text_of_a_bon_is_read():
    result = reading.read_pdf(samples.bon_pdf())
    assert result.status == reading.FOUND
    assert samples.REFERENCE in result.text
    assert result.pages == 1


def test_scanned_pdf_has_no_text():
    result = reading.read_pdf(samples.text_pdf())
    assert result.status == reading.NO_TEXT
    assert result.text == ""


def test_pages_and_characters_are_capped():
    line = "Ligne de bon fictive " * 4
    result = reading.read_pdf(samples.text_pdf(*[line] * 40, pages=8))
    assert result.status == reading.FOUND
    assert result.pages == 8
    assert result.text.count("Ligne de bon fictive") <= pdftext.MAX_PAGES * 40 * 4
    assert len(result.text) <= pdftext.MAX_CHARS


def test_pdf_without_opening_password_is_read():
    assert reading.read_pdf(samples.locked_pdf("")).status == reading.FOUND


def test_pdf_with_opening_password_is_unreadable():
    """Illisible comme un PDF abîmé, et la page dit pourquoi (R01-20, D-755)."""
    result = reading.read_pdf(samples.locked_pdf("mot-de-passe-fictif"))
    assert result == reading.PdfText(reading.UNREADABLE, protected=True)


@pytest.mark.parametrize(
    "content",
    [b"", b"%PDF-1.4\n", b"%PDF-1.7\n" + b"\x00garbage" * 1000, b"pas un PDF du tout"],
    ids=["vide", "en-tete-seul", "corrompu", "texte"],
)
def test_broken_files_are_unreadable_not_errors(content):
    assert reading.read_pdf(content).status in (reading.UNREADABLE, reading.NO_TEXT)


def test_decompression_bomb_is_bounded():
    bomb = samples.bomb_pdf()
    assert len(bomb) < 200_000
    started = time.monotonic()
    result = reading.read_pdf(bomb)
    assert result.status in (reading.UNREADABLE, reading.NO_TEXT)
    assert time.monotonic() - started < reading.TIMEOUT


def test_input_larger_than_the_cap_is_not_parsed():
    answer = pdftext.read  # garde : la lecture n'est jamais appelée au-delà de la limite
    huge = b"%PDF-1.4\n" + b"0" * (pdftext.MAX_INPUT + 10)
    assert reading.read_pdf(huge) == reading.NOT_READ
    assert pdftext.read is answer


def _script(tmp_path, monkeypatch, body: str):
    script = tmp_path / "lecteur.py"
    script.write_text(textwrap.dedent(body), encoding="utf-8")
    monkeypatch.setattr(reading, "SCRIPT", script)


def test_reader_that_hangs_is_stopped(tmp_path, monkeypatch):
    _script(tmp_path, monkeypatch, "import time\ntime.sleep(60)\n")
    started = time.monotonic()
    assert reading.read_pdf(b"%PDF-1.4", timeout=1.5) == reading.NOT_READ
    assert time.monotonic() - started < 10


def test_reader_flooding_its_output_is_unreadable(tmp_path, monkeypatch):
    _script(tmp_path, monkeypatch, "import sys\nsys.stdout.write('x' * 3_000_000)\n")
    assert reading.read_pdf(b"%PDF-1.4") == reading.NOT_READ


def test_reader_warnings_are_discarded(tmp_path, monkeypatch):
    _script(
        tmp_path,
        monkeypatch,
        """
        import json, sys
        sys.stderr.write("avertissement\\n" * 400_000)
        print(json.dumps({"status": "found", "text": "Bon 42", "pages": 1}))
        """,
    )
    assert reading.read_pdf(b"%PDF-1.4") == reading.PdfText(reading.FOUND, "Bon 42", 1)


@pytest.mark.parametrize(
    "answer",
    [
        "pas du json",
        '{"status": "inconnu", "text": "", "pages": 1}',
        '{"status": "found", "text": 42, "pages": 1}',
        '{"status": "found"}',
    ],
)
def test_unexpected_answers_are_unreadable(tmp_path, monkeypatch, answer):
    _script(tmp_path, monkeypatch, f"print({answer!r})\n")
    assert reading.read_pdf(b"%PDF-1.4") == reading.NOT_READ


def test_reader_failure_is_unreadable(tmp_path, monkeypatch):
    _script(tmp_path, monkeypatch, "raise SystemExit(3)\n")
    assert reading.read_pdf(b"%PDF-1.4") == reading.NOT_READ


def test_reader_gets_no_secret_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("DJANGO_SECRET_KEY", "cle-fictive")
    monkeypatch.setenv("FILDEAU_INTAKE_IMAP_PASSWORD", "mot-de-passe-fictif")
    _script(
        tmp_path,
        monkeypatch,
        """
        import json, os, sys
        print(json.dumps({"status": "found", "text": " ".join(os.environ), "pages": 1}))
        """,
    )
    names = reading.read_pdf(b"%PDF-1.4").text.split()
    assert not [name for name in names if "SECRET" in name or name.startswith("FILDEAU")]


def test_text_of_other_statuses_is_dropped(tmp_path, monkeypatch):
    _script(
        tmp_path,
        monkeypatch,
        'print(\'{"status": "no_text", "text": "reste", "pages": 2}\')\n',
    )
    assert reading.read_pdf(b"%PDF-1.4") == reading.PdfText(reading.NO_TEXT, "", 2)


def test_spent_budget_skips_the_reading(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("lecture lancée sans budget")

    monkeypatch.setattr(reading, "_run", forbidden)
    assert reading.read_pdf(b"%PDF-1.4", deadline=time.monotonic() + 0.2) == reading.NOT_READ


def test_busy_server_receives_the_pdf_without_reading_it(monkeypatch):
    @contextlib.contextmanager
    def busy(name, wait=None):
        raise ValidationError("occupé", code=photos.BUSY)
        yield  # pragma: no cover

    monkeypatch.setattr(reading.photos, "decoding_turn", busy)
    assert reading.read_pdf(samples.bon_pdf()) == reading.NOT_READ


def test_reader_imports_only_the_standard_library_and_pypdf():
    tree = ast.parse(reading.SCRIPT.read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add((node.module or "").split(".")[0])
    assert imported - {"pypdf"} <= sys.stdlib_module_names
