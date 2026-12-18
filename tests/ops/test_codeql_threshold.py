"""Seuil de CodeQL (SEC-02, D-123) : aucune alerte dans les fichiers SARIF de l'analyse."""

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "codeql_threshold.py"
spec = importlib.util.spec_from_file_location("codeql_threshold", SCRIPT)
threshold = importlib.util.module_from_spec(spec)
spec.loader.exec_module(threshold)


def result(rule="py/sql-injection", path="apps/core/views.py", line=12, level="error"):
    location = {"physicalLocation": {"artifactLocation": {"uri": path}, "region": {}}}
    if line:
        location["physicalLocation"]["region"]["startLine"] = line
    return {"ruleId": rule, "level": level, "locations": [location]}


def write_sarif(folder: Path, name: str, *results) -> None:
    folder.mkdir(exist_ok=True)
    document = {"version": "2.1.0", "runs": [{"tool": {}, "results": list(results)}]}
    (folder / f"{name}.sarif").write_text(json.dumps(document), encoding="utf-8")


def test_no_alert_passes_and_says_so(tmp_path, monkeypatch, capsys):
    summary = tmp_path / "resume.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    write_sarif(tmp_path / "sarif", "python")
    assert threshold.main(["codeql_threshold.py", str(tmp_path / "sarif")]) == 0
    expected = "### CodeQL : 0 alerte(s), seuil : aucune (1 fichier(s) SARIF)\n"
    assert summary.read_text(encoding="utf-8") == expected
    assert capsys.readouterr().out == expected


def test_any_alert_fails_with_its_table(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    write_sarif(tmp_path / "sarif", "python", result())
    write_sarif(
        tmp_path / "sarif",
        "actions",
        result("actions/missing-workflow-permissions", ".github/workflows/x.yml", None, "note"),
    )
    assert threshold.main(["codeql_threshold.py", str(tmp_path / "sarif")]) == 1
    out = capsys.readouterr().out
    assert "### CodeQL : 2 alerte(s), seuil : aucune (2 fichier(s) SARIF)" in out
    assert "| py/sql-injection | error | apps/core/views.py:12 |" in out
    assert "| actions/missing-workflow-permissions | note | .github/workflows/x.yml |" in out


def test_missing_or_unreadable_sarif_fails(tmp_path, capsys):
    folder = tmp_path / "sarif"
    folder.mkdir()
    assert threshold.main(["codeql_threshold.py", str(folder)]) == 1
    (folder / "python.sarif").write_text("{pas du json", encoding="utf-8")
    assert threshold.main(["codeql_threshold.py", str(folder)]) == 1
    assert "illisible" in capsys.readouterr().err
    assert threshold.main(["codeql_threshold.py"]) == 2


@pytest.mark.parametrize(
    "document",
    [[], {"runs": "?"}, {"runs": [None, {"results": "?"}, {"results": [None]}]}],
)
def test_odd_documents_have_no_alert(document):
    assert threshold.alerts(document) == []


def test_result_without_location_is_still_counted():
    assert threshold.alerts({"runs": [{"results": [{"ruleId": "py/x"}]}]}) == [
        ("py/x", "warning", "?")
    ]
