"""Installation de la préproduction (bootstrap.sh preprod, spec 013, T031).

Les fonctions de bootstrap.sh sont lancées par bash dans un dossier temporaire, le script
chargé sans lancer main ; chown, id, sudo, restic et Docker sont remplacés par des fonctions.
"""

import re
import subprocess
from pathlib import Path

import pytest

BOOTSTRAP = Path(__file__).resolve().parents[2] / "deploy" / "server" / "bootstrap.sh"
SECRET_KEYS = (
    "DJANGO_SECRET_KEY",
    "POSTGRES_PASSWORD",
    "FILDEAU_APP_DB_PASSWORD",
    "FILDEAU_DB_RUNTIME_PASSWORD",
)
DEMO_KEYS = ("FILDEAU_DEMO_PASSWORD", "FILDEAU_DEMO_TOTP_DIRECTION", "FILDEAU_DEMO_TOTP_BUREAU")
# Remplacements : rien ne demande root, rien ne touche au vrai serveur ; chaque appel est noté.
STUBS = r"""
ROOT_DIR="$1/srv/fildeau"; PREPROD_DIR="$1/srv/fildeau-preprod"; CALLS="$1/calls"; shift
DOCKER_VERSION="${DOCKER_VERSION-29.1.3}"
chown() { printf 'chown %s\n' "$*" >>"$CALLS"; }
id() { printf 'id %s\n' "$*" >>"$CALLS"; [ "${DEPLOY_MISSING:-0}" = 0 ]; }
sudo() { shift 2; "$@"; }
restic() {
    printf 'restic %s\n' "$*" >>"$CALLS"
    mkdir -p "$3" && : >"$3/config"
}
systemctl() { printf 'systemctl %s\n' "$*" >>"$CALLS"; }
docker_server_version() { printf '%s\n' "$DOCKER_VERSION"; }
docker_daemon_environment() { printf 'PATH=/usr/bin\n%s' "${DAEMON_ENV:-}"; }
"""


def install(tmp_path: Path, *args: str, **env: str) -> subprocess.CompletedProcess:
    production = tmp_path / "srv" / "fildeau" / "bin"
    production.mkdir(parents=True, exist_ok=True)
    (production / "fildeau").write_text("#!/bin/sh\n", encoding="utf-8")
    (production / "fildeau").chmod(0o755)
    script = f'source "$1"; shift; {STUBS} install_preprod "$@"'
    return subprocess.run(  # noqa: S603 - bash et arguments fixés par le test
        ["bash", "-c", script, "bash", str(BOOTSTRAP), str(tmp_path), *args],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": "/usr/local/bin:/usr/bin:/bin", **env},
    )


def settings(path: Path) -> dict[str, str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines)


def preprod(tmp_path: Path) -> Path:
    return tmp_path / "srv" / "fildeau-preprod"


def test_preprod_is_installed_beside_the_production(tmp_path):
    result = install(tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-1] == "RESULT preprod ok"
    root = preprod(tmp_path)
    for directory in [
        "config", "data/postgres", "data/media", "data/caddy/data", "data/caddy/config",
        "state/switch", "backups", "restore-test",
    ]:  # fmt: skip
        assert (root / directory).is_dir(), directory
    # Une seule copie des fichiers d'exploitation : celle de la production.
    assert not (root / "bin").exists()
    assert not (root / "deploy").exists()
    assert (root / "FICTITIOUS_DATA").is_file()
    assert not (root / "PROTECTED_DATA").exists()
    # Rien de la production n'est touché.
    assert sorted(path.name for path in (tmp_path / "srv" / "fildeau").iterdir()) == ["bin"]


def test_settings_of_the_preprod(tmp_path):
    install(tmp_path)
    root = preprod(tmp_path)
    values = settings(root / "config" / ".env")
    assert {key: values[key] for key in values if key not in SECRET_KEYS} == {
        "FILDEAU_DOMAIN": ":80",
        "COMPOSE_PROJECT_NAME": "fildeau-preprod",
        "FILDEAU_ROOT": str(root),
        "FILDEAU_HTTP_PUBLISH": "127.0.0.1:8798",
        "FILDEAU_HTTPS_PUBLISH": "127.0.0.1:8799",
        "FILDEAU_APP_MEM_LIMIT": "768m",
        "FILDEAU_DB_MEM_LIMIT": "512m",
        "FILDEAU_ALLOWED_HOSTS": "localhost",
        "FILDEAU_CSRF_TRUSTED_ORIGINS": "",
        "FILDEAU_EDGE_ALIAS": "preprod",
        "FILDEAU_EDGE_EXTERNAL": "true",
        "FILDEAU_TRUSTED_PROXIES": "private_ranges",
        "FILDEAU_DB_MODE": "protected",
        "FILDEAU_DB_RUNTIME_USER": "fildeau_runtime",
    }
    secrets = [values[key] for key in SECRET_KEYS]
    assert len(set(secrets)) == len(secrets)
    # Mot de passe du rôle d'exécution : ASCII imprimable sans espace (fildeau.py, D-246).
    assert all(re.fullmatch(r"[\x21-\x7e]{32,}", value) for value in secrets)
    demo = settings(root / "config" / "demo.env")
    assert set(demo) == set(DEMO_KEYS)
    assert re.fullmatch(r"[\x21-\x7e]{32,}", demo["FILDEAU_DEMO_PASSWORD"])
    for key in ("FILDEAU_DEMO_TOTP_DIRECTION", "FILDEAU_DEMO_TOTP_BUREAU"):
        assert re.fullmatch(r"[A-Z2-7]{32}", demo[key])
    assert demo["FILDEAU_DEMO_TOTP_DIRECTION"] != demo["FILDEAU_DEMO_TOTP_BUREAU"]
    for name in (".env", "demo.env", "restic-password"):
        assert oct((root / "config" / name).stat().st_mode & 0o777) == "0o600", name
    assert (root / "config" / "restic-password").read_text(encoding="utf-8").strip()
    # Aucun secret affiché.
    output = install(tmp_path).stdout
    assert not any(value in output for value in [*secrets, *demo.values()])


def test_secrets_are_never_regenerated_and_kept_values_stay(tmp_path):
    install(tmp_path)
    root = preprod(tmp_path)
    config = root / "config"
    env = config / ".env"
    # Mode de la base changé ensuite par fildeau --preprod db-mode : gardé tel quel.
    kept = {k: v for k, v in settings(env).items() if not k.startswith("FILDEAU_DB_RUNTIME_")}
    kept["FILDEAU_DB_MODE"] = "single"
    env.write_text("".join(f"{k}={v}\n" for k, v in kept.items()), encoding="utf-8")
    before = {name: (config / name).read_bytes() for name in (".env", "demo.env")}
    password = (config / "restic-password").read_bytes()
    result = install(tmp_path)
    assert result.returncode == 0, result.stderr
    assert {name: (config / name).read_bytes() for name in (".env", "demo.env")} == before
    assert (config / "restic-password").read_bytes() == password
    assert "secret généré" not in result.stdout


def test_local_restic_repository_of_the_preprod(tmp_path):
    install(tmp_path)
    root = preprod(tmp_path)
    calls = (tmp_path / "calls").read_text(encoding="utf-8").splitlines()
    restic = [call for call in calls if call.startswith("restic ")]
    assert restic == [
        f"restic init --repo {root}/backups/restic --password-file {root}/config/restic-password"
    ]
    install(tmp_path)  # dépôt déjà là : pas de second init
    calls = (tmp_path / "calls").read_text(encoding="utf-8").splitlines()
    assert len([call for call in calls if call.startswith("restic ")]) == 1


def test_no_timer_no_offsite_copy_no_monitoring(tmp_path):
    install(tmp_path)
    root = preprod(tmp_path)
    calls = (tmp_path / "calls").read_text(encoding="utf-8")
    assert "systemctl" not in calls
    assert not (root / "config" / "offsite.env").exists()
    assert not (root / "config" / "monitor-url").exists()
    assert sorted(path.name for path in (root / "config").iterdir()) == [
        ".env",
        "demo.env",
        "restic-password",
    ]


def test_refused_when_real_data_marker_is_present(tmp_path):
    root = preprod(tmp_path)
    root.mkdir(parents=True)
    (root / "PROTECTED_DATA").write_text("Données réelles\n", encoding="utf-8")
    result = install(tmp_path)
    assert result.returncode == 1
    assert "PROTECTED_DATA présente" in result.stderr
    assert sorted(path.name for path in root.iterdir()) == ["PROTECTED_DATA"]


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"DOCKER_VERSION": "27.5.1"}, "Docker 27.5.1 : 28 ou plus requis"),
        ({"DOCKER_VERSION": ""}, "Docker inconnu : 28 ou plus requis"),
        ({"DOCKER_VERSION": "version-inconnue"}, "28 ou plus requis"),
        ({"DAEMON_ENV": "DOCKER_INSECURE_NO_IPTABLES_RAW=1\n"}, "DOCKER_INSECURE_NO_IPTABLES_RAW"),
        ({"DEPLOY_MISSING": "1"}, "utilisateur deploy absent"),
    ],
)
def test_refused_before_creating_anything(tmp_path, env, message):
    result = install(tmp_path, **env)
    assert result.returncode == 1
    assert message in result.stderr
    assert not preprod(tmp_path).exists()


def test_docker_28_or_newer_is_accepted(tmp_path):
    assert install(tmp_path, DOCKER_VERSION="28.0.0").returncode == 0


def test_needs_the_production_files_first(tmp_path):
    (tmp_path / "srv" / "fildeau" / "bin").mkdir(parents=True)
    script = f'source "$1"; shift; {STUBS} rm -f "$ROOT_DIR/bin/fildeau"; install_preprod'
    result = subprocess.run(  # noqa: S603
        ["bash", "-c", script, "bash", str(BOOTSTRAP), str(tmp_path)],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "lancer d'abord : bootstrap.sh install, puis files" in result.stderr
    assert not preprod(tmp_path).exists()


def test_takes_no_argument(tmp_path):
    result = install(tmp_path, "--domain", "exemple.test")
    assert result.returncode == 1
    assert "usage : bootstrap.sh preprod" in result.stderr
    assert not preprod(tmp_path).exists()


def test_help_lists_the_preprod_subcommand():
    text = BOOTSTRAP.read_text(encoding="utf-8")
    assert "#   sudo bash bootstrap.sh preprod " in text
    assert '| preprod"' in text
