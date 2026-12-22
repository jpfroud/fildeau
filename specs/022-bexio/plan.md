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

**Performance Goals**: aucune page existante n'attend bexio ; un geste bexio répond en 15 s au plus (FR-050) ; « À facturer » : aucune requête de plus sans activation, trois au plus une fois activé, relié ou non (connexion lue une fois par requête, brouillons des interventions de la page, brouillons des chantiers terminés ; sans connexion, les numéros déjà préparés restent visibles : US1, scénario 4, analyse I1), épinglées par des essais (revue N1) ; relecture de nuit bornée à 300 lectures.

**Constraints**:

- adresses de bexio fixées dans le code ; adresse de remplacement du kit refusée sur un environnement protégé (R11) ;
- jetons chiffrés, jamais dans un journal, une page, une erreur, un export (FR-004) ;
- aucune requête répétée pendant un 429 (bannissement automatique de bexio) ;
- CSP stricte : aucun script ni style en ligne ; classes nouvelles préfixées `bx-` ; l'onglet « bexio » seul admet l'origine d'autorisation de bexio dans `form-action` (revue RV1) ;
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

Revu après la conception (Phase 1) : aucun écart. Le passage système à « Facturée » reste dans les règles de la saisie à la main (une fonction de `billing` et une de `worksites.services`, appelées seulement par la relecture de bexio, contrôlé par un test des frontières ; revue RV2).

## Design

### Couches et registres (D-385, research.md R1)

`apps/bexio` est en haut : elle importe `directory`, `interventions`, `worksites`, `core`, `accounts` ; aucune app ne l'importe (test des frontières : nouvelle règle et liens nommés `BEXIO_LINKS`). Elle s'inscrit au démarrage (`BexioConfig.ready`) dans :

- `interventions.extensions` : `register_invoice_notes` (une note par ligne d'« À facturer », un appel par page) et `register_invoice_header` (encadré en tête) ;
- `worksites.boxes` : `register_invoice_notes` (encadré « Chantiers terminés »), `register_deposit_notes` (carte « Suivi financier »), `register_creation_block` (page « Nouveau chantier ») ;
- `directory.history` : `register_requester` (fiche d'un demandeur).

Chaque fonction inscrite rend « rien » tout de suite sans activation, sans aucune requête ; activé, elle lit la connexion une fois par requête ; sans connexion (jamais relié, déconnecté) ou « à renouveler », elle montre encore les liens de contacts et les numéros des brouillons déjà là, sans aucune action bexio (US1, scénario 4 ; analyse I1, qui corrige le compte de requêtes de la revue N1).

Changements dans les apps du dessous, sans migration :

- `interventions/billing.py` : `invoice_by_system(intervention, reference)` applique la transition « Facturer » de `apply` sans compte connecté (journal « Système »), seulement depuis « Terminée » ; `ACTIONS` du journal nomme les actions bexio (un essai échoue si une action `bexio.*` n'a pas de libellé) ;
- `worksites/services.py` : `invoice_by_system(worksite, reference, *, prepared_by)`, mêmes règles que `set_invoice`, `invoiced_by` = qui a préparé le brouillon, journal « Système » (revue RV2) ;
- `core/middleware.py` : `content_security_policy(form_targets=…)`, employé par l'onglet « bexio » seul (revue RV1) ;
- `core/sealing.py` (nouveau) : `seal`, `unseal`, `Unreadable` ; `accounts/two_factor.py` s'appuie dessus, étiquette inchangée (revue RV6) ;
- `worksites/views.py` : « Nouveau chantier » accepte des valeurs de départ dans son adresse (`nom`, `devis`, `montant`, `client`), validées par le formulaire ;
- `core/sections.py` : un onglet peut dépendre d'un réglage (`setting="BEXIO_ENABLED"`).

### Connexion (US1 ; FR-001 à FR-008 ; D-386, R2 à R5)

- `apps/bexio/connection.py`, seul à écrire la ligne `Connection` (revue RV0) : début (session : `state`, vérificateur PKCE, adresse de retour, compte, heure ; 10 minutes, un seul usage), retour (contrôles, échange, droits accordés, utilisateur et entreprise), révocation essayée ; jetons chiffrés par `core.sealing` (étiquette propre), lus avec les clés de repli ; renouvellement sous verrou dans sa propre transaction, l'ancien jeton de rafraîchissement gardé si la réponse n'en donne pas (RV4) ; pause après un 429, dernier succès, dernier problème.
- Onglet : état, article de main-d'œuvre (recherche HTMX, choix relu dans bexio), « Déconnecter » avec confirmation.

### Client et pannes (US8 ; FR-050 à FR-054 ; D-389, R6)

`apps/bexio/client.py` : `transport` (seul accès au réseau), `Deadline` (15 s par geste), sortes d'erreurs et messages, respect de la pause commune (gardée par `connection.py`), un seul nouvel essai après un 401 renouvelé. Les messages viennent d'une table du code, jamais du texte de bexio.

### Contacts (US3 ; FR-010 à FR-013)

`apps/bexio/contacts.py` : recherche (20 au plus), homonymes, lien après choix explicite (contact relu par son identifiant), création pré-remplie (type d'après la sorte du demandeur : régie et administration → entreprise, particulier et propriétaire → personne, modifiable), contact disparu signalé.

### Brouillons (US2, US5 ; FR-020 à FR-027 ; D-380, D-381, D-384, D-387, R7, R8)

`apps/bexio/drafts.py`, seul à connaître le résumé envoyé (revue RV0) : contenu (lignes et résumé), réservation, recherche avant création, création, reprise après réponse perdue, comparaison du résumé avec l'état du moment (« Modifiée depuis la préparation » et ce qui a changé). La page de préparation montre ce qui partira, puis le numéro ; le lien « Rapport PDF » mène à l'export existant (`exports:report_pdf`).

### Relecture (US4, US7 ; FR-030 à FR-034, FR-042 ; D-382, D-383, D-388, R9)

`apps/bexio/sync.py` : passe bornée (nombre de lectures ; 10 minutes la nuit, 15 secondes au bouton, revue RV5), commune à la commande de nuit et au bouton « Relire bexio maintenant » ; reprise des lignes « en préparation » abandonnées par leur référence (revue RV3) ; écarts listés dans l'en-tête d'« À facturer » (« À vérifier dans bexio ») quand l'objet a quitté la liste : intervention annulée ou « Non facturable », chantier annulé, alors qu'un brouillon ouvert existe (`status_differs`) ; numéro de facture déjà référence d'une autre fiche (`reference_duplicate`, comme les références en double de la saisie à la main, FR-031) ; états vers « Facturée » par `billing.invoice_by_system` et `worksites.services.set_invoice` ; signaux ; acomptes. Commande `bexio_sync` ; serveur : `fildeau bexio-sync` (« production seulement », liste fermée D-242), `fildeau-bexio.service` (`TimeoutStartSec=20min`) et `.timer` (05:30), installés par `bootstrap.sh`.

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
├── client.py                     # transport, délais, erreurs
├── connection.py                 # ligne Connection : autorisation, jetons, renouvellement, pause (RV0)
├── contacts.py, drafts.py, sync.py, quotes.py
├── notes.py                      # fonctions inscrites dans les registres
├── forms.py, views.py, urls.py
├── management/commands/bexio_sync.py
└── templates/bexio/…
apps/interventions/extensions.py, billing.py, views_billing.py, templates/…/to_invoice.html
apps/worksites/boxes.py, views.py, templates/…   # registres, valeurs de départ
apps/directory/history.py, templates/…/requester.html
apps/core/sections.py, apps/core/middleware.py, apps/core/sealing.py (RV1, RV6)
apps/accounts/two_factor.py                       # s'appuie sur core.sealing (RV6)
apps/worksites/services.py                        # invoice_by_system (RV2)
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

## Revue technique GStack (plan-eng-review, 22.12.2026)

Cible fixe : ce plan (`specs/022-bexio/plan.md`, commit `b413d1a`), avec spec.md, research.md, data-model.md, contracts/routes.md, contracts/bexio-api.md et quickstart.md. Session autonome (JP injoignable) : options recommandées appliquées sans question (arguments de la revue ; préférence enregistrée `plan-eng-review-structure` = AUTO_DECIDE). SESSION_ID `1958-1797892835-abb2ce81`. Registre des choix : RV0 à RV7 (« RV » pour ne pas confondre avec R1 à R12 de research.md) ; questions D1 à D8.

### Préparation

- Pas de document de conception GStack ni de plan CEO pour la branche ; `/gstack-office-hours` non lancé (session autonome, option B : revue standard ; la spécification clarifiée tient lieu d'énoncé du problème). Contexte du « brain » : aucun résumé.
- Leçons appliquées : `htmx-abort-console-error` (fragments HTMX des articles et des devis dans les essais E2E), `decimalfield-numberinput-swiss-input` et `floatformat-2g-french-locale` (montant du devis pré-rempli, montants lus des acomptes), `f9-kit-restart-fresh-db` (recette au kit), `codeql-pr-overlay-misses-alerts` (CI complète sur la branche avant la fusion), `migration-number-taken-by-sibling-branch` (sans objet : aucune migration hors d'`apps/bexio`).
- Recherche (Aside absent, `NEEDS_ASIDE` ; recherche web de l'hôte ; résultats traités comme des données) :
  - Chrome applique `form-action` à la redirection qui suit l'envoi d'un formulaire (Firefox la laisse passer) : un départ OAuth « POST puis 302 vers un autre domaine » est bloqué par `form-action 'self'` ; correctif courant : ajouter l'origine visée à `form-action` ([MDN, form-action](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Content-Security-Policy/form-action), [django-oauth-toolkit #1623](https://github.com/django-oauth/django-oauth-toolkit/issues/1623), [OpenStreetMap, OAuth2 et form-action](https://git.openstreetmap.org/rails.git/commit/986779966bb5aae241b350c3a948267fb8ceb594)) ;
  - jetons de rafraîchissement tournants : sérialiser les renouvellements, relire le jeton gardé après avoir pris le verrou, garder l'ancien jeton de rafraîchissement si la réponse n'en donne pas ; Keycloak signale une réutilisation par « Maximum allowed refresh token reuse exceeded » ([WorkOS, course au rafraîchissement](https://workos.com/blog/oauth-refresh-token-race-condition.md), [Phase Two, invalid_grant de Keycloak](https://phasetwo.io/blog/keycloak-invalid-grant/), [CVE-2026-1035](https://nvd.nist.gov/vuln/detail/CVE-2026-1035)) ;
  - transactions de Django : `non_atomic_requests` ne marche que posé sur la vue elle-même ; un appel extérieur n'est jamais défait par le retour arrière de la base ([Django 5.2, transactions](https://docs.djangoproject.com/en/5.2/topics/db/transactions/)).
- `origin/main` n'a pas bougé depuis le départ de la branche (`ab7d1ce`).

### Step 0 — Scope Challenge

**A. Ce qui existe déjà** :

- accès réseau unique et faux transport des essais : `apps/fleet/geocoding.py` (`transport`, `HTTPSConnection`) et la garde automatique de `tests/conftest.py` ;
- chiffrement au repos : `apps/accounts/two_factor.py:114-142` (HKDF, Fernet, clés de repli, `Unreadable`), privé à la double authentification ;
- politiques et inventaire des accès : `apps/core/policies.py`, `tests/test_access_inventory.py` ;
- registres des apps du dessous : `apps/interventions/extensions.py:128`, `apps/worksites/boxes.py:28`, `apps/directory/history.py:35` ;
- saisie à la main de la facture : `apps/interventions/billing.py:218` (`apply`), `apps/worksites/services.py:230` (`set_invoice`) ;
- politique de contenu élargie pour une seule page : `apps/core/middleware.py:1` (`content_security_policy(img_sources=…)`), employée par la carte (`apps/fleet/views.py:70`, D-319) ;
- commandes du serveur et minuteurs : `deploy/bin/fildeau.py:80-92` (liste fermée D-242), `deploy/systemd/fildeau-recurring.{service,timer}` ; secrets facultatifs par `env_file` (`deploy/compose.yaml:62-68`).

**Changements minimaux** : chaque ajout sert une exigence de la spécification. Deux retouches des apps du dessous vont au-delà d'un registre : le passage système à « Facturée » et les valeurs de départ de « Nouveau chantier ». Les devis (US6) et les acomptes (US7) sont en P3, mais la spécification et le backlog les demandent, et aucun dommage concret ne justifie de les couper.

**Complexité** [estimé, depuis l'arborescence du plan] : environ 30 fichiers nouveaux (16 modules Python d'`apps/bexio` avec la commande et la migration, 8 gabarits, 2 fichiers du serveur, essais) et 17 fichiers existants retouchés ; classes nouvelles : 4 modèles, le faux bexio, les sortes d'erreurs, `Deadline`. Seuil dépassé (8 fichiers, 2 classes) : question de structure en B.

**TODOS** : pas de `TODOS.md` dans le dépôt. **Distribution** : aucun artefact nouveau hors de l'image ; fichiers du serveur (sous-commande, service, minuteur) livrés dans la PR et posés par la session principale après la fusion (Rollout, étape 2).

**Réalité** :

| Prémisse | Affirmation | Preuve | Verdict |
|---|---|---|---|
| Désactivé ou non relié | les registres rendent « rien » « sans activation, ou sans connexion, sans requête à la base » | plan.md:87 ; savoir qu'aucune connexion n'existe demande de lire la table | faux (constat N1) |
| « À facturer » | « deux requêtes au plus quand bexio est relié » | plan.md:44 ; deux registres sur la page (interventions et chantiers terminés, contracts/routes.md) plus la connexion | faux (constat N1) |
| Chantier facturé par le système | `set_invoice` « avec un auteur vide » | research.md R1 ; `apps/worksites/services.py:244` (`invoiced_by = actor`) et `:247` (`full_clean`) ; contrainte `worksites_worksite_invoice_complete` (`apps/worksites/models.py`, `invoiced_by__isnull=False` dès qu'une référence existe) | faux (constat C2) |
| Intervention facturée par le système | sans compte connecté | contrainte `interventions_intervention_invoice_ref_when_invoiced` (`apps/interventions/models.py:318-321`) : seule la référence est exigée ; écouteurs tolérants : `getattr(actor, "pk", None)` (`apps/notifications/services.py:103`), `getattr(actor, "is_authenticated", False)` (`apps/notifications/urgent.py:142`) | vrai |
| « Relier bexio » | POST puis 302 vers la page d'autorisation | contracts/routes.md (`bexio:connect`) ; `"form-action 'self'"` (`apps/core/middleware.py:15`) sur chaque page (`:68`) ; Chrome bloque la redirection (MDN) | faux (constat C1) |
| Jetons | chiffrés « comme la double authentification » | fonctions privées, liées à `_TOTP_INFO` (`apps/accounts/two_factor.py:103, 126-142`) | vrai ; réemploi à décider (constat Q1) |
| Vues hors transaction | `non_atomic_requests` | déjà employé : `apps/core/views.py:15`, `apps/fleet/views.py:96` | vrai |
| Relecture de nuit | le conteneur jetable lit `config/bexio.env` | `app_command` passe par Compose (`deploy/bin/fildeau.py:2418-2422`), qui applique les `env_file` du service `app` | vrai |
| Sous-commande | `fildeau bexio-sync` | liste fermée D-242 (`deploy/bin/fildeau.py:80-92`), un essai exige que chaque commande soit classée | vrai ; à classer « production seulement » (constat A3) |
| Adresses citées | `exports:report_pdf`, `billing:to_invoice`, `worksites:create`, `directory:requester` | `apps/exports/urls.py:13`, `apps/interventions/urls_billing.py:10`, `apps/worksites/urls.py:16`, `apps/directory/urls.py:9` | vrai |
| Code du retour | jamais dans un journal d'accès ni un en-tête Referer | pas de `--access-logfile` (Dockerfile), pas de directive `log` (Caddyfile) ; `SECURE_REFERRER_POLICY = "same-origin"` (`config/settings.py:228`) | vrai |
| API bexio | H-01 à H-12 | documentation publique lue le 22.12.2026 (research.md) ; aucun appel réel | non vérifié (12, contrôlés à l'activation) |

```text
REALITY: premise-table finding unverified=12 (hypothèses H-01 à H-12 sur l'API, contrôlées à l'activation) specs/022-bexio/research.md:25-42
REALITY: already-done pass git fetch ; origin/main = ab7d1ce, point de départ de la branche ; apps/bexio absent ; aucun commit depuis sur interventions, worksites, directory, core, deploy, config
REALITY: surface-check pass routes présentes apps/exports/urls.py:13, apps/interventions/urls_billing.py:10, apps/worksites/urls.py:16, apps/directory/urls.py:9 ; registres apps/interventions/extensions.py:128, apps/worksites/boxes.py:28, apps/directory/history.py:35 ; fildeau recurring-requests deploy/bin/fildeau.py:89
REALITY: binding-decisions pass gstack-decision-search --scope branch : aucune ; D-110 docs/project/decisions.md:125 ; D-380 à D-384 docs/project/decisions.md:505-509 ; D-071, D-078, D-161, D-242 et D-319 respectées
REALITY: numbers finding « deux requêtes au plus » faux, trois [estimated] (constat N1) specs/022-bexio/plan.md:44 ; 15 s par geste [estimated] specs/022-bexio/spec.md:227 ; 10 s par appel et 1 Mio [estimated] specs/022-bexio/research.md:97 ; 60 s avant la fin du jeton [estimated] specs/022-bexio/research.md:89 ; 60 s de réservation [estimated] specs/022-bexio/research.md:109 ; 150 lignes [estimated] specs/022-bexio/research.md:120 ; 300 et 30 lectures [estimated] specs/022-bexio/research.md:129 ; 1 000 caractères [estimated] specs/022-bexio/research.md:41
REALITY: deferred-asks pass aucun ticket lié ; backlog F13 couvert (connexion, contacts, brouillons, état, devis, acomptes, activation) docs/plans/backlog.md:334
REALITY: pr-count pass pas de .gstack/ship-policy.json : une PR pour le lot specs/022-bexio/plan.md:67
REALITY: transaction-semantics finding vues hors transaction et renouvellement sous verrou dans sa propre transaction (R5) ; la passe de nuit doit valider brouillon par brouillon et reprendre les lignes « en préparation » (constat A1) specs/022-bexio/research.md:85-90
REALITY: contract-assumptions finding H-01 à H-12 invérifiables sans compte ; chacune a son contrôle à l'activation specs/022-bexio/research.md:25-42
REALITY: prior-art pass aucune bibliothèque OAuth ajoutée (http.client et cryptography déjà là) ; pratiques relevées (form-action, jetons tournants) adoptées par RV1 et RV4
REALITY: dependency-fallback pass gabarit de champ commun de t2 : s'il n'est pas fusionné avant la livraison, les formulaires du lot gardent le balisage actuel (aide et erreur sous le champ) ; rien d'autre n'attend une autre PR
REALITY: obligation-tiers pass tous les constats acceptés se livrent dans cette PR ; aucun report
```

**B. Structure** : seuil dépassé ; aucune coupe de fonctionnalité proposée ; question de structure D1 (RV0).

Enregistrement du périmètre : feature answers: aucune coupe proposée ; structure: B (Smaller arrangement), auto-décision par la préférence enregistrée `plan-eng-review-structure` = AUTO_DECIDE ; accepted scope: plan tel qu'écrit (US1 à US8, 15 adresses, une migration dans `apps/bexio`), en 10 modules (RV0) ; pending remedies: RV1 à RV7 (tranchés dans le registre).

**C. Constats du Scope Challenge**

1. [CRITICAL] (confidence: 9/10) apps/core/middleware.py:15 — `"form-action 'self'"` : « Relier bexio » est un formulaire POST dont la réponse est un 302 vers `auth.bexio.com` (contracts/routes.md, `bexio:connect`). Chrome et Edge appliquent `form-action` à la redirection et bloquent l'envoi : la connexion, premier geste de tout le lot, ne part jamais (Firefox la laisserait passer, ce qui cacherait le défaut en recette). → RV1.
2. [CRITICAL] (confidence: 9/10) apps/worksites/services.py:244 — `current.invoiced_at, current.invoiced_by = timezone.now(), actor` puis `full_clean` (`:247`) : avec un auteur vide (research.md R1), la contrainte `worksites_worksite_invoice_complete` refuse la ligne ; un chantier ne passe jamais « Facturé » d'après bexio (US4, SC-003). → RV2.

Dispositions : 1 accepté (RV1, D2) ; 2 accepté (RV2, D3). Résultat du Scope Challenge : scope accepted as-is (l'arrangement plus petit, RV0, garde tout le périmètre).

### 1. Architecture

**Deux formes** :

- Forme 1 (plan) : app `bexio` en haut des couches ; six registres dans les apps du dessous (deux dans `interventions`, trois dans `worksites`, un dans `directory`) ; fonctions système de passage à « Facturée » ; valeurs de départ de « Nouveau chantier ».
- Forme 2 : un port « facturation externe » dans les apps du dessous, que bexio implémente :

  ```text
  class InvoicingProvider(Protocol):
      def header(self, request) -> Box | None: ...                    # not implemented
      def notes(self, request, rows) -> dict[int, Box]: ...           # not implemented
      def worksite_notes(self, request, worksites) -> dict[int, Box]: ...  # not implemented
      def deposits(self, request, worksite) -> dict[int, Box]: ...    # not implemented
  def provider() -> InvoicingProvider | None: ...                     # not implemented
  ```

- Choix : forme 1. Pour un seul fournisseur, la forme 2 fige une abstraction (abstraction prématurée) et apprend la facturation externe aux apps du dessous ; la forme 1 réemploie le mécanisme déjà en service (entretiens, documents) : des listes de fonctions qui rendent des encadrés, muettes sans bexio.

**Signaux** (forme 1) :

1. Module creux : `changes.py` ne fait que comparer le résumé `sent` que `drafts.py` fabrique → fusion (RV0).
2. Fuite d'information : la forme du résumé `sent` vit dans `drafts.py` et `changes.py` → même correctif (RV0) ; la correspondance des états de bexio (7, 8, 9, 16, 19, 31) reste dans `sync.py` seul.
3. Découpage temporel : aucun.
4. Méthode de passage : aucune prévue.
5. Propriété partagée : la ligne `Connection` est écrite par `oauth.py` (création), `tokens.py` (jetons) et `client.py` (pause, dernier succès, dernier problème) → un seul propriétaire (RV0).
6. Deux façons de faire : chiffrement de la double authentification et chiffrement des jetons → RV6.
7. Intérieurs importables : aucune app n'importe `bexio` (test des frontières) ; l'adresse de remplacement du kit ne se lit que dans `settings`, au démarrage.
8. Liste tenue à la main : libellés du journal (`ACTIONS`, `apps/interventions/views_billing.py:550`, qui nomme déjà `urgence.*` et `export.*`) et actions écrites par bexio : un essai fait échouer la construction si une action `bexio.*` n'a pas de libellé.

**Constats** :

- A1. [INFORMATIONAL] (confidence: 7/10) specs/022-bexio/data-model.md (transitions de `Draft`) — « `pending` dont la réservation a expiré : repris par le geste suivant » : si personne ne refait le geste après une réponse perdue, la ligne reste « en préparation » sans `bexio_id` ; la relecture (research.md R9, « lit chaque brouillon ouvert ») ne peut pas la lire par identifiant, et une facture émise dans bexio ne passe jamais « Facturée ». → RV3.
- A2. [INFORMATIONAL] (confidence: 7/10) specs/022-bexio/research.md:85-87 — « enregistre le nouveau couple de jetons » : une réponse de rafraîchissement sans nouveau jeton de rafraîchissement (permis par OAuth 2) effacerait le jeton gardé et ferait perdre la connexion. → RV4.
- A3. [INFORMATIONAL] (confidence: 8/10) deploy/bin/fildeau.py:80-92 — liste fermée D-242 : `bexio-sync` doit être classée « production seulement » (la préproduction n'a ni compte bexio ni secrets). Correction de fait, sans choix : l'essai existant l'exige ; ajoutée au plan.
- Sécurité (TM-090 à TM-094) : `state` lié à la session et au compte, PKCE, Direction seule, adresses fixes, jetons chiffrés, `code` absent des journaux (tableau de réalité). Risque résiduel noté pour TM-090 : qui détient à la fois une sauvegarde de la base et la clé du serveur lit les jetons, comme les secrets de la double authentification (D-161) ; parade : révoquer l'accès dans bexio (runbook).

Dispositions : signaux 1, 2 et 5 accepté (RV0, D1) ; signal 6 → RV6 ; signal 8 : essai des libellés ajouté (plan, Design) ; A1 accepté (RV3, D4) ; A2 accepté (RV4, D5) ; A3 correction de fait appliquée (plan, routes.md).

### 2. Qualité du code

- Q1. [INFORMATIONAL] (confidence: 8/10) apps/accounts/two_factor.py:126-142 — `_fernets()` dérive toujours avec `_TOTP_INFO`, et les fonctions sont privées : le plan (research.md R4, « comme `apps/accounts/two_factor.py` ») devrait copier ce code (deux façons de faire) ou importer des fonctions privées d'une autre app. → RV6.
- Erreurs et cas limites à couvrir (exigences d'essai, sans choix) : retour d'autorisation avec `error=` (refus dans bexio) ; `ssl.SSLError` et `TimeoutError` (des `OSError`) rangés en « injoignable » et « lent » ; article de main-d'œuvre supprimé dans bexio après le choix (« Choisissez de nouveau l'article ») ; contact créé dont la réponse se perd (la recherche des homonymes, faite avant toute création, le montre au geste suivant ; aucun doublon automatique).
- Code partagé : extraction RV6 (deux appelants : `two_factor._encrypt` et `_decrypt`, existants ; les jetons de bexio, proposés).

Dispositions : Q1 accepté (RV6, D7) ; erreurs et cas limites repris comme exigences d'essai (plan d'essai GStack).

### 3. Tests

Cadre : pytest + pytest-django (`manage.py`, `pyproject.toml`), Playwright pour l'E2E. Tout le code est futur : chaque branche ci-dessous est un essai prévu, rattaché à son fichier (quickstart.md).

```text
CODE PATHS                                              USER FLOWS
[+] apps/bexio/connection.py (RV0)                      [+] Relier bexio (Direction)
  ├── start  [GAP] state, PKCE, session 10 min            ├── [GAP] [→E2E] (browser) Chromium : départ non bloqué (RV1)
  ├── callback [GAP] compte, state, délai, usage unique,  ├── [GAP] refus dans bexio, droits incomplets
  │          droits, erreur=, échange en panne            └── [GAP] retour rejoué ou d'un autre compte → refusé
  ├── seal/unseal [GAP] clé de repli, clé perdue (RV6)  [+] Préparer dans bexio (Bureau)
  ├── refresh [GAP] verrou, relecture, invalid_grant,     ├── [GAP] [→E2E] (browser) relier le contact puis préparer
  │          réponse sans jeton de rafraîchissement (RV4) ├── [GAP] double clic, deux personnes → un seul brouillon
  ├── pause  [GAP] 429, Retry-After, RateLimit-Reset      ├── [GAP] réponse perdue → reprise sans doublon (H-06)
  └── disconnect [GAP] révocation en panne → effacé       └── [GAP] contact ou article manquant → message
[+] apps/bexio/client.py                                [+] Relire (nuit et bouton)
  ├── [GAP] 10 s, 15 s par geste, 1 Mio, JSON seul        ├── [GAP] 8/9/16/31 → Facturée ; 7 rien ; 19, 404 signalés
  ├── [GAP] 401 → un seul nouvel essai                    ├── [GAP] référence à la main jamais remplacée
  └── [GAP] sortes d'erreurs, aucun texte de bexio        ├── [GAP] « en préparation » abandonnée reprise (RV3)
[+] apps/bexio/drafts.py                                  └── [GAP] durée maximale de la nuit (RV5)
  ├── [GAP] lignes (heures, matériel, travaux, acomptes) [+] Devis et acomptes
  ├── [GAP] 150 lignes, 1 000 caractères                  ├── [GAP] fragment en panne → page utilisable
  └── [GAP] résumé et « Modifiée depuis… » (D-381)        └── [GAP] acomptes : payé, partiel, introuvable, plusieurs
[+] billing.invoice_by_system, worksites (RV2)          [+] Droits et désactivé
  └── [GAP] seulement depuis « Terminée », journal Système ├── [GAP] technicien, sous-traitant : 403 partout
[+] apps/core/middleware.py (RV1)                         ├── [GAP] Bureau : onglet refusé
  └── [GAP] form-action élargi sur l'onglet seul          └── [GAP] désactivé : pages et requêtes identiques (FR-001)

COVERAGE: 0/40 paths tested (code futur) | QUALITY: chaque essai prévu vise ★★★ | GAPS: 40 (3 E2E navigateur)
```

Essais rendus obsolètes : aucun. Règle de non-régression : RV7. Plan d'essai GStack : voir « Plan d'essai » plus bas.

Dispositions : contrat de non-régression accepté (RV7, D8) ; 40 chemins prévus, chacun avec son essai.

### 4. Performance

- N1. [INFORMATIONAL] (confidence: 8/10) specs/022-bexio/plan.md:44 — « deux requêtes au plus quand bexio est relié, zéro sinon », et plan.md:87, « sans connexion, sans requête à la base » : savoir s'il y a une connexion demande une requête, et la page porte deux registres. Correction de fait (aucun comportement changé) : 0 requête de plus sans activation ; 1 activé sans connexion ; 3 au plus une fois relié (connexion lue une fois par requête, brouillons des interventions de la page, brouillons des chantiers terminés) ; nombres épinglés par des essais.
- P1. [INFORMATIONAL] (confidence: 6/10) specs/022-bexio/research.md (R9) — la passe de nuit est bornée en nombre (300 lectures) mais pas en durée : 300 × 10 s = 50 minutes au pire [estimé] ; aucune limite au service. → RV5.
- Écritures de `last_success_at` : quelques centaines par nuit sur une seule ligne, négligeables. Mémoire : réponses lues sur 1 Mio au plus. Cache : aucun besoin.

Dispositions : N1 correction de fait appliquée (plan : objectifs de performance, registres) ; P1 accepté (RV5, D6).

### Avis extérieur (outside voice)

codex n'est pas installé (`CODEX_MODE: not_installed`) ; repli natif : agent Plan de l'hôte, en lecture seule, avec une entrée bornée (plan.md, research.md R1 à R12, data-model.md, décisions RV0 à RV7) et une minuterie de cinq minutes. La minuterie a fini avant tout rapport ; l'agent a été arrêté (TaskStop réussi). Aucun constat extérieur, aucune couverture extérieure revendiquée ; enregistré comme `codex-plan-review`, `status: unavailable`.

Outside voice unavailable: codex not installed, native Plan fallback gave no complete report within five minutes (stopped). Fix: install the codex CLI for an external outside voice. Continuing to planning decisions and Approval readiness. (OUTSIDE_VOICE_UNAVAILABLE)

**TODOS.md** : aucun élément proposé (pas de `TODOS.md` ; chaque constat est traité dans le lot).

## Decision ledger

### RV0: Structure des fichiers d'apps/bexio
Finding: complexité (Step 0 A) et signaux 1, 2 et 5 (Architecture) ; reviewer plan-eng-review
Plan baseline: arborescence proposée, plan.md:155-165 (12 modules : client, tokens, oauth, contacts, drafts, changes, sync, quotes, notes, forms, views, urls)
Runtime evidence: inconnu (code futur)
Comparison grid:

| Choix | Actuel | A | B |
|---|---|---|---|
| RV0 arrangement | 12 modules (plan.md:155-165) | inchangé | 10 modules : `connection.py` (seul à écrire la ligne `Connection` : autorisation, chiffrement, renouvellement, pause, derniers succès et problème, déconnexion) remplace `tokens.py` et `oauth.py` ; `drafts.py` absorbe `changes.py` (seul à connaître le résumé `sent`) |
| Fonctions, adresses, RV1 à RV7 | plan ; RV1 à RV7 en attente | inchangés, en attente | inchangés, en attente |

Question D1:
D1 — Projet : lot F13 (bexio). ELI10 : le plan range le code en douze fichiers ; trois d'entre eux écrivent la même fiche « connexion bexio », et deux se partagent la forme du résumé d'un brouillon. On peut regrouper sans rien changer à ce que fait l'application. Enjeu : une session future qui change le renouvellement du jeton dans un fichier sans voir l'autre peut faire perdre la connexion. Recommendation: B because un seul module écrit la connexion et un seul connaît le résumé d'un brouillon, ce qui ferme les signaux « propriété partagée » et « fuite d'information » sans un concept de plus. Pros / cons: A ✅ fichiers courts ❌ trois écrivains de la même ligne ❌ résumé connu de deux modules ; B ✅ un propriétaire par donnée ✅ deux fichiers de moins ❌ `connection.py` plus long (250 lignes, estimé). Net: même comportement, B plus sûr à faire évoluer. Pending remedies not decided here: RV1, RV2, RV3, RV4, RV5, RV6, RV7.
Header: Structure
Options:
A) Original arrangement
12 modules du plan ; effort CC identique ; risque : la ligne de connexion écrite par trois modules ; entretien : un changement de la connexion touche trois fichiers.
B) Smaller arrangement (recommended)
10 modules : `connection.py` et `drafts.py` deviennent les seuls propriétaires de leur donnée ; mêmes fonctions, adresses et contrats ; effort CC identique ; risque faible.

State: approved
Actual answer: B — auto-décision, préférence enregistrée `plan-eng-review-structure` = AUTO_DECIDE (gstack-question-preference --check, 22.12.2026)
Accepted scope: 10 modules ; `connection.py` remplace `tokens.py` et `oauth.py` et seul il écrit la ligne `Connection` ; `drafts.py` absorbe `changes.py` et seul il connaît le résumé `sent` ; arborescence du plan mise à jour
History: aucune

### RV1: Départ de l'autorisation et politique de contenu (constat C1)
Finding: C1, CRITICAL, confidence 9/10, apps/core/middleware.py:15 ; reviewer plan-eng-review
Plan baseline: contracts/routes.md, `bexio:connect` : « prépare state et PKCE dans la session, 302 vers la page d'autorisation de bexio » ; politique de contenu inchangée (plan.md:51)
Runtime evidence: `form-action 'self'` sur chaque page (`apps/core/middleware.py:15, 68`) ; blocage de la redirection par Chrome documenté (MDN, django-oauth-toolkit #1623) ; pas de sonde dans un navigateur (code futur)
Comparison grid:

| Choix | Actuel | A | B | C |
|---|---|---|---|---|
| RV1 départ | POST puis 302, bloqué par Chrome | POST puis 302 ; la vue de l'onglet « bexio » (et elle seule) envoie `form-action 'self' https://auth.bexio.com` (au kit : l'origine navigateur du faux), comme la carte élargit `img-src` (D-319) | lien GET qui prépare `state` et PKCE puis 302 | POST qui répond une page « Continuer vers bexio » avec un lien |
| Politique des autres pages | inchangée | inchangée (essai) | inchangée | inchangée |
| Protection du départ | jeton CSRF | jeton CSRF | aucune : un site tiers peut lancer un départ | jeton CSRF |
| Clics de la Direction | 1 | 1 | 1 | 2 |

Question D2:
D2 — Projet : lot F13 (bexio). ELI10 : la règle de sécurité des pages de Fildeau interdit à un formulaire d'envoyer vers un autre site ; Chrome l'applique aussi quand Fildeau renvoie aussitôt vers bexio : le bouton « Relier bexio » ne ferait rien. Enjeu : sans correctif, l'activation échoue chez JP le jour où il la fait. Recommendation: A because un seul clic, le jeton CSRF reste, l'origine ajoutée est une constante du code, sur la seule page de l'onglet, avec le mécanisme déjà admis pour la carte (D-319). Pros / cons: A ✅ un clic ✅ CSRF gardé ✅ mécanisme connu ❌ une politique de plus à tester ; B ✅ simple ❌ départ déclenchable par un site tiers ; C ✅ aucune politique changée ❌ deux clics, une page de plus. Net: A ferme le défaut sans affaiblir la règle ailleurs.
Header: Départ OAuth
Options:
A) Élargir l'onglet seul (recommended)
`content_security_policy(form_targets=…)` posé par la vue de l'onglet : `form-action 'self'` plus l'origine d'autorisation de bexio (constante, ou celle du faux au kit) ; essais : en-tête exact de l'onglet, autres pages inchangées, E2E Chromium contre le faux ; effort CC faible ; risque faible.
B) Lien GET
Le départ devient un lien ; aucune politique changée ; un site tiers peut déclencher un départ ; effort CC faible ; risque moyen.
C) Page intermédiaire
Le POST répond une page avec un lien « Continuer vers bexio » ; aucune politique changée ; deux clics ; effort CC faible ; risque faible.

State: approved
Actual answer: A — auto-décision autorisée par les arguments de la revue (session autonome, JP injoignable), 22.12.2026
Accepted scope: `content_security_policy(form_targets=…)` ; la vue de l'onglet « bexio » seule envoie `form-action 'self'` plus l'origine d'autorisation (constante du code, ou origine navigateur du faux au kit) ; essais : en-tête exact de l'onglet, politique inchangée ailleurs, E2E Chromium contre le faux ; contracts/routes.md et research.md R3 mis à jour
History: aucune

### RV2: Chantier « Facturé » d'après bexio (constat C2)
Finding: C2, CRITICAL, confidence 9/10, apps/worksites/services.py:244 ; reviewer plan-eng-review
Plan baseline: research.md R1 : « `worksites.services.set_invoice` avec un auteur vide »
Runtime evidence: `invoiced_by = actor` (`apps/worksites/services.py:244`), `full_clean` (`:247`) ; contrainte `worksites_worksite_invoice_complete` (`apps/worksites/models.py`) : référence ⇒ `invoiced_at` et `invoiced_by` non vides
Comparison grid:

| Choix | Actuel | A | B | C |
|---|---|---|---|---|
| RV2 passage système | `set_invoice(…, actor=None)`, refusé par la contrainte | nouvelle `worksites.services.invoice_by_system(worksite, reference, *, prepared_by)` : mêmes règles que `set_invoice` (terminé, non annulé, une référence déjà saisie n'est jamais remplacée), `invoiced_by` = qui a préparé le brouillon, journal « Système » (auteur vide), nouvelle valeur = numéro bexio | migration `worksites` qui admet `invoiced_by` vide | `invoiced_by` = la Direction qui a relié bexio |
| Migrations hors d'`apps/bexio` | aucune | aucune | une | aucune |
| « Facturé par » montré | — | la personne qui a préparé le brouillon | rien | la Direction qui a relié |

Question D3:
D3 — Projet : lot F13 (bexio). ELI10 : la fiche d'un chantier exige de savoir qui l'a facturé ; le plan voulait laisser ce nom vide quand bexio dit « facturé », et la base refuserait. Enjeu : sans correctif, aucun chantier ne passe « Facturé » d'après bexio. Recommendation: A because la personne qui a préparé le brouillon est celle qui a lancé cette facture dans Fildeau, sans migration ni changement de la saisie à la main, et le journal garde « Système d'après bexio ». Pros / cons: A ✅ aucune migration ✅ nom réel ❌ une fonction de plus dans `worksites` ; B ✅ vérité stricte ❌ migration et affichage F7 changés ; C ✅ simple ❌ nom souvent faux. Net: A est le plus petit changement juste.
Header: Chantier facturé
Options:
A) Fonction système (recommended)
`worksites.services.invoice_by_system` avec `prepared_by` ; essais : chantier terminé → facturé, annulé ou non terminé refusé, référence à la main gardée, journal Système ; effort CC faible ; risque faible.
B) Migration worksites
`invoiced_by` vide permis par une contrainte relâchée ; migration hors d'`apps/bexio` ; effort CC moyen ; risque moyen.
C) Direction qui a relié
`invoiced_by` = `Connection.connected_by` ; aucun ajout ; nom souvent faux ; risque faible.

State: approved
Actual answer: A — auto-décision autorisée par les arguments de la revue (session autonome, JP injoignable), 22.12.2026
Accepted scope: `worksites.services.invoice_by_system(worksite, reference, *, prepared_by)`, mêmes règles que `set_invoice`, `invoiced_by` = qui a préparé le brouillon, journal Système ; essais (terminé → facturé, annulé ou non terminé refusé, référence à la main gardée, journal) ; research.md R1 et plan mis à jour
History: aucune

### RV3: Ligne « en préparation » abandonnée (constat A1)
Finding: A1, INFORMATIONAL, confidence 7/10, specs/022-bexio/data-model.md (transitions de `Draft`) ; reviewer plan-eng-review
Plan baseline: research.md R7 (« le geste suivant cherche d'abord ») et R9 (« lit chaque brouillon ouvert »)
Runtime evidence: inconnu (code futur)
Comparison grid:

| Choix | Actuel | A | B |
|---|---|---|---|
| RV3 reprise | seulement par le geste suivant | la relecture (nuit et « Relire ») cherche aussi la référence (`api_reference`) des lignes « en préparation » dont la réservation a expiré : une facture trouvée est reprise puis lue comme les autres ; deux ou plus donnent « doublon » ; aucune laisse la ligne telle quelle ; dans les bornes de 300 et 30 lectures | inchangé |

Question D4:
D4 — Projet : lot F13 (bexio). ELI10 : si la réponse de bexio se perd pendant la préparation, Fildeau ne sait pas que le brouillon existe ; tant que personne ne reclique, la facture émise dans bexio ne passe jamais « Facturée ». Enjeu : une intervention reste dans « À facturer » alors qu'elle est facturée. Recommendation: A because la relecture retrouve ce brouillon par sa référence, sans doublon et sans geste de plus. Pros / cons: A ✅ aucun oubli ✅ même recherche que le geste ❌ une lecture de plus par ligne abandonnée ; B ✅ rien à faire ❌ oubli possible sans fin. Net: A ferme un cas rare mais silencieux.
Header: Reprise
Options:
A) Relecture qui reprend (recommended)
La passe cherche `api_reference` des lignes « en préparation » expirées ; essais : reprise, doublon, rien trouvé ; effort CC faible ; risque faible.
B) Statu quo
Reprise au seul geste suivant ; aucun travail ; oubli silencieux possible.

State: approved
Actual answer: A — auto-décision autorisée par les arguments de la revue (session autonome, JP injoignable), 22.12.2026
Accepted scope: la passe (nuit et bouton) cherche `api_reference` des lignes `pending` dont la réservation est passée : une facture → reprise, plusieurs → `duplicate`, aucune → ligne inchangée ; dans les bornes de lecture ; essais ; research.md R9 et data-model.md mis à jour
History: aucune

### RV4: Réponse de rafraîchissement sans nouveau jeton (constat A2)
Finding: A2, INFORMATIONAL, confidence 7/10, specs/022-bexio/research.md:85-87 ; reviewer plan-eng-review
Plan baseline: research.md R5 : « enregistre le nouveau couple de jetons »
Runtime evidence: inconnu (code futur) ; pratique relevée (WorkOS, Phase Two)
Comparison grid:

| Choix | Actuel | A | B |
|---|---|---|---|
| RV4 réponse sans `refresh_token` | couple remplacé, jeton de rafraîchissement vide | l'ancien jeton de rafraîchissement est gardé ; seuls le jeton d'accès et sa fin changent | traitée comme un refus : « Connexion à renouveler » |

Question D5:
D5 — Projet : lot F13 (bexio). ELI10 : quand Fildeau renouvelle son accès, bexio rend en principe un nouveau jeton ; s'il n'en rend pas, le plan effacerait l'ancien et la connexion serait perdue. Enjeu : la Direction devrait relier bexio de nouveau sans raison. Recommendation: A because c'est la règle d'OAuth 2 et la pratique courante, sans risque de plus. Pros / cons: A ✅ connexion gardée ❌ aucune ; B ✅ prudent ❌ reconnexions inutiles. Net: A.
Header: Rafraîchissement
Options:
A) Garder l'ancien (recommended)
Jeton de rafraîchissement gardé s'il manque dans la réponse ; essai dédié ; effort CC minime ; risque nul.
B) Refus
Réponse sans jeton = « Connexion à renouveler » ; reconnexions inutiles.

State: approved
Actual answer: A — auto-décision autorisée par les arguments de la revue (session autonome, JP injoignable), 22.12.2026
Accepted scope: réponse de rafraîchissement sans `refresh_token` : l'ancien est gardé, seuls le jeton d'accès et sa fin changent ; essai ; research.md R5 mis à jour
History: aucune

### RV5: Durée maximale de la passe de nuit (constat P1)
Finding: P1, INFORMATIONAL, confidence 6/10, specs/022-bexio/research.md (R9) ; reviewer plan-eng-review
Plan baseline: 300 lectures par nuit, aucune durée (research.md R9)
Runtime evidence: inconnu (code futur) ; 10 s par appel (R6)
Comparison grid:

| Choix | Actuel | A | B |
|---|---|---|---|
| RV5 durée | aucune (50 min au pire, estimé) | 10 minutes au plus : la passe s'arrête proprement entre deux lectures et écrit sa ligne `RESULT` habituelle (le nombre lu dit où elle s'est arrêtée) ; la nuit suivante commence par les plus anciennement lus ; service `TimeoutStartSec=20min` | inchangé |

Question D6:
D6 — Projet : lot F13 (bexio). ELI10 : si bexio répond très lentement, la relecture de nuit peut durer près d'une heure. Enjeu : elle chevaucherait d'autres tâches du serveur et occuperait un conteneur. Recommendation: A because dix minutes suffisent largement aux volumes du client et la nuit suivante reprend où la passe s'est arrêtée. Pros / cons: A ✅ durée connue ✅ reprise naturelle ❌ une borne de plus à tester ; B ✅ rien à faire ❌ durée inconnue. Net: A.
Header: Durée de nuit
Options:
A) Dix minutes (recommended)
Arrêt propre à 10 minutes, `TimeoutStartSec=20min` ; essai avec un faux lent ; effort CC faible ; risque faible.
B) Statu quo
Seulement 300 lectures ; durée inconnue.

State: approved
Actual answer: A — auto-décision autorisée par les arguments de la revue (session autonome, JP injoignable), 22.12.2026
Accepted scope: passe de nuit de 10 minutes au plus, arrêt entre deux lectures, ligne `RESULT` habituelle ; `TimeoutStartSec=20min` ; essai avec un faux lent ; research.md R9 et contracts/routes.md mis à jour
History: aucune

### RV6: Chiffrement partagé avec la double authentification (constat Q1)
Finding: Q1, INFORMATIONAL, confidence 8/10, apps/accounts/two_factor.py:126-142 ; reviewer plan-eng-review
Plan baseline: research.md R4 : « comme `apps/accounts/two_factor.py` (D-161) »
Runtime evidence: `_derive` (`:114-119`), `_fernets` liée à `_TOTP_INFO` (`:126-127`), `_encrypt` et `_decrypt` privées (`:130-142`)
Comparison grid:

| Choix | Actuel | A | B | C |
|---|---|---|---|---|
| RV6 chiffrement des jetons | à faire « comme » la double authentification | `apps/core/sealing.py` public : `seal(label, text)`, `unseal(label, token) -> (text, stale)`, `Unreadable` ; `two_factor` s'appuie dessus avec `_TOTP_INFO` inchangé | fonctions publiques ajoutées dans `apps/accounts/two_factor.py`, importées par bexio | copie dans `apps/bexio` |
| Double authentification | inchangée | inchangée, prouvée par un essai épinglé (un secret chiffré par le code d'aujourd'hui se relit) | inchangée | inchangée |
| Lignes [estimé] | — | +35 (module) +15 (essai) −25 (two_factor) | +15 | +30 |

Question D7:
D7 — Projet : lot F13 (bexio). ELI10 : la double authentification sait déjà chiffrer un secret avec la clé du serveur ; le plan veut la même chose pour les jetons de bexio. On peut partager ce code, l'exposer depuis la double authentification, ou le copier. Enjeu : deux copies divergent un jour (rotation de la clé), et une erreur dans le code partagé toucherait la connexion des comptes. Recommendation: A because une seule règle de chiffrement, rangée dans le socle, avec un essai qui prouve que les secrets actuels se relisent. Pros / cons: A ✅ une seule règle ✅ essai épinglé ❌ touche la double authentification ; B ✅ petit ❌ socle rangé dans la double authentification ; C ✅ rien de touché ❌ deux copies. Net: A, protégé par l'essai.
Header: Chiffrement
Options:
A) Module du socle (recommended)
`apps/core/sealing.py`, `two_factor` dessus, essai épinglé ; effort CC faible ; risque faible grâce à l'essai.
B) Exposer two_factor
Fonctions publiques dans `two_factor` ; effort minime ; rangement trompeur.
C) Copier
Copie dans `apps/bexio` ; deux façons de faire.

State: approved
Actual answer: A — auto-décision autorisée par les arguments de la revue (session autonome, JP injoignable), 22.12.2026
Accepted scope: `apps/core/sealing.py` (`seal`, `unseal`, `Unreadable`) ; `two_factor` s'appuie dessus avec `_TOTP_INFO` inchangé ; essai épinglé d'un secret chiffré par le code d'aujourd'hui ; research.md R4 et plan mis à jour
History: aucune

### RV7: Contrat de non-régression (règle de fer)
Finding: section Tests, comportements existants touchés par le lot ; reviewer plan-eng-review
Plan baseline: FR-001 et SC-007 (désactivé : pages et requêtes identiques), approuvés par la spécification : repris sans question
Runtime evidence: comportements en service : `billing.apply` (`apps/interventions/billing.py:218`), `set_invoice` (`apps/worksites/services.py:230`), politique de contenu (`apps/core/middleware.py:21`), « Nouveau chantier » (`apps/worksites/urls.py:16`), double authentification (`apps/accounts/two_factor.py:130-142`), menus (`tests/core/test_shell.py`)
Comparison grid:

| Choix | Actuel | A | B |
|---|---|---|---|
| RV7 contrat | FR-001 et SC-007 seulement | FR-001 et SC-007, plus : saisie à la main des interventions et des chantiers inchangée (essais actuels verts, aucun changement de `apply` ni de `set_invoice`) ; politique de contenu identique partout sauf l'onglet « bexio » ; « Nouveau chantier » sans paramètres identique ; secrets de la double authentification relus (RV6) ; menus et onglets identiques sans activation | FR-001 et SC-007 seulement |
| Différences voulues | — | onglet « bexio » (activé) ; notes, encadrés et bloc des devis (relié) | idem |

Question D8:
D8 — Projet : lot F13 (bexio). ELI10 : le lot touche des parties déjà en service (facture à la main, règles de sécurité des pages, création d'un chantier, double authentification). Enjeu : une régression là toucherait tout le monde, même sans bexio. Recommendation: A because chaque partie touchée garde un essai qui échouerait si elle changeait. Pros / cons: A ✅ régressions vues ❌ quelques essais de plus ; B ✅ moins d'essais ❌ régressions de la saisie à la main, de la politique de contenu ou de la double authentification invisibles. Net: A.
Header: Non-régression
Options:
A) Contrat complet (recommended)
Les sept points ci-dessus, chacun avec son essai ; effort CC faible ; risque nul.
B) Désactivé seulement
FR-001 et SC-007 ; les autres parties touchées sans essai dédié.

State: approved
Actual answer: A — auto-décision autorisée par les arguments de la revue (session autonome, JP injoignable), 22.12.2026
Accepted scope: contrat complet, un essai par point : désactivé (FR-001, SC-007) ; saisie à la main des interventions et des chantiers inchangée ; politique de contenu identique sauf l'onglet ; « Nouveau chantier » sans paramètres identique ; secrets de la double authentification relus ; menus et onglets identiques sans activation
History: aucune

Approval readiness: PASS — RV0 (D1, préférence enregistrée AUTO_DECIDE), RV1 à RV7 (D2 à D8, auto-décisions autorisées par les arguments de la revue), chacune avec son « Actual answer » ; corrections de fait sans choix : A3, N1.

## Revue : sorties

### NOT in scope

- Envoi des factures depuis Fildeau, paiements, comptabilité, prix et tarifs dans Fildeau : hors périmètre de la spécification (D-110).
- Projets et heures de bexio, plusieurs comptes bexio, jetons personnels : hors périmètre de la spécification.
- Dépôt du rapport PDF dans bexio : aucune pièce jointe documentée par l'API (D-380, H-12).
- Réécriture d'un brouillon modifié dans Fildeau : signalé seulement (D-381).
- Import des paiements de bexio : acomptes en lecture seule (D-383).
- Motif de surveillance du serveur pour bexio : une panne de bexio n'est pas une panne du serveur ; elle se lit dans l'application (R9).
- Bibliothèque OAuth : `http.client` et `cryptography` suffisent pour un seul fournisseur (prior-art).
- Port « facturation externe » générique (forme 2) : abstraction prématurée pour un seul fournisseur.

### What already exists

- Transport unique et faux transport des essais : `apps/fleet/geocoding.py` ; modèle repris, pas le code (autre fournisseur, autres erreurs).
- Chiffrement au repos : `apps/accounts/two_factor.py`, extrait dans `apps/core/sealing.py` (RV6). Rubrique : deux appelants prouvés (`two_factor._encrypt` et `_decrypt`, existants ; jetons de bexio, proposés) ; lignes [estimé] +35 (module) +15 (essai) −25 (two_factor), soit +25 avec les essais ; gain : une seule règle de rotation des clés ; rayon d'une panne : connexions à double authentification, couvert par l'essai épinglé.
- Registres des apps du dessous (`extensions`, `boxes`, `history`) : mécanisme réemployé, six registres de plus.
- Saisie à la main (`billing.apply`, `set_invoice`) : règles réemployées par les fonctions système, inchangées (RV7).
- Politique de contenu par page (`content_security_policy(img_sources=…)`) : étendue par `form_targets` (RV1).
- Commandes et minuteurs du serveur : modèle de `recurring-requests`.
- Politiques, inventaire des accès, frontières : réemployés tels quels (règle `BEXIO_LINKS` ajoutée).

### Diagrams

```text
Relier bexio (Direction ; onglet seul : form-action élargi à l'origine d'autorisation, RV1)
  POST /reglages/bexio/relier/ ── CSRF ── session ← state (32 o), vérificateur PKCE, compte, heure
    └─302─► auth.bexio.com/…/auth?client_id&redirect_uri&scope&state&code_challenge (S256)
              └─ accord ─302─► GET /reglages/bexio/retour/?code&state
                   ├─ autre compte, autre state (temps constant), plus de 10 min, déjà servi → message, rien gardé
                   ├─ error=… → « Autorisation refusée dans bexio »
                   ├─ échange du code (POST, corps ; 10 s) en panne → message, rien gardé
                   ├─ droits incomplets → message, rien gardé
                   └─ /3.0/users/me et /2.0/company_profile ─► Connection (jetons scellés) et journal
```

```text
Préparer dans bexio (Bureau ; geste de 15 s au plus)
  POST ─► contact relié ? article choisi ? ── non → message
       └─► ligne Draft ouverte ? ── aucune → nouvelle ligne pending (api_reference fildeau-i<id>-<essai>)
             └─ réservation : UPDATE … SET claimed_until = maintenant + 60 s WHERE réservation passée
                  ├─ 0 ligne → « Préparation en cours »
                  └─ 1 ligne ─► recherche api_reference dans bexio
                        ├─ 1 facture → reprise (bexio_id, document_nr) ─► draft
                        ├─ 2 ou plus → problem = duplicate
                        └─ aucune → article relu (prix, TVA, unité) ─► création ─► draft
                              └─ réponse perdue → reste pending ; le geste suivant ou la relecture (RV3) cherchent d'abord
```

```text
États d'un brouillon (Draft)
  pending ──créé ou retrouvé──► draft ──8, 9, 16, 31──► invoiced (« Facturée » par la saisie système ; chantier : RV2)
     │                            ├──19──► cancelled (place libérée ; essai suivant +1)
     │                            └──404─► deleted   (idem)
     └─ réservation passée, rien trouvé ─► pending (inchangé)
  invoiced ──remis en brouillon (7)──► invoiced, problem = reverted (D-382)
```

```text
Relecture (nuit 05:30 : 10 min et 300 lectures au plus ; bouton : 15 s et 30 lectures au plus)
  désactivé ─► RESULT bexio off   à renouveler ─► RESULT bexio renew   en pause ─► RESULT bexio paused
  sinon, du plus anciennement lu au plus récent :
    pending à réservation passée (RV3) ─► recherche api_reference
    draft, invoiced de moins de 60 jours ─► lecture de la facture ─► états (D-382), transaction courte par ligne
    acomptes à référence ─► recherche document_nr ─► DepositCheck
    429 ─► pause commune et arrêt ; 401 ─► un renouvellement, un nouvel essai ; délai atteint ─► arrêt propre
  RESULT bexio read=<n> invoiced=<n> problems=<n>
```

Schémas à reprendre en commentaire dans le code : `apps/bexio/drafts.py` (réservation et reprise), `apps/bexio/sync.py` (passe bornée), `apps/bexio/connection.py` (états de la connexion).

### Failure modes

| Chemin | Panne réaliste | Essai | Traitement | Vu par l'utilisateur |
|---|---|---|---|---|
| Relier | Chrome bloque le départ (form-action) | E2E Chromium (RV1) | politique élargie sur l'onglet | rien (corrigé) |
| Retour | bexio en panne pendant l'échange | oui | rien gardé | message clair |
| Renouvellement | réponse perdue après rotation chez bexio, puis `invalid_grant` | oui | « Connexion à renouveler », journal | onglet et « À facturer » |
| Brouillon | réponse perdue après création | oui | pending, recherche avant création, relecture (RV3) | « Préparation en cours », puis numéro |
| Brouillon | article ou contact supprimé dans bexio | oui | rien créé | message clair |
| Relecture | 429 pendant la passe | oui | pause commune, arrêt, `RESULT bexio paused` | attente affichée |
| Relecture | bexio lent toute la nuit | oui (RV5) | arrêt à 10 minutes | « Dernière relecture il y a plus d'un jour » si cela dure |
| Chantier facturé | contrainte `invoiced_by` | oui (RV2) | `prepared_by` | « Facturé » |
| Devis | bexio injoignable | oui | fragment « indisponibles » | page utilisable |
| Désactivé | un registre lit la base | oui (requêtes épinglées) | aucune requête | rien |
| Clé du serveur perdue | jetons illisibles | oui | « Connexion à renouveler » | onglet |

Aucun trou critique : chaque panne a son essai, son traitement et un signe visible.

### Worktree parallelization strategy

| Step | Modules touched | Depends on |
|---|---|---|
| Fondations (scellement, politique de contenu, onglets ; modèles, connexion, client, faux bexio) | apps/core, apps/accounts, apps/bexio, tests | — |
| Contacts | apps/bexio, apps/directory | Fondations |
| Brouillons et « À facturer » | apps/bexio, apps/interventions, apps/worksites | Contacts |
| Relecture et serveur | apps/bexio, apps/interventions, apps/worksites, deploy | Brouillons |
| Devis et acomptes | apps/bexio, apps/worksites | Fondations |
| Écrans, look et E2E | templates, static, tests/e2e | toutes |

Lanes : A : Fondations → Contacts → Brouillons → Relecture ; B : Devis et acomptes, après Fondations. Execution order : une seule session, A puis B, puis les écrans. Conflict flags : `apps/bexio` et `apps/worksites` sont partagés par les deux lanes : pas de travail en parallèle.

## Implementation Tasks

Synthesized from this review's findings. Each task derives from a specific finding above. Run with Claude Code or Codex; checkbox as you ship. Ratios supposés : fonctions ~30x, essais ~50x.

- [ ] **T1 (P1, human: ~2h / CC: ~15min)** — core/middleware et onglet bexio — Élargir `form-action` sur l'onglet seul (RV1)
  - Surfaced by: Scope Challenge — C1, apps/core/middleware.py:15
  - Files: apps/core/middleware.py, apps/bexio/views.py, tests/bexio/test_connect.py, tests/e2e/test_bexio.py
  - Verify: en-tête exact de l'onglet, autres pages inchangées, E2E Chromium contre le faux du kit
- [ ] **T2 (P1, human: ~2h / CC: ~15min)** — worksites/services — `invoice_by_system` pour un chantier (RV2)
  - Surfaced by: Scope Challenge — C2, apps/worksites/services.py:244
  - Files: apps/worksites/services.py, apps/bexio/sync.py, tests/bexio/test_sync.py
  - Verify: chantier terminé facturé avec `prepared_by`, annulé ou non terminé refusé, référence à la main gardée
- [ ] **T3 (P1, human: ~2h / CC: ~15min)** — tests — Contrat de non-régression (RV7)
  - Surfaced by: Tests — règle de fer
  - Files: tests/bexio/test_disabled.py, tests/core/test_sealing.py, tests existants de la facturation et des menus
  - Verify: suite complète verte, essais du contrat nommés
- [ ] **T4 (P2, human: ~2h / CC: ~15min)** — core/sealing et accounts/two_factor — Chiffrement partagé (RV6)
  - Surfaced by: Code Quality — Q1, apps/accounts/two_factor.py:126-142
  - Files: apps/core/sealing.py, apps/accounts/two_factor.py, tests/core/test_sealing.py
  - Verify: essai épinglé d'un secret chiffré par le code d'aujourd'hui, essais de la double authentification verts
- [ ] **T5 (P2, human: ~1h / CC: ~10min)** — bexio/sync — Reprise des lignes « en préparation » abandonnées (RV3)
  - Surfaced by: Architecture — A1, data-model.md (transitions de Draft)
  - Files: apps/bexio/sync.py, tests/bexio/test_sync.py
  - Verify: reprise, doublon, rien trouvé
- [ ] **T6 (P2, human: ~30min / CC: ~5min)** — bexio/connection — Garder l'ancien jeton de rafraîchissement (RV4)
  - Surfaced by: Architecture — A2, research.md:85-87
  - Files: apps/bexio/connection.py, tests/bexio/test_tokens.py
  - Verify: réponse sans `refresh_token`, connexion gardée
- [ ] **T7 (P2, human: ~1h / CC: ~10min)** — bexio/sync et deploy/systemd — Passe de nuit de 10 minutes (RV5)
  - Surfaced by: Performance — P1, research.md R9
  - Files: apps/bexio/sync.py, deploy/systemd/fildeau-bexio.service, tests/bexio/test_sync.py
  - Verify: faux lent, arrêt propre, ligne RESULT
- [ ] **T8 (P2, human: ~30min / CC: ~5min)** — deploy/bin/fildeau.py — `bexio-sync` « production seulement » (A3)
  - Surfaced by: Architecture — A3, deploy/bin/fildeau.py:80-92
  - Files: deploy/bin/fildeau.py, tests/ops
  - Verify: essai de classement des commandes vert
- [ ] **T9 (P2, human: ~30min / CC: ~5min)** — registres — Nombres de requêtes épinglés 0, 1, 3 (N1)
  - Surfaced by: Performance — N1, plan.md:44
  - Files: apps/bexio/notes.py, tests/bexio/test_disabled.py
  - Verify: requêtes de « À facturer » désactivé, activé sans connexion, relié
- [ ] **T10 (P2, human: ~30min / CC: ~5min)** — apps/bexio — Arborescence en 10 modules (RV0)
  - Surfaced by: Architecture — signaux 1, 2, 5
  - Files: apps/bexio/connection.py, apps/bexio/drafts.py
  - Verify: aucun autre module n'écrit `Connection` ; essai de frontière interne si utile

### Unresolved decisions

Aucune : chaque choix de cette revue a une réponse (auto-décisions autorisées par les arguments de la revue ; préférence enregistrée pour la structure).

### Completion summary

- Step 0: Scope Challenge — scope accepted as-is (2 constats critiques, C1 et C2, traités par RV1 et RV2 ; arrangement plus petit RV0 sans réduction)
- Reality rows: 7/7 applicable rows emitted (`PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=12 verdict=complete`), 12 unverified premises (H-01 à H-12) ; plus 5 lignes de niveau 2 (transaction-semantics, contract-assumptions, prior-art, dependency-fallback, obligation-tiers)
- Architecture Review: 3 issues found
- Code Quality Review: 1 issues found
- Test Review: diagram produced, 40 gaps identified (chemins de code futurs, chacun avec son essai dans le plan d'essai GStack)
- Performance Review: 2 issues found
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 0 items proposed to user (pas de `TODOS.md`)
- Failure modes: 0 critical gaps flagged
- Unresolved decisions: 0 in this review
- Outside voice: codex not installed → native Claude subagent fallback (Plan) started, no complete report within five minutes (stopped) ; outside coverage unavailable
- Parallelization: 2 lanes, 0 parallel / 2 sequential (une seule session)
- Lake Score: N/A (Y=0 : aucune option notée en complétude)

Plan d'essai GStack : `~/.gstack/projects/jpfroud-fildeau/<utilisateur>-f13-bexio-eng-review-test-plan-20261221-235421.md`, hors du dépôt.

Suppressed findings: none.

## Revue de sécurité dédiée (22.12.2026)

Agent `enterprise-security-reviewer`, en lecture seule, sur la branche `f13-bexio` (`227398b`). Aucun constat critique ni élevé. Chaque constat a été vérifié dans le code, puis corrigé, essais d'abord : les 23 essais ajoutés échouent sur le code d'avant les corrections.

| Constat | Correction |
|---|---|
| C1 (moyen) : une sauvegarde réunissait la base, la clé Django et le secret de l'application bexio ; la prémisse de TM-090 (« la clé reste hors des sauvegardes ») était fausse | `config/bexio.env` exclu de chaque instantané ; TM-090 corrigée, à accepter de nouveau par JP ; runbook : jamais sauvegardé, reposé après une restauration |
| C2 (moyen) : pas d'échéance de bout en bout ; un bexio qui répond goutte à goutte gardait un fil des minutes, et le verrou du renouvellement avec lui | échéance absolue sur la demande et la réponse (`client._Bounded`) ; le verrou du renouvellement reste (une seule rotation du jeton à la fois), désormais borné |
| C3 (à vérifier) : `config/bexio.env` posé à `root` alors que Compose le lit avec les droits de `deploy` | runbook : `deploy:deploy` ; chaque commande `fildeau` refuse clairement un fichier de secrets facultatif illisible (`push.env`, `trackers.env`, `bexio.env`) ; le runbook du lot F12 posait `trackers.env` à `root` : corrigé de même |
| C4 (faible) : `state` non ASCII, erreur 500 | comparaison en octets |
| C5 (faible) : jeton reçu avec un retour à la ligne, erreur de `http.client` qui portait le jeton | jetons contrôlés à la réception ; erreur sans texte ni cause ; `sensitive_variables` sur les appels |
| C6 (faible) : réponses d'une autre forme, erreurs 500 | JSON trop imbriqué illisible ; identifiants et montants bornés (`read_id`, `read_amount`) ; champs des contacts en texte borné ; valeurs du journal bornées |
| C7 (faible) : révocation incomplète | second retour refusé avant l'échange du code ; jetons reçus révoqués après tout échec ; déconnexion sous verrou, révocation ensuite |
| C8 (faible) : expression quadratique sur l'adresse | adresse découpée seulement sous 300 caractères |
| H1 (hypothèse) : HTML dans les textes envoyés | hypothèse H-13 (`research.md`), contrôlée à l'activation (runbook, étapes 3 et 8) |

Revue GStack de ces corrections (`a6fa2e2` contre `227398b`) : deux constats, corrigés essais d'abord ; chaque essai échoue sur `a6fa2e2`.

| Constat | Correction |
|---|---|
| R1 (critique, vu au parcours E2E du kit) : quand bexio annonce la fin de la connexion (HTTP/1.0, « Connection: close »), `http.client` fermait la vraie socket dès les en-têtes lus (C2 remplaçait `socket.makefile`, qui la garde ouverte) ; chaque appel finissait en « bexio ne répond pas » | la socket n'est fermée que par `transport`, une fois la réponse lue ; l'envoi de la demande finit lui aussi à l'échéance ; essai : réponse entière avec la connexion fermée après elle |
| R2 (critique) : deux retours de bexio au même moment ; sans connexion avant, le second finissait en erreur 500 (ligne unique), et avec une connexion à renouveler il effaçait la connexion du premier, ses jetons jamais révoqués | seule une connexion à renouveler est effacée ; la ligne unique refuse le second, « déjà relié », ses jetons révoqués ; essai à deux fils, avec et sans connexion à renouveler |

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | codex (not installed) → native Claude subagent fallback, `/plan-eng-review` | Independent 2nd opinion | 1 | unavailable (native fallback: no complete report within five minutes) | — |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN | 46 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** codex, plan-review phase — not installed (unavailable); native Claude subagent fallback started, then stopped by the five-minute timer without a complete report; no outside findings, no outside coverage claimed.
- **VERDICT:** no review CLEAR yet — Eng Review ISSUES OPEN (46 findings applied to the plan or mapped to tasks T1–T10, 2 critical Scope Challenge findings resolved by RV1 and RV2, 0 critical gaps, every decision approved by authorized auto-decision); eng review required

NO UNRESOLVED DECISIONS
