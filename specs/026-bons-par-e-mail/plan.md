# Implementation Plan: Bons par e-mail : ce qu'il faut retaper

**Branch**: `l4a-interventions` (dossier `specs/026-bons-par-e-mail`) | **Date**: 2026-12-22 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/026-bons-par-e-mail/spec.md` (rang 2 de la répartition des manques ; complète la spéc. 009 ; décisions D-444 à D-448).

## Summary

Le bureau ne retape plus le contact sur place, son téléphone, l'étage et le problème d'un bon : ils sont lus dans le texte d'un PDF qui en a et dans le corps de l'e-mail qui l'apporte (si l'e-mail ne donne qu'un bon), proposés avec leur provenance et repris dans « Créer l'intervention », toujours modifiables, jamais inventés. Un e-mail sans pièce jointe utilisable devient un bon à traiter qui garde son texte (texte seul, 5 000 caractères), pour le bureau seul ; « Créer l'intervention » le reprend ; texte et propositions personnelles s'effacent au traitement, et avec la ligne 90 jours après un classement sans suite.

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
