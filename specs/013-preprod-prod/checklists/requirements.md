# Specification Quality Checklist: Préproduction et mise en production

**Purpose**: Validate specification completeness and quality before proceeding to planning
**Created**: 2026-12-19
**Feature**: [spec.md](../spec.md)

## Content Quality

- [x] No implementation details (languages, frameworks, APIs)
- [x] Focused on user value and business needs
- [x] Written for non-technical stakeholders
- [x] All mandatory sections completed

## Requirement Completeness

- [x] No [NEEDS CLARIFICATION] markers remain
- [x] Requirements are testable and unambiguous
- [x] Success criteria are measurable
- [x] Success criteria are technology-agnostic (no implementation details)
- [x] All acceptance scenarios are defined
- [x] Edge cases are identified
- [x] Scope is clearly bounded
- [x] Dependencies and assumptions identified

## Feature Readiness

- [x] All functional requirements have clear acceptance criteria
- [x] User scenarios cover primary flows
- [x] Feature meets measurable outcomes defined in Success Criteria
- [x] No implementation details leak into specification

## Notes

- Première passe (19.12.2026) : quatre points corrigés dans la spécification. La marque des données fictives ne s'écrit plus dans la base de la production (contrôle par comptage des comptes non fictifs en préproduction). Les « pages principales » deviennent « chaque lien du menu principal du rôle ». La règle de mémoire est chiffrée (1 Go laissé au système). Un scénario couvre l'installation de la préproduction (FR-021).
- Vocabulaire d'exploitation : les noms `deploy`, `rollback`, `deploy-maintenance`, `RESULT`, les codes de sortie et `main` sont ceux que JP lit dans le bouton et les résumés de run (même usage que la spécification 006). Aucun langage, cadriciel ni produit n'est imposé.
- Point à trancher par JP, pas par une clarification : la constitution (principe V) interdit le déploiement automatique en production, alors que D-116 le propose après la préproduction. Le lot garde le comportement de D-078 jusqu'à la mise en production et le liste « Pour JP » (FR-020).
