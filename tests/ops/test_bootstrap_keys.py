"""Clés SSH de la CI dans authorized_keys (bootstrap.sh deploy-key [--preprod], spec 013, T018).

Les fonctions de bootstrap.sh sont lancées par bash, le script chargé sans lancer main, sur des
fichiers temporaires : une clé par instance, chacune limitée à sa commande forcée.
"""

import subprocess
from pathlib import Path

import pytest

BOOTSTRAP = Path(__file__).resolve().parents[2] / "deploy" / "server" / "bootstrap.sh"
PRODUCTION = 'restrict,command="/srv/fildeau/bin/deploy-entry" '
PREPROD = 'restrict,command="/srv/fildeau/bin/deploy-entry --preprod" '
KEY_A = "ssh-ed25519 " + "A" * 68 + " ci-production"
KEY_B = "ssh-ed25519 " + "B" * 68 + " ci-preprod"
KEY_C = "ssh-ed25519 " + "C" * 68


def bash(script: str, *args: str) -> subprocess.CompletedProcess:
    """Lance script après avoir chargé bootstrap.sh (fonctions seulement)."""
    return subprocess.run(  # noqa: S603 - bash et arguments fixés par le test
        ["bash", "-c", f'source "$1"; shift; {script}', "bash", str(BOOTSTRAP), *args],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    )


def content(current: Path, option: str, key: str) -> subprocess.CompletedProcess:
    return bash('authorized_keys_content "$1" "$2" "$3"', str(current), option, key)


def test_loading_the_script_does_not_run_main():
    loaded = bash("echo chargé")
    assert loaded.returncode == 0
    assert loaded.stdout == "chargé\n"
    # Lancé directement, main s'exécute : refus sans root, aide pour une commande inconnue.
    launched = subprocess.run(  # noqa: S603
        ["bash", str(BOOTSTRAP), "commande-inconnue"],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    )
    assert launched.returncode == 1
    assert "à lancer avec sudo" in launched.stderr or "usage : bootstrap.sh" in launched.stderr


@pytest.mark.parametrize(
    ("option", "key", "expected"),
    [("", KEY_A, [PRODUCTION + KEY_A]), ("--preprod", KEY_B, [PREPROD + KEY_B])],
)
def test_first_key_of_each_instance(tmp_path, option, key, expected):
    result = content(tmp_path / "absent", option, key)
    assert result.returncode == 0
    assert result.stdout.splitlines() == expected


def test_preprod_key_keeps_the_production_line(tmp_path):
    current = tmp_path / "authorized_keys"
    current.write_text(PRODUCTION + KEY_A + "\n", encoding="utf-8")
    result = content(current, "--preprod", KEY_B)
    assert result.stdout.splitlines() == [PRODUCTION + KEY_A, PREPROD + KEY_B]


def test_production_key_keeps_the_preprod_line(tmp_path):
    current = tmp_path / "authorized_keys"
    current.write_text(PREPROD + KEY_B + "\n" + PRODUCTION + KEY_A + "\n", encoding="utf-8")
    result = content(current, "", KEY_C)
    # Nouvelle clé de la production, ligne de la préproduction gardée ; production d'abord.
    assert result.stdout.splitlines() == [PRODUCTION + KEY_C, PREPROD + KEY_B]


def test_replaying_the_same_key_changes_nothing(tmp_path):
    current = tmp_path / "authorized_keys"
    current.write_text(f"{PRODUCTION}{KEY_A}\n{PREPROD}{KEY_B}\n", encoding="utf-8")
    result = content(current, "--preprod", KEY_B)
    assert result.stdout == current.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "other",
    [
        KEY_C,  # clé sans restriction
        'restrict,command="/bin/sh" ' + KEY_C,
        'command="/srv/fildeau/bin/deploy-entry" ' + KEY_C,  # sans restrict
        'restrict,command="/srv/fildeau/bin/deploy-entry --preprod x" ' + KEY_C,
        PRODUCTION + "ssh-rsa AAAAB3NzaC1yc2E intrus",
        # Ligne de la production abîmée : elle disparaîtrait, et la mise en ligne avec elle.
        PRODUCTION + KEY_A + "\r",
        PRODUCTION + "ssh-ed25519 " + "A" * 68 + " jp poste",
        PRODUCTION + KEY_C,  # deuxième ligne de la production
        "# commentaire",
    ],
)
def test_any_other_line_is_refused_and_nothing_is_written(tmp_path, other):
    """Revue de sécurité du lot T4 : jamais une ligne écartée sans bruit ; à vérifier à la main."""
    current = tmp_path / "authorized_keys"
    current.write_text(PRODUCTION + KEY_A + "\n" + other + "\n", encoding="utf-8")
    result = content(current, "--preprod", KEY_B)
    assert result.returncode == 1
    assert result.stdout == ""
    assert "1 ligne(s) non reconnue(s) ou en double" in result.stderr
    assert "rien n'est écrit" in result.stderr


def test_blank_lines_are_ignored(tmp_path):
    current = tmp_path / "authorized_keys"
    current.write_text("\n" + PRODUCTION + KEY_A + "\n\n", encoding="utf-8")
    result = content(current, "--preprod", KEY_B)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [PRODUCTION + KEY_A, PREPROD + KEY_B]


@pytest.mark.parametrize(
    ("existing", "option", "key"),
    [
        (PRODUCTION + KEY_A, "--preprod", KEY_A),
        (PRODUCTION + KEY_A, "--preprod", "ssh-ed25519 " + "A" * 68 + " autre-commentaire"),
        (PREPROD + KEY_B, "", KEY_B),
    ],
)
def test_one_key_per_instance(tmp_path, existing, option, key):
    """sshd prend la première ligne qui correspond : la même clé viserait une seule instance."""
    current = tmp_path / "authorized_keys"
    current.write_text(existing + "\n", encoding="utf-8")
    result = content(current, option, key)
    assert result.returncode != 0
    assert result.stdout == ""
    assert "une clé par instance" in result.stderr


@pytest.mark.parametrize(
    ("key", "valid"),
    [
        (KEY_A, True),
        (KEY_C, True),
        ("ssh-ed25519 " + "A" * 67, False),
        ("ssh-rsa " + "A" * 68, False),
        ("ssh-ed25519 " + "A" * 68 + " deux mots", False),
        ("ssh-ed25519 " + "A" * 68 + ' "guillemet"', False),
        ("ssh-ed25519 " + "A" * 68 + "\nssh-ed25519 " + "B" * 68, False),
        ("", False),
    ],
)
def test_key_format(key, valid):
    assert (bash('valid_deploy_key "$1"', key).returncode == 0) is valid


def install(tmp_path: Path, *args: str) -> subprocess.CompletedProcess:
    """install_deploy_key avec la racine, le compte deploy et install(1) remplacés."""
    root = tmp_path / "srv"
    (root / "bin").mkdir(parents=True, exist_ok=True)
    entry = root / "bin" / "deploy-entry"
    entry.write_text("#!/bin/sh\n", encoding="utf-8")
    entry.chmod(0o755)
    script = """
ROOT_DIR="$1"; HOME_DIR="$2"; shift 2
getent() { printf 'deploy:x:1001:1001::%s:/bin/bash\\n' "$HOME_DIR"; }
install() {  # install -D -m <mode> -o root -g root <source> <destination>, sans root
    local mode=""
    while [ $# -gt 2 ]; do
        case "$1" in -m) mode="$2"; shift 2 ;; -o|-g) shift 2 ;; *) shift ;; esac
    done
    mkdir -p "$(dirname "$2")" && cp "$1" "$2" && chmod "$mode" "$2"
}
install_deploy_key "$@"
"""
    return bash(script, str(root), str(tmp_path / "home"), *args)


def test_install_writes_one_line_per_instance(tmp_path):
    keys = tmp_path / "home" / ".ssh" / "authorized_keys"
    first = install(tmp_path, KEY_A)
    assert first.returncode == 0, first.stderr
    assert first.stdout.splitlines()[-1] == "RESULT deploy-key ok"
    second = install(tmp_path, "--preprod", KEY_B)
    assert second.stdout.splitlines()[-1] == "RESULT deploy-key ok preprod"
    root = tmp_path / "srv"
    assert keys.read_text(encoding="utf-8").splitlines() == [
        f'restrict,command="{root}/bin/deploy-entry" {KEY_A}',
        f'restrict,command="{root}/bin/deploy-entry --preprod" {KEY_B}',
    ]
    assert oct(keys.stat().st_mode & 0o777) == "0o644"
    # Rejouée : rien n'est réécrit.
    again = install(tmp_path, "--preprod", KEY_B)
    assert "écrit :" not in again.stdout


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--preprod"],
        ["--preprod", KEY_B, "de-trop"],
        ["--prod", KEY_B],
        [KEY_B.replace("ssh-ed25519", "ssh-rsa")],
    ],
)
def test_install_refuses_bad_arguments(tmp_path, args):
    result = install(tmp_path, *args)
    assert result.returncode == 1
    assert "usage : bootstrap.sh deploy-key [--preprod]" in result.stderr
    assert not (tmp_path / "home" / ".ssh" / "authorized_keys").exists()


def test_install_writes_nothing_when_the_other_instance_has_the_key(tmp_path):
    assert install(tmp_path, KEY_A).returncode == 0
    keys = tmp_path / "home" / ".ssh" / "authorized_keys"
    before = keys.read_text(encoding="utf-8")
    result = install(tmp_path, "--preprod", KEY_A)
    assert result.returncode == 1
    assert "clé non installée" in result.stderr
    assert keys.read_text(encoding="utf-8") == before


def test_install_writes_nothing_when_a_line_is_not_recognized(tmp_path):
    """Ligne de la production en fin de ligne Windows : refus, fichier inchangé (code 1)."""
    keys = tmp_path / "home" / ".ssh" / "authorized_keys"
    keys.parent.mkdir(parents=True)
    root = tmp_path / "srv"
    keys.write_text(f'restrict,command="{root}/bin/deploy-entry" {KEY_A}\r\n', encoding="utf-8")
    before = keys.read_bytes()
    result = install(tmp_path, "--preprod", KEY_B)
    assert result.returncode == 1
    assert "non reconnue(s) ou en double" in result.stderr
    assert "clé non installée" in result.stderr
    assert keys.read_bytes() == before
