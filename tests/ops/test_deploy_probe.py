"""Sonde et contrôles de la mise en ligne (scripts/deploy_probe.py, D-078, ADR-0005).

Contre un site simulé en HTTP local : version en service, sonde pendant une bascule, coupures,
pages protégées. L'adresse du site n'apparaît jamais dans les sorties : le journal et le
résumé du run sont publics.
"""

import importlib.util
import json
import socket
import threading
import time
from pathlib import Path

import pytest

from tests.ops.fake_site import VERSION_NEW, VERSION_OLD

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "deploy_probe.py"
_spec = importlib.util.spec_from_file_location("deploy_probe", SCRIPT)
probe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe)


@pytest.fixture
def run(site, monkeypatch, capsys):
    """Lance une commande du script ; vérifie qu'aucune sortie ne contient l'adresse."""
    monkeypatch.setenv("FILDEAU_SITE_URL", site.url)
    monkeypatch.setenv("DEPLOY_PROBE_RETRY_DELAY", "0")

    def call(*argv: str) -> tuple[int, str, str]:
        code = probe.main(list(argv))
        out, err = capsys.readouterr()
        assert "127.0.0.1" not in out + err
        return code, out, err

    return call


def wait_for(condition, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "condition jamais remplie"
        time.sleep(0.01)


def record(t: float, version: str = VERSION_OLD, problem: str = "") -> dict:
    return {"t": t, "ms": 20.0, "version": "" if problem else version, "problem": problem}


def write_log(path: Path, records: list[dict], *, ended: bool = True) -> Path:
    lines = [json.dumps(item) for item in records] + ([probe.END] if ended else [])
    path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    return path


# --- Version en service ------------------------------------------------------------------------


def test_version_gives_the_commit_in_service(run):
    assert run("version") == (0, VERSION_OLD + "\n", "")


def test_version_fails_after_three_attempts(run, site):
    site.health_status = 503
    code, out, err = run("version")
    assert (code, out) == (1, "")
    assert "/healthz : aucune réponse valable en 3 essais (HTTP 503)." in err
    assert site.requests == ["/healthz"] * 3


def test_a_healthy_answer_needs_a_commit(run, site):
    """Une page de maintenance servie en 200, ou une version sans commit, ne compte pas."""
    site.version = "unknown"
    assert run("version")[0] == 1


def test_unreachable_site_is_named_by_kind_only(monkeypatch, capsys):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    monkeypatch.setenv("FILDEAU_SITE_URL", f"http://127.0.0.1:{port}")
    monkeypatch.setenv("DEPLOY_PROBE_RETRY_DELAY", "0")
    assert probe.main(["version"]) == 1
    out, err = capsys.readouterr()
    assert "(connexion refusée)" in err
    assert "127.0.0.1" not in out + err and str(port) not in out + err


@pytest.mark.parametrize(
    "value",
    ["", "https://", "ftp://exemple.test", "https://exemple.test/chemin", "https://a b.test"],
)
def test_missing_or_invalid_address_stops_without_echoing_it(monkeypatch, capsys, value):
    monkeypatch.setenv("FILDEAU_SITE_URL", value)
    for command in (["version"], ["check"], ["probe", "--out", "x", "--stop", "y"]):
        assert probe.main(command) == 2
        out, err = capsys.readouterr()
        assert "secrets DEPLOY_DOMAIN ou DEPLOY_HOST" in err
        assert out == "" and "exemple" not in err and "a b" not in err


# --- Sonde pendant l'opération -----------------------------------------------------------------


def test_probe_follows_the_switch_and_the_report_finds_no_cut(run, site, tmp_path):
    log, stop = tmp_path / "probe.jsonl", tmp_path / "probe.stop"
    command = ["probe", "--out", str(log), "--stop", str(stop), "--interval", "0.01"]
    thread = threading.Thread(target=probe.main, args=(command,))
    thread.start()
    try:
        wait_for(lambda: log.exists() and log.read_text(encoding="utf-8").count("\n") >= 5)
        site.version = VERSION_NEW
        wait_for(lambda: VERSION_NEW in log.read_text(encoding="utf-8"))
    finally:
        stop.touch()
        thread.join(10)
    assert not thread.is_alive()
    code, out, _ = run("report", str(log))
    assert code == 0
    assert "**Toutes en 200 : aucune coupure.**" in out
    assert f"- Version vue : `{VERSION_OLD[:7]}` au début, puis `{VERSION_NEW[:7]}` à " in out
    assert "requêtes `/healthz` en " in out and "Temps de réponse : médiane " in out
    assert set(site.requests) == {"/healthz"}


def test_report_shows_a_cut_and_fails(run, tmp_path):
    log = write_log(
        tmp_path / "probe.jsonl",
        [
            record(0.0),
            record(0.2, problem="HTTP 502"),
            record(0.4, problem="délai dépassé"),
            record(0.6, problem="HTTP 502"),
            record(0.8, VERSION_NEW),
        ],
    )
    code, out, _ = run("report", str(log))
    assert code == 1
    assert (
        "- **Coupure** : 3 sans réponse valable, de 0,2 s à 0,6 s : HTTP 502 (2), "
        "délai dépassé (1)."
    ) in out
    assert f"`{VERSION_OLD[:7]}` au début, puis `{VERSION_NEW[:7]}` à 0,8 s" in out


def test_maintenance_cut_is_expected(run, tmp_path):
    """deploy-maintenance (bouton seulement) coupe le service : dit, sans échec."""
    log = write_log(tmp_path / "probe.jsonl", [record(0.0), record(0.2, problem="HTTP 503")])
    code, out, _ = run("report", str(log), "--maintenance")
    assert code == 0
    assert "Coupure attendue (page de maintenance) : 1 sans réponse valable" in out


def test_report_without_any_measure_fails(run, tmp_path):
    for log in (tmp_path / "absente.jsonl", write_log(tmp_path / "vide.jsonl", [])):
        code, out, _ = run("report", str(log), "--wait", "0")
        assert code == 1
        assert "**Aucune mesure exploitable**" in out


def test_report_ignores_a_line_being_written(run, tmp_path):
    log = write_log(tmp_path / "probe.jsonl", [record(0.0)], ended=False)
    with log.open("a", encoding="utf-8") as stream:
        stream.write('{"t": 0.2, "ms"')  # ligne en cours d'écriture : ignorée
    code, out, _ = run("report", str(log), "--wait", "0")
    assert code == 0
    assert "- 1 requêtes `/healthz`" in out


# --- Contrôles après l'opération ---------------------------------------------------------------


def test_check_conforms_with_one_request_per_address(run, site):
    code, out, _ = run("check", "--expect", VERSION_OLD)
    assert code == 0
    assert f"| `/healthz` | 200, version `{VERSION_OLD}` | 200, version `{VERSION_OLD}` ✓ |" in out
    for path in probe.PROTECTED:
        assert f"| `{path}` | 302 vers la connexion | 302 vers `/connexion/?next={path}` ✓ |" in out
    assert "| `/connexion/` | 200 | 200 ✓ |" in out
    assert out.rstrip().endswith("**Tout est conforme.**")
    # Aucune redirection suivie, aucune session : une requête par adresse.
    assert site.requests == ["/healthz", *probe.PROTECTED, "/connexion/"]


def test_check_without_expected_commit_reads_the_version(run):
    code, out, _ = run("check")
    assert code == 0
    assert f"| `/healthz` | 200 et une version | 200, version `{VERSION_OLD}` ✓ |" in out


def test_check_reports_each_gap(run, site):
    site.pages["/suivi/"] = (200, "")
    site.pages["/planning/"] = (302, "/ailleurs/")
    site.pages["/a-facturer/"] = (500, "")
    site.pages["/connexion/"] = (404, "")
    code, out, _ = run("check", "--expect", VERSION_NEW)
    assert code == 1
    assert f"| 200, version `{VERSION_OLD}` ✗ |" in out
    assert "| `/suivi/` | 302 vers la connexion | **200 sans connexion** ✗ |" in out
    assert "| `/planning/` | 302 vers la connexion | 302 vers une autre adresse ✗ |" in out
    assert "| `/a-facturer/` | 302 vers la connexion | HTTP 500 ✗ |" in out
    assert "| `/connexion/` | 200 | HTTP 404 ✗ |" in out
    assert "**5 écart(s).**" in out


def test_absolute_redirect_is_shown_without_the_address(run, site):
    site.absolute_location = True
    code, out, _ = run("check")
    assert code == 0
    assert "302 vers `/connexion/?next=/planning/` ✓" in out


def test_expected_commit_must_be_a_full_commit(run):
    code, out, err = run("check", "--expect", "main")
    assert (code, out) == (2, "")
    assert "40 caractères hexadécimaux" in err
