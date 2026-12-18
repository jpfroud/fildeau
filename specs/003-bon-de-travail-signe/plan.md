# Implementation Plan: Bon de travail signé

**Branch**: `f1-bon-de-travail-signe` (lot F1, fonctionnalité `003-bon-de-travail-signe`) | **Date**: 2026-12-18 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/003-bon-de-travail-signe/spec.md`

## Summary

La fin d'une visite au téléphone devient l'écran « Rapport d'intervention » de la maquette s1-09 : durée, travaux effectués (phrases types, dictée du clavier), photos (étiquette facultative), matériel, issue, puis la preuve du client : signature au doigt et nom, « Client absent » ou « Refus de signer ». « Terminer et envoyer le rapport » enregistre en une transaction le changement de statut de la V1 et un **passage** : récapitulatif sans prix tel que le client l'a vu, preuve, lignes couvertes. Rien ne modifie ni ne retire un passage ; une correction du bureau sur une ligne couverte le marque. Le bureau voit les passages sur la fiche ; le rapport PDF les montre. Chaque intervention reçoit un objet court qui lui sert de titre. Décisions D-190 à D-199.

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001) ; JavaScript du navigateur sans outil de construction ni bibliothèque (`apps/core/static/core/`)

**Primary Dependencies**: celles du projet (HTMX 2, Pillow, ReportLab) ; aucune nouvelle

**Storage**: PostgreSQL 18 ; une migration additive `interventions/0008` (D-071, `apps/core/migration_safety.py`) : colonnes `subject` (intervention) et `label` (pièce jointe) avec `db_default`, clés `visit` facultatives sur les lignes d'heures, de matériel et sur les pièces jointes, trois tables nouvelles (`Visit`, `VisitSignature`, `StockPhrase`), contraintes de valeurs. Aucune donnée existante n'est réécrite ; aucun `RunSQL` (compté comme destructif par la règle de D-071)

**Testing**: pytest + pytest-django sur PostgreSQL éphémère ; Playwright (Chromium) pour les E2E, téléphone 390 × 844, « 4G lente » (D-042)

**Target Platform**: serveur Linux (image distroless, gunicorn derrière Caddy) ; Safari d'iOS et Chrome d'Android récents

**Project Type**: application web serveur (rendu HTML, HTMX)

**Performance Goals**: écran « Rapport d'intervention » en moins de 2 s en « 4G lente » (SC-006) ; signature de quelques Ko (100 Ko au plus, FR-028) ; PDF de 10 photos et 3 passages sous 3 Mo (SC-004)

**Constraints**: CSP stricte inchangée (aucun style ni script en ligne, pas de `blob:`) ; `Permissions-Policy` inchangée (`microphone=()`) ; technicien sans prix ni image de signature ; déploiement sans interruption ; écrans du téléphone restylés par la partie C2 du look : F1 y place ses éléments après la fusion de C2, sans restyler

**Scale/Scope**: une dizaine d'utilisateurs ; 1 écran du téléphone refait dans la structure de C2 (rapport), 4 retouchés (fiche, photos, compte rendu, accueil D-119), 4 pages du bureau (fiche, demande, phrases types, pièces jointes), 1 section du PDF

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principe | Vérification | État |
|---|---|---|
| I. Produit vérifiable | Scénarios Given/When/Then et SC-001 à SC-007 ; choix proposés D-190 à D-199, à valider au premier usage | OK |
| II. Simplicité et réversibilité | Aucune dépendance ; zone de signature en quelques dizaines de lignes de JavaScript ; colonnes et tables ajoutées, retirables ; pas d'ADR (aucun choix difficile à renverser) | OK |
| III. Sécurité et confidentialité | Preuves immuables (aucune action, garde du modèle et du gestionnaire, tests négatifs) ; image de signature servie au seul bureau, sans cache ; le serveur ne décode jamais d'image envoyée pour la signature (il dessine les traits reçus, bornés) ; récapitulatif sans prix, motif ni coordonnées ; droits côté serveur (intervenant affecté, Direction pour les phrases types) | OK |
| IV. Tests et CI | Unitaires (règles, traits, récapitulatif, immuabilité), intégration (vues, droits, idempotence, concurrence, corrections), PDF, E2E (signature au doigt, absent, refus, « 4G lente ») ; inventaire des routes complété | OK |
| V. Chaîne sûre | Aucune dépendance ni changement de CI | OK |
| VI. Exploitation et données | Migration additive contrôlée par `migration_safety` et `test_data_intact` ; interventions existantes sans objet ni passage (FR-033) ; données fictives complétées (`seed_demo`) | OK |
| VII. Responsabilité humaine | Choix de l'agent (D-190 à D-199) à revoir ; valeur de la signature et conservation : questions pour le client (spec) | OK |
| VIII. Connaissances versionnées | Spec, plan, tâches, décisions, `current.md`, contrôles et modèle de menaces à jour | OK |

## Design

### Objet de l'intervention (D-190, US2)

- `Intervention.subject` : 80 caractères au plus, facultatif, espaces réduits ; une valeur faite d'espaces compte comme vide. Saisi et modifié par le bureau (`RequestForm`, `RequestUpdateForm`), à tout statut, journalisé comme les autres champs.
- `Intervention.title` : l'objet, sinon le début de la description par la règle commune `text.headline` (première phrase de la première ligne, coupée à 80 caractères au dernier mot entier, avec « … » ; aide déplacée de `planning`, que `models` ne peut pas importer, R6). Un seul endroit de la règle ; chaque titre (listes, planning, tableau de bord, fiche, téléphone, PDF) l'utilise ; les libellés courts du tableau de bord gardent leur propre coupe, appliquée au titre.
- Technicien : lecture seule (aucun champ sur le terrain). Suivi et exports tableur et CSV : colonne « Objet » avec le titre, neutralisée (précisé à l'implémentation : ces tableaux n'ont pas de colonne de description, l'objet seul y laisserait des cases vides) (FR-029).

### Passage (D-191, US1 et US5)

- `Visit` : intervention, intervenant qui l'enregistre, date et heure, issue (`terminee` ou `a_poursuivre`), preuve (`signature`, `absent`, `refus`), nom du signataire (100), remarque (300), récapitulatif (texte JSON canonique exact, D-193, R17), motif de « À poursuivre » au moment du passage (texte, pour le bureau seulement : le motif de l'intervention change au passage suivant). Aucune colonne modifiable (R13). Contraintes : valeurs des choix ; un nom exactement pour la signature ; une remarque seulement pour « Client absent » et « Refus de signer » ; motif vide pour « terminée ». Ordre : date et heure, puis numéro de ligne ; « Passage 1, 2… » se calcule.
- `VisitSignature` (une par passage signé, table à part pour ne jamais charger l'image avec la liste, R19) : image PNG seulement (octets, 100 Ko au plus, contrainte de la base) ; les traits reçus ne sont pas gardés (R16).
- Ce que couvre un passage : `TimeEntry.visit`, `MaterialLine.visit` et `Attachment.visit` (facultatives). À l'enregistrement, le passage couvre exactement ce que le récapitulatif montré a compté, par identifiants (R1) : lignes d'heures et de matériel actives sans passage, photos actives visibles par le terrain sans passage (une requête par table, sous le verrou de l'intervention) ; la photo du motif, ajoutée au même moment, n'en fait pas partie et compte au passage suivant. Une ligne corrigée par le bureau (nouvelle ligne à la place de l'ancienne) garde le passage de l'ancienne. Règle gardée (R15) : sans passage antérieur (interventions d'avant la mise en service, fin par le bureau, fin par une version précédente), le premier passage couvre tout le travail non couvert, jour par jour (FR-005 précisée).
- Une ligne d'heures ou de matériel couverte ne se retire plus sur le terrain (après « À poursuivre », l'intervention rouvre au passage suivant) : « Ces heures font partie d'un passage signé : seul le bureau peut les corriger. » La correction passe par le bureau, et le passage en porte la marque (FR-016). Une photo couverte reste retirable (le nombre signé ne change pas ; aucune marque : FR-016 ne vise que les heures et le matériel).
- `record_visit` (service de `fieldwork`) est la seule fin sur le terrain : les fins sans preuve de la V1 (`finish`, `to_continue`, `to_continue_from`) deviennent des aides privées (SC-002). 1) transaction courte : verrou, jeton déjà reçu (D-040), intervention ouverte, issue et motif (règles de T1), preuve et traits ; 2) photo facultative du motif décodée hors transaction (T1, D-065) ; 3) transaction : tout est revérifié, récapitulatif recalculé et comparé à l'empreinte montrée (D-193), photo ajoutée, statut changé comme en V1 (démarrages effacés, journal), passage, signature et lignes couvertes, journal « visit.record » (issue, preuve, SHA-256 du texte du récapitulatif enregistré et de l'image, R2, R16, R17 ; ni nom ni remarque), jeton enregistré. Tout ou rien (FR-008) ; un seul passage par jeton (FR-009) ; un collègue qui a fini entre-temps : message de la V1 (intervention close) ; intervenant retiré : 404 comme en V1.
- Immuable (FR-015), en ajout seul strict (R13) : aucune vue ni action ; `Visit.save()` et `VisitSignature.save()` refusent toute modification d'une ligne existante ; `delete()` refuse ; le gestionnaire refuse `update()`, `delete()` et `bulk_update()` en masse ; aucune exception. Un déclencheur dans la base serait plus fort, mais `RunSQL` est refusé par la règle de D-071 (migration jugée destructive) : limite notée au modèle de menaces, comme TM-005 pour le journal. Les empreintes du journal (R2) font voir un changement direct d'une seule des deux tables, pas des deux (même base, même rôle, TM-005) ; la vraie garantie viendra de la base en ajout seul avec D-070 (TODO D14), sans exception à prévoir.
- Correction après signature (FR-016, R13) : la marque « corrigé par le bureau après la signature » se calcule à la lecture : un passage est marqué si une ligne d'heures ou de matériel qu'il couvre est retirée (le terrain ne peut plus retirer une ligne couverte ; les corrections du bureau retirent l'ancienne ligne, `corrections.py:80-83`, et la nouvelle garde le passage) ; date et auteur : ceux du premier retrait (`removed_at`, `removed_by`). Les corrections ne changent qu'une chose : la nouvelle ligne reprend le passage de l'ancienne. Ajouter une ligne n'est pas corriger : quand l'intervention a au moins un passage, une ligne active sans passage porte « ajouté après le dernier passage » sur la fiche et dans le PDF (R14, calculé aussi) ; elle entre dans le récapitulatif du passage suivant, s'il y en a un. Le compte rendu modifié par le bureau ne marque rien (le récapitulatif garde le texte signé). Fin par le bureau (D-044) : aucun passage (FR-018).

### Signature (D-192, US1)

- Composant `core/signature.js` + règles dans `site.css`, sans bibliothèque : un `canvas` au rapport fixe (5:2, `aspect-ratio`), événements de pointeur (doigt, stylet, souris), `touch-action: none` et écouteurs `touchstart`/`touchmove` non passifs qui empêchent le défilement, dans la zone seulement (iOS, R3), dessin à l'échelle de `devicePixelRatio`, « Effacer ». Les traits sont gardés en coordonnées normalisées (0 à 1000 × 0 à 400) dans un champ caché ; un changement de taille redessine les mêmes traits (jamais d'image déformée). Chargé par `base.html` comme `field.js` (hx-boost ne remplace que le corps et `allowScriptTags` est faux : un script du gabarit ne s'exécuterait pas) et démarré sur `htmx:load` pour chaque zone `[data-signature]`, écouteurs rattachés à chaque démarrage : la page revenue d'un envoi refusé a une zone vivante, qui redessine les traits gardés (R12).
- Le serveur reçoit les traits, jamais une image : JSON de 100 000 caractères au plus, 100 traits et 5 000 points au plus, entiers dans le cadre (le script ne garde un point que s'il s'éloigne du précédent) ; « Signature trop courte » sous 10 points ou une longueur totale de 100 (un dixième de la largeur). Il dessine lui-même l'image (Pillow, traits noirs sur fond blanc, 1000 × 400 réduite à 500 × 200, PNG en niveaux de gris optimisé : quelques Ko, refus au-delà de 100 Ko) ; seule l'image est gardée (R16 : les traits, copie réutilisable de la signature à toute taille, ne servent qu'à la dessiner et à la page revenue). Aucune image venue du téléphone n'est décodée. Lecture stricte (R4) : taille vérifiée avant `json.loads`, `RecursionError` et `ValueError` refusées proprement, types exacts (`type(v) is int` : booléens refusés).
- Sans script : la zone ne s'affiche pas (`noscript` l'explique), « Client absent » et « Refus de signer » restent possibles (FR-032). Lecteurs d'écran : la zone a un nom et une consigne ; les deux mentions sont des choix au clavier.

### Récapitulatif montré, récapitulatif enregistré (D-193, US1)

- `visits.build_summary(intervention)` rend le récapitulatif du passage à venir (`visits.Summary`, seul producteur et seul lecteur du JSON versionné, R8) et les identifiants qu'il couvre (R1). Partie attestée : lignes d'heures actives non couvertes (jour, intervenant, plage ou durée), totaux par intervenant et total ; lignes de matériel actives non couvertes (quantité, unité, libellé) ; nombre de photos actives visibles par le terrain non couvertes ; compte rendu entier. Contexte : numéro, titre, adresse de l'immeuble, intervenants affectés sans heures. Jamais : prix, facturation, motif, journal, coordonnées de personnes (FR-006).
- L'écran le montre au client et le formulaire porte l'empreinte de la partie attestée seulement (SHA-256 de son JSON canonique, R20 : un objet ou une affectation changés par le bureau pendant la signature ne la font pas refaire). À l'envoi, le serveur la recalcule sous le verrou : si elle a changé (saisie d'un collègue ou correction du bureau entre-temps), rien n'est enregistré, l'écran montre le nouveau récapitulatif, efface la signature et demande de la refaire. L'issue (choisie sur la même page) et la date (celle de l'enregistrement) sont hors de l'empreinte ; le texte enregistré (JSON canonique exact, clés triées, sans espaces, quantités écrites en texte, R17) reprend la partie attestée, le contexte au moment de l'enregistrement, l'issue et la date, et son SHA-256 va au journal (R2).

### Écran « Rapport d'intervention » (D-194, US1)

- Remplace la page de fin de la V1, sur sa propre adresse `/mes-interventions/<numéro>/terminer/` (`field:visit`, R11) ; l'adresse de la V1 `/fin/` renvoie vers elle, en GET comme en POST, sans rien enregistrer (une page de la V1 restée ouverte ne termine plus sans preuve ; une page nouvelle envoyée à une version précédente pendant le remplacement ou un retour arrière reçoit 404, sans rien enregistrer). Un seul formulaire et un seul bouton « Terminer et envoyer le rapport » : issue (« Intervention terminée » ou « À poursuivre » avec le motif et la photo de T1), récapitulatif pour le client, preuve (choix « Signature du client », « Client absent », « Refus de signer » ; nom pour la signature ; remarque facultative pour les deux mentions ; tracer coche « Signature du client »). Les parties durée, travaux, photos et matériel montrent leur contenu et mènent à leurs pages de la V1 (FR-004 : une action par écran ; le texte des travaux ne se modifie pas sur cet écran, il fait partie de ce que le client signe). La ligne d'issue du récapitulatif suit le choix fait sur la page, en CSS (`:has`), sans script.
- Envoi refusé (preuve incomplète, motif manquant) : la page revient avec les saisies et les traits, que la zone redessine (FR-007) ; récapitulatif changé : traits effacés.
- Mise en page : gabarit nouveau `field/visit.html` (fichier que C2 ne touche pas) d'abord dans la structure de la V1, puis ajusté à la structure s1-09 de la partie C2 du look après sa fusion (consigne de la session principale) ; F1 n'y ajoute que ses éléments ; `field/end.html` disparaît alors. Si C2 n'est pas fusionnée quand tout le reste est prêt : une question à la session principale, livrer dans la structure de la V1 (R18). Confirmation « Rapport envoyé au bureau » ; fiche du terrain ensuite : issue et « Signé par <nom> le <date> » ou la mention, sans l'image (FR-010).

### Image de la signature (D-195, US5)

- Vue du bureau seulement (`office`), PNG, `Cache-Control: no-store` ; 404 pour un passage sans signature ; le technicien n'a aucune adresse qui la serve (403 par la politique). Rapport PDF : l'image est lue dans la base, jamais par une adresse ; une image illisible laisse une mention (règle des photos) ; les caractères que la police ne sait pas écrire (emoji de l'objet) deviennent « ? » (R7).
- Fiche du bureau : section « Passages et signatures » (FR-025), passages lus avec leurs auteurs en une requête (R10), marque de correction calculée par une sous-requête `EXISTS` (R13) ; récapitulatif lu par `visits.Summary` ; lignes « ajouté après le dernier passage » (R14). PDF : mêmes marques.

### Phrases types (D-196, US3)

- `StockPhrase` : texte (200 au plus), rang, active ; 100 actives au plus ; aucune fournie d'avance (données fictives locales seulement). Pages de la Direction dans Paramètres : liste dans l'ordre, ajouter, modifier, monter, descendre, désactiver, réactiver ; journal.
- Compte rendu au téléphone : chaque phrase active est un bouton du formulaire. Le serveur ajoute la phrase au texte envoyé (à la fin, sur une nouvelle ligne) et enregistre avec la règle de D-039 : un toucher, sans script, sans perdre ce qui vient d'être écrit. Trop long : refusé, le texte ne change pas.

### Étiquettes de photos (D-197, US4)

- `Attachment.label` : « Avant », « Pendant », « Après » ou rien. Au téléphone, l'écran des photos propose l'étiquette des photos de l'envoi (rien par défaut) ; changement : par l'intervenant tant qu'il peut modifier, par le bureau à tout moment ; journal. PDF : « Photo n · Après · ajoutée le … par … ».

### Dictée (D-198, US3)

- L'icône du micro de la maquette, dans « Travaux effectués », met le curseur dans le texte et rappelle « Touchez le micro de votre clavier pour dicter » ; l'application n'accède jamais au micro (`Permissions-Policy` inchangée).

### Conservation (D-199)

- Passages, signatures et récapitulatifs restent avec le dossier de l'intervention, jamais effacés (B-77) : aucune tâche d'effacement. Durée de conservation et valeur de preuve : questions pour le client (spec), sans bloquer.

### Accueil au téléphone (D-119, reporté de T1)

- Après la fusion de C2, dans sa structure : blocs de D-119 produits côté serveur selon le rôle, tests négatifs du technicien (aucun bloc du bureau).

### Ordre de travail

Une seule PR : les fins de la V1 deviennent privées dans le même changement que la vue qui passe à `record_visit` (R18).

1. Modèles, migration, services et tests (aucun écran).
2. Zone de signature, écran « Rapport d'intervention » sur sa nouvelle adresse et son gabarit nouveau (structure de la V1, R11, R18), PDF, côté bureau (après la fusion de la PR 30, partie C1 du look, ou de sa branche) et exports.
3. Après la fusion de C2 : écran ajusté à s1-09, retouches des autres écrans du téléphone (fiche, photos, compte rendu, retraits refusés), accueil (D-119) ; planches à côté de s1-09 et s1-08. C2 en retard : question à la session principale (R18).

## Project Structure

```text
apps/interventions/models.py            # subject, title, label, Visit, VisitSignature, StockPhrase, visit (lignes)
apps/interventions/migrations/0008_*.py
apps/interventions/visits.py            # récapitulatif, traits, image de la signature
apps/interventions/fieldwork.py         # record_visit, phrases au compte rendu, étiquettes
apps/interventions/corrections.py       # marque de correction
apps/interventions/forms.py, forms_field.py, views*.py, urls.py
apps/interventions/templates/interventions/…   # fiche, demande, phrases types, field/visit.html (nouveau), retouches du terrain après C2
apps/core/static/core/signature.js, site.css   # zone de signature
apps/core/templates/base.html                  # charge signature.js (R12)
apps/exports/report.py, pdf.py, spreadsheet.py # passages, objet, étiquettes
apps/accounts/management/commands/seed_demo.py, apps/interventions/management/commands/seed_demo_planning.py
tests/interventions/…, tests/exports/…, tests/e2e/test_signed_report.py, tests/test_access_inventory.py
```

**Structure Decision**: tout reste dans `apps/interventions` et `apps/exports` (frontières de `tests/test_boundaries.py` inchangées) ; F3 et F4 ne migrent pas `apps/interventions` (backlog), F1 en a la seule migration.

## Rollout

- Mise en ligne automatique après la fusion (D-078) ; migration additive (D-071) ; aucune étape sur le serveur.
- Pendant le remplacement progressif, l'ancienne version ignore les colonnes et tables nouvelles : ses lignes d'heures et de matériel restent sans passage (elles entreront dans le passage suivant), ses demandes prennent l'objet vide (`db_default`). Une page de la V1 envoyée à la nouvelle version (`/fin/`) est renvoyée vers l'écran nouveau sans rien enregistrer ; une page nouvelle envoyée à l'ancienne (`/terminer/`) reçoit 404 sans rien enregistrer (R11) : aucune fin sans preuve d'une version à l'autre.
- Retour arrière vers la version précédente (R5) : elle termine encore sans signature (sa page de fin) ; ses corrections retirent l'ancienne ligne (la marque calculée le verra au retour de la version suivante, R13), mais la nouvelle ligne n'a pas de passage (« ajouté après le dernier passage », R14) ; aucune donnée n'est perdue (passages, signatures, objets et étiquettes restent dans la base et reviennent avec la version suivante). Le compte rendu du retour arrière le dit ; à éviter tant que des techniciens travaillent, sauf panne.

## Complexity Tracking

Aucun écart à justifier.

## Revue technique GStack (plan-eng-review, 18.12.2026)

Cible fixe : `specs/003-bon-de-travail-signe/plan.md` (avec `spec.md`), branche `f1-bon-de-travail-signe` (worktree `fildeau-f1`), commit de base `9101c68` (branche T1). JP est indisponible : les recommandations sont appliquées sans question (consigne du lot : construire toute l'application en autonomie, ne demander à JP que paiements, comptes, secrets, coûts ou questions juridiques), comme pour T2 ; chaque choix est consigné dans le « Decision ledger » ci-dessous et intégré au plan, à la spec et aux tâches (R1 à R10).

### Step 0 — Scope Challenge

- **Prérequis** : aucun document de conception ni plan CEO. D1 (offre `/office-hours`) : B) Skip, décidé automatiquement : besoin, critères et choix sont fixés par le backlog (`docs/plans/backlog.md:206-214` sur `main`), la spec (clarifications tranchées) et D-092 à D-094.
- **Ce qui existe déjà** (réutilisé, pas reconstruit) : écriture du terrain sous verrou, jeton et contrôle « ouverte » (`apps/interventions/fieldwork.py:124-157`) ; empreinte SHA-256 du compte rendu (`fieldwork.py:107-109`) ; « À poursuivre » avec photo décodée hors transaction (`fieldwork.py:630-650`) et motif (`fieldwork.py:681`) ; avertissements de fin (`fieldwork.py:546`) ; corrections du bureau par nouvelle ligne (`apps/interventions/corrections.py:144-181`, `:213-229`) ; début de description pour titrer (`apps/interventions/planning.py:473`) ; rapport PDF par `pdf.Report` (`apps/exports/report.py:169`, `apps/exports/pdf.py:119`) ; cellules d'export neutralisées (`apps/exports/spreadsheet.py:26`, `:49`) ; fichiers servis `no-store` et `nosniff` (`apps/interventions/views_attachments.py:62-64`) ; politique « direction » (`apps/core/policies.py:19`) ; journal `record()` ; inventaire des routes (`tests/test_access_inventory.py`).
- **Minimum** : tout le contenu de la spec est dans le backlog (`backlog.md:210`). D2 (reporter US4, étiquettes, P3) : A) Keep, décidé automatiquement : une colonne, un choix à l'ajout et une légende ; coût marginal, demandé par le backlog.
- **Complexité** [estimé] : 1 module nouveau (`visits.py`), 3 modèles (`Visit`, `VisitSignature`, `StockPhrase`), 1 migration, 1 script (`signature.js`), 1 vue de pages nouvelle (`views_phrases.py`), environ 4 gabarits nouveaux et 12 fichiers retouchés : seuil franchi (8 fichiers, 2 classes) → D3.
- **D3 — structure** (question `plan-eng-review-structure`, préférence `AUTO_DECIDE`) : A) Original arrangement (recommended) — `visits.py` (règles de preuve : récapitulatif, empreinte, traits, image ; aucune écriture), `fieldwork.record_visit` (la transaction), `corrections` (marque), `views_phrases.py` (pages de la Direction). B) Smaller arrangement — tout dans `fieldwork.py` (déjà 716 lignes) et les vues existantes : deux fichiers de moins, règles de preuve et écritures du terrain mêlées. Note: options differ in kind, not coverage — no completeness score. Pending remedies not decided here: R1–R10. Auto-decided structure → A) Original arrangement.
- **Recherche** (Aside indisponible, `NEEDS_ASIDE` ; WebSearch, contenu non fiable, cité) :
  - zone de signature [Layer 1 + Layer 2] : mettre la zone à l'échelle de `devicePixelRatio` ; changer la taille d'un `canvas` l'efface (garder les traits et les redessiner) ; hauteur fixée en CSS, sinon la zone rétrécit à chaque redimensionnement ; `touch-action: none` ; sur iOS, la fonction Scribble peut avaler des événements de pointeur ([signature_pad README](https://github.com/szimek/signature_pad/blob/master/README.md), [MDN Pointer Events](https://developer.mozilla.org/en-US/docs/Web/API/Pointer_events/Using_Pointer_Events), [Tabler](https://docs.tabler.io/ui/plugins/signature)). Conforme au plan (traits normalisés redessinés, `aspect-ratio`) ; iOS → constat A3.
  - lignes en ajout seul [Layer 1] : `save()`/`delete()` ne couvrent pas `QuerySet.update()`, `bulk_update()` ni `QuerySet.delete()` : un QuerySet propre les refuse ; la garantie forte est dans la base (déclencheur ou `REVOKE UPDATE, DELETE`) ([django-pgtrigger](https://django-pgtrigger.readthedocs.io/en/4.8.0/cookbook/), [wefa audit](https://n-side-dev.github.io/wefa/django/api/nside_wefa.audit.immutability.html), [django-moo](https://django-moo.readthedocs.io/en/latest/generated/moo.core.models.acl.AppendOnlyQuerySet.html)). Déclencheur exclu par D-071 (`RunSQL`) → constat A2 et TODO D14.
  - preuve d'une signature [Layer 2] : garder les traits (vecteurs) et en tirer l'image, avec date, heure et une empreinte ; une image seule est une preuve faible ([Scriptel](https://scriptel.com/datasheets/Scriptel_Understanding_Biometrics_and_Electronic_Signature_Capture.pdf), [jSignature](https://app.unpkg.com/jsignature@2.1.3/files/README.md), [Fenwick](https://www.fenwick.com/insights/publications/using-e-signatures-in-court-the-value-of-an-audit-trail)). Conforme au plan (traits gardés, image dessinée par le serveur) ; empreintes → constat A2.
- **TODOS** : pas de `TODOS.md` ; le suivi est `docs/plans/backlog.md` (ligne d'état du lot) et la section « Suites » de la spec.
- **Distribution** : aucun nouvel artefact ; même image.

**Reality rows**

| premise | claim | file:line receipt | verdict |
|---|---|---|---|
| P1 | Chaque requête est une transaction, sauf les vues marquées (photos, fin) | `config/settings.py:125` ; `apps/interventions/views_field.py:465` | vrai |
| P2 | CSP : images `'self'` et `data:` seulement | `apps/core/middleware.py:6` | vrai |
| P3 | Aucun accès au micro (`microphone=()`) | `apps/core/middleware.py:15` | vrai |
| P4 | Écritures du terrain : verrou, jeton déjà reçu, intervention ouverte | `apps/interventions/fieldwork.py:151-157` | vrai |
| P5 | Empreinte SHA-256 réutilisable | `apps/interventions/fieldwork.py:107-109` | vrai |
| P6 | Photo de « À poursuivre » décodée hors transaction puis tout revérifié | `apps/interventions/fieldwork.py:630-650` | vrai |
| P7 | Statuts ouverts au terrain : « Planifiée », « En cours » | `apps/interventions/models.py:47` | vrai |
| P8 | Une correction du bureau crée une ligne et retire l'ancienne | `apps/interventions/corrections.py:168-178`, `:222-226` | vrai |
| P9 | Le terrain retire ses lignes tant que l'intervention est ouverte | `apps/interventions/fieldwork.py:342-359`, `:400-416` | vrai |
| P10 | `RunSQL` compté comme destructif ; champ obligatoire sans `db_default` refusé ; contraintes admises | `apps/core/migration_safety.py:15-23`, `:87-92`, `:100` | vrai |
| P11 | `planning.headline` existe et `planning` importe `models` | `apps/interventions/planning.py:473`, `:30` | vrai |
| P12 | Politique « direction » disponible | `apps/core/policies.py:19` | vrai |
| P13 | Cellules d'export neutralisées (`=`, `+`, `-`, `@`) | `apps/exports/spreadsheet.py:26`, `:49` | vrai |
| P14 | Fichiers servis `no-store`, `nosniff` | `apps/interventions/views_attachments.py:62-64` | vrai |
| P15 | Compte rendu : 10 000 caractères au plus | `apps/interventions/fieldwork.py:54` | vrai |
| P16 | Le PDF ne lit que `pdf.Report` (aucune place pour prix ou motif) | `apps/exports/report.py:1-9`, `:169` | vrai |

unverified=0

```text
REALITY: premise-table pass 16 premises with receipts, unverified=0 apps/interventions/fieldwork.py:151
REALITY: already-done pass no commit on origin/main since 2026-12-17 implements passages or signatures (fetched 2026-12-18; only look B2 and programme docs) apps/interventions/fieldwork.py:582
REALITY: surface-check pass existing routes, policies and helpers verified (apps/interventions/urls_field.py:27, config/urls.py:12); new routes (terminer, fin en renvoi, image de signature, phrases types, étiquettes) declared in specs/003-bon-de-travail-signe/contracts/routes.md:7 and added to the access inventory
REALITY: binding-decisions pass D-092 to D-094 honored (objet 80, bon signé à chaque passage, phrases types sans IA), D-039 (texte), D-044 (fin du bureau sans passage), D-055 (PDF léger), D-065 (décodage), D-071 (migration) docs/project/decisions.md:107
REALITY: numbers pass 80, 100, 300, 200, 100 active from the spec (specs/003-bon-de-travail-signe/spec.md:136-163); 100 KB and 3 MB from FR-028 and SC-004 (specs/003-bon-de-travail-signe/spec.md:178-204); 2 s slow 4G cited D-042 [re-measure before gate]; stroke caps 100000 chars, 100 strokes, 5000 points, 10 points, length 100, image 500x200 [estimated] specs/003-bon-de-travail-signe/plan.md:67
REALITY: deferred-asks pass backlog F1 asks all covered (objet, écran, phrases, étiquettes, récapitulatif, signature et mentions, PDF, Paramètres) docs/plans/backlog.md:210
REALITY: pr-count pass no ship-policy file, one PR (phone screens fitted after C2, R18) specs/003-bon-de-travail-signe/plan.md:109
```

**Scope record** : feature answers: D2 → A) Keep (auto-decided) ; structure: A + D3 (auto-decided) ; accepted scope: US1 à US5, FR-001 à FR-034 ; pending remedies: none (R1–R10 décidés ci-dessous).

**Constats du Scope Challenge** : aucun (« No issues found ») ; faits rappelés sans changement de comportement :

- F1 Ordre : la PR 28 (T1) attend sa CI avec la fusion automatique ; la PR 30 (look C1) retouche la fiche, la liste, la demande et le planning du bureau ; la partie C2 (téléphone) n'est pas commencée sur `main`. Écrans du bureau après la fusion de `main` (T1) et de C1 ; écrans du téléphone après celle de C2.
- F2 Chaque route nouvelle doit être déclarée dans l'inventaire (`tests/test_access_inventory.py`), sinon la CI échoue.

Résultat : scope accepted as-is.

### 1. Architecture

Deux formes comparées pour `visits.py` (surface nouvelle appelée par `fieldwork`, `corrections`, les vues et `exports`) :

- **A (retenue)** : module de règles sans écriture : `build_summary(intervention) -> (Summary, covered)`, `Summary.from_json(data)`, `fingerprint(summary)`, `parse_strokes(text) -> Strokes`, `render(strokes) -> bytes`. Écritures dans `fieldwork.record_visit` seulement (seul endroit qui crée un passage ; la marque de correction se calcule à la lecture, R13).
- **B** : « modèle épais » : `Visit.record(...)` fait tout (statut compris), `Visit.summary_for(intervention)`, image dans `VisitSignature`.
- Choix A : B déplacerait dans le modèle l'ordre « verrou, jeton, ouverte, statut, journal » que `fieldwork` possède déjà (deux propriétaires des écritures du terrain) ; A cache les règles de preuve derrière cinq fonctions et laisse une seule fin au terrain. Signaux d'alerte sur A : (2) fuite d'information : le JSON du récapitulatif lu par trois consommateurs → R8 ; (6) deux façons de terminer : les fins de la V1 deviennent privées (plan) ; (8) liste tenue à la main : choix (issue, preuve, étiquette) en `TextChoices`, contraintes de la base dérivées de leurs `values`.

Constats :

- A1 [INFORMATIONAL] (confidence: 8/10) `specs/003-bon-de-travail-signe/plan.md:58` — « les photos actives visibles par le terrain sans passage rejoignent le nouveau » : la photo du motif, ajoutée dans la même transaction, serait couverte sans être comptée dans le récapitulatif signé. → R1 (D4).
- A2 [INFORMATIONAL] (confidence: 7/10) `specs/003-bon-de-travail-signe/plan.md:61` — garde dans l'application seulement : le rôle de la base peut encore modifier un passage (comme le journal, TM-005) ; rien ne permet de voir qu'un passage a été changé. → R2 (D5) et TODO D14.
- A3 [INFORMATIONAL] (confidence: 7/10) `specs/003-bon-de-travail-signe/plan.md:66` — iOS : sans écouteurs tactiles non passifs, la page peut défiler ou zoomer pendant la signature et des points se perdent (Scribble). → R3 (D6).
- A4 [INFORMATIONAL] (confidence: 8/10) `specs/003-bon-de-travail-signe/plan.md:67` — lecture des traits : en Python, `True` est un entier ; un JSON très imbriqué lève `RecursionError` ; la borne de taille doit précéder la lecture. → R4 (D7).
- A5 [INFORMATIONAL] (confidence: 8/10) `specs/003-bon-de-travail-signe/plan.md:11` — aucune section sur la mise en ligne et le retour arrière (D-071, D-078). → R5 (D8), section « Rollout » ci-dessus.

Dispositions : A1 accepté (R1, D4) ; A2 accepté (R2, D5 ; base en ajout seul : TODO D14) ; A3 accepté (R3, D6) ; A4 accepté (R4, D7) ; A5 accepté (R5, D8).

### 2. Code quality

- C1 [INFORMATIONAL] (confidence: 8/10) `specs/003-bon-de-travail-signe/plan.md:51` — deux règles pour « le début de la description » : `planning.headline` (première phrase de la première ligne, coupée au mot, `planning.py:473`) et la règle du plan (première ligne) ; `models` ne peut pas importer `planning` (`planning.py:30`). → R6 (D9).
- C2 [INFORMATIONAL] (confidence: 7/10) `apps/exports/pdf.py:142` — `_text` ne retire que les caractères de contrôle : un emoji de l'objet (cas limite de la spec) sort en carré vide avec DejaVu. → R7 (D10).
- C3 [INFORMATIONAL] (confidence: 7/10) `specs/003-bon-de-travail-signe/plan.md:72` — le JSON du récapitulatif serait lu par l'écran du téléphone, la fiche du bureau et les tests, chacun à sa façon. → R8 (D11).

Dispositions : C1 accepté (R6, D9) ; C2 accepté (R7, D10) ; C3 accepté (R8, D11).

### 3. Tests

Cadre : pytest + pytest-django (PostgreSQL éphémère), Playwright pour les E2E (`pyproject.toml`, `tests/e2e/`).

```text
CODE PATHS                                              USER FLOWS
[+] visits.py                                           [+] Fin du passage (téléphone, 390 × 844)
  ├── build_summary / Summary.from_json                   ├── [GAP] [→E2E] (browser) Signature au doigt + nom → « Terminée »
  │   ├── [GAP] heures, totaux, matériel, photos, texte    ├── [GAP] [→E2E] (browser) « Client absent » + remarque
  │   ├── [GAP] passage vide (« aucune heure saisie »)     ├── [GAP] [→E2E] (browser) « Refus de signer »
  │   └── [GAP] rien du bureau (prix, motif, coordonnées)  ├── [GAP] [→E2E] (browser) envoi coupé puis renvoyé : un passage
  ├── parse_strokes                                       ├── [GAP] [→E2E] (browser) zone redimensionnée : traits gardés
  │   └── [GAP] table : valide, trop court, trop de points,├── [GAP] [→E2E] (browser) sans script : mentions possibles
  │       hors cadre, booléens, imbriqué, pas du JSON     ├── [GAP] [→E2E] (browser) envoi refusé : zone vivante, traits redessinés (R12)
  │                                                        └── [GAP] [→E2E] (browser) « 4G lente » < 2 s, axe sans violation
  └── render → PNG ≤ 100 Ko, déterministe [GAP]           [+] Bureau
[+] fieldwork.record_visit                                 ├── [GAP] Fiche : passages dans l'ordre, image, marque
  ├── [GAP] 3 preuves × 2 issues ; preuve manquante ;     ├── [GAP] Image : bureau 200 no-store ; technicien 403 ; autre 404
  │   nom manquant ; trop longs                            ├── [GAP] Phrases types : Direction seulement (403 sinon)
  ├── [GAP] récapitulatif changé → rien, traits effacés    └── [GAP] PDF : section, images, sans remarque ni motif ; < 3 Mo
  ├── [GAP] rejeu du jeton ; collègue a fini ; non affecté [+] Terrain (autres)
  ├── [GAP] photo du motif : hors couverture (R1)          ├── [GAP] Phrase type en un toucher ; conflit D-039 ; trop longue
  ├── [GAP] échec après la photo : rien, fichier effacé    ├── [GAP] Étiquettes : terrain tant qu'ouverte, bureau toujours
  └── [GAP] journal « visit.record » et empreintes (R2)   └── [GAP] Lignes couvertes : retrait refusé ; photo couverte retirable
[+] Visit / VisitSignature (ajout seul)
  └── [GAP] save, delete, update, bulk_update, delete en masse refusés, sans exception (R13)
[+] corrections et marques calculées (R13, R14)
  └── [GAP] corriger ou retirer une ligne couverte marque ; ajouter : « ajouté après le dernier passage » ; la nouvelle ligne garde le passage
[+] adresses de fin (R11)
  └── [GAP] /fin/ renvoie vers /terminer/ (GET, POST) sans rien enregistrer
[+] Objet et titre
  └── [GAP] 80 caractères, espaces = vide, journal ; titre partout ; colonne d'export neutralisée
[+] Fin de la V1 (contrat de non-régression, R9)
  └── [★★★ TESTED] statuts, démarrages effacés, motifs, photo du motif, rejeu, verrou — tests/interventions/test_fieldwork*.py, test_field_views.py, E2E (à porter sur record_visit)

COVERAGE: 1/34 paths tested (3 %)  |  Code paths: 1/18  |  User flows: 0/16
QUALITY: ★★★:1  |  GAPS: 33 (8 E2E)
```

Chaque lacune a sa tâche de test (`tasks.md`). Règle de non-régression : la fin de la V1 change d'entrée (une seule fin, avec preuve) ; ses tests existants sont portés, aucun n'est retiré sans équivalent → R9 (D12).

- T1 [INFORMATIONAL] (confidence: 9/10) `specs/003-bon-de-travail-signe/plan.md:60` — « les fins sans preuve de la V1 deviennent des aides privées » : les tests qui appellent `fieldwork.finish` et `to_continue` doivent garder toutes leurs assertions sur `record_visit`. → R9 (D12).

Dispositions : T1 accepté (R9, D12).

### 4. Performance

- P1 [INFORMATIONAL] (confidence: 7/10) `specs/003-bon-de-travail-signe/plan.md:9` — fiche du bureau : chaque passage lit son auteur et l'auteur de la marque ; sans jointure, deux requêtes par passage. Échelle : quelques passages par intervention [estimé]. → R10 (D13).
- Autres chemins : récapitulatif en 4 requêtes [estimé] ; image servie à part (aucune image dans la page de la fiche) ; traits et image hors de la table des passages (jamais chargés avec la liste) ; PDF : une requête pour les signatures.

Dispositions : P1 accepté (R10, D13).

### Outside voice

Préflight : `CODEX_MODE: not_installed` (Codex absent) ; repli natif : sous-agent Plan en arrière-plan avec une minuterie de cinq minutes. Rapport complet reçu en 4 min 41 s, avant la minuterie (arrêt demandé : la minuterie venait de finir, « not running (status: completed) »). Couverture extérieure : non (repli natif, même famille de modèles).

OUTSIDE VOICE (Claude subagent):

```text
I found 10 problems in plan.md lines 1–140 that the parent review missed. Three are High.

High
1. The same address and the same form fields let a page from the new version end the job
   without proof (plan.md:77, :56, :135). The old end view treats any POST with outcome
   "terminee" or "a_poursuivre" plus a token as a valid V1 end (views_field.py:480-505,
   forms_field.py:282-293). A page loaded from the new version can be posted to the old one
   during a rollback or while both versions run during the progressive replacement: V1 finish,
   no visit, signature dropped silently; the token is stored, so a retry on the new version is
   "already received". Breaks SC-002. Fix: own route for the new screen, old address redirects
   on GET; or rename the outcome field or values.
2. The signature area stops working after any refused send (plan.md:66, :73, :78). End forms
   use hx-boost (end.html:53, :64); htmx-config allowScriptTags:false (base.html:20); HTMX does
   not merge the head. A refused send or a changed summary swaps the body: a component started
   on DOMContentLoaded or by a template <script> is dead. Fix: load signature.js from base.html,
   start it on htmx:load for each area, re-attach the touch listeners; E2E: refused send,
   strokes redrawn, area usable.
3. The correction mark is a mutable column, in conflict with D14 (REVOKE UPDATE, DELETE), and
   there is a simpler design (plan.md:56, :61, :62). Compute it when reading: a visit is
   corrected if a line linked to it has removed_at (corrections retire the old line,
   corrections.py:80-83, :171, :223; the replacement keeps the visit); author from removed_by.
   Visits become insert-only now; one EXISTS query.
Medium
4. Office additions after the last visit are never flagged (plan.md:62): the PDF shows
   "Signé par …" next to totals the customer never saw. Ask the client, or show "ajouté par le
   bureau après le dernier passage" for uncovered lines created after the last visit.
5. The "not yet in a visit" rule does not match FR-005 "depuis la fin du passage précédent"
   (plan.md:58, :72): V1 "À poursuivre" ends before go-live, office ends then reopen, rollback
   ends: the first new visit takes in all earlier work. Decide explicitly; one option: cover
   only lines since the last end.
6. Raw strokes are kept forever for no reader (plan.md:57, :67): more forgery value and personal
   data than the PNG. Keep only the PNG; journal the SHA-256 of the PNG.
7. The tamper check on the summary is fragile (plan.md:56, :61, :73, R2): jsonb reorders keys
   and normalises numbers. Store the exact canonical JSON text in a TextField. Unclear which
   hash R2 keeps; the shown fingerprint excludes outcome and date. Line 61 overstates the
   journal: same database, same role (TM-005).
8. The P1 signature need waits on an unstarted restyle lot (plan.md:107-111). Step 1 makes V1
   ends private while the V1 view calls them (views_field.py:489-503). No fallback if C2 slips:
   ship in the V1 structure and let C2 restyle, or keep the V1 ends public until the screen
   lands.
Low
9. The separate VisitSignature table loses a database rule (plan.md:57): a nullable image column
   on Visit, deferred in lists, allows one CheckConstraint and one fewer immutable model.
10. The fingerprint covers things the customer does not attest (plan.md:50, :72): subject and
    other assignees changed by the office force a re-signature. Show them, hash without them.

Recommendation: revise before implementation because finding 1 can silently record an end
without proof during a rollback (breaking SC-002), and finding 3 builds a mutable column into
the table that D14 is meant to make append-only.
VERDICT: FINDINGS
```

(Texte tenu à la ligne pour le dépôt ; le rapport complet, mot pour mot, est dans la conversation de la session.)

Vérification des affirmations dans le code : 1 vrai (`apps/interventions/views_field.py:480-505`, `apps/interventions/forms_field.py:282`) ; 2 vrai (`apps/core/templates/base.html:20`, `field/end.html:53` ; `field.js` n'écoute qu'au niveau du document) ; 3 vrai (`apps/interventions/corrections.py:80-83` puis création d'une ligne) ; 8 vrai (`views_field.py:489-503`).

**Cross-model tension** — chaque constat passe par la procédure de décision (R11 à R20, menu « Policy or implementation ») :

| Constat | Gravité (avis extérieur) | Décision | Ledger |
|---|---|---|---|
| O1 même adresse, fin sans preuve d'une version à l'autre | High | A) Appliquer : écran sur sa propre adresse `/terminer/` ; `/fin/` renvoie vers elle (GET et POST, rien d'enregistré) | R11 |
| O2 zone morte après un envoi refusé | High | A) Appliquer : `signature.js` chargé par `base.html`, démarré sur `htmx:load` ; E2E envoi refusé | R12 |
| O3 marque de correction en colonne modifiable | High | A) Appliquer : marque calculée à la lecture ; passages en ajout seul strict | R13 |
| O4 ajouts du bureau après le dernier passage | Medium | A) Appliquer : lignes actives sans passage marquées « ajouté après le dernier passage » (fiche, PDF) | R14 |
| O5 règle de couverture et FR-005 | Medium | B) Garder la règle ; FR-005 précisée | R15 |
| O6 traits gardés sans lecteur | Medium | A) Appliquer : image seule gardée ; empreinte de l'image au journal | R16 |
| O7 empreinte fragile du récapitulatif (jsonb) | Medium | A) Appliquer : texte JSON canonique exact ; empreinte du texte enregistré au journal ; formulation corrigée | R17 |
| O8 dépendance à C2 sans repli | Medium | A) Appliquer : écran sur un gabarit nouveau dans la structure de la V1, ajusté à C2 ensuite ; repli : question à la session principale | R18 |
| O9 table à part pour l'image | Low | B) Garder la table à part | R19 |
| O10 empreinte trop large | Low | A) Appliquer : empreinte de la partie attestée seulement | R20 |

Désaccords restants : O5 (règle de couverture gardée, motif dans R15) et O9 (table gardée, motif dans R19). Accords : O1 à O4, O6 à O8, O10.

### NOT in scope

- Signature électronique qualifiée et vérification d'identité (spec, Assumptions).
- Envoi automatique du rapport par e-mail (FR-011).
- Rapport rédigé par IA et micro dans l'application (B-60, FR-021).
- Table des passages en ajout seul dans la base (`REVOKE` pour le rôle de l'application) : avec D-070, avant la production (TODO D14).
- Photos couvertes verrouillées sur le terrain : le nombre signé ne change pas (TODO D15, écarté).
- Signature à la fin par le bureau (FR-018).

### What already exists

Voir le Scope Challenge : écritures du terrain (`fieldwork`), corrections (`corrections`), empreinte, photo du motif, `headline` (déplacée, R6), `pdf.Report`, cellules d'export, réponse de fichier `no-store`. Rien n'est reconstruit ; `visits.py` est la seule surface nouvelle.

### Diagrams

```text
POST /terminer/ (views_field.visit, hors transaction de la requête ; /fin/ renvoie ici, R11)
  │ formulaire valide ? ── non ──> page revenue : erreurs, saisies et traits (FR-007)
  ▼
fieldwork.record_visit(…, shown)
  │ 1. transaction courte : verrou (404 si non affecté) → jeton reçu ? ── oui ──> REPLAYED
  │      → ouverte ? (sinon message de la V1) → motif (T1) → preuve et traits (visits.parse_strokes)
  │ 2. hors transaction : visits.render (PNG ≤ 100 Ko) ; photo du motif (tour de décodage, D-065)
  │ 3. transaction : tout revérifié → visits.build_summary → empreinte ≠ shown ── oui ──> refus, nouveau récapitulatif
  │      → photo du motif (fichier effacé si la suite échoue) → statut (terminée / à poursuivre),
  │        démarrages effacés → Visit + VisitSignature → couverture par identifiants (R1)
  │      → journal « visit.record » avec empreintes (R2) → jeton
  ▼
« Rapport envoyé au bureau » → fiche du terrain (issue, « Signé par … le … »)

Correction du bureau (corrections.*, verrou, version)
  └─ ligne couverte ? ── oui ──> ancienne ligne retirée (removed_at) ; nouvelle ligne : même passage

Lecture (fiche, PDF) : passage marqué ⇔ EXISTS ligne couverte retirée (R13) ;
                      ligne active sans passage et passage antérieur ⇒ « ajouté après le dernier passage » (R14)
```

Schéma à reprendre en tête de `visits.py` et de `record_visit`.

### Failure modes

| Chemin | Panne réaliste | Test | Traitement | L'utilisateur le voit |
|---|---|---|---|---|
| record_visit | réseau coupé après l'enregistrement | rejeu du jeton | REPLAYED : un seul passage | oui (« déjà enregistré ») |
| record_visit | collègue ou bureau change les heures pendant la signature | empreinte | refus, nouveau récapitulatif, traits effacés | oui |
| record_visit | photo du motif illisible, serveur occupé | ValidationError | page revenue, rien d'enregistré | oui |
| record_visit | erreur après l'ajout de la photo | transaction annulée, fichier effacé | rien d'enregistré | oui (erreur, journal technique) |
| parse_strokes | traits trafiqués ou démesurés | table de cas | refus | oui |
| image du bureau | passage d'une autre intervention, technicien | 404, 403 | refus | oui |
| PDF | image de signature illisible | mention à sa place, avertissement technique | PDF produit | oui |
| page ouverte d'une autre version | envoi croisé pendant le remplacement ou un retour arrière | /fin/ renvoie, /terminer/ inconnue de l'ancienne | rien d'enregistré sans preuve (R11) | oui (renvoi ou erreur) |
| zone de signature | page revenue par hx-boost | démarrage sur htmx:load | zone vivante, traits redessinés (R12) | oui |

0 critical gaps.

### Worktree parallelization strategy

Sequential implementation, no parallelization opportunity : un module principal (`apps/interventions`), et les écrans attendent C1 puis C2.

## Implementation Tasks

Synthesized from this review's findings. Each task derives from a specific finding above. Run with Claude Code or Codex; checkbox as you ship. Repris dans `tasks.md`.

- [ ] **T1 (P1, human: ~1h / CC: ~10min)** — fieldwork — Couvrir les lignes et photos par les identifiants du récapitulatif
  - Surfaced by: Architecture — A1 (photo du motif couverte sans être comptée)
  - Files: `apps/interventions/visits.py`, `apps/interventions/fieldwork.py`, `tests/interventions/test_visits_record.py`
  - Verify: test « photo du motif hors du passage, comptée au suivant »
- [ ] **T2 (P1, human: ~1h / CC: ~10min)** — fieldwork — Journal « visit.record » avec les empreintes du texte du récapitulatif et de l'image (R16, R17)
  - Surfaced by: Architecture — A2
  - Files: `apps/interventions/fieldwork.py`, tests
  - Verify: test du journal (empreintes égales au recalcul)
- [ ] **T3 (P1, human: ~2h / CC: ~15min)** — signature.js — Écouteurs tactiles non passifs dans la zone, `touch-action: none`
  - Surfaced by: Architecture — A3
  - Files: `apps/core/static/core/signature.js`, `site.css`, E2E
  - Verify: E2E au doigt (événements tactiles), page immobile
- [ ] **T4 (P1, human: ~2h / CC: ~10min)** — visits — Lecture stricte des traits
  - Surfaced by: Architecture — A4
  - Files: `apps/interventions/visits.py`, `tests/interventions/test_visits.py`
  - Verify: table de cas (booléens, imbrication, taille avant lecture)
- [ ] **T5 (P2, human: ~30min / CC: ~5min)** — docs — Section « Rollout » et runbook (retour arrière)
  - Surfaced by: Architecture — A5
  - Files: `specs/003-bon-de-travail-signe/plan.md`, `docs/operations/runbook.md`
  - Verify: relecture
- [ ] **T6 (P1, human: ~1h / CC: ~10min)** — interventions — `headline` dans `text.py`, `Intervention.title`, FR-002 alignée
  - Surfaced by: Code quality — C1
  - Files: `apps/interventions/text.py`, `models.py`, `planning.py`, `spec.md`
  - Verify: tests du titre et du tableau de bord
- [ ] **T7 (P2, human: ~1h / CC: ~10min)** — exports — Caractères hors de la police remplacés dans le PDF
  - Surfaced by: Code quality — C2
  - Files: `apps/exports/pdf.py`, `tests/exports/`
  - Verify: test avec un emoji dans l'objet
- [ ] **T8 (P1, human: ~1h / CC: ~10min)** — visits — Lecteur unique `Summary`
  - Surfaced by: Code quality — C3
  - Files: `apps/interventions/visits.py`, gabarits
  - Verify: tests de `Summary.from_json` (version 1, champs manquants refusés)
- [ ] **T9 (P1, human: ~3h / CC: ~20min)** — tests — Contrat de non-régression de la fin de la V1 porté sur `record_visit`
  - Surfaced by: Tests — T1
  - Files: `tests/interventions/test_fieldwork*.py`, `test_field_views.py`, `tests/e2e/`
  - Verify: mêmes assertions, aucune retirée sans équivalent
- [ ] **T10 (P2, human: ~30min / CC: ~5min)** — fiche — Passages lus avec leurs auteurs en une requête
  - Surfaced by: Performance — P1
  - Files: vue de la fiche, `tests/interventions/`
  - Verify: test du nombre de requêtes
- [ ] **T11 (P1, human: ~1h / CC: ~10min)** — terrain — Écran sur `/terminer/` ; `/fin/` renvoie vers lui sans rien enregistrer
  - Surfaced by: Outside voice — O1 (fin sans preuve d'une version à l'autre)
  - Files: `apps/interventions/urls_field.py`, `views_field.py`, `tests/interventions/test_field_views.py`, `tests/test_access_inventory.py`
  - Verify: POST de la V1 sur `/fin/` : aucun passage, aucun statut changé, jeton non enregistré, renvoi
- [ ] **T12 (P1, human: ~2h / CC: ~15min)** — signature.js — Chargé par `base.html`, démarré sur `htmx:load` pour chaque zone
  - Surfaced by: Outside voice — O2 (zone morte après un envoi refusé)
  - Files: `apps/core/templates/base.html`, `apps/core/static/core/signature.js`, `tests/e2e/test_signed_report.py`
  - Verify: E2E : envoi refusé, traits redessinés, nouveau tracé possible
- [ ] **T13 (P1, human: ~2h / CC: ~15min)** — visits — Marque de correction calculée ; passages en ajout seul sans exception
  - Surfaced by: Outside voice — O3 (colonne modifiable contraire à D14)
  - Files: `apps/interventions/models.py`, `visits.py`, `corrections.py`, tests
  - Verify: correction et retrait d'une ligne couverte : marque, date et auteur ; aucune requête UPDATE sur les passages
- [ ] **T14 (P2, human: ~1h / CC: ~10min)** — fiche et PDF — Lignes « ajouté après le dernier passage »
  - Surfaced by: Outside voice — O4 (ajouts du bureau après le dernier passage)
  - Files: vue de la fiche, `apps/exports/report.py`, tests
  - Verify: ligne ajoutée par le bureau après un passage « Terminée » : marquée sur la fiche et dans le PDF
- [ ] **T15 (P2, human: ~15min / CC: ~5min)** — spec — FR-005 précisée (règle de couverture gardée)
  - Surfaced by: Outside voice — O5
  - Files: `specs/003-bon-de-travail-signe/spec.md`
  - Verify: relecture ; test « premier passage après une fin de la V1 : tout le travail non couvert, jour par jour »
- [ ] **T16 (P1, human: ~30min / CC: ~5min)** — visits — Image seule gardée ; empreinte de l'image au journal
  - Surfaced by: Outside voice — O6 (traits gardés sans lecteur)
  - Files: `apps/interventions/models.py`, `fieldwork.py`, tests
  - Verify: aucune colonne de traits ; empreinte du journal égale au SHA-256 de l'image enregistrée
- [ ] **T17 (P1, human: ~1h / CC: ~10min)** — visits — Récapitulatif enregistré en texte JSON canonique exact
  - Surfaced by: Outside voice — O7 (jsonb réordonne les clés)
  - Files: `apps/interventions/models.py`, `visits.py`, tests
  - Verify: SHA-256 du texte enregistré égal à l'empreinte du journal ; relu par `Summary.from_json`
- [ ] **T18 (P2, human: ~30min / CC: ~5min)** — terrain — Gabarit nouveau `field/visit.html` dans la structure de la V1, ajusté après C2
  - Surfaced by: Outside voice — O8 (dépendance à C2 sans repli)
  - Files: `apps/interventions/templates/interventions/field/visit.html`
  - Verify: E2E sur le gabarit de la V1 ; planches après C2
- [ ] **T19 (P2, human: ~30min / CC: ~5min)** — visits — Empreinte de la partie attestée seulement
  - Surfaced by: Outside voice — O10 (objet et affectations dans l'empreinte)
  - Files: `apps/interventions/visits.py`, tests
  - Verify: objet changé pendant la signature : passage enregistré ; heures changées : refus

## Decision ledger

Chaque décision ci-dessous : auto-decision authorized by the lot's instruction (« JP's standing goal: the whole app… built autonomously ; ask JP only about payments, his accounts, secrets, costs or legal matters ») et la pratique du lot T2, préférence `AUTO_DECIDE` pour la structure. Aucune question n'a été envoyée.

### R1: Couverture par identifiants
Finding: A1, INFORMATIONAL, confidence 8/10, plan.md:58, reviewer Claude
Plan baseline: proposition d'origine (plan.md:58) : tout ce qui est sans passage à l'enregistrement rejoint le nouveau
Runtime evidence: unknown (code à écrire) ; la photo du motif est ajoutée dans la même transaction (`fieldwork.py:662-666` pour la V1)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R1 couverture | tout ce qui est sans passage, pending | exactement les identifiants du récapitulatif montré ; photo du motif hors du passage (comptée au suivant) ; test | inchangé |
Question D4:
D4 — Ce que couvre un passage (plan.md:58) <gstack-qid:plan-eng-review-arch-finding>. Project/branch/task: Fildeau, branche f1-bon-de-travail-signe, lot F1. ELI10 : le passage relie les heures, le matériel et les photos que le client a vus. La photo du motif est ajoutée au moment de l'envoi : le client ne l'a pas vue ; si elle est reliée quand même, le passage couvre une photo de plus que ce qu'il dit. Recommendation: A because ce que le passage couvre doit être exactement ce que le client a signé.
Header: Couverture
Options:
A) Par identifiants (recommended)
Les lignes et photos du récapitulatif, et elles seules ; effort CC ~5 min ; aucun risque ; entretien nul. Completeness: 10/10.
B) Tout ce qui est sans passage
Plus court ; la photo du motif est couverte sans être comptée. Completeness: 7/10.

State: approved
Actual answer: A) Par identifiants — auto-decision (consigne du lot), 18.12.2026
Accepted scope: `build_summary` rend aussi les identifiants couverts ; `record_visit` ne relie qu'eux ; photo du motif ajoutée après, sans passage ; test (T1)
History: —

### R2: Empreintes au journal
Finding: A2, INFORMATIONAL, confidence 7/10, plan.md:61, reviewer Claude
Plan baseline: proposition d'origine : garde dans l'application, aucune trace d'intégrité
Runtime evidence: le rôle de l'application peut modifier toute table (TM-005, D-070)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R2 trace | aucune, pending | journal « visit.record » : issue, preuve, SHA-256 du récapitulatif JSON et des traits ; test | inchangé |
Question D5:
D5 — Voir si un passage a été changé (plan.md:61) <gstack-qid:plan-eng-review-arch-finding>. ELI10 : l'application refuse de modifier un passage, mais quelqu'un qui écrit directement dans la base le pourrait. Noter l'empreinte du récapitulatif et des traits dans le journal, une autre table, permet de voir un changement : il faudrait modifier les deux. Recommendation: A because c'est une ligne de journal de plus, sans dépendance.
Header: Empreintes
Options:
A) Empreintes au journal (recommended)
SHA-256 du récapitulatif et des traits dans l'entrée « visit.record » ; effort CC ~5 min ; aucun risque ; entretien nul. Completeness: 10/10.
B) Rien de plus
Garde de l'application seule. Completeness: 7/10.

State: approved
Actual answer: A) Empreintes au journal — auto-decision (consigne du lot), 18.12.2026
Accepted scope: entrée « visit.record » avec issue, preuve et deux empreintes (sans nom ni remarque) ; test de concordance (T2)
History: 18.12.2026, après l'avis extérieur : empreintes du texte JSON enregistré et de l'image PNG au lieu des traits (R16, R17) ; portée limitée à un changement d'une seule table (formulation corrigée, R17).

### R3: Signature sur iOS
Finding: A3, INFORMATIONAL, confidence 7/10, plan.md:66, reviewer Claude
Plan baseline: proposition d'origine : événements de pointeur et `touch-action: none`
Runtime evidence: unknown (iOS à la recette) ; recherche : Scribble et défilement (signature_pad)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R3 iOS | pointeurs seuls, pending | pointeurs + écouteurs `touchstart`/`touchmove` non passifs qui empêchent le défilement dans la zone ; E2E tactile | inchangé |
Question D6:
D6 — Signer sur un iPhone sans que la page bouge (plan.md:66) <gstack-qid:plan-eng-review-arch-finding>. ELI10 : sur iPhone, un doigt dans la zone peut faire défiler la page et certains points se perdent. Bloquer le défilement seulement dans la zone règle cela. Recommendation: A because les techniciens signent surtout sur iPhone.
Header: iOS
Options:
A) Bloquer dans la zone (recommended)
Écouteurs tactiles non passifs limités à la zone ; effort CC ~10 min ; risque faible ; entretien faible. Completeness: 10/10.
B) Pointeurs seuls
Plus court ; pertes possibles sur iOS. Completeness: 6/10.

State: approved
Actual answer: A) Bloquer dans la zone — auto-decision (consigne du lot), 18.12.2026
Accepted scope: `touchstart`/`touchmove` avec `preventDefault` dans la zone seulement ; E2E tactile ; vrai iPhone à la recette (lot R) (T3)
History: —

### R4: Lecture stricte des traits
Finding: A4, INFORMATIONAL, confidence 8/10, plan.md:67, reviewer Claude
Plan baseline: proposition d'origine : JSON borné, entiers dans le cadre
Runtime evidence: Python : `isinstance(True, int)` est vrai ; `json.loads` d'un tableau très imbriqué lève `RecursionError`
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R4 lecture | bornes seules, pending | taille vérifiée avant `json.loads` ; `RecursionError` et `ValueError` → refus ; types exacts (`type(v) is int`) ; table de cas | inchangé |
Question D7:
D7 — Lire les traits envoyés par le téléphone (plan.md:67) <gstack-qid:plan-eng-review-arch-finding>. ELI10 : les traits viennent du téléphone et peuvent être trafiqués. La lecture doit refuser proprement tout ce qui n'est pas une liste de points entiers, sans erreur du serveur. Recommendation: A because c'est une entrée non fiable.
Header: Traits
Options:
A) Lecture stricte (recommended)
Bornes, types exacts, erreurs attrapées, table de tests ; effort CC ~10 min ; aucun risque. Completeness: 10/10.
B) Lecture simple
Erreur 500 possible sur une entrée trafiquée. Completeness: 6/10.

State: approved
Actual answer: A) Lecture stricte — auto-decision (consigne du lot), 18.12.2026
Accepted scope: `visits.parse_strokes` strict, table de cas (T4)
History: —

### R5: Retour arrière
Finding: A5, INFORMATIONAL, confidence 8/10, plan.md:11, reviewer Claude
Plan baseline: proposition d'origine : aucune section
Runtime evidence: la version précédente ignore les tables nouvelles (migration additive)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R5 retour arrière | non décrit, pending | section « Rollout » : comportement de l'ancienne version, aucune perte ; runbook | inchangé |
Question D8:
D8 — Que se passe-t-il en cas de retour à la version précédente (plan.md:11) <gstack-qid:plan-eng-review-arch-finding>. ELI10 : si le bureau revient à la version d'avant, elle ne connaît pas la signature : on peut de nouveau terminer sans signer, et ses corrections ne marquent pas les passages. Rien n'est perdu. Il faut l'écrire. Recommendation: A because l'exploitation doit le savoir avant d'appuyer sur le bouton.
Header: Retour arrière
Options:
A) Décrire (recommended)
Section du plan et ligne du runbook ; effort CC ~5 min. Completeness: 10/10.
B) Rien
Comportement découvert le jour du retour arrière. Completeness: 5/10.

State: approved
Actual answer: A) Décrire — auto-decision (consigne du lot), 18.12.2026
Accepted scope: section « Rollout » (faite), ligne du runbook (T5)
History: —

### R6: Règle du titre
Finding: C1, INFORMATIONAL, confidence 8/10, plan.md:51, reviewer Claude
Plan baseline: proposition d'origine : première ligne coupée à 80 (règle nouvelle)
Runtime evidence: `planning.headline` (`planning.py:473`) sert déjà au tableau de bord ; `planning` importe `models` (`planning.py:30`)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R6 titre | deux règles, pending | `headline` déplacée dans `apps/interventions/text.py` ; `title` = objet ou `headline(description, 80)` ; tableau de bord sur `title` ; FR-002 alignée ; tests | règle « première ligne » à part |
Question D9:
D9 — Une seule règle pour titrer une intervention sans objet (plan.md:51) <gstack-qid:plan-eng-review-code-quality-finding>. ELI10 : le tableau de bord titre déjà par le début de la description (première phrase, coupée au mot). Une deuxième règle donnerait deux titres différents à la même intervention. Recommendation: A because une règle, un endroit.
Header: Titre
Options:
A) Règle commune (recommended)
Aide déplacée, titre partout ; effort CC ~10 min ; risque faible (tests du tableau de bord). Completeness: 10/10.
B) Deux règles
Titres différents selon l'écran. Completeness: 6/10.

State: approved
Actual answer: A) Règle commune — auto-decision (consigne du lot), 18.12.2026
Accepted scope: `text.headline`, `Intervention.title`, FR-002 : « la première phrase de la première ligne de la description, coupée à 80 caractères au dernier mot entier » (T6)
History: —

### R7: Caractères que le PDF ne sait pas écrire
Finding: C2, INFORMATIONAL, confidence 7/10, pdf.py:142, reviewer Claude
Plan baseline: proposition d'origine : rien
Runtime evidence: police DejaVu (`pdf.py:37-39`) sans emoji
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R7 glyphes | carré vide, pending | `_text` remplace par « ? » tout caractère absent de la police ; test | inchangé |
Question D10:
D10 — Un emoji dans l'objet (pdf.py:142) <gstack-qid:plan-eng-review-code-quality-finding>. ELI10 : la police du rapport ne sait pas dessiner les emoji ; ils sortiraient en carrés vides. La spec demande de les remplacer proprement. Recommendation: A because c'est un cas limite écrit dans la spec.
Header: Glyphes
Options:
A) Remplacer (recommended)
Contrôle par la table de la police ; effort CC ~10 min. Completeness: 10/10.
B) Laisser
Carrés vides. Completeness: 5/10.

State: approved
Actual answer: A) Remplacer — auto-decision (consigne du lot), 18.12.2026
Accepted scope: `pdf._text` remplace les caractères absents de la police ; test (T7)
History: —

### R8: Lecteur unique du récapitulatif
Finding: C3, INFORMATIONAL, confidence 7/10, plan.md:72, reviewer Claude
Plan baseline: proposition d'origine : JSON versionné
Runtime evidence: unknown (code à écrire)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R8 lecture | chaque consommateur lit le JSON, pending | `visits.Summary` (dataclass) seul lecteur et seul producteur ; version refusée si inconnue ; tests | inchangé |
Question D11:
D11 — Qui lit le récapitulatif enregistré (plan.md:72) <gstack-qid:plan-eng-review-code-quality-finding>. ELI10 : le récapitulatif est rangé en un bloc ; si chaque écran le lit à sa façon, un changement de forme en casse un sans bruit. Un seul lecteur évite cela. Recommendation: A because une représentation, un propriétaire.
Header: Lecteur
Options:
A) Lecteur unique (recommended)
Dataclass et tests ; effort CC ~10 min. Completeness: 10/10.
B) Lecture libre
Plus court ; dérive possible. Completeness: 6/10.

State: approved
Actual answer: A) Lecteur unique — auto-decision (consigne du lot), 18.12.2026
Accepted scope: `Summary.to_json` / `Summary.from_json` (version 1) ; gabarits et PDF passent par lui (T8)
History: —

### R9: Contrat de non-régression de la fin de la V1
Finding: T1, INFORMATIONAL, confidence 9/10, plan.md:60, reviewer Claude
Plan baseline: proposition d'origine : fins de la V1 privées
Runtime evidence: tests existants de `finish` et `to_continue` (`tests/interventions/`, E2E)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R9 non-régression | non décrit, pending | toutes les assertions de la fin de la V1 portées sur `record_visit` (statut, démarrages, motifs T1, photo du motif D-065, journal, rejeu, message de verrou, 404) ; aucune retirée sans équivalent | tests nouveaux seulement |
Question D12:
D12 — Garder tout ce que la fin de la V1 garantit (plan.md:60) <gstack-qid:plan-eng-review-test-regression>. ELI10 : la fin du passage change d'entrée ; tout ce qu'elle faisait doit continuer (statut, motif, photo, journal, double envoi). Les tests existants le prouvent : ils doivent passer sur la nouvelle entrée. Recommendation: A because c'est la règle de non-régression.
Header: Non-régression
Options:
A) Contrat complet (recommended)
Tests portés un à un ; effort CC ~20 min. Completeness: 10/10.
B) Nouveaux tests seulement
Des garanties de la V1 peuvent se perdre. Completeness: 5/10.

State: approved
Actual answer: A) Contrat complet — auto-decision (consigne du lot), 18.12.2026
Accepted scope: tests de la fin de la V1 portés sur `record_visit`, liste des correspondances dans `tasks.md` (T9)
History: —

### R10: Fiche en nombre fixe de requêtes
Finding: P1, INFORMATIONAL, confidence 7/10, plan.md:9, reviewer Claude
Plan baseline: proposition d'origine : rien
Runtime evidence: unknown (code à écrire)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R10 requêtes | non borné, pending | `select_related` des auteurs ; test du nombre de requêtes avec 1 et 3 passages | inchangé |
Question D13:
D13 — Lire les passages de la fiche (plan.md:9) <gstack-qid:plan-eng-review-perf-finding>. ELI10 : sans jointure, chaque passage ajoute deux lectures de la base. Recommendation: A because le test l'empêche de revenir.
Header: Requêtes
Options:
A) Jointure et test (recommended)
Effort CC ~5 min. Completeness: 10/10.
B) Rien
Deux requêtes par passage. Completeness: 7/10.

State: approved
Actual answer: A) Jointure et test — auto-decision (consigne du lot), 18.12.2026
Accepted scope: jointure et test du nombre de requêtes (T10)
History: —

Les décisions R11 à R20 viennent de l'avis extérieur (Cross-model tension, menu « Policy or implementation » : A) Apply this change ; B) Keep this row's current value ; C) Investigate before choosing ; D) Defer this proposed change only ; C et D sont des options de procédure, sans note de complétude). Reviewer : Claude subagent (repli natif), affirmations vérifiées dans le code par la revue principale.

### R11: Adresse propre de l'écran de fin
Finding: O1, High (avis extérieur), plan.md:77, reviewer Claude subagent ; vérifié `apps/interventions/views_field.py:480-505`, `apps/interventions/forms_field.py:282`
Plan baseline: même adresse `/fin/` et mêmes valeurs d'issue que la V1
Runtime evidence: la vue de la V1 termine sur tout POST portant `outcome` et `token`
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R11 adresse | `/fin/` partagée, pending | `/terminer/` ; `/fin/` renvoie (GET, POST) sans rien enregistrer ; tests | `/fin/` partagée |
Question D16:
D16 — Empêcher une fin sans preuve d'une version à l'autre (plan.md:77) <gstack-qid:plan-eng-review-outside-voice-finding>. ELI10 : pendant une mise en ligne ou un retour arrière, deux versions servent un moment ; une page de l'une envoyée à l'autre ne doit jamais terminer sans preuve. Une adresse nouvelle pour l'écran nouveau l'empêche : l'ancienne version ne la connaît pas, et la nouvelle refuse l'ancienne forme. Recommendation: A because SC-002 (aucune fin sans preuve) doit tenir aussi pendant les mises en ligne.
Header: Adresse
Options:
A) Apply this change (recommended)
Adresse nouvelle, renvoi de l'ancienne ; effort CC ~10 min ; risque faible. Completeness: 10/10.
B) Keep this row's current value
Une fin sans preuve reste possible pendant un remplacement ou un retour arrière. Completeness: 5/10.
C) Investigate before choosing
D) Defer this proposed change only

State: approved
Actual answer: A) Apply this change — auto-decision (consigne du lot), 18.12.2026
Accepted scope: `field:visit` `/terminer/` ; `field:end` `/fin/` renvoie vers lui sans rien enregistrer ; tests ; Rollout mis à jour (T11)
History: —

### R12: Démarrage de la zone de signature
Finding: O2, High (avis extérieur), plan.md:66, reviewer Claude subagent ; vérifié `apps/core/templates/base.html:20`, `apps/interventions/templates/interventions/field/end.html:53`
Plan baseline: composant sans mode de démarrage décrit
Runtime evidence: hx-boost remplace le corps ; `allowScriptTags` faux ; `field.js` n'écoute qu'au niveau du document
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R12 démarrage | non décrit, pending | chargé par `base.html`, démarré sur `htmx:load` par zone ; E2E envoi refusé | non décrit |
Question D17:
D17 — Garder la zone vivante après un envoi refusé (plan.md:66) <gstack-qid:plan-eng-review-outside-voice-finding>. ELI10 : quand l'envoi est refusé, la page revient sans recharger ses scripts ; la zone doit se remettre en route d'elle-même et redessiner la signature. Recommendation: A because c'est le chemin de reprise de FR-007.
Header: Démarrage
Options:
A) Apply this change (recommended)
Démarrage sur `htmx:load` et test E2E ; effort CC ~10 min. Completeness: 10/10.
B) Keep this row's current value
Zone morte après un refus possible. Completeness: 4/10.
C) Investigate before choosing
D) Defer this proposed change only

State: approved
Actual answer: A) Apply this change — auto-decision (consigne du lot), 18.12.2026
Accepted scope: `signature.js` chargé par `base.html`, démarrage par zone sur `htmx:load`, écouteurs rattachés à chaque démarrage ; E2E envoi refusé (T12)
History: —

### R13: Marque de correction calculée
Finding: O3, High (avis extérieur), plan.md:61-62, reviewer Claude subagent ; vérifié `apps/interventions/corrections.py:80-83`
Plan baseline: colonnes `corrected_at`, `corrected_by` posées par `mark_corrected`
Runtime evidence: les corrections retirent l'ancienne ligne (`removed_at`, `removed_by`) ; le terrain ne peut plus retirer une ligne couverte
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R13 marque | colonnes modifiables, pending | calculée à la lecture (`EXISTS` ligne couverte retirée) ; ajout seul strict | colonnes |
Question D18:
D18 — Marquer un passage corrigé sans jamais le modifier (plan.md:62) <gstack-qid:plan-eng-review-outside-voice-finding>. ELI10 : au lieu d'écrire une marque dans le passage, on la déduit des lignes : si une ligne signée a été retirée par le bureau, le passage est « corrigé ». Le passage n'est alors jamais modifié, et la base pourra l'interdire plus tard sans exception. Recommendation: A because c'est plus simple et compatible avec D14.
Header: Marque
Options:
A) Apply this change (recommended)
Une sous-requête, moins de code ; effort CC ~10 min. Completeness: 10/10.
B) Keep this row's current value
Exception d'écriture à garder, conflit avec D14. Completeness: 7/10.
C) Investigate before choosing
D) Defer this proposed change only

State: approved
Actual answer: A) Apply this change — auto-decision (consigne du lot), 18.12.2026
Accepted scope: aucune colonne modifiable ; marque, date et auteur calculés (premier retrait d'une ligne couverte) ; corrections : nouvelle ligne avec le passage de l'ancienne ; tests (T13)
History: —

### R14: Lignes ajoutées après le dernier passage
Finding: O4, Medium (avis extérieur), plan.md:62, reviewer Claude subagent
Plan baseline: lignes ajoutées sans marque
Runtime evidence: après un passage « Terminée », une ligne ajoutée n'entre dans aucun passage
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R14 ajouts | sans marque, pending | « ajouté après le dernier passage » (fiche, PDF), calculé | sans marque |
Question D19:
D19 — Dire ce que le client n'a pas vu (plan.md:62) <gstack-qid:plan-eng-review-outside-voice-finding>. ELI10 : si le bureau ajoute des heures après la dernière signature, le PDF les montre à côté des signatures ; une mention sur ces lignes dit qu'elles sont venues après. Recommendation: A because c'est le litige que la marque de correction veut éviter.
Header: Ajouts
Options:
A) Apply this change (recommended)
Mention calculée ; effort CC ~10 min. Completeness: 10/10.
B) Keep this row's current value
Ajouts muets. Completeness: 6/10.
C) Investigate before choosing
D) Defer this proposed change only

State: approved
Actual answer: A) Apply this change — auto-decision (consigne du lot), 18.12.2026
Accepted scope: ligne active sans passage d'une intervention qui a au moins un passage : « ajouté après le dernier passage » sur la fiche et dans le PDF ; tests (T14)
History: —

### R15: Règle de couverture
Finding: O5, Medium (avis extérieur), plan.md:58, reviewer Claude subagent
Plan baseline: un passage couvre ce qu'aucun passage ne couvre encore
Runtime evidence: aucune heure de fin fiable pour les fins de la V1 ou du bureau (seulement le journal) ; la spec veut un récapitulatif sur plusieurs jours (cas limite « heures saisies sur plusieurs jours »)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R15 couverture | tout le non couvert, pending | seulement depuis la dernière fin (date tirée du journal) | tout le non couvert, jour par jour ; FR-005 précisée |
Question D20:
D20 — Que couvre le premier passage d'une intervention déjà commencée (plan.md:58) <gstack-qid:plan-eng-review-outside-voice-finding>. ELI10 : pour une intervention commencée avant la mise en service, le premier passage signé montrera aussi les jours d'avant. On peut ne montrer que les jours depuis la dernière fin, mais cette date n'existe que dans le journal. Recommendation: B because le récapitulatif montre chaque jour, la règle est simple et le cas est transitoire.
Header: Couverture
Options:
A) Apply this change
Date de la dernière fin lue dans le journal ; fragile. Completeness: 7/10.
B) Keep this row's current value (recommended)
Règle simple, jours visibles ; FR-005 précisée. Completeness: 9/10.
C) Investigate before choosing
D) Defer this proposed change only

State: approved
Actual answer: B) Keep this row's current value — auto-decision (consigne du lot), 18.12.2026
Accepted scope: règle gardée ; FR-005 précisée dans la spec ; test du premier passage après une fin de la V1 (T15)
History: —

### R16: Image seule
Finding: O6, Medium (avis extérieur), plan.md:57, reviewer Claude subagent
Plan baseline: traits et image gardés
Runtime evidence: aucun lecteur des traits enregistrés ; image dessinée à l'enregistrement
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R16 traits | gardés, pending | image seule ; SHA-256 de l'image au journal | traits et image |
Question D21:
D21 — Garder la signature sous la forme la moins réutilisable (plan.md:57) <gstack-qid:plan-eng-review-outside-voice-finding>. ELI10 : les traits permettent de reproduire la signature à toute taille ; l'image suffit comme preuve et contient moins de données personnelles. Recommendation: A because moins de données gardées pour la même preuve.
Header: Traits
Options:
A) Apply this change (recommended)
Image seule ; effort CC ~5 min. Completeness: 10/10.
B) Keep this row's current value
Traits gardés sans usage. Completeness: 6/10.
C) Investigate before choosing
D) Defer this proposed change only

State: approved
Actual answer: A) Apply this change — auto-decision (consigne du lot), 18.12.2026
Accepted scope: aucune colonne de traits ; empreinte de l'image au journal (R2 revu) ; research.md mis à jour (T16)
History: —

### R17: Texte exact du récapitulatif
Finding: O7, Medium (avis extérieur), plan.md:73, reviewer Claude subagent
Plan baseline: JSONField (jsonb)
Runtime evidence: jsonb ne garde ni l'ordre des clés ni l'écriture des nombres
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R17 stockage | jsonb, pending | texte JSON canonique exact ; SHA-256 du texte enregistré au journal ; formulation de la portée corrigée | jsonb |
Question D22:
D22 — Pouvoir recalculer l'empreinte à l'octet près (plan.md:73) <gstack-qid:plan-eng-review-outside-voice-finding>. ELI10 : la base range le JSON à sa façon ; garder le texte exact permet de recalculer la même empreinte plus tard sans dépendre de cette façon. Recommendation: A because une empreinte doit se vérifier sur ce qui est stocké.
Header: Texte
Options:
A) Apply this change (recommended)
Champ texte ; effort CC ~5 min. Completeness: 10/10.
B) Keep this row's current value
Vérification dépendante du format de la base. Completeness: 7/10.
C) Investigate before choosing
D) Defer this proposed change only

State: approved
Actual answer: A) Apply this change — auto-decision (consigne du lot), 18.12.2026
Accepted scope: `Visit.summary` en texte ; empreinte du texte au journal ; plan : portée des empreintes limitée à une seule table changée (T17)
History: —

### R18: Repli si C2 tarde
Finding: O8, Medium (avis extérieur), plan.md:107-111, reviewer Claude subagent ; vérifié `apps/interventions/views_field.py:489-503`
Plan baseline: écrans du téléphone seulement après C2
Runtime evidence: C2 pas commencée sur `main` (18.12.2026)
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R18 ordre | tout le téléphone après C2, pending | écran de fin sur un gabarit nouveau dans la structure de la V1 maintenant, ajusté après C2 ; question à la session principale si C2 tarde ; une seule PR | tout après C2 |
Question D23:
D23 — Ne pas bloquer la signature sur le lot du look (plan.md:107) <gstack-qid:plan-eng-review-outside-voice-finding>. ELI10 : l'écran de fin peut être construit et testé tout de suite dans un fichier nouveau que le lot du look ne touche pas ; il prendra le style de C2 ensuite. Recommendation: A because le besoin principal avance sans conflit avec C2.
Header: Repli
Options:
A) Apply this change (recommended)
Gabarit nouveau, ajusté après C2 ; effort CC ~10 min de plus. Completeness: 10/10.
B) Keep this row's current value
Lot bloqué tant que C2 n'est pas fusionnée. Completeness: 6/10.
C) Investigate before choosing
D) Defer this proposed change only

State: approved
Actual answer: A) Apply this change — auto-decision (consigne du lot), 18.12.2026
Accepted scope: `field/visit.html` dans la structure de la V1 ; ajusté à s1-09 après C2 ; une seule PR ; question à la session principale si C2 tarde (T18)
History: —

### R19: Table de l'image
Finding: O9, Low (avis extérieur), plan.md:57, reviewer Claude subagent
Plan baseline: table `VisitSignature` à part
Runtime evidence: une colonne d'image sur `Visit` serait chargée par tout `select_related("visit")` (lignes d'heures, de matériel, photos), même avec un gestionnaire qui la diffère
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R19 image | table à part, pending | colonne sur `Visit`, différée, contrainte unique | table à part, cohérence par le seul écrivain et les tests |
Question D24:
D24 — Où ranger l'image de la signature (plan.md:57) <gstack-qid:plan-eng-review-outside-voice-finding>. ELI10 : dans la même table, une règle de la base lierait preuve et image, mais l'image risquerait d'être chargée avec chaque ligne d'heures ; à part, elle n'est lue que par sa page et le PDF. Recommendation: B because le risque de charger des images partout pèse plus qu'une règle que le service et les tests tiennent déjà.
Header: Image
Options:
A) Apply this change
Colonne différée et contrainte ; risque de chargement par jointure. Completeness: 8/10.
B) Keep this row's current value (recommended)
Table à part ; cohérence par `record_visit` et des tests. Completeness: 9/10.
C) Investigate before choosing
D) Defer this proposed change only

State: approved
Actual answer: B) Keep this row's current value — auto-decision (consigne du lot), 18.12.2026
Accepted scope: table à part, image seule (R16) ; test : un passage « signature » a exactement une image, les autres aucune
History: —

### R20: Empreinte de la partie attestée
Finding: O10, Low (avis extérieur), plan.md:72-73, reviewer Claude subagent
Plan baseline: empreinte du récapitulatif entier (titre et intervenants compris)
Runtime evidence: le bureau modifie l'objet à tout statut (FR-001) et les affectations
Comparison grid:
| Choice | Current | A | B |
|---|---|---|---|
| R20 empreinte | tout le récapitulatif, pending | partie attestée seulement (heures, totaux, matériel, photos, compte rendu) | tout |
Question D25:
D25 — Ne faire refaire la signature que si ce que le client atteste change (plan.md:73) <gstack-qid:plan-eng-review-outside-voice-finding>. ELI10 : si le bureau corrige l'objet pendant que le client signe, rien de ce qu'il atteste ne change ; lui faire refaire la signature serait inutile. Recommendation: A because seule la partie attestée compte.
Header: Empreinte
Options:
A) Apply this change (recommended)
Empreinte de la partie attestée ; effort CC ~5 min. Completeness: 10/10.
B) Keep this row's current value
Signatures à refaire sans raison. Completeness: 7/10.
C) Investigate before choosing
D) Defer this proposed change only

State: approved
Actual answer: A) Apply this change — auto-decision (consigne du lot), 18.12.2026
Accepted scope: empreinte du formulaire sur la partie attestée ; texte enregistré complet (contexte, issue, date) ; tests (T19)
History: —

### TODO D14: Passages en ajout seul dans la base
What : retirer au rôle de l'application le droit de modifier ou d'effacer les passages et leurs signatures (sans exception depuis R13), avec D-070 (journal). Why : la garantie forte est dans la base (recherche). Pros : un passage ne peut plus changer, même par une requête directe. Cons : migration en deux temps sur la base réelle, rôle des migrations séparé. Context : même chantier que D-070 et EXC-01, avant la production. Depends on : D-070.
Options : A) Add (« Suites » de la spec) (recommended) ; B) Skip ; C) Build now.
Actual answer: A — auto-decision, 18.12.2026.

### TODO D15: Photos couvertes verrouillées sur le terrain
What : refuser au terrain le retrait d'une photo couverte par un passage. Why : le nombre de photos du dossier peut descendre sous celui du récapitulatif. Pros : cohérence. Cons : une photo ratée ne se retire plus que par le bureau. Context : le récapitulatif garde son nombre ; FR-016 ne vise que les heures et le matériel.
Options : A) Add ; B) Skip (le nombre signé ne change pas) (recommended) ; C) Build now.
Actual answer: B — auto-decision, 18.12.2026.

Approval readiness: PASS — R1 (D4, A), R2 (D5, A, revu par R16 et R17), R3 (D6, A), R4 (D7, A), R5 (D8, A), R6 (D9, A), R7 (D10, A), R8 (D11, A), R9 (D12, A), R10 (D13, A), R11 (D16, A), R12 (D17, A), R13 (D18, A), R14 (D19, A), R15 (D20, B), R16 (D21, A), R17 (D22, A), R18 (D23, A), R19 (D24, B), R20 (D25, A) ; TODO D14 (A), D15 (B) ; sélecteurs D1 (B), D2 (A), D3 (A) ; toutes des décisions automatiques autorisées par la consigne du lot (18.12.2026) ; contrat de non-régression de la fin de la V1 approuvé (R9).

## Completion summary (revue technique du 18.12.2026)

- Step 0: Scope Challenge — scope accepted as-is
- Reality rows: 7/7 applicable rows emitted (`PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=0 verdict=complete`), 0 unverified premises
- Architecture Review: 5 issues found (A1 à A5)
- Code Quality Review: 3 issues found (C1 à C3)
- Test Review: diagram produced, 1 gaps identified (T1, contrat de non-régression ; chaque chemin nouveau relié à une tâche de test, 33 chemins à écrire)
- Performance Review: 1 issues found (P1)
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 2 items proposed to user (D14 ajouté aux « Suites » de la spec, D15 écarté ; décisions automatiques)
- Failure modes: 0 critical gaps flagged
- Unresolved decisions: 0 in this review
- Outside voice: codex (CLI non installée) → relecteur natif de secours (sous-agent Plan), completed (rapport complet en 4 min 41 s, avant la minuterie) : 10 constats (3 High, 5 Medium, 2 Low), 8 appliqués (R11 à R14, R16 à R18, R20), 2 gardés en l'état (R15, R19) ; couverture extérieure non revendiquée (repli natif)
- Parallelization: 1 lanes, 0 parallel / 1 sequential
- Lake Score: 18/20 = answers picking a 10/10 option / answers scored for Completeness (D4 à D13, D16 à D19, D21 à D23, D25 ; D20 et D24 : option retenue notée 9/10 ; D1, D2, D3 : options de nature différente, non notées)

### Unresolved decisions

Unresolved decisions that may bite you later: none.

### Suppressed findings

- `specs/003-bon-de-travail-signe/plan.md:66` — un balayage depuis le bord de l'écran (retour arrière d'iOS) pendant la signature pourrait quitter la page : la zone laisse une marge et la page garde les saisies (retour du navigateur) ; confiance 3/10, non retenu.
- `specs/003-bon-de-travail-signe/plan.md:67` — l'image PNG pourrait différer d'une version de Pillow à l'autre : les tests vérifient taille, format et pixels encrés, pas les octets ; l'empreinte du journal porte sur l'image enregistrée ; confiance 4/10, non retenu.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | `codex-plan-review` (codex → native Plan subagent fallback, plan-review) | Independent 2nd opinion | 1 | issues_found (in-host fallback; outside coverage unavailable) | 10 findings (3 High, 5 Medium, 2 Low), 8 applied, 2 kept as is |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN | 10 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** codex (CLI non installée) → relecteur natif de secours (sous-agent Plan, in-host), phase plan-review, rapport complet en 4 min 41 s, avant la minuterie de cinq minutes : 10 constats (3 High, 5 Medium, 2 Low), 8 appliqués (R11 à R14, R16 à R18, R20), 2 gardés en l'état (R15, R19) ; couverture extérieure unavailable (un repli natif n'en donne pas).
- **CROSS-MODEL:** sans objet — aucune revue extérieure (codex) terminée ; le repli natif tourne dans le même harness, identité du modèle inconnue.
- **VERDICT:** aucune revue CLEAR — Eng Review ISSUES OPEN (10 constats des sections et 10 de l'avis extérieur, tous traduits en décisions approuvées R1 à R20 et en tâches T1 à T19 ; 0 décision ouverte, 0 lacune critique) ; eng review required

NO UNRESOLVED DECISIONS
