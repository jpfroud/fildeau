# Research: Chantiers (lot F5)

**Date**: 2026-12-19 | **Spec**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md)

Choix techniques du lot, pris sans attendre (JP injoignable, consigne du 19.12.2026) et consignés dans `docs/project/decisions.md` (D-225 à D-229, « Proposé (agent), à valider au premier usage »). Les choix métier de la clarification sont D-220 à D-224. Les sources lues : `docs/plans/backlog.md` (section F5), D-101, la discovery du Drive privé (B-50, B-21, B-07, B-77, B-81 ; lue avec le connecteur Drive), les messages du client [F98] à [F146] (copie locale hors Git) et le code de `main` à `d9effb4`.

## R1. Une app `worksites` et un seul registre dans `interventions` (D-225)

**Decision**: nouvelle app `apps/worksites`, au-dessus de `interventions`, à côté de `staff`, `intake` et `exports`. Elle importe `core`, `accounts`, `directory` et `interventions` (chaîne des photos, repères de couleur, jours fermés, outils du planning) ; jamais `staff`, `intake`, `exports` ni `notifications`. Les couches du dessous ne l'importent jamais. Le planning, l'accueil, le tableau de bord et « À facturer » lisent les chantiers par **un seul fournisseur** inscrit au démarrage dans `apps/interventions/sites.py` : des étapes sur la ligne d'un intervenant (`SiteSpan`), les chiffres et les blocs du bureau (`OfficeSites`), le compteur du technicien (`FieldSites`). Sans fournisseur (tests de 002), rien ne change. `notifications`, la dernière couche, importe `worksites` pour le contrôle des retards et la cible du nouveau type.

**Rationale**: même patron que les registres déjà en place (`apps/interventions/extensions.py`, D-214 ; `apps/interventions/closures.py`, lot F4) ; aucune migration dans `interventions` (backlog F5, règle des lots parallèles) ; un seul point d'entrée à tester et à remplacer dans les tests (`sites.use(...)`).

**Alternatives considered**: modèles dans `interventions` (migration dans une app partagée par d'autres lots, refusé par le backlog) ; un registre par écran (même résultat, plus de câblage) ; des balises de gabarit de `worksites` chargées par les gabarits de `interventions` (dépendance vers le haut, refusée par `tests/test_boundaries.py`).

## R2. Données : état calculé, retrait doux, historique dans le journal (D-226)

**Decision**:

- Les dates, l'état, l'avancement et la fin d'un chantier se **calculent** à partir de ses étapes actives (annotations `Count`, `Min`, `Max` d'un `QuerySet` `with_progress(today)`), jamais stockés : aucune dérive possible entre une étape et son chantier.
- L'état d'une étape (À venir, En cours, Terminée, En retard) se calcule de ses dates, de sa fin et du jour.
- Retrait doux (`removed_at`, `removed_by`) des étapes, photos, observations, plans et documents (B-77, FR-071) ; le fichier d'une photo ou d'un document retiré est effacé après la validation, comme les pièces jointes (`apps/interventions/attachments.py`).
- Historique : le journal (`apps/core/audit.py`, `AuditEntry`) avec `object_type` « worksite » (le chantier) et « worksite_step » (une étape) ; la fiche du bureau le relit par l.index `core_audit_object_idx` (`apps/core/models.py:39`), comme l'historique d'une intervention (`apps/interventions/views_billing.py:572`).
- Numéro : un compteur par année (`WorksiteCounter`, comme `InterventionCounter`, `apps/interventions/models.py:79`), verrouillé à l'attribution (`select_for_update`, comme `allocate_number`, `apps/interventions/services.py:82`) ; format « CH-AAAA-NNN » (D-222).
- Client : un demandeur du répertoire (`directory.Requester`) ; lieu : un immeuble du répertoire (`directory.Building`), trouvés ou créés par `apps/directory/services.py` (`find_or_create_requester`, `find_or_create_building`).
- Équipes : un lien plusieurs-à-plusieurs vers les comptes, pour l'équipe par défaut du chantier et pour chaque étape ; à l'ajout d'une étape, l'équipe par défaut est copiée (un changement ultérieur de l'équipe par défaut ne touche pas les étapes existantes).

**Rationale**: dizaines de chantiers par an : une requête annotée suffit pour la liste et les compteurs ; rien à resynchroniser ; le journal existe déjà, est immuable et indexé.

**Alternatives considered**: colonnes d'état et d'avancement tenues à jour à chaque changement (code de synchronisation, risque de dérive) ; table d'événements des étapes (doublon du journal) ; suppression réelle d'une étape vide (contraire à B-77 et FR-071).

## R3. Droits : filtre par objet, 404 et 403 (D-228)

**Decision**: `apps/worksites/access.py` :

- `worksites_visible_to(user)` : bureau (Direction, Bureau) → tous ; compte qui intervient sur le terrain (`user.allows("field")`) → chantiers non annulés dont il est responsable, ou dans l'équipe par défaut, ou dans l'équipe d'une étape active ; tout autre compte → aucun (D-221).
- Pages communes (liste, fiche, photos, observations, fin et réouverture d'une étape) : politique « authenticated » et filtre par objet, comme l'accueil ; chantier non visible → 404.
- Pages du bureau (création, modification, étapes, plans et documents, annulation, facture) : politique « office » → 403 pour un technicien.
- Fichiers (photo, vignette, plan, document) : politique « office_or_field », comme les pièces jointes (`tests/test_access_inventory.py`, `test_mixed_policy_only_opens_files`, élargi à ces routes) ; le filtre par objet décide (404).
- Geste visible mais interdit (terminer l'étape d'une autre équipe, changer un chantier facturé) : 403.
- Ce qui est réservé au bureau (montant et référence du devis, état de facturation, journal, plans et documents non choisis ou à prix) n'est **jamais mis dans le contexte** d'une page du terrain : le gabarit ne peut pas le montrer par erreur ; les tests négatifs cherchent le montant et la référence fictifs dans chaque réponse servie au technicien.

**Rationale**: constitution, principe III (droits côté serveur et par objet) ; le numéro « CH-AAAA-NNN » se devine : seul le filtre par objet protège (TM-026).

**Alternatives considered**: politique « office_or_field » sur toutes les pages (le test de l'inventaire la réserve aux fichiers) ; pages séparées bureau et terrain comme les interventions (la spécification veut la même fiche, [F110]).

## R4. Retard : marque calculée, notification par la passe de la minute (D-223)

**Decision**:

- `apps/worksites/late.py` : une étape est en retard si elle est active, non terminée et que sa date de fin est passée (`end_date < today`) ; `claim_newly_late(today)` prend, dans une transaction, les étapes en retard des chantiers ni annulés ni facturés dont la date de fin n'a pas encore été signalée (`late_notice_end` vide ou différente de `end_date`), sous `select_for_update(skip_locked=True)`, et écrit `late_notice_end = end_date` ; elle les rend groupées par chantier.
- `apps/notifications/worksites.py` : `notify_late_steps(now)` va du moins cher au plus cher (revue du plan) : avant 7 h (heure suisse), rien, aucune requête ; puis une requête `exists()` sur les étapes à signaler (aucune : fin) ; puis le jour ouvré (jours d'ouverture de l'entreprise, `planning.open_weekdays()`, du lundi au vendredi par défaut, moins `closures.closed_days`) ; puis les comptes actifs de la Direction (`services.direction_accounts()` ; aucun : rien n'est pris ni marqué, la passe suivante recommence, D-274) ; enfin la prise et une notification par chantier à chaque compte, dans une seule transaction (`transaction.atomic`, à l'intérieur du `push.deferred()` de la commande, comme `apps/notifications/urgent.py` ; une commande tourne hors de `ATOMIC_REQUESTS`) : si l'écriture échoue, rien n'est marqué et la passe suivante recommence.
- Nouveau type `worksite_late` (cloche : « Chantier n° CH-2027-004 : étape 2 en retard (fin prévue le 18.11.2027) » ; appareil : « Chantier en retard n° CH-2027-004 ») ; clé étrangère `worksite` (`SET_NULL`, comme `leave`) ; lien vers la fiche si la personne la voit encore. Migration `notifications/0002` : `AddField` facultatif, `AlterField` (choix), `RemoveConstraint` et `AddConstraint` (contrôle du type), toutes admises par `apps/core/migration_safety.py` (seules les opérations de `DESTRUCTIVE`, les champs obligatoires sans `db_default` et les rétrécissements sont refusés).
- `notifications_tick` : après le bloc du lot F2 et sa ligne inchangée, un second `push.deferred()`, puis la ligne `RESULT worksites late=N pushed=M failed=K`. Le script du serveur lit la première ligne qui correspond exactement à `TICK_LINE` en partant de la fin (`deploy/bin/fildeau.py`, méthode `notifications_tick`) : une ligne de plus ne change rien. Une erreur du contrôle n'est pas avalée (D-273) : elle est journalisée et la commande sort avec le code 3, après avoir livré les urgences et écrit leur ligne ; le script du serveur note alors la passe des urgences (le motif « notifications » reste juste) mais pas l'heure du contrôle des retards (`worksites-check`, notée à chaque code 0, avec ou sans ligne `RESULT worksites`, et créée si elle manque) ; `watch` alerte sous le motif « chantiers » après 10 minutes sans contrôle réussi (TM-031). Tant que ce script n'est pas posé (étape « fichiers » de la session principale), le code 3 reste un échec de la passe : alerte au texte imprécis, jamais muette.
- Lecteurs d'abord (D-270) : la version en service lit le type par `KINDS[...]` en quatre endroits (`apps/notifications/models.py:183`, `apps/notifications/services.py:134`, `apps/notifications/push.py:82`, `apps/notifications/push.py:209`) ; après un retour arrière, une notification « Chantier en retard » ferait échouer la liste et la page d'une notification de la Direction. Une petite PR préparatoire, fusionnée et mise en ligne avant ce lot, fait passer ces quatre lectures par une seule fonction tolérante (type inconnu : texte enregistré, aucun lien, jamais urgent, rien vers les appareils ; `notify()` reste stricte) ; la version précédente de F5 est alors tolérante. La charge envoyée aux appareils prend le numéro du chantier (`apps/notifications/push.py:88` ne lit aujourd'hui que celui de l'intervention).

**Rationale**: aucune nouvelle tâche du serveur ni étape hors des heures de travail (le motif « chantiers » arrive par une étape « fichiers », sans service recréé) ; reprise naturelle (une passe manquée est rattrapée à la suivante) ; une seule notification par étape et par date de fin, même avec deux passes en parallèle ; pas de message la nuit ni le week-end.

**Alternatives considered**: nouvelle tâche quotidienne du serveur (unité et minuteur de plus, étape serveur de JP) ; contrôle à minuit (message de nuit) ; une notification par étape (rafale pour un chantier en retard sur plusieurs étapes) ; avaler l'erreur et sortir à 0 (retards jamais signalés sans que personne le sache) ; sortir en erreur ordinaire (le serveur prendrait une panne des retards pour une panne des urgences et garderait le motif « notifications » allumé avec un texte faux : écarté par D-273).

## R5. Planning : barres vertes, « Sur chantier », repères du mois (D-225, D-229)

**Decision**:

- `SiteSpan` (une étape sur la ligne d'un intervenant) : clé, intervenant, début, fin, titre « Chantier <nom> – <étape> », rue, adresse de la fiche, numéro du chantier, position et total (« Étape 2 sur 3 »), segments (terminé, en cours, à venir, en retard), retard.
- Semaine du bureau et tableau de bord (`planning.office_week`) : les étapes de la semaine sont lues en deux requêtes (étapes de la période avec chantier et intervenants, par la table des équipes ; étapes actives de ces chantiers, pour le rang et les segments) ; `_bars` place ensemble les barres des interventions et des étapes (`Bar.site`), pour que l'allongement des libellés tienne compte de toutes ; une étape occupe ses jours ouvrés (D-271 : jours d'ouverture entre son début et sa fin, moins `closures.closed_days`, calculés par `site_days` à partir des jours ouvrés de la période, lus une fois par page) ; sa barre va, continue, de son premier à son dernier jour occupé montré ; un jour fermé n'est jamais ajouté pour une étape, alors qu'une intervention l'ajoute toujours (comportement de 002 inchangé) ; une étape sans jour occupé dans la période, ou sans personne dans son équipe, n'a pas de barre (elle reste sur sa fiche, dans la liste et aux échéances).
- Gabarit `_week.html` : une branche pour une barre d'étape (classe `ws-bar`, icône casque, lien vers la fiche, « En retard » écrit si c'est le cas).
- Jour (`agenda.day`, `availability.lines_for`) : une ligne « Sur chantier · <titre> » par étape qui occupe ce jour (D-271), et jamais « Disponible » ce jour-là (FR-021) ; un jour fermé reste « Fermé · nom », sans ligne « Sur chantier ».
- Mois (`agenda.month`) : repères « sur chantier » d'un intervenant chaque jour occupé de ses étapes (D-271), et la phrase lue le dit (FR-022).
- Semaine du technicien (`planning.worker_week`) et son accueil : cartes vertes « Chantier » les jours occupés ; « Aujourd'hui » : les étapes qui occupent aujourd'hui d'abord (pas d'heure), puis ses interventions ; « À venir » : les étapes qui n'occupent pas aujourd'hui, par leur prochain jour occupé, avec les interventions dans l'ordre des dates (une étape avant une intervention du même jour) ; « Pas encore terminées » : ses étapes en retard d'abord, par date de fin, comptées dans « Pas terminées » (D-272). Ces pages ne lisaient ni les horaires ni les jours fermés : elles les lisent seulement s'il y a une étape dans la période (trois requêtes).
- Hors lot : l'alerte « sur un chantier ce jour-là » du formulaire « Planifier » (suite possible ; la barre verte se voit déjà dans la semaine).

**Rationale**: critère du lot (le chantier au planning et dans l'onglet de chaque intervenant) ; aucun changement de schéma ; deux requêtes de plus par page du planning (étapes de la période avec leurs équipes ; étapes actives de leurs chantiers pour « Étape n sur N »), quel que soit leur nombre ; un seul calcul des jours occupés, pour que la semaine, le jour, le mois et le téléphone disent la même chose (revue du plan, R1).

**Alternatives considered**: une ligne « Chantiers » à part dans le planning (la maquette s1-13 met les barres vertes sur la ligne de l'ouvrier) ; montrer le samedi et le dimanche dès qu'une étape les couvre (colonnes vides la plupart du temps).

## R6. Tableau de bord, accueil, « À facturer » (D-220)

**Decision**: compteurs du bureau « Interventions du jour », « Chantiers en cours », « À planifier », « À facturer » (interventions terminées et chantiers terminés non facturés) ; « À reprogrammer » : nombre rouge sur l'entrée « Interventions » du menu (objet paresseux du processeur de contexte, comme « À planifier », `apps/interventions/context_processors.py`) et sur son onglet (`sections.TAB_COUNTS`). Blocs fournis par `worksites` (`Box`, `apps/interventions/extensions.py`) : « Échéances chantiers » (colonne de droite) et « Chantiers en cours (n) » (rangée du bas), à la place de leurs « Bientôt » ; « Documents récents » reste « Bientôt » (lot F8). « À facturer » (`billing:to_invoice`) : un bloc « Chantiers terminés (n) » en tête, chaque ligne menant à la fiche où le bureau saisit la référence de facture.

**Rationale**: maquette s1-13 et consigne du lot ; aucune information perdue (« À reprogrammer » reste compté et lisible) ; le bloc « À facturer » garde la page et ses filtres des interventions.

**Alternatives considered**: voir D-220 (cinq compteurs ; « À reprogrammer » dans un autre compteur).

## R7. Photos, plans et documents ; photo du chantier (D-227)

**Decision**: modèles propres `Photo` et `Document` (dossiers `chantiers/photos/` et `chantiers/documents/`), avec la chaîne existante : `apps/core/uploads.py` (`check_file`, `generated_name`, `save_upload`) et `apps/interventions/photos.py` (`check`, `reduce` à 2048 px, vignette de 480 px). Un document porte « Contient des prix » et « Visible par l'équipe » ; une contrainte de la base interdit les deux à la fois (FR-040), en plus du formulaire. Fichiers servis par des vues qui vérifient l'objet, avec les mêmes en-têtes que les pièces jointes. La photo du chantier est une de ses photos (clé étrangère facultative) : à défaut, la plus récente, puis une illustration.

**Rationale**: le modèle `Attachment` des interventions porte une intervention obligatoire (le réutiliser demanderait une migration de `interventions`) ; la chaîne des photos est éprouvée (formats, limites de décodage, file d'attente).

**Alternatives considered**: réutiliser `Attachment` (migration dans `interventions`) ; une photo du chantier dans un champ de fichier à part (une route de fichier de plus, une seconde chaîne).

## R8. Écrans et look Noir Premium (D-229)

**Decision**: liste au style de la liste de référence s1-16 (photo, nom et numéro, client, lieu, dates, barre d'avancement et pourcentage, pastille d'état ; filtres en pastilles ; recherche ; « Nouveau chantier » pour le bureau) ; fiche au plan de s1-10 dessinée dans la langue de s1-08 (C2) : en-tête (retour, casque, « Chantier », état), carte (photo, nom, lieu, dates, « Avancement global »), onglets Étapes, Photos (n), Plans (n), Documents (n) en liens, frise des étapes, actions « Ajouter des photos » et « Observation / Remarque » ; pour le bureau, un panneau (client, devis, responsable, équipe, facture, historique) et les boutons de modification. Barre d'avancement : élément `<progress>` stylé (la CSP interdit le style en ligne). Classes nouvelles préfixées `ws-` dans `apps/core/static/core/site.css`, inventoriées dans `docs/design/look-noir-premium.md` ; aucune classe partagée renommée. Le bouton « Travaux supplémentaires » de s1-10 n'est pas affiché : lot F7 (jamais d'écran factice, D-091).

**Rationale**: consigne du lot (« quasi identique aux maquettes ; les 4 dernières priment ») ; CSP inchangée ; accessibilité (le pourcentage est écrit, l'état est un mot, jamais la couleur seule).

**Alternatives considered**: largeur de barre par classes de 1 % (cent classes) ; style en ligne (refusé par la CSP).

## R9. Données fictives et conservation

**Decision**: commande `seed_demo_worksites` (refusée là où les données sont protégées, `apps/core/guards.py`, `refuse_if_protected`), qui suit `seed_demo` et `seed_demo_staff` : cinq chantiers fictifs (un en préparation, trois en cours dont un avec une étape en retard, un terminé à facturer : de quoi remplir le bloc « Chantiers en cours » et les barres du planning comme la maquette), étapes et équipes prises dans les comptes fictifs, illustrations générées (dégradés), noms et rues inventés. Conservation : comme les interventions (D-199, B-77) ; le dossier d'un chantier reste, sans tâche d'effacement ; seuls les fichiers retirés sont effacés ; les notifications de retard suivent la purge des notifications (D-177).

**Rationale**: règle commune du backlog (données fictives par lot, durée écrite pour chaque donnée nouvelle).

## R10. Tests et coordination

**Decision**: règles pures (état, avancement, segments, jour ouvré) sans base ; intégration sur PostgreSQL éphémère (vues, droits négatifs par rôle et par adresse, fuite du devis cherchée dans chaque réponse du terrain, concurrence de deux fins et de deux passes du contrôle, migration) ; planning avec un fournisseur de test (`sites.use`) et avec le vrai ; Playwright pour trois des cinq critères du lot (chantier de trois étapes au planning et dans l'onglet de chaque intervenant ; fin sans photo avec rappel ; chantier terminé dans « À facturer » ; les deux autres, retard notifié une fois et aucun prix au terrain, par les tests d'intégration), absence de défilement horizontal à 320 px, axe au bureau (1280 × 800) et au téléphone (390 × 844). Les tests qui fixent un nombre de requêtes (accueil du technicien, menu) sont mis à jour d'une requête, avec la raison écrite.

**Coordination**: F10 (`chat`) peut ajouter lui aussi un type de notification et une migration `notifications/0002` : le second lot fusionné régénère la sienne (deux feuilles cassent la CI) ; T4 (préproduction) ne touche pas ces fichiers ; look-C (écrans d'urgence de F2) peut toucher `_home_phone.html` : conflits gardés des deux côtés. Arrivé le 19.12.2026 : F10 (PR 43), puis la notification d'un bon reçu (PR 44, D-239) ont fusionné d'abord ; la migration du lot est devenue `notifications/0004_worksite_late`, après `0002_chat` et `0003_order_received`, et garde leurs types.
