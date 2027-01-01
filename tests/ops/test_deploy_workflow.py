"""Bouton et mise en ligne automatique (.github/workflows/deploy.yml, D-078, ADR-0005).

Les scripts des étapes « plan » (scripts/deploy_plan.sh, revue R7 de la spec 013) et
« server », de la route et des parcours de la préproduction (spec 013, contracts/ops-preprod.md)
sont lancés pour de vrai par bash, avec un faux gh, un faux ssh et un site simulé (aucun
réseau, aucun serveur réel) : qui déclenche quoi, sur quel commit, et ce que le run dit quand il
s'arrête. La forme du workflow (déclencheurs, conditions, droits) est vérifiée dans
test_compose_contract.py.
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
JOBS = {
    name: {step["id"]: step for step in job["steps"] if "id" in step}
    for name, job in WORKFLOW["jobs"].items()
}
STEPS = JOBS["deploy"]  # la production (dev partagé)
PREPROD = JOBS["preprod"]
PLAN_SCRIPT = ROOT / "scripts" / "deploy_plan.sh"
FILES_SCRIPT = ROOT / "scripts" / "deploy_files.sh"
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
# Verrou du serveur pris pendant les FAKE_SSH_LOCKED premiers appels (code 3).
with open(os.path.join(folder, "ssh-calls"), encoding="utf-8") as calls:
    if len(calls.readlines()) <= int(os.environ.get("FAKE_SSH_LOCKED", "0")):
        print("RESULT deploy failed step=deploy durations=")
        sys.exit(3)
sys.stdout.write(os.environ.get("FAKE_SSH_OUTPUT", ""))
sys.exit(int(os.environ.get("FAKE_SSH_CODE", "0")))
"""

# Faux sleep : note l'attente demandée, sans attendre.
FAKE_SLEEP = """#!/bin/sh
echo "$1" >> "$FAKE_DIR/sleeps"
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
    for name, script in (("gh", FAKE_GH), ("ssh", FAKE_SSH), ("sleep", FAKE_SLEEP)):
        (fakes / name).write_text(script, encoding="utf-8")
        (fakes / name).chmod(0o755)
    (tmp_path / "runner").mkdir()

    def read(name: str) -> str:
        return (tmp_path / name).read_text(encoding="utf-8")

    def execute(command: list, env: dict, gh: dict | None) -> Result:
        (tmp_path / "gh.json").write_text(json.dumps(gh or {}), encoding="utf-8")
        for name in ("output", "summary", "gh-calls", "ssh-calls"):
            (tmp_path / name).write_text("", encoding="utf-8")
        completed = subprocess.run(  # noqa: S603 : script du workflow, lu dans le dépôt
            command,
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

    class Runner:
        def __call__(self, step_id: str, env: dict, gh: dict | None = None, *, job="deploy"):
            """Une étape du workflow, comme GitHub la lance (shell bash par défaut)."""
            script = JOBS[job][step_id]["run"]
            return execute(
                [BASH, "--noprofile", "--norc", "-eo", "pipefail", "-c", script], env, gh
            )

        def script(
            self, args: list, env: dict, gh: dict | None = None, script: Path = PLAN_SCRIPT
        ) -> Result:
            """scripts/deploy_plan.sh (ou un autre) avec ces arguments."""
            return execute([BASH, str(script), *args], env, gh)

    return Runner()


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


def waits(tmp_path) -> list[str]:
    path = tmp_path / "sleeps"
    return path.read_text(encoding="utf-8").split() if path.exists() else []


@pytest.mark.parametrize("job", ["preprod", "deploy"])
def test_a_deploy_waits_for_the_lock_of_the_server(step, tmp_path, job):
    """D-874 : verrou pris, rien n'est fait ; nouvel essai toutes les 30 s."""
    result = step("server", {**server_env("deploy"), "FAKE_SSH_LOCKED": "3"}, job=job)
    assert result.code == 0, result.log
    assert result.ssh_calls == [f"deploy {DIGEST}"] * 4
    assert waits(tmp_path) == ["30"] * 3
    assert result.outputs == {"digest": DIGEST}
    assert not (tmp_path / "runner" / "ssh" / "key").exists()


def test_a_deploy_stops_waiting_after_ten_minutes(step, tmp_path):
    result = step("server", {**server_env("deploy"), "FAKE_SSH_LOCKED": "99"})
    assert result.code == 1
    assert len(result.ssh_calls) == 20
    assert sum(map(int, waits(tmp_path))) <= 600
    assert "(code 3) : rien n'a été fait" in result.summary
    assert "digest" not in result.outputs


def test_a_rollback_never_waits_for_the_lock(step, tmp_path):
    """Après l'attente, « la version précédente » pourrait en être une autre."""
    result = step("server", {**server_env("rollback", digest=""), "FAKE_SSH_LOCKED": "1"})
    assert result.code == 1
    assert result.ssh_calls == ["rollback"]
    assert waits(tmp_path) == []
    assert "(code 3) : rien n'a été fait" in result.summary


# --- Fichiers d'exploitation du serveur (D-877) --------------------------------------------------


def test_the_files_of_the_server_are_read_in_the_result(step):
    output = f"RESULT deploy ok {DIGEST} backup=abc files={COMMIT} durations=pull=6\n"
    result = step("server", server_env("deploy", output=output))
    assert result.outputs == {"digest": DIGEST, "files": COMMIT}


@pytest.mark.parametrize(
    ("installed", "trees", "said"),
    [
        (COMMIT, {COMMIT: "arbre-1", NEWER: "arbre-1"}, "à jour."),
        (COMMIT, {COMMIT: "arbre-1", NEWER: "arbre-2"}, "pas à jour (`cccccccc`)."),
        (COMMIT, {NEWER: "arbre-2"}, "comparaison impossible."),
        ("", {}, "version inconnue."),
    ],
)
def test_old_files_on_the_server_are_said_never_blocking(step, installed, trees, said):
    gh = {f"git/trees/{commit}": tree for commit, tree in trees.items()}
    result = step.script([], {"INSTALLED": installed, "VERSION": NEWER}, gh, script=FILES_SCRIPT)
    assert result.code == 0, result.log
    assert said in result.summary
    assert ("::warning::" in result.log) == (said != "à jour.")


def test_both_jobs_compare_the_files_without_blocking():
    for job in ("preprod", "deploy"):
        steps = WORKFLOW["jobs"][job]["steps"]
        (found,) = [s for s in steps if "deploy_files.sh" in s.get("run", "")]
        assert found["continue-on-error"] is True
        assert found["if"].startswith("steps.server.outcome == 'success'")


# --- Que faire, avant la préproduction (spec 013, revue R3 et R7) -----------------------------


def test_both_jobs_run_the_same_plan_with_their_stage():
    """Une seule règle « commit de main, CI verte » avant les deux étapes (revue, R7)."""
    assert STEPS["plan"]["run"].strip() == "bash scripts/deploy_plan.sh --stage production"
    assert PREPROD["plan"]["run"].strip() == "bash scripts/deploy_plan.sh --stage preprod"
    assert PREPROD["plan"]["env"] == STEPS["plan"]["env"]


def test_preprod_tries_the_head_of_main_after_its_ci(step, site):
    result = step("plan", automatic(site), github(), job="preprod")
    assert result.code == 0, result.log
    assert result.outputs == {"action": "deploy", "sha": COMMIT, "go": "true"}
    assert "### Préproduction : deploy (automatique, après la CI de main)" in result.summary
    assert f"- Commit : `{COMMIT}`, sur main, CI Success vert." in result.summary
    # La version lue est celle de la production, par la sonde publique (revue, R3).
    assert f"- Version en production : `{VERSION_OLD}`." in result.summary
    assert "127.0.0.1" not in result.log + result.summary


def test_preprod_is_left_alone_for_a_version_already_in_production(step, site):
    """Relance de la même version : rien n'est essayé ni mis en ligne (spec, US1, scénario 6)."""
    site.version = COMMIT
    result = step("plan", automatic(site), github(), job="preprod")
    assert result.code == 0, result.log
    assert result.outputs == {"action": "deploy", "sha": COMMIT, "go": "false"}
    assert (
        "- **Rien à faire** : cette version est déjà en production ; la préproduction n'est "
        "pas touchée."
    ) in result.summary


def test_preprod_never_tries_an_older_version(step, site):
    result = step("plan", automatic(site), github(head=NEWER, compare="ahead"), job="preprod")
    assert result.code == 0, result.log
    assert result.outputs == {"action": "deploy", "go": "false"}
    assert f"- **Rien à faire** : main a avancé (`{NEWER}`)" in result.summary
    assert site.requests == []


@pytest.mark.parametrize(
    ("answers", "message"),
    [
        (github(ci="failure"), "CI Success n'est pas vert pour ce commit (failure)."),
        (github(ci="absent"), "CI Success n'est pas vert pour ce commit (absent)."),
        (github(compare="behind"), "Ce commit n'est pas sur main."),
    ],
)
def test_preprod_keeps_the_checks_of_today(step, site, answers, message):
    result = step("plan", automatic(site), answers, job="preprod")
    assert result.code == 1
    assert f"::error::{message}" in result.log
    assert "go" not in result.outputs


def test_preprod_tries_nothing_automatically_when_the_site_is_silent(step, site):
    site.health_status = 503
    result = step("plan", automatic(site), github(), job="preprod")
    assert result.code == 1
    assert "go" not in result.outputs
    assert "::error::Le site n'a pas répondu avant la mise en ligne : rien n'est déployé." in (
        result.log
    )


def test_button_on_preprod_goes_on_when_the_site_is_silent(step, site):
    site.health_status = 503
    result = step("plan", button(site, "deploy"), github(head=NEWER), job="preprod")
    assert result.code == 0, result.log
    assert result.outputs == {"action": "deploy", "sha": NEWER, "go": "true"}
    assert (
        "- Version en production : inconnue, le site n'a pas répondu à GitHub ; le bouton continue."
    ) in result.summary


@pytest.mark.parametrize(
    "args",
    [[], ["--stage"], ["--stage", "test"], ["--stage", "preprod", "en-plus"], ["preprod"]],
)
def test_plan_needs_its_stage(step, site, args):
    result = step.script(args, automatic(site), github())
    assert result.code == 1
    assert (
        "::error::Étape attendue : --stage production ou --stage preprod ; rien n'est fait."
    ) in result.log
    assert result.outputs == {}
    assert result.gh_calls == [] and site.requests == []


# --- Route : préproduction, puis production (contracts/ops-preprod.md, data-model « Route ») --


def route(event="workflow_run", action="", target="", enabled=None) -> dict:
    env = {"EVENT": event, "INPUT_ACTION": action, "INPUT_TARGET": target}
    if enabled is not None:  # variable du dépôt absente : GitHub passe une valeur vide
        env["PREPROD_ENABLED"] = enabled
    return env


def test_route_without_the_variable_is_today_path(step):
    """Contrat R9 (b) : sans PREPROD_ENABLED, la production seule, comme avant le lot T4."""
    result = step("route", route(), job="route")
    assert result.code == 0, result.log
    assert result.outputs == {"preprod": "false", "production": "true"}
    assert "### Route : deploy, production seule" in result.summary
    assert "- Préproduction : non activée." in result.summary


@pytest.mark.parametrize("value", ["", "false"])
def test_empty_or_false_keeps_preprod_off(step, value):
    result = step("route", route(enabled=value), job="route")
    assert result.code == 0, result.log
    assert result.outputs == {"preprod": "false", "production": "true"}


@pytest.mark.parametrize("value", ["True", "TRUE", "1", "oui", " true", "true ", "ture"])
@pytest.mark.parametrize("event", ["workflow_run", "workflow_dispatch"])
def test_any_other_value_is_refused(step, value, event):
    """Une faute de frappe ne fait pas passer une version en production sans ses essais
    (revue de sécurité du lot T4) : rien n'est fait, même pour la mise en ligne automatique."""
    result = step("route", route(event, "deploy", "production", value), job="route")
    assert result.code == 1
    assert (
        "::error::Valeur de PREPROD_ENABLED non reconnue (true ou false attendu) : rien n'est fait."
    ) in result.log
    assert "- **Valeur de PREPROD_ENABLED non reconnue" in result.summary
    assert result.outputs == {}


@pytest.mark.parametrize(
    ("event", "action", "target", "steps"),
    [
        ("workflow_run", "", "", ("true", "true")),
        # Automatique : deploy vers la production, quelles que soient les entrées.
        ("workflow_run", "rollback", "preprod", ("true", "true")),
        ("workflow_dispatch", "deploy", "production", ("true", "true")),
        ("workflow_dispatch", "deploy-maintenance", "production", ("true", "true")),
        ("workflow_dispatch", "deploy", "", ("true", "true")),
        # Retour arrière de la production : directement, pour réparer au plus vite.
        ("workflow_dispatch", "rollback", "production", ("false", "true")),
        ("workflow_dispatch", "deploy", "preprod", ("true", "false")),
        ("workflow_dispatch", "deploy-maintenance", "preprod", ("true", "false")),
        ("workflow_dispatch", "rollback", "preprod", ("true", "false")),
    ],
)
def test_route_with_preprod_on(step, event, action, target, steps):
    result = step("route", route(event, action, target, "true"), job="route")
    assert result.code == 0, result.log
    assert result.outputs == {"preprod": steps[0], "production": steps[1]}
    assert "non activée" not in result.summary


def test_route_says_both_steps(step):
    result = step("route", route(enabled="true"), job="route")
    assert (
        "### Route : deploy, préproduction (déploiement, parcours essentiels), puis production"
    ) in result.summary


@pytest.mark.parametrize("action", ["deploy", "deploy-maintenance", "rollback"])
def test_button_goes_straight_to_production_while_preprod_is_off(step, action):
    result = step("route", route("workflow_dispatch", action, "production"), job="route")
    assert result.code == 0, result.log
    assert result.outputs == {"preprod": "false", "production": "true"}


@pytest.mark.parametrize("enabled", [None, "", "false"])
@pytest.mark.parametrize("action", ["deploy", "deploy-maintenance", "rollback"])
def test_preprod_target_is_refused_while_preprod_is_off(step, action, enabled):
    result = step("route", route("workflow_dispatch", action, "preprod", enabled), job="route")
    assert result.code == 1
    assert (
        "::error::Préproduction non activée (variable PREPROD_ENABLED du dépôt) : rien n'est fait."
    ) in result.log
    assert "- **Préproduction non activée : rien n'est fait.**" in result.summary
    assert result.outputs == {}


@pytest.mark.parametrize(
    ("action", "target", "message"),
    [
        ("", "production", "Action inconnue : rien n'est fait."),
        ("supprimer", "preprod", "Action inconnue : rien n'est fait."),
        ("deploy rollback", "production", "Action inconnue : rien n'est fait."),
        ("deploy", "staging", "Cible inconnue : rien n'est fait."),
        ("rollback", "preprod production", "Cible inconnue : rien n'est fait."),
    ],
)
def test_route_refuses_unknown_inputs(step, action, target, message):
    result = step("route", route("workflow_dispatch", action, target, "true"), job="route")
    assert result.code == 1
    assert f"::error::{message}" in result.log
    assert result.outputs == {}


# --- Préproduction : parcours essentiels, puis feu vert de la production ----------------------

CHECK_OK = "détail /srv/fildeau-preprod/state\nRESULT check ok steps=20 durations=check=41\n"


def check_env(action: str = "deploy", *, code: int = 0, output: str = CHECK_OK) -> dict:
    return {
        "ACTION": action,
        "DEPLOY_HOST": "serveur.exemple.test",
        "DEPLOY_KNOWN_HOSTS": "serveur.exemple.test ssh-ed25519 AAAAfictif",
        "DEPLOY_SSH_KEY": "clé-fictive-preprod",
        "FAKE_SSH_CODE": str(code),
        "FAKE_SSH_OUTPUT": output,
    }


def test_preprod_passes_only_after_its_journeys(step, tmp_path):
    result = step("check", check_env(), job="preprod")
    assert result.code == 0, result.log
    assert result.ssh_calls == ["check"]
    assert result.outputs == {"passed": "true"}
    line = "RESULT check ok steps=20 durations=check=41"
    assert f"- Parcours essentiels : `{line}`" in result.summary
    assert result.log.strip() == line
    # Rien sur l'entrée standard (check ne lit rien) ; clé effacée après usage.
    assert (tmp_path / "ssh-stdin").read_text(encoding="utf-8") == "clé présente"
    assert not (tmp_path / "runner" / "ssh" / "key").exists()
    for secret in ("/srv/fildeau", "serveur.exemple.test", "clé-fictive-preprod"):
        assert secret not in result.log + result.summary


@pytest.mark.parametrize(
    ("code", "output", "line"),
    [
        (
            14,
            "RESULT check failed step=bureau:ecriture status=500 durations=check=12\n",
            "`RESULT check failed step=bureau:ecriture status=500 durations=check=12`",
        ),
        (14, "RESULT check failed step=inconnue durations=check=3\n", "step=inconnue"),
        (2, "RESULT check failed step=comptes durations=-\n", "step=comptes"),
        (2, "refusé : commande non autorisée\n", "`refusé : commande non autorisée`"),
        (255, "", "Connexion SSH impossible (code 255)"),
        (0, "", "Aucune ligne RESULT (code 0)"),
        (0, "RESULT check failed step=direction:code status=refuse durations=\n", "status=refuse"),
    ],
)
def test_preprod_fails_when_its_journeys_fail(step, code, output, line):
    result = step("check", check_env(code=code, output=output), job="preprod")
    assert result.code == 1
    assert line in result.summary
    assert f"::error::Parcours essentiels en échec (code {code})" in result.log
    assert "passed" not in result.outputs


def test_journeys_wait_for_the_lock_of_the_server(step, tmp_path):
    result = step("check", {**check_env(), "FAKE_SSH_LOCKED": "2"}, job="preprod")
    assert result.code == 0, result.log
    assert result.ssh_calls == ["check"] * 3
    assert waits(tmp_path) == ["30"] * 2
    assert result.outputs == {"passed": "true"}


def test_no_journeys_after_a_rollback(step):
    result = step("check", check_env("rollback"), job="preprod")
    assert result.code == 0, result.log
    assert result.ssh_calls == []
    assert result.outputs == {"passed": "true"}
    assert "- Parcours essentiels : non lancés après un retour arrière." in result.summary


@pytest.mark.parametrize(("production", "said"), [("true", True), ("false", False), ("", False)])
def test_failed_preprod_says_production_was_not_tried(step, production, said):
    result = step("not-tried", {"PRODUCTION": production}, job="preprod")
    assert result.code == 0, result.log
    assert ("- **Production : non essayée**, la préproduction a échoué." in result.summary) is said


# --- Production après la préproduction : la même image ----------------------------------------


def test_production_takes_the_image_tried_in_preprod(step):
    result = step("same-image", {"DIGEST": DIGEST, "TRIED": DIGEST})
    assert result.code == 0, result.log
    assert f"- Même image que celle essayée en préproduction : `{DIGEST}`." in result.summary


@pytest.mark.parametrize("tried", ["sha256:" + "f" * 64, ""])
def test_production_refuses_another_image(step, tried):
    result = step("same-image", {"DIGEST": DIGEST, "TRIED": tried})
    assert result.code == 1
    assert (
        "::error::Image différente de celle essayée en préproduction : rien n'est déployé."
    ) in result.log
    assert "- **Image différente de celle essayée en préproduction" in result.summary
