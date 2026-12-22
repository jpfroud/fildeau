# Implementation Plan: Bons par e-mail : ce qu'il faut retaper

**Branch**: `l4a-interventions` (dossier `specs/026-bons-par-e-mail`) | **Date**: 2026-12-22 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/026-bons-par-e-mail/spec.md` (rang 2 de la répartition des manques ; complète la spéc. 009 ; décisions D-444 à D-448).

## Summary

Le bureau ne retape plus le contact sur place, son téléphone, l'étage et le problème d'un bon : ils sont lus dans le texte d'un PDF qui en a et dans le corps de l'e-mail qui l'apporte (si l'e-mail ne donne qu'un bon), proposés avec leur provenance et repris dans « Créer l'intervention », toujours modifiables, jamais inventés. Un e-mail sans pièce jointe (D-449) devient un bon à traiter qui garde son texte (texte seul, 5 000 caractères), pour le bureau seul ; « Créer l'intervention » le reprend ; texte et propositions personnelles s'effacent au traitement, et avec la ligne 90 jours après un classement sans suite.

Approche : tout dans l'application `apps/intake` existante. Un module `body.py` (corps de l'e-mail, HTML ramené au texte par la bibliothèque standard, nettoyage, partie du message) ; des fonctions pures de lecture dans `proposals.py` ; onze colonnes ajoutées à `ReceivedOrder` par une migration compatible (D-071) ; `services.create_request` sans fichier ; effacement au traitement et filet dans la purge ; fiche du bon et « Créer l'intervention » complétées. Aucune dépendance, aucune nouvelle route, aucune étape serveur.

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 (monolithe modulaire existant).

**Primary Dependencies**: bibliothèque standard seulement pour le nouveau code (`email`, `html.parser`, `unicodedata`, `re`) ; HTMX et feuille de style du projet pour les pages.

**Storage**: PostgreSQL 18 ; table `intake_receivedorder` (data-model.md) ; aucun fichier nouveau (le texte gardé est en base).

**Testing**: pytest et pytest-django sur PostgreSQL jetable ; faux serveur IMAP des essais (`tests/intake/fake_imap.py`) ; Playwright pour l'E2E (police de la CI, 390 et 1280 px) ; ruff.

**Target Platform**: serveur Linux (conteneur), navigateurs du bureau et du téléphone.

**Project Type**: application web (rendu serveur).

**Performance Goals**: la lecture du corps ne ralentit pas la relève de façon sensible : HTML lu jusqu'à 500 000 caractères, texte analysé jusqu'à 50 000, motifs linéaires ; la page « Bons reçus » ne charge pas les textes longs.

**Constraints**: D-071 (migration compatible avec la version en service, contrôlée par la CI) ; CodeQL sans alerte (motifs bornés, `py/polynomial-redos`) ; dépôt public (corpus fictif) ; nLPD (minimisation, bureau seulement, effacement) ; aucune exécution ni chargement depuis un e-mail.

**Scale/Scope**: une dizaine d'utilisateurs ; jusqu'à 300 e-mails relevés par jour (spéc. 009) ; 5 fichiers de code modifiés et 1 créé dans `apps/intake`, 2 gabarits, une règle de feuille de style, 1 migration.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principe | Avant la recherche | Après la conception |
|---|---|---|
| I. Produit vérifiable | Spéc. avec scénarios d'acceptation, critères mesurables (SC-001 à SC-007), choix consignés (D-444 à D-448). | Corpus fictif et essais par critère (R9, quickstart). Passe. |
| II. Simplicité et réversibilité | Pas de nouvelle application ni de dépendance. | Un module, des fonctions pures, des colonnes simples ; retour arrière : colonnes ignorées par l'ancienne version. Passe. |
| III. Sécurité et confidentialité | Bureau seulement côté serveur ; aucune donnée réelle. | Texte échappé, nettoyé (contrôles et bidirectionnels), jamais rendu en HTML ; minimisation et effacement (D-446) ; menaces TM-015 à TM-017 complétées. Passe. |
| IV. Tests et CI | Essais d'abord ; aucun seuil abaissé. | Unitaires, intégration, E2E ; contrôle de migration et CodeQL de la CI inchangés. Passe. |
| V. Chaîne de production | Aucune dépendance ajoutée. | Idem. Passe. |
| VI. Exploitation et données | Pas de remise à zéro ni de donnée de démonstration ajoutée. | Migration additive avec `db_default` (déploiement sans coupure) ; journal sans contenu ; purge étendue en filet. Passe. |
| VII. Responsabilité humaine | Tout est proposition vérifiée par le bureau. | Choix « à valider au premier usage » listés pour JP. Passe. |
| VIII. Connaissances et preuves | Spéc. 009 annotée (FR-004, FR-005, FR-013), D-172 complétée. | Menaces, décisions, `docs/plans/current.md` à jour à la livraison. Passe. |

Aucune violation : le tableau « Complexity Tracking » reste vide.

## Project Structure

### Documentation (this feature)

```text
specs/026-bons-par-e-mail/
├── spec.md              # Spécification (et clarifications D-444 à D-448)
├── plan.md              # Ce fichier
├── research.md          # Phase 0 : R1 à R9
├── data-model.md        # Phase 1 : colonnes, cycle de vie, préremplissage
├── quickstart.md        # Phase 1 : vérification à la main et essais
├── contracts/
│   ├── pages.md         # Routes et pages (fiche du bon, « Créer l'intervention »)
│   └── reading.md       # Fonctions de lecture (corps, nettoyage, propositions)
├── checklists/
│   └── requirements.md  # Qualité de la spécification
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
apps/intake/
├── body.py              # NOUVEAU : corps de l'e-mail, HTML en texte, nettoyage, partie du message
├── proposals.py         # contact_in, phones_in, floor_in, problem_in ; propose(text, sender, body)
├── mailbox.py           # Fetcher.process / store : corps tiré, passé si un seul bon
├── services.py          # store, store_problem (texte), create_request sans fichier, effacement, purge
├── views.py             # initial_for, _open_order (fichier exigé pour « Rattacher » seulement), messages
├── models.py            # colonnes ajoutées, ReadFrom, libellé ProposedFrom.TEXT
├── migrations/0002_message_text.py
└── templates/intake/
    ├── detail.html          # texte de l'e-mail, propositions et provenances, actions
    └── create_request.html  # bon sans fichier : texte repliable, sans « Ouvrir le bon »
apps/core/static/core/site.css   # .message-text
tests/intake/
├── samples.py           # corpus fictif (PDF et e-mails)
├── test_body.py         # NOUVEAU
├── test_proposals.py, test_mailbox.py, test_services.py, test_views.py
tests/e2e/test_intake.py # PDF fictif avec les quatre informations, 390 et 1280 px
docs/security/threat-model.md, docs/project/decisions.md, docs/plans/current.md
specs/009-bons-regie/spec.md     # renvois vers la spéc. 026 (faits)
```

**Structure Decision**: tout reste dans `apps/intake` (frontière de la spéc. 009) ; `body.py` est séparé de `mailbox.py` parce que `services.py` en a besoin et que `mailbox.py` importe déjà `services.py` (pas de cycle). Aucune autre application ne change.

## Tranches d'implémentation

Essais d'abord à chaque tranche, dans les conteneurs jetables du lot ; un commit par tranche.

1. **Lecture du corps** (R1 à R3) : `body.py` et `tests/intake/test_body.py`. Indépendant du reste.
2. **Lecture des quatre informations** (R4, R5) : `proposals.py`, corpus de `samples.py`, `test_proposals.py` (SC-001, SC-002, SC-006).
3. **Modèle, migration, relève, services** (R5 à R8) : colonnes et migration ; `mailbox` (un seul bon) ; `store`, `store_problem`, `create_request` sans fichier, `attach`, effacement, purge ; `test_mailbox.py` (l'essai « jamais le corps » devient « le corps d'un bon avec fichier n'est jamais gardé ; celui d'un bon sans fichier l'est, jamais au journal »), `test_services.py`, `tests/test_migration_safety.py` (SC-003 à SC-005).
4. **Pages** (contrat `pages.md`) : vues, gabarits, feuille de style ; `test_views.py` (texte échappé, lien inactif, préremplissage, 403 technicien) ; E2E `test_intake.py` (390 et 1280 px) ; captures 390, 820, 1180, 1280, 1440 px hors de Git (SC-007).
5. **Documents et envoi** : menaces TM-015 à TM-017, `docs/plans/current.md`, revue GStack, Gitleaks sur un clone nu, envoi dans la PR 77.

## Menaces (docs/security/threat-model.md)

- **TM-015** (bons reçus, fichiers piégés) : le corps HTML est un contenu non fiable de plus : analysé par la bibliothèque standard, borné (500 000 caractères), sans chargement ni exécution ; une erreur donne un texte vide ; le texte gardé est affiché échappé, sans lien actif.
- **TM-016** (boîte des bons, usurpation) : un expéditeur falsifié peut faire garder un texte et proposer un faux contact : rien n'est automatique, le bureau vérifie chaque proposition ; caractères de contrôle et bidirectionnels retirés (pas de texte qui se lit autrement qu'il n'est écrit) ; 5 000 caractères au plus par e-mail et 300 e-mails par jour (spéc. 009).
- **TM-017** (accès technicien) : le texte et les propositions personnelles sont des données personnelles : pages `@office` (403), jamais au journal, dans une notification, un export ou la recherche ; effacés au traitement (D-446).

## Pour JP

- Aucune étape serveur : migration additive, déployée sans coupure avec la PR qui la porte.
- À valider au premier usage : D-444 à D-448 (mots lus, priorité du contact sur place, deux numéros, texte gardé jusqu'au traitement, page « Créer l'intervention » d'un e-mail) ; les motifs se règlent sur de vrais bons sans jamais les mettre dans le dépôt.

## Complexity Tracking

Aucune violation de la constitution à justifier.

## Revue technique (/gstack-plan-eng-review, 22.12.2026)

Cible fixée : ce fichier (`specs/026-bons-par-e-mail/plan.md`), avec spec.md, research.md, data-model.md, contracts/pages.md, contracts/reading.md et quickstart.md ; code lu : `apps/intake/` (mailbox, services, views, proposals, models), `apps/interventions/forms.py`, `apps/core/migration_safety.py`, `tests/intake/`. Consigne d'autonomie de JP (18.12.2026) : chaque recommandation est appliquée sans question (décision automatique autorisée), consignée dans le registre ci-dessous et reportée dans les documents compagnons. Pas de document de conception GStack : la spécification clarifiée et research.md en tiennent lieu (offre de `/gstack-office-hours` écartée).

### Scope Challenge

- **Déjà là** : parcours des parties d'un e-mail (`mailbox.py:230` `_leaves`, 200 parties, messages transférés compris) et choix des pièces jointes (`mailbox.py:254` `attachments_of`) ; nettoyage des en-têtes (`mailbox.py:134` `clean`) ; propositions de la spéc. 009 (`proposals.py:236` `propose`, `:98` `lines_of`, bornes `:17-18`) ; changement d'état en un seul endroit (`services.py:195` `_close`) ; « Détacher ce bon » caché sans pièce jointe (`services.py:333` `joined_attachment`) ; comparaison d'étages (`directory.normalize.floor_key`) ; contrôle de migration de la CI (`migration_safety.py:102`, commande `pending_migrations`). `get_body()` de la bibliothèque standard n'existe qu'avec l'analyseur moderne, écarté par D-172 (coûteux sur des en-têtes piégés) : un parcours à nous reste nécessaire [Layer 1 : `email` en `compat32`, `html.parser`].
- **Moins de travail ?** Chaque partie sert une exigence (FR-001 à FR-016) ; le filet de la purge coûte une requête et couvre le déploiement sans coupure et le retour arrière (D-071) : gardé. Aucune coupe proposée.
- **Complexité** : 10 fichiers de code (`body.py` et la migration nouveaux ; proposals, mailbox, services, views, models ; deux gabarits ; site.css) et une classe nouvelle (`ReadFrom`) : la porte de complexité s'ouvre (8 fichiers ou plus). Question de structure (`plan-eng-review-structure`) décidée automatiquement : **arrangement d'origine** (R0). L'arrangement plus petit (fonctions du corps dans `proposals.py`, 9 fichiers) garde les engagements mais mêle la lecture du transport (MIME, HTML, jeux de caractères) à celle des informations et double `proposals.py` (249 lignes). Aucune coupe de fonctionnalité. Résultat : **scope accepted as-is**.
- **Recherche** (Aside absent ; recherche web, résultats non fiables, cités) : `html.parser` a eu une complexité quadratique sur des entrées malformées (CVE-2025-6069, corrigée en amont) et une autre dans l'analyse par petits morceaux (CVE-2026-15308, GH-153031) : d'où R4. Sources : [NVD CVE-2025-6069](https://nvd.nist.gov/vuln/detail/CVE-2025-6069), [correctif python3.14 CVE-2026-15308](https://git.almalinux.org/rpms/python3.14/src/branch/c10/00490-cve-2026-15308.patch).
- **TODOS.md** : absent du dépôt ; les suites sont dans la spéc. (« Suites ») et `docs/plans/backlog.md`.

REALITY: premise-table pass unverified=0 prémisses vérifiées dans le code apps/intake/mailbox.py:230 apps/intake/services.py:270 apps/intake/services.py:336 apps/core/migration_safety.py:102 apps/intake/proposals.py:17
REALITY: already-done pass aucun commit sur apps/intake depuis le 20.12.2026 dans origin/main ni origin/affichage-groupe apps/intake/services.py:265
REALITY: surface-check pass routes et commande lues (create_request, attach, detach, pending_migrations) apps/intake/urls.py:15 apps/core/management/commands/pending_migrations.py:1
REALITY: binding-decisions pass D-071, D-097, D-172 et D-444 à D-448 suivies, aucune décision de branche contraire docs/project/decisions.md:587
REALITY: numbers pass 11 colonnes, 10 fichiers, 50 et 300 e-mails, 50 000 et 500 caractères mesurés ; 500 000 caractères de HTML et 1 Mo par partie estimés specs/026-bons-par-e-mail/data-model.md:9 apps/intake/mailbox.py:56
REALITY: deferred-asks pass demande du rang 2 entière (quatre informations, e-mail sans pièce, bureau seul, effacement, rien pour les photos) ; effacement plus tôt que demandé (D-446) specs/026-bons-par-e-mail/spec.md:105
REALITY: pr-count pass une PR (77, lot L4a), pas de ship-policy specs/026-bons-par-e-mail/plan.md:103
REALITY: transaction-semantics finding effacement dans la transaction de création et de rattachement (R3), relève atomique inchangée apps/intake/services.py:264 apps/intake/mailbox.py:519

### 1. Architecture

Deux formes comparées pour le nouveau module : **A (retenue)** `body.py` : `leaves(message)`, `is_file_part(part)`, `visible(text)`, `body_of(message) -> str`, `clean(text) -> (str, bool)`, `message_part(text) -> str` : parcours MIME, jeux de caractères, HTML, caractères invisibles, coupure des citations derrière six fonctions sans dépendance dans `intake` ; **B** les mêmes fonctions dans `proposals.py`. A est plus profonde (une seule connaissance : ce que dit l'e-mail, en texte) ; B mêlerait transport et lecture. Écran des huit signaux sur A : deux parcours MIME et deux règles « est un fichier » (signaux 6 et 8) → R1 ; `_leaves` importée d'un autre module (signal 7) → rendue publique dans `body.py` (R1) ; liste des champs personnels recopiée en trois endroits (signal 8) → R3 ; 5 000 écrit à deux endroits (signal 8) → R5 ; règle des caractères invisibles en deux copies (signal 6) → R11 ; ni module creux, ni découpage dans le temps, et `body` qui traverse `store` puis `_create` y gagne une règle à chaque pas.

Flux de la relève, après la revue :

```
Fetcher.handle(uid)
  ├─ trop grand ou illisible ─────────► store_problem(problème)               aucun texte
  └─ message = compat32(octets)
       ├─ texte = body.body_of(message)          borné, jamais d'exception
       ├─ reçus = receive_parts(attachments_of(message), left)
       └─ Fetcher.store(reçus)                   reçus.body = texte
            ├─ un fichier, aucune ligne ─► services.store([bon], body=texte)     propositions : PDF, puis corps ; corps oublié
            ├─ une ligne, aucun fichier ─► services.store_problem(p, body=texte) propositions du corps ; message_text = clean(texte)
            └─ plusieurs bons ──────────► store(...) et store_problem(...)       sans corps (D-447, FR-014)
```

- [INFORMATIONAL] (confidence: 8/10) specs/026-bons-par-e-mail/research.md:7 — « Parcours borné à 200 parties (comme `mailbox._leaves`) » : un second parcours MIME et une seconde règle « cette partie est un fichier » (`mailbox.py:260` `is_file = bool(name) or disposition == "attachment" or declared == PDF`) ; s'ils divergent, une pièce jointe texte entre dans le texte gardé, ou une partie n'est ni corps ni pièce. → R1.
- [INFORMATIONAL] (confidence: 8/10) specs/026-bons-par-e-mail/plan.md:75 — « corps tiré, passé si un seul bon » ne dit pas par où passe le corps ; `services.py:45` `Envelope` promet « jamais le corps du message » et ses champs sont recopiés dans la ligne (`services.py:113` `**envelope.fields()`). → R2.
- [INFORMATIONAL] (confidence: 8/10) specs/026-bons-par-e-mail/data-model.md:39 — effacement écrit dans `create_request`, `attach` et la purge : trois copies d'une même liste de champs. → R3.
- [INFORMATIONAL] (confidence: 8/10) specs/026-bons-par-e-mail/research.md:8 — HTML non fiable analysé par `html.parser` sans dire comment l'alimenter ni l'éprouver (CVE-2025-6069, CVE-2026-15308). → R4.
- Sécurité : droits inchangés (`@office`, `tests/intake/test_views.py:44`), texte jamais rendu en HTML, aucune route ni dépendance nouvelle, rien d'envoyé au dehors.

Dispositions : R1, R2, R3, R4 acceptées (décision automatique).

### 2. Qualité du code

- [INFORMATIONAL] (confidence: 9/10) specs/026-bons-par-e-mail/spec.md:115 — FR-008 compte « plus de 10 pièces » parmi les e-mails sans pièce utilisable ; or `mailbox.py:307-309` crée alors 10 bons avec fichier et la ligne « plus de 10 » (de même un PDF et une photo HEIC : un bon et une ligne), et FR-014 interdit alors de garder le corps. Contradiction à lever, cas mixte à éprouver. → R8.
- [INFORMATIONAL] (confidence: 8/10) apps/intake/views.py:270 — `created_message(intervention.number, len(added) - 1)` suppose le bon en tête des pièces ajoutées ; sans fichier, le compte perd un document et le message annonce un bon joint qui n'existe pas (`views.py:222`). → R6.
- [INFORMATIONAL] (confidence: 8/10) apps/intake/views.py:208 et apps/intake/services.py:190 — le même message « il ne peut être que classé sans suite » écrit deux fois ; il devient faux pour « Créer l'intervention » et doit dire quoi faire pour « Rattacher ». → R7.
- [INFORMATIONAL] (confidence: 8/10) specs/026-bons-par-e-mail/research.md:14 — `clean(text, limit=5000)` et la description du formulaire (`apps/interventions/forms.py:160` `max_length=5000`) : deux 5 000 qui doivent rester égaux, problème proposé compris. → R5.
- [INFORMATIONAL] (confidence: 7/10) apps/intake/mailbox.py:134 — `clean` des en-têtes porte la règle des caractères invisibles (Cc en espace, autres C retirés, TM-016) ; `body.clean` en écrirait une seconde. Code partagé : appelants `mailbox.clean` (existant) et `body.clean` (prévu) ; `body.visible(text)` (Cc sauf retour à la ligne et tabulation en espace, autres C retirés) ; `mailbox.clean` = `visible` puis espaces réduits : même résultat qu'aujourd'hui pour un en-tête (les retours gardés sont réduits ensuite). Lignes : environ 6 retirées, 8 ajoutées, la boucle prévue de `body.clean` évitée ; essais existants des en-têtes inchangés. → R11.
- Erreurs : corps illisible → texte vide (research.md R1) ; `create_request` sans fichier ne passe plus par `_move_file`, qui copie `order.file` (`services.py:248`) : déjà dit par la recherche (R6), repris en tâche.

Dispositions : R5, R6, R7, R8, R11 acceptées (décision automatique).

### 3. Essais

Cadre : pytest-django sur PostgreSQL jetable, Playwright pour l'E2E (`manage.py`, `tests/`). Chaque trou ci-dessous a son essai prévu (research.md R9 et tâches) ; cartes de valeur dans le plan d'essais enregistré pour `/gstack-qa`.

```
CODE PATHS                                              USER FLOWS
[+] apps/intake/body.py (nouveau)                       [+] Bon PDF déposé avec les quatre informations
  ├── leaves()  [★★★ TESTED] parties, images            │   ├── [★★★ TESTED] dépôt d'un PDF → demande — tests/e2e/test_intake.py
  │             intégrées, transferts — test_mailbox.py  │   └── [GAP] [→E2E] (browser) quatre informations préremplies, 390 et 1280 px
  ├── body_of()                                         [+] E-mail sans pièce jointe
  │   ├── [GAP] texte brut ; alternative → texte brut   │   ├── [GAP] relève → ligne à traiter avec son texte (faux IMAP)
  │   ├── [GAP] HTML seul (tableaux, script, entités)   │   ├── [GAP] fiche → « Créer l'intervention » → demande sans bon joint
  │   ├── [GAP] partie nommée ou « attachment » écartée │   └── [GAP] double envoi → « déjà traité »
  │   ├── [GAP] message transféré compris               [+] Données personnelles
  │   ├── [GAP] jeu de caractères inconnu, octets faux  │   ├── [GAP] journal et notification sans texte ni proposition
  │   ├── [GAP] bornes 1 Mo, 50 000, 500 000            │   └── [★★★ TESTED] technicien 403 partout — test_views.py:44
  │   └── [GAP] HTML pathologique (CVE-2025-6069…)
  ├── visible() [★★  TESTED] en-têtes — test_mailbox.py
  ├── clean()   [GAP] contrôles, bidirectionnels, lignes vides, coupure, drapeau
  └── message_part() [GAP] citations, « a écrit », « -- », politesse, transfert gardé
[+] apps/intake/proposals.py
  ├── [★★★ TESTED] régie, référence, adresse — test_proposals.py
  ├── contact_in()  [GAP] groupes, priorité, deux noms, mots vides, civilités
  ├── phones_in()   [GAP] formats, près du contact, régie et fax exclus, deux numéros, plus de deux
  ├── floor_in()    [GAP] libellé, ordinaux, mots, rez, deux étages, sous-sol seul
  ├── problem_in()  [GAP] libellés, fin de passage, passages joints, 5 000
  └── propose()     [GAP] PDF d'abord, corps ensuite, provenance, régie lue dans le corps
[+] apps/intake/mailbox.py — Fetcher.store()
  ├── [GAP] un seul bon → corps passé
  ├── [GAP] deux PDF → aucun corps
  ├── [GAP] PDF + photo HEIC → ligne sans texte, aucun corps (FR-014, CRITICAL)
  └── [★★  TESTED] e-mail trop grand → ligne sans texte — test_mailbox.py:226
[+] apps/intake/services.py
  ├── store_problem(body) [GAP] texte nettoyé, coupé, drapeau
  ├── create_request()    [★★★ TESTED] avec fichier ; [GAP] sans fichier ; [GAP] effacement
  ├── attach()            [GAP] refus sans fichier, nouveau message ; [GAP] effacement
  ├── dismiss(), restore() [GAP] texte et propositions gardés
  ├── detach()            [GAP] revient sans propositions personnelles ; [GAP] bon sans fichier refusé
  └── purge()             [★★★ TESTED] 90 jours ; [GAP] filet sur les bons traités
[+] apps/intake/views.py
  ├── detail          [GAP] provenances, texte échappé, coupure dite, actions
  ├── create_request  [GAP] GET : repli ouvert, sans « Ouvrir le bon », description préremplie
  │                   [GAP] POST : demande et message de réussite
  ├── attach          [GAP] message d'un bon sans fichier
  ├── initial_for()   [GAP] nom, rôle (défaut si vide), téléphone, étage, description
  └── inbox           [GAP] le texte n'est ni lu ni montré
[+] constante 5 000   [GAP] égale à la longueur de la description du formulaire
[+] migration 0002    [★★★ TESTED] compatibilité contrôlée par la CI — tests/test_migration_safety.py

COVERAGE: 9/47 paths tested (19%)  |  Code paths: 7/40 (18%)  |  User flows: 2/7 (29%)
QUALITY: ★★★:7 ★★:2 ★:0  |  GAPS: 38 (1 E2E, 0 eval)
```

Legend: ★★★ behavior + edge + error  |  ★★ happy path  |  ★ smoke check
[→E2E] = needs integration test  |  [→EVAL] = needs LLM eval

Contrat de non-régression (R9, décision automatique) : trois essais changent, avec une différence voulue et dite ; le reste du comportement des bons avec fichier ne bouge pas.
1. `tests/intake/test_services.py:214` (une ligne sans fichier ne devient pas une demande) → une ligne « aucune pièce jointe » devient une demande sans pièce « Bon de travail », une ligne dont une pièce a été écartée reste refusée (D-449) ; `attach` la refuse toujours (code `NO_FILE`, nouveau message).
2. `tests/intake/test_views.py:222` (seulement classer) → gardé tel quel pour sa ligne HEIC (classer seulement, création refusée, D-449) ; un essai nouveau pour une ligne « aucune pièce jointe » : la fiche montre « Créer l'intervention », jamais « Rattacher » ; le fichier reste 404 ; « Créer l'intervention » répond 200.
3. `tests/intake/test_mailbox.py:57` (jamais le corps) → le corps d'un e-mail qui donne un bon avec fichier n'est gardé nulle part ; celui d'une ligne seule l'est dans `message_text` seulement ; jamais dans le journal ni une notification (marqueurs aussi dans le nom, le téléphone et le problème proposés).
Inchangés, et gardés par les essais existants : bon joint en « Bon de travail » à la création et au rattachement, « Détacher ce bon », purge à 90 jours, 403 du technicien.

E2E : dépôt d'un PDF fictif avec les quatre informations, 390 et 1280 px. Le bon sans fichier n'existe que par la relève et aucune donnée de démonstration n'en crée (aucun `seed_demo*` ne touche `intake`) : essais de vues et QA du navigateur. Pas d'évaluation de modèle de langue. Essais rendus caducs : aucun (trois réécrits ci-dessus).

Dispositions : R9 acceptée (décision automatique) ; les 38 trous sont du travail prévu (tranches 1 à 4).

### 4. Performance

- [INFORMATIONAL] (confidence: 8/10) specs/026-bons-par-e-mail/plan.md:29 — « CodeQL sans alerte (motifs bornés, py/polynomial-redos) ». Prior learning applied: codeql-pr-overlay-misses-alerts (confidence 9/10, from 2026-12-19) : l'analyse CodeQL d'une PR est incrémentale et a laissé passer `py/polynomial-redos` (PR 53) ; seule une analyse complète de la branche le prouve avant la fusion. → R10.
- Échelle : 50 e-mails par passe (`mailbox.py:56`), 300 par jour (`mailbox.py:57`) ; HTML lu jusqu'à 500 000 caractères [estimated], texte 50 000 (`proposals.py:17`) ; « Bons reçus » diffère `message_text` et `proposed_problem` (data-model.md). Rien d'autre.

Dispositions : R10 acceptée (décision automatique).

### Voix extérieure

OUTSIDE VOICE (Claude subagent): agent « Plan » en lecture seule, même modèle (Claude), lancé le 22.12.2026 avec une minuterie de 300 s ; rapport complet reçu en 265 s (`VERDICT: FINDINGS`) ; la minuterie était finie quand l'arrêt a été demandé (TaskStop : « not running »). Ce n'est pas l'avis d'un autre modèle (Codex n'est pas installé).

| # | Gravité | Constat | Suite |
|---|---|---|---|
| V1 | Haute | « Créer l'intervention » permis pour toute ligne sans fichier : le vrai bon d'une photo HEIC, d'une pièce trop grande ou d'un type non lu serait perdu, et rien ne permet de le joindre ensuite (`attach` et `detach` exigent un fichier) | R12, D-449 : seule une ligne « aucune pièce jointe » |
| V2 | Haute | Relances et réponses sans pièce jointe : doublons faciles, aucun rappel des interventions existantes (`with_duplicates` ignore les lignes sans empreinte) | R13, D-449 : interventions proches sur la fiche |
| V3 | Moyenne | Essais HTML pathologiques sans délai réel (`pytest-timeout` absent) ; une analyse qui pend ne lève rien | R14 : durée mesurée dans l'essai |
| V4 | Moyenne | Toute partie texte non fichier entre dans le corps : `text/calendar`, `text/vcard` (`TEL:`, `FN:`), `text/rfc822-headers` | R15 : `text/plain` et `text/html` seulement |
| V5 | Moyenne | FR-006 promet le corps pour une photo ; plusieurs photos font plusieurs bons, et D-447 écarte alors le corps | R16 : FR-006 le dit |
| V6 | Moyenne | SC-001 et SC-002 mesurés sur un corpus fictif écrit avec les motifs | R17 : gardé ; mesure sur de vrais bons en suite possible |
| V7 | Basse | L'effacement ne touche ni l'objet de l'e-mail ni le nom du fichier | R18 : FR-012 le dit |
| V8 | Basse | Pas d'E2E pour le parcours sans fichier | R19 : gardé (essais de vues et QA au navigateur) |
| V9 | Basse | `services.store(…, body=)` reçoit une liste | R20 : un corps avec plus d'un bon est refusé |

Tension entre les deux revues : aucune contradiction. V1, V2 et V4 resserrent R1 et R8 (même parcours, règle plus étroite), V3 précise R4, V9 précise R2. Documents mis à jour : spec.md (FR-006, FR-008, FR-010, FR-012, cas limites, suites), research.md, data-model.md, contracts/pages.md, decisions.md (D-449).

## Decision ledger

### R0: structure (plan-eng-review-structure)
Finding: porte de complexité (10 fichiers de code, 1 classe nouvelle), reviewer: plan-eng-review
Plan baseline: arrangement d'origine (« Project Structure »)
Runtime evidence: `mailbox.py:208` importe `services` ; `proposals.py` fait 249 lignes
Comparison grid: | Choix | Actuel | A | B | — | R0 structure | origine | origine (10 fichiers, `body.py`) | plus petit (9 fichiers, corps dans `proposals.py`) |
Question D1: Garder la lecture du corps dans un `body.py` à part, ou la mettre dans `proposals.py` ? Recommandation : A. Pending remedies not decided here: R1 à R11.
Header: Structure
Options:
A) Original arrangement — `body.py` pour le transport (MIME, HTML, nettoyage), `proposals.py` pour les informations.
B) Smaller arrangement — mêmes fonctions dans `proposals.py` : un fichier de moins, deux connaissances mêlées.
State: approved
Actual answer: A) Original arrangement — décision automatique (consigne d'autonomie de JP du 18.12.2026)
Accepted scope: arrangement d'origine

### R1: un seul parcours MIME, une seule règle « est un fichier »
Finding: 1, INFORMATIONAL, 8/10, research.md:7 ; `mailbox.py:230` `_leaves`, `:260` `is_file = ...` ; reviewer: plan-eng-review
Plan baseline: `body_of` parcourt lui-même 200 parties « comme `_leaves` »
Runtime evidence: `_leaves` descend dans `message/rfc822` (charge utile en liste) ; `attachments_of` décide seul ce qui est un fichier
Comparison grid: | R1 | deux parcours, deux règles | A : `leaves` et `is_file_part` dans `body.py`, utilisés par `attachments_of` et `body_of` | B : deux parcours |
Question D2: Un seul parcours des parties et une seule règle « est un fichier » pour les pièces et pour le corps ? Recommandation : A.
Header: Parcours MIME
Options:
A) Un seul parcours — `body.leaves` donne `(partie, related, alternative)` ; `is_file_part` partagé.
B) Deux parcours — `body_of` a le sien, à garder égal à `_leaves` à la main.
State: approved
Actual answer: A — décision automatique (consigne d'autonomie de JP du 18.12.2026)
Accepted scope: `body.leaves` (ex-`mailbox._leaves`, avec `MAX_PARTS`) donne pour chaque partie finale `(partie, related, alternative)`, `alternative` désignant le plus proche `multipart/alternative` englobant ; `body.is_file_part(part)` (nom, `attachment` ou PDF) sert `attachments_of` et `body_of` ; `body_of` garde, dans chaque groupe `alternative`, la partie `text/plain`, sinon `text/html`, et toute autre partie texte non-fichier (message transféré compris) ; essais existants de `test_mailbox.py` verts sans changement ; essai : un `.txt` joint n'entre pas dans le texte, un transfert en HTML derrière un mot en texte brut y entre.

### R2: le corps voyage dans `Received`, jamais dans `Envelope`
Finding: 2, INFORMATIONAL, 8/10, plan.md:75 ; `services.py:45` (« jamais le corps du message »), `services.py:113` `**envelope.fields()` ; reviewer: plan-eng-review
Plan baseline: « corps tiré, passé si un seul bon » (chemin non dit)
Runtime evidence: tout champ d'`Envelope` est recopié dans la ligne
Comparison grid: | R2 | non dit | A : `Received.body`, passé en argument nommé `body=` à `store` et `store_problem` si un seul bon | B : champ `body` dans `Envelope` |
Question D3: Par où passe le corps entre la relève et les services ? Recommandation : A.
Header: Corps relevé
Options:
A) Dans `Received` — règle « un seul bon » en un endroit, `Envelope` inchangée.
B) Dans `Envelope` — un champ de plus, au risque d'être recopié dans la ligne.
State: approved
Actual answer: A — décision automatique (consigne d'autonomie de JP du 18.12.2026)
Accepted scope: `Received.body` et `Received.single` (un fichier sans ligne, ou une ligne sans fichier) ; `Fetcher.store` passe `body=received.body if received.single else ""` ; le corps est tiré avant le calcul de `left` ; `Envelope` inchangée ; essais : un bon → corps lu ; deux PDF → aucun ; un PDF et une photo HEIC → aucun corps, ligne sans texte.

### R3: une seule liste des champs personnels, effacée par `_close`
Finding: 3, INFORMATIONAL, 8/10, data-model.md:39 ; `services.py:195` `_close` ; reviewer: plan-eng-review
Plan baseline: effacement écrit dans `create_request`, `attach` et la purge
Runtime evidence: `_close` sert `create_request`, `attach` et `dismiss`
Comparison grid: | R3 | trois listes | A : `ReceivedOrder.PERSONAL_FIELDS`, effacés par `_close` vers « Demande créée » ou « Rattaché » et par la purge, depuis la même liste | B : trois listes |
Question D4: Une seule liste des champs personnels, effacée en un seul endroit du traitement ? Recommandation : A.
Header: Effacement
Options:
A) Une liste, `_close` — la purge lit la même liste.
B) Trois listes — à tenir égales à la main.
State: approved
Actual answer: A — décision automatique (consigne d'autonomie de JP du 18.12.2026)
Accepted scope: constante `PERSONAL_FIELDS` sur le modèle (texte, coupure, nom, rôle, téléphone, problème et leurs provenances) ; `_close` les vide et les ajoute à `update_fields` pour « Demande créée » et « Rattaché » seulement ; la purge vide ces champs des bons traités qui en ont encore et le compte dans son message, sans contenu ; essais : chaque champ de la liste vide après création, rattachement et purge ; « Classer » et « Remettre à traiter » n'y touchent pas.

### R4: HTML non fiable : un seul passage, bornes, essais pathologiques
Finding: 4, INFORMATIONAL, 8/10, research.md:8 ; CVE-2025-6069, CVE-2026-15308 (recherche web) ; reviewer: plan-eng-review
Plan baseline: `html.parser`, 500 000 caractères au plus, exception → texte vide
Runtime evidence: image `python:3.14-slim-trixie` épinglée par empreinte (`Dockerfile:11`)
Comparison grid: | R4 | non dit | A : un seul `feed()` puis `close()`, texte coupé avant, essais pathologiques | B : rien de plus |
Question D5: Comment alimenter et éprouver l'analyseur HTML sur un e-mail piégé ? Recommandation : A.
Header: HTML piégé
Options:
A) Un passage et des essais — jamais par morceaux ; entrées pathologiques éprouvées.
B) Tel que prévu — bornes seules.
State: approved
Actual answer: A — décision automatique (consigne d'autonomie de JP du 18.12.2026)
Accepted scope: `html_text` coupe le HTML à 500 000 caractères, l'analyse en un seul `feed()` suivi de `close()` (`convert_charrefs=True`), toute exception → texte vide ; essais : commentaire non fermé, suites de « < », références de caractère sans fin, balises imbriquées, 500 000 caractères chacun, rendent une chaîne (une analyse quadratique ferait expirer l'essai) ; l'image de base suit les versions correctives de Python (Dependabot).

### R5: une seule longueur de 5 000
Finding: 5, INFORMATIONAL, 8/10, research.md:14 ; `apps/interventions/forms.py:160` `max_length=5000` ; reviewer: plan-eng-review
Plan baseline: `clean(text, limit=5000)`, problème proposé coupé à 5 000
Runtime evidence: la description de la demande accepte 5 000 caractères
Comparison grid: | R5 | deux 5 000 | A : `body.KEPT`, et un essai qui échoue si la description du formulaire change sans elle | B : deux nombres |
Question D6: Lier la longueur du texte gardé à celle de la description ? Recommandation : A.
Header: Longueur
Options:
A) Une constante vérifiée — l'essai échoue si les deux divergent.
B) Deux nombres — égaux par chance.
State: approved
Actual answer: A — décision automatique (consigne d'autonomie de JP du 18.12.2026)
Accepted scope: `body.KEPT = 5000` pour le texte gardé et le problème proposé ; essai d'égalité avec `RequestForm.base_fields["description"].max_length`.

### R6: message de réussite d'un bon sans fichier
Finding: 6, INFORMATIONAL, 8/10, `views.py:270` `len(added) - 1`, `views.py:222` ; reviewer: plan-eng-review
Plan baseline: contrats/pages.md : « Intervention <numéro> enregistrée. » ou avec n document(s)
Runtime evidence: `create_request` rend le bon joint en tête des pièces ajoutées
Comparison grid: | R6 | compte faux sans fichier | A : `had_file` retenu avant l'appel, `created_message(number, others, with_bon)` | B : tel quel |
Question D7: Comment compter les documents joints et dire le message quand le bon n'a pas de fichier ? Recommandation : A.
Header: Message
Options:
A) Compte selon le fichier — trois phrases éprouvées.
B) Tel quel — un document perdu et un bon annoncé à tort.
State: approved
Actual answer: A — décision automatique (consigne d'autonomie de JP du 18.12.2026)
Accepted scope: la vue retient `had_file = order.has_file` avant l'appel ; `others = len(added) - (1 if had_file else 0)` ; phrases : « Intervention N enregistrée. », « Intervention N enregistrée, avec n document(s) en pièce(s) jointe(s). », et les deux phrases d'aujourd'hui avec le bon ; essais des trois cas.

### R7: un seul message « sans fichier »
Finding: 7, INFORMATIONAL, 8/10, `views.py:208`, `services.py:190` ; reviewer: plan-eng-review
Plan baseline: research.md R6 : « créez l'intervention ou classez-le sans suite » pour « Rattacher »
Runtime evidence: le même texte écrit dans la vue et dans le service
Comparison grid: | R7 | deux copies | A : `services.NO_FILE_MESSAGE`, `_open_order(request, pk, need_file=...)` | B : deux copies |
Question D8: Un seul message pour un bon sans fichier, et le fichier exigé pour « Rattacher » seulement ? Recommandation : A.
Header: Sans fichier
Options:
A) Un message, une option — `need_file` vrai pour « Rattacher » seulement.
B) Deux copies à changer ensemble.
State: approved
Actual answer: A — décision automatique (consigne d'autonomie de JP du 18.12.2026)
Accepted scope: `services.NO_FILE_MESSAGE` « Ce bon n'a pas de fichier : créez l'intervention ou classez-le sans suite. » utilisé par `_require_file` et `_open_order(request, pk, need_file=True)` (« Rattacher ») ; « Créer l'intervention » appelle `_open_order(..., need_file=False)`.

### R8: FR-008 et les e-mails mixtes
Finding: 8, INFORMATIONAL, 9/10, spec.md:115 ; `mailbox.py:307-309` ; reviewer: plan-eng-review
Plan baseline: FR-008 : « plus de 10 pièces » parmi les e-mails sans pièce utilisable
Runtime evidence: plus de 10 pièces donnent 10 bons avec fichier et une ligne ; un PDF et une photo HEIC, un bon et une ligne
Comparison grid: | R8 | FR-008 contredit FR-014 | A : FR-008 = « un e-mail qui ne donne aucun bon avec fichier », cas mixte éprouvé | B : tel quel |
Question D9: Quand une ligne sans fichier garde-t-elle le texte de l'e-mail ? Recommandation : A.
Header: E-mails mixtes
Options:
A) Seulement sans bon avec fichier — FR-008 réécrite, FR-014 intacte.
B) Tel quel — règle contradictoire.
State: approved
Actual answer: A — décision automatique (consigne d'autonomie de JP du 18.12.2026)
Accepted scope: FR-008 réécrite (aucune pièce jointe, ou seulement des pièces non lues, trop grandes ou HEIC ; « plus de 10 » retiré) ; essai du cas mixte (un bon avec fichier, une ligne sans texte, corps non lu).

### R9: contrat de non-régression
Finding: 9, CRITICAL (règle de non-régression), 9/10, `test_services.py:214`, `test_views.py:222`, `test_mailbox.py:57` ; reviewer: plan-eng-review
Plan baseline: research.md R9 (« l'essai jamais le corps devient… »)
Runtime evidence: trois essais figent le comportement d'aujourd'hui
Comparison grid: | R9 | un essai réécrit nommé | A : trois essais réécrits avec la différence voulue, comportement des bons avec fichier gardé | B : réécrire au fil de l'eau |
Question D10: Quels comportements garder et lesquels changer dans les trois essais qui figent l'état actuel ? Recommandation : A.
Header: Non-régression
Options:
A) Contrat écrit — trois différences voulues, le reste gardé (section « 3. Essais »).
B) Au fil de l'eau — sans contrat.
State: approved
Actual answer: A — décision automatique (consigne d'autonomie de JP du 18.12.2026)
Accepted scope: les trois réécritures et les comportements gardés de la section « 3. Essais ».

### R10: preuve CodeQL complète avant la fusion
Finding: 10, INFORMATIONAL, 8/10, plan.md:29 ; enseignement `codeql-pr-overlay-misses-alerts` ; reviewer: plan-eng-review
Plan baseline: « CodeQL sans alerte » par l'analyse de la PR
Runtime evidence: analyse incrémentale de PR muette sur `py/polynomial-redos` (PR 53)
Comparison grid: | R10 | analyse de PR seule | A : une analyse complète de la branche, lue une fois | B : analyse de PR seule |
Question D11: Prouver l'absence d'alerte ReDoS par une analyse complète avant la fusion ? Recommandation : A.
Header: CodeQL
Options:
A) Analyse complète — `gh workflow run ci.yml --ref l4a-interventions`, lue une fois.
B) Analyse de PR — incrémentale.
State: approved
Actual answer: A — décision automatique (consigne d'autonomie de JP du 18.12.2026)
Accepted scope: après l'envoi, une exécution de la CI sur la branche (analyse complète, `codeql_threshold.py`), lue une fois, sans attente en boucle.

### R11: une seule règle des caractères invisibles
Finding: 11, INFORMATIONAL, 7/10, `mailbox.py:134` `clean` ; reviewer: plan-eng-review
Plan baseline: research.md R2 : règle propre à `body.clean`
Runtime evidence: `mailbox.clean` : Cc en espace, autres catégories C retirées
Comparison grid: | R11 | deux règles | A : `body.visible`, utilisée par `mailbox.clean` et `body.clean` | B : deux règles |
Question D12: Une seule règle des caractères invisibles pour les en-têtes et le texte gardé ? Recommandation : A.
Header: Invisibles
Options:
A) Une règle — `body.visible`, en-têtes inchangés.
B) Deux règles — à tenir égales.
State: approved
Actual answer: A — décision automatique (consigne d'autonomie de JP du 18.12.2026)
Accepted scope: `body.visible(text)` (Cc sauf retour à la ligne et tabulation en espace, autres catégories C retirées) ; `mailbox.clean` = `visible` puis espaces réduits et coupe ; `body.clean` part de `visible` ; essais des en-têtes existants verts sans changement.

### R12: seule une ligne « aucune pièce jointe » devient une intervention
Finding: V1, haute, voix extérieure ; `services.py:188` `_require_file`, `models.py:35-41` (raisons)
Plan baseline: toute ligne sans fichier (R7 : `need_file=False`)
Runtime evidence: `attach` et `detach` exigent un fichier ; une pièce écartée (HEIC, trop grande, type non lu) est le vrai bon
Comparison grid: | R12 | toute ligne | A : « aucune pièce jointe » seulement | B : toute ligne |
Question D13: Quelles lignes sans fichier peuvent devenir une intervention ?
Header: Ligne sans fichier
Options:
A) Apply this change — une ligne « aucune pièce jointe » seulement ; les autres restent comme dans la spéc. 009
B) Keep this row's current value — toute ligne sans fichier
C) Investigate before choosing — rien de plus à lire : le code cité suffit.
D) Defer this proposed change only — laisse la ligne ouverte.
State: approved
Actual answer: A — décision automatique (consigne d'autonomie de JP du 18.12.2026)
Accepted scope: `ReceivedOrder.can_create` : fichier présent, ou ligne `Problem.NO_ATTACHMENT` ; `_require_file` devient la règle de création (`NO_FILE_MESSAGE` pour les autres lignes) ; seul ce cas garde le texte (`reads_body`) ; essais : HEIC, trop grand, type non lu, e-mail trop grand ou illisible → refus et aucun texte ; FR-008 et D-449.

### R13: interventions proches sur la fiche d'une ligne sans fichier
Finding: V2, haute, voix extérieure ; `models.py:67-71` `with_duplicates` ; `views.py:285` `_candidates`
Plan baseline: aucun rappel
Runtime evidence: une relance sans pièce jointe n'a pas d'empreinte : aucun signal de doublon
Comparison grid: | R13 | rien | A : cinq interventions proches, classées comme pour « Rattacher » | B : rien |
Question D14: La fiche d'une ligne sans fichier montre-t-elle les interventions proches ?
Header: Doublons
Options:
A) Apply this change — cinq au plus, même immeuble puis même régie, avec lien
B) Keep this row's current value — rien de plus
C) Investigate before choosing — rien de plus à lire : le code cité suffit.
D) Defer this proposed change only — laisse la ligne ouverte.
State: approved
Actual answer: A — décision automatique (consigne d'autonomie de JP du 18.12.2026)
Accepted scope: fiche d'une ligne sans fichier : « Déjà une intervention ? », cinq au plus, par `_candidates` (même immeuble, puis même régie), lien vers chacune ; rien si aucune ; essais : immeuble proposé, régie seule, aucune ; FR-010 et D-449.

### R14: durée mesurée des essais HTML pathologiques
Finding: V3, moyenne, voix extérieure ; `pyproject.toml` sans `pytest-timeout`
Plan baseline: « l'essai dépasserait son délai »
Runtime evidence: aucun délai d'essai configuré ; une analyse qui pend ne lève rien
Comparison grid: | R14 | aucun délai | A : durée mesurée (`time.perf_counter`) sous une borne large | B : sans mesure |
Question D15: Les essais pathologiques mesurent-ils leur durée ?
Header: Durée HTML
Options:
A) Apply this change — durée mesurée, borne large (5 s pour 500 000 caractères)
B) Keep this row's current value — sans mesure
C) Investigate before choosing — rien de plus à lire : le code cité suffit.
D) Defer this proposed change only — laisse la ligne ouverte.
State: approved
Actual answer: A — décision automatique (consigne d'autonomie de JP du 18.12.2026)
Accepted scope: chaque entrée pathologique de R4 mesure sa durée et échoue au-delà de 5 s ; aucune dépendance nouvelle ; la version de Python de l'image suit les correctifs (Dependabot), notée au relevé QA.

### R15: seules les parties `text/plain` et `text/html` sont du corps
Finding: V4, moyenne, voix extérieure
Plan baseline: « toute autre partie texte non-fichier » (R1)
Runtime evidence: `text/vcard` porte `TEL:` et `FN:` : numéro de l'expéditeur proposé comme celui du locataire
Comparison grid: | R15 | tout `text/*` | A : `text/plain` et `text/html` | B : tout `text/*` |
Question D16: Quels types de parties forment le corps ?
Header: Types du corps
Options:
A) Apply this change — `text/plain` et `text/html` seulement
B) Keep this row's current value — tout `text/*` non fichier
C) Investigate before choosing — rien de plus à lire : le code cité suffit.
D) Defer this proposed change only — laisse la ligne ouverte.
State: approved
Actual answer: A — décision automatique (consigne d'autonomie de JP du 18.12.2026)
Accepted scope: `body_of` ne garde que `text/plain` et `text/html` ; essais : `text/calendar` et `text/vcard` en ligne n'entrent pas dans le texte ni dans les propositions.

### R16: FR-006 dit la limite des photos
Finding: V5, moyenne, voix extérieure ; spec.md FR-006
Plan baseline: « le corps donne les propositions d'une photo »
Runtime evidence: plusieurs photos font plusieurs bons : D-447 écarte le corps
Comparison grid: | R16 | promesse large | A : FR-006 dit « si l'e-mail ne donne que ce bon » | B : texte actuel |
Question D17: FR-006 dit-il la limite de plusieurs photos ?
Header: Photos
Options:
A) Apply this change — texte précisé
B) Keep this row's current value — texte actuel
C) Investigate before choosing — rien de plus à lire : le code cité suffit.
D) Defer this proposed change only — laisse la ligne ouverte.
State: approved
Actual answer: A — décision automatique (consigne d'autonomie de JP du 18.12.2026)
Accepted scope: FR-006 précisé ; aucun changement de code.

### R17: corpus fictif gardé ; mesure sur de vrais bons en suite possible
Finding: V6, moyenne, voix extérieure ; spec.md SC-001, SC-002
Plan baseline: corpus fictif
Runtime evidence: le dépôt public interdit les vrais bons ; le premier usage valide les décisions
Comparison grid: | R17 | fictif | A : commande locale de comptes | B : fictif, suite notée |
Question D18: Faut-il une commande de mesure sur de vrais bons dans ce lot ?
Header: Mesure réelle
Options:
A) Apply this change — commande locale qui ne montre que des comptes
B) Keep this row's current value — corpus fictif ; suite notée
C) Investigate before choosing — rien de plus à lire : le code cité suffit.
D) Defer this proposed change only — laisse la ligne ouverte.
State: approved
Actual answer: B — décision automatique (consigne d'autonomie de JP du 18.12.2026)
Accepted scope: corpus fictif ; « Plus tard » dans les suites de la spéc. ; point « Pour JP ».

### R18: FR-012 dit ce qui reste après l'effacement
Finding: V7, basse, voix extérieure ; `services.py:421-424`
Plan baseline: « propositions personnelles effacées »
Runtime evidence: objet et nom du fichier restent (spéc. 009)
Comparison grid: | R18 | non dit | A : FR-012 et TM-017 le disent | B : non dit |
Question D19: FR-012 dit-il que l'objet et le nom du fichier restent ?
Header: Effacement
Options:
A) Apply this change — le dire
B) Keep this row's current value — ne rien dire
C) Investigate before choosing — rien de plus à lire : le code cité suffit.
D) Defer this proposed change only — laisse la ligne ouverte.
State: approved
Actual answer: A — décision automatique (consigne d'autonomie de JP du 18.12.2026)
Accepted scope: FR-012 précisé ; TM-017 le dit à la mise à jour des menaces ; aucun changement de code.

### R19: pas d'E2E pour le parcours sans fichier
Finding: V8, basse, voix extérieure ; `tests/e2e/test_intake.py:31-38`
Plan baseline: essais de vues et QA au navigateur
Runtime evidence: l'E2E n'a pas d'accès à la base et aucune graine ne crée de bon reçu
Comparison grid: | R19 | vues + QA | A : graine de bons | B : vues + QA |
Question D20: Faut-il une graine de bons reçus pour un E2E sans fichier ?
Header: E2E sans fichier
Options:
A) Apply this change — graine nouvelle
B) Keep this row's current value — essais de vues et QA au navigateur
C) Investigate before choosing — rien de plus à lire : le code cité suffit.
D) Defer this proposed change only — laisse la ligne ouverte.
State: approved
Actual answer: B — décision automatique (consigne d'autonomie de JP du 18.12.2026)
Accepted scope: essais de vues (création, refus, effacement) et QA au navigateur avec un bon sans fichier fictif ; aucune graine.

### R20: un corps avec plus d'un bon est refusé
Finding: V9, basse, voix extérieure
Plan baseline: règle « un seul bon » chez l'appelant seulement
Runtime evidence: `services.store` reçoit une liste
Comparison grid: | R20 | appelant seul | A : refus dans `store` | B : appelant seul |
Question D21: `services.store` refuse-t-il un corps avec plus d'un bon ?
Header: Garde du corps
Options:
A) Apply this change — `ValueError` si `body` et plus d'un bon
B) Keep this row's current value — appelant seul
C) Investigate before choosing — rien de plus à lire : le code cité suffit.
D) Defer this proposed change only — laisse la ligne ouverte.
State: approved
Actual answer: A — décision automatique (consigne d'autonomie de JP du 18.12.2026)
Accepted scope: `services.store` lève `ValueError` si `body` est donné avec plus d'un bon ; essai.

Approval readiness: PASS — R0 à R20 : chaque ligne porte sa réponse (décision automatique, consigne d'autonomie de JP du 18.12.2026) ; R17 et R19 gardent la valeur du plan (B) ; contrat de non-régression R9 repris tel quel.

### Ce qui existe déjà

- La relève (`mailbox.py`) : en-têtes nettoyés, pièces lues, limites de taille et de parties, doublons, ligne sans fichier avec sa raison ; le corps n'est pas lu aujourd'hui.
- Les propositions (`proposals.py`) : régie, référence, adresse ; « Créer l'intervention » prérempli par `initial_for`.
- Les services du bon : verrou de ligne, création, rattachement, classement, remise, détachement, purge à 90 jours ; journal sans contenu.
- La règle de « Rattacher » (`views._candidates`), reprise pour les interventions proches.

### Hors périmètre

- Lecture des photos et des PDF scannés (D-097, aucune reconnaissance de texte).
- Autres langues que le français ; « Rattacher » pour une ligne sans fichier ; texte gardé pour une ligne dont une pièce a été écartée (D-449).
- E2E du parcours sans fichier (R19) ; mesure sur de vrais bons (R17, suite possible).

### Défaillances

- E-mail piégé (HTML pathologique) : borne de 500 000 caractères, un seul passage, essai chronométré ; une exception donne un texte vide, la relève continue.
- Proposition fausse (deux locataires, numéro de la régie) : rien proposé, essais du corpus fictif ; le bureau corrige toujours.
- Doublon d'une relance : interventions proches montrées ; « Classer sans suite ».
- Version d'avant encore en service (D-071) : colonnes avec `db_default` ; la purge vide les restes.
- Aucune défaillance silencieuse sans essai ni traitement d'erreur : 0 trou critique.

### Parallélisation

Sequential implementation, no parallelization opportunity.

## Implementation Tasks
Synthesized from this review's findings. Each task derives from a specific
finding above. Run with Claude Code or Codex; checkbox as you ship.

- [ ] **T1 (P1, human: ~3h / CC: ~15min)** — body — Un seul parcours MIME, une seule règle de fichier, corps en `text/plain` et `text/html`
  - Surfaced by: Architecture R1 ; voix extérieure R15 (`mailbox.py:230`, `:260`)
  - Files: apps/intake/body.py, apps/intake/mailbox.py, tests/intake/test_body.py, tests/intake/test_mailbox.py
  - Verify: essais de test_mailbox inchangés et verts ; `.txt` joint, `text/vcard` et `text/calendar` hors du texte
- [ ] **T2 (P1, human: ~2h / CC: ~10min)** — body — HTML en un seul passage, essais pathologiques chronométrés
  - Surfaced by: Architecture R4 ; voix extérieure R14
  - Files: apps/intake/body.py, tests/intake/test_body.py
  - Verify: quatre entrées de 500 000 caractères, chacune sous 5 s
- [ ] **T3 (P1, human: ~1h / CC: ~10min)** — body — Règle des caractères invisibles partagée et longueur `KEPT`
  - Surfaced by: Qualité R11, R5 (`mailbox.py:134`, `forms.py:160`)
  - Files: apps/intake/body.py, apps/intake/mailbox.py, tests/intake/test_body.py
  - Verify: essais d'en-têtes verts ; `KEPT` égal au `max_length` de la description
- [ ] **T4 (P1, human: ~3h / CC: ~15min)** — mailbox — Corps dans `Received`, règle `reads_body`, refus dans `store`
  - Surfaced by: Architecture R2 ; qualité R8 ; voix extérieure R12, R20
  - Files: apps/intake/mailbox.py, apps/intake/services.py, tests/intake/test_mailbox.py, tests/intake/test_services.py
  - Verify: un bon → corps ; deux PDF, PDF + HEIC, HEIC seul → aucun texte ; `ValueError` si plus d'un bon
- [ ] **T5 (P1, human: ~2h / CC: ~10min)** — services — `PERSONAL_FIELDS` effacés au traitement et par la purge
  - Surfaced by: Architecture R3 (`services.py:195`, `:416`)
  - Files: apps/intake/models.py, apps/intake/services.py, tests/intake/test_services.py
  - Verify: création, rattachement, purge ; classement sans suite et remise gardent tout
- [ ] **T6 (P1, human: ~2h / CC: ~10min)** — views — Création réservée aux lignes « aucune pièce jointe », un seul message sans fichier
  - Surfaced by: Qualité R7 ; voix extérieure R12 (`views.py:208`, `services.py:190`)
  - Files: apps/intake/models.py, apps/intake/services.py, apps/intake/views.py, apps/intake/templates/intake/detail.html, tests/intake/test_views.py
  - Verify: ligne HEIC : « Classer sans suite » seul ; création forgée refusée
- [ ] **T7 (P2, human: ~1h / CC: ~5min)** — views — Message de réussite selon le fichier du bon
  - Surfaced by: Qualité R6 (`views.py:270`)
  - Files: apps/intake/views.py, tests/intake/test_views.py
  - Verify: trois messages essayés
- [ ] **T8 (P2, human: ~2h / CC: ~10min)** — views — Interventions proches sur la fiche d'une ligne sans fichier
  - Surfaced by: Voix extérieure R13 (`views.py:285`)
  - Files: apps/intake/views.py, apps/intake/templates/intake/detail.html, tests/intake/test_views.py
  - Verify: même immeuble, même régie, aucune
- [ ] **T9 (P1, human: ~1h / CC: ~5min)** — tests — Contrat de non-régression des trois essais réécrits
  - Surfaced by: Essais R9
  - Files: tests/intake/test_services.py, tests/intake/test_views.py, tests/intake/test_mailbox.py
  - Verify: les comportements gardés restent essayés
- [ ] **T10 (P1, human: ~30min / CC: ~5min)** — ci — Analyse CodeQL complète sur la branche avant fusion
  - Surfaced by: Performance R10
  - Files: (aucun fichier)
  - Verify: une lecture de `codeql_threshold.py`
- [ ] **T11 (P2, human: ~30min / CC: ~5min)** — docs — TM-015 à TM-017 : ce qui reste après l'effacement, risque d'analyse HTML
  - Surfaced by: Voix extérieure R14, R18
  - Files: docs/security/threat-model.md
  - Verify: relecture

Estimation : surtout des essais et de petites fonctions (rapport humain ÷ CC d'environ 12 à 20).

### Unresolved decisions

Aucune : R0 à R20 ont chacune leur réponse.

### Completion summary

- Step 0: Scope Challenge — scope accepted as-is (arrangement d'origine, R0)
- Reality rows: 7/7 applicable rows emitted (`PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=0 verdict=complete`), 0 unverified premises
- Architecture Review: 4 issues found
- Code Quality Review: 5 issues found
- Test Review: diagram produced, 38 gaps identified
- Performance Review: 1 issue found
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 0 items proposed to user (pas de TODOS.md)
- Failure modes: 0 critical gaps flagged
- Unresolved decisions: 0 in this review
- Outside voice: Claude subagent (Plan, même modèle), completed, 9 findings (2 hautes, 4 moyennes, 3 basses) ; couverture extérieure d'un autre modèle : unavailable (Codex non installé)
- Parallelization: 1 lane, 0 parallel / 1 sequential
- Lake Score: N/A (Y=0)

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | Claude subagent (Plan), `/plan-eng-review` | Independent 2nd opinion | 1 | issues_found (native fallback ; outside: unavailable) | 9 findings, 9 decided (R12–R20) |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 2 | ISSUES OPEN | 48 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

**OUTSIDE COVERAGE:** Claude subagent (Plan), plan-review, completed in 265 s, 9 findings ; Codex : unavailable (not installed).
**VERDICT:** aucune revue CLEAR : décisions prises (R0–R20), tâches T1–T11 à faire ; eng review required.
NO UNRESOLVED DECISIONS
