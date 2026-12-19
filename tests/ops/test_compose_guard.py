"""fildeau compose (T050) : exploitation manuelle sans aucune remise à zéro possible."""

import pytest

from tests.ops.fakes import DIGEST_A, fildeau, run


@pytest.mark.parametrize(
    "args",
    [
        ["down", "-v"],
        ["down", "--volumes"],
        ["down", "--volumes=true"],
        ["down", "--remove-orphans", "-v"],
        ["rm", "-v", "app"],
        ["rm", "-fsv"],
        ["volume", "rm", "fildeau_data"],
        ["volumes", "prune"],
        ["system", "prune", "--volumes"],
    ],
)
def test_commands_that_could_erase_data_are_refused(in_service, args):
    assert run("compose", *args, server=in_service) == 2
    assert in_service.passthrough_calls == []


@pytest.mark.parametrize(
    "args",
    [
        ["ps"],
        ["logs", "--tail", "50", "app"],
        ["up", "--detach", "app"],
        ["restart", "caddy"],
        ["down"],
        ["run", "--rm", "--no-deps", "-T", "app", "python", "manage.py", "purge_expired"],
    ],
)
def test_other_commands_use_the_version_in_service(in_service, server_root, args):
    assert run("compose", *args, server=in_service) == 0
    ((command, image),) = in_service.passthrough_calls
    assert command == [
        "docker", "compose", "--project-name", "fildeau",
        "--file", str(server_root / "deploy" / "compose.yaml"),
        "--env-file", str(server_root / "config" / ".env"),
        *args,
    ]  # fmt: skip
    assert image == fildeau.image_ref(DIGEST_A)


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["up", "--detach", "app"],
        ["run", "--rm", "--no-deps", "-T", "app", "python", "manage.py", "check"],
        ["restart", "caddy"],
        ["start", "db"],
        ["down"],
        ["pull"],
        ["config", "--hash", "*"],
    ],
)
@pytest.mark.parametrize("instance", [(), ("--preprod",)])
def test_compose_needs_a_version_in_service(server, preprod, instance, args):
    target = preprod if instance else server
    assert run(*instance, "compose", *args, server=target) == 2
    assert target.passthrough_calls == []


@pytest.mark.parametrize("args", [["stop"], ["ps"], ["logs", "--tail", "50", "db"]])
@pytest.mark.parametrize("instance", [(), ("--preprod",)])
def test_stop_ps_and_logs_work_before_the_first_deployment(server, preprod, instance, args):
    """Premier déploiement en échec (serveur, 19.12.2026) : base et Caddy démarrés, aucune
    version en service. Ces commandes ne créent, ne démarrent ni ne tirent rien : l'image
    exigée par compose.yaml est une référence factice (correctif T4, D-320)."""
    target = preprod if instance else server
    assert run(*instance, "compose", *args, server=target) == 0
    ((command, image),) = target.passthrough_calls
    assert command[-len(args) :] == args
    assert image == fildeau.image_ref(fildeau.NO_VERSION_DIGEST)


# --- Options avant la sous-commande (revue de sécurité du lot T4) ---------------------------
# -p, -f, --env-file ou --project-directory changeraient de projet ou de réglages : un second
# PostgreSQL sur les données réelles, ou la production recréée avec ceux de la préproduction.

OPTIONS_FIRST = [
    ["-p", "fildeau-preprod", "up", "-d", "db"],
    ["--project-name=fildeau-preprod", "up", "-d"],
    ["-pfildeau-preprod", "ps"],
    ["-f", "/tmp/x.yaml", "up", "-d"],  # noqa: S108 - chemin d'exemple, jamais lu
    ["--file=/tmp/x.yaml", "ps"],  # noqa: S108
    ["--env-file", "/srv/fildeau/config/.env", "up"],
    ["--project-directory", "/srv/fildeau", "up"],
    ["--profile", "rollout", "up"],
    ["--", "-p", "fildeau-preprod", "up"],
]


@pytest.mark.parametrize("args", OPTIONS_FIRST)
def test_options_before_the_subcommand_are_refused(args):
    assert fildeau.refused_compose(args)


def exit_code(*argv, server) -> int:
    """Code de sortie ; argparse refuse déjà certaines options en tête (code 2, sans appel)."""
    try:
        return run(*argv, server=server)
    except SystemExit as error:
        return error.code


@pytest.mark.parametrize("args", OPTIONS_FIRST)
@pytest.mark.parametrize("instance", [(), ("--preprod",)])
def test_no_option_reaches_docker_compose_before_the_subcommand(
    in_service, preprod_in_service, instance, args
):
    server = preprod_in_service if instance else in_service
    assert exit_code(*instance, "compose", *args, server=server) == 2
    assert server.passthrough_calls == []


@pytest.mark.parametrize(
    "args",
    [
        # Après la sous-commande, -p reste --publish de run, et -f un fichier de logs ou d'up.
        ["run", "--rm", "-p", "127.0.0.1:9000:80", "app", "python", "manage.py", "check"],
        ["logs", "-f", "app"],
        ["config", "--hash", "*"],
    ],
)
def test_options_after_the_subcommand_stay_allowed(in_service, args):
    assert run("compose", *args, server=in_service) == 0
    ((command, _),) = in_service.passthrough_calls
    assert command[-len(args) :] == args
