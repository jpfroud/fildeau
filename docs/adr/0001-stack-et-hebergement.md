# ADR-0001 — Stack applicative et hébergement

Statut : accepté
Date : 2026-12-11 ; auteur : Claude (session de JP) ; validateur : JP (D-002, réponse du 11.12.2026)

## Contexte et contraintes

Une dizaine d'utilisateurs, bureau et téléphone, données personnelles (nLPD), maintenance future par un client non développeur assisté par IA, VPS OVH en France (D-008), aucun budget d'outillage (D-005).

## Options et compromis (coût, exploitation, sécurité, réversibilité)

- Django + HTMX : comptes, droits, formulaires, migrations intégrés ; peu de dépendances ; pas de chaîne JavaScript.
- SPA (Next.js ou équivalent) + API : plus de pièces mobiles et de mises à jour, deux bases de code.
- Application native : stores, double code ; écartée (D-011).
- Low-code : limité pour le terrain et les règles de droits.

## Décision et raisons

Django 5.2 LTS (Python 3.14), pages rendues côté serveur + HTMX servi localement, PostgreSQL 18, Docker Compose sur le VPS (gunicorn, PostgreSQL, Caddy pour HTTPS automatique), sauvegardes restic, CI GitHub Actions avec gate « CI Success ». Détails et versions : `specs/001-v1-intervention-complete/research.md`.

## Conséquences, risques et mesures compensatoires

- Fin du support de Django 5.2 en avril 2028 : migration vers la LTS suivante planifiée au backlog technique.
- Un seul serveur : pas de haute disponibilité ; interruption < 2 min par mise à jour acceptée (spec, SC-012). Révisé le 13.12.2026 : mises à jour sans interruption sur ce même serveur (D-071, ADR-0004).
- HTTPS sur le nom OVH soumis à la limite Let's Encrypt partagée (D-010) : repli sur un sous-domaine du client.

## Validation / preuve / mécanisme de rollback

Validation par la CI (jobs et gate) et le déploiement L0. Réversibilité : monolithe sans dépendance propriétaire ; données en PostgreSQL et fichiers standard, exportables.

## Liens vers specs et ADR associés

`specs/001-v1-intervention-complete/plan.md`, ADR-0002, `docs/project/decisions.md` (D-002, D-005, D-008, D-010).
