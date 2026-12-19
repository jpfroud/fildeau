# Checklist « signature » : qualité des exigences (preuve, droits, données, téléphone)

**Purpose**: vérifier que les exigences du bon de travail signé sont complètes, claires, cohérentes et mesurables, avant les tâches et l'implémentation.
**Created**: 2026-12-18
**Feature**: [spec.md](../spec.md) · [plan.md](../plan.md) · [data-model.md](../data-model.md) · [contracts/routes.md](../contracts/routes.md)
**Audience et profondeur** (choix par défaut, aucune question possible) : relecteur de la PR ; profondeur standard ; accents : valeur de preuve et immuabilité, droits et données personnelles, parcours au téléphone, mises en ligne sans coupure.

## Requirement Completeness

- [x] CHK001 Le contenu du récapitulatif signé est-il entièrement listé, avec ce qui n'y figure jamais ? [Completeness, Spec §FR-005, §FR-006, data-model.md §Récapitulatif]
- [x] CHK002 Chaque élément gardé par un passage est-il nommé (date et heure, intervenant, issue, preuve, nom, remarque, récapitulatif, motif) ? [Completeness, Spec §FR-014, data-model.md §Visit]
- [x] CHK003 Les messages d'erreur de la fin sont-ils tous définis (preuve manquante, nom manquant, signature trop courte, trop longs, récapitulatif changé, intervention close) ? [Completeness, Spec §FR-007, §Edge Cases, contracts/routes.md]
- [x] CHK004 Ce qui passe au journal (passage, étiquettes, phrases types, objet) et ce qui n'y passe jamais (nom, remarque, traits) est-il écrit ? [Completeness, data-model.md §Journal]
- [x] CHK005 Les exigences disent-elles ce que voit le technicien après le passage (confirmation, mention « Signé par … », jamais l'image) ? [Completeness, Spec §FR-010]
- [x] CHK006 La gestion des phrases types est-elle complète (ajouter, modifier, classer, désactiver, réactiver, limite de 100 actives, Direction seulement) ? [Completeness, Spec §FR-019, contracts/routes.md §Direction]
- [x] CHK007 Le comportement des interventions existantes est-il spécifié (sans objet, sans passage, PDF sans section) ? [Completeness, Spec §FR-033, US5-4]
- [x] CHK008 Les données fictives à fournir pour les parcours sont-elles listées ? [Completeness, Spec §FR-034]

## Requirement Clarity

- [x] CHK009 « Signature trop courte » est-elle définie par des seuils mesurables (10 points, longueur 100 sur 1000) ? [Clarity, Plan §Signature]
- [x] CHK010 Le titre d'une intervention sans objet est-il défini par une règle testable (première phrase de la première ligne, 80 caractères, dernier mot entier, « … ») ? [Clarity, Spec §FR-002, R6]
- [x] CHK011 « Corrigé par le bureau après la signature » est-il défini sans ambiguïté (ligne couverte retirée ; date et auteur du premier retrait) ? [Clarity, Spec §FR-016, Plan §Passage, R13]
- [x] CHK012 « Ce que couvre un passage » est-il défini, y compris pour une intervention commencée avant la mise en service ? [Clarity, Spec §FR-005, R1, R15]
- [x] CHK013 La partie du récapitulatif qui fait refaire la signature quand elle change est-elle distinguée du contexte ? [Clarity, Plan §Récapitulatif, R20]
- [x] CHK014 La taille de la zone de signature est-elle exprimée en mesure vérifiable (rapport 5:2, pleine largeur à 390 px, cibles de 44 px) ? [Clarity, Spec §FR-012, §FR-032, Plan §Signature]

## Requirement Consistency

- [x] CHK015 Les règles de la V1 sur la fin (statuts, motifs de T1, démarrages effacés, jeton, verrou) sont-elles reprises sans contradiction par la fin signée ? [Consistency, Spec §FR-007, §FR-008, R9]
- [x] CHK016 « Une signature n'est jamais modifiée » (FR-015) et « le bureau corrige après la signature » (FR-016) se combinent-ils sans écriture sur le passage ? [Consistency, R13]
- [x] CHK017 Les droits de l'image (bureau et PDF seulement) sont-ils cohérents avec la fiche du technicien et ses adresses ? [Consistency, Spec §FR-010, §FR-017, contracts/routes.md]
- [x] CHK018 Les remarques et le motif sont-ils traités de la même façon partout (fiche du bureau oui, PDF et récapitulatif non) ? [Consistency, Spec §FR-006, §FR-025, §FR-026]
- [x] CHK019 Les retraits sur le terrain sont-ils cohérents (heures et matériel couverts refusés, photos couvertes permises) avec le nombre de photos signé ? [Consistency, Plan §Passage, TODO D15]

## Acceptance Criteria Quality

- [x] CHK020 SC-001 (moins de 30 secondes) a-t-il un point de départ, un point d'arrivée et un lieu de mesure ? [Measurability, Spec §SC-001]
- [x] CHK021 SC-004 (PDF de 10 photos et 3 passages sous 3 Mo) est-il reproductible avec des données fictives ? [Measurability, Spec §SC-004]
- [x] CHK022 SC-006 renvoie-t-il à un profil réseau défini (« 4G lente » de D-042) ? [Measurability, Spec §SC-006]

## Scenario Coverage

- [x] CHK023 Les trois preuves sont-elles couvertes pour les deux issues ? [Coverage, Spec US1, Plan §Tests]
- [x] CHK024 Les parcours d'exception sont-ils couverts : double envoi, coupure, collègue qui termine, intervenant retiré, bureau qui corrige pendant la signature ? [Coverage, Spec §Edge Cases]
- [x] CHK025 Le passage d'une version à l'autre (page de la V1 restée ouverte, retour arrière) est-il couvert sans fin sans preuve ? [Coverage, Plan §Rollout, R11]
- [x] CHK026 Le chemin de reprise (page revenue après un envoi refusé) garde-t-il la signature et une zone utilisable ? [Coverage, Spec §FR-007, R12]

## Edge Case Coverage

- [x] CHK027 Le récapitulatif d'un passage sans heure ni matériel est-il défini ? [Edge Case, Spec §Edge Cases]
- [x] CHK028 Le téléphone tourné pendant la signature est-il défini (signature gardée, jamais déformée) ? [Edge Case, Spec §Edge Cases, Plan §Signature]
- [x] CHK029 Les heures ajoutées après le dernier passage sont-elles signalées ? [Edge Case, R14]
- [x] CHK030 Un objet avec un emoji ou un « = » initial est-il traité (PDF, exports) ? [Edge Case, Spec §Edge Cases, R7, contracts/routes.md]

## Non-Functional Requirements

- [x] CHK031 Les exigences de sécurité de l'entrée « traits » sont-elles écrites (taille, nombre, types, refus propre) ? [Security, Plan §Signature, R4]
- [x] CHK032 L'immuabilité est-elle exigée à tous les niveaux disponibles et sa limite (pas encore dans la base) est-elle nommée ? [Security, Plan §Passage, TODO D14]
- [x] CHK033 La minimisation des données personnelles est-elle exigée (image seule, pas de traits ; nom et remarque hors du journal) ? [Privacy, R16, data-model.md]
- [x] CHK034 L'accessibilité de la zone et des mentions est-elle exigée (nom, consigne, mentions au clavier, sans script) ? [Accessibility, Spec §FR-032]
- [x] CHK035 La CSP et la `Permissions-Policy` sont-elles déclarées inchangées ? [Security, Spec §FR-021, Plan §Technical Context]

## Dependencies & Assumptions

- [x] CHK036 La dépendance au lot du look (C1, C2) et le repli si C2 tarde sont-ils écrits ? [Dependency, Plan §Ordre de travail, R18]
- [x] CHK037 L'hypothèse « signature simple, non qualifiée » et les questions pour le client sont-elles explicites ? [Assumption, Spec §Assumptions, §Questions]

## Ambiguities & Conflicts

- [x] CHK038 « Envoyer le rapport » est-il levé (visible par le bureau, aucun e-mail) ? [Ambiguity, Spec §FR-011]
- [x] CHK039 La durée de conservation des signatures est-elle tranchée ou portée au client ? [Ambiguity, Plan §Conservation, Spec §Questions]

Notes : relue le 18.12.2026 après la revue technique (R1 à R20) ; aucune lacune ouverte. Les exigences trop longues pour la spec sont dans le plan et ses annexes, citées sur chaque ligne.
