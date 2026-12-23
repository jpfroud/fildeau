"""Exceptions de pip-audit (EXC-03, D-358) : fichier .pip-audit-ignore.yaml, options du contrôle
bloquant, étape qui signale un correctif publié (scripts/pip_audit_exceptions.py), et mitigation
en place tant que l'exception court."""

import datetime
import importlib.util
import json
import re
import tomllib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
IGNORE_FILE = ROOT / ".pip-audit-ignore.yaml"
SCRIPT = ROOT / "scripts" / "pip_audit_exceptions.py"
spec = importlib.util.spec_from_file_location("pip_audit_exceptions", SCRIPT)
pip_audit_exceptions = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pip_audit_exceptions)

GHSA = "GHSA-rr9w-vmjp-9cg9"
CVE = "CVE-2026-137940"
CHECK = "Dépendances vulnérables (pip-audit, toutes les dépendances verrouillées)"
WATCH = "Exceptions de pip-audit : correctif publié ? (visible, non bloquant)"
ONE_ENTRY = f"vulnerabilities:\n  - id: {GHSA}\n    expired_at: 2027-01-12\n"
EVE = datetime.date(2027, 1, 11)
EXPIRY = datetime.date(2027, 1, 12)


def report(fixes=(), vulnerable=True, skipped=()):
    """Relevé JSON de pip-audit 2.10 (-f json) d'un passage sans exception."""
    dependencies = [{"name": "django", "version": "5.2.9", "vulns": []}]
    if vulnerable:
        vulnerability = {"id": CVE, "fix_versions": list(fixes), "aliases": [GHSA]}
        dependencies.append({"name": "pillow", "version": "13.0.0", "vulns": [vulnerability]})
    dependencies += [{"name": name, "skip_reason": "introuvable"} for name in skipped]
    return {"dependencies": dependencies, "fixes": []}


def options(tmp_path, monkeypatch, capsys, text=ONE_ENTRY, day=EVE):
    monkeypatch.setattr(pip_audit_exceptions, "today", lambda: day)
    path = tmp_path / "ignore.yaml"
    path.write_text(text, encoding="utf-8")
    code = pip_audit_exceptions.main(["pip_audit_exceptions.py", "options", str(path)])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def watch(tmp_path, monkeypatch, capsys, document, text=ONE_ENTRY, day=EVE):
    monkeypatch.setattr(pip_audit_exceptions, "today", lambda: day)
    summary = tmp_path / "resume.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    (tmp_path / "audit.json").write_text(json.dumps(document), encoding="utf-8")
    (tmp_path / "ignore.yaml").write_text(text, encoding="utf-8")
    arguments = [str(tmp_path / "audit.json"), str(tmp_path / "ignore.yaml")]
    code = pip_audit_exceptions.main(["pip_audit_exceptions.py", "watch", *arguments])
    out = capsys.readouterr().out
    return code, summary.read_text(encoding="utf-8"), out


def warnings(out: str) -> list[str]:
    return [line for line in out.splitlines() if line.startswith("::")]


def test_only_the_exceptions_in_force_become_options(tmp_path, monkeypatch, capsys):
    text = ONE_ENTRY + "  - id: PYSEC-2026-1\n    expired_at: 2026-12-01\n"
    code, out, err = options(tmp_path, monkeypatch, capsys, text)
    assert code == 0
    assert out.split() == [f"--ignore-vuln={GHSA}"]
    assert f"{GHSA} ignorée jusqu'au 11.01.2027 inclus" in err
    assert "PYSEC-2026-1 expirée le 01.12.2026" in err


def test_an_exception_stops_on_its_expiry_day(tmp_path, monkeypatch, capsys):
    """Dès le jour d'expiration (00:00 UTC), la faille n'est plus ignorée : elle bloque."""
    assert options(tmp_path, monkeypatch, capsys)[1].split() == [f"--ignore-vuln={GHSA}"]
    code, out, err = options(tmp_path, monkeypatch, capsys, day=EXPIRY)
    assert code == 0 and out.split() == []
    assert "plus ignorée, elle bloque" in err


@pytest.mark.parametrize(
    "text",
    [
        f"vulnerabilities:\n  - id: {GHSA}\n",
        f"vulnerabilities:\n  - id: {GHSA}\n    expired_at: 12.01.2027\n",
        f"vulnerabilities:\n  - id: {GHSA}\n    expired_at: 2027-02-30\n",
        f"vulnerabilities:\n  - id: {GHSA}\n    expired_at: 2027-01-12 2099-01-01\n",
        f"vulnerabilities:\n  - id: {GHSA} --index-url=https://exemple.invalid\n"
        "    expired_at: 2027-01-12\n",
        "vulnerabilities:\n  - id: --index-url=https://exemple.invalid\n"
        "    expired_at: 2027-01-12\n",
        f"vulnerabilities:\n  - {{id: {GHSA}, expired_at: 2027-01-12}}\n",
        "vulnerabilities:\n  expired_at: 2027-01-12\n",
        ONE_ENTRY + "    expired_at: 2099-01-01\n",
    ],
    ids=[
        "sans date",
        "date suisse",
        "date impossible",
        "deux dates",
        "option en plus",
        "option à la place",
        "forme en ligne",
        "date seule",
        "date en double",
    ],
)
def test_a_malformed_file_ignores_nothing_and_fails(tmp_path, monkeypatch, capsys, text):
    code, out, err = options(tmp_path, monkeypatch, capsys, text)
    assert code == 1 and out == ""
    assert "Fichier d'exceptions de pip-audit refusé" in err


def test_a_missing_or_unreadable_file_fails(tmp_path, capsys):
    assert pip_audit_exceptions.main(["x", "options", str(tmp_path / "absent.yaml")]) == 1
    latin = tmp_path / "latin.yaml"
    latin.write_bytes("vulnerabilities:\n  # mitigée\n".encode("latin-1"))
    assert pip_audit_exceptions.main(["x", "options", str(latin)]) == 1
    assert capsys.readouterr().out == ""


def test_no_exception_left_gives_no_option(tmp_path, monkeypatch, capsys):
    code, out, err = options(tmp_path, monkeypatch, capsys, "vulnerabilities: []\n")
    assert code == 0 and out.strip() == "" and err == ""


def test_ignored_flaw_without_fix_needs_nothing(tmp_path, monkeypatch, capsys):
    code, summary, out = watch(tmp_path, monkeypatch, capsys, report())
    assert code == 0
    assert f"| {GHSA} | 12.01.2027 | pillow | 13.0.0 | ignorée, sans correctif |" in summary
    assert "Rien à faire" in summary
    assert warnings(out) == []


@pytest.mark.parametrize("identifier", [GHSA, CVE])
def test_the_flaw_is_found_by_its_id_or_an_alias(tmp_path, monkeypatch, capsys, identifier):
    """pip-audit compare l'identifiant ignoré avec celui de la faille et avec ses alias."""
    text = f"vulnerabilities:\n  - id: {identifier}\n    expired_at: 2027-01-12\n"
    code, summary, out = watch(tmp_path, monkeypatch, capsys, report(), text)
    assert code == 0 and "ignorée, sans correctif" in summary and warnings(out) == []


def test_a_published_fix_is_a_warning_with_the_procedure(tmp_path, monkeypatch, capsys):
    code, summary, out = watch(tmp_path, monkeypatch, capsys, report(fixes=["13.1.0"]))
    assert code == 0
    assert "| pillow | 13.0.0 | correctif publié : 13.1.0 |" in summary
    (warning,) = warnings(out)
    assert warning.startswith("::warning title=Exception de pip-audit::")
    assert "correctif publié pour pillow (13.1.0)" in warning
    assert "« Exceptions de pip-audit »" in warning


def test_an_expired_exception_is_reported_as_blocking(tmp_path, monkeypatch, capsys):
    code, summary, out = watch(tmp_path, monkeypatch, capsys, report(), day=EXPIRY)
    assert code == 0
    assert "| plus ignorée depuis le 12.01.2027 : bloque |" in summary
    (warning,) = warnings(out)
    assert "bloque de nouveau la CI" in warning


def test_a_flaw_gone_from_the_report_asks_to_remove_the_entry(tmp_path, monkeypatch, capsys):
    document = report(vulnerable=False, skipped=["paquet-local"])
    code, summary, out = watch(tmp_path, monkeypatch, capsys, document)
    assert code == 0
    assert f"| {GHSA} | 12.01.2027 | — | — | absente du relevé |" in summary
    assert "Paquets non vérifiés par pip-audit : paquet-local." in summary
    (warning,) = warnings(out)
    assert "Retirer l'entrée de .pip-audit-ignore.yaml" in warning


def test_no_exception_left_needs_nothing(tmp_path, monkeypatch, capsys):
    code, summary, out = watch(tmp_path, monkeypatch, capsys, report(), "vulnerabilities: []\n")
    assert code == 0
    assert "0 entrée(s)" in summary and "Aucune exception en cours." in summary
    assert warnings(out) == []


def test_report_values_cannot_add_workflow_commands_or_table_cells(tmp_path, monkeypatch, capsys):
    """Les valeurs du relevé restent du texte : une seule commande de workflow, une ligne."""
    document = report(fixes=["1\n::error::injection %"])
    document["dependencies"][1]["name"] = "pil|low"
    code, summary, out = watch(tmp_path, monkeypatch, capsys, document)
    assert code == 0
    (warning,) = warnings(out)
    assert "1%0A::error::injection %25" in warning
    assert "| pil\\|low |" in summary and "| correctif publié : 1 ::error::injection % |" in summary


def test_unreadable_or_foreign_input_fails_and_usage(tmp_path, capsys):
    ignore = tmp_path / "ignore.yaml"
    ignore.write_text(ONE_ENTRY, encoding="utf-8")
    broken = tmp_path / "audit.json"
    broken.write_text("{pas du json", encoding="utf-8")
    assert pip_audit_exceptions.main(["x", "watch", str(broken), str(ignore)]) == 1
    broken.write_text(json.dumps({"SchemaVersion": 2, "Results": []}), encoding="utf-8")
    assert pip_audit_exceptions.main(["x", "watch", str(broken), str(ignore)]) == 1
    absent = str(tmp_path / "absent.json")
    assert pip_audit_exceptions.main(["x", "watch", absent, str(ignore)]) == 1
    assert pip_audit_exceptions.main(["x", "watch", str(broken)]) == 2
    assert pip_audit_exceptions.main(["x", "ignorer", str(ignore)]) == 2
    assert "illisible" in capsys.readouterr().err


def test_the_script_reads_the_file_like_yaml():
    """Le script lit .pip-audit-ignore.yaml sans PyYAML (python3 du runner) : même résultat."""
    text = IGNORE_FILE.read_text(encoding="utf-8")
    data = yaml.safe_load(text)
    expected = [(entry["id"], entry["expired_at"]) for entry in data["vulnerabilities"]]
    assert pip_audit_exceptions.entries(text) == expected
    quoted = "vulnerabilities:\n  - id: 'PYSEC-2026-7'  # entre guillemets\n"
    quoted += '    expired_at: "2027-02-01"\n'
    assert pip_audit_exceptions.entries(quoted) == [("PYSEC-2026-7", datetime.date(2027, 2, 1))]


def test_each_exception_is_one_flaw_dated_and_in_the_register():
    """Une faille, une date d'expiration, une déclaration (raison, mitigation, responsable)
    rattachée au registre des exceptions (EXC-xx dans controls.md) et à sa décision."""
    data = yaml.safe_load(IGNORE_FILE.read_text(encoding="utf-8"))
    assert set(data) == {"vulnerabilities"}
    controls = (ROOT / "docs" / "security" / "controls.md").read_text(encoding="utf-8")
    decisions = (ROOT / "docs" / "project" / "decisions.md").read_text(encoding="utf-8")
    for entry in data["vulnerabilities"]:
        assert set(entry) == {"id", "expired_at", "statement"}
        assert pip_audit_exceptions.IDENTIFIER.fullmatch(entry["id"])
        assert isinstance(entry["expired_at"], datetime.date)
        number = re.match(r"(EXC-\d{2}) \((D-\d{3})\)\. ", entry["statement"])
        assert number and f"| {number[1]} " in controls and f"| {number[2]} |" in decisions
        for words in ("Raison :", "Mitigation :", "Responsable :", "Expire le"):
            assert words in entry["statement"]


def test_each_exception_is_approved_by_jp():
    """Aucune faille ignorée sans l'accord écrit de JP (AGENTS.md ; controls.md, « Exceptions »).
    Échoue tant que la déclaration ne dit pas « Approuvée par JP le JJ.MM.AAAA »."""
    data = yaml.safe_load(IGNORE_FILE.read_text(encoding="utf-8"))
    controls = (ROOT / "docs" / "security" / "controls.md").read_text(encoding="utf-8")
    for entry in data["vulnerabilities"]:
        statement = entry["statement"]
        number = re.match(r"(EXC-\d{2}) ", statement)[1]
        row = next(line for line in controls.splitlines() if line.startswith(f"| {number} "))
        assert re.search(r"Approuvée par JP le \d{2}\.\d{2}\.\d{4}\.", statement), (
            f"{number} ({entry['id']}) : accord de JP absent. À compléter dans "
            ".pip-audit-ignore.yaml, docs/security/controls.md et docs/project/decisions.md."
        )
        assert "en attente" not in (statement + row).lower()


def test_the_imagemath_mitigation_stays_while_exc03_runs():
    """EXC-03 : tant que l'entrée existe, l'image n'a pas le module compilé d'ImageMath
    (Dockerfile), le test de fumée le vérifie et ruff refuse l'import de PIL.ImageMath."""
    data = yaml.safe_load(IGNORE_FILE.read_text(encoding="utf-8"))
    if GHSA not in {entry["id"] for entry in data["vulnerabilities"]}:
        pytest.skip("EXC-03 close : mitigation retirée avec l'entrée (runbook)")
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    build = dockerfile.split(" AS build\n", 1)[1].split("\nFROM ", 1)[0]
    assert "site-packages/PIL/_imagingmath.*.so" in build and 'rm -- "$1"' in build
    smoke = (ROOT / "scripts" / "smoke_image.py").read_text(encoding="utf-8")
    assert 'find_spec("PIL._imagingmath")' in smoke and "EXC03_SCRIPT," in smoke
    settings = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    lint = settings["tool"]["ruff"]["lint"]
    assert "TID251" in lint["select"]
    assert "PIL.ImageMath" in lint["flake8-tidy-imports"]["banned-api"]


def test_only_the_pip_audit_check_uses_the_exceptions_and_nothing_else_is_ignored():
    """Le contrôle bloquant (PR, main, nuit) reçoit les seules options du script, garde --strict
    et n'est jamais « continue-on-error » ; l'étape qui signale un correctif ne bloque pas."""
    ci = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    every = [step for job in ci["jobs"].values() for step in job.get("steps", [])]
    assert not any("--ignore-vuln" in step.get("run", "") for step in every)
    steps = {step.get("name"): step for step in ci["jobs"]["security"]["steps"]}
    check = steps[CHECK]["run"]
    for part in (
        'options="$(python3 scripts/pip_audit_exceptions.py options .pip-audit-ignore.yaml)"',
        'read -ra exceptions <<< "$options"',
        "uv run pip-audit --strict --disable-pip --require-hashes",
        '"${exceptions[@]}"',
    ):
        assert part in check
    assert "continue-on-error" not in steps[CHECK]
    watch_step = steps[WATCH]
    assert watch_step["continue-on-error"] is True
    assert "--format json" in watch_step["run"]
    assert "scripts/pip_audit_exceptions.py watch" in watch_step["run"]
    users = [
        step["name"]
        for job in ci["jobs"].values()
        for step in job.get("steps", [])
        if ".pip-audit-ignore.yaml" in step.get("run", "")
    ]
    assert users == [CHECK, WATCH]
