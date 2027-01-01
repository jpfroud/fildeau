"""Répartition des essais en parties par la CI (tests/parts.py, D-873) : aucun fichier oublié, aucun
essai joué deux fois, et un gate qui exige chaque partie et la couverture réunie."""

import argparse
import re
from pathlib import Path

import pytest
import yaml

from scripts.check_ci_gate import verify
from tests import parts

ROOT = Path(__file__).resolve().parents[1]
CI = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
FILES = {path for path in (ROOT / "tests").rglob("test_*.py") if "starter" not in path.parts}
BROWSER = {path for path in FILES if "e2e" in path.parts}
JOBS = {"unit-integration": FILES - BROWSER, "e2e": BROWSER}


def pytest_command(job: str) -> str:
    (run,) = [step["run"] for step in CI["jobs"][job]["steps"] if "pytest" in step.get("run", "")]
    return " ".join(run.split())


@pytest.mark.parametrize("job", JOBS)
def test_every_file_is_in_one_part_and_ci_runs_them_all(job):
    files = JOBS[job]
    assert len(files) > 50
    (total,) = re.findall(r'--part "\$PART/(\d+)"', pytest_command(job))
    found = parts.split(files, int(total))
    assert set().union(*found) == files
    assert sum(len(part) for part in found) == len(files)
    # La CI lance bien chaque partie, et un échec n'arrête pas les autres.
    strategy = CI["jobs"][job]["strategy"]
    assert strategy["matrix"]["part"] == list(range(1, int(total) + 1))
    assert strategy["fail-fast"] is False
    (step,) = [s for s in CI["jobs"][job]["steps"] if "pytest" in s.get("run", "")]
    assert step["env"]["PART"] == "${{ matrix.part }}"
    # Parties équilibrées : aucune ne porte plus de la moitié du tout.
    sizes = [sum(path.stat().st_size for path in part) for part in found]
    assert max(sizes) < sum(sizes) / 2


def test_the_same_files_always_give_the_same_parts():
    assert parts.split(sorted(FILES), 3) == parts.split(sorted(FILES, reverse=True), 3)


def test_the_two_jobs_cover_every_test():
    assert '-m "not e2e"' in pytest_command("unit-integration")
    assert "-m e2e" in pytest_command("e2e")
    for job in JOBS:
        assert not {"-k", "--ignore", "--deselect"} & set(pytest_command(job).split())


@pytest.mark.parametrize("value", ["0/3", "4/3", "1", "a/3", "1/0", "-1/3", ""])
def test_an_unknown_part_is_refused(value):
    with pytest.raises(argparse.ArgumentTypeError):
        parts.parse(value)
    assert parts.parse("2/3") == (2, 3)


def test_the_gate_requires_every_job_and_the_total_coverage():
    gate = CI["jobs"]["ci-success"]
    assert gate["name"] == "CI Success"  # nom exigé par la protection de main
    command = next(s["run"] for s in gate["steps"] if "check_ci_gate.py" in s.get("run", ""))
    required = command.split("--required", 1)[1].split()
    assert set(required) == set(gate["needs"]) == set(CI["jobs"]) - {"ci-success"}
    # Une partie rouge, annulée ou absente : GitHub rend un seul résultat pour les trois.
    good = {name: {"result": "success"} for name in required}
    assert verify(required, good) == []
    for job in ("unit-integration", "coverage", "e2e"):
        for result in ("failure", "cancelled", "skipped"):
            assert verify(required, {**good, job: {"result": result}})


def test_coverage_joins_every_part_and_keeps_its_threshold():
    (total,) = re.findall(r'--part "\$PART/(\d+)"', pytest_command("unit-integration"))
    job = CI["jobs"]["coverage"]
    assert job["needs"] == "unit-integration"
    run = next(s["run"] for s in job["steps"] if "coverage combine" in s.get("run", ""))
    for number in range(1, int(total) + 1):
        assert f"couverture/couverture-{number}/couverture-partie" in run
    # Sans option : le seuil est celui de pyproject.toml.
    assert run.strip().splitlines()[-1].strip() == "uv run coverage report"
    assert re.search(
        r"^fail_under = 85$", (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.MULTILINE
    )


def test_every_postgres_is_the_same_image():
    """Base locale, serveur et CI : la même image, au digest près. Dependabot ne suit que les
    fichiers Compose ; sans ce contrôle, les essais tourneraient sur une autre base."""
    names = ("compose.yaml", "deploy/compose.yaml", ".github/workflows/ci.yml")
    images = {
        name: re.findall(r"image: (postgres:\S+)", (ROOT / name).read_text(encoding="utf-8"))
        for name in names
    }
    assert all(images.values()), images
    every = {image for found in images.values() for image in found}
    assert len(every) == 1, images
    assert re.fullmatch(r"postgres:[\w.-]+@sha256:[0-9a-f]{64}", every.pop())
