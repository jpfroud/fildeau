# Definition of Done — Entreprise

**Application multi-profils :** lire `docs/engineering/active-profile.md` et `starter.project.json`. Les adaptations explicites du profil actif prévalent sur les exigences Entreprise non pertinentes ; les contrôles de sécurité minimaux et les approbations restent obligatoires. Pour Codex, suivre `docs/engineering/codex.md` pour les installations, skills et revues ; ne pas exécuter les instructions Claude littéralement.

Pour chaque changement significatif :

- [ ] Spec/acceptation et décision métier applicables identifiées ; aucune inconnue bloquante ; non-objectifs respectés.
- [ ] Code proportionné, architecture et droits côté serveur respectés ; changement documenté ; ADR si décision structurante.
- [ ] Tests unitaires/intégration adaptés, cas négatifs et régression ; E2E des parcours modifiés ; pas de baisse de protection injustifiée.
- [ ] Revue GStack et revue indépendante selon risque ; QA réelle si applicable ; constats bloquants corrigés ou exception humaine approuvée.
- [ ] CI complète sur le SHA de la PR, scans, build et agrégat requis réussis ; rapports consultables ; aucune exception non approuvée ou expirée.
- [ ] Migrations/configuration/observabilité et procédures adaptées ; aucun secret ou donnée client réelle ; documentation et plan mis à jour.
- [ ] Résultat démontré, tests/preuves listés, risques résiduels explicites. Approvals humains lorsque requis. Une PR prête n'est pas une release prod.

Cocher seulement sur preuve. Une case hors périmètre exige une justification ; la validation humaine n'est jamais remplie par un agent. Pour la production utiliser également release-checklist.md.
