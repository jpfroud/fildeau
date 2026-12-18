"""Exceptions de Trivy (EXC-02, D-135) : fichier .trivyignore.yaml, contrôle bloquant de l'image
et étape qui signale un correctif publié pour une faille ignorée (scripts/trivy_exceptions.py)."""

import datetime
import importlib.util
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
IGNORE_FILE = ROOT / ".trivyignore.yaml"
SCRIPT = ROOT / "scripts" / "trivy_exceptions.py"
spec = importlib.util.spec_from_file_location("trivy_exceptions", SCRIPT)
trivy_exceptions = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trivy_exceptions)

CVE = "CVE-2026-146838"
CHECK = "Vulnérabilités et secrets de l'image (Trivy)"
WATCH = "Exceptions de Trivy : correctif publié ? (visible, non bloquant)"
ONE_ENTRY = "vulnerabilities:\n  - id: CVE-2026-146838\n    expired_at: 2027-01-17\n"


def finding(fixed=None, package="libc6", severity="HIGH"):
    vulnerability = {
        "VulnerabilityID": CVE,
        "PkgName": package,
        "InstalledVersion": "2.41-12+deb13u6",
        "Severity": severity,
        "Status": "fixed" if fixed else "affected",
    }
    if fixed:
        vulnerability["FixedVersion"] = fixed
    return vulnerability


def report(ignored=(), reported=()):
    """Rapport JSON de Trivy 0.77 lancé avec --ignorefile et --show-suppressed."""
    result = {"Target": "fildeau:ci (debian 13.8)", "Class": "os-pkgs", "Type": "debian"}
    if ignored:
        result["ExperimentalModifiedFindings"] = [
            {
                "Type": "vulnerability",
                "Status": "ignored",
                "Statement": "EXC-02 (D-135).",
                "Source": "/work/.trivyignore.yaml",
                "Finding": vulnerability,
            }
            for vulnerability in ignored
        ]
    if reported:
        result["Vulnerabilities"] = list(reported)
    return {"SchemaVersion": 2, "Results": [result]}


def run(tmp_path, monkeypatch, capsys, document, ignore_text=ONE_ENTRY):
    summary = tmp_path / "resume.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    (tmp_path / "trivy.json").write_text(json.dumps(document), encoding="utf-8")
    (tmp_path / "ignore.yaml").write_text(ignore_text, encoding="utf-8")
    code = trivy_exceptions.main(
        ["trivy_exceptions.py", str(tmp_path / "trivy.json"), str(tmp_path / "ignore.yaml")]
    )
    out = capsys.readouterr().out
    return code, summary.read_text(encoding="utf-8"), out


def warnings(out: str) -> list[str]:
    return [line for line in out.splitlines() if line.startswith("::")]


def test_ignored_flaw_without_fix_needs_nothing(tmp_path, monkeypatch, capsys):
    code, summary, out = run(tmp_path, monkeypatch, capsys, report(ignored=[finding()]))
    assert code == 0
    assert "### Exceptions de Trivy : 1 entrée(s) dans .trivyignore.yaml" in summary
    row = "| CVE-2026-146838 | 2027-01-17 | libc6 | 2.41-12+deb13u6 | ignorée, sans correctif"
    assert row in summary
    assert "Rien à faire" in summary
    assert warnings(out) == []


def test_published_fix_is_a_warning_with_the_procedure(tmp_path, monkeypatch, capsys):
    """Le cas à ne pas manquer : Debian publie le correctif d'une faille ignorée."""
    document = report(ignored=[finding(fixed="2.41-12+deb13u7")])
    code, summary, out = run(tmp_path, monkeypatch, capsys, document)
    assert code == 0  # non bloquant
    assert "| libc6 | 2.41-12+deb13u6 | correctif publié : 2.41-12+deb13u7 |" in summary
    assert "À faire : 1 point(s)" in summary
    (warning,) = warnings(out)
    assert warning.startswith("::warning title=Exception de Trivy::CVE-2026-146838 : correctif ")
    for words in ("libc6 (2.41-12+deb13u7)", "retirer l'entrée", "clore", "runbook.md"):
        assert words in warning


def test_exception_no_longer_applied_is_reported_as_blocking(tmp_path, monkeypatch, capsys):
    """Expirée (ou hors de ses paquets), l'exception ne s'applique plus : la faille bloque."""
    code, summary, out = run(tmp_path, monkeypatch, capsys, report(reported=[finding()]))
    assert code == 0
    assert "| libc6 | 2.41-12+deb13u6 | plus ignorée : bloque |" in summary
    (warning,) = warnings(out)
    assert "plus ignorée pour libc6" in warning and "elle bloque le contrôle" in warning
    assert "Réexamen" in warning


def test_exception_no_longer_applied_below_high_does_not_claim_to_block(
    tmp_path, monkeypatch, capsys
):
    """Le contrôle bloquant ne refuse que HIGH et CRITICAL : une gravité plus basse ne bloque
    pas, et l'avertissement le dit."""
    document = report(reported=[finding(severity="MEDIUM")])
    code, summary, out = run(tmp_path, monkeypatch, capsys, document)
    assert code == 0
    assert "| plus ignorée (MEDIUM) : ne bloque pas |" in summary
    (warning,) = warnings(out)
    assert "gravité MEDIUM, elle ne bloque pas" in warning and "Réexamen" in warning


def test_flaw_gone_from_the_image_asks_to_remove_the_entry(tmp_path, monkeypatch, capsys):
    code, summary, out = run(tmp_path, monkeypatch, capsys, report())
    assert code == 0
    assert "| CVE-2026-146838 | 2027-01-17 | — | — | absente de l'image |" in summary
    (warning,) = warnings(out)
    assert "absente de l'image" in warning and "retirer l'entrée" in warning.lower()


def test_no_exception_left(tmp_path, monkeypatch, capsys):
    code, summary, out = run(tmp_path, monkeypatch, capsys, report(), "vulnerabilities: []\n")
    assert code == 0
    assert "0 entrée(s)" in summary and "Aucune exception en cours." in summary
    assert warnings(out) == []


def test_report_values_cannot_add_workflow_commands_or_table_cells(tmp_path, monkeypatch, capsys):
    """Les valeurs du rapport restent du texte : une seule commande de workflow, une ligne."""
    document = report(ignored=[finding(fixed="1\n::error::injection %", package="lib|c")])
    code, summary, out = run(tmp_path, monkeypatch, capsys, document)
    assert code == 0
    (warning,) = warnings(out)
    assert "1%0A::error::injection %25" in warning
    assert "| lib\\|c |" in summary and "| correctif publié : 1 ::error::injection % |" in summary


def test_unreadable_or_foreign_input_fails_and_usage(tmp_path, capsys):
    ignore = tmp_path / "ignore.yaml"
    ignore.write_text(ONE_ENTRY, encoding="utf-8")
    broken = tmp_path / "trivy.json"
    broken.write_text("{pas du json", encoding="utf-8")
    assert trivy_exceptions.main(["x", str(broken), str(ignore)]) == 1
    broken.write_text(json.dumps({"runs": []}), encoding="utf-8")
    assert trivy_exceptions.main(["x", str(broken), str(ignore)]) == 1
    assert trivy_exceptions.main(["x", str(tmp_path / "absent.json"), str(ignore)]) == 1
    assert trivy_exceptions.main(["x", str(broken)]) == 2
    assert "illisible" in capsys.readouterr().err


def test_script_reads_the_ignore_file_like_trivy():
    """Le script lit .trivyignore.yaml sans PyYAML (python3 du runner) : même résultat."""
    text = IGNORE_FILE.read_text(encoding="utf-8")
    data = yaml.safe_load(text)
    expected = [(entry["id"], entry["expired_at"].isoformat()) for entry in data["vulnerabilities"]]
    assert expected and trivy_exceptions.entries(text) == expected
    other = (
        "# Commentaire\nsecrets:\n  - id: aws-access-key-id\nvulnerabilities:\n"
        "  - id: 'CVE-2099-0001'  # entre guillemets\n    expired_at: \"2027-02-01\"\n"
        "  - id: CVE-2099-0002\nlicenses:\n  - id: GPL-3.0\n"
    )
    assert yaml.safe_load(other)["vulnerabilities"][1] == {"id": "CVE-2099-0002"}
    expected = [("CVE-2099-0001", "2027-02-01"), ("CVE-2099-0002", "")]
    assert trivy_exceptions.entries(other) == expected


def test_each_exception_is_one_flaw_scoped_dated_and_approved():
    """Une faille, ses seuls paquets, une date d'expiration (Trivy ne l'applique plus après),
    une déclaration (raison, mitigation, responsable, approbation) ; EXC-xx dans controls.md."""
    data = yaml.safe_load(IGNORE_FILE.read_text(encoding="utf-8"))
    assert set(data) == {"vulnerabilities"}
    controls = (ROOT / "docs" / "security" / "controls.md").read_text(encoding="utf-8")
    for entry in data["vulnerabilities"]:
        assert set(entry) == {"id", "purls", "expired_at", "statement"}
        assert re.fullmatch(r"CVE-\d{4}-\d{4,}", entry["id"])
        assert entry["purls"] and all(purl.startswith("pkg:") for purl in entry["purls"])
        assert isinstance(entry["expired_at"], datetime.date)
        number = re.match(r"(EXC-\d{2}) ", entry["statement"])
        assert number and f"| {number[1]} " in controls
        for words in ("Raison :", "Mitigation :", "Responsable :", "Approuvée par JP le", "Expire"):
            assert words in entry["statement"]


def test_only_the_image_check_uses_the_exceptions_and_nothing_else_is_ignored():
    """Le contrôle bloquant de l'image (PR, main, nuit) lit les exceptions ; ni
    --ignore-unfixed, ni gravité réduite ; le relevé visible et l'inventaire montrent tout."""
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "--ignore-unfixed" not in text
    ci = yaml.safe_load(text)
    steps = {step.get("name"): step for step in ci["jobs"]["build"]["steps"]}
    check = steps[CHECK]["run"]
    for option in (
        '-v "$PWD/.trivyignore.yaml:/work/.trivyignore.yaml:ro"',
        "--ignorefile /work/.trivyignore.yaml",
        "--scanners vuln,secret",
        "--severity HIGH,CRITICAL",
        "--exit-code 1",
    ):
        assert option in check
    assert "continue-on-error" not in steps[CHECK]
    watch = steps[WATCH]
    assert watch["continue-on-error"] is True
    assert "--show-suppressed" in watch["run"] and "scripts/trivy_exceptions.py" in watch["run"]
    users = [
        step["name"]
        for job in ci["jobs"].values()
        for step in job.get("steps", [])
        if "--ignorefile" in step.get("run", "")
    ]
    assert users == [CHECK, WATCH]
