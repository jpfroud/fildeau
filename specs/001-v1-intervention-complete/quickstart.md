# Quickstart — valider la V1 (L0 d'abord)

Guide de validation, pas de code. Commandes pour le poste de JP (Windows, PowerShell, Docker Desktop, uv) ; mêmes commandes en CI sous Linux.

## Prérequis

- Python 3.14 et uv installés (`uv python install 3.14`) ; Docker Desktop démarré.
- Aucune donnée réelle sur le poste : uniquement `seed_demo`.

## Poste local

```powershell
uv sync --locked
docker compose up -d db
uv run python manage.py migrate
uv run python manage.py seed_demo
uv run python manage.py runserver
```

Attendu : `http://127.0.0.1:8000/` redirige vers `/connexion/` ; les comptes fictifs affichés par `seed_demo` se connectent ; le compte Technicien reçoit « Accès refusé » sur `/comptes/`.

## Contrôles

| Commande | Vérifie |
|---|---|
| `uv run ruff format --check . ; uv run ruff check .` | Formatage et lint (contrôle rapide) |
| `uv run pytest -m "not e2e"` | Unitaires, intégration (PostgreSQL), droits, garde-fous, migrations, scripts |
| `uv run playwright install chromium ; uv run pytest -m e2e` | Parcours de connexion, blocage, mot de passe provisoire, gestion des comptes, en vue téléphone et bureau |
| `docker build -t fildeau:local .` puis `docker compose -f deploy/compose.yaml config` | Image et pile du serveur valides |

Contrôle complet = les jobs de `.github/workflows/ci.yml` ; le gate `CI Success` doit être vert sur la PR.

## Dev partagé (L0)

1. **HTTPS** : `https://<nom du serveur>/` (nom sur la fiche « Exploitation » du Drive) affiche la page de connexion ; `http://` redirige ; l'en-tête `Strict-Transport-Security` est présent.
2. **Déploiement** : GitHub → Actions → « Déployer sur le dev partagé » → `main`. Le run refuse un commit sans `CI Success` vert ; sinon il affiche `RESULT deploy ok …` et `/healthz` renvoie la version du commit.
3. **Sauvegarde** : `sudo -u deploy /srv/fildeau/bin/fildeau backup` affiche `RESULT backup ok …` ; `systemctl list-timers 'fildeau-*'` montre les deux timers.
4. **Restauration** : `sudo -u deploy /srv/fildeau/bin/fildeau restore-test` affiche `RESULT restore-test ok …` avec des comptages identiques au manifeste.
5. **Garde-fous** : `fildeau compose down -v` est refusé ; `docker compose exec app python manage.py flush` et `seed_demo` sont refusés avec un message en français.
6. **Durcissement** : connexion SSH par mot de passe refusée (`Permission denied (publickey)`), `sudo ufw status` n'ouvre que SSH, 80 et 443, `unattended-upgrades` actif.
7. **Premier compte** : JP crée le compte Direction avec `create_account` (mot de passe saisi dans son terminal) et se connecte.

## Livraisons suivantes

Chaque livraison ajoute ici ses scénarios de validation (L1 : saisir une demande en moins de 2 minutes ; L3 : traiter une intervention sur téléphone ; L4 : « À facturer » exact ; L5 : export et PDF), joués sur le dev partagé avec des données réelles par le bureau, jamais par l'agent.
