# Implementation Plan: Documents et recherche globale

**Branch**: `f8-documents-recherche` (lot F8 ; dossier `specs/016-documents-recherche/`) | **Date**: 2026-12-19 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/016-documents-recherche/spec.md`

## Summary

Une nouvelle application Django `documents` porte la rubrique « Documents » : documents rattachés à l'entreprise, à un immeuble, à un lieu ou à une intervention (PDF, images, plans, vidéos MP4 ou MOV de 50 Mo), « bureau seulement » par défaut, « montré à l'équipe » au choix du bureau, jamais avec « contient des prix » (formulaire et base de données). Les plans, documents et photos d'un chantier restent ceux de F5 ; une vidéo de chantier se range avec son immeuble, que la fiche du chantier montre (D-289). La rubrique réunit sans copie, par une requête UNION ALL, ses documents, les pièces jointes de la V1 et les fichiers des chantiers (F5), en deux vues (« Documents », par défaut ; « Tous les fichiers », D-281), avec les droits de chaque sorte appliqués côté serveur à chaque chemin (D-280). Les vidéos sont vérifiées sur leur structure (format ISO de base), avec une table des types propre à `documents` (D-286), et servies par plages (206), pour se lire et avancer au téléphone. La recherche globale du bureau passe par un registre du socle (`apps/core/search.py`) que chaque application alimente avec ses objets, ses droits et le prédicat de sa liste « Voir tout » (D-283) ; le champ de l'en-tête de la maquette s1-13 y mène. Le tableau de bord prend la tuile et le bloc « Documents récents » de la maquette par un registre côté interventions ; « À planifier » devient une pastille de l'entrée « Planning » du menu (D-282). Aucune migration hors de `documents`, aucune dépendance nouvelle, aucun changement du serveur (Caddy accepte déjà 220 Mo par envoi). Décisions D-280 à D-289, menaces TM-060 à TM-064.

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001) ; un fichier de script sans bibliothèque (`documents/upload.js` : somme des tailles avant l'envoi), sous la CSP stricte.

**Primary Dependencies**: aucune nouvelle. Contrôle des fichiers de la V1 (`apps/core/uploads.py`) ; journal (`apps/core/audit.py`) ; droits des pièces jointes (`apps/interventions/attachments.py`, `access.py`) et des chantiers (`apps/worksites/access.py`, F5) ; normalisation du répertoire (`apps/directory/normalize.py`, `search.py`) ; registres existants (`apps/interventions/extensions.py`, qui gagne un point d'extension des fichiers de la fiche ; `apps/directory/history.py`) et nouveaux (`apps/core/search.py`, `apps/interventions/library.py`, `apps/worksites/boxes.py`).

**Storage**: PostgreSQL 18 ; migration `documents/0001_initial` (une table nouvelle, additive, compatible avec la version en service : D-071, `apps/core/migration_safety.py` ; sans dépendance aux chantiers). Types de fichiers de la rubrique dans `apps/documents/files.py` ; `EXTENSIONS` de la V1, qui fixe les contraintes des pièces jointes et des documents des chantiers, ne change pas (D-286). Fichiers sous `MEDIA_ROOT/documents/<année>/<nom aléatoire>` (volume persistant des pièces jointes, mêmes sauvegardes), servis seulement par une vue qui contrôle les droits.

**Testing**: pytest + pytest-django sur PostgreSQL éphémère : unitaires (structure des vidéos sur des octets fabriqués, plages, nature, normalisation SQL comparée à la normalisation Python), intégration (services, vues, filtres, pagination, recherche, tableau de bord, encadrés), droits (bureau, technicien concerné, autre technicien, compte désactivé, compte sans terrain : pour chacune des quatre sortes et chaque chemin), concurrence (deux retraits simultanés en vraies transactions), nombre de lectures borné (liste réunie, page de recherche), frontières et inventaire des routes, contrat de non-régression des recherches existantes (revue, R6) ; Playwright (bureau 1280×800, téléphone 390×844 et 320 px, axe ; lecture d'une vidéo MP4 en VP9) ; passage de l'agent dans le navigateur sur une instance locale fictive (port 8801) ; mesure locale sur données fictives de taille réelle (R9).

**Target Platform**: serveur Linux (image distroless, conteneur en lecture seule, `/tmp` sur disque) ; navigateurs récents au bureau et au téléphone (Safari de l'iPhone compris pour la lecture par plages).

**Project Type**: application web serveur (rendu HTML ; un script pour la somme des tailles).

**Performance Goals**: recherche globale sous une seconde au 95e centile sur données fictives de taille réelle (SC-001, R9) ; liste réunie sous une seconde, en un nombre fixe de lectures par page ; tableau de bord : deux lectures de plus au plus (nombre et trois rangées) ; vidéo : premiers octets servis sans lire le fichier entier ; une plage ouverte (`bytes=a-`) bornée à 4 Mio par réponse ; une plage explicite servie telle quelle, lue par blocs, jamais en entier en mémoire.

**Constraints**: CSP inchangée (`script-src 'self'`, aucun style en ligne, `media-src` couvert par `default-src 'self'`) ; aucun prix chez le technicien, par aucun chemin (D-280, TM-060) ; frontières des couches (`tests/test_boundaries.py`) ; migrations hors de `documents` interdites (F6, F7, F14 en parallèle) ; en-tête de `base.html` réservé à ce lot pendant F8 ; Bandit (aucun `mark_safe`, `format_html_join`) ; français simple ; nouvelles règles de style dans une section à part de `site.css` (classes `doc-` et `search-`) ; cibles de 44 px au téléphone (FR-051), aucun défilement de côté de 320 px au grand écran, WCAG AA.

**Scale/Scope**: une dizaine de comptes ; volumes de dix ans d'activité (spec, Assumptions) ; 6 routes nouvelles dans `documents`, 1 dans le socle (`search`) ; 9 groupes de recherche fournis par 7 apps ; 1 table nouvelle.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principe | Vérification | État |
|---|---|---|
| I. Produit vérifiable | Critères Given/When/Then et SC mesurables ; choix faits sans attendre consignés en décisions proposées (D-280 à D-289) ; mesure de SC-001 sur données fictives de taille réelle, relevé daté | OK |
| II. Simplicité et réversibilité | Une app et une table de plus ; liste réunie sans copie ni index tenu à jour (R2) ; recherche sans extension ni moteur externe (R6, R7) ; aucune dépendance ; registres sur le modèle de ceux déjà relus (chantiers, répertoire) | OK |
| III. Sécurité et confidentialité | Droits par objet côté serveur, une fonction par sorte réutilisée par chaque chemin (R3) ; 404 pour tout document non permis ; « prix » et « équipe » jamais ensemble (contrainte en base) ; vidéos reconnues sur leur structure (R4) ; plages bornées et strictes (R5) ; recherche réservée au bureau, motifs échappés (R7) ; modèle de menaces mis à jour (TM-060 à TM-064) | OK |
| IV. Tests et CI | Négatifs pour chaque sorte et chaque chemin, concurrence, nombre de lectures borné, E2E avec axe au bureau, au téléphone et à 320 px, frontières et inventaire des routes ; aucun seuil abaissé, aucun contrôle retiré | OK |
| V. Chaîne de production sûre | Aucune dépendance ni image nouvelle ; une petite vidéo de test fabriquée (sans donnée réelle) ; même artefact et mêmes scans ; mise en ligne du dev partagé par D-078 seulement | OK |
| VI. Exploitation et durabilité des données | Migration additive et compatible (D-071) ; aucune modification du serveur (R10) ; fichiers sur le volume persistant et dans les sauvegardes existantes ; espace disque suivi par la surveillance de T3 (alerte à 85 %), runbook complété (vidéos) ; aucune donnée fictive sur le dev partagé (`seed_volume` refusé sur un environnement protégé) | OK |
| VII. Responsabilité humaine | Décisions « proposé (agent), à valider au premier usage » ; questions portées au client (durée des vidéos, prix sur les pièces jointes, ajout par les techniciens, vidéo rangée sur un chantier) ; aucune validation humaine remplie par l'agent | OK |
| VIII. Connaissances et preuves | Spec, plan, recherche, modèle, routes et tâches dans `specs/016-documents-recherche/` ; mesures datées ; conclusions de la revue technique intégrées ici | OK |

## Design

### Couches et registres (R1, D-287)

`documents` se place au-dessus d'`interventions` et de `worksites` : elle lit `core`, `accounts`, `directory`, `interventions` et `worksites` ; aucune app ne l'importe (nouvelles entrées de `FORBIDDEN`). Les apps du dessous montrent ce qu'elle fournit par des registres, sans nommer ses routes :

- `apps/core/search.py` (nouveau) : registre des fournisseurs de recherche, chacun inscrit sous sa clé ; l'ordre des groupes de D-283 en une seule liste `ORDER` ; la correspondance du texte (R7) ; la vue `search` du socle (R6 ; revue, R1) ;
- `apps/interventions/library.py` (nouveau, comme `sites.py`) : tuile et bloc « Documents récents » du tableau de bord ;
- `apps/interventions/extensions.py` (existant) : point d'extension nouveau des fichiers de la fiche (`register_file_tiles`, `file_tiles(request, intervention, *, for_field)`) : au téléphone, les documents rangés de l'intervention, de son lieu et de son immeuble s'ajoutent aux vignettes de la carte « Documents / Photos » de s1-08 ; au bureau, sous « Pièces jointes », une sous-liste « Documents rangés » avec « Ajouter un document » ; `detail_boxes` reste tel quel (revue, R4) ;
- `apps/directory/history.py` (existant : « blocs HTML de la fiche d'un immeuble ou d'un lieu ») : bloc « Documents » ; son en-tête de module est élargi (« historique et documents »), sans changer son contrat ;
- `apps/worksites/boxes.py` (nouveau, après la fusion de F5) : documents de l'immeuble du chantier sur sa fiche, sous ses plans et documents (un registre et une boucle dans le gabarit, rien d'autre dans F5 ; D-289).

Liens par nom de route : seuls le menu (`core/templates/base.html`) et les rubriques (`core/sections.py` : « Accès rapide », rubrique ouverte) nomment `documents:list` (liste fermée `DOCUMENT_LINKS`, vérifiée comme `CHAT_LINKS`).

### Modèle (data-model.md)

`Document` : fichier, nom d'origine, type reconnu, taille, empreinte, libellé, « plan », au plus un rattachement parmi immeuble, lieu, intervention (aucun = entreprise ; jamais un chantier, D-289), « montré à l'équipe », « contient des prix », ajout, retrait. Contraintes en base : un rattachement au plus, jamais prix et équipe ensemble, type et taille selon la table `CONTENT_TYPES` de `apps/documents/files.py` (D-286), plan jamais pour une vidéo, retrait complet. Clés étrangères en `PROTECT` : un objet qui porte des documents ne peut pas disparaître sans eux (aucune suppression d'immeuble, de lieu ni d'intervention n'existe aujourd'hui).

### Ajouter, modifier, retirer (`apps/documents/services.py`, D-285)

`add(files, *, target, actor, label, is_plan, team_visible, has_prices)` :

1. Contrôles avant toute écriture : bureau ; 1 à 10 fichiers ; 200 Mo au plus en tout ; prix et équipe jamais ensemble ; libellé (120 caractères) seulement pour un seul fichier ; chaque fichier : PDF ou image par `check_file` (20 Mo, contenu reconnu, extension cohérente, conseil HEIC), sinon vidéo par `video.check` (50 Mo, structure, extension, R4) ; « plan » refusé pour une vidéo.
2. Fichiers écrits sous un nom généré par `documents` (dossier `documents/<année>/`, nom aléatoire, extension tirée de `CONTENT_TYPES`), par `save_upload` ; la vue d'ajout travaille hors de la transaction de la requête (`non_atomic_requests`, comme D-065) et `services.add` ouvre sa propre transaction (`transaction.atomic()`) pour les lignes et le journal ; un échec efface les fichiers déjà écrits (comme `attachments.add_all`) : un seul fichier refusé, rien n'est rangé (D-026).

`update(document, *, actor, **changes)` : verrou de la ligne, contrôles identiques (rattachement existant, prix et équipe), journal avant et après par champ. `remove(document, *, actor)` : verrou de la ligne ; déjà retiré → rien (message « Ce document était déjà retiré ») ; sinon `removed_at` et `removed_by`, journal, fichier effacé après la validation (`transaction.on_commit`).

Rattachement (formulaire) : depuis la rubrique, « Notre entreprise » ou « Intervention, chantier ou immeuble », trouvé en tapant (D-692 ; `places.py`, `views_suggest.py`) ; depuis une fiche, l'objet et ses parents (une intervention : elle-même, son lieu, son immeuble ; un lieu : lui-même, son immeuble ; un immeuble : lui-même ; un chantier : son immeuble, D-289) ; la modification propose les mêmes choix à partir du rattachement actuel, plus « Entreprise ». Un numéro inconnu est refusé avec un message, le reste du formulaire est gardé.

### Liste réunie (`apps/documents/catalog.py`, R2, D-281)

Quatre requêtes alignées (data-model.md), construites par une seule fonction depuis une seule liste de colonnes (toutes en annotations nommées, mêmes types, même ordre), filtrées par les droits (R3) et les filtres de la page, réunies (`union(all=True)`), triées par date, sorte, identifiant décroissants, coupées par page de 25 ; nombre total = somme des quatre comptages (mêmes filtres) ; puis une lecture par sorte présente dans la page pour les objets liés (rattachement, auteur). Avant la fusion de F5, les deux branches des chantiers (plans et documents, photos) manquent et la réunion en compte deux. Vue « Documents » : rubrique entière, plans et documents des chantiers, pièces jointes de nature « Document » ; « Tous les fichiers » : tout. Chaque rangée mène à sa place : fiche du document (rubrique), fiche de l'intervention à ses pièces jointes (V1), onglet « Plans », « Documents » ou « Photos » du chantier (F5).

### Droits (R3, D-280)

`documents_visible_to(user)` (rubrique ; technicien : montré à l'équipe, sans prix, non retiré, et rattaché à l'entreprise, à une intervention qu'il voit sur le terrain, à un immeuble où il a une intervention ou un chantier qu'il voit, ou à un lieu où il a une intervention qu'il voit ou dont l'immeuble a un chantier qu'il voit ; D-280, sans rattachement « chantier » depuis D-289), `attachments_visible_to(user)` (V1), `worksites_visible_to(user)` avec la règle de `field_documents` (plans et documents), photos des chantiers visibles. Liste, fiche, fichier, recherche, nombres, tuiles de la fiche, blocs, encadrés et tableau de bord passent par elles ; 404 sinon. Le bureau voit tout ; un compte désactivé ou sans terrain ne voit rien du terrain. Le formulaire et la base refusent « prix » avec « équipe ».

### Fichiers et vidéos (R4, R5, D-286)

`documents:file` : droits d'abord, puis `ranges.response(request, document.file, ...)` : 200 ou 206, 416, `HEAD` ; une plage ouverte (`bytes=a-`) bornée à 4 Mio ; une plage explicite (`a-b`, `-n`) servie telle quelle, lue par blocs ; plage mal formée, plusieurs plages ou `If-Range` → 200 entier ; plage hors du fichier → 416 (`Content-Range: bytes */taille`) ; la sonde `bytes=0-1` de Safari → 206 de deux octets ; `nosniff` de la V1 et `Cache-Control: no-store, no-transform` (aucune compression par Caddy ni par un intermédiaire) ; `inline` sauf `?telecharger=1`. La fiche montre `<video controls preload="metadata" playsinline>` avec le lien « Télécharger la vidéo » toujours présent, `<img loading="lazy">` pour une image, un lien d'ouverture pour un PDF. Pas de vignette nouvelle (R11).

### Recherche globale (R6, R7, D-283)

Vue `search` du socle (politique `office`, 403 au terrain) : texte coupé à 100 caractères ; moins de deux lettres ou chiffres : message, aucune requête ; sinon chaque fournisseur, dans l'ordre `ORDER` du socle (D-283), rend son groupe (nombre total et dix résultats en une requête, `COUNT(*) OVER ()`). Chaque fournisseur appelle la même fonction que sa liste « Voir tout » (revue, R5) : le nombre du groupe est celui de la liste. Fournisseurs et prédicats :

| Groupe (app) | Prédicat (le même que « Voir tout ») | Droits | « Voir tout » |
|---|---|---|---|
| Interventions (`interventions/search.py`) | `tracking._search` : numéro et références du bon et de la facture par morceau ; demandeur, contact, occupants, adresse par début de mot ; objet et description ajoutés (début de mot, sans accents) | bureau : toutes | suivi filtré (`etat=toutes`, `q`) |
| Chantiers (`worksites/search.py`, après F5) | `search_filter` de la liste des chantiers de F5 : chaque mot est un morceau du nom, du numéro, de la rue, de la localité ou du client (bureau seulement), désormais sans accents | `worksites_visible_to` (bureau : tous) | liste des chantiers filtrée (`etat=tous`, `q`) |
| Documents (`documents/search.py`) | titre et nom d'origine des quatre sortes, début de mot, sans accents (un prédicat pour la vue et le groupe) | R3 | vue « Tous les fichiers » filtrée |
| Immeubles, demandeurs, personnes (`directory/search.py`, trois fournisseurs) | `search.buildings`, `search.requesters`, `search.persons` (clés normalisées) ; les personnes en deux lectures (leur logement actuel distingue les homonymes) | bureau | répertoire filtré, qui annonce « Les 20 premiers sur N » quand il coupe |
| Employés (`staff/search.py`, tiré de la vue) | prénom, nom, fonction par morceau de mot, sans accents ; identifiant pour la Direction | Bureau : comptes actifs ; Direction : tous | liste des employés filtrée |
| Bons reçus (`intake/search.py`, tiré de la vue) | champs de `SEARCHED` (expéditeur, objet, nom du fichier, propositions) par morceau du texte, sans accents | bureau | bons reçus filtrés, vue « Tous » (`etat=tous`, sans onglet, les plus récents d'abord) |
| Groupes (`chat/search.py`) | nom, par début de mot, sans accents | membre ; Direction : tous (nom et membres, D-230 ; un groupe dont elle n'est pas membre mène à ses membres) | — |

En-tête : le champ de la maquette (« Rechercher (intervention, chantier, document…) ») au grand écran pour le bureau, vers `search` ; au téléphone, une loupe à côté de la cloche. Les listes qui ont leur propre recherche en tête gardent leur règle (D-140). Le prédicat commun des listes d'interventions (`tracking.searched` : demandes, suivi, facturation, à planifier, rattachement d'un bon) gagne l'objet et la description (R7) : ces listes trouvent ce qu'elles trouvaient, et davantage (revue, R6).

### Tableau de bord et menu (R8, D-281, D-282)

`library.provider().office(user, today)` : avec `documents`, la troisième tuile devient « Documents récents » (nombre de documents rangés des sept derniers jours, vers la vue « Documents » filtrée) et le bloc du bas montre les trois derniers documents rangés (icône PDF, photo, plan ou vidéo ; nom ; le chantier ou la rue depuis la recette finale, N-F4 ; « Voir tout ») ; sans fournisseur, le tableau de bord garde son état de F5. Menu du bureau : « Documents » (icône dossier) après « Employés » ; pastille neutre « n à planifier » sur « Planning » (`nav_to_plan`, déjà calculé paresseusement pour le bureau) ; nombre sur le bouton « À planifier » des vues du planning. Menu du terrain : « Documents » après « Chantiers ». « Accès rapide » : tuile « Documents » pour tous (D-284).

Relevé de convergence (19.12.2026, T049, SC-005) : sur 1280 × 720, avec les données fictives du kit, la page du tableau de bord mesure 886 px. Le bloc « Documents récents » tient dans les 215 px de la rangée du bas (environ 202 px ; contrôlé par l'E2E) ; le dépassement vient des blocs des chantiers (F5) : « Échéances chantiers » (cinq rangées, 253 px) porte la colonne de droite à 403 px au lieu des 240 px du planning, et « Chantiers en cours » (trois rangées avec photo, liste de 207 px) porte la rangée du bas à 268 px. Hors du périmètre de F8 : signalé comme suite à donner (D-138).

### Écrans (maquettes s1-13, s1-16, C2)

- Liste : en tête, onglets de vue (« Documents », « Tous les fichiers »), champ de recherche à loupe et « Ajouter un document » (bureau) comme s1-16 ; filtres (nature, rattachement, période) en listes déroulantes compactes ; rangées de s1-16 : tuile d'icône à la place de la photo, titre, ligne secondaire (rattachement · auteur · date), pastille de visibilité (bureau), chevron ; pages « Précédent / Suivant ».
- Fiche : cartes C2 (s1-08) : en-tête (icône, titre, nature), « Informations » (rattachement, ajouté le, par, taille, visibilité), aperçu, actions (« Télécharger », « Modifier », « Retirer »).
- Recherche : un groupe par carte (titre et nombre), rangées de s1-16, « Voir tout ».
- Fiche d'une intervention : au téléphone, les documents rangés (intervention, lieu, immeuble) en vignettes dans la carte « Documents / Photos » de s1-08, comptés dans son nombre ; au bureau, sous « Pièces jointes », une sous-liste « Documents rangés » et « Ajouter un document » (revue, R4).
- Fiche d'un chantier (après F5) : les documents de son immeuble sous ses plans et documents (D-289).
- Tableau de bord : tuile et bloc de s1-13 (icône PDF rouge, photo bleue ; « Voir tout › »).

### Journal (FR-026)

`documents.add`, `documents.update` (par champ : libellé, plan, rattachement, visibilité, prix, avec avant et après), `documents.remove` ; `object_type="documents.document"`, `object_id` ; jamais le contenu d'un fichier.

### Exploitation (R10, FR-028)

Aucun changement du serveur : 200 Mo par envoi sous les 220 Mo de Caddy. Les vidéos s'ajoutent au volume des fichiers et aux sauvegardes existantes ; la surveillance de T3 alerte à 85 % du disque ; le runbook dit l'ordre de grandeur (une vidéo de 50 Mo pèse autant qu'une centaine de photos réduites du terrain, estimées à 500 Ko chacune) et que faire si le disque monte (retirer les vidéos inutiles, agrandir le volume).

## Tranches d'implémentation

1. **Recherche (sans F5)** : `core/search.py` (registre, `ORDER`, correspondance), vue et gabarit `search`, champ de l'en-tête et loupe ; prédicats partagés (`tracking._search` : objet, description ; `staff/search.py` et `intake/search.py` tirés des vues, sans accents) ; fournisseurs interventions, répertoire (trois), employés, bons reçus, groupes ; tests (droits, groupes, nombre de lectures, caractères spéciaux, nombre du groupe = « Voir tout », contrat de non-régression).
2. **« À planifier » (D-282)** : pastille du menu, nombre sur le bouton du planning ; tests.
3. **Fichiers** : `files.py` (types), `video.py` et `ranges.py` (fonctions pures) ; tests unitaires.
4. **App `documents`** (sans dépendance à F5) : modèle et migration, droits, services, vues, menu, rubriques, gabarits ; liste réunie des documents de la rubrique et des pièces jointes ; fournisseur de recherche des documents ; tests.
5. **Fiches** : tuiles des fichiers de l'intervention (téléphone : carte « Documents / Photos » ; bureau : sous « Pièces jointes ») ; blocs du répertoire (immeuble, lieu).
6. **Chantiers, après la fusion de la PR 45 dans `main` puis de `main` dans la branche** : branche des fichiers des chantiers dans la liste réunie, fournisseur des chantiers, documents de l'immeuble sur la fiche d'un chantier (`worksites/boxes.py`).
7. **Tableau de bord** : `interventions/library.py`, tuile et bloc (D-281) ; réécriture des assertions de la tuile « À planifier » de F5 (revue, R6).
8. **Performance** : `seed_volume` (test à très petite échelle en CI), `measure_search`, relevés ; tests du nombre de lectures.
9. **E2E et look** : parcours bureau et téléphone, 320 px, vidéo VP9, axe ; planches côte à côte avec s1-13 ; runbook, modèle de menaces, `docs/plans/current.md`.

La table nouvelle ne dépend pas de F5 (D-289) : les tranches 1 à 5 avancent avant la fusion de la PR 45 ; tout code qui lit ou touche les chantiers (tranches 6 et 7) attend sa fusion dans `main`, puis la fusion de `main` dans la branche.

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
├── checklists/requirements.md, checklists/securite-et-droits.md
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
├── files.py                 # CONTENT_TYPES : types, extensions, tailles ; nom généré (D-286)
├── video.py                 # structure MP4 et MOV (R4)
├── ranges.py                # réponses par plages (R5)
├── search.py                # fournisseur de recherche (quatre sortes)
├── boxes.py                 # tuiles de la fiche d'une intervention, blocs du répertoire,
│                            # documents de l'immeuble d'un chantier ; bloc du tableau de bord
├── forms.py
├── urls.py
├── views.py                 # liste, fiche, fichier, ajout, modification, retrait
├── management/commands/seed_volume.py, measure_search.py
├── migrations/0001_initial.py
├── static/documents/upload.js
└── templates/documents/     # list.html, _row.html, detail.html, form.html, remove.html,
                             # _box.html, _recent_box.html
apps/core/search.py (registre, ORDER, correspondance), apps/core/views.py (search),
apps/core/urls.py, apps/core/templates/core/search.html, apps/core/templates/base.html,
apps/core/sections.py, apps/core/static/core/site.css
apps/interventions/library.py, apps/interventions/search.py, apps/interventions/tracking.py,
apps/interventions/extensions.py (tuiles des fichiers), vues et gabarits des fiches (bureau, terrain),
apps/interventions/views_planning.py (tableau de bord), templates du tableau de bord et du planning
apps/directory/search.py (fournisseurs), apps/directory/history.py (en-tête)
apps/staff/search.py, apps/intake/search.py (prédicats tirés des vues), apps/chat/search.py
(+ leur apps.py ; apps/staff/views.py et apps/intake/views.py appellent les prédicats)
apps/worksites/boxes.py, apps/worksites/search.py (+ apps.py, vue et gabarit de la fiche) — après F5
config/settings.py (INSTALLED_APPS), config/urls.py
tests/documents/             # test_models, test_video, test_ranges, test_access, test_catalog,
                             # test_services, test_views, test_files, test_boxes,
                             # test_concurrency, test_performance
tests/core/test_search.py, tests/<app>/test_search.py, tests/e2e/test_documents.py,
tests/e2e/test_search.py, tests/assets/une-seconde.mp4 (vidéo VP9 de test), tests/test_boundaries.py
```

**Structure Decision**: une app Django de plus, comme `worksites` et `chat` ; les fournisseurs de recherche dans leur app ; le socle ne connaît que ses registres.

## Rollout

- Migration `documents.0001` (une table nouvelle, sans dépendance aux chantiers) : compatible avec la version en service (D-071), vérifiée par `tests/test_migration_safety.py` et par la répétition du déploiement ; aucune migration ailleurs (`makemigrations --check`).
- Fusion et mise en ligne automatiques (D-078) ; aucune intervention sur le serveur ; aucune note de relais.
- Retour arrière vers une version d'avant F8 : la table reste (aucune donnée perdue), la rubrique disparaît du menu, le tableau de bord revient à « À planifier » ; les fichiers restent sur le volume.

## Complexity Tracking

| Choix | Pourquoi | Alternative plus simple écartée |
|---|---|---|
| Liste réunie par UNION ALL de quatre sortes | « Pièces jointes de la V1 et documents des chantiers réunis » sans migrer ni copier | Copier les fichiers dans une table commune : migration de données, double vérité |
| Réponses par plages | L'iPhone ne lit une vidéo qu'avec des réponses 206 ; plage ouverte bornée (4 Mio) pour les fils de gunicorn | Faire servir les fichiers par Caddy : changement du serveur |
| Normalisation SQL du texte | Recherche sans accents sur des champs non normalisés, sans extension ni migration ailleurs | `unaccent` ou plein texte : extension et index dans les tables des autres lots |

## Revue technique GStack (plan-eng-review, 19.12.2026)

Cible fixe : `specs/016-documents-recherche/plan.md` (avec `spec.md`, `research.md`, `data-model.md`, `contracts/routes.md`), nommée dans l'appel de la revue ; branche `f8-documents-recherche` au commit `d9eb08c` (partie d'`origin/main` à `33d5b54`). Fichier de rapport : ce plan. Les constats citent les lignes du plan relu (`d9eb08c`) ; le corps ci-dessus porte les amendements (« Amendements de la revue »).

### Préparation

- Contexte du « brain » : vide. Aside absent (`NEEDS_ASIDE`) : recherche par l'hôte (extraits de résultats, pages non ouvertes), contenu traité comme non fiable.
- Design doc : aucun (`No design doc found`), aucun plan CEO. **D1** (sélecteur, préférence automatique) : A) lancer /office-hours, B) passer. Décision automatique → **B) Skip** : la spécification clarifiée tient lieu d'énoncé du problème, et personne ne peut répondre aux questions d'office-hours.
- Leçons antérieures (10 chargées) : **Prior learning applied: plan-reality-number-receipts (confidence 8/10, from 2026-12-18)** : chaque nombre de la ligne `numbers` a son propre `path:line`. **Prior learning applied: on-commit-before-response-atomic-requests (confidence 9/10, from 2026-12-18)** : `transaction.on_commit` n'efface qu'un fichier au retrait, rien de lent. La leçon « route Bientôt retirée » ne s'applique pas : aucune route « Bientôt » des documents dans `apps/core/urls_soon.py`.
- Historique des chemins existants touchés (`git log`) : 41 commits, aucun retour arrière ; derniers sur `base.html` et la fiche du terrain : F10 (`160cd9f`), F2 (`d257a0e`).
- Chevauchement : PR 45 (F5) ouverte, fusion automatique activée, CI en cours (tête `ffac088`, 19.12.2026 vers 07:45, heure suisse) ; elle touche le tableau de bord, `sites.py` et les chantiers. Lots en parallèle : F6, F14, T4 ; aucune branche distante ne touche `documents`, `core/search.py` ni l'en-tête.

### Step 0 — Scope Challenge

**A. Ce qui existe déjà** (réutilisé, pas reconstruit) :

| Besoin | Existant | Preuve |
|---|---|---|
| Contrôle et écriture des fichiers (PDF, images) | `check_file`, `generated_name`, `save_upload` | `apps/core/uploads.py:130`, `apps/core/uploads.py:172`, `apps/core/uploads.py:177` |
| Fichiers écrits effacés en cas d'échec | `add_all` | `apps/interventions/attachments.py:80` |
| Droits des pièces jointes | `attachments_visible_to` | `apps/interventions/attachments.py:33` |
| Retrait verrouillé, fichier effacé après la validation | `remove_attachment` | `apps/interventions/attachments.py:145` |
| Fichier servi après contrôle (`nosniff`, `no-store`) | `serve` | `apps/interventions/views_attachments.py:55`, `apps/interventions/views_attachments.py:66`, `apps/interventions/views_attachments.py:67` |
| Interventions du technicien, interventions visibles | `interventions_assigned_to`, `interventions_visible_to` | `apps/interventions/access.py:20`, `apps/interventions/access.py:37` |
| Plans et documents des chantiers chez le technicien (F5) | `field_documents`, `worksites_visible_to` | `apps/worksites/access.py:59`, `apps/worksites/access.py:20` (branche `f5-chantiers`) |
| Recherche du suivi | `_search`, `searched` | `apps/interventions/tracking.py:95`, `apps/interventions/tracking.py:115` |
| Recherche du répertoire (début des mots, sans accents) | `starting_with`, `requesters`, `buildings`, `persons` | `apps/directory/search.py:21`, `apps/directory/search.py:33`, `apps/directory/search.py:40`, `apps/directory/search.py:51` |
| Normalisation du texte | `text`, `tokens` | `apps/directory/normalize.py:58`, `apps/directory/normalize.py:72` |
| Encadrés de la fiche d'une intervention | `register_detail_box`, `detail_boxes` | `apps/interventions/extensions.py:117`, `apps/interventions/extensions.py:123` |
| Blocs des fiches du répertoire | `history.register`, `history.blocks` | `apps/directory/history.py:17`, `apps/directory/history.py:24` |
| Registre du tableau de bord (F5) | `sites.register`, `sites.provider` | `apps/interventions/sites.py:130`, `apps/interventions/sites.py:137` (branche `f5-chantiers`) |
| Nombre « À planifier » calculé à la demande | `nav_to_plan` | `apps/interventions/context_processors.py:22` |
| Appartenance aux groupes | `membership_of`, `member_group_names` | `apps/chat/access.py:26`, `apps/chat/access.py:68` |
| Journal | `core.audit.record` | `apps/core/audit.py:10` |
| Politiques d'accès | `POLICIES`, `access_policy` | `apps/core/policies.py:19`, `apps/core/policies.py:22` |
| Contrôle des migrations | `migration_safety` | `apps/core/migration_safety.py:98`, `apps/core/migration_safety.py:111` |
| Fichiers orphelins balayés (bons reçus) | `_orphans` | `apps/intake/services.py:331` |

**Prémisses** (chacune lue dans le code le 19.12.2026 ; aucune non vérifiée) :

| # | Prémisse | Preuve | Verdict |
|---|---|---|---|
| P1 | Une transaction par requête (la vue) | `config/settings.py:146` | vrai |
| P2 | `HEAD` traité comme `GET`, corps retiré, flux compris (premier intergiciel) | `config/settings.py:92` | vrai |
| P3 | `Cache-Control: no-store` posé par défaut ; une vue peut le remplacer | `apps/core/middleware.py:63` | vrai |
| P4 | CSP `default-src 'self'` : vidéos et images du même site permises | `apps/core/middleware.py:3` | vrai |
| P5 | Session enregistrée à chaque requête | `config/settings.py:184` | vrai |
| P6 | Gunicorn : 3 processus de 4 fils, délai de 60 s | `Dockerfile:92`, `Dockerfile:93`, `Dockerfile:94` | vrai |
| P7 | Corps de requête : 220 Mo au plus | `deploy/caddy/Caddyfile:31` | vrai |
| P8 | Caddy compresse les réponses (`encode`) | `deploy/caddy/Caddyfile:27` | vrai |
| P9 | Fichiers : 20 Mo au plus, types de `EXTENSIONS` | `apps/interventions/models.py:16`, `apps/core/uploads.py:24` | vrai |
| P10 | La contrainte du type des pièces jointes est tirée de `EXTENSIONS` | `apps/interventions/models.py:447` | vrai |
| P11 | Même contrainte pour les documents des chantiers (F5) | `apps/worksites/models.py:442` (branche `f5-chantiers`) | vrai |
| P12 | Le nom généré prend son extension dans `EXTENSIONS` | `apps/core/uploads.py:49`, `apps/core/uploads.py:172` | vrai |
| P13 | Les documents des chantiers ont déjà nature (plan, document), libellé, « contient des prix » et « visible par l'équipe », jamais ensemble | `apps/worksites/models.py:397`, `apps/worksites/models.py:413`, `apps/worksites/models.py:414` (branche `f5-chantiers`) | vrai |
| P14 | Les pièces jointes n'ont pas de case « prix » ; « document » et « photo » sont visibles du terrain par défaut, le bon non | `apps/interventions/attachments.py:62` | vrai |
| P15 | Un chantier est rattaché à un immeuble | `apps/worksites/models.py:77` (branche `f5-chantiers`) | vrai |
| P16 | Les encadrés de la fiche se rendent en haut, au bureau et au téléphone | `apps/interventions/templates/interventions/detail.html:18`, `apps/interventions/templates/interventions/field/detail.html:16` | vrai |
| P17 | La fiche du téléphone a sa carte « Documents / Photos » (s1-08) | `apps/interventions/templates/interventions/field/detail.html:56`, `apps/interventions/templates/interventions/field/detail.html:57` | vrai |
| P18 | La fiche du bureau a sa section « Pièces jointes » | `apps/interventions/templates/interventions/detail.html:160` | vrai |
| P19 | Champ de l'en-tête réservé au bureau, 100 caractères | `apps/core/templates/base.html:73`, `apps/core/templates/base.html:79` | vrai |
| P20 | Recherche du suivi : numéro et références par morceau, noms et adresse par début de mot ; ni objet ni description | `apps/interventions/tracking.py:95` | vrai |
| P21 | Liste des employés : actifs seulement pour le Bureau ; morceau de mot, sensible aux accents | `apps/staff/views.py:99`, `apps/staff/views.py:103` | vrai |
| P22 | Bons reçus : morceau du texte entier, sensible aux accents | `apps/intake/views.py:54`, `apps/intake/views.py:121` | vrai |
| P23 | Répertoire : deux lettres au moins, début des mots sur des clés normalisées | `apps/directory/search.py:11`, `apps/directory/search.py:21` | vrai |
| P24 | Aucun effacement d'immeuble ni de lieu (routes du répertoire) | `apps/directory/urls.py:10`, `apps/directory/urls.py:12` | vrai |
| P25 | Vues qui travaillent les fichiers hors de la transaction de la requête (D-065) | `apps/interventions/views_field.py:399`, `apps/interventions/views_field.py:568` | vrai |
| P26 | Le tableau de bord de F5 met « À planifier » en troisième tuile et garde le cadre « Documents récents » | `apps/interventions/templates/interventions/home.html:16`, `apps/interventions/templates/interventions/home.html:92` (branche `f5-chantiers`) | vrai |
| P27 | Frontières des couches, listes fermées de liens | `tests/test_boundaries.py:26`, `tests/test_boundaries.py:136` | vrai |
| P28 | Inventaire des routes publiques | `tests/test_access_inventory.py:15` | vrai |
| P29 | Champ ajouté facultatif, contrainte ajoutée admise | `apps/core/migration_safety.py:98`, `apps/core/migration_safety.py:111` | vrai |
| P30 | Disque : alerte à 85 % ; sauvegardes gardées jusqu'à 12 mois | `docs/operations/runbook.md:12`, `docs/operations/runbook.md:30` | vrai |
| P31 | Fichiers sous `MEDIA_ROOT` | `config/settings.py:240` | vrai |
| P32 | Le backlog prévoit `attachments.py` sans migration | `docs/plans/backlog.md:289` | vrai |

**Changements minimaux** : tout le contenu vient du backlog (`docs/plans/backlog.md:287`) et de la consigne du lot ; aucune coupe de fonctionnalité. La table nouvelle perd un rattachement (le chantier, R2) parce que F5 le porte déjà avec les mêmes règles, pas pour réduire le lot : les cinq rattachements restent couverts.

**Complexité** : environ 70 fichiers touchés, tests et documents compris [estimated], et 6 classes nouvelles [estimated] (`Document`, `DocumentsConfig`, deux formulaires, le groupe et le résultat de la recherche) : la barrière de complexité s'applique (B ci-dessous).

**Recherche** (Aside absent ; hôte ; extraits de résultats consultés le 19.12.2026, pages non ouvertes) :
- Plages et Django : `FileResponse` ne répond pas aux plages, le ticket Django n° 22479 reste ouvert **[Layer 1]** : `ranges.py` (R5 de la recherche) est nécessaire, sans dépendance nouvelle.
- Safari et l'iPhone : une première demande `bytes=0-1` attend une réponse 206 de deux octets ; un `Content-Range` faux bloque la lecture ; une réponse 200 qui ignore la plage empêche la lecture **[Layer 1]** : tests de `ranges.py` (sonde de deux octets, 416, `Content-Range` exact).
- Caddy `encode` : une réponse qui porte `Cache-Control: no-transform` ou déjà un `Content-Encoding` n'est pas encodée ; types encodés par défaut : textes **[Layer 1]** : constat n° 6 de l'architecture.
- Réunion de requêtes (`union` de Django) : après la réunion, peu d'opérations restent permises ; des tickets signalent des cas limites de comptage et de pagination (n° 27982) **[Layer 1]** : constat n° 7.
- Sources (extraits) : code.djangoproject.com/ticket/22479, developer.mozilla.org/en-US/docs/Web/HTTP/Range_requests, caddyserver.com/docs/caddyfile/directives/encode, bugs.webkit.org/show_bug.cgi?id=184447, code.djangoproject.com/ticket/27982.

**TODOS** : pas de `TODOS.md` ; les suites vont dans `docs/plans/backlog.md` et `docs/plans/current.md`. **Distribution** : aucun nouvel artefact (même image), aucune unité ni commande sur le serveur.

**Reality rows** :

REALITY: premise-table pass 32 premises with receipts, unverified=0 config/settings.py:146
REALITY: already-done pass no documents app, core/search.py or F8 code on origin/main (fetched 2026-12-19 at aef2b21) nor on any remote branch; the dashboard still shows the "Documents récents" soon frame apps/interventions/templates/interventions/home.html:82
REALITY: surface-check pass /documents/ and /recherche/ are free; check_file, save_upload, generated_name, attachments_visible_to, interventions_assigned_to, detail_boxes, history.blocks, record and access_policy exist with the planned signatures apps/core/uploads.py:130
REALITY: binding-decisions pass D-020 field visibility of attachments; D-026 V1 file rules; D-028 server body limit; D-065 file work outside the request transaction; D-071 compatible migrations; D-078 automatic rollout; D-091 one section per lot; D-104 documents and videos; D-105 global search; D-140 list searches keep their rule; D-175 to-plan tab; D-280 to D-288 proposed; gstack-decision-search empty docs/project/decisions.md:119
REALITY: numbers pass 1 s search [measured: backlog] docs/plans/backlog.md:288; 200 MB per send [estimated] specs/016-documents-recherche/plan.md:68; 220 MB proxy limit [measured: config] deploy/caddy/Caddyfile:31; 20 MB per document [measured: code] apps/interventions/models.py:16; 50 MB per video [measured: decision] docs/project/decisions.md:119; 10 files per send [measured: code] apps/interventions/attachments.py:21; 4 MiB per open range [estimated] specs/016-documents-recherche/research.md:31; 3 workers [measured: config] Dockerfile:92; 4 threads [measured: config] Dockerfile:93; 60 s timeout [measured: config] Dockerfile:94; 85 % disk alert [measured: runbook] docs/operations/runbook.md:12; 25 per page [estimated] specs/016-documents-recherche/plan.md:77; 10 results per group [measured: decision] docs/project/decisions.md:120; 100 characters [measured: code] apps/core/templates/base.html:79; 2 letters [measured: code] apps/directory/search.py:11; 7 days tile [measured: spec] specs/016-documents-recherche/spec.md:191; 25000 interventions [estimated] specs/016-documents-recherche/spec.md:221; 75000 attachments [estimated] specs/016-documents-recherche/spec.md:221
REALITY: deferred-asks pass backlog F8 fully planned; the client questions (video length, price flag on attachments, technicians adding documents, a video filed on a worksite) stay in the spec specs/016-documents-recherche/spec.md:245
REALITY: pr-count pass no ship-policy file; one F8 PR, after main is merged into the branch (PR 45 first for the worksite code) specs/016-documents-recherche/plan.md:133

**B. Barrière de complexité** (décisions automatiques autorisées) :

- Aucune coupe de fonctionnalité proposée (voir « Changements minimaux »).
- **D2 — structure** (question `plan-eng-review-structure`, préférence `AUTO_DECIDE`) : A) Original arrangement — `core/textsearch.py` (correspondance du texte) à part de `core/search.py` (registre), et un rang numérique porté par chaque fournisseur, dans sept apps ; B) Smaller arrangement (recommended) — registre et correspondance dans `core/search.py` ; l'ordre de D-283 en une seule liste de clés dans le socle (`ORDER`), chaque fournisseur inscrit sous sa clé ; un test refuse une clé inconnue ou absente. Décision automatique → **B** (un fichier de moins ; l'ordre écrit à un seul endroit).

**Scope record** : feature answers: none (aucune coupe) ; structure: B + D2 (auto-decided) ; accepted scope: US1 à US6, FR-001 à FR-028 (FR-005, FR-011, FR-015, FR-018 à FR-021 précisés par R2 à R5) ; pending remedies: none (R1 à R6 décidés ci-dessous).

**C. Constats du Step 0** :

1. [INFORMATIONAL] (confidence: 7/10) `specs/016-documents-recherche/plan.md:173` (d9eb08c), `specs/016-documents-recherche/research.md:37` — `textsearch.py` ne sert que les fournisseurs du registre voisin (drapeau « module peu profond ») ; l'ordre fixe de D-283 serait recopié en rangs dans sept apps (drapeau « liste tenue à la main ») → R1 (D2, B).

Dispositions : 1 accepté (R1, D2, B). Scope Challenge : **scope accepted as-is**.

### 1. Architecture

**Deux formes** (une app nouvelle et un registre du socle) :

- Rangement des fichiers. (A, plan relu) une table `documents_document` à cinq rattachements (entreprise, immeuble, lieu, chantier, intervention), à côté des pièces jointes de la V1 et des fichiers de F5 ; (B, retenue) la même table sans le chantier : les fichiers d'un chantier restent ceux de F5, qui porte déjà nature, libellé, « contient des prix » et « visible par l'équipe » (`apps/worksites/models.py:397`, branche `f5-chantiers`) ; l'intervention garde son rattachement dans la table nouvelle, parce que ses pièces jointes n'ont ni case « prix », ni vidéo, ni « bureau seulement » par défaut (`apps/interventions/attachments.py:62`) et que le backlog interdit de migrer les interventions dans ce lot (`docs/plans/backlog.md:289`). Profondeur : B cache la règle des fichiers d'un chantier derrière un seul module (`worksites.access.field_documents`) ; A l'écrirait deux fois. (C, écartée par la recherche R1) une table commune qui remplace les trois : migration de données des deux autres apps.
- Recherche. (A, retenue) registre dans le socle, un fournisseur par app, chacun avec ses droits ; (B, écartée par la recherche R6) une vue dans `documents` qui importe toutes les apps (couches inversées : `intake` et `chat` sont au-dessus).

**Drapeaux** :
- (5) propriété partagée et (6) deux façons : un document de chantier dans deux tables, deux formulaires d'ajout, deux endroits où chercher un plan → R2.
- (2) fuite d'information : la liste des types de fichiers de la V1 fixe aussi les contraintes de la base des interventions et des chantiers ; y ajouter les vidéos changerait deux autres apps → R3.
- (1) module peu profond et (8) liste tenue à la main : `textsearch.py` et les rangs → R1.
- (6) deux façons : chaque groupe de la recherche et sa liste « Voir tout » avec deux règles de correspondance → R5.
- Placement contre la maquette : encadré en haut de la fiche contre la carte « Documents / Photos » de s1-08 → R4.
- (7) internes importables : `documents` n'est importée par aucune app (entrées de `FORBIDDEN`, `tests/test_boundaries.py:26`) ; (3) découpage dans le temps et (4) méthode de passage : aucun.

**Constats** :

1. [INFORMATIONAL] (confidence: 8/10) `specs/016-documents-recherche/plan.md:62` et `:73` (d9eb08c), `specs/016-documents-recherche/data-model.md:18` — un rattachement « chantier » dans la table nouvelle double les plans et documents de F5 (`apps/worksites/models.py:397`, `:413`, `:414`, branche `f5-chantiers`) : deux tables, deux formulaires, la règle « jamais de prix chez le technicien » écrite deux fois pour les chantiers, et un plan ajouté par la rubrique absent de l'onglet des plans du chantier ; la migration dépend en plus de F5 (PR 45) → R2.
2. [CRITICAL] (confidence: 9/10) `specs/016-documents-recherche/plan.md:68` et `:69` (d9eb08c), `specs/016-documents-recherche/data-model.md:11` contre `apps/core/uploads.py:49`, `apps/core/uploads.py:172` et `apps/interventions/models.py:447` — le nom généré (`generated_name`) lit l'extension dans `EXTENSIONS` : une vidéo y lève `KeyError` ; le chemin le plus court qui passe (ajouter `video/mp4` et `video/quicktime` à `EXTENSIONS`) change les contraintes de la base des pièces jointes (`apps/interventions/models.py:447`) et des documents de F5 (`apps/worksites/models.py:442`) : contrôle `makemigrations --check` rouge, ou migrations dans deux apps interdites de migration → R3.
3. [INFORMATIONAL] (confidence: 8/10) `specs/016-documents-recherche/plan.md:54` (d9eb08c) contre `apps/interventions/templates/interventions/field/detail.html:16` et `:56` — les encadrés de `detail_boxes` se rendent en haut de la fiche (au téléphone, avant la carte du travail) ; s1-08, qui prime, montre les documents dans la carte « Documents / Photos » : un encadré de plus en haut ajouterait une seconde zone de documents hors de la maquette → R4.
4. [INFORMATIONAL] (confidence: 8/10) `specs/016-documents-recherche/plan.md:91` à `:101` (d9eb08c), `specs/016-documents-recherche/spec.md:185` — D-283 impose « début des mots, sans accents » à tous les groupes, alors que « Voir tout » ouvre des listes qui gardent leur règle (D-140) : employés et bons reçus cherchent un morceau de mot, sensible aux accents (`apps/staff/views.py:103`, `apps/intake/views.py:121`) ; un groupe annoncerait des résultats que sa liste ne montre pas, et les droits de la liste des employés (actifs pour le Bureau, `apps/staff/views.py:99`) seraient recopiés dans le fournisseur → R5.
5. [INFORMATIONAL] (confidence: 7/10) `specs/016-documents-recherche/plan.md:25` (d9eb08c) contre `specs/016-documents-recherche/research.md:31` — « morceaux de 4 Mio au plus par réponse » (contexte technique, et TM-062) contredit R5 de la recherche, qui ne borne que la plage ouverte : une plage explicite `a-b` est servie telle quelle, lue par blocs, jamais en entier en mémoire → correction de fait, sans question.
6. [INFORMATIONAL] (confidence: 6/10) `deploy/caddy/Caddyfile:27` — Caddy compresse les réponses ; une plage compressée n'aurait plus des octets justes. Les types servis (PDF, images, vidéos) ne sont pas dans sa liste par défaut, mais rien ne le garantit dans le code → les réponses de fichiers portent `Cache-Control: no-store, no-transform` (Caddy et tout intermédiaire s'abstiennent), sans question.
7. [INFORMATIONAL] (confidence: 7/10) `specs/016-documents-recherche/plan.md:77` (d9eb08c) — quatre requêtes réunies doivent avoir les mêmes colonnes, dans le même ordre et du même type, sinon PostgreSQL refuse la réunion ou, pire, intervertit deux colonnes du même type ; le comptage d'une réunion et sa pagination ont des cas limites → une seule fonction construit les quatre branches depuis une seule liste de colonnes (toutes en annotations nommées) ; nombre total = somme des quatre comptages (mêmes filtres) ; tri par date, sorte, identifiant ; test d'une rangée par sorte (champs justes) et de la pagination, sans question.

Échec réaliste par chemin nouveau : vidéo renommée ou tronquée → refus avant écriture (R3, `video.check`) ; échec après l'écriture des fichiers → fichiers effacés (qualité n° 1) ; deux retraits simultanés → un seul (verrou de la ligne) ; lien perdu par un technicien → 404 à la requête suivante (droits relus à chaque requête) ; plage mal formée ou hors du fichier → 200 entier ou 416, jamais 500 ; recherche avec `%`, `_`, `\`, `(` → texte échappé (`re.escape`, comme `apps/directory/search.py:25`).

Dispositions : 1 accepté (R2, D3, B) ; 2 accepté (R3, D4, A) ; 3 accepté (R4, D5, A) ; 4 accepté (R5, D6, A) ; 5 correction de fait ; 6 amendement ; 7 amendement.

### 2. Qualité du code

1. [INFORMATIONAL] (confidence: 7/10) `specs/016-documents-recherche/plan.md:69` (d9eb08c), `config/settings.py:146` — la vue d'ajout copie jusqu'à 200 Mo dans le volume des fichiers à l'intérieur de la transaction de la requête : une connexion tenue ouverte pendant la copie, et des fichiers orphelins si la requête est annulée après `add` → amendement sans question, sur le modèle de D-065 (`apps/interventions/views_field.py:399`) : vue d'ajout hors de la transaction de la requête (`non_atomic_requests`), `transaction.atomic()` explicite autour des lignes et du journal dans `services.add`, fichiers écrits effacés en cas d'échec ; test « échec après l'écriture : aucun fichier ne reste ».
2. [INFORMATIONAL] (confidence: 7/10) `specs/016-documents-recherche/plan.md:73` (d9eb08c) — après R2, le formulaire de la rubrique propose « Entreprise » ou « Intervention (n°) » ; immeuble et lieu se choisissent depuis leur fiche du répertoire ou depuis la fiche d'une intervention (son lieu, son immeuble) ; l'immeuble d'un chantier depuis la fiche du chantier → dans le périmètre accepté de R2.
3. [INFORMATIONAL] (confidence: 6/10) `specs/016-documents-recherche/plan.md:130` (d9eb08c) — `seed_volume` remplit les tables d'autres apps, qui gagneront des champs obligatoires (F6, F14 en parallèle) : sans test, la commande casse en silence avant la prochaine mesure → exigence de test : la commande à très petite échelle en CI, et refusée sur un environnement protégé.
4. [INFORMATIONAL] (confidence: 6/10) `apps/intake/services.py:331` — un processus tué entre l'écriture d'un fichier et la validation laisse un fichier sans ligne, comme pour les pièces jointes de la V1 ; seuls les bons reçus ont un balayage → gardé (comportement de la V1), sans question.

Réutilisation : aucune extraction de code commun ; `documents` appelle `check_file`, `save_upload`, `record`, `attachments_visible_to` et `field_documents` tels quels ; la normalisation SQL du texte (R7 de la recherche) est comparée à la normalisation Python du répertoire par un test (mêmes sorties sur un jeu de textes) ; `ranges.py` reste dans `documents` tant qu'aucune autre app ne sert de vidéo.

Dispositions : 1 amendement (D-065) ; 2 périmètre de R2 ; 3 exigence de test ; 4 gardé (V1).

### 3. Tests

Cadre : pytest + pytest-django (PostgreSQL éphémère), Playwright pour les E2E (`tests/e2e/`), contrôle des migrations (`tests/test_migration_safety.py`), frontières (`tests/test_boundaries.py`), inventaire des routes (`tests/test_access_inventory.py`).

```
CODE PATHS                                                         USER FLOWS
[+] documents.models                                               [+] Ajouter un document (bureau)
  └── [GAP] contraintes : un rattachement, prix et équipe,           ├── [GAP] [→E2E] deux PDF sur un immeuble depuis sa fiche
            type et taille selon le type, plan jamais vidéo,         ├── [GAP] [→E2E] vidéo MP4 sur une intervention (n°)
            libellé, retrait complet                                 ├── [GAP] prix et équipe → refus, formulaire gardé
[+] documents.files (types, extensions, nom généré)                  ├── [GAP] 60 Mo, HEIC, faux .mp4, 11 fichiers, 201 Mo → rien rangé
  └── [GAP] une seule table des types (contrainte, formulaire,       └── [GAP] technicien → 403 (GET et POST)
            contrôle) ; EXTENSIONS de la V1 inchangée              [+] Retrouver (rubrique)
[+] documents.video                                                  ├── [GAP] vues « Documents » et « Tous les fichiers »
  ├── [GAP] MP4 et MOV valides (marque, moov), extension cohérente   ├── [GAP] filtres dans l'adresse, pages sans perte des filtres
  └── [GAP] faux, tronqué, polyglotte, boîte démesurée → refus       └── [GAP] rangée → fiche ; pièce jointe → intervention ; chantier → onglet
[+] documents.ranges                                               [+] Chercher (en-tête)
  ├── [GAP] 0-1 → 206 de 2 octets ; a-b ; a- (4 Mio) ; -n            ├── [GAP] groupes dans l'ordre, nombres, dix au plus
  ├── [GAP] hors du fichier → 416 (bytes */taille)                   ├── [GAP] « Voir tout » montre les mêmes résultats que le groupe
  ├── [GAP] mal formée, plusieurs plages, If-Range → 200 entier      ├── [GAP] « Secheron » trouve « Sécheron », mots dans le désordre
  └── [GAP] HEAD : en-têtes sans corps ; no-store, no-transform      ├── [GAP] une lettre → message, aucune requête ; 101 caractères coupés
[+] documents.access (quatre sortes)                                 ├── [GAP] %, _, \, (, *, guillemets, balises : du texte
  ├── [GAP] bureau : tout ; technicien : entreprise, intervention,   ├── [GAP] technicien → 403, aucun champ
  │         immeuble, lieu (D-280)                                   └── [GAP] [→E2E] champ au bureau, loupe au téléphone
  ├── [GAP] prix ou bureau seulement → 404 partout (fiche, fichier,[+] Technicien
  │         liste, nombres, recherche, tableau de bord)              ├── [GAP] [→E2E] documents du lieu dans « Documents / Photos »
  └── [GAP] lien perdu (réaffectée, terminée, équipe) → 404          ├── [GAP] [→E2E] vidéo (VP9) lue, avance ; « Télécharger la vidéo »
[+] documents.catalog                                                └── [GAP] page « Documents » : les siens, sans ajout
  ├── [GAP] une rangée par sorte, champs justes                    [+] Tableau de bord et menu
  ├── [GAP] tri date, sorte, id ; total = somme des branches         ├── [GAP] [→E2E] tuile « Documents récents » et bloc (trois, heure)
  └── [GAP] lectures fixes par page                                  ├── [GAP] pastille « n à planifier » sur « Planning », absente à 0
[+] documents.services                                               └── [GAP] [→E2E] 1280×720 sur un écran ; 320 px sans défilement ; axe
  ├── [GAP] add : contrôles avant écriture ; échec → fichiers effacés
  ├── [GAP] update : journal avant et après ; prix et équipe refusés
  └── [GAP] remove : deux retraits simultanés → un seul (vraies transactions)
[+] core.search (registre, ORDER, correspondance)
  ├── [GAP] clé inconnue ou absente → test en échec
  ├── [GAP] normalisation SQL = normalisation Python (jeu de textes)
  └── [GAP] une lecture par groupe
[+] fournisseurs (interventions, répertoire, employés, bons reçus, groupes, documents, chantiers)
  ├── [GAP] droits de chaque liste (employés : actifs pour le Bureau ; groupes : membre, Direction tous)
  └── [GAP] même prédicat que la liste « Voir tout » (R5)
[+] interventions (extension des fichiers de la fiche, library)
  └── [GAP] fichiers du lieu et de l'immeuble dans la carte (téléphone) et sous « Pièces jointes » (bureau)
[+] worksites (après F5 : documents de l'immeuble sur la fiche du chantier)
  └── [GAP] technicien de l'équipe : ceux montrés à l'équipe, sans prix
[+] suivi, employés, bons reçus, en-tête, tableau de bord de F5
  └── [REGRESSION] résultats et écrans d'aujourd'hui gardés hors du contrat (R6)
[+] migrations
  └── [GAP] documents.0001 sûre ; aucune migration ailleurs (makemigrations --check)
[+] journal
  └── [GAP] documents.* sans contenu de fichier
```

Manques : 47 `[GAP]` et 1 `[REGRESSION]` (48). E2E (`[→E2E]`) : ajout depuis une fiche, vidéo au téléphone, documents du lieu sur la fiche du technicien, recherche de l'en-tête, tableau de bord et 320 px ; le reste en intégration sur PostgreSQL, concurrence en vraies transactions.

1. [CRITICAL] (risque de régression) (confidence: 8/10) `apps/interventions/tracking.py:95`, `apps/staff/views.py:103`, `apps/intake/views.py:121`, `apps/core/templates/base.html:79` — le lot change la recherche du suivi, celles des employés et des bons reçus (prédicats partagés, sans accents), l'en-tête de chaque page et le tableau de bord de F5 ; règle de non-régression : contrat écrit et assertions existantes gardées → R6.

Exigences de test ajoutées par la revue : types de fichiers locaux, `EXTENSIONS` inchangée et `makemigrations --check` propre (R3) ; documents du lieu dans la carte et sous « Pièces jointes » (R4) ; « Voir tout » = mêmes résultats que le groupe, pour chaque fournisseur (R5) ; `ORDER` complet (R1) ; une rangée par sorte et pagination (architecture n° 7) ; échec après écriture (qualité n° 1) ; `seed_volume` à petite échelle (qualité n° 3) ; `no-transform` sur les fichiers (architecture n° 6).

Tests à réécrire : `tests/core/test_shell.py:199` (`test_office_search_goes_to_tracking` : le formulaire de l'en-tête mène à `search`, sans champ caché `etat` ; étiquette `recherche-globale` gardée) et `tests/e2e/test_shell.py:59` à 62 (étiquette, adresse et titre de la page de recherche) ; après la fusion de F5, les assertions de la tuile « À planifier » du tableau de bord (`tests/interventions/test_dashboard.py`). Plan de tests : écrit hors du dépôt (espace de travail GStack local), repris ici et dans `tasks.md`.

Dispositions : 1 accepté (R6, D7, A).

### 4. Performance

1. [INFORMATIONAL] (confidence: 7/10) `specs/016-documents-recherche/plan.md:89` (d9eb08c) — page de recherche : une lecture par groupe (neuf groupes), chacune avec `COUNT(*) OVER ()` sur des tables de dizaines de milliers de lignes et des expressions normalisées sans index (parcours complets) ; quelques dizaines de millisecondes par groupe [estimated] ; SC-001 mesuré en local (R9 de la recherche) ; la CI borne le nombre de lectures, jamais un temps → exigence de test, sans question.
2. [INFORMATIONAL] (confidence: 6/10) `Dockerfile:93` — une plage ouverte occupe un fil de gunicorn le temps de 4 Mio (quelques secondes sur un réseau mobile faible) ; la V1 envoie déjà des pièces jointes de 20 Mo d'une traite ; une dizaine de comptes → gardé ; le runbook note la suite possible (Caddy sert les fichiers, R5 de la recherche).
3. [INFORMATIONAL] (confidence: 7/10) `specs/016-documents-recherche/plan.md:105` (d9eb08c) — tableau de bord : deux lectures de plus (nombre et trois rangées) sur les documents rangés des sept derniers jours → exigence de test du nombre de lectures, sans question.
4. [INFORMATIONAL] (confidence: 6/10) `specs/016-documents-recherche/plan.md:77` (d9eb08c) — liste réunie : une lecture de la page, quatre comptages, une lecture par sorte présente pour les objets liés → nombre fixe par page, test, sans question.

Dispositions : 1, 3, 4 exigences de test ; 2 gardé (V1).

#### Mesures (T042, 19.12.2026, en local)

**SC-001.** Base locale jetable remplie par `seed_volume` (dix ans fictifs, research.md R9 : 25 000 interventions, 75 000 pièces jointes, 3 000 immeubles, 9 000 lieux, 12 000 personnes, 600 demandeurs, 500 chantiers, 2 000 documents et 10 000 photos de chantier, 5 000 documents ; 14 s), puis `measure_search` (50 recherches types après une requête de chauffe ; liste réunie, cinq lectures par cas) ; machine de développement, conteneurs locaux.

| Mesure | Avant le tri rapide | Après (commit a4986d0) |
|---|---|---|
| Recherche globale, 95e centile | 4 222 ms | 590 ms |
| Recherche globale, médiane | environ 3 100 ms | 413 ms (au plus 662 ms) |
| Objet cherché dans son groupe | 50 sur 50 | 50 sur 50 |
| Liste « Documents », sans texte (pages 1 et 10) | 75 ms | 68 et 60 ms |
| Liste « Documents », avec texte | 670 ms | 140 et 149 ms |
| Liste « Tous les fichiers », sans texte | 100 à 130 ms | 131 et 138 ms |
| Liste « Tous les fichiers », avec texte | 1 900 ms | 366 et 355 ms |

Cause du premier relevé (EXPLAIN ANALYZE) : TRANSLATE, qui retire les accents avec une table d'environ 320 lettres relue pour chaque caractère de chaque ligne (2,4 s sur les 25 000 interventions ; les jointures, 64 ms). Correction dans `apps/core/search.py` (`matching`) : un tri rapide d'abord, sur le texte avec les seuls remplacements de plusieurs lettres (« œ », « ß »…), chaque lettre tapée cherchée avec toutes celles que le pliage ramène à elle ; la règle exacte (début de mot, sans accents) ne s'applique qu'aux lignes qui restent. Mêmes résultats : `tests/core/test_search.py::test_the_quick_sort_keeps_everything_the_exact_rule_finds` compare les deux règles sur toutes les lettres de la table, les accents posés à part et les ligatures. SC-001 tenu.

**SC-003.** Instance fictive du kit : vidéo MP4 de 50 Mo produite en local, jamais dans Git (la vidéo d'essai d'une seconde des tests, en VP9, complétée par 50 Mo de remplissage) ; téléphone émulé (390 px) ; réseau ralenti aux valeurs des préréglages « Slow 4G » (1,44 Mbit/s, 563 ms de latence) et « Fast 4G » (8,1 Mbit/s, 165 ms) des outils de Chromium ; cache coupé ; trois mesures par cas, écart de 0,01 s au plus.

| Cas | Slow 4G | Fast 4G |
|---|---|---|
| Lecture touchée dès que la page s'affiche : début de l'ouverture → première image | 2,09 s | 0,57 s |
| Même cas, description séparée des images par 50 Mo (le lecteur saute par une plage) | 2,82 s | 0,77 s |
| Lecture touchée une fois la page chargée → première image | 0,01 s | 0,01 s |
| Octets de la vidéo lus avant la première image | 33 à 64 Ko | 38 à 65 Ko |

Moins de 5 s dans chaque cas, sans téléchargement complet : SC-003 tenu. Limites : le Chromium des tests ne lit ni H.264 ni HEVC (d'où la vidéo d'essai en VP9) ; le décodage d'un vrai téléphone n'est pas mesuré ; un MP4 dont la description est en fin de fichier demande lui aussi un saut par une plage (non mesuré).

### Outside voice

Codex absent (`CODEX_MODE: not_installed`) : relecteur natif lancé en arrière-plan (sous-agent Plan, même invite de revue, décisions de la revue jointes) avec une minuterie de cinq minutes. La minuterie a fini la première ; le relecteur a été arrêté (arrêt confirmé), sans rapport complet. Outside voice unavailable: no complete report within five minutes. Fix : installer Codex et lancer `codex login`. Aucun constat extérieur, aucune couverture extérieure revendiquée (journal : `codex-plan-review`, `outside_status: unavailable`).

### Amendements de la revue

Portés dans le corps du plan ci-dessus (19.12.2026), selon les décisions du registre ci-dessous et les amendements sans question :

- Summary : quatre rattachements, fichiers des chantiers chez F5 et vidéo de chantier rangée avec son immeuble (R2, D-289) ; types propres à `documents` (R3) ; prédicat de chaque liste « Voir tout » (R5).
- Technical Context : point d'extension des fichiers de la fiche (R4) ; migration sans dépendance aux chantiers et `EXTENSIONS` inchangée (R2, R3) ; contrat de non-régression (R6) ; plages : seule la plage ouverte est bornée à 4 Mio (architecture n° 5) ; 9 groupes fournis par 7 apps (R1).
- Constitution Check : D-280 à D-289 ; question au client sur la vidéo d'un chantier (R2).
- Couches et registres : `ORDER` et correspondance dans `core/search.py` (R1) ; `register_file_tiles` et `file_tiles` au lieu d'un encadré en haut (R4) ; documents de l'immeuble sur la fiche d'un chantier (R2).
- Modèle : trois clés au plus, aucune vers les chantiers ; types et tailles de `CONTENT_TYPES` (R2, R3).
- Ajouter : nom généré par `documents` ; vue d'ajout hors de la transaction de la requête, transaction propre à `services.add` (qualité n° 1, D-065).
- Rattachement : « Entreprise » ou « Intervention (n°) » depuis la rubrique ; un chantier ne propose que son immeuble (R2, qualité n° 2).
- Liste réunie : une seule liste de colonnes, tri date, sorte, identifiant, total = somme des quatre comptages (architecture n° 7).
- Droits : règle du technicien sans clause « chantier » propre aux documents de la rubrique (R2).
- Fichiers et vidéos : règles des plages (architecture n° 5) ; `Cache-Control: no-store, no-transform` (architecture n° 6).
- Recherche globale : tableau des prédicats partagés ; employés et bons reçus sans accents ; listes d'interventions élargies (R5, R6).
- Écrans : fiche d'une intervention et fiche d'un chantier (R4, R2).
- Tranches : neuf tranches ; les chantiers seulement après la fusion de la PR 45 (R2) ; `seed_volume` testé en CI (qualité n° 3).
- Project Structure : `files.py` ajouté, `core/textsearch.py` retiré (R1, R3) ; vues des employés et des bons reçus (R5).
- Rollout et Complexity Tracking : migration sans dépendance aux chantiers ; plage ouverte bornée.

## Decision ledger

Toutes les réponses ci-dessous sont des décisions automatiques autorisées par la consigne du lot (session parente, 19.12.2026 : « Spec Kit complet, avec clarify auquel tu réponds toi-même (choix recommandés inscrits en décisions). Ensuite plan-eng-review, implémentation par tranches, converge ») ; elles restent « à valider au premier usage ».

### R1: Registre et correspondance dans un seul module
Finding: Step 0 n°1, INFORMATIONAL, confidence 7/10, `specs/016-documents-recherche/plan.md:173` (d9eb08c), `specs/016-documents-recherche/research.md:37`, relecteur natif
Plan baseline: proposition d'origine — `core/search.py` (registre) et `core/textsearch.py` (correspondance) ; chaque fournisseur porte un rang numérique (ordre de D-283)
Runtime evidence: aucun code encore ; le répertoire tient déjà sa correspondance à côté de ses requêtes (`apps/directory/search.py:21`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R1 structure de la recherche du socle | deux modules, rangs dans sept apps (pending) | deux modules, rangs dans sept apps | `core/search.py` seul ; `ORDER` des clés dans le socle, test des clés |
Question D2:
D2 — Structure de la recherche du socle. Project: Fildeau, lot F8. ELI10 : la recherche globale a deux pièces, la liste des fournisseurs et la façon de comparer le texte ; et l'ordre des groupes est fixé une fois pour toutes (D-283). Écrire cet ordre en rangs dans sept apps, c'est sept endroits à garder d'accord ; un fichier à part pour la comparaison n'a qu'un seul client. Stakes : un groupe qui change de place, ou deux groupes au même rang, sans que rien ne le signale. Recommendation: B because l'ordre s'écrit à un seul endroit et un test refuse toute clé inconnue ou absente. Note: options differ in kind, not coverage — mêmes groupes, mêmes résultats.
Header: Structure
Options:
A) Original arrangement
`core/search.py` et `core/textsearch.py` ; un rang par fournisseur ; deux modules, sept rangs à tenir d'accord.
B) Smaller arrangement (recommended)
`core/search.py` seul (registre, `ORDER`, correspondance) ; chaque fournisseur s'inscrit sous sa clé ; test des clés ; un fichier de moins ; effort CC ~5 min.
State: approved
Actual answer: B) Smaller arrangement — décision automatique autorisée (19.12.2026)
Accepted scope: `core/textsearch.py` retiré du plan ; `apps/core/search.py` porte `register(key, provider)`, `ORDER` (interventions, chantiers, documents, immeubles, demandeurs, personnes, employés, bons reçus, groupes), la correspondance du texte (R7 de la recherche) et la vue ; `tests/core/test_search.py` : chaque clé de `ORDER` a son fournisseur et chaque fournisseur a sa clé (celle des chantiers entre avec leur fournisseur, après la fusion de F5) ; research.md R6, D-287
History: none

### R2: Les fichiers d'un chantier restent ceux de F5
Finding: Architecture n°1, INFORMATIONAL, confidence 8/10, `specs/016-documents-recherche/plan.md:62` et `:73` (d9eb08c), `specs/016-documents-recherche/data-model.md:18`, relecteur natif
Plan baseline: proposition d'origine (FR-005, FR-011, FR-015, D-280, D-285) — cinq rattachements dans la table nouvelle, chantier compris
Runtime evidence: le document de chantier de F5 porte déjà nature, libellé, « contient des prix » et « visible par l'équipe », jamais ensemble (`apps/worksites/models.py:397`, `apps/worksites/models.py:413`, `apps/worksites/models.py:414`, branche `f5-chantiers`) ; règle du terrain `field_documents` (`apps/worksites/access.py:59`) ; aucune vidéo (`apps/worksites/models.py:442`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R2 rattachement « chantier » de la table nouvelle | oui (pending) | oui : tout format sur un chantier, à côté des fichiers de F5 | non : fichiers du chantier chez F5 ; vidéo d'un chantier rangée avec son immeuble ; documents de l'immeuble montrés sur la fiche du chantier |
| Rattachement « intervention » | oui (proposition d'origine) | inchangé | inchangé |
| R1 structure | `core/search.py` seul (approuvé, D2) | inchangé | inchangé |
Question D3:
D3 — Où ranger les fichiers d'un chantier ? Project: Fildeau, lot F8. ELI10 : les chantiers (F5) ont déjà leurs plans et leurs documents, avec les cases « contient des prix » et « visible par l'équipe ». Si la rubrique permet aussi d'en ranger sur un chantier, un même plan peut aller à deux endroits, et la règle « jamais de prix chez le technicien » existe en deux exemplaires à garder d'accord. Stakes : un plan rangé par la rubrique que l'équipe ne trouve pas dans l'onglet des plans du chantier ; une règle des prix corrigée d'un côté seulement (harm : authz). Recommendation: B because une seule porte par sorte de fichier, une seule règle des prix pour les chantiers, et une migration qui ne dépend plus de F5. Completeness: A 10/10, B 9/10 (une vidéo de chantier se range avec son immeuble, pas sur le chantier lui-même).
Header: Fichiers chantier
Options:
A) Rattachement gardé
Tout format sur un chantier, vidéo comprise ; deux tables et deux règles des prix à tenir d'accord ; migration liée à la fusion de F5 ; effort CC ~20 min de plus que B.
B) Fichiers chez F5 (recommended)
Plans, documents et photos du chantier restent dans F5 ; une vidéo de chantier se range avec son immeuble, que la fiche du chantier montre ; une seule règle des prix (harm évité : authz) ; migration indépendante de F5 ; question au client sur la vidéo d'un chantier.
State: approved
Actual answer: B) Fichiers chez F5 — décision automatique autorisée (19.12.2026)
Accepted scope: table nouvelle à quatre rattachements (entreprise = aucun, immeuble, lieu, intervention), sans clé vers les chantiers ; formulaire de la rubrique : « Entreprise » ou « Intervention (n°) » ; depuis une fiche : l'objet et ses parents (intervention : elle-même, son lieu, son immeuble ; lieu : lui-même, son immeuble ; immeuble ; chantier : son immeuble) ; fiche du chantier : documents de son immeuble (`apps/worksites/boxes.py`, après la fusion de F5) ; droits D-280 sans la clause « chantier » propre aux documents de la rubrique (un immeuble reste visible par l'équipe d'un chantier qui s'y trouve) ; décision D-289 ; FR-005, FR-011, FR-015, US1, US4, data-model, routes, research R1 et R3, D-280, D-285 et la question au client mis à jour ; tests : aucun document de la rubrique sur un chantier (contrainte), documents de l'immeuble sur la fiche du chantier pour l'équipe, sans prix
History: none

### R3: Types de fichiers propres aux documents
Finding: Architecture n°2, CRITICAL, confidence 9/10, `specs/016-documents-recherche/plan.md:68` et `:69` (d9eb08c), `specs/016-documents-recherche/data-model.md:11`, relecteur natif
Plan baseline: proposition d'origine — `check_file` pour les PDF et les images, `video.check` pour les vidéos, nom généré par `save_upload` ; lieu de la liste des types non dit
Runtime evidence: `CheckedFile.extension` lit `EXTENSIONS[content_type][0]` (`apps/core/uploads.py:49`) et `generated_name` s'en sert (`apps/core/uploads.py:172`) ; contraintes de la base tirées de `EXTENSIONS` (`apps/interventions/models.py:447` ; `apps/worksites/models.py:442`, branche `f5-chantiers`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R3 lieu des types vidéo | non dit (pending) | une table des types propre à `documents` (contrainte, formulaire, contrôle, extension du nom) ; `EXTENSIONS` inchangée | vidéos ajoutées à `EXTENSIONS` ; migrations des contraintes dans `interventions` et `worksites` |
| R2 rattachements | quatre, sans chantier (approuvé, D3) | inchangé | inchangé |
| R1 structure | `core/search.py` seul (approuvé, D2) | inchangé | inchangé |
Question D4:
D4 — Où vivent les types de fichiers vidéo ? Project: Fildeau, lot F8. ELI10 : la liste des types de fichiers de la V1 fixe aussi, dans la base de données, ce que les pièces jointes et les documents des chantiers acceptent. Y ajouter les vidéos changerait ces deux autres tables, que d'autres lots modifient en ce moment, alors que le plan promet de ne migrer que `documents` ; sans la changer, le nom généré d'une vidéo échoue. Stakes : un contrôle de la CI rouge, ou des migrations dans deux apps interdites de migration. Recommendation: A because la règle des vidéos reste dans l'app qui les accepte et les deux autres tables ne bougent pas. Note: options differ in kind, not coverage — les deux acceptent les mêmes vidéos dans la rubrique.
Header: Types vidéo
Options:
A) Table propre (recommended)
`apps/documents/files.py` : une seule table des types (PDF, images, MP4, MOV) pour la contrainte, le formulaire, le contrôle et l'extension du nom généré ; `EXTENSIONS` de la V1 intacte ; test `makemigrations --check` ; effort CC ~10 min.
B) Liste commune
Vidéos ajoutées à `EXTENSIONS` ; migrations des contraintes dans `interventions` et `worksites`, contraires au backlog et au plan ; conflits possibles avec F7 et F14.
State: approved
Actual answer: A) Table propre — décision automatique autorisée (19.12.2026)
Accepted scope: `apps/documents/files.py` : `CONTENT_TYPES` (type → extensions acceptées, taille maximale, nature), utilisé par la contrainte `content_type_valid` et `size_valid` du modèle, par le formulaire (`accept`) et par le contrôle ; PDF et images contrôlés par `check_file`, vidéos par `video.check` ; nom généré par `documents` (dossier `documents/<année>/`, nom aléatoire, extension tirée de `CONTENT_TYPES`) puis `save_upload` ; `apps/core/uploads.py` inchangé ; tests : vidéo rangée avec la bonne extension, `EXTENSIONS` identique, `makemigrations --check` sans changement hors de `documents` ; plan (« Ajouter, modifier, retirer »), data-model, research R4, D-286
History: none

### R4: Les documents rangés dans la carte des fichiers de la fiche
Finding: Architecture n°3, INFORMATIONAL, confidence 8/10, `specs/016-documents-recherche/plan.md:54` (d9eb08c) contre `apps/interventions/templates/interventions/field/detail.html:16` et `:56`, relecteur natif
Plan baseline: proposition d'origine — encadré « Documents » de la fiche d'une intervention par `register_detail_box`, au bureau et au terrain
Runtime evidence: les encadrés se rendent en haut (`apps/interventions/templates/interventions/detail.html:18`, `apps/interventions/templates/interventions/field/detail.html:16`) ; carte « Documents / Photos » de s1-08 (`apps/interventions/templates/interventions/field/detail.html:56`) ; section « Pièces jointes » du bureau (`apps/interventions/templates/interventions/detail.html:160`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R4 place des documents de la rubrique sur la fiche d'une intervention | encadré en haut (pending) | dans la carte « Documents / Photos » (téléphone) et sous « Pièces jointes » (bureau), par un point d'extension des fichiers | encadré en haut (`detail_boxes`) |
| R3 types vidéo | table propre (approuvé, D4) | inchangé | inchangé |
| R2 rattachements | quatre, sans chantier (approuvé, D3) | inchangé | inchangé |
| R1 structure | `core/search.py` seul (approuvé, D2) | inchangé | inchangé |
Question D5:
D5 — Où montrer les documents sur la fiche d'une intervention ? Project: Fildeau, lot F8. ELI10 : au téléphone, la maquette s1-08, qui prime, a une carte « Documents / Photos » avec les vignettes ; un encadré « Documents » de plus en haut de la fiche ferait deux endroits pour les fichiers, dont un hors de la maquette. Stakes : un écart avec s1-08 sans justification, et un technicien qui cherche un plan au mauvais endroit. Recommendation: A because la maquette prime et tous les fichiers de l'intervention sont dans la même carte. Note: options differ in kind, not coverage — mêmes documents montrés, mêmes droits.
Header: Place fiche
Options:
A) Dans la carte (recommended)
`register_file_tiles` et `file_tiles(request, intervention, *, for_field)` dans `apps/interventions/extensions.py` ; tuiles après les pièces jointes (téléphone) ; sous-liste « Documents rangés » avec « Ajouter un document » sous « Pièces jointes » (bureau) ; nombre de la carte = tous les fichiers ; effort CC ~15 min.
B) Encadré en haut
`register_detail_box` existant, aucun point d'extension nouveau ; seconde zone de fichiers en haut de la fiche, hors de la maquette.
State: approved
Actual answer: A) Dans la carte — décision automatique autorisée (19.12.2026)
Accepted scope: `apps/interventions/extensions.py` : `register_file_tiles(maker)` et `file_tiles(request, intervention, *, for_field)` (tuiles : titre, nature, adresse du fichier ou de la fiche), sans rien nommer de `documents` ; vues des fiches (`views_field.py`, vue du bureau) ; téléphone : tuiles après les pièces jointes dans la carte « Documents / Photos », nombre de la carte = pièces jointes + documents rangés ; bureau : sous-liste « Documents rangés » (intervention, lieu, immeuble) et « Ajouter un document » sous « Pièces jointes » ; `detail_boxes` inchangé ; FR-015, plan (« Couches et registres », « Écrans »), research R1, D-287 ; tests : tuiles visibles selon D-280, nombre de la carte, aucun encadré en haut, E2E au téléphone
History: none

### R5: Chaque groupe de la recherche suit le prédicat de sa liste
Finding: Architecture n°4, INFORMATIONAL, confidence 8/10, `specs/016-documents-recherche/plan.md:91` à `:101` (d9eb08c), `specs/016-documents-recherche/spec.md:185`, relecteur natif
Plan baseline: D-283 et FR-019 (proposés, clarification du 19.12.2026) — tous les groupes : début des mots, sans accents ; les listes « Voir tout » gardent leur règle (D-140)
Runtime evidence: employés : morceau de mot, sensible aux accents, actifs seulement pour le Bureau (`apps/staff/views.py:99`, `apps/staff/views.py:103`) ; bons reçus : morceau du texte entier (`apps/intake/views.py:121`) ; suivi : ni objet ni description (`apps/interventions/tracking.py:95`) ; répertoire : début des mots normalisés (`apps/directory/search.py:21`)
Comparison grid:
| Choix | Actuel | A | B | C |
|---|---|---|---|---|
| R5 règle de correspondance d'un groupe | début des mots partout (pending) | prédicat de la liste « Voir tout », une fonction pour les deux ; employés et bons reçus sans accents, morceau de mot gardé | prédicat de la liste tel quel (employés et bons reçus sensibles aux accents) | début des mots partout ; « Voir tout » peut montrer d'autres résultats |
| R4 place sur la fiche | dans la carte (approuvé, D5) | inchangé | inchangé | inchangé |
| R3 types vidéo | table propre (approuvé, D4) | inchangé | inchangé | inchangé |
| R2 rattachements | quatre, sans chantier (approuvé, D3) | inchangé | inchangé | inchangé |
| R1 structure | `core/search.py` seul (approuvé, D2) | inchangé | inchangé | inchangé |
Question D6:
D6 — Quelle règle de recherche pour chaque groupe de résultats ? Project: Fildeau, lot F8. ELI10 : chaque groupe a un lien « Voir tout » vers sa liste. Si le groupe et la liste ne cherchent pas de la même façon, le groupe annonce 12 employés et la liste en montre 9. Aujourd'hui, les listes des employés et des bons reçus cherchent un morceau de mot et tiennent compte des accents (« helene » ne trouve pas « Hélène »). Stakes : des nombres qui ne correspondent pas, et un compte désactivé montré au Bureau si la règle de la liste est recopiée de travers. Recommendation: A because une seule fonction par liste sert la liste et la recherche, et les accents ne gênent plus nulle part. Completeness: A 10/10, B 8/10, C 6/10.
Header: Correspondance
Options:
A) Prédicat partagé (recommended)
Chaque fournisseur appelle la fonction de sa liste (suivi, répertoire, employés, bons reçus, documents, chantiers) ; employés et bons reçus deviennent insensibles aux accents, en gardant le morceau de mot ; D-283 et FR-019 précisés ; effort CC ~20 min.
B) Prédicat tel quel
Même partage, mais employés et bons reçus restent sensibles aux accents ; recherche globale inégale selon les groupes ; effort CC ~15 min.
C) Règle unique
Début des mots partout dans la recherche (plan d'origine) ; « Voir tout » peut montrer d'autres résultats que le groupe ; règles des listes recopiées dans les fournisseurs.
State: approved
Actual answer: A) Prédicat partagé — décision automatique autorisée (19.12.2026)
Accepted scope: `apps/interventions/tracking.py` : `_search` gagne l'objet et la description ; fournisseur des interventions par ce prédicat ; répertoire : fournisseurs par `search.buildings`, `search.requesters`, `search.persons` ; `apps/staff/search.py` et `apps/intake/search.py` (nouveaux) : prédicats tirés des vues, insensibles aux accents (normalisation SQL du socle), morceau de mot gardé, servis à la liste et au fournisseur ; employés : Bureau = comptes actifs, Direction = tous et l'identifiant ; documents : un prédicat pour la vue « Tous les fichiers » et le fournisseur ; chantiers : prédicat de la liste de F5 ; groupes : prédicat du nom ; D-283, FR-018, FR-019, FR-020 et research R7 mis à jour ; tests : nombre du groupe = nombre de « Voir tout » pour chaque groupe, « helene » trouve « Hélène » chez les employés et les bons reçus, comptes désactivés absents pour le Bureau
History: none

### R6: Contrat de non-régression des recherches et du tableau de bord
Finding: Tests n°1, CRITICAL (risque de régression), confidence 8/10, `tests/core/test_shell.py:199`, `tests/e2e/test_shell.py:59`, `apps/interventions/tracking.py:95`, `apps/staff/views.py:103`, `apps/intake/views.py:121`, relecteur natif
Plan baseline: proposition d'origine — « La recherche du suivi gagne l'objet et la description » ; champ de l'en-tête remplacé ; tuile « À planifier » de F5 remplacée (D-282) ; aucun contrat écrit des tests existants
Runtime evidence: tests actuels du champ de l'en-tête (`tests/core/test_shell.py:199`, `tests/e2e/test_shell.py:59`) ; prédicats du suivi, des employés et des bons reçus (`apps/interventions/tracking.py:95`, `apps/staff/views.py:103`, `apps/intake/views.py:121`) ; tuiles « À planifier » du tableau de bord de F5 (`apps/interventions/templates/interventions/home.html:16`, branche `f5-chantiers`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R6 contrat des tests existants | non écrit (pending) | écrit : assertions du suivi, des employés, des bons reçus, de l'en-tête et du tableau de bord gardées (résultats = sur-ensemble) ; seuls `tests/core/test_shell.py:199`, `tests/e2e/test_shell.py:59` et les assertions de la tuile « À planifier » de F5 réécrits ; pages D-140 sans champ | non écrit : tests ajustés au fil de l'implémentation |
| R5 correspondance | prédicat partagé (approuvé, D6) | inchangé | inchangé |
| R4 place sur la fiche | dans la carte (approuvé, D5) | inchangé | inchangé |
| R3 types vidéo | table propre (approuvé, D4) | inchangé | inchangé |
| R2 rattachements | quatre, sans chantier (approuvé, D3) | inchangé | inchangé |
| R1 structure | `core/search.py` seul (approuvé, D2) | inchangé | inchangé |
Question D7:
D7 — Faut-il écrire avant de coder quels tests existants restent intacts ? Project: Fildeau, lot F8. ELI10 : le lot change des recherches qui marchent déjà (suivi, employés, bons reçus), le champ de l'en-tête et une tuile du tableau de bord. Sans liste écrite, un test qui casse peut être « corrigé » en le pliant au nouveau code, et une régression passe sans bruit. Stakes : le bureau ne retrouve plus une intervention qu'il trouvait hier, sans qu'aucun test ne l'ait signalé. Recommendation: A because la règle de régression interdit de plier un test existant et la liste tient en trois lignes. Completeness: A 10/10, B 6/10.
Header: Non-régression
Options:
A) Contrat écrit (recommended)
Assertions existantes gardées (les résultats ne peuvent que s'ajouter) ; trois réécritures nommées ; pages D-140 sans champ ; tests de régression ajoutés pour chaque prédicat changé ; effort CC ~10 min.
B) Au fil de l'eau
Tests ajustés pendant l'implémentation ; aucune liste ; risque qu'une régression soit absorbée par un test réécrit.
State: approved
Actual answer: A) Contrat écrit — décision automatique autorisée (19.12.2026)
Accepted scope: assertions existantes des tests du suivi, des employés, des bons reçus, de l'en-tête et du tableau de bord gardées telles quelles (les résultats d'une recherche ne peuvent que s'ajouter) ; réécrits seulement : `tests/core/test_shell.py:199` (`test_office_search_goes_to_tracking` : cible `search`, plus de champ caché `etat`, étiquette `recherche-globale` gardée), `tests/e2e/test_shell.py:59` à 62 (étiquette, adresse `/recherche/?q=2026`, titre de la page de recherche), assertions de la tuile « À planifier » du tableau de bord de F5 dans `tests/interventions/test_dashboard.py` (tuile « Documents récents », pastille de « Planning ») ; pages qui cachent le champ (D-140) : test qu'elles le cachent toujours ; tests de régression nouveaux : recherche du suivi par numéro, adresse, demandeur inchangée ; liste des employés : Bureau sans comptes désactivés ; liste des bons reçus par expéditeur et objet ; quickstart et plan (« Tests ») mis à jour
History: correction de fait après lecture des tests (19.12.2026), sans changement du choix : le test réécrit commence à `tests/core/test_shell.py:199` (la revue citait la ligne 204, son étiquette) et l'E2E couvre les lignes 59 à 62 ; `tests/core/test_shell.py:208` (suivi, état « toutes ») et `tests/core/test_shell.py:101` (aucune pastille chez le technicien) restent tels quels

Approval readiness: PASS — R1 (D2, B, décision automatique du 19.12.2026), R2 (D3, B), R3 (D4, A), R4 (D5, A), R5 (D6, A), R6 (D7, A), toutes « décision automatique autorisée (19.12.2026) » par la consigne du lot ; amendements sans question (plages, `no-transform`, réunion, vue d'ajout non atomique, test de `seed_volume`) : corrections de faits et exigences de test, sans comportement nouveau à choisir ; aucun report, aucune décision en attente.

## Revue : sorties

### NOT in scope

- Rattachement « chantier » dans la table nouvelle : les fichiers d'un chantier restent ceux de F5 (D-289) ; une vidéo de chantier se range avec son immeuble, question posée au client.
- Case « contient des prix » sur les pièces jointes de la V1 : le backlog interdit une migration des interventions dans ce lot (`docs/plans/backlog.md:289`) ; question posée au client.
- Vignettes ou conversion des vidéos : aucun outil vidéo dans l'image (R11 de la recherche) ; la vidéo se lit telle qu'envoyée.
- Fichiers servis par Caddy : ce serait un changement du serveur ; la suite possible est notée dans le runbook (performance n° 2).
- Balayage des fichiers orphelins de la rubrique : même comportement que les pièces jointes de la V1 (qualité n° 4).
- Ajout de documents par les techniciens : hors du backlog ; question posée au client.
- Recherche dans le contenu des PDF : non demandée ; la recherche porte sur les titres et les noms.
- Extension `unaccent`, plein texte ou index dans les tables des autres lots : migrations hors de `documents` interdites ; la normalisation SQL suffit à l'échelle mesurée.

### What already exists

Le tableau « A. Ce qui existe déjà » du Step 0 liste les 19 pièces réutilisées, chacune avec sa preuve. Réutilisé tel quel : `check_file`, `save_upload`, `core.audit.record`, `attachments_visible_to`, `interventions_assigned_to`, `interventions_visible_to`, `field_documents`, `worksites_visible_to`, `starting_with`, `normalize.tokens`, `history.register`, `access_policy`. Non réutilisé, avec la raison : `generated_name` (son extension vient de `EXTENSIONS`, R3 : nom généré par `documents/files.py`) ; `FileResponse` de la vue des pièces jointes (aucune plage : `ranges.py`) ; `detail_boxes` pour la fiche d'une intervention (rendu en haut, hors de s1-08 : `file_tiles`, R4). Code commun : les prédicats des employés et des bons reçus sont déplacés, pas copiés, dans `staff/search.py` et `intake/search.py`, et servent la liste et le fournisseur (R5 : même comportement, nombres justes par construction) ; `tracking._search` est élargi et reste la seule règle des listes d'interventions (D-140).

### Diagrams

Ajout d'un document (bureau) :

```
POST ajout (vue hors de la transaction de la requête, D-065)
  ├─ formulaire : rattachement, libellé, plan, équipe, prix ─────────► erreur : formulaire gardé, rien d'écrit
  ├─ chaque fichier : check_file (PDF, image) | video.check (MP4, MOV) ► refus : rien d'écrit
  ├─ save_upload(nom généré par documents/files.py) × n ─────────────► échec : fichiers déjà écrits effacés
  └─ transaction.atomic() : lignes Document + journal documents.add
        ├─ échec : annulation + fichiers effacés
        └─ succès : retour à la fiche ou à la liste
```

Fichier servi :

```
GET | HEAD fichier
  ├─ documents_visible_to(user) ─────────────────► non : 404
  ├─ sans Range ─────────────────────────────────► 200, fichier entier lu par blocs
  ├─ Range mal formé, plusieurs plages, If-Range ─► 200 entier
  ├─ bytes=a-b ou bytes=-n ──────────────────────► 206, plage demandée, lue par blocs
  ├─ bytes=a- ───────────────────────────────────► 206, 4 Mio au plus
  ├─ hors du fichier ────────────────────────────► 416, Content-Range: bytes */taille
  └─ toujours : nosniff ; Cache-Control: no-store, no-transform ; inline | attachment
```

Recherche globale :

```
GET recherche?q=…  (politique office ; terrain : 403)
  ├─ q coupé à 100 caractères ; moins de 2 lettres ou chiffres : message, aucune requête
  └─ pour chaque clé de ORDER (core/search.py) :
        fournisseur(user, texte) ─► prédicat de sa liste ─► nombre, 10 rangées, lien « Voir tout »
        interventions · chantiers · documents · immeubles · demandeurs · personnes · employés · bons reçus · groupes
```

Liste réunie :

```
une liste de colonnes (sorte, id, titre, nature, date, rattachement, auteur, …)
  ├─ documents.Document         filtré par documents_visible_to
  ├─ interventions.Attachment   filtré par attachments_visible_to
  ├─ worksites.Document         filtré par field_documents        ┐ après la fusion de F5
  └─ worksites.Photo            filtré par worksites_visible_to   ┘
        └─ UNION ALL ─► tri date, sorte, id décroissants ─► page de 25 ─► une lecture par sorte présente
  total = somme des comptages des branches (mêmes filtres)
```

Couches et registres :

```
documents ──lit──► core, accounts, directory, interventions, worksites   (aucune app n'importe documents)
registres remplis par documents :
  core.search (clé « documents »)        interventions.extensions (file_tiles)
  interventions.library (tableau de bord) directory.history (blocs)   worksites.boxes (après F5)
```

Fichiers qui méritent un schéma en commentaire : `apps/documents/ranges.py` (table des cas de plages), `apps/documents/catalog.py` (liste des colonnes et branches), `apps/documents/access.py` (règle du technicien, D-280).

### Failure modes

| Chemin | Échec réaliste en production | Test ou traitement | Ce que voit la personne |
|---|---|---|---|
| Ajout | disque plein pendant l'écriture | `save_upload` efface le fichier entamé ; `services.add` efface les fichiers écrits ; test « échec après écriture » | message d'erreur clair, rien de rangé |
| Ajout | faux MP4 (extension changée, fichier tronqué, polyglotte) | `video.check` refuse avant écriture ; tests sur octets fabriqués | message nommant le fichier |
| Ajout | envoi de 200 Mo lent au téléphone | limite de Caddy à 220 Mo et somme des tailles dans le navigateur (`upload.js`) ; comportement de la V1 (D-028) | message avant l'envoi si trop lourd |
| Fichier | `Content-Range` faux : la vidéo ne démarre pas sur l'iPhone | tests de `ranges.py` (sonde 0-1, 416, plages exactes) ; E2E de lecture | lien « Télécharger la vidéo » toujours présent |
| Fichier | lien gardé par un technicien réaffecté | droits relus à chaque requête ; test | 404 |
| Fichier | réponse compressée par un intermédiaire | `no-transform` ; test d'en-tête | aucun effet |
| Droits | document « prix » servi par l'adresse directe | contrôle avant tout fichier ; contrainte prix et équipe ; tests négatifs sur chaque chemin | 404 |
| Recherche | un fournisseur lève une erreur | tests de chaque fournisseur ; erreur journalisée | page d'erreur (visible, jamais un résultat faux) |
| Recherche | plus d'une seconde à l'échelle réelle | mesure locale (R9) ; nombre de lectures borné en CI | page plus lente, résultats justes |
| Recherche | `%`, `_`, `\` pris pour des jokers | motif échappé ; tests de caractères spéciaux | résultats justes |
| Liste réunie | deux colonnes du même type interverties | une seule liste de colonnes ; test « une rangée par sorte, champs justes » | aucun effet |
| Retrait | deux retraits simultanés | verrou de la ligne ; test en vraies transactions | « Ce document était déjà retiré » |
| Tableau de bord | fournisseur absent | état de F5 gardé ; test | tuile « À planifier » de F5 |
| Volume | `seed_volume` lancé sur le dev partagé | refus sur un environnement protégé ; test | commande refusée |

Lacunes critiques (sans test, sans traitement et silencieuses) : aucune.

### Worktree parallelization strategy

| Step | Modules touched | Depends on |
|------|----------------|------------|
| A. Recherche | `core/`, `interventions/` (tracking, search), `directory/`, `staff/`, `intake/`, `chat/` | — |
| B. Fichiers | `documents/` (files, video, ranges) | — |
| C. App documents | `documents/`, `core/` (menu, rubriques), `config/` | B |
| D. Fiches | `interventions/` (extensions, fiches), `directory/`, `documents/` | C |
| E. Chantiers | `worksites/`, `documents/` | C, fusion de F5 |
| F. Tableau de bord | `interventions/` (library, tableau de bord), `documents/` | C, fusion de F5 |
| G. Performance | `documents/` (commandes), `tests/` | A, C |
| H. E2E et look | `tests/e2e/`, `core/static/` | tout |

**Parallel lanes :** Lane A : recherche (indépendante) ; Lane B : fichiers → app documents → fiches → tableau de bord (`interventions/` et `documents/` partagés) ; Lane C : chantiers, après F5 et l'app documents.
**Execution order :** A et B pourraient partir ensemble ; dans cette session, un seul écrivain tient le lot (`base.html`, `site.css`, `tests/test_boundaries.py` et `config/settings.py` sont partagés par A et C), donc l'ordre des tranches du plan est suivi : A, B, C, D, puis E et F après la fusion de F5, puis G et H.
**Conflict flags :** `apps/core/templates/base.html` et `apps/core/static/core/site.css` (A, C, H) ; `apps/interventions/` (A, D, F) ; `tests/test_boundaries.py` (A, C).

## Implementation Tasks

Synthesized from this review's findings. Each task derives from a specific finding above. Run with Claude Code or Codex; checkbox as you ship. Estimations : rapport humain ÷ CC d'environ 12× (fonctionnalités avec leurs tests, sur un code déjà relu).

- [ ] **T1 (P1, human: ~3h / CC: ~20min)** — core.search — Construire le registre, `ORDER` et la correspondance du texte dans un seul module
  - Surfaced by: Step 0 — constat n° 1 (R1, D2 B)
  - Files: `apps/core/search.py`, `apps/core/views.py`, `apps/core/urls.py`, `apps/core/templates/core/search.html`, `tests/core/test_search.py`
  - Verify: `pytest tests/core/test_search.py` (chaque clé de `ORDER` a son fournisseur ; normalisation SQL = normalisation Python)
- [ ] **T2 (P1, human: ~4h / CC: ~25min)** — prédicats de recherche — Servir à chaque groupe le prédicat de sa liste « Voir tout »
  - Surfaced by: Architecture — constat n° 4 (R5, D6 A)
  - Files: `apps/interventions/tracking.py`, `apps/interventions/search.py`, `apps/staff/search.py`, `apps/staff/views.py`, `apps/intake/search.py`, `apps/intake/views.py`, `apps/directory/search.py`, `apps/chat/search.py`
  - Verify: `pytest -k search` (nombre du groupe = nombre de « Voir tout » ; « helene » trouve « Hélène » ; aucun compte désactivé pour le Bureau)
- [ ] **T3 (P1, human: ~2h / CC: ~10min)** — non-régression — Garder les assertions existantes et réécrire seulement les trois tests nommés
  - Surfaced by: Tests — constat n° 1 (R6, D7 A)
  - Files: `tests/core/test_shell.py`, `tests/e2e/test_shell.py`, `tests/interventions/test_dashboard.py`, tests de régression nouveaux
  - Verify: le diff des tests existants ne montre que les trois réécritures ; `pytest` complet vert
- [ ] **T4 (P1, human: ~3h / CC: ~15min)** — documents.files — Garder les types vidéo dans `documents`, `EXTENSIONS` inchangée
  - Surfaced by: Architecture — constat n° 2 [CRITICAL] (R3, D4 A)
  - Files: `apps/documents/files.py`, `apps/documents/video.py`, `apps/documents/models.py`, `apps/documents/forms.py`, `tests/documents/test_files.py`
  - Verify: `python manage.py makemigrations --check --dry-run` (aucun changement hors de `documents`) ; une vidéo rangée finit en `.mp4`
- [ ] **T5 (P1, human: ~4h / CC: ~20min)** — documents.models — Modéliser trois rattachements au plus, sans clé vers les chantiers
  - Surfaced by: Architecture — constat n° 1 (R2, D3 B) ; Qualité — constat n° 2
  - Files: `apps/documents/models.py`, `apps/documents/migrations/0001_initial.py`, `apps/documents/forms.py`, `apps/documents/access.py`
  - Verify: `pytest tests/documents/test_models.py tests/documents/test_access.py` ; `0001` sans dépendance à `worksites`
- [ ] **T6 (P1, human: ~4h / CC: ~25min)** — fiche d'une intervention — Montrer les documents rangés dans la carte « Documents / Photos » et sous « Pièces jointes »
  - Surfaced by: Architecture — constat n° 3 (R4, D5 A)
  - Files: `apps/interventions/extensions.py`, `apps/interventions/views_field.py`, vue de la fiche du bureau, gabarits `field/detail.html` et `detail.html`, `apps/documents/boxes.py`, `tests/documents/test_boxes.py`
  - Verify: `pytest tests/documents/test_boxes.py` ; E2E au téléphone : documents du lieu dans la carte, comptés
- [ ] **T7 (P1, human: ~3h / CC: ~15min)** — documents.ranges — Servir les plages explicites telles quelles, borner la plage ouverte, envoyer `no-transform`
  - Surfaced by: Architecture — constats n° 5 et n° 6
  - Files: `apps/documents/ranges.py`, `apps/documents/views.py`, `tests/documents/test_ranges.py`
  - Verify: `pytest tests/documents/test_ranges.py` (0-1 → 206 de 2 octets ; a- → 4 Mio ; a-b tel quel ; 416 `bytes */taille` ; If-Range → 200 ; `HEAD`)
- [ ] **T8 (P1, human: ~4h / CC: ~20min)** — documents.catalog — Construire la réunion depuis une seule liste de colonnes, total = somme des comptages
  - Surfaced by: Architecture — constat n° 7
  - Files: `apps/documents/catalog.py`, `tests/documents/test_catalog.py`
  - Verify: `pytest tests/documents/test_catalog.py` (une rangée par sorte, champs justes ; pagination ; tri date, sorte, id)
- [ ] **T9 (P1, human: ~2h / CC: ~10min)** — documents.services — Faire l'ajout hors de la transaction de la requête et effacer les fichiers en cas d'échec
  - Surfaced by: Qualité — constat n° 1 (D-065)
  - Files: `apps/documents/views.py`, `apps/documents/services.py`, `tests/documents/test_services.py`
  - Verify: `pytest tests/documents/test_services.py` (échec après écriture : aucun fichier ne reste)
- [ ] **T10 (P2, human: ~2h / CC: ~10min)** — seed_volume — Tester la commande à très petite échelle en CI et la refuser sur un environnement protégé
  - Surfaced by: Qualité — constat n° 3
  - Files: `apps/documents/management/commands/seed_volume.py`, `tests/documents/test_performance.py`
  - Verify: `pytest tests/documents/test_performance.py`
- [ ] **T11 (P2, human: ~2h / CC: ~10min)** — worksites — Montrer les documents de l'immeuble sur la fiche d'un chantier, après la fusion de F5
  - Surfaced by: Architecture — constat n° 1 (R2, D3 B)
  - Files: `apps/worksites/boxes.py`, vue et gabarit de la fiche d'un chantier, `apps/documents/boxes.py`, `tests/documents/test_boxes.py`
  - Verify: `pytest -k worksite` (technicien de l'équipe : documents montrés à l'équipe, sans prix)
- [ ] **T12 (P2, human: ~2h / CC: ~10min)** — nombre de lectures — Borner les lectures de la page de recherche, du tableau de bord et de la liste réunie
  - Surfaced by: Performance — constats n° 1, n° 3 et n° 4
  - Files: `tests/core/test_search.py`, `tests/interventions/test_dashboard.py`, `tests/documents/test_catalog.py`
  - Verify: `django_assert_max_num_queries` sur chaque page

_No new tasks from Outside Voice._ (relecteur indisponible)

### Unresolved decisions

Aucune : R1 à R6 sont approuvées (décisions automatiques autorisées du 19.12.2026) ; aucune TODO proposée.

### Completion summary

- Step 0: Scope Challenge — scope accepted as-is
- Reality rows: 7/7 applicable rows emitted (`PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=0 verdict=complete`), 0 unverified premises
- Architecture Review: 7 issues found
- Code Quality Review: 4 issues found
- Test Review: diagram produced, 48 gaps identified (47 `[GAP]`, 1 `[REGRESSION]`)
- Performance Review: 4 issues found
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 0 items proposed to user (pas de `TODOS.md` ; les suites et questions au client sont dans la spec et le backlog)
- Failure modes: 0 critical gaps flagged
- Unresolved decisions: 0 in this review
- Outside voice: codex not installed → native Claude subagent fallback launched, no complete report within five minutes (unavailable) ; outside coverage unavailable
- Parallelization: 3 lanes, 2 parallel / 1 sequential (exécutées dans l'ordre des tranches : un seul écrivain par lot)
- Lake Score: 2/3 = answers picking a 10/10 option / answers scored for Completeness

Suppressed findings: none.

## Revues du code et QA (19.12.2026, T046 et T047)

- **Revue GStack du diff** (`/gstack-review`, en ligne, base `db08285`, 126 fichiers) : un constat, corrigé avec ses tests (`06987d3`). « ² » passe `str.isdigit()` mais `int()` le refuse : `/documents/?page=²` et l'ajout prérempli par `?immeuble=²` répondaient 500. Même règle que les autres listes (`isascii()` et `isdigit()`). Audit des cas limites en ligne : aucun autre constat. 18 morceaux de garde-fous du diff relus et gardés (contrats du lot). Contrat de la revue vérifié (`SKILL_CONTRACT_MET`, sur un extrait de la transcription).
- **Revue de sécurité dédiée** (skill `security-review`, `cso` n'étant pas installé ; relecture du diff en contexte séparé) : aucune faille retenue. Relus : droits du technicien sur les quatre sortes de fichiers (liste, fiche, fichier, blocs des autres pages, nombres), pages réservées au bureau (recherche 403, tuile et bloc), plages et HEAD (une seule plage, 416 hors du fichier, droits lus avant toute lecture), réponses des fichiers (type relevé à l'envoi, `nosniff`, nom passé par `content_disposition_header`), envois (bureau seulement, contenu reconnu, nom du fichier choisi par le serveur), SQL de la recherche (texte tapé toujours en paramètre), gabarits (aucun `mark_safe`), prédicats des listes modifiées, gestes du bureau (CSRF, retours construits par le serveur), commandes `seed_volume` et `measure_search` (refusées sur un environnement protégé). Risque connu, déjà accepté et non nouveau : une pièce jointe de la V1 n'a pas de case « contient des prix » ; montrée au technicien par le bureau, elle paraît aussi dans « Tous les fichiers », comme sur la fiche du terrain (TM-060, question au client).
- **QA dans le navigateur** sur l'instance fictive locale (kit, port 8801) : les cinq parcours à la main de `quickstart.md`, joués par un script dans le conteneur du kit (le mot de passe de démonstration ne passe pas par la conversation) ; 27 contrôles sur 27, aucune erreur dans la console, aucun défaut. Tableau de bord (tuile, pastille) ; ajout depuis la fiche d'une intervention (trois rattachements proposés ; PDF à prix ; PDF montré à l'équipe ; refus de « équipe » avec « prix » ; vidéo MP4) ; vues et filtres de la liste ; recherche (numéro, adresse sans accents, nom de document, « Voir tout ») ; technicien au téléphone : documents montrés présents, PDF à prix absent de la liste, vidéo lue, 404 sur la fiche, le fichier et une plage du PDF à prix, 403 sur la recherche ; 320 px sans défilement de côté.
- **Planches côte à côte** (hors dépôt, `.local/recette-look/planches-f8/`) : 7 planches (tableau de bord et bloc avec s1-13, liste et recherche avec s1-16, fiches et liste au téléphone avec s1-08), regardées et envoyées à JP. Seul écart restant : la hauteur du tableau de bord (relevé de convergence ci-dessus, suite de D-138).
- **Contrôles locaux** (T046) : suite complète à 4651 verts, 80 ignorés (les E2E, lancés à part), sur `fa05109` (avant le correctif de la revue, dont les tests de la liste et de l'ajout ont été relancés ensuite : 29 verts) ; ruff (lint et format), Bandit (commande de la CI), `manage.py check --fail-level WARNING` et `makemigrations --check` propres sur `06987d3` ; E2E sur `06987d3`, en série dans les polices de la CI (image `fildeau-dev-cifonts`), sur une base neuve : 80 réussis.

## Ajouts du lot L5 (22.12.2026) : demandes du client

Demandes relevées par la relecture de couverture (rangs 11 et 18) ; décisions D-486 et D-489.

### Recherche par ce qui entoure un fichier (FR-029, D-486)

- `apps/documents/catalog.py` : `_text` lit, en plus du libellé et du nom, les colonnes `AROUND` de la sorte du fichier (adresse de l'immeuble lié, numéro de l'intervention, nom et numéro du chantier) et, si la personne est du bureau, `REGIE` (client, gérance). Une seule expression par branche (`_joined` : colonnes réunies, un lien absent vide), avec la règle de correspondance existante (`search.matching`) ; les jointures sont des jointures externes sur les liens facultatifs, sans multiplier les rangées (liens vers un seul objet).
- Droits inchangés : chaque branche garde son filtre (R3) ; le texte ne fait que restreindre. Le terrain ne lit jamais `REGIE`. La recherche globale (bureau) passe par le même catalogue.
- Essais : `tests/documents/test_search_links.py` (adresse, lieu, intervention, chantier, régie au bureau ; terrain : exactement ce qu'il ouvre, rien par la régie ; autre technicien ; sous-traitant 403 et catalogue vide ; recherche globale).

### Mots de la visibilité (FR-034, relecture C-G2 et C-F3)

- `catalog.visibility` : un document à prix rend « Bureau seulement » ; la marque « prix » (`documents/_price_mark.html`, texte caché « Contient des ») est écrite à côté par `_row.html` et `detail.html`, et en ligne par l'onglet des chantiers (qui n'inclut pas les gabarits de « Documents »).
- `forms.WHO_SEES` en aide du champ « Visibilité » (ajout et modification) ; chantiers : case « Montré à l'équipe », aide « L'équipe du chantier le voit au téléphone. », messages et historique avec le même mot (le message de la contrainte de la base reste, pour éviter une migration : jamais lu dans un parcours normal).
- `site.css` (partie « Documents ») : colonne de visibilité de 12 rem calée à gauche (C-F3), `.doc-row-flags`, `.doc-head-flags`, `.doc-price-mark`. Essais : `tests/documents/test_visibility_words.py`.

### Tableurs au bureau (US8, FR-030 à FR-033, D-489, TM-103)

- `files.py` : `XLSX` et `CSV` dans `CONTENT_TYPES` (20 Mo, « tableur »), `SPREADSHEETS` ; le sélecteur de fichiers les propose (jamais .xls, .xlsm, .xlsb).
- `spreadsheet.py` (nouveau, comme `video.py`) : choisi par l'extension dans `services._check` ; .xlsm, .xltm, .xlam, .xlsb et .xls refusés avec leur message ; .xlsx : en-tête ZIP, répertoire borné (`MAX_MEMBERS`, `MAX_UNZIPPED`), aucun élément actif (`vbaProject`, `xl/macrosheets/`, `xl/activeX/`, `xl/embeddings/`, `xl/workbook.bin`), `[Content_Types].xml` lu en 1 Mo au plus par `defusedxml.ElementTree` (`forbid_dtd=True` ; defusedxml est déjà dans `pyproject.toml` et `uv.lock`), aucun type « macro », « vbaProject », « activeX », « oleObject », et le type principal du classeur ordinaire ; erreurs de l'archive (`BadZipFile`, `zlib.error`, élément chiffré…) : « ne s'ouvre pas ». CSV : décodé par morceaux (UTF-8 avec ou sans marque, sinon Windows-1252), caractères de contrôle refusés. Rien n'est extrait ni écrit ailleurs que le fichier envoyé.
- Modèle : `content_type` passe à 100 caractères (le type d'un .xlsx en a 65 ; élargissement admis par `migration_safety`) ; contraintes `documents_document_spreadsheet_office_only` et `documents_document_plan_not_spreadsheet` ; contraintes du type et de la taille refaites depuis la table (migration `0002_spreadsheets`). Retour arrière : l'ancienne version lit un tableur comme un document ; la contrainte de la base l'empêche de le montrer à l'équipe (une telle modification lui répondrait une erreur).
- Service : `check_spreadsheet` à l'ajout et à la modification (`SPREADSHEET_OFFICE_ONLY`, `SPREADSHEET_NOT_PLAN`) ; formulaire de modification : ni « C'est un plan » ni « Montré à l'équipe » pour un tableur.
- Lecture : `documents_visible_to` écarte les tableurs du terrain (en plus de la contrainte) ; filtre « Documents » : PDF et tableurs ; `Row.file_kind` « sheet » ; `documents:file` toujours en `attachment` pour un tableur ; fiche sans aperçu.
- `.xls` : refusé faute de contrôle sûr des macros sans nouvelle dépendance (question à JP dans D-489 : garder ce refus, ou accepter une dépendance comme `olefile` pour l'analyser).
- Essais : `tests/documents/test_spreadsheets.py` (classeur et CSV acceptés, quinze refus, archive bornée, bureau seulement, contraintes, terrain, téléchargement, modification, formulaire, sélecteur, icône) ; `tests/documents/test_files.py` (table).

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | codex (not installed) → native Claude subagent fallback, `/plan-eng-review` | Independent 2nd opinion | 1 | unavailable (native fallback gave no complete report within five minutes) | 0 findings |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN | 63 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** codex, plan-review phase — not installed (unavailable); native Claude subagent fallback launched in the background and stopped when the five-minute timer finished first, without a complete report; no outside findings and no outside coverage claimed.
- **VERDICT:** no review CLEAR — Eng Review ISSUES OPEN (63 findings: 15 architecture, code quality and performance findings turned into approved decisions R1 to R6, amendments and test requirements; 48 test gaps tied to tasks T1–T12; every decision approved by authorized auto-decision) — eng review required

NO UNRESOLVED DECISIONS
