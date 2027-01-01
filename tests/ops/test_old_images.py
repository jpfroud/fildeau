"""Anciennes images de Fildeau retirées après un déploiement de la production (D-877)."""

import pytest

from tests.ops.fakes import DIGEST_A, DIGEST_B, DIGEST_C, REVISIONS, fildeau, run

OLD = "sha256:" + "9" * 64


@pytest.fixture(autouse=True)
def _old_image(in_service, monkeypatch):
    monkeypatch.setitem(REVISIONS, OLD, "rev-9")
    in_service.local_images.add(OLD)


def removed(server) -> list[list[str]]:
    return [call for call in server.calls if call[:3] == ["docker", "image", "rm"]]


def test_only_old_images_of_fildeau_are_removed(in_service, preprod_root):
    (preprod_root / "state").mkdir(exist_ok=True)
    (preprod_root / "state" / "current").write_text(DIGEST_C + "\n")
    in_service.local_images.add(DIGEST_C)
    assert run("deploy", DIGEST_B, server=in_service) == 0
    assert in_service.local_images == {DIGEST_A, DIGEST_B, DIGEST_C}
    # Une image nommée en entier, jamais de retrait forcé ni de prune.
    assert removed(in_service) == [["docker", "image", "rm", fildeau.image_ref(OLD)]]
    (listing,) = [call for call in in_service.calls if call[:3] == ["docker", "image", "ls"]]
    assert listing[-1] == fildeau.IMAGE_REPOSITORY
    assert not any("prune" in call for call in in_service.calls if call[0] == "docker")


def test_an_unreadable_state_keeps_every_image(in_service, preprod_root):
    (preprod_root / "state").mkdir(exist_ok=True)
    (preprod_root / "state" / "current").write_text("?\n")
    assert run("deploy", DIGEST_B, server=in_service) == 0
    assert removed(in_service) == []


@pytest.mark.parametrize("operation", ["image-ls", "image-rm"])
def test_a_failed_cleaning_never_fails_the_deploy(in_service, operation):
    in_service.fail[operation] = 1
    assert run("deploy", DIGEST_B, server=in_service) == 0


def test_a_failed_deploy_and_the_preprod_remove_nothing(in_service, preprod_in_service):
    in_service.fail["migrate"] = 1
    assert run("deploy", DIGEST_B, server=in_service) != 0
    assert removed(in_service) == []
    assert run("--preprod", "deploy", DIGEST_B, server=preprod_in_service) == 0
    assert removed(preprod_in_service) == []


def test_the_result_names_the_files_of_the_server(in_service, server_root, capsys):
    (server_root / "deploy").mkdir(exist_ok=True)
    (server_root / "deploy" / "REVISION").write_text("a" * 40 + "\n")
    assert run("deploy", DIGEST_B, server=in_service) == 0
    assert f" files={'a' * 40} durations=" in capsys.readouterr().out
