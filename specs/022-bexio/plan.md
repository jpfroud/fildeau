# Implementation Plan: bexio : brouillons de factures, contacts et état des factures

**Branch**: `f13-bexio` (lot F13 ; dossier `specs/022-bexio/`) | **Date**: 2026-12-22 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/022-bexio/spec.md` (clarifiée : D-380 à D-384)

## Summary

Le lot relie Fildeau au compte bexio de l'entreprise, dans une app nouvelle `apps/bexio` :

- la Direction relie et déconnecte le compte dans Paramètres (autorisation donnée dans bexio, révocable) et choisit l'article de main-d'œuvre ;
- le bureau relie les demandeurs du répertoire aux contacts bexio, ou les y crée ;
- depuis « À facturer », le bureau prépare dans bexio le brouillon de facture d'une intervention ou d'un chantier terminé, sans doublon et sans ressaisie ;
- chaque nuit et à la demande, Fildeau relit ces brouillons : une facture émise passe l'intervention ou le chantier à « Facturée » avec son numéro, et les acomptes sont rapprochés ;
- à la création d'un chantier, les devis acceptés dans bexio sont proposés.

Désactivé d'office : sans les secrets posés par JP sur le serveur, aucune page ne change et aucune requête ne part. Une seule migration, dans la nouvelle app ; un minuteur de nuit sur le serveur ; aucune dépendance nouvelle. Tout est développé et recetté contre un faux serveur bexio ; la vraie API ne sert qu'à l'activation, faite plus tard par JP en suivant le runbook.

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001)

**Primary Dependencies**: aucune nouvelle. `http.client` (comme la géolocalisation, lot F12) pour joindre bexio ; `cryptography` (Fernet, HKDF), déjà là pour la double authentification, pour chiffrer les jetons ; HTMX 2 pour les fragments (articles, devis).

**Storage**: PostgreSQL 18. Migration `bexio/0001` : tables `Connection`, `ContactLink`, `Draft`, `DepositCheck` ([data-model.md](data-model.md)) ; création seulement, compatible avec la version en service. Le journal (`apps.core.audit.record`) garde chaque geste, sans montant ni secret.

**Testing**: pytest + pytest-django sur PostgreSQL éphémère, contre le faux bexio en mémoire (`tests/bexio_fake.py`), avec une garde automatique qui fait échouer toute connexion réelle :

- contrat : chaque demande envoyée (méthode, chemin, en-têtes, champs) contre [contracts/bexio-api.md](contracts/bexio-api.md) ;
- connexion : `state`, PKCE, délai, compte, refus, droits incomplets ; chiffrement et rotation de la clé ; déconnexion ; renouvellement concurrent ;
- brouillons : contenu, idempotence (double clic, deux personnes, réponse perdue), modifications signalées, contact ou article manquant ;
- relecture : chaque état, référence à la main, remise en brouillon, acomptes ;
- pannes : lent, injoignable, 503, 429 et pause commune, 401 ;
- droits : chaque adresse refusée au technicien et au sous-traitant (403), onglet refusé au Bureau ; aucune trace de bexio sur leurs pages ;
- désactivé : pages identiques et même nombre de requêtes qu'aujourd'hui, 404 partout, zéro demande ;
- serveur : `fildeau bexio-sync` et son minuteur (tests/ops).

Playwright au bureau (1280 × 800) et au téléphone (375 × 812), avec axe, sur un parcours « relier, préparer, relire » contre le faux. Pire cas fixe à 320 px (nom de contact et libellé de matériel de 30 lettres), en polices de la CI.

**Target Platform**: serveur Linux (image distroless) ; navigateurs de bureau et mobiles récents.

**Project Type**: application web serveur (rendu HTML ; HTMX pour la recherche d'articles et les devis).

**Performance Goals**: aucune page existante n'attend bexio ; un geste bexio répond en 15 s au plus (FR-050) ; « À facturer » ajoute deux requêtes au plus quand bexio est relié, zéro sinon ; relecture de nuit bornée à 300 lectures.

**Constraints**:

- adresses de bexio fixées dans le code ; adresse de remplacement du kit refusée sur un environnement protégé (R11) ;
- jetons chiffrés, jamais dans un journal, une page, une erreur, un export (FR-004) ;
- aucune requête répétée pendant un 429 (bannissement automatique de bexio) ;
- CSP stricte : aucun script ni style en ligne ; classes nouvelles préfixées `bx-` ;
- déploiement sans coupure (D-071) : migration de création seulement ;
- aucune donnée réelle ni nom du client ; aucun compte bexio ouvert, aucun appel à la vraie API.

**Scale/Scope**: un compte bexio ; quelques dizaines de brouillons ouverts ; 15 adresses nouvelles ([contracts/routes.md](contracts/routes.md)) ; six pages existantes reçoivent un élément quand bexio est relié.

## Constitution Check

- **I. Produit vérifiable** : chaque histoire a son test indépendant contre le faux bexio ; les critères du backlog (brouillon avec les bonnes lignes et le bon contact, facture émise → « Facturée », panne signalée sans effet ailleurs, déconnexion qui efface les jetons, aucun accès du terrain) sont des tests automatiques ; les hypothèses sur l'API ont chacune leur contrôle à l'activation (research.md). ✅
- **II. Simplicité et réversibilité** : aucune dépendance nouvelle ; une app qui se retire sans toucher les autres (ses tables et les lignes du journal restent) ; désactivée d'office. ✅
- **III. Sécurité et confidentialité** :
  - autorisation par la Direction seule, droits bexio réduits au besoin, révocable ;
  - jetons chiffrés comme la double authentification ; `state` et PKCE ; adresses fixes ;
  - droits côté serveur et tests négatifs ; seules les données utiles à la facture partent chez bexio ;
  - menaces TM-090 à TM-094. ✅
- **IV. Tests et CI** : tests d'abord pour la connexion, les jetons, l'idempotence, la relecture, les pannes et les droits ; contrat de l'API ; Gitleaks, Bandit, ruff, CodeQL et contrôles du socle avant le premier envoi. ✅
- **V. Chaîne de production** : une PR, fusion automatique après revue GStack et CodeQL lu (D-078) ; fichiers du serveur (Compose, minuteur) livrés avec la PR, posés par la session principale. ✅
- **VI. Exploitation et données** :
  - secrets posés par JP dans `config/bexio.env`, jamais dans Git ni la base ;
  - page d'activation du runbook (ce qu'il vérifie, enregistre et pose, dans l'ordre ; comment tout retirer) ;
  - relecture de nuit dans un conteneur jetable de la version en service ; dernière relecture visible dans l'application. ✅
- **VII. Responsabilité humaine** : décisions D-380 à D-389 « à valider au premier usage » ; activation et offre bexio décidées par JP ; autorisation donnée par la Direction du client. ✅
- **VIII. Connaissances versionnées** : décisions, menaces, contrôles, runbook, architecture, backlog et `current.md` mis à jour. ✅

Revu après la conception (Phase 1) : aucun écart. Le passage système à « Facturée » reste dans les règles de la saisie à la main (une fonction de `billing`, appelée seulement par la relecture de bexio, contrôlé par un test des frontières).

## Design

### Couches et registres (D-385, research.md R1)

`apps/bexio` est en haut : elle importe `directory`, `interventions`, `worksites`, `core`, `accounts` ; aucune app ne l'importe (test des frontières : nouvelle règle et liens nommés `BEXIO_LINKS`). Elle s'inscrit au démarrage (`BexioConfig.ready`) dans :

- `interventions.extensions` : `register_invoice_notes` (une note par ligne d'« À facturer », un appel par page) et `register_invoice_header` (encadré en tête) ;
- `worksites.boxes` : `register_invoice_notes` (encadré « Chantiers terminés »), `register_deposit_notes` (carte « Suivi financier »), `register_creation_block` (page « Nouveau chantier ») ;
- `directory.history` : `register_requester` (fiche d'un demandeur).

Chaque fonction inscrite rend « rien » tout de suite sans activation, ou sans connexion, sans requête à la base.

Changements dans les apps du dessous, sans migration :

- `interventions/billing.py` : `invoice_by_system(intervention, reference)` applique la transition « Facturer » de `apply` sans compte connecté (journal « Système »), seulement depuis « Terminée » ; `ACTIONS` du journal nomme les actions bexio ;
- `worksites/views.py` : « Nouveau chantier » accepte des valeurs de départ dans son adresse (`nom`, `devis`, `montant`, `client`), validées par le formulaire ;
- `core/sections.py` : un onglet peut dépendre d'un réglage (`setting="BEXIO_ENABLED"`).

### Connexion (US1 ; FR-001 à FR-008 ; D-386, R2 à R5)

- `apps/bexio/oauth.py` : début (session : `state`, vérificateur PKCE, adresse de retour, compte, heure ; 10 minutes, un seul usage), retour (contrôles, échange, droits accordés, utilisateur et entreprise), révocation essayée.
- `apps/bexio/tokens.py` : chiffrement (Fernet, HKDF, étiquette propre), lecture avec les clés de repli, renouvellement sous verrou dans sa propre transaction.
- Onglet : état, article de main-d'œuvre (recherche HTMX, choix relu dans bexio), « Déconnecter » avec confirmation.

### Client et pannes (US8 ; FR-050 à FR-054 ; D-389, R6)

`apps/bexio/client.py` : `transport` (seul accès au réseau), `Deadline` (15 s par geste), sortes d'erreurs et messages, pause commune après un 429, un seul nouvel essai après un 401 renouvelé. Les messages viennent d'une table du code, jamais du texte de bexio.

### Contacts (US3 ; FR-010 à FR-013)

`apps/bexio/contacts.py` : recherche (20 au plus), homonymes, lien après choix explicite (contact relu par son identifiant), création pré-remplie (type d'après la sorte du demandeur : régie et administration → entreprise, particulier et propriétaire → personne, modifiable), contact disparu signalé.

### Brouillons (US2, US5 ; FR-020 à FR-027 ; D-380, D-381, D-384, D-387, R7, R8)

`apps/bexio/drafts.py` : contenu (lignes et résumé envoyé), réservation, recherche avant création, création, reprise après réponse perdue ; `apps/bexio/changes.py` : comparaison du résumé avec l'état du moment (« Modifiée depuis la préparation » et ce qui a changé). La page de préparation montre ce qui partira, puis le numéro ; le lien « Rapport PDF » mène à l'export existant (`exports:report_pdf`).

### Relecture (US4, US7 ; FR-030 à FR-034, FR-042 ; D-382, D-383, D-388, R9)

`apps/bexio/sync.py` : passe bornée (nombre de lectures, délai), commune à la commande de nuit et au bouton « Relire bexio maintenant » ; états vers « Facturée » par `billing.invoice_by_system` et `worksites.services.set_invoice` ; signaux ; acomptes. Commande `bexio_sync` ; serveur : `fildeau bexio-sync`, `fildeau-bexio.service` et `.timer` (05:30), installés par `bootstrap.sh`.

### Devis (US6 ; FR-040, FR-041 ; R10)

`apps/bexio/quotes.py` : devis acceptés non liés, fragment chargé après la page « Nouveau chantier », lien de pré-remplissage.

### Écrans (R12)

Onglet « bexio », page de recherche et de création d'un contact, page de préparation d'un brouillon, notes dans « À facturer », encadré de la fiche d'un demandeur, état des acomptes. Style « Noir Premium », classes `bx-`, aide et erreurs sous les champs, messages qui disent quoi faire ; lisible à 320 px ; vu sur l'iPhone simulé (workflow « iOS Safari » de la passe mobile) avant la livraison.

### Droits et menaces (TM-090 à TM-094)

- **TM-090** vol ou fuite des jetons (base, sauvegarde, journaux, pages) : chiffrement, aucune écriture en clair, essais « canari » qui cherchent les faux jetons partout ;
- **TM-091** retour d'autorisation forgé ou rejoué (compte bexio d'un tiers relié) : `state` lié à la session et au compte, délai, usage unique, PKCE ; Direction seule ; entreprise reliée montrée et journalisée ;
- **TM-092** accès du terrain ou du Bureau au-delà de ses droits : politiques par vue, registres muets hors du bureau, tests négatifs sur chaque adresse ;
- **TM-093** requêtes détournées vers un autre hôte : adresses fixes, remplacement du kit refusé sur un environnement protégé, aucune adresse venue d'une saisie ou d'une réponse ;
- **TM-094** doublons, bannissement ou panne de bexio : idempotence, pause commune après un 429, délais bornés, relecture bornée, aucune autre page dépendante.

## Project Structure

### Documentation (this feature)

```text
specs/022-bexio/
├── spec.md
├── plan.md               # ce fichier
├── research.md           # décisions R1 à R12, sources, hypothèses H-01 à H-12
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── routes.md         # adresses de Fildeau
│   └── bexio-api.md      # demandes à bexio (contrat du faux serveur)
├── checklists/
│   └── requirements.md
└── tasks.md              # /speckit-tasks
```

### Source Code (repository root)

```text
apps/bexio/
├── __init__.py, apps.py          # ready() : inscriptions dans les registres
├── models.py                     # Connection, ContactLink, Draft, DepositCheck
├── migrations/0001_initial.py
├── client.py                     # transport, délais, erreurs, pause
├── tokens.py, oauth.py           # chiffrement, renouvellement, autorisation
├── contacts.py, drafts.py, changes.py, sync.py, quotes.py
├── notes.py                      # fonctions inscrites dans les registres
├── forms.py, views.py, urls.py
├── management/commands/bexio_sync.py
└── templates/bexio/…
apps/interventions/extensions.py, billing.py, views_billing.py, templates/…/to_invoice.html
apps/worksites/boxes.py, views.py, templates/…   # registres, valeurs de départ
apps/directory/history.py, templates/…/requester.html
apps/core/sections.py
config/settings.py, config/urls.py
static/css/site.css                               # classes bx-
deploy/compose.yaml                               # env_file config/bexio.env (facultatif)
deploy/bin/fildeau.py, deploy/systemd/fildeau-bexio.{service,timer}, deploy/server/bootstrap.sh
tests/bexio_fake.py, tests/conftest.py, tests/bexio/…, tests/ops/…, tests/test_boundaries.py
tests/e2e/test_bexio.py
docs/…                                            # décisions, menaces, contrôles, runbook, architecture, backlog, current.md
```

**Structure Decision** : une app du haut, des registres dans les apps du dessous, aucune migration hors de `apps/bexio` (R1).

## Rollout

1. La PR arrive désactivée : sans `config/bexio.env`, rien ne change à l'écran ni sur le réseau ; la migration crée seulement quatre tables.
2. Après la fusion, la session principale pose les fichiers du serveur (Compose, service et minuteur) ; sans secrets, la commande de nuit écrit `RESULT bexio off`.
3. Activation par JP, plus tard, en suivant le runbook « bexio : activation » : offre et conditions, application déclarée chez bexio avec l'adresse de retour, secrets posés, application redémarrée, connexion par la Direction du client, premier brouillon contrôlé (hypothèses H-02 à H-11).
4. Retour arrière : « Déconnecter », retirer `config/bexio.env`, redémarrer ; la version précédente ignore les tables du lot.

## Complexity Tracking

| Ajout | Pourquoi | Alternative plus simple écartée |
|---|---|---|
| Minuteur de nuit sur le serveur | SC-003 : « Facturée » le lendemain matin sans geste | relecture à l'ouverture d'« À facturer » : la page attendrait bexio (FR-050) |
| Faux serveur bexio du kit | recette de l'autorisation dans le navigateur | recette sans connexion : le geste le plus risqué ne serait pas vu |
