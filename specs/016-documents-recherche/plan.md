# Implementation Plan: Documents et recherche globale

**Branch**: `f8-documents-recherche` (lot F8 ; dossier `specs/016-documents-recherche/`) | **Date**: 2026-12-19 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/016-documents-recherche/spec.md`

## Summary

Une nouvelle application Django `documents` porte la rubrique « Documents » : documents rattachés à l'entreprise, à un immeuble, à un lieu, à un chantier ou à une intervention (PDF, images, plans, vidéos MP4 ou MOV de 50 Mo), « bureau seulement » par défaut, « montré à l'équipe » au choix du bureau, jamais avec « contient des prix » (formulaire et base de données). La rubrique réunit sans copie, par une requête UNION ALL, ses documents, les pièces jointes de la V1 et les plans, documents et photos des chantiers (F5), en deux vues (« Documents », par défaut ; « Tous les fichiers », D-281), avec les droits de chaque sorte appliqués côté serveur à chaque chemin (D-280). Les vidéos sont vérifiées sur leur structure (format ISO de base) et servies par plages (206), pour se lire et avancer au téléphone. La recherche globale du bureau passe par un registre du socle (`apps/core/search.py`) que chaque application alimente avec ses objets et ses droits (D-283) ; le champ de l'en-tête de la maquette s1-13 y mène. Le tableau de bord prend la tuile et le bloc « Documents récents » de la maquette par un registre côté interventions ; « À planifier » devient une pastille de l'entrée « Planning » du menu (D-282). Aucune migration hors de `documents`, aucune dépendance nouvelle, aucun changement du serveur (Caddy accepte déjà 220 Mo par envoi). Décisions D-280 à D-289, menaces TM-060 à TM-064.

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001) ; un fichier de script sans bibliothèque (`documents/upload.js` : somme des tailles avant l'envoi), sous la CSP stricte.

**Primary Dependencies**: aucune nouvelle. Contrôle des fichiers de la V1 (`apps/core/uploads.py`) ; journal (`apps/core/audit.py`) ; droits des pièces jointes (`apps/interventions/attachments.py`, `access.py`) et des chantiers (`apps/worksites/access.py`, F5) ; normalisation du répertoire (`apps/directory/normalize.py`, `search.py`) ; registres existants (`apps/interventions/extensions.py`, `apps/directory/history.py`) et nouveaux (`apps/core/search.py`, `apps/interventions/library.py`, `apps/worksites/boxes.py`).

**Storage**: PostgreSQL 18 ; migration `documents/0001_initial` (une table nouvelle, additive, compatible avec la version en service : D-071, `apps/core/migration_safety.py`). Fichiers sous `MEDIA_ROOT/documents/<année>/<nom aléatoire>` (volume persistant des pièces jointes, mêmes sauvegardes), servis seulement par une vue qui contrôle les droits.

**Testing**: pytest + pytest-django sur PostgreSQL éphémère : unitaires (structure des vidéos sur des octets fabriqués, plages, nature, normalisation SQL comparée à la normalisation Python), intégration (services, vues, filtres, pagination, recherche, tableau de bord, encadrés), droits (bureau, technicien concerné, autre technicien, compte désactivé, compte sans terrain : pour chacune des quatre sortes et chaque chemin), concurrence (deux retraits simultanés en vraies transactions), nombre de lectures borné (liste réunie, page de recherche), frontières et inventaire des routes ; Playwright (bureau 1280×800, téléphone 390×844 et 320 px, axe ; lecture d'une vidéo MP4 en VP9) ; passage de l'agent dans le navigateur sur une instance locale fictive (port 8801) ; mesure locale sur données fictives de taille réelle (R9).

**Target Platform**: serveur Linux (image distroless, conteneur en lecture seule, `/tmp` sur disque) ; navigateurs récents au bureau et au téléphone (Safari de l'iPhone compris pour la lecture par plages).

**Project Type**: application web serveur (rendu HTML ; un script pour la somme des tailles).

**Performance Goals**: recherche globale sous une seconde au 95e centile sur données fictives de taille réelle (SC-001, R9) ; liste réunie sous une seconde, en un nombre fixe de lectures par page ; tableau de bord : deux lectures de plus au plus (nombre et trois rangées) ; vidéo : premiers octets servis sans lire le fichier entier, morceaux de 4 Mio au plus par réponse.

**Constraints**: CSP inchangée (`script-src 'self'`, aucun style en ligne, `media-src` couvert par `default-src 'self'`) ; aucun prix chez le technicien, par aucun chemin (D-280, TM-060) ; frontières des couches (`tests/test_boundaries.py`) ; migrations hors de `documents` interdites (F6, F7, F14 en parallèle) ; en-tête de `base.html` réservé à ce lot pendant F8 ; Bandit (aucun `mark_safe`, `format_html_join`) ; français simple ; nouvelles règles de style dans une section à part de `site.css` (classes `doc-` et `search-`) ; cibles de 44 px au téléphone (FR-051), aucun défilement de côté de 320 px au grand écran, WCAG AA.

**Scale/Scope**: une dizaine de comptes ; volumes de dix ans d'activité (spec, Assumptions) ; 6 routes nouvelles dans `documents`, 1 dans le socle (`search`) ; 7 fournisseurs de recherche ; 1 table nouvelle.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principe | Vérification | État |
|---|---|---|
| I. Produit vérifiable | Critères Given/When/Then et SC mesurables ; choix faits sans attendre consignés en décisions proposées (D-280 à D-288) ; mesure de SC-001 sur données fictives de taille réelle, relevé daté | OK |
| II. Simplicité et réversibilité | Une app et une table de plus ; liste réunie sans copie ni index tenu à jour (R2) ; recherche sans extension ni moteur externe (R6, R7) ; aucune dépendance ; registres sur le modèle de ceux déjà relus (chantiers, répertoire) | OK |
| III. Sécurité et confidentialité | Droits par objet côté serveur, une fonction par sorte réutilisée par chaque chemin (R3) ; 404 pour tout document non permis ; « prix » et « équipe » jamais ensemble (contrainte en base) ; vidéos reconnues sur leur structure (R4) ; plages bornées et strictes (R5) ; recherche réservée au bureau, motifs échappés (R7) ; modèle de menaces mis à jour (TM-060 à TM-064) | OK |
| IV. Tests et CI | Négatifs pour chaque sorte et chaque chemin, concurrence, nombre de lectures borné, E2E avec axe au bureau, au téléphone et à 320 px, frontières et inventaire des routes ; aucun seuil abaissé, aucun contrôle retiré | OK |
| V. Chaîne de production sûre | Aucune dépendance ni image nouvelle ; une petite vidéo de test fabriquée (sans donnée réelle) ; même artefact et mêmes scans ; mise en ligne du dev partagé par D-078 seulement | OK |
| VI. Exploitation et durabilité des données | Migration additive et compatible (D-071) ; aucune modification du serveur (R10) ; fichiers sur le volume persistant et dans les sauvegardes existantes ; espace disque suivi par la surveillance de T3 (alerte à 85 %), runbook complété (vidéos) ; aucune donnée fictive sur le dev partagé (`seed_volume` refusé sur un environnement protégé) | OK |
| VII. Responsabilité humaine | Décisions « proposé (agent), à valider au premier usage » ; questions portées au client (durée des vidéos, prix sur les pièces jointes, ajout par les techniciens) ; aucune validation humaine remplie par l'agent | OK |
| VIII. Connaissances et preuves | Spec, plan, recherche, modèle, routes et tâches dans `specs/016-documents-recherche/` ; mesures datées ; conclusions de la revue technique intégrées ici | OK |

## Design

### Couches et registres (R1, D-287)

`documents` se place au-dessus d'`interventions` et de `worksites` : elle lit `core`, `accounts`, `directory`, `interventions` et `worksites` ; aucune app ne l'importe (nouvelles entrées de `FORBIDDEN`). Les apps du dessous montrent ce qu'elle fournit par des registres, sans nommer ses routes :

- `apps/core/search.py` (nouveau) : registre des fournisseurs de recherche (R6) ; la vue `search` du socle ;
- `apps/interventions/library.py` (nouveau, comme `sites.py`) : tuile et bloc « Documents récents » du tableau de bord ;
- `apps/interventions/extensions.py` (existant) : encadré « Documents » de la fiche d'une intervention, au bureau et au terrain ;
- `apps/directory/history.py` (existant : « blocs HTML de la fiche d'un immeuble ou d'un lieu ») : bloc « Documents » ; son en-tête de module est élargi (« historique et documents »), sans changer son contrat ;
- `apps/worksites/boxes.py` (nouveau, après la fusion de F5) : encadrés de la fiche d'un chantier (un registre et une boucle dans le gabarit, rien d'autre dans F5).

Liens par nom de route : seuls le menu (`core/templates/base.html`) et les rubriques (`core/sections.py` : « Accès rapide », rubrique ouverte) nomment `documents:list` (liste fermée `DOCUMENT_LINKS`, vérifiée comme `CHAT_LINKS`).

### Modèle (data-model.md)

`Document` : fichier, nom d'origine, type reconnu, taille, empreinte, libellé, « plan », un seul rattachement parmi immeuble, lieu, chantier, intervention (aucun = entreprise), « montré à l'équipe », « contient des prix », ajout, retrait. Contraintes en base : un seul rattachement, jamais prix et équipe ensemble, type et taille selon le type, plan jamais pour une vidéo, retrait complet. Clés étrangères en `PROTECT` : un objet qui porte des documents ne peut pas disparaître sans eux (aucune suppression d'immeuble, de lieu, de chantier ni d'intervention n'existe aujourd'hui).

### Ajouter, modifier, retirer (`apps/documents/services.py`, D-285)

`add(files, *, target, actor, label, is_plan, team_visible, has_prices)` :

1. Contrôles avant toute écriture : bureau ; 1 à 10 fichiers ; 200 Mo au plus en tout ; prix et équipe jamais ensemble ; libellé (120 caractères) seulement pour un seul fichier ; chaque fichier : PDF ou image par `check_file` (20 Mo, contenu reconnu, extension cohérente, conseil HEIC), sinon vidéo par `video.check` (50 Mo, structure, extension, R4) ; « plan » refusé pour une vidéo.
2. Fichiers écrits sous un nom généré (`save_upload`) ; puis, dans une transaction, création des lignes et du journal ; un échec efface les fichiers déjà écrits (comme `attachments.add_all`) : un seul fichier refusé, rien n'est rangé (D-026).

`update(document, *, actor, **changes)` : verrou de la ligne, contrôles identiques (rattachement existant, prix et équipe), journal avant et après par champ. `remove(document, *, actor)` : verrou de la ligne ; déjà retiré → rien (message « Ce document était déjà retiré ») ; sinon `removed_at` et `removed_by`, journal, fichier effacé après la validation (`transaction.on_commit`).

Rattachement (formulaire) : depuis la rubrique, « Entreprise », « Intervention (n°) » ou « Chantier (n°) » ; depuis une fiche, l'objet et ses parents (une intervention : elle-même, son lieu, son immeuble ; un lieu : lui-même, son immeuble ; un chantier : lui-même, son immeuble) ; la modification propose les mêmes choix à partir du rattachement actuel, plus « Entreprise ». Un numéro inconnu est refusé avec un message, le reste du formulaire est gardé.

### Liste réunie (`apps/documents/catalog.py`, R2, D-281)

Quatre requêtes alignées (data-model.md), filtrées par les droits (R3) et les filtres de la page, réunies (`union(all=True)`), triées par date puis identifiant décroissants, coupées par page de 25 ; nombre total par une requête de comptage de la réunion ; puis une lecture par sorte présente dans la page pour les objets liés (rattachement, auteur). Vue « Documents » : rubrique entière, plans et documents des chantiers, pièces jointes de nature « Document » ; « Tous les fichiers » : tout. Chaque rangée mène à sa place : fiche du document (rubrique), fiche de l'intervention à ses pièces jointes (V1), onglet « Plans », « Documents » ou « Photos » du chantier (F5).

### Droits (R3, D-280)

`documents_visible_to(user)` (rubrique), `attachments_visible_to(user)` (V1), `worksites_visible_to(user)` avec la règle de `field_documents` (plans et documents), photos des chantiers visibles. Liste, fiche, fichier, recherche, nombres, encadrés et tableau de bord passent par elles ; 404 sinon. Le bureau voit tout ; un compte désactivé ou sans terrain ne voit rien du terrain. Le formulaire et la base refusent « prix » avec « équipe ».

### Fichiers et vidéos (R4, R5, D-286)

`documents:file` : droits d'abord, puis `ranges.response(request, document.file, ...)` : 200 ou 206, 416, `HEAD` ; plage ouverte servie par morceaux de 4 Mio ; en-têtes de la V1 (`nosniff`, `no-store`) ; `inline` sauf `?telecharger=1`. La fiche montre `<video controls preload="metadata" playsinline>` avec le lien « Télécharger la vidéo » toujours présent, `<img loading="lazy">` pour une image, un lien d'ouverture pour un PDF. Pas de vignette nouvelle (R11).

### Recherche globale (R6, R7, D-283)

Vue `search` du socle (politique `office`, 403 au terrain) : texte coupé à 100 caractères ; moins de deux lettres ou chiffres : message, aucune requête ; sinon chaque fournisseur, dans l'ordre de D-283, rend son groupe (nombre total et dix résultats en une requête, `COUNT(*) OVER ()`). Fournisseurs et champs :

| Fournisseur (app) | Champs | Droits | « Voir tout » |
|---|---|---|---|
| Interventions (`interventions/search.py`) | numéro (morceau), références du bon et de la facture, objet, description, adresse, demandeur, contact, occupants | bureau : toutes | suivi filtré (`etat=toutes`, `q`) |
| Chantiers (`worksites/search.py`, après F5) | numéro (morceau), nom, adresse, client | bureau : tous | liste des chantiers filtrée |
| Documents (`documents/search.py`) | titre et nom d'origine des quatre sortes | R3 | vue « Tous les fichiers » filtrée |
| Immeubles, demandeurs, personnes (`directory/search.py`) | clés normalisées existantes | bureau | répertoire filtré |
| Employés (`staff/search.py`) | prénom, nom, identifiant | bureau (comme la liste des employés) | liste des employés filtrée |
| Bons reçus (`intake/search.py`) | expéditeur, objet, nom du fichier | bureau | bons reçus filtrés |
| Groupes (`chat/search.py`) | nom | membre ; Direction : tous (nom et membres, D-230) | — |

En-tête : le champ de la maquette (« Rechercher (intervention, chantier, document…) ») au grand écran pour le bureau, vers `search` ; au téléphone, une loupe à côté de la cloche. Les listes qui ont leur propre recherche en tête gardent leur règle (D-140). La recherche des demandes et du suivi gagne l'objet et la description (R7), pour que « Voir tout » montre ce que le groupe annonce.

### Tableau de bord et menu (R8, D-281, D-282)

`library.provider().office(user, today)` : avec `documents`, la troisième tuile devient « Documents récents » (nombre de documents rangés des sept derniers jours, vers la vue « Documents » filtrée) et le bloc du bas montre les trois derniers documents rangés (icône PDF, photo, plan ou vidéo ; nom ; « Ajouté aujourd'hui – 10:14 », « Ajouté hier – 16:32 » ou la date ; « Voir tout ») ; sans fournisseur, le tableau de bord garde son état de F5. Menu du bureau : « Documents » (icône dossier) après « Employés » ; pastille neutre « n à planifier » sur « Planning » (`nav_to_plan`, déjà calculé paresseusement pour le bureau) ; nombre sur le bouton « À planifier » des vues du planning. Menu du terrain : « Documents » après « Chantiers ». « Accès rapide » : tuile « Documents » pour tous (D-284).

### Écrans (maquettes s1-13, s1-16, C2)

- Liste : en tête, onglets de vue (« Documents », « Tous les fichiers »), champ de recherche à loupe et « Ajouter un document » (bureau) comme s1-16 ; filtres (nature, rattachement, période) en listes déroulantes compactes ; rangées de s1-16 : tuile d'icône à la place de la photo, titre, ligne secondaire (rattachement · auteur · date), pastille de visibilité (bureau), chevron ; pages « Précédent / Suivant ».
- Fiche : cartes C2 (s1-08) : en-tête (icône, titre, nature), « Informations » (rattachement, ajouté le, par, taille, visibilité), aperçu, actions (« Télécharger », « Modifier », « Retirer »).
- Recherche : un groupe par carte (titre et nombre), rangées de s1-16, « Voir tout ».
- Tableau de bord : tuile et bloc de s1-13 (icône PDF rouge, photo bleue ; « Voir tout › »).

### Journal (FR-026)

`documents.add`, `documents.update` (par champ : libellé, plan, rattachement, visibilité, prix, avec avant et après), `documents.remove` ; `object_type="documents.document"`, `object_id` ; jamais le contenu d'un fichier.

### Exploitation (R10, FR-028)

Aucun changement du serveur : 200 Mo par envoi sous les 220 Mo de Caddy. Les vidéos s'ajoutent au volume des fichiers et aux sauvegardes existantes ; la surveillance de T3 alerte à 85 % du disque ; le runbook dit l'ordre de grandeur (une vidéo de 50 Mo pèse autant qu'une centaine de photos réduites du terrain, estimées à 500 Ko chacune) et que faire si le disque monte (retirer les vidéos inutiles, agrandir le volume).

## Tranches d'implémentation

1. **Recherche (sans F5)** : `core/search.py`, `core/textsearch.py`, vue et gabarit `search`, champ de l'en-tête et loupe ; fournisseurs interventions (et `tracking._search` : objet, description), répertoire, employés, bons reçus, groupes ; tests (droits, groupes, nombre de lectures, caractères spéciaux).
2. **« À planifier » (D-282)** : pastille du menu, nombre sur le bouton du planning ; tests.
3. **Fichiers** : `video.py` et `ranges.py` (fonctions pures) ; tests unitaires.
4. **Fusion de `main` après la PR 45**, puis **app `documents`** : modèle et migration, droits, services, vues, menu, rubriques, gabarits ; fournisseurs de recherche des documents et des chantiers ; tests.
5. **Fiches** : encadrés de l'intervention (bureau, terrain), du répertoire (immeuble, lieu), du chantier (`worksites/boxes.py`).
6. **Tableau de bord** : `interventions/library.py`, tuile et bloc (D-281).
7. **Performance** : `seed_volume`, `measure_search`, relevés ; tests du nombre de lectures.
8. **E2E et look** : parcours bureau et téléphone, 320 px, vidéo VP9, axe ; planches côte à côte avec s1-13 ; runbook, modèle de menaces, `docs/plans/current.md`.

Si la PR 45 n'est pas fusionnée à la fin de la tranche 3, la tranche 4 commence sans le rattachement « chantier » (migration `0002` additive ensuite) : aucune modification du code des chantiers avant sa fusion.

## Project Structure

### Documentation (this feature)

```text
specs/016-documents-recherche/
├── spec.md
├── plan.md              # ce fichier
├── research.md          # R1 à R12
├── data-model.md
├── quickstart.md
├── contracts/routes.md
├── checklists/requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
apps/documents/
├── __init__.py
├── apps.py                  # DocumentsConfig : inscription des registres
├── models.py                # Document
├── access.py                # documents_visible_to, règles des quatre sortes
├── catalog.py               # liste réunie (UNION ALL), documents récents
├── services.py              # add, update, remove
├── video.py                 # structure MP4 et MOV (R4)
├── ranges.py                # réponses par plages (R5)
├── search.py                # fournisseur de recherche (quatre sortes)
├── boxes.py                 # encadrés : intervention, répertoire, chantier ; bloc du tableau de bord
├── forms.py
├── urls.py
├── views.py                 # liste, fiche, fichier, ajout, modification, retrait
├── management/commands/seed_volume.py, measure_search.py
├── migrations/0001_initial.py
├── static/documents/upload.js
└── templates/documents/     # list.html, _row.html, detail.html, form.html, remove.html,
                             # _box.html, _recent_box.html
apps/core/search.py, apps/core/textsearch.py, apps/core/views.py (search),
apps/core/urls.py, apps/core/templates/core/search.html, apps/core/templates/base.html,
apps/core/sections.py, apps/core/static/core/site.css
apps/interventions/library.py, apps/interventions/search.py, apps/interventions/tracking.py,
apps/interventions/views_planning.py (tableau de bord), templates du tableau de bord et du planning
apps/directory/search.py (fournisseur), apps/directory/history.py (en-tête)
apps/staff/search.py, apps/intake/search.py, apps/chat/search.py (+ leur apps.py)
apps/worksites/boxes.py, apps/worksites/search.py (+ apps.py, vue et gabarit de la fiche) — après F5
config/settings.py (INSTALLED_APPS), config/urls.py
tests/documents/             # test_models, test_video, test_ranges, test_access, test_catalog,
                             # test_services, test_views, test_files, test_boxes,
                             # test_concurrency, test_performance
tests/core/test_search.py, tests/<app>/test_search.py, tests/e2e/test_documents.py,
tests/e2e/test_search.py, tests/files/ (vidéo VP9 de test), tests/test_boundaries.py
```

**Structure Decision**: une app Django de plus, comme `worksites` et `chat` ; les fournisseurs de recherche dans leur app ; le socle ne connaît que ses registres.

## Rollout

- Migration `documents.0001` (une table nouvelle) : compatible avec la version en service (D-071), vérifiée par `tests/test_migration_safety.py` et par la répétition du déploiement.
- Fusion et mise en ligne automatiques (D-078) ; aucune intervention sur le serveur ; aucune note de relais.
- Retour arrière vers une version d'avant F8 : la table reste (aucune donnée perdue), la rubrique disparaît du menu, le tableau de bord revient à « À planifier » ; les fichiers restent sur le volume.

## Complexity Tracking

| Choix | Pourquoi | Alternative plus simple écartée |
|---|---|---|
| Liste réunie par UNION ALL de quatre sortes | « Pièces jointes de la V1 et documents des chantiers réunis » sans migrer ni copier | Copier les fichiers dans une table commune : migration de données, double vérité |
| Réponses par plages | L'iPhone ne lit une vidéo qu'avec des réponses 206 ; morceaux bornés pour les fils de gunicorn | Faire servir les fichiers par Caddy : changement du serveur |
| Normalisation SQL du texte | Recherche sans accents sur des champs non normalisés, sans extension ni migration ailleurs | `unaccent` ou plein texte : extension et index dans les tables des autres lots |
