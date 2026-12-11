# Backlog priorisé

État au 11.12.2026. Les livraisons V1 sont ordonnées ; l'ordre après V1 est **une proposition à décider avec le client**. Chaque élément significatif passe par le cycle Spec Kit (`docs/engineering/workflow.md`). Les identifiants B-xx renvoient à la discovery (Drive privé). Rien n'est commencé.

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

## Après V1 — ordre proposé, à décider avec le client

| Rang proposé | Élément | Pourquoi à ce rang | Besoins |
|---|---|---|---|
| 1 | Signature du client (absent / refus) | Complète le bon de travail ; demandé explicitement | B-35 |
| 2 | Urgences : envoi à un technicien, accusé « J'ai pris connaissance », notifications (web push) | Activité 24/24 ; fonctionnement à trancher (D-015) | B-42, B-23 |
| 3 | Import automatique des e-mails/PDF des régies | Supprime la ressaisie et le circuit papier → messagerie | B-57 |
| 4 | Chronométrage avancé : 8 h/jour, durée prévue, chronomètre commun, urgences sans double comptage, validation hebdomadaire | Fiabilise les heures facturables | B-32, B-40, B-41 |
| 5 | Intégration API bexio (contacts, brouillon de facture) | Évite la double saisie ; demande des accès bexio | B-58 |
| 6 | Chantiers en plusieurs phases | Gros module ; après stabilisation des dépannages | B-50 |
| 7 | Congés, absences, jours fériés | Planning réaliste | B-43, B-52 |
| 8 | Récurrences (entretiens périodiques) | | B-10 |
| 9 | Accès sous-traitants | Droits externes à concevoir | B-59 |
| 10 | Dépôt / gestion des stocks | | B-56 |
| 11 | Géolocalisation (téléphone ou traceurs) | Questions de vie privée des employés | B-53 |
| — | Groupes de discussion, Tableaux/Excel, rapport rédigé par IA, thèmes de couleurs, marque blanche / multi-entreprises, applications des stores | À réévaluer selon l'usage réel | B-54, B-55, B-60, B-72, B-73 |

## Technique et exploitation (hors fonctionnalités)

- Double authentification pour Direction et Bureau (avant la production).
- Préproduction et procédure de reprise des données dev → production avec retour arrière (avant la production).
- Surveillance de disponibilité et de fraîcheur des sauvegardes ; bilan de maintenance mensuel en langage simple (routine planifiée).
- « Mode client » dans `CLAUDE.md` et guide `docs/client/` (demander une évolution, vérifier, déployer).
- Contribution générique au starter : test du lanceur dépendant de l'encodage Windows (`read_text()` sans `encoding`), sans données client.
- Rendre public le paquet GHCR de l'image (le dépôt l'est déjà) : plus de jeton à transmettre au serveur pour tirer l'image. Décision et accord de JP requis (publication). Après le premier déploiement (revue technique V1, D16).
- Ajouter CodeQL (Python et workflows) : d'abord non bloquant après L0, puis dans le gate une fois stable ; vérifier son comportement sur les PR Dependabot (revue technique V1, D17).
- Nettoyer les anciennes images GHCR (garder les plus récentes et celles déployées) si GitHub annonce une facturation du stockage (préavis d'un mois promis) (revue technique V1, D18).
- Si l'empreinte des fichiers dépasse 20 s pendant un déploiement (ligne `RESULT`), la limiter au chemin et à la taille pendant le déploiement et garder le SHA-256 complet dans les sauvegardes (revue technique V1, D19).
