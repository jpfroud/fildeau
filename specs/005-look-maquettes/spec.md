# Feature Specification: Look identique aux maquettes « Noir Premium »

**Feature Branch**: `001-v1-intervention-complete` (lot « look » du programme complet ; dossier `specs/005-look-maquettes/`)

**Created**: 2026-12-18

**Status**: Partie B1 (système de design, enveloppe, écrans du technicien) fusionnée ; partie B2 (écrans du bureau) construite sur la branche du lot. Ce qui reste après la fusion est listé dans « Suites ».

**Input**: Demande de JP du 18.12.2026, relayée par la session principale : « quasi identique », « au pixel près presque » aux maquettes du client, dès la période de test ; seuls les noms des rubriques peuvent s'adapter. Les 4 maquettes que le client a partagées priment en cas d'écart (règle de JP).

Contexte : le client n'a pas le temps de tester des versions intermédiaires. L'interface doit donc être finale avant son essai, et l'agent la recette lui-même. Système de design et correspondance des écrans : `docs/design/look-noir-premium.md`. Décisions : D-079 à D-089 et D-130 à D-134 (`docs/project/decisions.md`). Maquettes, mesures et planches de comparaison restent hors Git (`.local/`), sur une instance locale aux données et au logo inventés.

## Clarifications

### Session 2026-12-18

Consigne de JP du 18.12.2026 : l'agent applique l'option recommandée sans attendre de réponse. Chaque choix ci-dessous est à revoir au premier usage.

- Q: Que faire des blocs de la maquette du tableau de bord qui n'ont pas encore de fonction (chantiers, documents récents, échéances) ? → A: Rien de factice (D-086) : leur place reste libre jusqu'au lot qui les apporte.
- Q: Le planning de la maquette montre de larges barres sur une semaine de cinq jours. Quels jours montrer ? → A: Les jours ouverts selon les horaires de l'entreprise (du lundi au vendredi tant qu'ils ne sont pas saisis), plus tout jour qui a un rendez-vous (D-130).
- Q: Une urgente se voit-elle seulement à sa couleur ? → A: Non : rouge, icône d'alerte et mot « Urgent », sur les barres comme dans les listes (jamais la couleur seule).
- Q: Le titre d'une page longue (« Suivi des interventions », « Réglages de l'entreprise ») passe sur deux lignes à côté de la barre du haut. → A: La page prend le nom du menu (« Suivi », « Réglages »), comme les maquettes (D-089).
- Q: Le chevron des rangées est-il un second lien pour tous ? → A: Seulement pour la souris : caché aux lecteurs d'écran et hors de la tabulation ; le numéro reste le lien (D-132).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Voir sa journée et sa semaine d'un coup d'œil (Priority: P1)

Le bureau ouvre Fildeau sur le tableau de bord de la maquette : titre et date, quatre chiffres réels, le planning des équipes de la semaine en barres, les interventions urgentes et celles du jour.

**Why this priority**: c'est l'écran que le client a validé en image ; il conditionne sa première impression à l'essai.

**Independent Test**: instance locale aux données fictives, capture à 1280 × 720 comparée côte à côte à la maquette du tableau de bord (planche `s1-13-bureau-accueil`).

**Acceptance Scenarios**:

1. **Given** des demandes à planifier, à reprogrammer et à facturer, **When** le bureau ouvre l'accueil, **Then** « Tableau de bord », la date du jour et quatre tuiles (Aujourd'hui, À planifier, À reprogrammer, À facturer) s'affichent, chacune vers sa liste.
2. **Given** une intervention sur deux jours, **When** le bureau regarde le planning des équipes, **Then** une seule barre couvre les deux jours, sur la ligne de chaque intervenant, et mène à la fiche.
3. **Given** cinq urgentes ouvertes, **When** le bureau ouvre l'accueil, **Then** la carte « Interventions urgentes (5) » en montre quatre, sans rendez-vous d'abord, et « Voir tout ».
4. **Given** un intervenant, **When** il ouvre l'accueil, **Then** il voit « Bonjour » et son planning, ni tableau de bord, ni « À facturer », ni statut de facturation, ni sa teinte.

### User Story 2 - Parcourir les listes comme dans la maquette Employés (Priority: P1)

Demandes, À planifier, À reprogrammer, À facturer, Suivi, Comptes et Répertoire s'affichent en rangées arrondies : icône ronde, informations, statut en pastille, chevron.

**Why this priority**: les listes sont le quotidien du bureau.

**Independent Test**: planches côte à côte avec la maquette Employés ; suite E2E (lignes lues par `tbody tr`, export du suivi comparé cellule par cellule).

**Acceptance Scenarios**:

1. **Given** une demande urgente, **When** le bureau ouvre « Demandes », **Then** sa rangée a l'icône d'alerte rouge, le badge « Urgent » et « Reçue le … » sous le numéro.
2. **Given** le suivi filtré, **When** le bureau exporte la liste, **Then** le fichier contient exactement les textes des cellules affichées.
3. **Given** un téléphone, **When** le bureau ouvre « Demandes », **Then** chaque rangée est une carte, sans défilement horizontal, et « Nouvelle demande » est sur la page.

### User Story 3 - Le reste du bureau dans le même style (Priority: P2)

Planning (mois, semaine, jour), fiche, contrôle et facturation, réglages, comptes, connexion et pages d'erreur gardent le même style : cartes, pastilles, flèches rondes, sélecteur d'onglets.

**Independent Test**: captures de chaque écran sur l'instance locale ; QA et accessibilité (axe) sur les parcours E2E.

**Acceptance Scenarios**:

1. **Given** une adresse inconnue, **When** une personne connectée l'ouvre, **Then** « Page introuvable » s'affiche en carte, dans l'enveloppe, avec « Retour à l'accueil ».
2. **Given** une erreur du serveur, **When** la page d'erreur s'affiche, **Then** elle a le style du site sans rien lire en base.

### Edge Cases

- Semaine où un rendez-vous tombe un samedi alors que l'entreprise est fermée : le samedi est montré.
- Intervention commencée la semaine précédente : la barre touche le bord gauche (`bar--before`).
- Plusieurs interventions le même jour pour un intervenant : barres empilées, dans l'ordre de la journée.
- Carte étroite du tableau de bord : « Semaine du » disparaît, les dates restent.
- Intervenant : aucun écran du bureau, aucune teinte de facturation (contrôlé côté serveur, tests négatifs).

## Requirements *(mandatory)*

- **FR-001** : le tableau de bord du bureau suit la maquette du tableau de bord (D-131) ; aucun bloc pour une fonction absente (D-086).
- **FR-002** : le planning de la semaine montre une barre par intervention et par intervenant, des jours montrés (D-130) ; toute la barre mène à la fiche ; une urgente le dit en mots.
- **FR-003** : les listes du bureau sont en rangées (D-132) ; les cellules du suivi gardent leur texte (export).
- **FR-004** : formulaires simples et pages d'erreur en cartes (D-133) ; onglets du planning en sélecteur, flèches rondes (D-134).
- **FR-005** : accessibilité inchangée ou meilleure : contraste AA, focus visible, cibles de 44 px au téléphone, aucun défilement horizontal, jamais la couleur seule ; politique de sécurité du contenu inchangée (aucun style en ligne).
- **FR-006** : un intervenant ne voit jamais de prix, de facturation ni le statut « à facturer », même par une couleur.

## Success Criteria *(mandatory)*

- **SC-001** : chaque écran du bureau a sa planche côte à côte avec la maquette de référence, sans écart de structure, de couleur ni de forme autre que les fonctions absentes (D-086).
- **SC-002** : suite complète verte (couverture d'au moins 85 %), ruff, et tous les parcours E2E, avec le contrôle d'accessibilité (axe) de chaque écran visité.

## Partie C : écarts restants, écran par écran (bureau, 18.12.2026)

Demande de JP du 18.12.2026 : « Pas juste inspiré, mais quasi identique aux maquettes. » Méthode : maquette mesurée, capture à la même échelle (tableau de bord à 1280 × 720 px ; « Employés » à 1024 × 576 px), planche côte à côte regardée par l'agent. Les données sont inventées : les différences de contenu (noms, nombre de lignes, logo d'exemple) ne comptent pas. Les cadres des fonctions à venir existent désormais (D-144, D-138), ce qui remplace la réponse « leur place reste libre » ci-dessus.

**Enveloppe** (maquettes du tableau de bord et « Employés »)

| Écart | État | Pourquoi |
|---|---|---|
| Menu dans l'ordre et avec les rubriques de la maquette, pastille des demandes | Corrigé (D-144) | — |
| « Nouvelle demande » dans la barre du haut | Corrigé : dans la page des demandes | Comme « Ajouter un employé » |
| Logo, entrées, titre, cloche et compte aux mesures | Corrigé (D-136) | — |
| Titre de « Employés » plus grand sur sa maquette (30 px contre 26 px) | Gardé | Une seule taille pour toutes les pages (D-136) |
| Point rouge de la cloche | Gardé sans point | Aucune notification n'existe encore (D-144) |
| Police plus large que celle des maquettes | Gardé | D-085, D-142 |

**Tableau de bord**

| Écart | État | Pourquoi |
|---|---|---|
| Tout sur un écran, planning aux deux tiers, colonne de droite, rangée du bas | Corrigé (D-138) | — |
| Tuiles « Chantiers en cours » et « Documents récents » | Remplacées par « À planifier » et « À reprogrammer » | Fonctions F5 et F8 pas faites : chiffres réels du même poids (D-138) |
| Échéances, chantiers en cours, documents récents | Cadres marqués « Bientôt », sans ligne | Rien de factice (D-086, D-144) |
| Barres longues « type – adresse », bleues | Corrigé (D-137) | Vert des chantiers avec F5 |
| Mois et jour (aucune maquette) : repères pastel et cartes | Corrigé : même barre que la semaine. Au mois, la couleur de la personne passe dans le rond des initiales ; au jour, une rangée par rendez-vous (heure, barre, état, intervenants) | Même composant partout (D-137) |
| Photos des personnes, point de présence | Initiales, pas de point | L'application n'a ni photo ni présence |

**Listes** (Demandes, À planifier, À reprogrammer, À facturer, Suivi, Répertoire)

| Écart | État | Pourquoi |
|---|---|---|
| Recherche à loupe et bouton principal en tête | Corrigé (D-140) | — |
| Onglets de la rubrique en tête | Ajouté | Les écrans sortis du menu restent à un clic (D-144) |
| Rangées de 58 px au lieu de 53 px, en-têtes de colonnes discrets | Gardé | Nos rangées portent lieu, demandeur, demande et date (D-140) |
| Défilement de côté sur un écran de moins de 1100 px | Gardé | Mieux que des colonnes coupées |

**Employés** (Direction)

| Écart | État | Pourquoi |
|---|---|---|
| Rangées, pastilles « En poste » / « En congé », chevron, tuiles | Corrigé (D-141) | — |
| Photos | Initiales | L'application n'a pas de photos |
| Identifiant et dernière connexion dans l'espace vide | Ajouté, en petit | Utiles à la Direction, sans changer la rangée |

**Paramètres, pages de détail, pages « bientôt »**

| Écart | État | Pourquoi |
|---|---|---|
| Traînée lumineuse qui barrait la ligne d'aide des réglages (B2) | Corrigé : onglets Entreprise et Horaires, aide sous la traînée | — |
| Badge « Urgent » collé au titre de la demande (B2) | Corrigé (D-143) | — |
| Titre de détail sur deux lignes sous la traînée | Corrigé : bouton retour à gauche, sans recherche générale (D-143) | — |

**Reste à faire (partie C, suite)** : les écrans du téléphone (accueil, fiche, rapport, barre d'onglets, en-tête au grand logo), en PR C2 ; avec eux, le texte d'aide de la recherche du haut, coupé en plein mot à 1024 px (QA du 18.12.2026, point bas).

## Suites

- Lots des fonctionnalités (programme, D-090 et suivantes) : chantiers (barres vertes et carte « Chantiers en cours »), documents récents, échéances, cloche des notifications, objet court des interventions (titre des barres et des cartes), vignettes de photos (D-088).
- Thème de couleurs : le client n'en a choisi aucun ; les variables de `:root` suffisent pour en changer.
