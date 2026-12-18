# Specification Quality Checklist: Notifications et urgences

**Purpose**: Validate specification completeness and quality before proceeding to planning
**Created**: 2026-12-18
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

- Première passe (18.12.2026) : deux points corrigés avant de cocher. FR-017 laissait une intervention « À poursuivre » sans intervenant dès la proposition, ce qui contredisait ses intervenants gardés ; la proposition ne touche plus à rien avant la prise, et la prise remplace les intervenants (FR-018). Un cas limite affirmait une règle de la V1 non vérifiée (rendez-vous après minuit) ; il s'appuie maintenant sur D-032 (heures valables dans un même jour). La spécification parle des « services de notification des navigateurs » sans nommer de technique : le protocole, les clés et la tâche périodique de l'alerte vont dans le plan.
- Revue GStack (18.12.2026), intégrée : ce qu'un technicien voit d'une proposition ouverte, et jusqu'à quand (FR-026, SC-006) ; le renvoi relance le délai d'alerte, une alerte par envoi ou renvoi (FR-020, FR-021) ; l'alerte après un arrêt du serveur (cas limite) ; le rappel du rendez-vous et des intervenants remplacés (FR-015).
- Aucun marqueur [NEEDS CLARIFICATION] : consigne de JP du 18.12.2026 (avancer avec les choix recommandés). Les sept clarifications tranchées sont dans « Clarifications » ; les questions pour le client et les choix appliqués, dans « Questions pour le client » et « Assumptions » ; décisions D-095 et D-096, à valider au premier usage. D-096 tranche D-015, resté ouvert depuis le 11.12.2026.
- Dépendances : F1 (spécification 003) part avant dans l'ordre recommandé (mêmes écrans du terrain ; l'objet de l'intervention titre les notifications) ; le style vient du lot look (cloche, tableau de bord).
