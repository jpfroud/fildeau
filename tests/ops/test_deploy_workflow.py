"""Bouton et mise en ligne automatique (.github/workflows/deploy.yml, D-078, ADR-0005).

Les scripts des étapes « plan » et « server » sont lancés pour de vrai par bash, avec un faux
gh, un faux ssh et un site simulé (aucun réseau, aucun serveur réel) : qui déclenche quoi, sur
quel commit, et ce que le run dit quand il s'arrête. La forme du workflow (déclencheurs,
conditions, droits) est vérifiée dans test_compose_contract.py.
"""

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

from tests.ops.fake_site import VERSION_OLD

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = yaml.safe_load(
    (ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
)
STEPS = {step["id"]: step for step in WORKFLOW["jobs"]["deploy"]["steps"] if "id" in step}
COMMIT = "c" * 40
NEWER = "d" * 40
DIGEST = "sha256:" + "e" * 64
BASH = shutil.which("bash")

pytestmark = pytest.mark.skipif(BASH is None, reason="bash absent")

FAKE_GH = """#!/usr/bin/env python3
# Faux gh : note l'appel, répond selon le chemin d'API (gh.json : morceau du chemin -> réponse).
import json, os, sys
folder = os.environ["FAKE_DIR"]
with open(os.path.join(folder, "gh-calls"), "a", encoding="utf-8") as calls:
    calls.write(" ".join(sys.argv[1:]) + "\\n")
with open(os.path.join(folder, "gh.json"), encoding="utf-8") as answers:
    for part, answer in json.load(answers).items():
        if part in sys.argv[2]:
            print(answer)
            sys.exit(0)
sys.exit(1)
"""

FAKE_SSH = """#!/usr/bin/env python3
# Faux ssh : note la commande, l'entrée et la présence de la clé ; répond comme le serveur.
import os, sys
folder = os.environ["FAKE_DIR"]
key = sys.argv[sys.argv.index("-i") + 1]
with open(os.path.join(folder, "ssh-calls"), "a", encoding="utf-8") as calls:
    calls.write(sys.argv[-1] + "\\n")
with open(os.path.join(folder, "ssh-stdin"), "w", encoding="utf-8") as stdin:
    stdin.write(sys.stdin.read() + ("clé présente" if os.path.exists(key) else "clé absente"))
sys.stdout.write(os.environ.get("FAKE_SSH_OUTPUT", ""))
sys.exit(int(os.environ.get("FAKE_SSH_CODE", "0")))
"""


@dataclass
class Result:
    code: int
    log: str  # sortie du script : le journal public du run
    outputs: dict
    summary: str
    gh_calls: list
    ssh_calls: list


@pytest.fixture
def step(tmp_path):
    fakes = tmp_path / "bin"
    fakes.mkdir()
    for name, script in (("gh", FAKE_GH), ("ssh", FAKE_SSH)):
        (fakes / name).write_text(script, encoding="utf-8")
        (fakes / name).chmod(0o755)
    (tmp_path / "runner").mkdir()

    def read(name: str) -> str:
        return (tmp_path / name).read_text(encoding="utf-8")

    def run(step_id: str, env: dict, gh: dict | None = None) -> Result:
        (tmp_path / "gh.json").write_text(json.dumps(gh or {}), encoding="utf-8")
        for name in ("output", "summary", "gh-calls", "ssh-calls"):
            (tmp_path / name).write_text("", encoding="utf-8")
        completed = subprocess.run(  # noqa: S603 : script du workflow, lu dans le dépôt
            [BASH, "--noprofile", "--norc", "-eo", "pipefail", "-c", STEPS[step_id]["run"]],
            cwd=ROOT,
            env={
                "PATH": f"{fakes}{os.pathsep}{os.environ['PATH']}",
                "HOME": str(tmp_path),
                "FAKE_DIR": str(tmp_path),
                "GITHUB_OUTPUT": str(tmp_path / "output"),
                "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
                "GITHUB_REPOSITORY": "proprietaire/fildeau",
                "GITHUB_SHA": NEWER,
                "GITHUB_ACTOR": "robot",
                "RUNNER_TEMP": str(tmp_path / "runner"),
                "DEPLOY_PROBE_RETRY_DELAY": "0",
                **env,
            },
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        return Result(
            completed.returncode,
            completed.stdout + completed.stderr,
            dict(line.split("=", 1) for line in read("output").splitlines()),
            read("summary"),
            read("gh-calls").splitlines(),
            read("ssh-calls").splitlines(),
        )

    return run


def automatic(site, commit: str = COMMIT) -> dict:
    """Ce que GitHub passe au plan après la CI réussie d'un push vers main (workflow_run)."""
    return {
        "EVENT": "workflow_run",
        "INPUT_ACTION": "",
        "INPUT_COMMIT": "",
        "RUN_COMMIT": commit,
        "FILDEAU_SITE_URL": site.url,
        "GH_TOKEN": "jeton-fictif",
    }


def button(site, action: str, commit: str = "") -> dict:
    return {
        "EVENT": "workflow_dispatch",
        "INPUT_ACTION": action,
        "INPUT_COMMIT": commit,
        "RUN_COMMIT": "",
        "FILDEAU_SITE_URL": site.url,
        "GH_TOKEN": "jeton-fictif",
    }


def github(head: str = COMMIT, compare: str = "identical", ci: str = "success") -> dict:
    """Réponses de l'API GitHub : tête de main, comparaison, conclusion de CI Success."""
    return {"git/ref/heads/main": head, "/compare/": compare, "/check-runs": ci}


def test_steps_get_the_event_from_github_never_inside_the_script():
    env = STEPS["plan"]["env"]
    assert env["EVENT"] == "${{ github.event_name }}"
    assert env["RUN_COMMIT"] == "${{ github.event.workflow_run.head_sha }}"
    assert env["INPUT_ACTION"] == "${{ inputs.action }}"
    assert env["INPUT_COMMIT"] == "${{ inputs.commit }}"
    # Nom du site : DEPLOY_DOMAIN, ou DEPLOY_HOST s'il est absent ; un secret, jamais affiché.
    for step_id in ("plan", "probe", "checks"):
        assert STEPS[step_id]["env"]["FILDEAU_SITE_URL"] == (
            "https://${{ secrets.DEPLOY_DOMAIN || secrets.DEPLOY_HOST }}"
        )
    assert STEPS["server"]["env"]["ACTION"] == "${{ steps.plan.outputs.action }}"
    assert STEPS["checks"]["env"]["EXPECT"] == "${{ steps.plan.outputs.sha }}"


# --- Que faire : mise en ligne automatique ------------------------------------------------------


def test_automatic_deploys_the_head_of_main_after_its_ci(step, site):
    result = step("plan", automatic(site), github())
    assert result.code == 0, result.log
    assert result.outputs == {"action": "deploy", "sha": COMMIT, "go": "true"}
    assert "### Dev partagé : deploy (automatique, après la CI de main)" in result.summary
    assert f"- Commit : `{COMMIT}`, sur main, CI Success vert." in result.summary
    assert f"- Version en service avant : `{VERSION_OLD}`." in result.summary
    assert any(f"/compare/{COMMIT}...{COMMIT} " in call for call in result.gh_calls)
    assert any("check_name=CI%20Success" in call for call in result.gh_calls)
    assert "127.0.0.1" not in result.log + result.summary


def test_automatic_always_deploys_even_if_inputs_say_otherwise(step, site):
    """Jamais deploy-maintenance ni rollback automatiquement."""
    env = automatic(site) | {"INPUT_ACTION": "rollback", "INPUT_COMMIT": NEWER}
    result = step("plan", env, github())
    assert result.outputs == {"action": "deploy", "sha": COMMIT, "go": "true"}


def test_automatic_never_puts_an_older_version_over_a_newer_one(step, site):
    result = step("plan", automatic(site), github(head=NEWER, compare="ahead"))
    assert result.code == 0, result.log
    assert result.outputs == {"action": "deploy", "go": "false"}
    assert f"- **Rien à faire** : main a avancé (`{NEWER}`)" in result.summary
    assert site.requests == []


def test_automatic_skips_a_version_already_in_service(step, site):
    site.version = COMMIT
    result = step("plan", automatic(site), github())
    assert result.code == 0, result.log
    assert result.outputs["go"] == "false"
    assert "- **Rien à faire** : cette version est déjà en service." in result.summary


@pytest.mark.parametrize(
    ("answers", "message"),
    [
        (github(ci="failure"), "CI Success n'est pas vert pour ce commit (failure)."),
        (github(ci="absent"), "CI Success n'est pas vert pour ce commit (absent)."),
        (github(compare="behind"), "Ce commit n'est pas sur main."),
        (github(compare="diverged"), "Ce commit n'est pas sur main."),
    ],
)
def test_automatic_keeps_the_checks_of_the_button(step, site, answers, message):
    result = step("plan", automatic(site), answers)
    assert result.code == 1
    assert f"::error::{message}" in result.log
    assert "go" not in result.outputs


@pytest.mark.parametrize("missing", ["git/ref/heads/main", "/compare/", "/check-runs"])
def test_automatic_deploys_nothing_when_github_does_not_answer(step, site, missing):
    """Tête de main, comparaison ou CI Success illisibles : arrêt, rien n'est lancé."""
    answers = {part: answer for part, answer in github().items() if part != missing}
    result = step("plan", automatic(site), answers)
    assert result.code != 0
    assert "go" not in result.outputs and "sha" not in result.outputs
    assert site.requests == []


def test_automatic_deploys_nothing_when_the_site_does_not_answer(step, site):
    site.health_status = 503
    result = step("plan", automatic(site), github())
    assert result.code == 1
    assert "go" not in result.outputs
    assert "::error::Le site n'a pas répondu avant la mise en ligne : rien n'est déployé." in (
        result.log
    )
    assert (
        "- **Le site n'a pas répondu à GitHub : rien n'est déployé automatiquement.** "
        "/healthz : aucune réponse valable en 3 essais (HTTP 503)."
    ) in result.summary
    assert "127.0.0.1" not in result.log + result.summary


def test_automatic_says_when_the_site_name_is_missing(step, site):
    """Ni DEPLOY_DOMAIN ni DEPLOY_HOST : GitHub donne « https:// » ; le motif est dit."""
    result = step("plan", automatic(site) | {"FILDEAU_SITE_URL": "https://"}, github())
    assert result.code == 1
    assert "Adresse du site absente ou invalide : secrets DEPLOY_DOMAIN ou DEPLOY_HOST" in (
        result.summary
    )


# --- Que faire : bouton ------------------------------------------------------------------------


def test_button_goes_on_when_the_site_does_not_answer(step, site):
    """Incident : le bouton doit pouvoir déployer un correctif ou revenir en arrière."""
    site.health_status = 503
    result = step("plan", button(site, "deploy"), github(head=NEWER, compare="identical"))
    assert result.code == 0, result.log
    assert result.outputs == {"action": "deploy", "sha": NEWER, "go": "true"}
    assert "::warning::Le site n'a pas répondu avant l'opération." in result.log
    assert "le bouton continue. /healthz : aucune réponse valable" in result.summary


def test_button_may_deploy_an_older_commit_of_main_in_maintenance(step, site):
    result = step(
        "plan", button(site, "deploy-maintenance", COMMIT), github(head=NEWER, compare="ahead")
    )
    assert result.code == 0, result.log
    assert result.outputs == {"action": "deploy-maintenance", "sha": COMMIT, "go": "true"}
    assert "### Dev partagé : deploy-maintenance (bouton)" in result.summary


def test_button_rollback_needs_no_commit(step, site):
    result = step("plan", button(site, "rollback"))
    assert result.code == 0, result.log
    assert result.outputs == {"action": "rollback", "go": "true"}
    assert result.gh_calls == []


@pytest.mark.parametrize("action", ["", "supprimer", "deploy rollback"])
def test_unknown_action_does_nothing(step, site, action):
    result = step("plan", button(site, action))
    assert result.code == 1
    assert "::error::Action inconnue : rien n'est fait." in result.log
    assert result.outputs == {} and result.gh_calls == []


def test_commit_must_be_a_full_commit(step, site):
    result = step("plan", button(site, "deploy", "a8ff5f5"), github())
    assert result.code == 1
    assert "::error::Commit attendu : 40 caractères hexadécimaux." in result.log


# --- Sur le serveur ----------------------------------------------------------------------------


def server_env(action: str, *, code: int = 0, output: str | None = None, digest: str = DIGEST):
    verb = "rollback" if action == "rollback" else "deploy"
    return {
        "ACTION": action,
        "DIGEST": digest,
        "DEPLOY_HOST": "serveur.exemple.test",
        "DEPLOY_KNOWN_HOSTS": "serveur.exemple.test ssh-ed25519 AAAAfictif",
        "DEPLOY_SSH_KEY": "clé-fictive",
        "REGISTRY_TOKEN": "jeton-fictif",
        "FAKE_SSH_CODE": str(code),
        "FAKE_SSH_OUTPUT": (
            output
            if output is not None
            else f"détail /srv/fildeau/state\nRESULT {verb} ok {DIGEST} backup=abc123 "
            "durations=pull=6,switch=10\n"
        ),
    }


def test_server_deploys_and_keeps_details_out_of_the_public_log(step, tmp_path):
    result = step("server", server_env("deploy"))
    assert result.code == 0, result.log
    assert result.ssh_calls == [f"deploy {DIGEST}"]
    assert result.outputs == {"digest": DIGEST}
    line = f"RESULT deploy ok {DIGEST} backup=abc123 durations=pull=6,switch=10"
    assert f"- Serveur : `{line}`" in result.summary
    assert result.log.strip() == line
    assert (tmp_path / "ssh-stdin").read_text(encoding="utf-8") == (
        "robot\njeton-fictif\nclé présente"
    )
    # Clé effacée après usage ; ni détail du serveur ni hôte dans le journal ou le résumé.
    assert not (tmp_path / "runner" / "ssh" / "key").exists()
    for secret in ("/srv/fildeau", "serveur.exemple.test", "clé-fictive", "jeton-fictif"):
        assert secret not in result.log + result.summary


@pytest.mark.parametrize(
    ("action", "command"),
    [("deploy-maintenance", f"deploy {DIGEST} --maintenance"), ("rollback", "rollback")],
)
def test_server_maintenance_and_rollback_are_explicit_commands(step, action, command):
    result = step("server", server_env(action, digest="" if action == "rollback" else DIGEST))
    assert result.code == 0, result.log
    assert result.ssh_calls == [command]
    assert result.outputs == {"digest": DIGEST}


@pytest.mark.parametrize("action", ["", "autre"])
def test_server_never_rolls_back_by_default(step, action):
    result = step("server", server_env(action))
    assert result.code == 1
    assert "::error::Action inconnue : rien n'est envoyé au serveur." in result.log
    assert result.ssh_calls == []


def test_server_needs_the_digest_to_deploy(step):
    result = step("server", server_env("deploy", digest=""))
    assert result.code == 1
    assert result.ssh_calls == []


def test_incompatible_migration_fails_the_run_with_a_clear_message(step):
    output = "RESULT deploy failed step=rehearsal durations=pull=6,backup=14\n"
    result = step("server", server_env("deploy", code=10, output=output))
    assert result.code == 1
    message = (
        "Migration incompatible avec la version en service (code 10) : rien n'a été "
        "déployé, l'ancienne version reste en service."
    )
    assert f"::error::{message}" in result.log
    assert f"- **{message}**" in result.summary
    assert "l'action `deploy-maintenance`" in result.summary
    assert "digest" not in result.outputs


@pytest.mark.parametrize(
    ("code", "output", "line"),
    [
        (7, "RESULT deploy failed step=migrate durations=\n", "RESULT deploy failed step=migrate"),
        (255, "", "Connexion SSH impossible (code 255)"),
        (2, "refusé : commande non autorisée\n", "refusé : commande non autorisée"),
    ],
)
def test_other_failures_stop_the_run(step, code, output, line):
    result = step("server", server_env("deploy", code=code, output=output))
    assert result.code == 1
    assert line in result.summary
    assert f"::error::Échec sur le serveur (code {code})" in result.log
    assert "digest" not in result.outputs
