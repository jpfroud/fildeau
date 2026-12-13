# Checklist « planning » : qualité des exigences (affichage, droits, disponibilité)

**Purpose**: vérifier que les exigences du planning par mois et par jour sont complètes, claires, cohérentes et mesurables, avant les tâches et la revue de plan.
**Created**: 2026-12-13
**Feature**: [spec.md](../spec.md) · [plan.md](../plan.md)
**Audience et profondeur** (choix par défaut, aucune question possible) : relecteur de la PR ; profondeur standard ; accents : affichage au téléphone et accessibilité, droits et données personnelles, règles de disponibilité.

## Requirement Completeness

- [ ] CHK001 Les éléments montrés dans une case du mois sont-ils tous définis (repères occupé et absent, « +N », jour en cours, jours voisins, jour fermé) ? [Completeness, Spec §FR-001 à FR-003]
- [ ] CHK002 Les informations d'un rendez-vous de la vue du jour sont-elles toutes listées (horaire, numéro et lien, urgence, statut, intervenants, adresse) ? [Completeness, Spec §FR-007]
- [ ] CHK003 Les exigences disent-elles quels intervenants apparaissent (actifs du terrain, plus ceux encore affectés ou absents) et avec quelle mention ? [Completeness, Spec §Edge Cases, Plan §Calcul]
- [ ] CHK004 Les champs d'une absence, leurs bornes (366 jours, 2000 à 2100) et les messages d'erreur sont-ils spécifiés ? [Completeness, Spec §FR-012, contracts/routes.md]
- [ ] CHK005 Ce qui est journalisé (ajout, retrait d'absence, horaires, confirmation) et ce qui ne l'est pas (attribution automatique des couleurs) est-il écrit ? [Completeness, Spec §FR-014, §FR-016, data-model.md]
- [ ] CHK006 Le comportement à l'impression et en mode de contraste élevé est-il exigé pour les repères ? [Completeness, Spec §FR-010]

## Requirement Clarity

- [ ] CHK007 « Repère » est-il défini sans ambiguïté (couleur + initiales, plein pour occupé, contour pour absent) ? [Clarity, Spec §FR-002, Plan §Couleurs]
- [ ] CHK008 La règle d'allongement des initiales en cas de doublon est-elle assez précise pour être testée (ordre des lettres ajoutées, longueur maximale, repli) ? [Clarity, Spec §FR-011, Plan §Couleurs]
- [ ] CHK009 « Les absences sont confirmées » est-il défini comme un réglage explicite, avec qui peut le changer ? [Clarity, Spec §FR-016, §FR-018, Clarifications]
- [ ] CHK010 Le découpage du matin et de l'après-midi (12:00) est-il écrit pour les absences comme pour les créneaux ? [Clarity, Spec §FR-018, Assumptions]
- [ ] CHK011 L'ordre de tri des rendez-vous est-il défini pour les créneaux sans heure (« matin », « toute la journée », « après-midi ») ? [Clarity, Spec §FR-007]
- [ ] CHK012 « Adresse courte » est-elle définie (rue et numéro) ? [Clarity, Spec §FR-007]

## Requirement Consistency

- [ ] CHK013 Les états de la vue du jour (FR-017) et les conditions de « Disponible » (FR-018, FR-019) se combinent-ils sans contradiction pour chaque cas (horaires absents, jour fermé, absences non confirmées, créneau sans heure, absence d'une demi-journée) ? [Consistency, Spec §FR-017 à FR-020, Plan §Horaires et disponibilité]
- [ ] CHK014 Les statuts montrés dans le mois et le jour sont-ils les mêmes que ceux de la semaine (jamais « À planifier » ni « Annulée ») ? [Consistency, Spec §FR-002, US1-7]
- [ ] CHK015 Les droits du mois, du jour et des absences (bureau) et des horaires (Direction) sont-ils cohérents avec « Réglages » de la V1 (Direction seulement) ? [Consistency, Spec §FR-021]
- [ ] CHK016 La question 5 au client et FR-019 disent-ils la même chose sur « matin » et « après-midi » ? [Consistency, Spec §Questions, §FR-019]

## Acceptance Criteria Quality

- [ ] CHK017 SC-002 précise-t-il le profil réseau, le volume et l'événement mesuré ? [Measurability, Spec §SC-002, D-042]
- [ ] CHK018 Les seuils de contraste de SC-003 désignent-ils les fonds de référence du thème sombre ? [Measurability, Spec §SC-003, Plan §Couleurs]
- [ ] CHK019 SC-004 et SC-005 se vérifient-ils par des tests automatiques nommés ? [Measurability, Spec §SC-004, §SC-005, Plan §Droits]

## Scenario Coverage

- [ ] CHK020 Les cas vides sont-ils couverts (aucun intervenant, aucun rendez-vous ce jour, aucune absence) avec leurs textes ? [Coverage, Spec §US2-5]
- [ ] CHK021 Les saisies simultanées d'absences qui se chevauchent sont-elles couvertes ? [Coverage, Spec §Edge Cases, §FR-013]
- [ ] CHK022 Le retrait d'une absence déjà retirée, ou d'une absence qui n'existe pas, a-t-il un comportement défini ? [Coverage, contracts/routes.md]
- [ ] CHK023 Le refus pour un technicien est-il exigé en lecture et en écriture, sur chaque nouvelle adresse ? [Coverage, Spec §US5, §FR-021]

## Edge Case Coverage

- [ ] CHK024 Les changements d'heure et le fuseau de Zurich sont-ils traités ? [Edge Case, Spec §Edge Cases]
- [ ] CHK025 Plus de 12 intervenants, ou deux mêmes initiales, sont-ils traités ? [Edge Case, Spec §Edge Cases, §FR-009, §FR-011]
- [ ] CHK026 Une intervention ou une absence à cheval sur deux mois, et les bornes de navigation (2000 à 2100), sont-elles traitées ? [Edge Case, Spec §Edge Cases, contracts/routes.md]

## Non-Functional and Privacy

- [ ] CHK027 L'interdiction des motifs de santé est-elle garantie par la forme des données (choix fermés, aucun champ libre) et pas seulement par une consigne ? [Privacy, Spec §FR-012, data-model.md]
- [ ] CHK028 Le journal évite-t-il les noms et ne garde-t-il que des codes et des identifiants ? [Privacy, data-model.md §Journal]
- [ ] CHK029 Les exigences d'accessibilité nomment-elles le texte pour lecteurs d'écran du mois et les cibles de 44 px ? [Accessibility, Spec §FR-002, §FR-023]
- [ ] CHK030 Le déploiement sans interruption est-il garanti par des migrations additives nommées ? [Operations, Spec §FR-025, Plan §Migrations]

## Passe de l'auteur (13.12.2026)

Faite avant les tâches ; les cases restent au relecteur. Écarts trouvés et corrigés : CHK022 (retrait d'une absence déjà retirée : message, rien ne change ; inexistante : 404) ajouté au plan et aux routes ; CHK013 (combinaisons des états) détaillé dans le plan, étapes 1 à 5 ; CHK005 (attribution des couleurs non journalisée) écrit dans data-model.md. Aucun autre écart.
