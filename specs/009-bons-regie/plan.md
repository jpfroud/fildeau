# Implementation Plan: Bons régie et demandes reçues

**Branch**: `f3-bons-regie` (lot F3 ; dossier `specs/009-bons-regie/`) | **Date**: 2026-12-18 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/009-bons-regie/spec.md`

## Summary

Une nouvelle application Django `intake` reçoit les bons des régies : dépôt d'un PDF ou d'une photo par le bureau (ordinateur ou téléphone), et relève d'une boîte e-mail dédiée toutes les 5 minutes par une tâche du serveur. Le texte des PDF est lu par pypdf dans un processus à part, limité, pour proposer la régie, la référence et l'adresse. Le bureau transforme chaque bon en demande (formulaire de la V1 prérempli), le rattache à une demande existante ou le classe sans suite. Le bon traité devient la pièce jointe « Bon de travail » de la demande (D-020). La relève s'active sur le serveur par JP (`fildeau intake-setup`), le mot de passe saisi sans écho ; l'application web ne le reçoit jamais.

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001)

**Primary Dependencies**: une seule nouvelle dépendance d'exécution : `pypdf` 7.3.1 (BSD-3-Clause, pur Python, py-pdf), déjà épinglée dans `uv.lock` avec ses empreintes et contrôlée par `pip-audit` comme outil de test ; elle passe des dépendances de développement à celles de l'application (D-170, [research.md](research.md) R1). IMAP et e-mails : bibliothèque standard (`imaplib`, `ssl`, `email`). Photos : Pillow et la chaîne des photos du terrain (`apps/interventions/photos.py`, D-038, D-065).

**Storage**: PostgreSQL 18 ; migration `intake/0001_initial` additive (trois `CreateModel`), compatible avec la version en service (D-071, `apps/core/migration_safety.py`). Fichiers sous `MEDIA_ROOT/bons-recus/<année>/<nom tiré au hasard>` (sauvegardés avec les pièces jointes).

**Testing**: pytest + pytest-django sur PostgreSQL éphémère (unitaires, intégration, concurrence par deux transactions réelles) ; boîte IMAP simulée en mémoire (aucun compte, aucun réseau) ; PDF fictifs produits par ReportLab dans les tests ; Playwright pour les parcours E2E (bureau 1280×800, téléphone 390×844, axe) ; passage de l'agent dans le navigateur sur une instance locale fictive (port 8793) ; tests d'exploitation (`tests/ops`) pour les nouvelles sous-commandes de `fildeau`.

**Target Platform**: serveur Linux (image distroless, conteneur en lecture seule) ; navigateurs de bureau et de téléphone récents ; boîte e-mail IMAP (port 993, TLS).

**Project Type**: application web serveur (rendu HTML, formulaires sans script obligatoire).

**Performance Goals**: dépôt d'un bon PDF d'une page (lecture comprise) en moins de 3 s sur l'instance locale ; page « Bons reçus » sous 2 s en « 4G lente » (D-042) ; relève de 50 e-mails en moins de 4 minutes ; la pastille du menu : une requête de comptage, seulement pour le bureau.

**Constraints**: CSP stricte inchangée (aucun style ni script en ligne ; PDF ouverts dans un nouvel onglet, jamais intégrés : `frame-ancestors 'none'`, `object-src 'none'`) ; aucun secret dans Git, l'application web, les journaux ou les adresses ; aucune modification de la boîte e-mail ; migration compatible (D-071) ; français simple ; aucun style partagé du look modifié (la partie C2 du look avance en parallèle).

**Scale/Scope**: quelques dizaines de bons par semaine ; 7 pages nouvelles (Bons reçus, dépôt, fiche, rattacher, classer sans suite, état de la relève, formulaire prérempli), 3 retouchées (menu, onglets, formulaire de demande) ; 3 sous-commandes du serveur ; 2 unités systemd.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principe | Vérification | État |
|---|---|---|
| I. Produit vérifiable | Critères Given/When/Then et SC mesurables ; choix faits sans attendre consignés en décisions proposées (D-170 à D-179) | OK |
| II. Simplicité et réversibilité | Monolithe : une app de plus, trois tables retirables ; pas de service permanent (minuteur systemd et conteneur éphémère, comme la purge et la sauvegarde) ; pas de file d'attente ; bibliothèque standard pour IMAP ; une seule dépendance déjà connue du dépôt | OK |
| III. Sécurité et confidentialité | Fichiers et e-mails traités comme non fiables (lecture isolée et bornée, type reconnu sur le contenu, noms tirés au hasard, photos réenregistrées) ; IMAP en lecture seule sur TLS vérifié ; mot de passe hors de l'application web ; corps des e-mails jamais gardé ; droits côté serveur et tests négatifs ; purge à 90 jours ; modèle de menaces mis à jour (TM-015 à TM-017) | OK |
| IV. Tests et CI | Tests de chaque règle, négatifs (rôles, fichiers piégés, en-têtes piégés, concurrence, rejeu de la relève), E2E avec axe ; inventaire des routes mis à jour ; aucun seuil abaissé | OK |
| V. Exploitation | Activation et panne décrites au runbook ; état visible dans l'application ; relève qui s'arrête seule sans configuration ; aucune intervention sur le serveur pendant les heures de travail n'est nécessaire (étape `files` sans redémarrage) | OK |

## Design

### Réception commune (`apps/intake/services.py`, `receive`)

Un seul chemin pour le dépôt et la relève : `receive(uploaded, *, source, actor=None, envelope=None, read_wait=…)`. `services.py` est le seul module qui écrit les bons et les expéditeurs retenus (réception, traitement, purge ; revue technique, R1).

1. Contrôle du fichier par `apps.core.uploads.check_file` (type reconnu sur le contenu : `%PDF-` ou JPEG, PNG, WebP par Pillow ; 20 Mo ; nom assaini). Pour un e-mail, une extension absente ou fausse est remplacée par celle du contenu reconnu (paramètre `fix_extension`, ajouté à `check_file`, faux par défaut) ; au dépôt, elle reste refusée comme en V1.
2. Photo : réduite et réenregistrée par `apps.interventions.photos.reduce` (JPEG de 2048 px au plus, sans métadonnées, plafonds par format, un décodage à la fois) ; jamais lue.
3. PDF : lu par `reading.read_pdf` (processus à part, ci-dessous), puis propositions (`proposals.propose`).
4. Fichier écrit sous un nom tiré au hasard (`bons-recus/<année>/<uuid>.<ext>`), puis la ligne et le journal dans une transaction ; si l'enregistrement échoue, le fichier est effacé (même règle que les pièces jointes). Un fichier resté sans ligne (processus tué entre les deux) est effacé par la purge de nuit après 2 jours (R5).
5. L'empreinte SHA-256 du contenu reçu (avant réduction d'une photo) sert aux doublons (D-176).

### Lecture des PDF dans un processus à part (`reading.py`, `pdftext.py`)

`read_pdf(data, *, timeout, wait)` lance `sys.executable -I -B apps/intake/pdftext.py` (Python isolé : ni variables `PYTHON*`, ni dossier courant, ni site de l'utilisateur), avec un environnement vide (`env={}` : ni clé Django, ni mot de passe de la base ou de la boîte), lui passe le PDF sur l'entrée standard et lit un JSON sur la sortie (`{"status": …, "pages": n, "text": …}`), avec un délai de 15 s au plus (`subprocess.run(timeout=…)`, processus tué au-delà). La sortie d'erreur part vers `/dev/null` et une sortie de plus de 1 Mo est refusée : les avertissements de pypdf ne peuvent pas remplir la mémoire du processus web (R8). Le script n'importe que pypdf et la bibliothèque standard ; avant de lire, il se limite lui-même (`resource.setrlimit`) : mémoire adressable 768 Mo, 10 s de processeur, aucun fichier écrit (`RLIMIT_FSIZE` à 0), pas de fichier `core`, `oom_score_adj` à 1000 ; il coupe la journalisation et les avertissements. Il abaisse aussi les plafonds de décompression de pypdf (`pypdf.overwrite_configuration(...)`, réglages `*_maximum_output_length` et voisins, 75 Mo par défaut, à 20 Mo ; aucun programme externe, `jbig2dec_binary=None`), lit au plus 5 pages, coupe le texte à 50 000 caractères et tente un mot de passe vide pour un PDF chiffré. Résultats : `found` (texte), `no_text` (scanné), `unreadable` (chiffré, cassé, trop lourd, délai dépassé, serveur occupé). Aucun échec n'empêche la réception (FR-009). Aucun `preexec_fn` (les fils de gunicorn) et aucun shell.

Tour de décodage : `apps.interventions.photos.decoding_turn` (rendu public, R2 ; un seul décodage lourd à la fois dans le conteneur, verrou partagé avec les conteneurs de la relève par le volume `/tmp`). Au dépôt, 30 s d'attente au plus et 20 s de lecture au plus pour tout l'envoi ; la relève, sans personne qui attend, patiente jusqu'à 90 s (R7).

### Propositions (`proposals.py`)

Entrée : texte lu (ou vide) et adresse de l'expéditeur. Sortie : régie (`Requester` de type régie) et sa provenance, référence, adresse (rue, numéro, NPA, localité) et immeuble connu.

- Régie, dans l'ordre (D-173) : expéditeur retenu (`SenderMemory`) ; régie de même adresse e-mail ; régie de même domaine, hors liste des messageries publiques ; nom normalisé d'une régie trouvé dans le texte normalisé (`apps.directory.normalize.text`), le plus long d'abord, 4 caractères au moins.
- Référence : expressions régulières après « bon de travail », « ordre de travail », « bon n° », « n° de bon », « référence », « réf. », « commande n° » ; jeton de 3 à 30 caractères avec au moins un chiffre.
- Adresse : une ligne « <type de voie> <nom> <numéro> » (rue, avenue, chemin, route, boulevard, place, quai…, abréviations comprises) suivie, sur la même ligne ou la suivante, d'un NPA à 4 chiffres et d'une localité. Les adresses proches des mots « immeuble », « adresse », « lieu », « objet », « concerne », « bâtiment », « logement » passent d'abord ; sinon la première qui n'est pas celle de la régie proposée. Immeuble connu : même clé que `Building.normalized_key` (`normalize.building_key`).
- Le texte n'est jamais enregistré (FR-013).
- Expressions régulières sans quantificateurs imbriqués, sur 50 000 caractères au plus : une analyse prend moins d'une seconde même sur un texte fabriqué (test, R12).

### Relève (`mailbox.py`, commande `intake_fetch`)

Configuration lue dans l'environnement du seul conteneur de la relève (`FILDEAU_INTAKE_IMAP_HOST`, `_PORT`, `_USER`, `_PASSWORD`), jamais dans les réglages Django.

0. Une seule relève à la fois : verrou consultatif de PostgreSQL (`pg_try_advisory_lock`) pris au début, sinon sortie « autre relève en cours ».
1. `IMAP4_SSL(host, port, ssl_context=ssl.create_default_context(), timeout=30)` ; `login` ; `select(folder, readonly=True)` (EXAMINE) ; UIDVALIDITY lu. Chaque réponse est contrôlée (`OK` attendu ; `NO` ou `BAD` deviennent un code de panne), pas seulement les exceptions (R10).
2. Nouveaux e-mails : `UID SEARCH UID <dernier+1>:*` (en écartant le dernier déjà vu que le serveur renvoie toujours) ; premier passage ou boîte recréée : `SINCE <aujourd'hui − 30 jours>`. 50 au plus, les plus anciens d'abord.
3. Pour chacun : taille (`RFC822.SIZE`) ; au-delà de 30 Mo, ligne « message trop grand » sans téléchargement ; sinon `BODY.PEEK[]` (aucun marqueur posé), lecture par l'analyseur historique (`email.parser.BytesParser(policy=compat32)`, research.md R4 ; en-têtes lus bruts par `raw_items()`, adresse de l'expéditeur lue avant le décodage du nom), 200 parties au plus parcourues.
4. Gardé : `From` (adresse en minuscules, nom affiché), `Subject`, `Date`, nettoyés (caractères de contrôle retirés, longueurs coupées) ; un en-tête mal encodé (jeu de caractères inconnu, octets invalides, en-tête mal formé) est gardé en texte brut nettoyé, sans erreur (R11). Clé du message = SHA-256 du `Message-ID`, sinon de UIDVALIDITY et UID. Pièces jointes : PDF et images, 10 au plus ; images de moins de 15 ko ignorées, comme les images intégrées au texte d'un e-mail (partie `multipart/related`) ; HEIC, types non lus et fichiers de plus de 20 Mo donnent la raison de la ligne sans fichier.
5. Chaque e-mail dans sa transaction : bons créés par `receive` ; contrainte unique (clé du message, empreinte) : un e-mail déjà reçu ne recrée rien, même avec deux relèves en même temps (FR-006). Le dernier UID est noté après chaque e-mail.
5 bis. E-mail en cours (R4) : avant sa lecture, son UID et le nombre d'essais sont notés et validés (`pending_uid`, `pending_tries`). Un e-mail illisible, ou que la boîte refuse alors qu'elle donne le suivant (début de celui-ci demandé pour le savoir), devient tout de suite une ligne « à lire dans la boîte des bons » et la même relève continue (D-553). Une erreur passagère (disque plein, base redémarrée, réseau) arrête la relève sans avancer : l'e-mail est relu au passage suivant. Un processus tué (délai, mémoire) laisse la note en place. Au troisième essai manqué sur le même e-mail, il devient une ligne « à lire dans la boîte des bons » (`unreadable_message`) et la relève passe au suivant : un e-mail piégé ne bloque jamais la boîte, une panne passagère ne fait jamais perdre un bon.
6. Plafond de 300 e-mails par jour (comptés dans la base) ; délai total de 200 s par passage.
7. `MailboxState` (ligne unique) : adresse, UIDVALIDITY, dernier UID, dernière relève, dernière réussite, panne (`auth`, `connection`, `certificate`, `limit`, `other`) et depuis quand. Journal du conteneur : nombres seulement, jamais d'expéditeur, d'objet ni de texte ; codes de sortie distincts pour systemd.

`intake_fetch --check` se connecte et ouvre la boîte en lecture seule, sans rien relever : c'est l'essai de `fildeau intake-setup`.

### Tâche du serveur (D-179, ADR-0006)

- `deploy/systemd/fildeau-intake.timer` : toutes les 5 minutes (`OnCalendar=*:0/5`, `RandomizedDelaySec=30`).
- `deploy/systemd/fildeau-intake.service` : `Type=oneshot`, `User=deploy`, `ConditionPathExists=/srv/fildeau/config/intake.env` (sans configuration, systemd ne lance rien), `ExecStart=/srv/fildeau/bin/fildeau intake-fetch`, `TimeoutStartSec=4min`. Un passage ne commence pas tant que le précédent tourne (unité `oneshot`).
- `fildeau intake-fetch` : lit `config/intake.env` et lance `docker compose run --rm --no-deps -T -e FILDEAU_INTAKE_IMAP_HOST … app python manage.py intake_fetch` avec la version en service ; les valeurs passent par l'environnement du processus `docker compose` (option `-e NOM` sans valeur, vérifiée avec Docker Compose 5.6), jamais dans ses arguments. Les noms des variables vivent dans `fildeau.py` (bibliothèque standard seulement) et dans la commande Django : un test compare les deux listes (R6).
- `fildeau intake-setup --address <adresse> --server <serveur IMAP> [--port 993]` : mot de passe saisi sans écho ; essai par `intake_fetch --check` ; enregistré (`config/intake.env`, 0600, compte deploy) seulement s'il marche ; puis une première relève. `fildeau intake-off` : retire `config/intake.env` (la relève s'arrête au passage suivant).
- `bootstrap.sh files` active le minuteur avec les autres. Aucune modification de `deploy/compose.yaml`.

### Traitement d'un bon (`services.py`, vues)

- **Créer la demande** : `GET /bons/<id>/creer-la-demande/` affiche le formulaire de la V1 par `interventions.views.request_form_page` (rendue publique, R3) avec `RequestForm(initial=…)` (régie, immeuble connu ou rue, numéro, NPA, localité, référence). Le gabarit `intake/create_request.html` étend `interventions/request_form.html` et remplit deux blocs neutres ajoutés à ce dernier (`form_intro` : le bloc « Bon reçu » ; `work_order_field` : le champ « Bon de travail », remplacé par le bon) : le gabarit des demandes ne connaît pas `intake`. « Autres documents » reste. `POST` : bon verrouillé (`select_for_update`) et encore à traiter, `interventions.services.submit_request`, puis, dans cet ordre, les écritures de la base seules (bon passé à « Demande créée », expéditeur retenu, journal), et seulement ensuite les fichiers : copie du bon en pièce jointe « Bon de travail » par `interventions.attachments.add_attachment` (non visible par le technicien ; contrôle déjà fait, `checked` repris de la ligne), autres documents par `add_all` ; le fichier du bon est effacé après la validation de la transaction (`transaction.on_commit`, une seule copie, FR-022). Une erreur après l'écriture d'un fichier l'efface (R5).
- **Rattacher** : liste des demandes visibles (même immeuble ou même régie d'abord, puis recherche par numéro, adresse, demandeur avec `tracking.searched`), choix et référence ; même verrou ; `add_attachment` puis `set_work_order_ref` (si une référence est saisie).
- **Classer sans suite** : motif obligatoire (200 caractères) ; **Remettre à traiter** : seulement depuis « sans suite ».
- Un bon déjà traité : message « Ce bon a déjà été traité (…) », rien n'est changé (FR-019).
- Fichier d'un bon : servi par la vue (bureau seulement, `no-store`, `nosniff`, type reconnu, nom assaini), jamais sous `/media/`.

### Conservation (D-177)

`IntakeConfig.purge_expired()` efface les bons « sans suite » classés depuis plus de 90 jours (lignes, puis fichiers après la transaction) et note le nombre au journal ; il efface aussi les fichiers de `bons-recus/` de plus de 2 jours qu'aucune ligne ne nomme (processus tué entre l'écriture du fichier et celle de la ligne, R5). La commande de nuit `purge_expired` (lancée avant la sauvegarde, `fildeau-backup.service`) appelle ce crochet de chaque application qui en a un : `apps.core` n'importe pas `apps.intake` (frontières, `tests/test_boundaries.py`).

### Menu et onglets (D-175)

- `apps/intake/context_processors.shell` : `nav_orders`, nombre de bons à traiter, calculé paresseusement, pour le bureau seulement.
- `base.html` : « Bons régie / Demandes » ouvre `intake:inbox` ; la pastille montre `nav_orders` (texte caché : « bons à traiter »).
- `apps/core/sections.py` : onglets de la rubrique « requests » : « Bons reçus », « Demandes », « À planifier », « Répertoire » ; onglet « Bons régie » dans « Paramètres » ; vues `intake:` rattachées à leur rubrique. `section_tabs` ajoute à l'onglet le nombre que fournit le contexte (`nav_orders`, `nav_to_plan`) : « Bons reçus (3) », « À planifier (5) ».

### Écrans (système de design de la partie C1)

- « Bons reçus » : titre et onglets de la rubrique, recherche, bouton « Déposer un bon » (et « Nouvelle demande » à côté) ; filtre segmenté « À traiter », « Traités », « Sans suite » ; rangées en cartes (`row-table`) : icône (PDF, photo, e-mail sans pièce jointe), régie proposée ou expéditeur, objet ou nom du fichier, date ; lieu proposé ; référence ; pastille d'état (`status--warn` à traiter, `status--ok` traité, `status--off` sans suite) et « Déjà reçu » ; chevron. Le doublon est calculé dans la requête de la liste (sous-requête), pas ligne par ligne (R9).
- Fiche : en-tête, cartes « Fichier » (photo affichée, PDF « Ouvrir le PDF » dans un nouvel onglet), « Provenance », « Proposé d'après le PDF » ; boutons « Créer la demande » (principal), « Rattacher à une demande », « Classer sans suite ».
- Dépôt : un champ fichiers (PDF ou photos, 10 au plus), consignes courtes ; au téléphone, l'appareil propose l'appareil photo ou la galerie.
- « Paramètres », « Bons régie » : carte d'état (non activée, active, en panne) et marche à suivre.
- Aucun style partagé n'est modifié ; s'il faut une règle de plus, elle va dans une section « Bons reçus (F3) » à la fin de `site.css`.

## Project Structure

### Documentation (this feature)

```text
specs/009-bons-regie/
├── spec.md
├── plan.md              # ce fichier
├── research.md          # R1 à R6 : bibliothèque, isolation, IMAP, e-mails, propositions, activation
├── data-model.md
├── quickstart.md
├── contracts/routes.md
├── checklists/requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
apps/intake/
├── apps.py                  # IntakeConfig : crochet purge_expired
├── models.py                # ReceivedOrder, SenderMemory, MailboxState
├── migrations/0001_initial.py
├── services.py              # seul à écrire les bons : recevoir, créer, rattacher, classer, remettre, purger
├── reading.py               # lance pdftext.py, isolé et borné
├── pdftext.py               # script autonome : pypdf seulement
├── proposals.py             # régie, référence, adresse
├── mailbox.py               # relève IMAP en lecture seule, lecture des e-mails ; seul à écrire MailboxState
├── forms.py, views.py, urls.py, context_processors.py
├── management/commands/intake_fetch.py
└── templates/intake/        # inbox, upload, detail, create_request, attach, dismiss, mailbox
apps/core/                   # uploads.check_file(fix_extension), sections, shell (onglets), purge_expired (crochets)
apps/core/templates/base.html            # lien et pastille du menu
apps/interventions/photos.py             # decoding_turn rendu public (R2)
apps/interventions/views.py              # request_form_page rendue publique (R3)
apps/interventions/templates/interventions/request_form.html   # blocs neutres form_intro et work_order_field (R3)
scripts/smoke_image.py                   # lecture d'un PDF par le lecteur isolé dans l'image (R13)
config/settings.py, config/urls.py       # app, processeur de contexte, routes
deploy/bin/fildeau.py                    # intake-setup, intake-fetch, intake-off
deploy/systemd/fildeau-intake.{service,timer}, deploy/server/bootstrap.sh
tests/intake/                # réception, lecture, propositions, relève, vues, droits, purge
tests/ops/test_intake.py     # sous-commandes du serveur
tests/e2e/test_intake.py     # parcours dépôt → demande ; téléphone
```

**Structure Decision**: nouvelle app `intake` en dernière couche (après `interventions`, comme `exports`) : elle lit `core`, `accounts`, `directory` et `interventions` ; aucune ne l'importe. Seuls `base.html` et `apps/core/sections.py` nomment ses routes (comme pour les autres rubriques).

## Rollout

1. Fusion et mise en ligne automatiques (D-078) : la migration crée trois tables (compatible, D-071) ; le dépôt manuel marche aussitôt ; la page « Bons régie » des Paramètres dit « pas activée ».
2. Activation par JP (runbook, « Relève des bons ») : créer la boîte ; étape `files` (nouvelles unités systemd et commande `fildeau`, sans redémarrage de service) ; `fildeau intake-setup` ; faire suivre les bons des régies.
3. Retour arrière : `fildeau intake-off` arrête la relève ; un retour à la version précédente laisse les trois tables (ignorées).

## Complexity Tracking

| Écart | Pourquoi | Alternative plus simple écartée |
|---|---|---|
| Processus à part pour lire les PDF | Un PDF piégé peut boucler ou demander beaucoup de mémoire ; dans le processus de gunicorn, il bloquerait un fil et pourrait faire tomber l'application | Lire dans le processus web avec les seules limites de pypdf : pas de borne de temps ni de mémoire sûre |
| Trois sous-commandes de `fildeau` | Le mot de passe ne doit passer que par le serveur, saisi sans écho et essayé avant d'être gardé (même modèle que `monitor-setup` et `offsite-setup`) | Variable dans `config/.env` à la main : mot de passe donné à tous les conteneurs de l'application, sans essai |

## Revue technique GStack (plan-eng-review, 18.12.2026)

Cible fixe : `specs/009-bons-regie/` (ce plan, avec `spec.md`, `research.md`, `data-model.md`, `contracts/routes.md`, `tasks.md`), branche `f3-bons-regie`, commit de base `6ac357b`. JP est indisponible : chaque recommandation est appliquée sans question (consigne du lot, transmise en argument de la revue : « pick the recommended option for every question yourself and record it, never ask the user ») ; chaque choix est consigné au « Decision ledger ». Les corrections acceptées sont déjà reportées dans les sections ci-dessus du plan (repères R1 à R14).

### Step 0 — Scope Challenge

- **Prérequis** : aucun document de conception ni plan CEO. D1 (offre `/office-hours`) : B) Skip, décidé automatiquement : le besoin, les critères et les choix sont fixés par le backlog (`docs/plans/backlog.md`, F3) et D-097 (`docs/project/decisions.md:112`). Revue standard.
- **Apprentissages** : `CROSS_PROJECT: false` ; appliqués : `qa-server-stale-code` (redémarrer l'instance locale après chaque modification Python pendant la QA) et `outside-voice-native-fallback-timeout` (voix extérieure probablement indisponible). Historique des chemins touchés : aucun retour arrière ; thème récurrent : mémoire du décodage des photos (D-065, revue de la PR 14), d'où la lecture des PDF dans le même tour de décodage.
- **Ce qui existe déjà** : contrôle des fichiers (`apps/core/uploads.py:113` `check_file`, `:151` `save_upload`) ; photos réduites sans métadonnées et un seul décodage à la fois (`apps/interventions/photos.py:244` `reduce`, `:70` sémaphore, `:217` tour de décodage) ; pièce jointe avec effacement du fichier en cas d'échec (`apps/interventions/attachments.py:42`, `:68`) ; création et référence d'une demande (`apps/interventions/services.py:207` `submit_request`, `:219` `set_work_order_ref`) ; formulaire de la V1 et sa page (`apps/interventions/views.py:44`, `:67`) ; recherche des demandes (`apps/interventions/tracking.py:106`) ; onglets et rubriques (`apps/core/sections.py:88`, `apps/core/templatetags/shell.py:19`) ; pastille paresseuse du bureau (`apps/interventions/context_processors.py:22`) ; purge de nuit avant la sauvegarde (`deploy/systemd/fildeau-backup.service:15`) ; saisie d'un secret sans écho et fichier privé (`deploy/bin/fildeau.py:275`, `:379`, modèle `:1445` `monitor_setup`) ; frontières vérifiées (`tests/test_boundaries.py:16`) ; journal (`apps/core/audit.py:10`) ; pypdf déjà verrouillée (`uv.lock:375`, `pyproject.toml:25`, groupe `dev`).
- **Minimum** : tout le contenu du backlog F3 est requis ; ajouts de la spec au-delà de sa lettre : « Remettre à traiter » (FR-018 : rattrape un classement par erreur avant l'effacement à 90 jours), bandeau de panne (FR-026) et nombres dans les onglets (D-175, conséquence du déplacement de la pastille). Aucune coupe proposée : chacun coûte quelques lignes et évite une perte ou une panne silencieuse.
- **Complexité** [estimé] : une app nouvelle de 12 modules (11 après R1), 7 gabarits, 3 modèles, 1 commande, 2 unités systemd, une quinzaine de fichiers retouchés : seuil franchi (8 fichiers, 2 classes) → D2.
- **D2 — structure** (question `plan-eng-review-structure`, préférence `AUTO_DECIDE`) : A) Original arrangement — `receiving.py` (réception) et `services.py` (traitement) écrivent tous deux les bons ; 12 modules. B) Smaller arrangement (recommended) — `receive` dans `services.py`, seul module qui écrit `ReceivedOrder` et `SenderMemory` ; `mailbox.py` seul à écrire `MailboxState` ; 11 modules. Pending remedies not decided here: R2–R14. Réponse : B, décidée automatiquement (R1).
- **Recherche** (Aside indisponible, `NEEDS_ASIDE` ; WebSearch, contenu non fiable, cité) :
  - lecture de PDF non fiables [Layer 2] : les avis de sécurité de pypdf de 2026 (épuisement de mémoire ou de processeur) recommandent tous un processus à part avec limites dures (`resource.setrlimit` ou limites du conteneur), un délai, une taille maximale et une version à jour ([Red Hat, CVE-2026-57204](https://access.redhat.com/security/cve/CVE-2026-57204), [CVE-2026-28351](https://radar.offseq.com/threat/cve-2026-28351-cwe-400-uncontrolled-resource-consu-1ca949cb), [Snyk](https://security.snyk.io/vuln/SNYK-PYTHON-PYPDF-21663371)) : c'est le plan (R2 de research.md) ; versions corrigées citées jusqu'à 6.21.2, la 7.3.1 épinglée est au-delà.
  - relève IMAP [Layer 1] : `EXAMINE` (lecture seule) puis `FETCH` ; UIDVALIDITY gardé avec les UID (boîte recréée = tout revoir) ; `BODY.PEEK[]` ; `imaplib` renvoie des réponses `NO`/`BAD` sans lever d'exception pour la plupart des commandes : chaque réponse doit être contrôlée ([imaplib, sources de Python 3.14](https://sources.debian.org/src/python3.14/3.14.3-3/Lib/imaplib.py), [PyMOTW imaplib](https://pymotw.com/3/imaplib/)) → R10.
  - Microsoft 365 [Layer 1] : authentification de base désactivée dans tous les locataires ; IMAP d'une application = OAuth 2.0 « client credentials », permission `IMAP.AccessAsApp`, consentement de l'administrateur et principal de service dans Exchange ([Microsoft Learn, OAuth IMAP](https://learn.microsoft.com/en-us/exchange/client-developer/legacy-protocols/how-to-authenticate-an-imap-pop-smtp-application-by-using-oauth), [dépréciation](https://learn.microsoft.com/en-us/exchange/clients-and-mobile-in-exchange-online/deprecation-of-basic-authentication-exchange-online)) : confirme research.md R6 et le report.
- **TODOS** : pas de `TODOS.md` ; le suivi du projet est `docs/plans/backlog.md` (ligne d'état du lot) et la section « Suites » de la spec.
- **Distribution** : aucun nouvel artefact ; même image. pypdf devient une dépendance d'exécution : le test de fumée de l'image ne la charge pas encore, ni le lecteur isolé (`python -I` dans l'image distroless en lecture seule) → R13. Nouvelles unités systemd par l'étape `files` existante.

**Reality rows**

| premise | claim | file:line receipt | verdict |
|---|---|---|---|
| P1 | Chaque requête est une transaction | `config/settings.py:123` | vrai |
| P2 | `check_file` contrôle type, taille et extension ; l'extension doit correspondre au contenu | `apps/core/uploads.py:113`, `:131` | vrai |
| P3 | Photos réduites à 2048 px, un décodage à la fois, attente de 30 s | `apps/interventions/photos.py:40`, `:70`, `:74`, `:217` | vrai |
| P4 | `add_attachment` accepte un contrôle déjà fait et efface son fichier si l'enregistrement échoue | `apps/interventions/attachments.py:42`, `:68` | vrai |
| P5 | `submit_request` et `set_work_order_ref` existent | `apps/interventions/services.py:207`, `:219` | vrai |
| P6 | La page du formulaire de la V1 est une fonction privée | `apps/interventions/views.py:44` | vrai |
| P7 | Le champ « Bon de travail » est dans le gabarit des demandes | `apps/interventions/templates/interventions/request_form.html:46` | vrai |
| P8 | Référence du bon : 100 caractères | `apps/interventions/models.py:111` | vrai |
| P9 | 20 Mo par pièce jointe | `apps/interventions/models.py:13` | vrai |
| P10 | Purge de nuit avant la sauvegarde, échec non bloquant | `deploy/systemd/fildeau-backup.service:15` | vrai |
| P11 | Onglets d'une rubrique dans une seule table | `apps/core/sections.py:88` | vrai |
| P12 | Pastille actuelle : demandes à planifier, paresseuse | `apps/interventions/context_processors.py:22`, `tests/core/test_shell.py:137`, `:148` | vrai |
| P13 | Secrets saisis sans écho, fichier privé | `deploy/bin/fildeau.py:275`, `:379` | vrai |
| P14 | Conteneur de l'application : 2 Go, réseaux `frontend` (sortie) et `backend`, volume `/tmp` partagé | `deploy/compose.yaml:50`, `:58`, `:45` | vrai |
| P15 | gunicorn : 3 processus de 4 fils | `Dockerfile:92-93` | vrai |
| P16 | Les demandeurs ont une adresse e-mail ; immeubles à clé normalisée | `apps/directory/models.py:36`, `:66` ; `apps/directory/normalize.py:87` | vrai |
| P17 | `python -I -B` voit pypdf dans l'environnement verrouillé ; plafonds de pypdf à 75 Mo, modifiables | essai dans l'environnement du lot : `pypdf 7.3.1`, `pypdf.filters.ZLIB_MAX_OUTPUT_LENGTH = 75000000` [measured] | vrai |
| P18 | `IMAP4_SSL(host, port=993, *, ssl_context, timeout)` | essai `inspect.signature` (Python 3.14 du lot) [measured] | vrai |
| P19 | `docker compose run -e NOM` sans valeur transmet la variable de l'environnement du processus | essai Docker Compose 5.6.1 (conteneur jetable) [measured] | vrai |
| P20 | Les pièces jointes ne s'effacent pas (retrait marqué) ; les demandes ne s'effacent jamais | `apps/interventions/models.py:376` ; aucun `delete()` de demande dans `apps/interventions/services.py` | vrai |

unverified=0

```text
REALITY: premise-table pass 20 premises with receipts, unverified=0 apps/core/uploads.py:113
REALITY: already-done pass no intake app or bons feature on origin/main or any remote branch (fetched 2026-12-18); main gained only T2 (PR 29) since the base apps/interventions/attachments.py:42
REALITY: surface-check pass imaplib.IMAP4_SSL signature, pypdf.filters limits, python -I venv import and compose run -e NAME probed; new routes /bons/ and /reglages/bons/ free in config/urls.py; new fildeau subcommands declared specs/009-bons-regie/contracts/routes.md:30
REALITY: binding-decisions pass D-097 honored (number = bons à traiter, no OCR, bon reserved to office, 90 days); D-144 interim badge replaced as D-097 planned (D-175); D-020, D-038, D-065, D-071, D-078 kept docs/project/decisions.md:112
REALITY: numbers pass 20 MB apps/interventions/models.py:13; 2048 px apps/interventions/photos.py:40; 30 s wait apps/interventions/photos.py:74; 75 MB pypdf caps [measured] .venv pypdf/filters.py ZLIB_MAX_OUTPUT_LENGTH; 5 min and 90 days docs/project/decisions.md:112; 15 s timeout [estimated] specs/009-bons-regie/plan.md:57; 768 MB address space [estimated] specs/009-bons-regie/plan.md:57; 30 MB per mail [estimated] specs/009-bons-regie/plan.md:78; 200 s per run [estimated] specs/009-bons-regie/plan.md:82, below TimeoutStartSec 4 min and the 5 min timer specs/009-bons-regie/plan.md:89
REALITY: deferred-asks pass backlog F3 covered except notification (F2 not built) and Microsoft 365 OAuth (planned, needs the client's administrator), both in spec Suites specs/009-bons-regie/spec.md:1
REALITY: pr-count pass no ship-policy file, one PR specs/009-bons-regie/tasks.md:1
REALITY: prior-art pass pypdf used as published (no fork, no patch); caps lowered by module constants at run time only in the isolated reader specs/009-bons-regie/research.md:5
REALITY: transaction-semantics pass no driver or pool change; per-request transactions (ATOMIC_REQUESTS) and per-mail transactions in the command; session advisory lock spans them config/settings.py:123
REALITY: contract-assumptions pass imaplib and compose run -e behaviors probed; Microsoft 365 requirements read from vendor documentation specs/009-bons-regie/research.md:36
REALITY: dependency-fallback pass no predecessor PR; T2 (cryptography) merged on main: AES-encrypted PDFs become readable after merging main, unreadable before, never blocking specs/009-bons-regie/research.md:8
REALITY: obligation-tiers pass must-ship = backlog acceptance + R1–R14; next = Microsoft 365 OAuth, F2 notification; deferred = OCR, sender authentication check specs/009-bons-regie/spec.md:1
```

**Scope record** : feature answers: aucune coupe proposée ; structure: B + D2 (auto-decided, R1) ; accepted scope: US1 à US6, FR-001 à FR-030 ; pending remedies: none (R2–R14 décidés ci-dessous).

**Constats du Scope Challenge** (dispositions au ledger) :

- S1 [INFORMATIONAL] (confidence: 8/10) plan.md, « Réception commune » et « Traitement d'un bon » — deux modules écrivaient les bons (red flag 5, propriété partagée) → R1, accepté.
- S2 [INFORMATIONAL] (confidence: 9/10) `apps/interventions/photos.py:217` — `def _decoding_turn(name: str)` est privé et le plan le réutilise depuis `intake` (red flag 7) → R2, accepté.
- S3 [INFORMATIONAL] (confidence: 9/10) `apps/interventions/views.py:44` — `def _form_page(request, form, **context):` privé, nécessaire à « Créer la demande » → R3, accepté.
- S4 [INFORMATIONAL] (confidence: 8/10) `scripts/smoke_image.py` — l'image n'essaie ni pypdf ni le lecteur isolé → R13, accepté.

Résultat : scope accepted as-is (la structure plus petite garde tout le périmètre).

### 1. Architecture

Deux formes comparées pour la nouvelle frontière (boîte des bons) :

- **A (retenue)** : app `intake` propriétaire des bons ; à son traitement, le bon devient une pièce jointe « Bon de travail » par `add_attachment` (copie, puis effacement de l'original après validation). Surface : `services.receive`, `create_request`, `attach`, `dismiss`, `restore`, `purge`, `reading.read_pdf`, `proposals.propose`, `mailbox.fetch`. `interventions` ne connaît pas `intake` (deux blocs de gabarit neutres, R3).
- **B (écartée)** : bons rangés comme pièces jointes sans demande (`Attachment.intervention` nul) dans `apps/interventions`, avec des colonnes d'e-mail et de proposition. Aucune copie de fichier, mais migration de `interventions` (interdite par le lot), règles de visibilité et vue de fichier à revoir pour des pièces jointes orphelines, et la boîte des bons mêlée au cycle d'une demande.
- **Profondeur** : A cache la réception, la lecture isolée, les propositions, la relève et les transitions derrière neuf fonctions ; B étale ces règles dans `attachments.py`, ses vues et ses tests. A est retenue.

Red flags : 1 (module creux) aucun ; 2 (fuite) noms des variables de la relève dans deux programmes séparés par le déploiement → R6 ; 3 (découpage dans le temps) aucun : la chaîne de réception a un seul propriétaire ; 4 (méthode relais) aucun ; 5 (propriété partagée) → R1 ; 6 (deux façons) contrôle des fichiers et préremplissage réutilisent l'existant, aucune troisième voie ; 7 (internes importables) → R2, R3 ; 8 (liste recopiée) → R6 ; les nombres des onglets sont déclarés dans la seule table `TABS`.

- A1 [CRITICAL] (confidence: 8/10) plan.md, « Relève », étape « e-mail poison » (version d'origine : « son UID est noté avant sa lecture ; si la relève s'arrête pendant ce temps (délai, mémoire), le passage suivant ne le relit pas ») — une erreur passagère (disque plein, base redémarrée) changeait un vrai bon en ligne « à lire dans la boîte », et une exception répétable sur un e-mail aurait arrêté la relève à chaque passage. → R4 (trois essais, erreur passagère relue).
- A2 [INFORMATIONAL] (confidence: 8/10) `apps/interventions/attachments.py:42-68` — le fichier est écrit avant la ligne ; un processus tué entre les deux, ou une erreur de la transaction de la requête après `add_attachment`, laisse un fichier sans ligne. → R5 (ordre des écritures, nettoyage de nuit des fichiers orphelins de `bons-recus/`).
- A3 [INFORMATIONAL] (confidence: 8/10) plan.md, « Tâche du serveur » — `FILDEAU_INTAKE_IMAP_*` nommées dans `deploy/bin/fildeau.py` (bibliothèque standard seule) et dans `intake_fetch` : liste recopiée. → R6.
- A4 [INFORMATIONAL] (confidence: 7/10) `apps/interventions/photos.py:74` — `DECODING_WAIT = 30.0` : dans la relève, un pic de dépôts au bureau rendrait des PDF reçus par e-mail « illisibles » pour de bon. → R7.

Échec réaliste par nouveau chemin : voir « Failure modes ». Distribution : aucune image ni canal nouveau ; unités systemd installées par l'étape `files` existante.

Dispositions: S1 → R1 accepté ; A1 → R4 accepté ; A2 → R5 accepté ; A3 → R6 accepté ; A4 → R7 accepté.

### 2. Code quality

Code partagé (rubrique) : `decoding_turn` (appelants : `photos.reduce`, `photos.py:244`, existant ; `intake.reading.read_pdf`, proposé) et `request_form_page` (appelants : `interventions.views.create`, `views.py:67`, et la modification d'une demande, existants ; `intake.views.create_request`, proposé) : on rend public, on n'extrait rien ; gain : aucune recopie du contexte des sélecteurs ni d'un second verrou, risque nul (renommage, appelants migrés dans le même changement). Attention : les tests des photos remplacent `photos.DECODING_WAIT` (`tests/interventions/test_photos.py:350`, `:364`, `tests/interventions/test_field_screens.py:491`) : l'attente par défaut doit être lue à l'appel, pas figée dans la signature.

- Q1 [INFORMATIONAL] (confidence: 8/10) plan.md, « Lecture des PDF » (version d'origine : `capture_output`) — les avertissements de pypdf partent sur la sortie d'erreur ; un PDF fabriqué peut en produire des centaines de mégaoctets en 15 s, tous gardés en mémoire par le processus web. → R8.
- Q2 [INFORMATIONAL] (confidence: 7/10) plan.md, « Relève », étape 1 — `imaplib` renvoie `NO`/`BAD` sans exception (recherche ci-dessus) ; le plan ne traitait que les exceptions. → R10.
- Q3 [INFORMATIONAL] (confidence: 7/10) plan.md, « Relève », étape 4 — le décodage des en-têtes (RFC 2047) lève `LookupError`, `UnicodeDecodeError` ou `HeaderParseError` sur un jeu de caractères inconnu ou des octets faux. → R11.
- Q4 [INFORMATIONAL] (confidence: 7/10) plan.md, « Propositions » — expressions régulières sur un texte fourni par l'expéditeur : retour arrière catastrophique possible si les motifs imbriquent des répétitions. → R12.

Dispositions: S2 → R2 accepté ; S3 → R3 accepté ; Q1 → R8 accepté ; Q2 → R10 accepté ; Q3 → R11 accepté ; Q4 → R12 accepté.

### 3. Tests

Cadre : pytest + pytest-django sur PostgreSQL éphémère, Playwright et axe (`pyproject.toml`, `tests/`). Chemins proposés, tous à couvrir par les tests prévus (tasks.md T004 à T021) ; aucun n'existe encore.

```text
CODE PATHS (proposés)                                  USER FLOWS
[+] intake/services.py                                 [+] Bureau : bon PDF → demande
  ├── receive()                                          ├── [GAP] [→E2E] (browser) dépôt → fiche → Créer la demande → enregistrée < 1 min
  │   ├── [GAP] PDF avec texte → propositions            ├── [GAP] double envoi du formulaire → une seule demande
  │   ├── [GAP] PDF scanné, chiffré, cassé, bombe        ├── [GAP] bon traité dans un autre onglet → « déjà traité »
  │   ├── [GAP] photo → JPEG réduit, sans EXIF, non lue  └── [GAP] formulaire invalide → erreurs, bon toujours à traiter
  │   ├── [GAP] HEIC, faux type, > 20 Mo → refus clair [+] Direction au téléphone
  │   ├── [GAP] extension corrigée (e-mail) / refusée    └── [GAP] [→E2E] (browser) photo → bon sans lecture, 390×844, axe
  │   └── [GAP] échec d'écriture → fichier effacé       [+] Relève (boîte simulée)
  ├── create_request()                                   ├── [GAP] PDF + logo de signature → un bon
  │   ├── [GAP] demande, PJ bon non visible, état,       ├── [GAP] même e-mail deux fois, deux relèves → un bon
  │   │         expéditeur retenu, journal, fichier      ├── [GAP] boîte recréée (UIDVALIDITY) → aucun doublon
  │   │         effacé après validation                  ├── [GAP] identifiant refusé, réseau, certificat, NO/BAD
  │   ├── [GAP] déjà traité → refus sans changement      ├── [GAP] e-mail poison : 3 essais puis « à lire »
  │   └── [GAP] deux transactions réelles → une demande  └── [GAP] aucun corps, objet ni secret dans la sortie
  ├── attach(), dismiss(), restore()                    [+] Paramètres, « Bons régie »
  │   └── [GAP] chaque transition, refus hors état       ├── [GAP] pas activée / active / en panne
  ├── remember_sender() [GAP] ambigu après 2 régies      └── [GAP] bandeau de « Bons reçus » après 1 h
  └── purge() [GAP] 90 j ; orphelins > 2 j             [+] Droits
[+] intake/reading.py + pdftext.py                       └── [GAP] technicien 403 partout ; Bureau 403 sur l'état de la relève
  └── [GAP] texte, sans texte, chiffré, cassé, délai, mémoire, sortie > 1 Mo, occupé, env vide
[+] intake/proposals.py
  └── [GAP] retenu, ambigu, e-mail, domaine, domaine public, nom ; référence ; adresse ; immeuble ; texte fabriqué < 1 s
[+] intake/mailbox.py
  └── [GAP] en-têtes piégés ; 200 parties ; transférés ; related ; petites images ; HEIC ; > 10 ; bornes 50/300/200 s/30 Mo ; verrou
[+] deploy/bin/fildeau.py intake-*
  └── [GAP] sans écho ; essai avant enregistrement ; 0600 ; -e sans valeur ; off ; noms des variables = commande Django
[+] Régression de la V1
  ├── [★★★ TESTED] nouvelle demande, modification — tests/interventions/test_create.py, test_edit.py
  ├── [★★★ TESTED] photos du terrain, attente du décodage — tests/interventions/test_photos.py:350
  ├── [★★  TESTED] pastille du menu (à changer, R14) — tests/core/test_shell.py:137, :148
  └── [★★★ TESTED] purge de nuit — tests/core/test_purge.py

COVERAGE: 4/30 paths tested (13 %)  |  Code paths: 4/21  |  User flows: 0/9
QUALITY: ★★★:3 ★★:1 ★:0  |  GAPS: 26 (2 E2E, 0 eval)
```

Legend: ★★★ behavior + edge + error  |  ★★ happy path  |  ★ smoke check
[→E2E] = needs integration test  |  [→EVAL] = needs LLM eval

Aucun appel à un modèle de langage : pas d'évaluation. Règle de régression : la pastille du menu change de sens (D-175), les pages de la V1 gagnent deux blocs vides, deux fonctions privées deviennent publiques, la purge appelle des crochets → contrat de régression R14. Chaque test prévu porte sa carte de valeur dans l'artefact de plan de tests (`~/.gstack/projects/jpfroud-fildeau/`, fichier `…-f3-bons-regie-eng-review-test-plan-…`). Tests rendus obsolètes : aucun ; `tests/core/test_shell.py:137` est réécrit (nouvelle pastille), pas retiré.

Dispositions: régression → R14 accepté ; trous ci-dessus → tâches T004 à T021 (preuves des comportements approuvés, sans question de plus).

### 4. Performance

- P1 [INFORMATIONAL] (confidence: 8/10) data-model.md, « Doublon calculé, sans colonne » — calculé ligne par ligne, la liste de 50 bons ferait 50 requêtes de plus. → R9 (sous-requête dans la requête de la liste).
- Pastille et onglets : un comptage indexé (`status`, `received_at`) par page du bureau, calculé paresseusement une fois par requête et partagé avec l'onglet. Dépôt : lecture synchrone bornée à 20 s pour tout l'envoi (au plus 10 fichiers). Relève : un e-mail à la fois (30 Mo au plus en mémoire, plus le décodage base64), une transaction par e-mail. Échelle : quelques dizaines de bons par semaine [estimé].

Dispositions: P1 → R9 accepté.

### NOT in scope

- Relève Microsoft 365 par OAuth : demande l'administrateur du client et un essai sur son compte (research.md R6, spec « Suites »).
- Notification au bureau à l'arrivée d'un bon : lot F2 (pas encore construit).
- Lecture du texte des photos (D-097 : trop d'erreurs ; à revoir sur de vrais bons).
- Contrôle de l'authenticité de l'expéditeur (en-tête `Authentication-Results`, SPF, DKIM, DMARC) : l'expéditeur ne sert qu'à proposer, le bureau vérifie ; suite possible.
- Relève instantanée (`IDLE`), plusieurs boîtes, déplacement ou effacement des e-mails relevés : hors du besoin.

### What already exists

Voir la liste du Step 0 : tout est réutilisé tel quel, sauf `photos._decoding_turn` et `views._form_page`, rendus publics (R2, R3) sans changer leur comportement, et `check_file`, qui reçoit `fix_extension` (faux par défaut).

### Diagrams

```text
Réception (dépôt ou relève)            services.receive
  fichier ──▶ check_file ──┬─ PDF ──▶ read_pdf (processus isolé, ≤15 s) ──▶ propose ─┐
                           └─ photo ─▶ photos.reduce (JPEG sans métadonnées) ─────────┤
                                                                                      ▼
                                  save_upload (nom tiré au hasard) ──▶ transaction : ligne + journal
                                                     │ échec ──▶ fichier effacé

Relève (toutes les 5 min, conteneur éphémère)          mailbox.fetch
  verrou consultatif ──▶ IMAP TLS, EXAMINE ──▶ UIDVALIDITY ? ──▶ UID nouveaux (≤ 50)
    pour chaque UID : note (pending_uid, essais+1, validée)
       essais > 3 ? ──oui──▶ ligne « à lire dans la boîte », UID suivant
       taille > 30 Mo ? ──oui──▶ ligne « message trop grand »
       BODY.PEEK[] ──▶ en-têtes nettoyés ──▶ pièces jointes ──▶ receive (transaction par e-mail)
       erreur passagère ──▶ arrêt sans avancer (relu au passage suivant)
       succès ──▶ dernier UID, note effacée
  fin : MailboxState (réussite ou panne codée), sortie « RESULT intake … » sans contenu

Créer la demande (une transaction, ATOMIC_REQUESTS)
  verrou du bon ──▶ encore à traiter ? ──non──▶ « déjà traité »
    submit_request ──▶ bon « Demande créée », expéditeur retenu, journal (base seule)
    ──▶ add_attachment (bon, réservé au bureau) ──▶ add_all (autres documents)
    ──▶ on_commit : effacer bons-recus/<fichier>
```

Fichiers qui reprendront un schéma en tête : `apps/intake/mailbox.py` (relève) et `apps/intake/services.py` (réception et transitions).

### Failure modes

| Chemin | Panne réaliste | Test prévu | Traitement | Visible |
|---|---|---|---|---|
| Dépôt d'un PDF | PDF piégé (boucle, mémoire) | oui (T004) | processus tué, bon « illisible » | oui, sur la fiche |
| Dépôt d'une photo | photo géante ou HEIC | oui (T006, T018) | refus avec message (V1) | oui |
| Relève | mot de passe changé | oui (T013) | panne `auth`, aucune perte | oui, Paramètres puis bandeau |
| Relève | e-mail qui fait tomber le processus | oui (T013) | 3 essais puis ligne « à lire » | oui |
| Relève | disque plein pendant un e-mail | oui (T013) | arrêt sans avancer, relu ensuite | oui (panne `other`) |
| Relève | minuteur arrêté | oui (T019) | « la relève ne passe plus » après 20 min | oui |
| Créer la demande | deux enregistrements simultanés | oui (T010) | verrou : une demande, l'autre « déjà traité » | oui |
| Créer la demande | erreur après la copie du fichier | oui (T010) | fichier effacé, rien d'enregistré | oui (erreur de la page) |
| Purge | fichier déjà absent | oui (T017) | ignoré | non (sans effet) |
| Pastille | requête lente | non (comptage indexé) | — | — |

Aucun trou critique : chaque panne a un test prévu et un traitement visible.

### Worktree parallelization strategy

| Step | Modules touched | Depends on |
|------|----------------|------------|
| Réception, lecture, propositions | apps/intake, apps/core (uploads), apps/interventions (photos) | — |
| Pages et traitement | apps/intake, apps/interventions (views, gabarit), apps/core (sections, menu) | Réception |
| Relève | apps/intake (mailbox, commande) | Réception |
| Serveur | deploy/, tests/ops | — |

Lane A : réception → pages → relève (apps/intake partagé) ; Lane B : serveur (indépendant). Une seule session écrit (consigne du programme : un écrivain par ensemble de fichiers) : réalisation séquentielle dans cet ordre, le serveur en dernier.

## Decision ledger

Chaque décision ci-dessous : auto-decision authorized by the lot's instruction (« take recommended defaults ») and the review argument (« pick the recommended option for every question yourself and record it, never ask the user »), préférence `AUTO_DECIDE`. Aucune question n'a été envoyée.

### R1: Un seul module écrit les bons
Finding: S1, INFORMATIONAL, confidence 8/10, plan.md (« Réception commune », « Traitement d'un bon »), reviewer Claude
Plan baseline: proposition d'origine : `receiving.py` crée les bons, `services.py` les traite
Runtime evidence: unknown (code à écrire)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R1 structure | deux écrivains, pending | Original arrangement : 12 modules | Smaller arrangement : `receive` dans `services.py`, 11 modules |
Question D2:
D2 — Structure de l'app `intake` <gstack-qid:plan-eng-review-structure>. Project/branch/task: Fildeau, branche f3-bons-regie, lot F3. ELI10 : deux fichiers écrivaient les mêmes lignes (les bons) ; un seul suffit, et un agent qui modifie l'un voit toutes les règles. Stakes if we pick wrong : une règle d'état (verrou, journal) appliquée à la création et oubliée au traitement. Recommendation: B because une seule source de vérité pour l'état d'un bon, sans rien retirer du périmètre. Note: options differ in kind, not coverage — no completeness score. Pros / cons: ✅ un propriétaire, un fichier de moins ❌ `services.py` plus long (environ 400 lignes). Net: B. Pending remedies not decided here: R2–R14.
Header: Structure
Options:
A) Original arrangement
`receiving.py` et `services.py` séparés ; 12 modules ; deux écrivains de `ReceivedOrder`.
B) Smaller arrangement (recommended)
`receive` dans `services.py` ; 11 modules ; un seul écrivain ; même périmètre, mêmes contrats et mêmes tests.

State: approved
Actual answer: B) Smaller arrangement — auto-decision (consigne du lot et argument de la revue), 18.12.2026
Accepted scope: `services.receive` remplace `receiving.py` ; `mailbox.py` seul à écrire `MailboxState` (plan, « Réception commune », structure des sources ; tasks T006)
History: —

### R2: Tour de décodage public
Finding: S2, INFORMATIONAL, confidence 9/10, apps/interventions/photos.py:217, reviewer Claude
Plan baseline: proposition d'origine : « même tour que les photos » sans dire comment
Runtime evidence: `_decoding_turn` privé ; tests qui remplacent `DECODING_WAIT` (`tests/interventions/test_photos.py:350`)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R2 accès au tour | fonction privée, pending | `decoding_turn(name, wait=None)` public, attente lue à l'appel, appelant migré | importer `_decoding_turn` depuis `intake` |
Question D3:
D3 — Le lecteur de PDF réutilise le tour de décodage des photos (photos.py:217) <gstack-qid:plan-eng-review-code-quality>. Project/branch/task: Fildeau, lot F3. ELI10 : un seul décodage lourd à la fois protège la mémoire ; il faut l'appeler proprement depuis la nouvelle app. Stakes if we pick wrong : un import d'interne qui casse au prochain renommage. Recommendation: A because nom public, comportement inchangé, tests existants intacts. Note: options differ in kind, not coverage — no completeness score. Pros / cons: ✅ contrat explicite ❌ un renommage. Net: A.
Header: Tour de décodage
Options:
A) Rendre public (recommended)
`decoding_turn(name, wait=None)` ; l'attente par défaut lue à l'appel (les tests la remplacent) ; `reduce` migré ; effort CC ~5 min.
B) Importer l'interne
Aucun changement de `photos.py` ; dépendance à un nom privé.

State: approved
Actual answer: A) Rendre public — auto-decision, 18.12.2026
Accepted scope: renommage et paramètre `wait` dans `apps/interventions/photos.py` ; `reduce` migré ; tests des photos verts sans changement (T006)
History: —

### R3: Page du formulaire et blocs neutres
Finding: S3, INFORMATIONAL, confidence 9/10, apps/interventions/views.py:44 ; request_form.html:46, reviewer Claude
Plan baseline: proposition d'origine : `request_form.html` avec un bloc « Bon reçu » et le champ retiré (conditions propres à `intake` dans le gabarit des demandes)
Runtime evidence: `_form_page` privé ; gabarit sans bloc interne
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R3 réutilisation du formulaire | conditions `intake` dans `interventions`, pending | `request_form_page` public + blocs neutres `form_intro`, `work_order_field` ; gabarit `intake/create_request.html` qui étend | recopier la page et le gabarit dans `intake` |
Question D4:
D4 — « Créer la demande » réutilise le formulaire de la V1 (views.py:44) <gstack-qid:plan-eng-review-code-quality>. Project/branch/task: Fildeau, lot F3. ELI10 : le formulaire prérempli doit rester exactement celui de la V1, sans que la partie « demandes » connaisse la boîte des bons. Stakes if we pick wrong : deux formulaires qui divergent, ou un gabarit des demandes plein de cas « bons ». Recommendation: A because un seul formulaire, aucune dépendance inverse. Note: options differ in kind, not coverage — no completeness score. Pros / cons: ✅ V1 inchangée (blocs vides) ❌ deux blocs à garder dans le gabarit. Net: A.
Header: Formulaire
Options:
A) Fonction publique et blocs (recommended)
Renommage, deux blocs vides dans `request_form.html`, gabarit d'`intake` qui les remplit ; effort CC ~10 min.
B) Recopier
Page et gabarit recopiés dans `intake` ; deux formulaires à tenir.

State: approved
Actual answer: A) Fonction publique et blocs — auto-decision, 18.12.2026
Accepted scope: `request_form_page(request, form, *, template=…, **context)` ; blocs `form_intro` et `work_order_field` ; `intake/create_request.html` ; V1 inchangée (R14) (T010)
History: —

### R4: E-mail qui fait échouer la relève
Finding: A1, CRITICAL, confidence 8/10, plan.md (« Relève », version d'origine) ; research.md R3, reviewer Claude
Plan baseline: proposition d'origine : UID noté avant lecture ; s'il reste noté, l'e-mail est sauté avec une ligne « à lire »
Runtime evidence: unknown (code à écrire)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R4 e-mail en échec | sauté dès le premier arrêt, ou bloquant s'il lève une exception, pending | 3 essais comptés (arrêt et exception) ; erreur passagère relue ; puis ligne « à lire » | sauté dès le premier échec |
Question D5:
D5 — E-mail en échec pendant la relève (plan, « Relève ») <gstack-qid:plan-eng-review-arch-finding>. Project/branch/task: Fildeau, lot F3. ELI10 : si la relève tombe sur un e-mail, il faut ni perdre un vrai bon à cause d'une panne passagère, ni bloquer la boîte pour toujours à cause d'un e-mail piégé. Stakes if we pick wrong : bons manqués (ligne « à lire » au lieu du bon) ou relève arrêtée jusqu'à une intervention. Recommendation: A because trois essais couvrent les pannes passagères et bornent l'e-mail piégé. Completeness: A=10/10, B=6/10. Pros / cons: ✅ aucune perte, aucun blocage ❌ un compteur de plus. Net: A.
Header: E-mail en échec
Options:
A) Trois essais (recommended)
`pending_uid` et `pending_tries` notés avant lecture ; erreur passagère : arrêt sans avancer ; au troisième essai manqué, ligne `unreadable_message` ; tests (arrêt simulé, exception répétée, panne passagère) ; effort CC ~15 min.
B) Sauter au premier échec
Ligne « à lire » dès la première erreur ; un bon peut être manqué pour une panne passagère.

State: approved
Actual answer: A) Trois essais — auto-decision, 18.12.2026
Accepted scope: colonnes `pending_uid`, `pending_tries` (data-model) ; règle dans `mailbox.fetch` ; tests T013
History: —

### R5: Fichiers sans ligne
Finding: A2, INFORMATIONAL, confidence 8/10, apps/interventions/attachments.py:42-68, reviewer Claude
Plan baseline: proposition d'origine : fichier effacé si l'enregistrement échoue ; rien pour un processus tué ni pour une erreur après `add_attachment`
Runtime evidence: `add_attachment` écrit le fichier avant sa transaction et ne l'efface qu'en cas d'erreur dans celle-ci
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R5 orphelins | possibles, pending | écritures de la base avant les fichiers ; purge de nuit des fichiers de `bons-recus/` de plus de 2 jours sans ligne | rien |
Question D6:
D6 — Fichiers restés sans ligne (attachments.py:42) <gstack-qid:plan-eng-review-arch-finding>. Project/branch/task: Fildeau, lot F3. ELI10 : si le programme s'arrête entre l'écriture d'un fichier et celle de sa ligne, le fichier reste sur le disque sans que personne le voie. Stakes if we pick wrong : disque qui se remplit lentement de bons invisibles, sauvegardés pour rien. Recommendation: A because l'ordre évite le cas courant et la purge rattrape le reste. Completeness: A=10/10, B=6/10. Pros / cons: ✅ rien d'invisible ne s'accumule ❌ un parcours de dossier chaque nuit. Net: A.
Header: Fichiers orphelins
Options:
A) Ordre et nettoyage (recommended)
Base d'abord, fichiers ensuite dans « Créer la demande » et « Rattacher » ; nettoyage limité à `bons-recus/`, fichiers de plus de 2 jours sans ligne ; tests ; effort CC ~10 min.
B) Ne rien faire
Fichiers orphelins possibles, rares.

State: approved
Actual answer: A) Ordre et nettoyage — auto-decision, 18.12.2026
Accepted scope: ordre des écritures (plan, « Traitement d'un bon ») ; nettoyage dans `IntakeConfig.purge_expired` (plan, « Conservation ») ; tests T010, T017
History: —

### R6: Noms des variables de la relève
Finding: A3, INFORMATIONAL, confidence 8/10, plan.md (« Tâche du serveur »), reviewer Claude
Plan baseline: proposition d'origine : noms écrits dans deux programmes
Runtime evidence: `deploy/bin/fildeau.py` n'importe que la bibliothèque standard (pas Django)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R6 liste des variables | recopiée, pending | test qui compare la liste de `fildeau.py` à celle de la commande | rien |
Question D7:
D7 — Noms des variables de la relève dans deux programmes (fildeau.py et intake_fetch) <gstack-qid:plan-eng-review-arch-finding>. Project/branch/task: Fildeau, lot F3. ELI10 : si un nom change d'un côté seulement, la relève ne reçoit plus le mot de passe. Stakes if we pick wrong : relève en panne après une modification anodine. Recommendation: A because un test rend la divergence impossible à fusionner. Completeness: A=10/10, B=7/10. Pros / cons: ✅ garde-fou automatique ❌ un test de plus. Net: A.
Header: Variables relève
Options:
A) Test de contrat (recommended)
`tests/ops/test_intake.py` compare les deux listes ; effort CC ~5 min.
B) Rien
Divergence possible, vue seulement sur le serveur.

State: approved
Actual answer: A) Test de contrat — auto-decision, 18.12.2026
Accepted scope: test dans `tests/ops/test_intake.py` (T014)
History: —

### R7: Attente du tour de décodage dans la relève
Finding: A4, INFORMATIONAL, confidence 7/10, apps/interventions/photos.py:74, reviewer Claude
Plan baseline: proposition d'origine : même attente qu'au dépôt (30 s)
Runtime evidence: `DECODING_WAIT = 30.0` ; verrou partagé par le volume `/tmp` (`deploy/compose.yaml:45`)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R7 attente dans la relève | 30 s, pending | 90 s (personne n'attend ; 200 s par passage) | 30 s |
Question D8:
D8 — Attente du tour de décodage pendant la relève (photos.py:74) <gstack-qid:plan-eng-review-arch-finding>. Project/branch/task: Fildeau, lot F3. ELI10 : la relève et les dépôts du bureau se partagent un seul décodage à la fois ; la relève peut attendre plus longtemps qu'une personne. Stakes if we pick wrong : des PDF reçus par e-mail sans proposition parce que le bureau déposait des photos au même moment. Recommendation: A because aucun utilisateur n'attend la relève. Completeness: A=10/10, B=7/10. Pros / cons: ✅ moins de bons « illisibles » ❌ une relève un peu plus longue lors d'un pic. Net: A.
Header: Attente relève
Options:
A) 90 secondes (recommended)
Paramètre `wait` de `decoding_turn` ; effort CC ~2 min.
B) 30 secondes
Comme le dépôt.

State: approved
Actual answer: A) 90 secondes — auto-decision, 18.12.2026
Accepted scope: `read_pdf(..., wait=90)` dans la relève (plan, « Lecture des PDF ») ; test T013
History: —

### R8: Sorties du lecteur isolé
Finding: Q1, INFORMATIONAL, confidence 8/10, plan.md (« Lecture des PDF », version d'origine), reviewer Claude
Plan baseline: proposition d'origine : `capture_output` (sortie et erreurs gardées en mémoire)
Runtime evidence: pypdf écrit ses avertissements par `logging` (sortie d'erreur)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R8 sorties | sans borne, pending | erreurs vers `/dev/null`, journalisation coupée dans le lecteur, sortie de plus de 1 Mo refusée | sans borne |
Question D9:
D9 — Sorties du lecteur de PDF (plan, « Lecture des PDF ») <gstack-qid:plan-eng-review-code-quality>. Project/branch/task: Fildeau, lot F3. ELI10 : un PDF fabriqué peut faire écrire des millions d'avertissements ; le processus web les garderait tous en mémoire. Stakes if we pick wrong : application à court de mémoire à cause d'un seul fichier. Recommendation: A because rien n'est lu au-delà du résultat attendu. Completeness: A=10/10, B=5/10. Pros / cons: ✅ mémoire bornée ❌ avertissements perdus (sans intérêt ici). Net: A.
Header: Sorties lecteur
Options:
A) Borner les sorties (recommended)
`stderr=DEVNULL`, journalisation et avertissements coupés dans `pdftext.py`, refus au-delà de 1 Mo ; test ; effort CC ~5 min.
B) Garder `capture_output`
Mémoire non bornée.

State: approved
Actual answer: A) Borner les sorties — auto-decision, 18.12.2026
Accepted scope: plan, « Lecture des PDF » ; test T004
History: —

### R9: Doublons dans la liste
Finding: P1, INFORMATIONAL, confidence 8/10, data-model.md (« Doublon calculé, sans colonne »), reviewer Claude
Plan baseline: proposition d'origine : doublon calculé, sans dire comment
Runtime evidence: unknown (code à écrire)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R9 calcul du doublon | non précisé, pending | sous-requête dans la requête de la liste et de la fiche ; test du nombre de requêtes | une requête par ligne |
Question D10:
D10 — Doublons dans « Bons reçus » (data-model) <gstack-qid:plan-eng-review-perf>. Project/branch/task: Fildeau, lot F3. ELI10 : savoir pour chaque bon s'il a déjà été reçu ne doit pas coûter une requête par ligne. Stakes if we pick wrong : liste lente quand elle se remplit. Recommendation: A because une seule requête. Completeness: A=10/10, B=7/10. Pros / cons: ✅ coût fixe ❌ requête un peu plus complexe. Net: A.
Header: Doublons
Options:
A) Sous-requête (recommended)
`annotate(duplicate_of=Subquery(...))` ; test `django_assert_num_queries` ; effort CC ~5 min.
B) Par ligne
50 requêtes de plus par page.

State: approved
Actual answer: A) Sous-requête — auto-decision, 18.12.2026
Accepted scope: plan, « Écrans » ; tests T007, T017
History: —

### R10: Réponses IMAP contrôlées
Finding: Q2, INFORMATIONAL, confidence 7/10, plan.md (« Relève », étape 1), reviewer Claude
Plan baseline: proposition d'origine : erreurs par exceptions seulement
Runtime evidence: `imaplib` renvoie `(type, data)` ; `NO`/`BAD` sans exception pour la plupart des commandes (sources de Python 3.14, recherche)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R10 réponses | exceptions seules, pending | chaque réponse contrôlée, code de panne ; boîte simulée qui répond `NO`/`BAD` | exceptions seules |
Question D11:
D11 — Réponses `NO`/`BAD` du serveur IMAP (plan, « Relève ») <gstack-qid:plan-eng-review-code-quality>. Project/branch/task: Fildeau, lot F3. ELI10 : le serveur peut refuser poliment une commande sans que Python lève d'erreur ; il faut le voir. Stakes if we pick wrong : relève qui croit avoir tout lu alors qu'elle n'a rien reçu. Recommendation: A because aucun refus silencieux. Completeness: A=10/10, B=6/10. Pros / cons: ✅ pannes visibles ❌ quelques lignes. Net: A.
Header: Réponses IMAP
Options:
A) Tout contrôler (recommended)
Aide unique qui exige `OK` ; tests ; effort CC ~5 min.
B) Exceptions seules
Refus silencieux possibles.

State: approved
Actual answer: A) Tout contrôler — auto-decision, 18.12.2026
Accepted scope: plan, « Relève », étape 1 ; tests T013
History: —

### R11: En-têtes mal encodés
Finding: Q3, INFORMATIONAL, confidence 7/10, plan.md (« Relève », étape 4), reviewer Claude
Plan baseline: proposition d'origine : en-têtes décodés et nettoyés, erreurs non précisées
Runtime evidence: unknown (code à écrire)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R11 décodage | non précisé, pending | erreurs de décodage attrapées, texte brut nettoyé gardé ; tests d'en-têtes piégés | une erreur arrête l'e-mail |
Question D12:
D12 — En-têtes d'e-mail mal encodés (plan, « Relève ») <gstack-qid:plan-eng-review-code-quality>. Project/branch/task: Fildeau, lot F3. ELI10 : un objet écrit dans un jeu de caractères inconnu ne doit pas faire échouer la réception du bon. Stakes if we pick wrong : bons perdus à cause de leur objet. Recommendation: A because le bon compte plus que l'objet. Completeness: A=10/10, B=7/10. Pros / cons: ✅ réception sûre ❌ objet parfois affiché brut. Net: A.
Header: En-têtes
Options:
A) Repli sur le texte brut (recommended)
`LookupError`, `UnicodeDecodeError`, `HeaderParseError`, `ValueError` attrapées ; tests ; effort CC ~5 min.
B) Échec de l'e-mail
L'e-mail compte comme un essai manqué (R4).

State: approved
Actual answer: A) Repli sur le texte brut — auto-decision, 18.12.2026
Accepted scope: plan, « Relève », étape 4 ; tests T012
History: —

### R12: Expressions régulières bornées
Finding: Q4, INFORMATIONAL, confidence 7/10, plan.md (« Propositions »), reviewer Claude
Plan baseline: proposition d'origine : expressions régulières, sans borne de temps
Runtime evidence: unknown (code à écrire) ; texte coupé à 50 000 caractères par le lecteur
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R12 analyse du texte | non bornée, pending | motifs sans répétitions imbriquées ; test d'un texte fabriqué de 50 000 caractères sous 1 s | rien |
Question D13:
D13 — Temps d'analyse du texte d'un PDF (plan, « Propositions ») <gstack-qid:plan-eng-review-code-quality>. Project/branch/task: Fildeau, lot F3. ELI10 : certaines expressions régulières deviennent très lentes sur un texte fabriqué exprès ; le dépôt se bloquerait. Stakes if we pick wrong : une requête du bureau bloquée par un PDF reçu. Recommendation: A because un test prouve la borne. Completeness: A=10/10, B=5/10. Pros / cons: ✅ temps borné ❌ motifs plus simples. Net: A.
Header: Analyse bornée
Options:
A) Motifs linéaires et test (recommended)
Revue des motifs, test chronométré ; effort CC ~5 min.
B) Rien
Risque de blocage.

State: approved
Actual answer: A) Motifs linéaires et test — auto-decision, 18.12.2026
Accepted scope: plan, « Propositions » ; test T005
History: —

### R13: Lecteur essayé dans l'image
Finding: S4, INFORMATIONAL, confidence 8/10, scripts/smoke_image.py, reviewer Claude
Plan baseline: proposition d'origine : rien dans le test de fumée
Runtime evidence: le test de fumée charge déjà les exports PDF et Pillow dans l'image (`scripts/smoke_image.py:100-140`), pas pypdf
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R13 test de fumée | absent, pending | lecture d'un petit PDF par `apps.intake.reading` dans l'image (non root, lecture seule) | rien |
Question D14:
D14 — Le lecteur isolé dans l'image de production (smoke_image.py) <gstack-qid:plan-eng-review-arch-finding>. Project/branch/task: Fildeau, lot F3. ELI10 : `python -I` et les limites du processus peuvent se comporter autrement dans l'image distroless ; seul un essai dans l'image le prouve. Stakes if we pick wrong : tous les bons « illisibles » en production sans erreur visible. Recommendation: A because la CI le voit avant la mise en ligne. Completeness: A=10/10, B=6/10. Pros / cons: ✅ preuve dans l'image ❌ quelques secondes de CI. Net: A.
Header: Fumée image
Options:
A) Essai dans l'image (recommended)
Script ajouté à `scripts/smoke_image.py` : PDF produit par ReportLab, lu par le lecteur isolé, texte attendu ; effort CC ~10 min.
B) Rien
Panne possible seulement en production.

State: approved
Actual answer: A) Essai dans l'image — auto-decision, 18.12.2026
Accepted scope: `scripts/smoke_image.py` (T004)
History: —

### R14: Contrat de non-régression
Finding: règle de régression (section 3), CRITICAL (règle), confidence 9/10, tests/core/test_shell.py:137 ; apps/interventions/views.py:44 ; apps/interventions/photos.py:217 ; apps/core/management/commands/purge_expired.py:12, reviewer Claude
Plan baseline: proposition d'origine : non précisé
Runtime evidence: tests existants cités ci-dessus
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R14 contrat | non précisé, pending | V1 inchangée (nouvelle demande, modification, photos, purge, `check_file` sans option) : tests existants verts sans modification ; changement voulu : pastille = bons à traiter, « À planifier (n) » dans l'onglet ; `tests/core/test_shell.py:137` réécrit, `:148` étendu à la nouvelle pastille | contrat limité aux nouveaux tests |
Question D15:
D15 — Ce qui ne doit pas changer pour la V1 (tests/core/test_shell.py:137) <gstack-qid:plan-eng-review-test-gap>. Project/branch/task: Fildeau, lot F3. ELI10 : le lot touche des pièces partagées (formulaire, photos, purge, menu) ; il faut écrire ce qui reste identique et ce qui change exprès. Stakes if we pick wrong : la V1 cassée sans qu'un test le voie. Recommendation: A because les tests existants deviennent la preuve. Completeness: A=10/10, B=6/10. Pros / cons: ✅ régressions visibles ❌ aucun. Net: A.
Header: Non-régression
Options:
A) Contrat complet (recommended)
Tests existants inchangés et verts (sauf la pastille, réécrite) ; assertions nouvelles : pastille des bons, nombres des onglets, blocs vides du gabarit ; effort CC ~10 min.
B) Nouveaux tests seuls
Régression possible dans les pièces partagées.

State: approved
Actual answer: A) Contrat complet — auto-decision, 18.12.2026
Accepted scope: tests T020 (pastille et onglets), T010 (gabarit), T006 (photos), T017 (purge) ; suite complète verte
History: —

### TODO D16: Relève Microsoft 365 par OAuth
What : relève d'une boîte Microsoft 365 par OAuth 2.0 (« client credentials », permission `IMAP.AccessAsApp`, `AUTHENTICATE XOAUTH2`). Why : l'authentification de base est désactivée dans Microsoft 365 ; si la boîte des bons y est créée, la relève par mot de passe ne marche pas. Pros : couvre ce fournisseur sans changer le reste de la relève. Cons : demande l'administrateur du client (inscription d'une application, consentement, principal de service Exchange et droit sur la boîte), un jeton à renouveler et un secret de plus ; impossible à essayer sans son compte. Context : research.md R6 ; spec « Suites » ; commencer par l'étape de connexion de `mailbox.py` (`imaplib.IMAP4.authenticate`) et par `fildeau intake-setup`. Depends on : savoir où JP crée la boîte ; accès de l'administrateur du client.
Options : A) Add (recommended) ; B) Skip ; C) Build now.
Actual answer: A — auto-decision, 18.12.2026 (spec « Suites » ; ligne de suite dans `docs/plans/backlog.md` au moment de la documentation du lot).

### TODO D17: Signaler un expéditeur non authentifié
What : lire l'en-tête `Authentication-Results` ajouté par la boîte de réception (SPF, DKIM, DMARC) et marquer un bon dont l'expéditeur n'est pas confirmé. Why : l'expéditeur sert à proposer la régie et il est retenu ; un expéditeur imité recevrait la proposition de la vraie régie. Pros : le bureau voit un e-mail douteux. Cons : formats différents selon les fournisseurs ; seul l'en-tête ajouté par le serveur de réception est fiable ; risque faible aujourd'hui (chaque bon est vérifié par le bureau avant d'être traité). Context : lecture des en-têtes dans `mailbox.py` ; `SenderMemory`. Depends on : le fournisseur réel de la boîte.
Options : A) Add (recommended) ; B) Skip ; C) Build now.
Actual answer: A — auto-decision, 18.12.2026 (spec « Suites »).

Approval readiness: PASS — R1 (D2, B), R2 (D3, A), R3 (D4, A), R4 (D5, A), R5 (D6, A), R6 (D7, A), R7 (D8, A), R8 (D9, A), R9 (D10, A), R10 (D11, A), R11 (D12, A), R12 (D13, A), R13 (D14, A), R14 (D15, A) ; TODO D16 (A), D17 (A) ; sélecteur D1 (B) ; toutes des décisions automatiques autorisées par la consigne du lot (18.12.2026).

## Implementation Tasks

Synthesized from this review's findings. Each task derives from a specific
finding above. Run with Claude Code or Codex; checkbox as you ship. Effort ratios assumed: architecture ~5x, features ~30x, tests ~50x (human ÷ CC). Each task is folded into the matching task of `tasks.md`.

- [ ] **T1 (P1, human: ~1h / CC: ~10min)** — apps/intake — Put `receive` in `services.py`, sole writer of bons and remembered senders
  - Surfaced by: Step 0 — S1 (two modules wrote the bons), R1
  - Files: apps/intake/services.py, apps/intake/mailbox.py, apps/intake/views.py
  - Verify: `pytest tests/intake` ; only `services.py` creates or updates `ReceivedOrder` and `SenderMemory`
- [ ] **T2 (P1, human: ~30min / CC: ~5min)** — apps/interventions/photos.py — Make `decoding_turn(name, wait=None)` public, default wait read at call time
  - Surfaced by: Code quality — S2, photos.py:217, R2
  - Files: apps/interventions/photos.py, apps/intake/reading.py
  - Verify: `pytest tests/interventions/test_photos.py tests/interventions/test_field_screens.py` green without changes
- [ ] **T3 (P1, human: ~1h / CC: ~10min)** — apps/interventions — Public `request_form_page`; neutral blocks `form_intro` and `work_order_field`
  - Surfaced by: Code quality — S3, views.py:44 and request_form.html:46, R3
  - Files: apps/interventions/views.py, apps/interventions/templates/interventions/request_form.html, apps/intake/templates/intake/create_request.html
  - Verify: `pytest tests/interventions/test_create.py tests/interventions/test_edit.py` green without changes; create-from-bon tests
- [ ] **T4 (P1, human: ~3h / CC: ~15min)** — apps/intake/mailbox.py — Three tries for a failing e-mail (`pending_uid`, `pending_tries`); transient errors retried
  - Surfaced by: Architecture — A1 (CRITICAL), R4
  - Files: apps/intake/models.py, apps/intake/mailbox.py, tests/intake/
  - Verify: fake IMAP server tests: killed run, repeated exception, transient error
- [ ] **T5 (P1, human: ~2h / CC: ~10min)** — apps/intake — Database writes before file copies; nightly sweep of unreferenced files older than 2 days
  - Surfaced by: Architecture — A2, attachments.py:42-68, R5
  - Files: apps/intake/services.py, apps/intake/apps.py, tests/intake/
  - Verify: create and purge tests (error after copy, orphan file)
- [ ] **T6 (P2, human: ~30min / CC: ~5min)** — tests/ops — Contract test: relève variable names equal in `fildeau.py` and `intake_fetch`
  - Surfaced by: Architecture — A3, R6
  - Files: tests/ops/test_intake.py
  - Verify: `pytest tests/ops/test_intake.py`
- [ ] **T7 (P2, human: ~15min / CC: ~2min)** — apps/intake/reading.py — The relève waits up to 90 s for the decoding turn
  - Surfaced by: Architecture — A4, photos.py:74, R7
  - Files: apps/intake/reading.py, apps/intake/mailbox.py
  - Verify: relève test with the turn held by another process
- [ ] **T8 (P1, human: ~1h / CC: ~5min)** — apps/intake/pdftext.py — Bound the reader's outputs (stderr discarded, logging off, stdout over 1 MB refused)
  - Surfaced by: Code quality — Q1, R8
  - Files: apps/intake/reading.py, apps/intake/pdftext.py, tests/intake/
  - Verify: reader tests (warning flood, oversized output)
- [ ] **T9 (P2, human: ~30min / CC: ~5min)** — apps/intake — Duplicate flag through a Subquery annotation
  - Surfaced by: Performance — P1, R9
  - Files: apps/intake/services.py, apps/intake/views.py, tests/intake/
  - Verify: `django_assert_num_queries` on the inbox
- [ ] **T10 (P1, human: ~1h / CC: ~5min)** — apps/intake/mailbox.py — Check the status of every IMAP response
  - Surfaced by: Code quality — Q2, R10
  - Files: apps/intake/mailbox.py, tests/intake/
  - Verify: fake server answering `NO` and `BAD`
- [ ] **T11 (P1, human: ~1h / CC: ~5min)** — apps/intake/mailbox.py — Keep sanitized raw text when a header cannot be decoded
  - Surfaced by: Code quality — Q3, R11
  - Files: apps/intake/mailbox.py, tests/intake/
  - Verify: trapped-header fixtures
- [ ] **T12 (P1, human: ~1h / CC: ~5min)** — apps/intake/proposals.py — Linear regexes and a timed adversarial-text test
  - Surfaced by: Code quality — Q4, R12
  - Files: apps/intake/proposals.py, tests/intake/
  - Verify: analysis of 50,000 crafted characters under 1 s
- [ ] **T13 (P2, human: ~1h / CC: ~10min)** — scripts/smoke_image.py — Read a PDF with the isolated reader inside the production image
  - Surfaced by: Step 0 — S4 (distribution), R13
  - Files: scripts/smoke_image.py
  - Verify: CI image smoke step
- [ ] **T14 (P1, human: ~1h / CC: ~10min)** — tests — Regression contract: new badge and tab counts; V1 suites unchanged
  - Surfaced by: Test review — regression rule, R14
  - Files: tests/core/test_shell.py, tests/intake/
  - Verify: full suite green
- [ ] **T15 (P3, human: ~2d / CC: ~1h)** — follow-up — Microsoft 365 relève through OAuth (XOAUTH2)
  - Surfaced by: TODO D16
  - Files: docs/plans/backlog.md (follow-up line), specs/009-bons-regie/spec.md (« Suites »)
  - Verify: —
- [ ] **T16 (P3, human: ~4h / CC: ~20min)** — follow-up — Flag senders not confirmed by `Authentication-Results`
  - Surfaced by: TODO D17
  - Files: specs/009-bons-regie/spec.md (« Suites »)
  - Verify: —

## Completion summary (revue technique du 18.12.2026)

- Step 0: Scope Challenge — scope accepted as-is
- Reality rows: 7/7 applicable rows emitted (`PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=0 verdict=complete`), 0 unverified premises
- Architecture Review: 4 issues found (A1 à A4)
- Code Quality Review: 4 issues found (Q1 à Q4)
- Test Review: diagram produced, 26 gaps identified (chemins nouveaux, tous reliés aux tâches de test T004 à T021 ; contrat de non-régression R14)
- Performance Review: 1 issues found (P1)
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 2 items proposed to user (D16 et D17 ajoutés aux « Suites » ; décisions automatiques ; le projet n'a pas de `TODOS.md`)
- Failure modes: 0 critical gaps flagged
- Unresolved decisions: 0 in this review
- Outside voice: codex (CLI non installée) → relecteur natif de secours (sous-agent Plan), unavailable (aucun rapport complet en cinq minutes ; arrêté)
- Parallelization: 2 lanes, 0 parallel / 2 sequential
- Lake Score: 11/11 = answers picking a 10/10 option / answers scored for Completeness (D5 à D15 ; D2, D3, D4 : options de nature différente, non notées)

### Unresolved decisions

Unresolved decisions that may bite you later: none.

### Suppressed findings

- `specs/009-bons-regie/research.md` (R5) — proposer la régie d'après le domaine de l'expéditeur peut se tromper si deux régies partagent un hébergeur de messagerie ; couvert par la liste des domaines publics et l'expéditeur « ambigu » ; confiance 3/10, non retenu.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | `codex-plan-review` (codex → native Plan subagent fallback, plan-review) | Independent 2nd opinion | 1 | unavailable | no complete report within five minutes (18.12.2026); no findings |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN | 35 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** codex (CLI non installée) → relecteur natif de secours (sous-agent Plan), phase plan-review, unavailable (minuterie de cinq minutes finie la première, agent arrêté, aucun rapport complet) ; aucun constat extérieur ; aucune couverture extérieure revendiquée.
- **CROSS-MODEL:** sans objet — aucune revue extérieure terminée.
- **VERDICT:** aucune revue CLEAR — Eng Review ISSUES OPEN (35 constats : 9 d'architecture, de qualité et de performance traduits en décisions approuvées R4 à R12, et 26 trous de tests reliés aux tâches de test ; constats du Step 0 R1 à R3 et R13, contrat R14 ; 0 décision ouverte, 0 lacune critique) ; eng review required

NO UNRESOLVED DECISIONS
