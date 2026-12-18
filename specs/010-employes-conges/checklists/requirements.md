# Specification Quality Checklist: Employés, congés et jours fériés

**Purpose**: Validate specification completeness and quality before proceeding to planning
**Created**: 2026-12-18
**Feature**: [spec.md](../spec.md)

## Content Quality

- [x] No implementation details beyond the names the lot imposes (application `staff`, point d'appel `notify_leave_decision`)
- [x] Focused on user value and business needs (B-43, B-52, D-098 à D-100)
- [x] Written for non-technical stakeholders (français simple)
- [x] All mandatory sections completed

## Requirement Completeness

- [x] No [NEEDS CLARIFICATION] markers remain (11 questions tranchées par l'option recommandée, D-180 à D-189)
- [x] Requirements are testable and unambiguous (FR-001 à FR-024)
- [x] Success criteria are measurable (SC-001 à SC-007)
- [x] Success criteria are technology-agnostic (sauf le parcours E2E et les planches, preuves du lot)
- [x] All acceptance scenarios are defined (US1 à US6)
- [x] Edge cases are identified (week-ends, décision tardive, compte désactivé, changement de rôle, canton changé, envoi double)
- [x] Scope is clearly bounded (notifications F2, heures F6, documents hors lot ; lien « Profil » après C2)
- [x] Dependencies and assumptions identified (planning 002, look C1 et C2, purge de F3)

## Feature Readiness

- [x] All functional requirements have clear acceptance criteria
- [x] User scenarios cover primary flows (fiche, demande et décision, jours fériés, solde, conservation, téléphone)
- [x] Feature meets measurable outcomes defined in Success Criteria
- [x] No implementation details leak into specification

## Notes

- Droits : un technicien ne voit que ses demandes (403 sur les pages du bureau, 404 sur l'objet d'un autre) ; jamais de prix.
- Données : migration additive seulement ; rien n'est effacé tant que la Direction n'a pas choisi la durée (D-075).
