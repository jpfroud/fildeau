# Fildeau

Application web de suivi des interventions : le bureau planifie, les techniciens saisissent leurs interventions sur le terrain, la direction suit l'activité.

- État et prochaines étapes : [`docs/plans/current.md`](docs/plans/current.md).
- Spécification de la version 1 : [`specs/001-v1-intervention-complete/`](specs/001-v1-intervention-complete/).
- Règles pour les agents : [`AGENTS.md`](AGENTS.md). Exploitation : [`docs/operations/runbook.md`](docs/operations/runbook.md).
- Projet créé avec AI Production Starter 0.2.1 (profil dans `starter.project.json`).

Dépôt public : aucune donnée réelle, aucun nom de client, aucun détail d'infrastructure (hôte, IP).

## Développer

Prérequis : Docker et [uv](https://docs.astral.sh/uv/) 0.13.14 ou plus récent (uv installe Python 3.14).

Base locale (PostgreSQL 18, données fictives seulement) :

```bash
docker compose up -d db
cp .env.example .env
```

Application avec des comptes fictifs (`direction.demo`, `bureau.demo`, `technicien.demo`) :

```bash
uv sync
uv run python manage.py migrate
uv run python manage.py seed_demo   # affiche le mot de passe, sauf si FILDEAU_DEMO_PASSWORD est défini
uv run python manage.py seed_demo_planning   # facultatif : planning du mois, passages signés et phrases types fictifs
uv run python manage.py runserver
```

### Commande rapide

Avant chaque commit. Les tests créent leur propre base et ne lisent pas `.env` :

```bash
uv run ruff check . && uv run ruff format --check .
FILDEAU_DB_USER=postgres FILDEAU_DB_PASSWORD=local-seulement uv run pytest -m "not e2e"
```

### Commande complète

Les mêmes contrôles que la CI (`.github/workflows/ci.yml`) :

```bash
uv run python manage.py check --fail-level WARNING
FILDEAU_DB_USER=postgres FILDEAU_DB_PASSWORD=local-seulement uv run pytest -m "not e2e" --cov
uv run bandit -c pyproject.toml -r apps config scripts/smoke_image.py -q
uv export --locked --all-groups --no-emit-project --format requirements.txt -q -o /tmp/requirements.txt
uv run pip-audit --strict --disable-pip --require-hashes -r /tmp/requirements.txt \
  $(python3 scripts/pip_audit_exceptions.py options .pip-audit-ignore.yaml)

# Parcours dans le navigateur : serveur lancé avec les comptes fictifs, puis
uv run playwright install chromium
E2E_BASE_URL=http://localhost:8000 E2E_REQUIRED=1 FILDEAU_DEMO_PASSWORD=<mot de passe des comptes fictifs> \
  uv run pytest -m e2e

# Image : construction puis test de fumée (base jetable, mode protégé)
docker build -t fildeau:local .
python3 scripts/smoke_image.py fildeau:local
```

Contrôles du socle : `python3 scripts/check_starter.py`, `python3 -m unittest discover -s tests/starter` et `node scripts/test_hook.cjs`. Sous Windows, les lancer avec `PYTHONUTF8=1`.
