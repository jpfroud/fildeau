# Data Model: Double authentification

Migration `accounts/0002_two_factor` : deux `CreateModel`, aucune colonne ajoutée à `accounts_user` ; compatible avec la version en service (elle n'écrit jamais ces tables). Aucune donnée réelle n'y est copiée ; rien n'est rempli par la migration (les lignes naissent à la connexion ou à l'activation).

## TwoFactor (`accounts_twofactor`)

Une ligne par compte concerné (créée à la première date limite ou à la première activation).

| Champ | Type | Règle |
|---|---|---|
| `user` | clé primaire, un pour un vers `accounts.User` (`CASCADE`) | un compte n'est jamais supprimé par l'application (désactivé) |
| `secret` | texte, vide par défaut | jeton Fernet du secret actif ; vide = pas d'application |
| `confirmed_at` | date et heure, vide | activation du secret actif ; vide si pas d'application |
| `pending_secret` | texte, vide par défaut | jeton Fernet du secret montré à l'activation, pas encore confirmé |
| `last_step` | entier long, 0 | dernière période de 30 s acceptée (rejeu refusé) |
| `deadline` | date et heure, vide | date limite pour s'équiper (comptes du bureau) ; vide = pas encore fixée |
| `failures` | petit entier positif, 0 | codes faux de suite (codes de secours compris) |
| `last_failure_at` | date et heure, vide | date du dernier code faux |

Invariants : `secret` vide ⇔ `confirmed_at` vide (contrainte de la base) ; `failures` remis à 0 à chaque code juste et à la réinitialisation.

États dérivés (affichés à la Direction et dans « Profil ») :

| État | Condition |
|---|---|
| Activée | `confirmed_at` renseigné |
| À activer avant le … | rôle du bureau, pas d'application, `deadline` dans le futur |
| Délai dépassé | rôle du bureau, pas d'application, `deadline` passée |
| Pas encore demandée | rôle du bureau, pas d'application, pas de `deadline` (pas de connexion depuis la mise en ligne ou la réinitialisation) |
| Pas activée (facultative) | technicien sans application |

## RecoveryCode (`accounts_recoverycode`)

| Champ | Type | Règle |
|---|---|---|
| `id` | entier long | |
| `user` | clé étrangère vers `accounts.User` (`CASCADE`), indexée | 10 lignes par jeu |
| `salt` | 32 caractères hexadécimaux | aléatoire, 128 bits |
| `digest` | 64 caractères hexadécimaux | HMAC-SHA256 (clé dérivée, sel + code) |
| `created_at` | date et heure | |
| `used_at` | date et heure, vide | renseigné une seule fois (mise à jour conditionnelle) |

Un nouveau jeu efface l'ancien (les 10 lignes) ; la réinitialisation efface tout. Conservation : durée de vie de l'application du compte.

## Session (pas de table)

| Clé | Où | Contenu |
|---|---|---|
| `fildeau_2fa_pending` | session anonyme, entre le mot de passe et le code | identifiant du compte, moteur d'authentification, empreinte de session du compte, heure, adresse de retour validée ; 10 minutes |
| `fildeau_2fa_deadline` | session ouverte d'un compte du bureau sans application | date limite (horodatage) et jour du dernier rappel |
| `fildeau_2fa_checked_at` | session ouverte | heure du dernier code juste (confirmation récente, 15 minutes) |

Aucun secret ni code dans la session.

## Journal (`core.AuditEntry`, objet `account`)

| Action | Quand | Valeur après |
|---|---|---|
| `account.2fa_deadline` | date limite fixée | date limite |
| `account.2fa_enabled` | première activation | — |
| `account.2fa_replaced` | changement de téléphone | — |
| `account.2fa_recovery_codes` | nouveaux codes de secours | — |
| `account.2fa_reset` | réinitialisation | « commande du serveur » si sans auteur |
| `auth.2fa_failed` | code faux, ou secret illisible | « code de l'application », « code de secours », « code déjà utilisé » ou « application illisible » (non compté dans l'attente) |
| `auth.2fa_throttled` | essai refusé par l'attente | heure de reprise |
| `auth.2fa_recovery_used` | connexion ou confirmation par code de secours | nombre de codes restants |
| `auth.2fa_trusted_device` | connexion sans code par appareil reconnu | — |
| `auth.2fa_refused` | connexion refusée : délai dépassé | — |
| `auth.2fa_late_setup` | délai dépassé, seule personne de la Direction : connexion limitée à l'activation (D-720) | — |

La connexion elle-même reste `auth.login` (signal de Django). Les entrées du mot de passe (`auth.login_refused`, `auth.current_password_failed`, `auth.current_password_throttled`, D-555 et D-556) sont décrites dans la spécification 001 (`data-model.md`, « core.AuditEntry »).
