# Implementation Plan: Stabilisation de la V1

**Branch**: `t1-stabilisation` (fonctionnalité `007-stabilisation-v1`) | **Date**: 2026-12-18 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/007-stabilisation-v1/spec.md`

## Summary

Retirer les limites connues de la V1 sans changer l'architecture : une réduction des photos dans le navigateur avant l'envoi (le serveur garde la sienne), des motifs « À poursuivre » précisés (deux colonnes nouvelles, règles dans le formulaire et le service), un intergiciel pour `HEAD`, le nom de l'entreprise à la place d'un logo absent, une icône d'onglet, un index du journal, un plafond de plages d'heures, le logo du rapport décodé dans le tour des photos et une limite de mémoire pour la base. Aucune dépendance ajoutée ; deux migrations additives ; l'accueil au téléphone (D-119) vient en dernier, après la partie C2 du lot look.

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001) ; JavaScript du navigateur sans outil de construction (`apps/core/static/core/field.js`)

**Primary Dependencies**: celles du projet (HTMX 2, `hx-boost`, Pillow) ; aucune nouvelle

**Storage**: PostgreSQL 18 ; migrations additives (D-071, `apps/core/migration_safety.py`) : `interventions/0007` (deux colonnes, une contrainte de valeurs sur une colonne nouvelle), `core/0004` (un index)

**Testing**: pytest + pytest-django sur PostgreSQL éphémère ; Playwright (Chromium) pour les E2E, « 4G lente » par le protocole DevTools comme L6

**Target Platform**: serveur Linux (image distroless, gunicorn derrière Caddy) ; navigateurs de téléphone récents (Safari d'iOS, Chrome d'Android)

**Project Type**: application web serveur (rendu HTML, HTMX)

**Performance Goals**: photo de 12 Mpx confirmée en moins de 15 s en « 4G lente » (SC-001) ; journal d'une intervention lu par l'index

**Constraints**: CSP stricte inchangée (`img-src 'self' data:` : la photo est lue par une adresse `data:`, jamais `blob:`) ; aucun style ni script en ligne ; déploiement sans interruption (colonnes nouvelles avec `db_default`, aucune contrainte qui refuse ce que l'ancienne version écrit) ; un décodage à la fois dans le conteneur (D-065)

**Scale/Scope**: une dizaine d'utilisateurs ; 3 écrans retouchés (photos, fin de passage, « À reprogrammer » et fiche pour l'affichage du motif), 1 intergiciel, 2 migrations

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principe | Vérification | État |
|---|---|---|
| I. Produit vérifiable | Critères Given/When/Then et SC mesurables ; choix proposés D-150 à D-159, à valider au premier usage | OK |
| II. Simplicité et réversibilité | Aucune dépendance ; réduction dans le navigateur facultative (le serveur reste complet) ; colonnes ajoutées, retirables ; pas d'ADR (aucun choix difficile à renverser) | OK |
| III. Sécurité et confidentialité | Règles des motifs vérifiées côté serveur (tests hors formulaire) ; photo de « À poursuivre » par le parcours contrôlé des photos (D-038, D-065) ; `HEAD` ne contourne aucun contrôle (même vue que `GET`, mêmes droits) et n'exporte rien ; CSP inchangée ; position GPS retirée dès le téléphone | OK |
| IV. Tests et CI | Unitaires (règles, plafond, intergiciel, logo), intégration (vues, droits, idempotence, concurrence du tour de décodage), E2E (photo en « 4G lente », conversion de format, motifs) ; inventaire des routes inchangé | OK |
| V. Chaîne sûre | Aucune dépendance ni changement de CI | OK |
| VI. Exploitation et données | Migrations additives contrôlées par `migration_safety` et `test_data_intact` ; `LAST_DEPLOYED` inchangé ; limite de mémoire de la base appliquée hors des heures de travail (D-071, runbook) | OK |
| VII. Responsabilité humaine | Choix de l'agent (D-150 à D-159) à revoir ; vérification sur un vrai iPhone à la recette (lot R) | OK |
| VIII. Connaissances versionnées | Spec, plan, tâches, décisions, `current.md`, runbook et contrôles à jour | OK |

Revérifié après la phase 1 : aucun écart ; rien à porter dans « Complexity Tracking ».

## Design

### Photos réduites dans le téléphone (D-150, US1)

- `field.js` écoute `change` sur les champs de fichier marqués `data-reduce` (photos, photo de « À poursuivre »). Pour chaque fichier : lecture en adresse `data:` (`FileReader`), décodage par un élément `<img>` (le navigateur applique l'orientation et lit ce que son système lit : HEIC sur iPhone), dessin sur un `<canvas>` blanc de 2048 points au plus sur le grand côté (`imageSmoothingQuality = "high"`), puis `toBlob("image/jpeg", 0.82)` ; au-delà de 700 Ko, paliers 0,72, 0,62, 0,52 et 0,42 ; le premier qui tient, sinon le plus petit. (Convergence : 1 Mo d'abord prévu ; le pire cas de 12 Mpx en sortait à 1,04 Mo et 12,1 s en « 4G lente » ; à 700 Ko : 552 Ko et 7,0 s.)
- Fichier gardé tel quel : JPEG déjà de 2048 points au plus et de 700 Ko au plus ; échec de lecture ou de dessin ; navigateur sans `DataTransfer` ni `toBlob`. Rien ne bloque l'envoi.
- Les fichiers réduits remplacent ceux du champ (`DataTransfer`), nom d'origine avec `.jpg`. Pendant la préparation : message `role="status"` « Préparation des photos… », boutons d'envoi du formulaire inactifs, envoi refusé par un écouteur `submit` en phase de capture (avant HTMX). Photos préparées l'une après l'autre (mémoire du téléphone).
- Serveur inchangé (`photos.check`, `photos.reduce`, D-038, D-065) : il recontrôle et réduit chaque fichier reçu.

### Motifs « À poursuivre » (D-151, US2)

- `ContinueAccess` (`occupant_absent`, `cle_indisponible`, `acces_refuse`, `autre`) ; colonnes `Intervention.continue_access` (`CharField(20)`, `db_default=""`) et `Intervention.continue_photo` (clé vers `Attachment`, nulle, `on_delete=PROTECT`, sans relation inverse) ; contrainte `continue_access IN ('', …)` seulement. Les règles entre colonnes restent dans le formulaire et le service : l'ancienne version, encore en service pendant la mise en ligne, écrit « Accès impossible » sans raison précise (D-071).
- `EndForm` : champ `access` (boutons radio, facultatif en soi), champ `photo` (fichier, `data-reduce`, facultatif) ; `clean` : « Pièce manquante » ⇒ précision ; « Accès impossible » ⇒ raison ; raison « Autre raison » ⇒ précision ; « Autre » ⇒ précision ; raison effacée pour un autre motif. Libellé « Précision » gardé (E2E et habitudes de L3), avec une aide qui dit quand elle est obligatoire (convergence : un libellé qui change selon le motif demandait un script) ; message propre à chaque règle sous le champ concerné ; le gabarit montre le groupe des raisons d'accès seulement quand « Accès impossible » est coché (`:has()` de la feuille de style, sans script).
- `fieldwork.to_continue_from(intervention, reduce, *, actor, token, kind, access, reason)` : comme `add_photos_from` (D-065), jeton et intervention ouverte contrôlés sous verrou, puis décodage hors transaction, puis écriture sous verrou ; mêmes règles que le formulaire (`to_continue`), photo enregistrée comme les autres photos (`Attachment` `photo`, visible du terrain, journal `attachment.add`) et liée ; journal des changements (`continue_reason_kind`, `continue_access`, `continue_reason`, `continue_photo`). La vue `end` devient `non_atomic_requests` pour la branche « À poursuivre » avec photo (comme `photos`), formulaire `multipart/form-data`, délai HTMX de 600 s.
- Affichage : `continue_reason_display` (« Pièce manquante : … », « Accès impossible (clé non disponible) : … », « Accès impossible : … » pour un ancien motif) ; lien « Voir la photo » vers la pièce jointe liée si elle n'est pas retirée, dans « À reprogrammer », la fiche du bureau et la fiche du terrain.
- Reprogrammation (D-035, D-044) : motif, raison, précision et photo gardés pour l'historique ; un nouvel « À poursuivre » les remplace (photo déliée si aucune n'est jointe).

### `HEAD` (D-152, US3)

- `apps/core/middleware.py::HeadAsGetMiddleware`, premier de `MIDDLEWARE` : `HEAD` devient `GET` pour la vue (`request.method`), `REQUEST_METHOD` reste `HEAD` ; la réponse finale perd son contenu (`content = b""` ; réponse en flux : itérateur vide, fichier fermé par `close()`) et garde ses en-têtes, `Content-Length` compris. Gunicorn n'enlève pas le contenu d'une réponse à `HEAD` : l'intergiciel le fait.
- `apps/core/policies.py::refuse_head` : 405 et `Allow: GET` quand `REQUEST_METHOD` est `HEAD` ; posé sur `exports:list_xlsx`, `exports:list_csv`, `exports:report_pdf`.
- Test qui parcourt toutes les routes `GET` de l'inventaire : `HEAD` rend le même statut que `GET`, sans contenu ; test brut sur gunicorn (E2E) : aucun octet après les en-têtes.

### Logo absent, icône d'onglet (D-153, D-154, US3)

- `SiteSettings.logo_on_disk` : vrai si un logo est enregistré et que son fichier existe (`default_storage.exists`) ; `base.html` l'utilise au lieu de `site_settings.logo` ; « Réglages » dit « Le fichier du logo est introuvable : envoyez-le de nouveau. ».
- `apps/core/static/core/icons/favicon.svg` (goutte de Fildeau) et `favicon-32.png` ; `<link rel="icon">` dans `base.html` (toutes les pages, connexion comprise).

### Bornes (D-155 à D-158, US4)

- `AuditEntry` : `Index(fields=["object_type", "object_id", "at"], name="core_audit_object_idx")`, migration `core/0004`.
- `fieldwork._check_worker_day` : `MAX_DAY_ENTRIES = 48` plages actives par personne et par jour, hors la ligne corrigée (`exclude`) ; seul point de passage des saisies du terrain et des corrections du bureau.
- `report._logo` : décodage dans `photos.decoding_turn` (tour public, même verrou) ; serveur occupé ⇒ rapport sans logo, avertissement, rien de gardé en mémoire.
- `deploy/compose.yaml` : `mem_limit: 1g` sur `db` ; contrat de Compose testé ; appliqué par l'étape `files` puis `fildeau compose up --detach db`, hors des heures de travail.

### Accueil au téléphone (D-119, D-159, US5)

- Après la fusion de la partie C2 du lot look seulement : même adresse que l'accueil ; mise en page du téléphone par la feuille de style ; blocs produits côté serveur selon le rôle (`access_policy`). Sinon, reporté et signalé. **Convergence (18.12.2026)** : C2 pas faite (la partie B2, PR 26, vient d'être fusionnée) ; reporté (« Suites » de la spec).

## Project Structure

```text
apps/core/middleware.py          # HeadAsGetMiddleware
apps/core/policies.py            # refuse_head
apps/core/models.py              # AuditEntry index, SiteSettings.logo_on_disk
apps/core/migrations/0004_*.py
apps/core/static/core/field.js   # réduction des photos
apps/core/static/core/icons/     # favicon.svg, favicon-32.png
apps/core/templates/base.html    # icône, logo
apps/exports/views.py            # refuse_head
apps/exports/report.py           # logo dans le tour de décodage
apps/interventions/models.py     # ContinueAccess, continue_access, continue_photo
apps/interventions/migrations/0007_*.py
apps/interventions/forms_field.py, fieldwork.py, views_field.py, photos.py
apps/interventions/templates/interventions/field/end.html, photos.html, …
deploy/compose.yaml              # mem_limit du service db
tests/…                          # tests de chaque point
```
