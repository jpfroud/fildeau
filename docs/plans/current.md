# Plan actif et passage de relais

Étape : **bootstrap et discovery faits ; décisions d'infrastructure de JP prises ; dépôt public. Aucun code applicatif.** Dernière mise à jour : 11.12.2026 (session Claude Code de JP).

## Règle du dépôt public

Aucun document métier, nom de client, donnée réelle ni détail d'infrastructure (hôte, IP) dans Git. Ils sont dans le dossier Drive privé « Fildeau — documents métier » (discovery B-01 à B-80, sources, brief complet, versions complètes du cadrage et des décisions, fiche d'exploitation du VPS, sources brutes), lisible avec le connecteur Google Drive. Copies locales dans `.local/` (ignoré).

## État vérifié

- Projet généré par AI Production Starter **0.2.1** (commit `3ec0a93`), profil **production**, agent **claude**. Contrôles locaux : `check_starter.py` OK, 12/12 tests `tests/starter`, `test_hook.cjs` OK.
- **GStack 1.110.3.0** global, mode team **required** (hook `check-gstack.cjs` testé hors runtime Claude) ; partage d'apprentissages entre projets désactivé.
- **Spec Kit 1.5.0** (intégration claude, scripts `sh`) ; constitution 1.0.0 générée, **non ratifiée**.
- Claude Code **2.1.345** (application de bureau ; pas de CLI `claude` dans le PATH, d'où `preflight.py` « MISSING »).
- Discovery terminée, entretien compris (transcription automatique lue le 11.12.2026).
- Dépôt `https://github.com/jpfroud/fildeau` **public**, repris avec un historique propre (sans document métier). L'ancien dépôt privé, renommé `fildeau-archive-prive`, garde l'historique initial ; JP peut le supprimer.
- VPS dédié à Fildeau, relevé dans l'espace client OVH (fiche « Exploitation » sur le Drive) ; réinstallé le 11.12.2026 avec la clé SSH `fildeau-ovh` (créée sur le poste de JP) ; **accès SSH par clé vérifié** le 11.12.2026. Durcissement du serveur à faire en L0 (état constaté sur la fiche Exploitation).

## Prochaine session (à ouvrir sur CE dossier `fildeau`)

1. `/starter-resume`, `git status`, `git log --oneline -5`.
2. Finir le bootstrap à moindre coût : rappel `enterprise-context` injecté, un skill GStack qui passe le hook ; compléter `docs/quality/bootstrap-report.md`.
3. Obtenir de JP, en un message court : validation du cadrage V1 et de la stack (D-001, D-002), des propositions D-020 à D-022, ratification de la constitution. Ne rien coder avant.
4. Puis V1 : `/speckit-specify` (CA-1 à CA-12) → `/speckit-clarify` → `/speckit-plan` + une seule `plan-eng-review` → `/speckit-tasks` → livraisons L0 à L6, une PR par livraison. En L0 : protection de la branche `main` avec le gate « CI Success » obligatoire (gratuit en public).

## Économie de crédits et style (demandes de JP)

- Pas d'`office-hours` ni d'`autoplan` : la discovery est faite (annoncer l'exception) ; une seule revue de plan pour V1.
- `review` sur chaque PR ; `qa` aux jalons L3 et L6 ; `cso` une fois avant d'ouvrir le dev partagé au client.
- Lire les documents utiles à la tâche, pas tout le dépôt ni les sources brutes (synthèse dans la discovery du Drive).
- Réponses courtes et directes ; ne demander à JP que ce qui exige sa confirmation ou sa validation.

## Décisions et bloquants

Décidé par JP le 11.12.2026 (`decisions.md`) : dépôt public sans GitHub Pro (D-005) ; rester chez OVH, en France (D-008) ; nom OVH du VPS en attendant le domaine du client (D-010) ; stockage externe des sauvegardes reporté, mais obligatoire avant les premières données réelles (D-009) ; JP responsable de maintenance pendant le développement et le pilote (D-013) ; VPS dédié et clé SSH dédiée (D-019) ; partage GStack entre projets désactivé (D-004).

Attendu de JP : validation de D-001, D-002 et D-020 à D-022, ratification de la constitution.

## État des tests et CI

Seul le workflow `Starter checks` existe (contrôle du socle, pas du produit). Aucune CI applicative.

Mettre à jour avant fin de session et compaction. Ne pas y copier de données ou de secrets.
