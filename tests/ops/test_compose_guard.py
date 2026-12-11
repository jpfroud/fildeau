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


def test_compose_needs_a_version_in_service(server):
    assert run("compose", "ps", server=server) == 2
    assert server.passthrough_calls == []
