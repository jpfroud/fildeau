"""Appels réels de la commande fildeau (classe System) : sous-processus sans shell."""

import sys

from tests.ops.fakes import fildeau


def test_run_returns_the_output_and_the_code():
    script = "import sys; print('ok'); sys.exit(3)"
    result = fildeau.System().run([sys.executable, "-c", script])
    assert (result.returncode, result.stdout.strip()) == (3, "ok")


def test_run_streams_files_without_loading_them(tmp_path):
    source = tmp_path / "entree"
    source.write_bytes(b"dump fictif")
    target = tmp_path / "sortie"
    script = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"
    result = fildeau.System().run(
        [sys.executable, "-c", script], stdin_path=source, stdout_path=target
    )
    assert (result.returncode, result.stdout) == (0, "")
    assert target.read_bytes() == b"dump fictif"


def test_missing_program_is_reported():
    assert fildeau.System().run(["fildeau-commande-absente"]).returncode == 127


def test_log_is_timestamped_on_stderr(capsys, monkeypatch):
    monkeypatch.setenv("INVOCATION_ID", "test")  # comme sous systemd : pas de syslog
    fildeau.System().log("étape : backup")
    assert capsys.readouterr().err.rstrip().endswith("étape : backup")
