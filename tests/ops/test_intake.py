"""Relève de la boîte des bons sur le serveur (spec 009, contracts/routes.md) : commandes
fildeau intake-setup, intake-fetch et intake-off, minuteur systemd. Serveur simulé.

Boîte, serveur et mot de passe fictifs : domaines réservés aux tests (RFC 6761).
"""

import stat

import pytest

from tests.ops.fakes import DIGEST_A, fildeau, result_line, run

fcntl = pytest.importorskip("fcntl", reason="commande fildeau : serveur Linux seulement")

ADDRESS = "bons@entreprise.exemple.test"
SERVER = "imap.exemple.test"
# Mot de passe fictif de la boîte simulée (aucun service réel).
PASSWORD = "mot-de-passe-fictif"  # noqa: S105  # nosec B105
ENV = "FILDEAU_INTAKE_IMAP_PASSWORD"


def setup(server, *args, password=PASSWORD):
    server.answers.append(password)
    return run("intake-setup", "--address", ADDRESS, "--server", SERVER, *args, server=server)


def write_settings(root, password=PASSWORD):
    values = dict(zip(fildeau.INTAKE_ENVIRONMENT, (SERVER, "993", ADDRESS, password), strict=True))
    fildeau.write_private(root / "config" / "intake.env", values)


def intake_calls(server):
    return [
        (call, env)
        for call, op, env in zip(server.calls, server.ops, server.envs, strict=True)
        if op == "intake"
    ]


def assert_password_never_in_arguments(server):
    for call in server.calls:
        assert PASSWORD not in " ".join(call)


# --- Mise en place par JP ------------------------------------------------------------------


def test_setup_checks_then_saves_then_fetches(in_service, server_root, capsys):
    assert setup(in_service) == 0
    line = result_line(capsys)
    assert line.startswith("RESULT intake-setup ok first=ok,emails=0,bons=0,lignes=0 durations=")
    assert in_service.prompts == ["Mot de passe de la boîte des bons (rien ne s'affiche) : "]
    (check, check_env), (fetch, fetch_env) = intake_calls(in_service)
    assert check[-1] == "--check" and fetch[-1] == "intake_fetch"
    assert check[check.index("run") :][:4] == ["run", "--rm", "--no-deps", "-T"]
    for name in fildeau.INTAKE_ENVIRONMENT:
        assert check[check.index(name) - 1] == "-e"  # nom seul : valeur par l'environnement
    assert check_env[ENV] == PASSWORD and fetch_env[ENV] == PASSWORD
    assert check_env["FILDEAU_IMAGE"] == fildeau.image_ref(DIGEST_A)
    assert_password_never_in_arguments(in_service)
    saved = server_root / "config" / "intake.env"
    assert stat.S_IMODE(saved.stat().st_mode) == 0o600
    assert fildeau.read_env(saved) == {
        "FILDEAU_INTAKE_IMAP_HOST": SERVER,
        "FILDEAU_INTAKE_IMAP_PORT": "993",
        "FILDEAU_INTAKE_IMAP_USER": ADDRESS,
        ENV: PASSWORD,
    }
    assert PASSWORD not in capsys.readouterr().out and PASSWORD not in " ".join(in_service.logs)


def test_refused_mailbox_saves_nothing(in_service, server_root, capsys):
    in_service.intake_answers = [(4, "RESULT intake check auth\n")]
    assert setup(in_service) == fildeau.INTAKE_FAILED
    assert result_line(capsys) == "RESULT intake-setup failed step=check durations=check=1"
    assert not (server_root / "config" / "intake.env").exists()
    assert any("boîte refusée ou injoignable (check auth)" in log for log in in_service.logs)
    assert len(intake_calls(in_service)) == 1


@pytest.mark.parametrize(
    "args",
    [
        ["--address", ADDRESS, "--server", "https://imap.exemple.test"],
        ["--address", ADDRESS, "--server", "imap..exemple.test"],
        ["--address", ADDRESS, "--server", SERVER, "--port", "0"],
        ["--address", "bons @entreprise.exemple.test", "--server", SERVER],
    ],
    ids=["adresse-web", "points", "port", "espace"],
)
def test_setup_refuses_bad_input_before_asking(in_service, server_root, args):
    assert run("intake-setup", *args, server=in_service) == fildeau.REFUSED
    assert in_service.prompts == []
    assert not intake_calls(in_service)
    assert not (server_root / "config" / "intake.env").exists()


@pytest.mark.parametrize(
    "password",
    # Séparateurs de ligne Unicode : le fichier relu (read_env, splitlines) couperait le mot
    # de passe là ; l'essai passerait, puis chaque relève serait refusée (revue F3).
    ["", "   ", "avec\nsaut", "avec\u2028ligne", "avec\u2029para", "avec\x85nel"],
    ids=["vide", "espaces", "saut", "u2028", "u2029", "nel"],
)
def test_setup_refuses_an_unusable_password(in_service, server_root, password):
    assert setup(in_service, password=password) == fildeau.REFUSED
    assert not intake_calls(in_service)
    assert not (server_root / "config" / "intake.env").exists()


def test_accented_password_is_kept_as_typed(in_service, server_root):
    assert setup(in_service, password="mot-de-passe-été") == 0
    assert fildeau.read_env(server_root / "config" / "intake.env")[ENV] == "mot-de-passe-été"


def test_setup_needs_a_version_in_service(server, capsys):
    assert setup(server) == fildeau.REFUSED
    assert not intake_calls(server)


# --- Relève toutes les 5 minutes -------------------------------------------------------------


def test_fetch_does_nothing_without_configuration(in_service, capsys):
    assert run("intake-fetch", server=in_service) == 0
    assert result_line(capsys) == "RESULT intake-fetch off"
    assert not intake_calls(in_service)


@pytest.mark.parametrize(
    "result",
    # Entre parenthèses : le type de l'erreur d'un e-mail signalé sans être lu (D-553).
    ["ok emails=2 bons=3 lignes=1", "ok (DataError) emails=2 bons=1 lignes=1"],
    ids=["tout-lu", "un-signalé"],
)
def test_fetch_relays_the_result_line_only(in_service, server_root, capsys, result):
    write_settings(server_root)
    in_service.intake_answers = [(0, f"Avertissement quelconque\nRESULT intake {result}\n")]
    assert run("intake-fetch", server=in_service) == 0
    assert result_line(capsys) == f"RESULT intake-fetch {result}"
    ((call, env),) = intake_calls(in_service)
    assert env[ENV] == PASSWORD
    assert_password_never_in_arguments(in_service)


def test_failed_fetch_is_reported_with_its_state(in_service, server_root, capsys):
    write_settings(server_root)
    in_service.intake_answers = [(5, "RESULT intake connection emails=0 bons=0 lignes=0\n")]
    assert run("intake-fetch", server=in_service) == fildeau.INTAKE_FAILED
    assert result_line(capsys).startswith("RESULT intake-fetch failed step=intake-fetch")
    assert any("relève des bons en échec : connection" in log for log in in_service.logs)


def test_another_relève_running_is_not_a_failure(in_service, server_root, capsys):
    write_settings(server_root)
    in_service.intake_answers = [(7, "RESULT intake busy emails=0 bons=0 lignes=0\n")]
    assert run("intake-fetch", server=in_service) == 0
    assert result_line(capsys) == "RESULT intake-fetch busy emails=0 bons=0 lignes=0"


def test_unexpected_output_never_reaches_the_journal(in_service, server_root, capsys):
    write_settings(server_root)
    in_service.intake_answers = [(1, "Traceback: secret dans un message\n")]
    assert run("intake-fetch", server=in_service) == fildeau.INTAKE_FAILED
    assert not any("secret" in log for log in in_service.logs)
    assert any("relève des bons en échec : code=1" in log for log in in_service.logs)


def test_fetch_waits_for_a_running_operation(in_service, server_root, capsys):
    """Sauvegarde ou déploiement en cours : la relève passe son tour, l'opération continue."""
    write_settings(server_root)
    with open(server_root / "state" / "lock", "a", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert run("intake-fetch", server=in_service) == 0
        assert result_line(capsys) == "RESULT intake-fetch skipped"
    assert not intake_calls(in_service)
    assert run("intake-fetch", server=in_service) == 0
    assert result_line(capsys).startswith("RESULT intake-fetch ok")


def test_fetch_never_blocks_an_operation(in_service, server_root):
    """Le verrou n'est que regardé : une sauvegarde qui démarre pendant la relève le prend."""
    write_settings(server_root)
    ops = fildeau.Ops(server_root, in_service)
    assert not ops.operation_running()
    with ops.locked():
        assert ops.operation_running()


def test_incomplete_configuration_is_reported(in_service, server_root, capsys):
    (server_root / "config" / "intake.env").write_text(
        "FILDEAU_INTAKE_IMAP_HOST=imap.exemple.test\n", encoding="utf-8"
    )
    assert run("intake-fetch", server=in_service) == fildeau.INTAKE_FAILED
    assert any("relancer fildeau intake-setup" in log for log in in_service.logs)


# --- Arrêt -----------------------------------------------------------------------------------


def test_off_removes_the_settings_and_marks_the_page(in_service, server_root, capsys):
    write_settings(server_root)
    assert run("intake-off", server=in_service) == 0
    assert result_line(capsys) == "RESULT intake-off ok removed"
    assert not (server_root / "config" / "intake.env").exists()
    ((call, env),) = intake_calls(in_service)
    assert call[-1] == "--disable" and "-e" not in call
    assert run("intake-off", server=in_service) == 0
    assert result_line(capsys) == "RESULT intake-off ok already-off"


# --- Minuteur ----------------------------------------------------------------------------------


def test_timer_runs_every_five_minutes_only_when_configured():
    from tests.ops.test_compose_contract import text

    timer = text("systemd", "fildeau-intake.timer")
    assert "OnCalendar=*:0/5" in timer and "WantedBy=timers.target" in timer
    unit = text("systemd", "fildeau-intake.service")
    assert "ConditionPathExists=/srv/fildeau/config/intake.env" in unit
    assert "ExecStart=/srv/fildeau/bin/fildeau intake-fetch\n" in unit
    assert "Type=oneshot" in unit and "User=deploy" in unit and "TimeoutStartSec=4min" in unit
    bootstrap = text("server", "bootstrap.sh")
    assert "fildeau-intake.timer" in bootstrap
