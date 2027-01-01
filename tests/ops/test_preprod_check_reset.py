"""check et reset de la préproduction (spec 013, contracts/ops-preprod.md, revue R6, T015).

check : parcours essentiels de chaque rôle dans un conteneur jetable de la version en service,
par le Caddy de la préproduction ; seule fildeau écrit la ligne RESULT, après une lecture
stricte de la sortie, sans liste des étapes. reset : base remise à neuf avec des données
fictives, à la main seulement, préproduction seulement.
"""

from pathlib import Path

import pytest

from tests.ops.fakes import (
    DEMO_SECRETS,
    DIGEST_A,
    NEXT,
    PREPROD_SECRETS,
    fildeau,
    result_line,
    run,
    state,
)

ROOT = Path(__file__).resolve().parents[2]
SECRET_OPTIONS = [
    "-e", "FILDEAU_DEMO_PASSWORD",
    "-e", "FILDEAU_DEMO_TOTP_DIRECTION",
    "-e", "FILDEAU_DEMO_TOTP_BUREAU",
]  # fmt: skip
PAGE = "contenu-de-page-fictif"


def preprod_run(*argv: str, server) -> int:
    return run("--preprod", *argv, server=server)


def leaked(server, capsys, *words: str) -> list[str]:
    """Mots retrouvés dans ce que fildeau a imprimé ou journalisé."""
    captured = capsys.readouterr()
    texts = [captured.out, captured.err, *server.logs]
    return [word for word in words if any(word in text for text in texts)]


# --- check ----------------------------------------------------------------------------------


@pytest.mark.parametrize("command", ["check", "reset"])
def test_refused_in_production(in_service, server_root, command, capsys):
    assert run(command, server=in_service) == fildeau.REFUSED
    assert result_line(capsys) == f"RESULT {command} failed step={command} durations="
    assert in_service.ops == []
    assert state(server_root, "current") == DIGEST_A


def test_check_runs_the_journeys_in_the_running_version(preprod_in_service, capsys):
    assert preprod_run("check", server=preprod_in_service) == 0
    assert result_line(capsys) == "RESULT check ok steps=3 durations=check=1"
    ops = preprod_in_service.ops
    assert "fictitious" not in ops and "journeys" in ops
    call = preprod_in_service.call_for("journeys")
    assert call[:4] == ["docker", "compose", "--project-name", "fildeau-preprod"]
    assert call[8:] == [
        "run", "--rm", "--no-deps", "-T", *SECRET_OPTIONS, "app",
        "python", "manage.py", "essential_journeys",
        "--base-url", "http://caddy", "--host", "localhost",
    ]  # fmt: skip
    index = ops.index("journeys")
    assert preprod_in_service.images[index] == fildeau.image_ref(DIGEST_A)
    env = preprod_in_service.envs[index]
    assert {key: env[key] for key in DEMO_SECRETS} == DEMO_SECRETS
    for value in DEMO_SECRETS.values():
        assert not any(value in argument for call in preprod_in_service.calls for argument in call)
    # Rien n'est changé : ni sauvegarde, ni application touchée.
    assert not {"dump", "up-app", "stop-both", "migrate"} & set(ops)


@pytest.mark.parametrize(
    ("stdout", "step"),
    [
        ("ok direction:connexion\nfailed direction:code status=403\n", "direction:code status=403"),
        ("failed bureau:menu status=500\n", "bureau:menu status=500"),
        ("ok technicien:connexion\nfailed technicien:connexion status=timeout\n",
         "technicien:connexion status=timeout"),
    ],
)  # fmt: skip
def test_failed_journey_names_its_step(preprod_in_service, stdout, step, capsys):
    preprod_in_service.journeys_answer = (fildeau.CHECK_FAILED, stdout, PAGE)
    assert preprod_run("check", server=preprod_in_service) == fildeau.CHECK_FAILED
    assert result_line(capsys) == f"RESULT check failed step={step} durations=check=1"
    assert leaked(preprod_in_service, capsys, PAGE) == []


@pytest.mark.parametrize(
    "answer",
    [
        (1, "", "Unknown command: 'essential_journeys'"),  # commande absente de l'image
        (0, f"ok direction:connexion\n{PAGE}\n", ""),
        (0, "", ""),
        (0, "ok direction:connexion\nfailed direction:code status=403\n", ""),
        (13, "ok direction:connexion\n", ""),
        (13, "failed Direction:code status=403\n", ""),
        (13, "failed direction:code status=403 de trop\n", ""),
        (13, f"failed direction:code status={PAGE}\n", ""),
        (13, "failed direction:code status=4031\n", ""),
        (0, "ok direction:connexion de trop\n", ""),
        (2, "", "Refusé"),
    ],
)
def test_unexpected_output_is_unknown_and_never_echoed(preprod_in_service, answer, capsys):
    code, stdout, stderr = answer
    preprod_in_service.journeys_answer = (code, stdout, stderr + PAGE)
    assert preprod_run("check", server=preprod_in_service) == fildeau.CHECK_FAILED
    assert result_line(capsys) == "RESULT check failed step=inconnue durations=check=1"
    assert leaked(preprod_in_service, capsys, PAGE, "Unknown", "Refusé") == []


def test_check_accepts_the_accounts_added_by_testers(preprod_in_service, capsys):
    preprod_in_service.fictitious_answer = (2, "comptes=12 non_fictifs=1\n")
    assert preprod_run("check", server=preprod_in_service) == 0
    assert result_line(capsys) == "RESULT check ok steps=3 durations=check=1"


def test_check_needs_a_running_version(preprod, capsys):
    assert preprod_run("check", server=preprod) == fildeau.REFUSED
    assert result_line(capsys).startswith("RESULT check failed step=check")
    assert set(preprod.ops) <= {"ps"}  # seulement la recherche de volumes Docker


@pytest.mark.parametrize("command", ["check", "reset"])
@pytest.mark.parametrize(
    "content", [None, "", "FILDEAU_DEMO_PASSWORD=demo-fictif\nFILDEAU_DEMO_TOTP_BUREAU=BBBB\n"]
)
def test_demo_secrets_are_required(preprod_in_service, preprod_root, command, content, capsys):
    demo = preprod_root / "config" / "demo.env"
    if content is None:
        demo.unlink()
    else:
        demo.write_text(content, encoding="utf-8")
    assert preprod_run(command, server=preprod_in_service) == fildeau.REFUSED
    assert result_line(capsys).startswith(f"RESULT {command} failed step={command}")
    assert preprod_in_service.ops == []


# --- reset ----------------------------------------------------------------------------------

RESET_SQL = (
    "DROP DATABASE IF EXISTS fildeau WITH (FORCE);\n"
    "CREATE DATABASE fildeau OWNER fildeau_app;\n"
    "REVOKE ALL ON DATABASE fildeau FROM PUBLIC;\n"
)


def test_seed_list_follows_the_commands_of_apps():
    found = {path.stem for path in ROOT.glob("apps/*/management/commands/seed_demo*.py")}
    assert set(fildeau.DEMO_SEEDS) == found
    assert fildeau.DEMO_SEEDS[0] == "seed_demo"  # les autres s'appuient sur ses comptes


def test_reset_rebuilds_the_preprod_in_order(preprod_in_service, preprod_root, capsys):
    switch = preprod_root / "state" / "switch"
    (switch / "next").write_text("?\n", encoding="utf-8")
    (switch / "maintenance").write_text("?\n", encoding="utf-8")
    assert preprod_run("reset", server=preprod_in_service) == 0
    line = result_line(capsys)
    assert line.startswith("RESULT reset ok accounts=12 durations=")
    steps = [item.split("=")[0] for item in line.split("durations=")[1].split(",")]
    assert steps == [
        "pull", "services", "stop", "database", "migrate", "roles", "seed", "start",
    ]  # fmt: skip
    ops = preprod_in_service.ops
    order = ["up-services", "stop-both", "recreate-db", "migrate", "roles", "seed"]
    order += ["fictitious", "up-app", "health"]
    assert [ops.index(op) for op in order] == sorted(ops.index(op) for op in order)
    assert preprod_in_service.recreate_scripts == [RESET_SQL]
    assert preprod_in_service.call_for("recreate-db")[8:] == [
        "exec", "-T", "db", "psql", "--no-psqlrc", "--quiet", "--set", "ON_ERROR_STOP=1",
        "--username", "postgres", "--dbname", "postgres",
    ]  # fmt: skip
    assert preprod_in_service.roles_scripts == [fildeau.roles_sql("protected")]
    # migrate en propriétaire, identifiants passés par leur nom.
    migrate = ops.index("migrate")
    assert preprod_in_service.calls[migrate][8:13] == ["run", "--rm", "--no-deps", "-T", "-e"]
    assert preprod_in_service.envs[migrate]["FILDEAU_DB_USER"] == "fildeau_app"
    assert (
        preprod_in_service.envs[migrate]["FILDEAU_DB_PASSWORD"]
        == PREPROD_SECRETS["FILDEAU_APP_DB_PASSWORD"]
    )
    # Données fictives : chaque commande seed_demo*, secrets passés par leur nom.
    seeds = [
        (call, env)
        for call, op, env in zip(
            preprod_in_service.calls, ops, preprod_in_service.envs, strict=True
        )
        if op == "seed"
    ]
    assert [call[-1] for call, _ in seeds] == list(fildeau.DEMO_SEEDS)
    for call, env in seeds:
        assert call[8:-4] == ["run", "--rm", "--no-deps", "-T", *SECRET_OPTIONS]
        assert call[-4:-1] == ["app", "python", "manage.py"]
        assert {key: env[key] for key in DEMO_SECRETS} == DEMO_SECRETS
    for value in DEMO_SECRETS.values():
        assert not any(value in argument for call in preprod_in_service.calls for argument in call)
    # Application redémarrée, aiguillages retirés, version en service inchangée.
    assert not (switch / "next").exists()
    assert not (switch / "maintenance").exists()
    assert preprod_in_service.running == {"app": fildeau.image_ref(DIGEST_A), NEXT: None}
    assert state(preprod_root, "current") == DIGEST_A
    assert "dump" not in ops  # rien à sauvegarder : données fictives


@pytest.mark.parametrize(
    ("operation", "step"),
    [
        ("stop-both", "stop"),
        ("recreate-db", "database"),
        ("migrate", "migrate"),
        ("roles", "roles"),
        ("seed", "seed"),
        ("up-app", "start"),
    ],
)
def test_failed_reset_leaves_the_preprod_stopped_and_starts_over(
    preprod_in_service, preprod_root, operation, step, capsys
):
    preprod_in_service.fail[operation] = 1
    assert preprod_run("reset", server=preprod_in_service) != 0
    assert result_line(capsys).startswith(f"RESULT reset failed step={step} durations=")
    if step != "start":
        assert "up-app" not in preprod_in_service.ops
    assert state(preprod_root, "current") == DIGEST_A
    # Reprise : reset relancé repart de l'étape 1.
    del preprod_in_service.fail[operation]
    preprod_in_service.ops.clear()
    assert preprod_run("reset", server=preprod_in_service) == 0
    assert result_line(capsys).startswith("RESULT reset ok accounts=12")
    ops = preprod_in_service.ops
    assert ops.index("stop-both") < ops.index("recreate-db") < ops.index("up-app")


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        ((2, "comptes=13 non_fictifs=1\n"), "1 compte(s) non fictif(s) sur 13"),
        ((1, ""), "contrôle impossible (code 1)"),
        ((0, "bureau.demo jean\n"), "contrôle impossible (code 0)"),
        ((2, "comptes=12 non_fictifs=0\n"), "contrôle impossible (code 2)"),
        ((0, "comptes=12 non_fictifs=3\n"), "contrôle impossible (code 0)"),
    ],
)
def test_reset_refuses_non_fictitious_accounts_after_seeding(
    preprod_in_service, answer, message, capsys
):
    preprod_in_service.fictitious_answer = answer
    assert preprod_run("reset", server=preprod_in_service) == fildeau.REFUSED
    out = capsys.readouterr().out
    assert "RESULT reset failed step=seed" in out
    assert any(message in log for log in preprod_in_service.logs)
    assert not any("jean" in text for text in [out, *preprod_in_service.logs])
    assert "up-app" not in preprod_in_service.ops


def test_reset_needs_a_running_version(preprod, capsys):
    assert preprod_run("reset", server=preprod) == fildeau.REFUSED
    assert result_line(capsys).startswith("RESULT reset failed step=reset")
    assert set(preprod.ops) <= {"ps"}  # seulement la recherche de volumes Docker


def test_reset_without_runtime_role_in_single_mode(preprod_in_service, preprod_root):
    from tests.ops.fakes import write_env

    write_env(
        preprod_root,
        FILDEAU_DB_MODE="single",
        FILDEAU_DB_RUNTIME_USER=None,
        FILDEAU_DB_RUNTIME_PASSWORD=None,
    )
    assert preprod_run("reset", server=preprod_in_service) == 0
    assert "roles" not in preprod_in_service.ops
    assert not any("FILDEAU_DB" in word for word in preprod_in_service.call_for("migrate"))
