"""Feuille de style servie sans ses commentaires (D-741) : plus légère, mêmes règles."""

import gzip
import re
from pathlib import Path

from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import StaticFilesStorage

from apps.core.static_storage import OURS, LightManifestStorage, without_comments

ANY_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)


def _words(css: str) -> list[str]:
    """Tout ce que lit le navigateur, sans les blancs."""
    return ANY_COMMENT.sub(" ", css).split()


def test_comments_go_and_strings_stay():
    css = """/* Titre
   sur deux lignes. */
.a { color: red; /* discret */ background: url("data:image/svg+xml,/* gardé */"); }

/* seul */

.b::before { content: '/* gardé aussi */'; }
.c/* collé */.d { margin: 0; }
"""
    light = without_comments(css)
    assert "Titre" not in light and "discret" not in light and "seul" not in light
    assert "/* gardé */" in light and "/* gardé aussi */" in light
    assert ".c .d { margin: 0; }" in light  # un commentaire vaut un blanc
    assert "\n\n" not in light


def test_an_apostrophe_in_a_comment_does_not_hide_the_next_rule():
    css = "/* l'écran */\n.a { color: red; }\n/* d'abord */\n.b { color: blue; }\n"
    light = without_comments(css)
    assert "écran" not in light and "abord" not in light
    assert ".a { color: red; }" in light and ".b { color: blue; }" in light


def test_our_sheets_keep_every_rule_and_lose_a_third_of_their_weight():
    for name in OURS:
        css = Path(finders.find(name)).read_text(encoding="utf-8")
        light = without_comments(css)
        assert _words(light) == _words(css), name
        assert "/*" not in light, name
    css = Path(finders.find("core/site.css")).read_text(encoding="utf-8")
    before, after = (len(gzip.compress(text.encode())) for text in (css, without_comments(css)))
    assert after < before * 0.67


def test_collectstatic_serves_the_light_sheet_under_its_fingerprint(tmp_path):
    source = tmp_path / "source"
    (source / "core").mkdir(parents=True)
    (source / "autre").mkdir()
    (source / "core" / "site.css").write_text("/* note */\n.a { color: red; }\n", encoding="utf-8")
    (source / "autre" / "autre.css").write_text(
        "/* licence */\n.b { color: blue; }\n", encoding="utf-8"
    )
    origin = StaticFilesStorage(location=source, base_url="/static/")
    served = LightManifestStorage(location=tmp_path / "servi", base_url="/static/")
    paths = {name: (origin, name) for name in ("core/site.css", "autre/autre.css")}
    for name in paths:
        with origin.open(name) as content:
            served.save(name, content)
    done = {name: hashed for name, hashed, processed in served.post_process(paths) if processed}

    site = (tmp_path / "servi" / served.stored_name("core/site.css")).read_text(encoding="utf-8")
    assert "note" not in site and ".a { color: red; }" in site
    other = tmp_path / "servi" / served.stored_name("autre/autre.css")
    assert "/* licence */" in other.read_text(encoding="utf-8")
    # Le fichier du dépôt, sans empreinte, garde ses explications.
    plain = (tmp_path / "servi" / "core" / "site.css").read_text(encoding="utf-8")
    assert "/* note */" in plain
    assert done
