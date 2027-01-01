"""Images de la base et de Caddy contrôlées chaque nuit, sans rien bloquer (D-878)."""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
NIGHT = yaml.safe_load((WORKFLOWS / "images-nuit.yml").read_text(encoding="utf-8"))
BASH = shutil.which("bash")

FAKE_DOCKER = """#!/bin/sh
for image; do :; done
echo "$image" >> "$FAKE_DIR/images"
[ -z "$FAKE_FAIL" ] || exit 1
echo "| CVE-1 | HIGH | openssl 1 | 2 |"
echo "| CVE-2 | HIGH | glibc 1 | aucun |"
"""


@pytest.mark.skipif(BASH is None, reason="bash absent")
@pytest.mark.parametrize("fails", ["", "1"])
def test_every_image_of_the_server_is_read(tmp_path, fails):
    (tmp_path / "docker").write_text(FAKE_DOCKER, encoding="utf-8")
    (tmp_path / "docker").chmod(0o755)
    step = NIGHT["jobs"]["images"]["steps"][-1]
    done = subprocess.run(  # noqa: S603 : script du workflow, lu dans le dépôt
        [BASH, "--noprofile", "--norc", "-eo", "pipefail", "-c", step["run"]],
        cwd=ROOT,
        env={
            "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
            "FAKE_DIR": str(tmp_path),
            "FAKE_FAIL": fails,
            "RUNNER_TEMP": str(tmp_path),
            "TRIVY_IMAGE": "trivy",
            "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    compose = (ROOT / "deploy" / "compose.yaml").read_text(encoding="utf-8")
    images = re.findall(r"^ +image: (\S+@sha256:\S+)$", compose, re.MULTILINE)
    assert len(images) == 2
    assert (tmp_path / "images").read_text().split() == images
    summary = (tmp_path / "summary").read_text(encoding="utf-8")
    if fails:
        assert summary.count("contrôle impossible") == 2
    else:
        assert summary.count("2 ligne(s) paquet × faille, dont 1 avec correctif") == 2
        assert done.stdout.count("::warning::") == 2


def test_the_night_blocks_nothing_and_uses_the_scanner_of_the_ci():
    ci = yaml.safe_load((WORKFLOWS / "ci.yml").read_text(encoding="utf-8"))
    assert NIGHT["env"]["TRIVY_IMAGE"] == ci["env"]["TRIVY_IMAGE"]
    assert set(NIGHT[True]) == {"schedule", "workflow_dispatch"}
    assert NIGHT["jobs"]["images"]["permissions"] == {"contents": "read"}
