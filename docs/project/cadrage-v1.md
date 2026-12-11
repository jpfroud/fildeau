# Cadrage du premier incrément — « une intervention complète »

Statut : **validé par JP le 11.12.2026** (D-001, avec D-020 à D-022), à présenter au client. Spécification : `specs/001-v1-intervention-complete/spec.md`. Besoins détaillés et provenance : discovery sur le Drive privé.

## 1. Valeur visée et critère de succès

La direction sait, sans téléphoner ni fouiller les messageries : ce qui est **à planifier**, **qui intervient** et quand, **ce qui a été fait** (heures, matériel, photos, compte rendu) et **ce qui reste à facturer**. Critère transverse : le moins d'opérations possible pour chacun, tout ce qui peut être automatique l'est (répertoire alimenté par la saisie, statuts qui avancent seuls, listes déjà filtrées).

## 2. Parcours couvert (démonstration de bout en bout)

1. **Bureau — nouvelle demande** (appel ou e-mail) : demandeur (régie, propriétaire ou particulier), lieu (immeuble → logement ou partie commune), contact sur place, destinataire de la facture (par défaut le demandeur), référence du bon, description, pièces jointes (PDF du bon, photos). Les régies, adresses, logements et locataires existants sont proposés pendant la frappe ; les nouveaux sont créés automatiquement dans le répertoire.
2. **Bureau — planification** : date avec heure de début/fin, ou demi-journée/journée ; un ou plusieurs techniciens. Planning de la semaine par technicien et liste « À planifier ».
3. **Technicien — téléphone** : « Aujourd'hui » et « À venir » ; fiche avec adresse (lien itinéraire), contact (appel en un geste), description, bon et documents.
4. **Technicien — saisie** : heures par technicien et par jour (début/fin ou durée ; boutons « Démarrer / Terminer » qui préremplissent l'heure), matériel (quantité, unité, libellé, avec suggestions), photos prises depuis le téléphone, compte rendu (texte, dictée du clavier). Fin : « Terminée » ou « À poursuivre » avec motif.
5. **Bureau — contrôle** : le dossier est corrigible par le bureau, chaque modification est journalisée. Les interventions terminées apparaissent automatiquement dans « À facturer » ; « À poursuivre » apparaît dans « À reprogrammer ».
6. **Bureau — facturation dans bexio** : le bureau saisit le numéro de facture bexio → « Facturée » ; ou « Non facturable » avec motif.
7. **Rapport exportable** : export Excel (et CSV) des interventions filtrées (à facturer, période, demandeur) et **rapport PDF d'intervention** (infos, heures, matériel, compte rendu, photos) à joindre à la facture ou à envoyer à la régie.

Priorité normale ou urgente choisie à la création : badge et tri (D-021). Statuts : À planifier → Planifiée → En cours → À poursuivre / Terminée → Facturée ou Non facturable (+ Annulée). Le technicien ne voit que Planifiée, En cours, À poursuivre et Terminée.

## 3. Rôles et droits (contrôlés côté serveur, testés par des cas négatifs)

| Rôle | Accès V1 |
|---|---|
| Direction (dirigeants) | Tout, y compris comptes utilisateurs et réglages ; bureau et téléphone |
| Bureau (secrétariat) | Demandes, planning, répertoire, contrôle, facturation, exports ; pas la gestion des comptes |
| Technicien | Uniquement **ses** interventions (passées et à venir) et leurs documents ; aucune info de facturation, de statut « à facturer » ni de prix ; pas de répertoire global |

Hors V1 : sous-traitants (accès externe limité), double authentification (prévue avant la production).

## 4. Critères d'acceptation (à transformer en spec Spec Kit)

- CA-1 Une demande téléphonique complète se saisit en moins de 2 minutes ; un lieu ou contact inconnu est créé sans écran supplémentaire.
- CA-2 Une pièce jointe (PDF ou image, 20 Mo max.) est visible par le bureau et, si elle est marquée « visible par le technicien » (décoché par défaut pour le bon de régie, D-020), par les seuls techniciens affectés.
- CA-3 Une intervention à plusieurs techniciens apparaît dans le planning et sur le téléphone de chacun.
- CA-4 Un technicien ne peut ni lister ni ouvrir (URL directe) une intervention d'un autre, une page bureau ou une donnée de facturation.
- CA-5 Sur téléphone, un technicien saisit heures, matériel, photos et compte rendu puis termine en peu d'actions, sans formation.
- CA-6 Toute correction du bureau est tracée (qui, quand, avant/après).
- CA-7 « À facturer » liste exactement les interventions terminées non facturées ; la saisie d'une référence bexio les fait passer en « Facturée ».
- CA-8 Export Excel/CSV de la liste filtrée et PDF par intervention, sans aucune donnée d'une autre entreprise ni d'un autre environnement.
- CA-9 L'historique d'un immeuble ou d'un logement liste ses interventions, y compris après changement de locataire.
- CA-10 **Après une mise à jour avec migration, une intervention existante et ses pièces jointes sont intactes** (test automatisé en CI + preuve sur le dev partagé).
- CA-11 Sauvegarde quotidienne hors du VPS (base + fichiers) et restauration vérifiée automatiquement ; exercice manuel documenté.
- CA-12 HTTPS uniquement, connexion obligatoire, comptes individuels, blocage temporaire après échecs répétés.

## 5. Choix techniques recommandés (à valider, deviendront des ADR)

| Sujet | Recommandation | Pourquoi | Alternatives écartées |
|---|---|---|---|
| Application | **Django 5.2 LTS** (Python), pages rendues côté serveur + **HTMX** pour l'interactivité, installable sur l'écran d'accueil (PWA) | Authentification, droits, formulaires, migrations et back-office intégrés ; support LTS jusqu'en avril 2028 ; peu de dépendances et pas de chaîne JavaScript à maintenir : idéal pour une maintenance assistée par IA | Next.js/SPA (plus de pièces mobiles et de mises à jour), application native (stores, double code), low-code (limité pour le terrain et les règles) |
| Base | **PostgreSQL** (version stable courante) | Robuste, sauvegarde standard (`pg_dump`), migrations transactionnelles | SQLite (possible mais moins adapté aux accès concurrents et aux restaurations partielles) |
| Fichiers | Disque persistant du VPS hors du répertoire applicatif, servis par l'application après contrôle des droits ; photos redimensionnées | Simple, sauvegardé avec la base | Stockage objet direct (utile plus tard) |
| Exports | Excel via openpyxl, PDF via WeasyPrint | Bibliothèques mûres | — |
| Exécution | **Docker Compose** sur le VPS : application (gunicorn), PostgreSQL, **Caddy** (HTTPS Let's Encrypt automatique) | Reproductible, mêmes images en CI et sur le serveur | Kubernetes (disproportionné) |
| Sauvegardes | **restic** chiffré vers un stockage S3 hors du VPS (recommandé : Infomaniak, en Suisse) : `pg_dump` + fichiers chaque nuit, rétention 7 j / 4 sem. / 12 mois, vérification et **test de restauration automatique** hebdomadaire | Chiffré, incrémental, vérifiable | Snapshots OVH seuls (même fournisseur, pas granulaires) |
| CI/CD | GitHub Actions : qualité (ruff), tests (pytest, PostgreSQL éphémère), E2E Playwright (mobile + bureau), sécurité (pip-audit, Bandit/Semgrep, Gitleaks, Trivy), SBOM, image unique, gate « CI Success » ; Dependabot pip/docker/actions | Outils gratuits pour dépôt privé (CodeQL ne l'est pas) | — |
| Déploiement | Déclenché manuellement (bouton) avec la même image que la CI : sauvegarde → **répétition des migrations sur une copie restaurée** → migration → contrôle de santé ; retour arrière vers l'image précédente | Protège les données du client à chaque mise à jour | Déploiement automatique sur chaque commit |
| Sécurité | Comptes individuels, mots de passe forts (Argon2), blocage après échecs, cookies sécurisés, HSTS, journal d'audit, droits par objet | ASVS niveau 2 proportionné (données personnelles de locataires) | — |

## 6. Environnements et durabilité des données

| Environnement | Données | Règles |
|---|---|---|
| Local (poste de JP) | Fictives générées par une commande dédiée | Docker Compose ; jeu de démo reproductible |
| Test / CI | Fictives, éphémères | Détruit à chaque run |
| **Dev partagé** (VPS) | **Réelles, durables dès le premier jour** | HTTPS + authentification ; base et fichiers sur des volumes hors des déploiements ; **jamais** de remise à zéro, de suppression de volume ni d'injection de démo (garde-fous dans le code et les scripts, testés) ; sauvegarde avant chaque déploiement |
| Production (plus tard) | Reprises du dev partagé | Procédure documentée : sauvegarde → restauration → contrôles (comptages, empreintes des fichiers) → bascule DNS → dev conservé en lecture seule pendant la période de retour arrière |

Secrets (`.env` du serveur, clés), sauvegardes et données clients restent hors de Git. La clé de chiffrement des sauvegardes doit être conservée hors du VPS (gestionnaire de mots de passe de JP **et** du client) : sans elle, les sauvegardes sont illisibles.

## 7. Découpage en petites livraisons utilisables

Voir `docs/plans/backlog.md` (L0 à L6). Chaque livraison est déployée sur le dev partagé et montrable au client.

## 8. Maintenance assistée par IA pour le client (proposition)

Le client n'est pas développeur et n'aura pas de développeur attitré. Proposition, à confirmer :

1. **Tout passe par GitHub et la CI** : le client demande en français, dans Claude (téléphone ou PC, abonnement Pro) relié au dépôt, une évolution ; Claude produit une branche et une PR testée, avec un résumé « Ce qui change pour vous ». Rien n'est déployé sans un bouton de déploiement explicite et les contrôles automatiques au vert.
2. **Mises à jour de sécurité automatiques** : Dependabot propose chaque semaine les mises à jour groupées ; fusion automatique des correctifs mineurs seulement si la CI complète est verte ; le reste attend une validation.
3. **Bilan mensuel en langage simple** : une tâche planifiée (routine Claude Code dans le cloud, à vérifier sur l'abonnement Pro) ouvre un ticket « Bilan de maintenance » : sauvegardes et test de restauration, alertes de sécurité, mises à jour en attente, erreurs, avec les actions recommandées. Elle ne fusionne ni ne déploie rien.
4. **Surveillance** : contrôle de disponibilité et de fraîcheur des sauvegardes (service gratuit type UptimeRobot/Healthchecks) qui alerte par e-mail.
5. **Instructions dédiées** dans `CLAUDE.md` (« mode client ») et un guide `docs/client/` : comment demander une évolution, quoi vérifier, quoi ne jamais faire.
6. **Responsable de maintenance** pendant le pilote : JP (escalade), à formaliser.

## 9. Ce qu'il faut en plus du VPS et de Claude

Mise à jour du 11.12.2026 (décisions de JP, voir `decisions.md`) : démarrage avec Claude, le VPS OVH et GitHub gratuit, dépôt public (D-005) ; nom OVH du VPS en attendant le domaine (D-010) ; stockage externe des sauvegardes reporté, mais obligatoire avant les premières données réelles (D-009).

| Besoin | Obligatoire ? | Coût indicatif | Qui |
|---|---|---|---|
| Accès SSH au VPS (adresse, utilisateur, clé) | Oui | — | JP |
| Nom de domaine : sous-domaine du domaine du client (ex. `app.<domaine>`) ou, provisoirement, le nom fourni par OVH (`vps-….vps.ovh.net`) | Oui pour HTTPS | 0 (sous-domaine) ou ~10–15 CHF/an | Client / JP |
| Stockage S3 hors VPS pour les sauvegardes (Infomaniak Object Storage, Suisse) | Oui | ~1–4 CHF/mois selon volume | Compte au nom de l'entreprise |
| Gestionnaire de mots de passe partagé (clé des sauvegardes, comptes admin) | Fortement recommandé | 0 (ex. Bitwarden gratuit) | JP + client |
| GitHub Pro (protection de branche et checks obligatoires sur dépôt privé) | Recommandé | 4 $/mois | JP |
| Surveillance de disponibilité | Recommandé | 0 (offres gratuites) | JP |
| Plus tard : envoi d'e-mails (Infomaniak), Claude Pro pour le client | Non (V1) | — | — |

## 10. Validations nécessaires avant de coder

Périmètre et critères (sections 2–4), choix techniques (5), environnements et localisation des données (6), découpage (7), modèle de maintenance (8), dépenses (9). Les questions correspondantes sont dans `decisions.md`.
