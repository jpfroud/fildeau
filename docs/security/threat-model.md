# Modèle de menaces — V1

Statut : rempli le 12.12.2026 (L6, T172) par un agent, à partir du code, des tests et des preuves de `docs/security/controls.md`. Mis à jour le même jour après les corrections de la revue de sécurité de L6 (T182 : TM-004, TM-005, TM-010, TM-011), puis le 13.12.2026 après celles de la revue GStack de la PR 14 (T186 : TM-004, TM-005, TM-010, TM-011). **À valider par JP** (responsable de la maintenance) avant l'ouverture au client ; à rouvrir à chaque changement de flux, de droits, de stockage ou d'intégration. Version 1. Aucune donnée réelle, aucun hôte ni adresse IP dans ce document.

## Actifs

- **Données des interventions** : demandeurs, adresses, noms et téléphones des occupants et des concierges, descriptions, bons de travail (PDF), photos prises chez les gens, comptes rendus, heures et matériel. Données personnelles ordinaires (LPD) ; pas de données sensibles au sens de la loi, mais l'intérieur des logements se voit sur les photos.
- **État de facturation** : statuts « À facturer », « Facturée », « Non facturable » et référence de la facture bexio. L'application ne contient aucun prix.
- **Comptes** : identifiants, empreintes des mots de passe, rôles (Direction, Bureau, Technicien), sessions.
- **Journal** des modifications (qui, quand, avant, après).
- **Sauvegardes** restic : sur le serveur et copie hors du serveur (stockage objet), chiffrées.
- **Secrets** : clé Django, mot de passe de la base, mot de passe restic, clés du stockage objet, adresses de ping Healthchecks, clé SSH de déploiement.
- **Chaîne de livraison** : dépôt public, CI GitHub Actions, image dans GHCR, workflow de déploiement.

## Acteurs

Direction, Bureau et techniciens (téléphone) ; JP, seul administrateur du serveur ; la CI (déploiement par une clé à commande forcée) ; les agents IA (aucun identifiant du serveur, jamais de lecture des données du dev partagé) ; un attaquant sur Internet ; la personne qui trouve un téléphone perdu ; un paquet ou une action compromis.

## Frontières et flux

1. Navigateur (bureau ou téléphone) → Internet → Caddy (TLS) → Django (gunicorn) → PostgreSQL et volume des fichiers. Seule entrée publique.
2. Serveur → stockage objet hors du serveur (restic, chiffré) ; serveur → Healthchecks (signaux sortants).
3. GitHub (CI, GHCR) → serveur : déploiement par SSH, commande forcée `deploy-entry`, image vérifiée (attestation et `CI Success`).
4. Exports (tableur, CSV, PDF) → poste du bureau, puis bexio à la main. Aucune intégration automatique en V1.
5. Dépôt public : jamais de données réelles, de nom du client, d'hôte ni d'IP.

## Menaces, contrôles et risques résiduels (STRIDE)

| ID | Actif / flux | Menace | Contrôle et test | Risque résiduel / responsable |
|---|---|---|---|---|
| TM-001 | Connexion | Usurpation : mots de passe devinés ou réutilisés | Limites d'essais par compte, par adresse et cookie d'appareil (T111), règles de mot de passe, mot de passe provisoire à changer : `tests/accounts` | Pas de double authentification (prévue avant la production, `backlog.md`). Moyen. JP |
| TM-002 | Interventions, facturation | Élévation : un technicien lit ou modifie ce qui n'est pas à lui, voit la facturation | Refus par défaut sur toutes les routes, 404 hors de ses interventions, aucun terme de facturation, côté serveur : `tests/test_access_inventory.py`, `tests/interventions/test_rights.py`, `test_field_views.py`, E2E `test_access.py` ; QA L6 : sept écrans du bureau refusés (403) | Faible. JP |
| TM-003 | Sessions | Téléphone perdu, session ouverte | Session de 7 jours ; la Direction désactive le compte (« Gérer les comptes ») et l'accès est coupé tout de suite : `tests/accounts/test_sessions.py`, `test_account_management.py` | Accès possible jusqu'à la désactivation. Faible. Direction du client |
| TM-004 | Fichiers envoyés | Altération : fichier piégé, type trompeur | Type reconnu sur le contenu, tailles et dimensions limitées, photos réenregistrées en JPEG sans métadonnées, fichiers servis par une vue qui vérifie les droits (`nosniff`, `no-store`) : SEC-11. Depuis la revue de sécurité de L6 (M1, D-065) : photo trop grande, en CMJN ou progressive de plus de 24 Mpx refusée d'après son en-tête, aucun décodage avant le jeton d'envoi et le contrôle « intervention ouverte » ; mémoire du conteneur bornée (D-067). Depuis la revue GStack de la PR 14 : plafonds par format sur le coût réel du décodage (WebP 10 Mpx, PNG 20 Mpx ou 10 avec transparence, JPEG non entrelacé comme un progressif), un seul décodage à la fois dans tout le conteneur (pic mesuré de 529 Mo pour 3 envois simultanés de 10 photos au pire cas), `/tmp` des envois sur le disque | Les PDF sont rendus tels quels au bureau (lecteur du navigateur). Faible. JP |
| TM-005 | Statuts, heures, facturation | Répudiation ou altération discrète | Journal avant/après de chaque modification et correction, auteur et heure : `tests/interventions/test_office_corrections.py`, `test_billing_service.py` | Le rôle de l'application peut écrire dans la table du journal (point bas de T110, B3 de la revue de L6) : limite connue, à traiter en deux temps sur la base réelle avant la production (D-070) ; exception EXC-01 proposée, approbation de JP en attente, échéance à la mise en production ou le 31.03.2027 si cette date vient avant, avec réexamen à cette date (`controls.md`) ; les sauvegardes et leur copie de 30 jours permettent de constater un écart. Faible. JP |
| TM-006 | Données, secrets | Divulgation par Git, logs, captures ou agents IA | Dépôt public sans données réelles, Gitleaks sur tout l'historique, données fictives dans les tests, agents limités aux comptages et empreintes sur le dev partagé, lecture de `.env` et `secrets/` refusée aux agents : SEC-03, SEC-09 | Erreur humaine ; sortie réseau des runners non restreinte. Faible. JP |
| TM-007 | Chaîne de livraison | Paquet, action ou image compromis | Verrouillage avec empreintes, `pip-audit`, actions épinglées par SHA, Trivy strict (élevé et critique bloquants même sans correctif), SBOM, attestation vérifiée avant le déploiement, scan de nuit de la version en service : SEC-01, SEC-05, SEC-08 | Faille inconnue (zero-day). Faible. JP |
| TM-008 | Déploiement | Abus de la clé de la CI | Commande forcée `restrict` + `deploy-entry` (commande injectée refusée), environnement `dev-partage` réservé à `main` : `tests/ops/test_deploy_entry.py`, SEC-09 | Dépend de la protection du compte GitHub de JP (double authentification à confirmer). Faible. JP |
| TM-009 | Navigateur | Usurpation par CSRF, XSS ou cadre | Jeton CSRF de Django, échappement des gabarits, CSP stricte sans style en ligne, interdiction des cadres : `tests/core/test_security_headers.py` | Faible. JP |
| TM-010 | Exports | Formule exécutée à l'ouverture dans un tableur | Valeur qui commence par `=`, `+`, `-`, `@`, tabulation ou retour chariot préfixée d'une apostrophe (`apps/exports/spreadsheet.py`) ; depuis la revue de sécurité de L6 (B2, D-066), CSV entre guillemets et même apostrophe après une virgule, une tabulation ou un saut de ligne, même suivis d'espaces ou de guillemets (revue GStack de la PR 14), pour un fichier relu avec un autre séparateur ; Excel testé le 12.12.2026 sur un CSV fictif : les numéros `AAAA-NNNN` restent du texte | Faible. JP |
| TM-011 | Disponibilité | Panne, serveur perdu, base corrompue | Sauvegarde vérifiée chaque nuit et avant chaque déploiement, copie hors du serveur, restauration complète testée chaque dimanche, alertes (application 5 min, sauvegarde 26 h) : SEC-10, SEC-12, runbook. Conteneur de l'application borné depuis L6 (2 Go de mémoire, 256 processus, D-067) : un excès ne touche plus la base ni Caddy, l'application redémarre seule ; depuis la revue GStack de la PR 14, décodage des photos borné (un à la fois) et `/tmp` sur le disque, hors de la limite de mémoire : trois envois de 195 Mo passent ; rapport PDF sans erreur avec beaucoup de plages d'heures (B1) | Un seul serveur ; restauration sur un nouveau serveur jamais répétée (T177) ; reprise selon la disponibilité de JP. Moyen. JP |
| TM-012 | Sauvegardes | Effacement des copies par un attaquant maître du serveur | Chiffrement restic, versionnement du stockage objet | Les clés sont sur le serveur ; pas de verrouillage des objets (runbook). Moyen. JP |

## Risques résiduels à accepter par JP

Moyens : pas de double authentification (TM-001), un seul serveur et une restauration sur un nouveau serveur jamais répétée (TM-011), copies effaçables depuis un serveur compromis (TM-012). Les autres sont faibles. Les propositions qui les réduisent sont dans `docs/plans/backlog.md` (après V1) ; les décisions dans `docs/project/decisions.md`.
