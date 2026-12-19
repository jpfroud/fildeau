# Specification Quality Checklist: Groupes de discussion

**Purpose**: Validate specification completeness and quality before proceeding to planning
**Created**: 2026-12-19
**Feature**: [spec.md](../spec.md)

## Content Quality

- [x] No implementation details beyond the names the lot imposes (application `chat`, point d'appel des notifications de F2, CSP, migrations compatibles : règles du programme)
- [x] Focused on user value and business needs (B-54, [F220], [F227], D-107)
- [x] Written for non-technical stakeholders (français simple)
- [x] All mandatory sections completed

## Requirement Completeness

- [x] No [NEEDS CLARIFICATION] markers remain (choix recommandés appliqués ; questions ouvertes listées pour le client)
- [x] Requirements are testable and unambiguous (FR-001 à FR-026)
- [x] Success criteria are measurable (SC-001 à SC-008)
- [x] Success criteria are technology-agnostic (sauf le parcours E2E et les planches, preuves du lot)
- [x] All acceptance scenarios are defined (US1 à US5)
- [x] Edge cases are identified (envois simultanés, archivage ou retrait pendant l'écriture, compte désactivé, session terminée, page cachée, message vide, HEIC, groupe d'un seul membre)
- [x] Scope is clearly bounded (ni appel, ni vocal, ni vidéo, ni accusé de lecture, ni modification ; sous-traitants avec F11 ; recherche avec F8 ; conservation à fixer avec le client)
- [x] Dependencies and assumptions identified (notifications F2, pièces jointes de la V1, accueil du téléphone D-119, look C1 et C2)

## Feature Readiness

- [x] All functional requirements have clear acceptance criteria
- [x] User scenarios cover primary flows (groupe et membres, écrire et lire, être prévenu, retirer, archiver)
- [x] Feature meets measurable outcomes defined in Success Criteria
- [x] No implementation details leak into specification

## Notes

- Droits : seuls les membres lisent et écrivent (403 sinon, Direction comprise) ; un technicien ne gère aucun groupe ; aucun prix.
- Données : rien n'est supprimé, sauf le retrait d'un message par son auteur (texte et fichiers effacés) ; la durée de conservation reste une question pour le client.
- Notifications : le texte des appareils reste « Nouveau message » (règle de F2 : le type seulement).
