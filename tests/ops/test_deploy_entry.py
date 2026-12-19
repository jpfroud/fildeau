"""deploy-entry (T050, lacune 12) : seule porte d'entrée SSH de la CI sur le serveur."""

import io
import json
import signal
import subprocess
import sys
from pathlib import Path

import pytest

from tests.ops.fakes import DIGEST_B, deploy_entry

TOKEN = "ghs_" + "x" * 36


@pytest.fixture(autouse=True)
def _keep_sighup():
    previous = signal.getsignal(signal.SIGHUP)
    yield
    signal.signal(signal.SIGHUP, previous)


class Recorder:
    """Remplace subprocess.run : note chaque appel et vérifie la configuration Docker."""

    def __init__(self, login_code=0, fildeau_code=0):
        self.login_code = login_code
        self.fildeau_code = fildeau_code
        self.calls = []

    def __call__(self, args, **kwargs):
        self.calls.append((args, kwargs))
        assert Path(kwargs["env"]["DOCKER_CONFIG"]).is_dir()
        code = self.login_code if args[:2] == ["docker", "login"] else self.fildeau_code
        return subprocess.CompletedProcess(args, code)


def entry(command, stdin=b"", recorder=None, argv=()):
    environ = {"PATH": "/usr/bin:/bin", "HOME": "/home/deploy"}
    if command is not None:
        environ["SSH_ORIGINAL_COMMAND"] = command
    if isinstance(stdin, bytes):
        stdin = io.BytesIO(stdin)
    return deploy_entry.main(
        environ=environ, stdin=stdin, run=recorder or Recorder(), argv=list(argv)
    )


@pytest.mark.parametrize(
    "command", [f"deploy {DIGEST_B}", f"deploy {DIGEST_B} --maintenance", "rollback"]
)
def test_allowed_commands_go_to_fildeau_without_shell(command):
    recorder = Recorder(fildeau_code=8)
    assert entry(command, recorder=recorder) == 8
    ((args, kwargs),) = recorder.calls
    assert args == [str(deploy_entry.FILDEAU), *command.split(" ")]
    assert "shell" not in kwargs
    assert "SSH_ORIGINAL_COMMAND" not in kwargs["env"]
    assert not Path(kwargs["env"]["DOCKER_CONFIG"]).exists()


@pytest.mark.parametrize(
    "command",
    [
        None,
        "",
        "deploy",
        "rollback ",
        " rollback",
        "rollback\nid",
        "deploy sha256:" + "A" * 64,
        "deploy sha256:" + "a" * 63,
        f"deploy {DIGEST_B} ; id",
        f"deploy {DIGEST_B}\n",
        f"deploy  {DIGEST_B}",
        f"deploy {DIGEST_B} && rollback",
        "deploy $(id)",
        # Seule option admise : --maintenance, après le digest, une seule fois (D-071).
        f"deploy --maintenance {DIGEST_B}",
        f"deploy {DIGEST_B}  --maintenance",
        f"deploy {DIGEST_B} --maintenance ",
        f"deploy {DIGEST_B} --maintenance --maintenance",
        f"deploy {DIGEST_B} --Maintenance",
        f"deploy {DIGEST_B} --maintenance=1",
        "rollback --maintenance",
        "backup",
        "restore-test",
        "compose down -v",
    ],
)
def test_anything_else_is_refused(command, capsys):
    recorder = Recorder()
    assert entry(command, recorder=recorder) == 2
    assert recorder.calls == []
    assert "refusé" in capsys.readouterr().err


def test_registry_token_is_read_on_stdin_never_in_arguments():
    recorder = Recorder()
    stdin = f"jpfroud\n{TOKEN}\n".encode()
    assert entry(f"deploy {DIGEST_B}", stdin=stdin, recorder=recorder) == 0
    (login, login_kwargs), (deploy, deploy_kwargs) = recorder.calls
    assert login == ["docker", "login", "ghcr.io", "--username", "jpfroud", "--password-stdin"]
    assert login_kwargs["input"] == TOKEN.encode()
    assert all(TOKEN not in arg for args, _ in recorder.calls for arg in args)
    assert TOKEN not in json.dumps(deploy_kwargs["env"])
    config = login_kwargs["env"]["DOCKER_CONFIG"]
    assert deploy_kwargs["env"]["DOCKER_CONFIG"] == config
    assert not Path(config).exists()


def test_failed_registry_login_stops_before_fildeau():
    recorder = Recorder(login_code=1)
    stdin = f"jpfroud\n{TOKEN}\n".encode()
    assert entry(f"deploy {DIGEST_B}", stdin=stdin, recorder=recorder) == 4
    ((login, kwargs),) = recorder.calls
    assert login[:2] == ["docker", "login"]
    assert not Path(kwargs["env"]["DOCKER_CONFIG"]).exists()


@pytest.mark.parametrize(
    "stdin",
    [
        b"jpfroud\n",
        f"jpfroud\n{TOKEN}\nautre\n".encode(),
        f"jp froud\n{TOKEN}\n".encode(),
        b"jpfroud\ncourt\n",
        f"jpfroud\n{TOKEN} $(id)\n".encode(),
        f"jpfroud\n{TOKEN}\tx\n".encode(),
        f"jpfroud\n{'x' * 2049}\n".encode(),
        b"\xff\xfe",
        b"x" * 5000,
    ],
)
def test_malformed_credentials_are_refused(stdin, capsys):
    recorder = Recorder()
    assert entry(f"deploy {DIGEST_B}", stdin=stdin, recorder=recorder) == 2
    assert recorder.calls == []
    # Message fixe : aucune valeur reçue n'est répétée (journal public de la CI).
    assert TOKEN not in capsys.readouterr().err


@pytest.mark.parametrize(
    "token",
    [
        TOKEN,
        "ghs_" + "Ab9_-" * 120,  # jeton long (format susceptible de changer)
        "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJyZXBvIn0.c2lnbmF0dXJl+/=",  # jeton à points
    ],
)
def test_opaque_registry_tokens_are_accepted(token):
    recorder = Recorder()
    stdin = f"jpfroud\n{token}\n".encode()
    assert entry(f"deploy {DIGEST_B}", stdin=stdin, recorder=recorder) == 0
    (login, kwargs), _ = recorder.calls
    assert kwargs["input"] == token.encode()
    assert token not in login


def test_refusals_are_logged_on_the_server(monkeypatch):
    messages = []

    class FakeSyslog:
        LOG_WARNING = 4

        @staticmethod
        def openlog(ident):
            messages.append(("ident", ident))

        @staticmethod
        def syslog(priority, message):
            messages.append((priority, message))

    monkeypatch.setitem(sys.modules, "syslog", FakeSyslog)
    assert entry("compose down -v", recorder=Recorder()) == 2
    assert messages[0] == ("ident", "deploy-entry")
    assert messages[1][1].startswith("refusé : ")


def test_no_credentials_means_no_registry_login():
    recorder = Recorder()
    assert entry("rollback", stdin=b"\n", recorder=recorder) == 0
    ((args, _),) = recorder.calls
    assert args[0] == str(deploy_entry.FILDEAU)


# --- Préproduction : seconde clé, commande forcée « deploy-entry --preprod » (spec 013) -------


class Unread(io.BytesIO):
    """Entrée standard qui ne doit pas être lue."""

    def read(self, *args):
        raise AssertionError("entrée standard lue")


@pytest.mark.parametrize(
    "command", [f"deploy {DIGEST_B}", f"deploy {DIGEST_B} --maintenance", "rollback", "check"]
)
def test_preprod_commands_go_to_fildeau_preprod(command):
    recorder = Recorder(fildeau_code=13)
    assert entry(command, recorder=recorder, argv=["--preprod"]) == 13
    ((args, kwargs),) = recorder.calls
    assert args == [str(deploy_entry.FILDEAU), "--preprod", *command.split(" ")]
    assert "shell" not in kwargs
    assert "SSH_ORIGINAL_COMMAND" not in kwargs["env"]


@pytest.mark.parametrize("command", [f"deploy {DIGEST_B}", "rollback"])
def test_preprod_reads_registry_credentials_for_deploy_and_rollback(command):
    recorder = Recorder()
    stdin = f"jpfroud\n{TOKEN}\n".encode()
    assert entry(command, stdin=stdin, recorder=recorder, argv=["--preprod"]) == 0
    (login, login_kwargs), (call, _) = recorder.calls
    assert login[:2] == ["docker", "login"]
    assert login_kwargs["input"] == TOKEN.encode()
    assert call[:2] == [str(deploy_entry.FILDEAU), "--preprod"]


def test_preprod_check_needs_no_registry_credentials():
    recorder = Recorder()
    assert entry("check", stdin=Unread(), recorder=recorder, argv=["--preprod"]) == 0
    ((args, _),) = recorder.calls
    assert args == [str(deploy_entry.FILDEAU), "--preprod", "check"]


# Refusées avec les deux clés ; check seule l'est sans --preprod (contrat R9 (c)).
REFUSED_WITH_BOTH_KEYS = [
    "check ",
    "reset",
    "db-mode protected",
    "backup",
    "compose down -v",
    "check --preprod",
    f"deploy {DIGEST_B} --preprod",
    "--preprod check",
]


@pytest.mark.parametrize(
    ("command", "argv"),
    [(command, []) for command in ["check", *REFUSED_WITH_BOTH_KEYS]]
    + [(command, ["--preprod"]) for command in REFUSED_WITH_BOTH_KEYS],
)
def test_check_only_with_the_preprod_key_and_nothing_else(command, argv, capsys):
    recorder = Recorder()
    assert entry(command, recorder=recorder, argv=argv) == 2
    assert recorder.calls == []
    assert "refusé" in capsys.readouterr().err


@pytest.mark.parametrize(
    "argv", [["--prod"], ["--preprod", "--preprod"], ["--preprod", "check"], ["-p"], ["preprod"]]
)
def test_any_other_option_of_the_forced_command_is_refused(argv, capsys):
    recorder = Recorder()
    assert entry("rollback", recorder=recorder, argv=argv) == 2
    assert recorder.calls == []
    err = capsys.readouterr().err
    assert "refusé : option de la commande forcée non admise" in err
    assert all(option not in err for option in argv)


def test_only_a_fixed_environment_reaches_docker_and_fildeau():
    """Revue de sécurité du lot T4 : rien de la session SSH au-delà du compte (si sshd
    acceptait d'autres variables du client, DOCKER_HOST ou FILDEAU_ROOT changeraient la cible)."""
    recorder = Recorder()
    environ = {
        "PATH": "/tmp/piege:/usr/bin",  # noqa: S108 - valeur d'essai, jamais utilisée
        "HOME": "/home/deploy",
        "USER": "deploy",
        "LOGNAME": "deploy",
        "LANG": "xx_XX.ISO-8859-1",
        "SSH_ORIGINAL_COMMAND": "rollback",
        "DOCKER_HOST": "tcp://ailleurs.exemple.test:2375",
        "FILDEAU_ROOT": "/tmp/autre",  # noqa: S108
        "FILDEAU_PREPROD_ROOT": "/srv/fildeau",
        "PYTHONPATH": "/tmp",  # noqa: S108
        "LD_PRELOAD": "/tmp/x.so",  # noqa: S108
    }
    stdin = io.BytesIO(f"jpfroud\n{TOKEN}\n".encode())
    assert deploy_entry.main(environ=environ, stdin=stdin, run=recorder, argv=[]) == 0
    for _, kwargs in recorder.calls:
        env = kwargs["env"]
        assert set(env) == {"PATH", "HOME", "USER", "LOGNAME", "LANG", "DOCKER_CONFIG"}
        assert env["PATH"] == deploy_entry.SAFE_PATH
        assert (env["HOME"], env["LANG"]) == ("/home/deploy", "C.UTF-8")
