# Research — V1 (phase 0)

Recherches du 11.12.2026 (PyPI, Docker Hub, GitHub, Public Suffix List consultés ce jour-là). Format : décision, raison, alternatives écartées.

## R1. Versions

- **Décision** : Python 3.14 (`python:3.14-slim-trixie`, 3.14.11 ; image d'exécution distroless Debian 13 depuis T112), Django **5.2.20** (LTS, support jusqu'en avril 2028), PostgreSQL **18** (18.7), Caddy **2.11** (2.11.9), psycopg 3.3, gunicorn 27, django-axes 9.1 (compatible Django 5.2), whitenoise 6.12, uv pour le verrouillage. Images épinglées par digest, mises à jour par Dependabot.
- **Raison** : Django 5.2.20 déclare Python 3.10 à 3.14 ; PostgreSQL 18 a un an de correctifs alors que 19.0 vient de sortir ; versions LTS ou stables maintenues (constitution V).
- **Alternatives** : Django 6.1 (plus récent mais support court, la LTS suivante 6.2 est attendue en 2027 : migration prévue au backlog) ; Python 3.15 (non déclaré par Django 5.2) ; PostgreSQL 19.0 (trop récent pour des données durables).

## R2. Authentification, blocage et sessions

- **Décision** : comptes Django avec modèle `User` personnalisé dès la première migration ; Argon2 ; validateurs de mot de passe (12 caractères min.) ; django-axes (5 échecs, 15 min, couple compte + adresse d'origine, remise à zéro après succès) ; sessions en base, 7 jours glissants et plafond absolu de 30 jours (middleware) ; changement de mot de passe imposé à la première connexion ; pas d'e-mail en V1.
- **Raison** : CA-12 et ASVS 5.0 (chapitres V6 et V7 : délais de session fixés par une décision documentée selon le risque) ; un blocage par compte seul permettrait à un tiers de bloquer un utilisateur.
- **Alternatives** : blocage par compte seul (déni de service facile) ; reconnexion quotidienne (friction forte pour les techniciens) ; authentification déléguée (aucun annuaire chez le client).

## R3. Droits

- **Décision** : rôle sur le compte + politique déclarée sur chaque vue (décorateur) + filtrage des requêtes par objet ; test qui échoue si une route n'a pas de politique ; tests négatifs pour chaque écran sensible.
- **Raison** : constitution III et CA-4 ; un oubli de décorateur devient un échec de CI au lieu d'une fuite.
- **Alternatives** : permissions de modèle Django seules (pas de cloisonnement par objet) ; bibliothèque de permissions par objet (inutile pour trois rôles).

## R4. Interface

- **Décision** : pages rendues côté serveur, HTMX servi localement (pas de CDN, compatible avec une CSP stricte), CSS écrit à la main (contraste AA, cibles de 44 px), manifeste pour l'ajout à l'écran d'accueil. Version de HTMX choisie en L1 (4.0 vient de sortir).
- **Raison** : D-002 ; pas de chaîne JavaScript à maintenir.
- **Alternatives** : SPA (plus de pièces à maintenir), framework CSS (dépendance de plus pour peu d'écrans).
- **Version (L1, 12.12.2026, PyPI consulté ce jour-là)** : **HTMX 2.0.10**, fichier embarqué par **django-htmx 1.29.0** (5 août 2026, compatible Django 5.2) et servi par whitenoise : aucun téléchargement à part, mise à jour par Dependabot (`uv`). Configuration : `allowEval` et `allowScriptTags` désactivés, pas de style d'indicateur en ligne, aucun historique en `localStorage` (données personnelles) ; la CSP reste inchangée. HTMX n'est chargé que pour une personne connectée : la page de connexion reste sans script. Les suggestions sont des fragments rendus par le serveur ; sans JavaScript, le formulaire fonctionne encore (reprise par nom exact, D-023). **Alternatives** : HTMX 4.0 (aussi embarqué, mais trop récent pour des données durables ; à réévaluer), petit script maison (combobox à maintenir et à tester), `<datalist>` natif (tout le répertoire dans chaque page, pas de choix dépendants comme les logements d'un immeuble). Pillow **13.0.0** pour contrôler les images (D-026).

## R5. Fichiers statiques et en-têtes

- **Décision** : whitenoise dans l'image (statiques collectés à la construction) ; en-têtes de sécurité posés par Django (HSTS, CSP par un petit middleware, X-Frame-Options, Referrer-Policy, Permissions-Policy) ; Caddy termine TLS et transmet `X-Forwarded-Proto`.
- **Raison** : l'image reste autonome et testable seule (smoke test) ; Django 5.2 n'a pas de CSP intégrée, un middleware de quelques lignes évite une dépendance.
- **Alternatives** : statiques servis par Caddy depuis un volume (couplage entre conteneurs), django-csp (dépendance de plus).

## R6. HTTPS et nom d'hôte (D-010)

- **Constat** : la Public Suffix List contient `*.hosting.ovh.net` et `*.webpaas.ovh.net`, mais **pas** le domaine des VPS : tous les VPS OVH partagent la limite Let's Encrypt de `ovh.net` (50 nouveaux certificats par semaine). Les renouvellements en sont exemptés.
- **Décision** : Caddy avec HTTPS automatique sur le nom OVH ; essai au premier déploiement ; en cas de refus pour limite, repli sur un sous-domaine du domaine du client (D-010), qui demande une action DNS hors de l'agent.
- **Alternatives** : service DNS dynamique listé dans la PSL (compte à créer, accord nécessaire) ; certificat d'adresse IP (adresse visible pour les utilisateurs, peu pratique).

## R7. Image, registre et déploiement

- **Décision** : image unique construite et scannée dans le job `build` ; poussée sur GHCR seulement depuis `main`, avec attestation de provenance ; déploiement par digest via un workflow manuel qui vérifie `CI Success` du commit et l'attestation, puis appelle une commande forcée SSH sur le VPS ; jeton éphémère du workflow transmis pour tirer l'image.
- **Raison** : D-005 (le déploiement refuse une version dont la CI n'est pas verte), constitution V (même artefact) ; les paquets GHCR sont privés à leur création, et aucune clé permanente de registre ne reste sur le serveur.
- **Alternatives** : construire sur le serveur (artefact non testé) ; `docker save` copié par SSH (digest de registre perdu) ; webhook entrant sur le serveur (surface exposée).

## R8. Durabilité des données

- **Décision** : montages de répertoires de l'hôte pour PostgreSQL, fichiers et état Caddy ; restic local chiffré (externe avant données réelles, D-009) ; dump PostgreSQL au format personnalisé en flux ; manifeste d'empreintes (comptes par table, SHA-256 des fichiers) dans chaque instantané ; test de restauration hebdomadaire sur une base temporaire ; sauvegarde + répétition des migrations avant chaque déploiement ; garde-fous dans Django (commandes surchargées) et dans les scripts.
- **Raison** : constitution VI, CA-10, CA-11 ; contrôles par comptages et empreintes, sans lire les données réelles (AGENTS.md).
- **Alternatives** : volumes nommés Docker (supprimés par `down -v`) ; instantanés de l'hébergeur seuls (même fournisseur, pas granulaires) ; pgBackRest (disproportionné pour une base de cette taille).

## R9. Garde-fous contre la remise à zéro

- **Décision** : variable `FILDEAU_DATA_PROTECTED=1` + fichier marqueur sur le serveur ; surcharges des commandes `flush` et `migrate` (refus d'une migration arrière), `seed_demo` refusée ; enveloppe `fildeau compose` qui refuse `down -v` et les purges de volumes ; test CI des migrations destructives avec liste d'exceptions approuvées.
- **Raison** : FR-018, FR-019 ; défense en profondeur (même une commande tapée à la main ne peut pas effacer des montages hôte).
- **Alternatives** : séparer un utilisateur PostgreSQL de migration et d'exécution (utile, reporté : complexité d'exploitation pour L0).

## R10. CI et sécurité de la chaîne

- **Décision** : jobs `quality`, `unit-integration`, `e2e`, `security`, `build`, gate `CI Success` ; actions épinglées par SHA (checkout v7.0.1, setup-uv v10.4.2, buildx v4.4.1, login v4.8.0, build-push v7.4.0, attest-build-provenance v4.2.2, upload-artifact v7.0.2) ; Trivy 0.77.0 (scan et SBOM SPDX) et Gitleaks 8.30 lancés depuis leurs images épinglées par digest ; Bandit comme SAST bloquant ; pip-audit ; Dependabot `uv`, `docker`, `docker-compose`, `github-actions`.
- **Mise à jour (11.12.2026, implémentation)** : `trivy-action` et `sbom-action` abandonnés au profit de l'image Trivy épinglée. `trivy-action` et Trivy ont été compromis en mars 2026, et l'action télécharge Trivy par étiquette de version, non par empreinte. `metadata-action` est inutile : l'étiquette `sha-<commit>` est écrite directement.
- **Raison** : contrat CI du dépôt ; CodeQL est gratuit en dépôt public mais son envoi de résultats échoue sur les PR à jeton en lecture seule (Dependabot) : il bloquerait les mises à jour. CodeQL pourra être ajouté hors gate.
- **Alternatives** : Semgrep (règles téléchargées à chaque run), CodeQL dans le gate (voir ci-dessus).

## R11. Tests de bout en bout

- **Décision** : Playwright (pytest-playwright) contre un serveur équivalent à la production (gunicorn, `DEBUG=0`, statiques collectés, PostgreSQL) en vue téléphone et bureau ; l'image elle-même est vérifiée par le smoke test du job `build`. Vérification automatique d'accessibilité (axe) à partir de L1, quand les premiers écrans métier existent.
- **Raison** : contrat CI (« artefact ou serveur équivalent ») sans transférer l'image entre jobs.
- **Alternatives** : E2E contre l'image (transfert d'artefact de plusieurs centaines de Mo à chaque run).
- **Accessibilité (L1, 12.12.2026)** : **axe-playwright-python 0.1.10** (30 novembre 2026, axe-core 4.14.1 embarqué, groupe de développement seulement) lancé par les parcours E2E sur chaque nouvel écran ; aucune violation « serious » ou « critical » admise.

## R12. Serveur

- **Décision** : durcissement par un script idempotent versionné (`deploy/server/bootstrap.sh`) : sshd par fichier `10-fildeau.conf`, ufw, unattended-upgrades avec redémarrage à 04:30, Docker depuis le dépôt officiel, utilisateur `deploy` à commande forcée ; restic depuis les paquets Ubuntu.
- **Raison** : reproductible et relisible ; pas de valeurs propres au serveur dans le dépôt.
- **Alternatives** : Ansible (outil de plus pour un seul serveur), configuration manuelle (non rejouable).
