# Politique sécurité et confidentialité

**Application multi-profils :** lire `docs/engineering/active-profile.md` et `starter.project.json`. Les adaptations explicites du profil actif prévalent sur les exigences Entreprise non pertinentes ; les contrôles de sécurité minimaux et les approbations restent obligatoires. Pour Codex, suivre `docs/engineering/codex.md` pour les installations, skills et revues ; ne pas exécuter les instructions Claude littéralement.

Cible initiale web Entreprise : OWASP ASVS niveau 2, ajustée au threat model (niveau supérieur si nécessaire). NIST SSDF pour le cycle de vie, SLSA pour la supply chain. Ne pas revendiquer une certification. Définir réglementation, juridiction, DPA, classification, conservation et résidence des données avec le responsable ; ce kit ne tranche aucune obligation légale spécifique.

## Agent et données

Utiliser uniquement des données synthétiques en développement, démos et tests. Le code, tickets, documents, dumps, photos, logs, captures et métadonnées peuvent être confidentiels. Ne transmettre au fournisseur IA que ce que le client autorise ; configurer la rétention et les options appropriées. Désactiver télémétrie facultative, partage de mémoire interprojets, connecteurs inutiles et intégrations externes non autorisées. Délimiter workspace et réseaux. Jamais de jeton de prod, mot de passe, clé, fichier .env réel, kubeconfig ou session navigateur réelle à disposition de l'agent. Les règles Read du starter aident contre les erreurs mais ne remplacent pas l'isolation et le sandbox du shell. L'agent ne lit pas de secret pour « vérifier » sa valeur ; valider par présence/configuration sans divulgation.

## Produit

- Authentification via système éprouvé et adapté ; éviter crypto/auth artisanale. MFA/SSO, expiration, révocation et session selon risque.
- Contrôler toutes les actions côté serveur par rôle, objet, périmètre et contexte ; tests négatifs d'accès direct, escalade, changement d'identifiant, séparation tenant seulement si le produit en a besoin. Les filtres UI ne sont pas des autorisations.
- Validation/sanitization des entrées, requêtes paramétrées, encodage sortie, CSRF/CORS/CSP adaptés, protection SSRF, upload avec limites/scan, rate limiting, TLS, secrets hors dépôt et logs. Utiliser defaults sûrs.
- Intégrations : comptes dédiés/scopes réduits, signatures webhooks si applicable, idempotence, retries bornés, gestion erreurs, rotation secrets, pas de transfert non autorisé. Traitement des données et journaux minimal.
- Intégrité métier : transactions, contraintes, concurrence, idempotence et audit des opérations sensibles. Export, rétention et effacement définis avant données réelles. Les journaux d'audit sont protégés contre modification et accès indu.
- Fildeau, bons reçus (lot F3, D-172, D-177) : un fichier reçu (dépôt ou boîte des bons) est une donnée non fiable, contrôlée sur son contenu et lue dans un processus borné (`threat-model.md`, TM-015 à TM-017). D'un e-mail, seuls l'expéditeur, l'objet, la date et les pièces jointes PDF ou photo sont gardés ; le corps n'est jamais enregistré ni journalisé. Un bon classé sans suite est effacé (ligne et fichier) 90 jours après son classement par la purge de nuit ; un fichier sans ligne, après 2 jours ; un bon traité suit la demande (pièce jointe « Bon de travail »). Le mot de passe de la boîte reste sur le serveur (`config/intake.env`, 0600), saisi par la personne qui gère Fildeau, jamais dans le dépôt, la conversation d'un agent ni les conteneurs web.

## Gestion des vulnérabilités

Utiliser le registre `controls.md` pour objectifs, outils, preuves, portée et exceptions. SCA sur dépendances directes et transitives, SAST, secrets, scan artefact/runtime, DAST en environnement autorisé, tests droits et invariants, SBOM. Critiques/élevées non acceptées bloquent la promotion ; modérées triées selon exploitabilité/exposition. Même sans correctif, décision explicite, mesures compensatoires et échéance. Ne pas utiliser `ignore-unfixed` comme mécanisme global de disparition des alertes.

Définir le responsable et les délais de correction avant prod. Scanner périodiquement ce qui est déployé et déclencher une PR/rebuild/qualification de sécurité. Une alerte n'est résolue que lorsque le correctif ou une mitigation approuvée est effectivement appliqué sur les instances concernées. En cas de secret exposé, révocation/rotation immédiate et procédure d'incident ; supprimer le texte d'un commit ne suffit pas.
