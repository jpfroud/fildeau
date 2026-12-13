# Backlog priorisé

État au 12.12.2026. **V1 livrée** : L0 à L5 fusionnées et déployées sur le dev partagé, L6 (clôture) en PR ; premier usage réel par le client ensuite (T092). L'ordre après V1 est **une proposition à décider avec le client**. Chaque élément significatif passe par le cycle Spec Kit (`docs/engineering/workflow.md`). Les identifiants B-xx renvoient à la discovery (Drive privé).

## V1 — une intervention complète (cadrage : `docs/project/cadrage-v1.md`)

| Ordre | Livraison | Contenu | Montrable au client | Besoins |
|---|---|---|---|---|
| L0 | Socle durable | Projet Django, PostgreSQL, Docker Compose local ; CI complète et gate « CI Success » ; image unique ; déploiement sur le dev partagé (HTTPS, comptes, rôles) ; durcissement du serveur (SSH par clé seulement, pare-feu, mises à jour de sécurité) ; volumes persistants ; sauvegarde restic (locale, puis hors VPS avant les premières données réelles, D-009) + test de restauration ; sauvegarde avant déploiement ; garde-fous anti-remise à zéro ; runbook court | Page de connexion et compte du client | CA-10 à CA-12 |
| L1 | Demande et répertoire | Création d'une demande (demandeur, lieu, contact, destinataire facture, description, référence du bon, pièces jointes) ; répertoire régie → immeuble → logement / partie commune alimenté automatiquement, suggestions ; historique des occupants | Le bureau saisit ses vraies demandes | B-01–B-05, B-11, B-51 |
| L2 | Planification | Rendez-vous à l'heure ou demi-journée/journée ; un ou plusieurs techniciens ; planning de la semaine ; liste « À planifier » ; tableau de bord simple | Le planning de la semaine | B-20–B-22 |
| L3 | Téléphone du technicien | « Aujourd'hui / À venir », fiche (itinéraire, appel, documents) ; heures (préremplies par Démarrer/Terminer), matériel, photos, compte rendu ; Terminée / À poursuivre + motif | Un technicien traite une intervention réelle | B-30, B-31, B-33, B-34, B-08, B-09 |
| L4 | Contrôle et facturation | Correction du dossier avec journal ; « À facturer », « À reprogrammer » ; référence bexio → Facturée ; Non facturable | Ce qui reste à facturer | B-06, B-07, B-37, B-58 (manuel) |
| L5 | Rapport exportable | Export Excel/CSV filtré ; rapport PDF d'intervention avec photos | Fichiers utilisables dans bexio | B-36, B-74 |
| L6 | Clôture V1 | Parcours de démonstration complet, preuve de conservation après mise à jour, instructions déployer/sauvegarder/restaurer, limites connues, propositions pour le client | Démo de bout en bout | CA-1 à CA-12 |

## Limites connues de la V1 (12.12.2026, L6)

Reprogrammation d'un rendez-vous d'un jour (ISSUE-001) : corrigée en L6 (D-058), retirée de cette liste.

À dire au client avant le premier usage ; le guide du client les reprend en mots simples.

| Limite | Effet pour le client | Proposition |
|---|---|---|
| Photos envoyées en taille réelle, réduites sur le serveur | Sur une 4G faible, une photo de téléphone met de longues secondes à partir (mesure dans `current.md`) | Réduire la photo dans le téléphone avant l'envoi, si l'essai le demande (D-061) |
| Photo HEIC d'iPhone refusée avec un conseil ; appareil photo et écran d'accueil jamais essayés sur de vrais téléphones | Réglage « Le plus compatible » de l'iPhone à conseiller | Vérifier au premier usage (T092) |
| CSV : sur un poste en français de France, les dates restent du texte dans Excel ; numéros `AAAA-NNNN` intacts (essai Excel du 12.12.2026) | Trier par date dans Excel avec le CSV ne marche pas | Utiliser le fichier tableur (.xlsx), qui garde de vraies dates ; vérifier sur le poste du client (D-060) |
| Pas de double authentification | Un mot de passe deviné ou réutilisé suffit (limites d'essais en place) | Avant la production (ci-dessous) ; risque à accepter par JP pour l'essai (D-063) |
| Un seul serveur ; restauration sur un nouveau serveur jamais répétée en entier ; retour arrière exercé seulement en tests | Après une panne grave, la reprise dépend de JP | Essai sur un serveur temporaire (coût à accepter par JP) ; exercice du retour arrière par le bouton, sans coût |
| Points bas reportés : `HEAD` refusé (405), logo absent du disque affiché cassé, pas d'icône d'onglet, choix vide « --------- » du rôle, journal modifiable par le rôle de l'application (B3 de la revue de sécurité de L6 : à changer en deux temps sur la base réelle, avant la production, D-070 ; exception EXC-01 proposée, au plus tard le 31.03.2027), index du journal par intervention ; compléments facultatifs de la revue de L6 : plafond de plages d'heures par intervenant et par jour (B1, le rapport PDF ne bloque plus), limite de mémoire du service `db` (B4), logo décodé hors du tour des photos (Direction seulement, 16 Mpx au plus, D-065) | Aucun effet visible au quotidien | Lot technique après V1 (D-059) ; le conteneur `app` est borné depuis L6 (D-067) |
| Signature du client, urgences, import des e-mails, chronométrage avancé, API bexio : hors V1 | Ces besoins restent sur papier ou à la main | Ordre proposé ci-dessous |

## Après V1 — ordre proposé, à décider avec le client

Proposition de L6 (D-064) : d'abord un **petit lot de stabilisation** issu du premier usage (retours de T092, photo réduite dans le téléphone si besoin, rôles de la base pour le journal, D-070), puis l'ordre ci-dessous, inchangé ; la double authentification et la préproduction avant tout passage en production.

| Rang proposé | Élément | Pourquoi à ce rang | Besoins |
|---|---|---|---|
| 1 | Signature du client (absent / refus) | Complète le bon de travail ; demandé explicitement | B-35 |
| 2 | Urgences : envoi à un technicien, accusé « J'ai pris connaissance », notifications (web push) | Activité 24/24 ; fonctionnement à trancher (D-015) | B-42, B-23 |
| 3 | Import automatique des e-mails/PDF des régies | Supprime la ressaisie et le circuit papier → messagerie | B-57 |
| 4 | Chronométrage avancé : 8 h/jour, durée prévue, chronomètre commun, urgences sans double comptage, validation hebdomadaire | Fiabilise les heures facturables | B-32, B-40, B-41 |
| 5 | Intégration API bexio (contacts, brouillon de facture) | Évite la double saisie ; demande des accès bexio | B-58 |
| 6 | Chantiers en plusieurs phases | Gros module ; après stabilisation des dépannages | B-50 |
| 7 | Congés, absences, jours fériés — **en partie fait** (lot 002, planning par mois et par jour, 13.12.2026) : absences (congé, formation, autre) et horaires de l'entreprise faits ; restent les jours fériés et les suites ci-dessous | Planning réaliste | B-43, B-52 |
| 8 | Récurrences (entretiens périodiques) | | B-10 |
| 9 | Accès sous-traitants | Droits externes à concevoir | B-59 |
| 10 | Dépôt / gestion des stocks | | B-56 |
| 11 | Géolocalisation (téléphone ou traceurs) | Questions de vie privée des employés | B-53 |
| — | Groupes de discussion, Tableaux/Excel, rapport rédigé par IA, thèmes de couleurs, marque blanche / multi-entreprises, applications des stores | À réévaluer selon l'usage réel | B-54, B-55, B-60, B-72, B-73 |

### Suites du planning par mois et par jour (spécification 002, à décider avec le client)

- **Effacement des absences anciennes** : rien n'est effacé aujourd'hui ; durée de conservation à fixer avec le client (question 6 de la spécification, D-075), puis effacement automatique et journalisé.
- **Choix manuel des couleurs d'un intervenant par la Direction** : aujourd'hui automatique et stable (D-073) ; à faire si le client le demande (question 3).
- **Horaires par intervenant (temps partiels, jours fixes)** : aujourd'hui une absence ou un jour fermé en tient lieu (D-076).

## Technique et exploitation (hors fonctionnalités)

- **Fait (PR 17, ADR-0004) — Déploiement sans interruption (D-071, exigence de JP), en priorité, tôt dans le premier usage** : remplacement progressif de l'application comme un `rollout restart` (nouvelle version saine avant l'arrêt de l'ancienne, arrêt gracieux, Caddy qui retient les requêtes pendant la bascule) ; sauvegarde vérifiée prise application en marche ; migrations compatibles avec la version en service ; contrôle des empreintes sur la répétition ; même chemin pour le retour arrière. Preuve : des requêtes continues (lectures et envois) pendant un déploiement et un retour arrière, sans erreur ni saisie perdue. D'ici là : déployer hors des heures de travail.
- Double authentification pour Direction et Bureau (avant la production).
- Préproduction et procédure de reprise des données dev → production avec retour arrière (avant la production).
- Surveillance de disponibilité et de fraîcheur des sauvegardes ; bilan de maintenance mensuel en langage simple (routine planifiée).
- « Mode client » dans `CLAUDE.md` et guide `docs/client/` (demander une évolution, vérifier, déployer).
- Contribution générique au starter : test du lanceur dépendant de l'encodage Windows (`read_text()` sans `encoding`), sans données client.
- Rendre public le paquet GHCR de l'image (le dépôt l'est déjà) : plus de jeton à transmettre au serveur pour tirer l'image. Décision et accord de JP requis (publication). Après le premier déploiement (revue technique V1, D16).
- Ajouter CodeQL (Python et workflows) : d'abord non bloquant après L0, puis dans le gate une fois stable ; vérifier son comportement sur les PR Dependabot (revue technique V1, D17).
- Nettoyer les anciennes images GHCR (garder les plus récentes et celles déployées) si GitHub annonce une facturation du stockage (préavis d'un mois promis) (revue technique V1, D18).
- Si l'empreinte des fichiers dépasse 20 s pendant un déploiement (ligne `RESULT`), la limiter au chemin et à la taille pendant le déploiement et garder le SHA-256 complet dans les sauvegardes (revue technique V1, D19).
