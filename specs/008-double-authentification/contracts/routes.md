# Routes : Double authentification

Toutes les vues déclarent leur politique d'accès (`apps/core/policies.py`) ; l'inventaire des routes (`tests/test_access_inventory.py`) le vérifie. Deux routes publiques s'ajoutent : elles n'ouvrent rien sans connexion en attente valable.

| Nom | Adresse | Méthodes | Politique | Réponses |
|---|---|---|---|---|
| `accounts:login` (modifiée) | `/connexion/` | GET, POST | public | 302 vers `/connexion/code/` (application active), 302 vers l'adresse demandée (session ouverte ; limitée à l'activation pour la seule personne de la Direction, délai dépassé, D-720), 403 délai dépassé ou compte qui n'entre plus (D-303, D-556, D-722), 200 erreur, 413 envoi de plus de 64 000 octets (D-550, comme les deux pages suivantes), 429 limites du mot de passe |
| `accounts:login_code` | `/connexion/code/` | GET, POST | public | sans connexion en attente : 302 vers `/connexion/` ; 200 page ou code faux ; 429 attente en cours ; 302 vers l'adresse demandée au code juste |
| `accounts:login_recovery` | `/connexion/code-de-secours/` | GET, POST | public | comme `login_code`, avec un code de secours |
| `accounts:two_factor` | `/profil/double-authentification/` | GET, POST | authenticated | sans application : page d'activation (POST : code de confirmation → 200 codes de secours, ou 200 erreur) ; avec application : état |
| `accounts:two_factor_replace` | `/profil/double-authentification/changer/` | GET, POST | authenticated | sans confirmation récente : formulaire de confirmation (429 si attente) ; ensuite activation du nouveau téléphone ; 302 vers `accounts:two_factor` après le code juste ; sans application : 302 vers `accounts:two_factor` |
| `accounts:two_factor_recovery_codes` | `/profil/double-authentification/codes-de-secours/` | GET, POST | authenticated | confirmation récente exigée ; POST « générer » → 200 nouveaux codes ; sans application : 302 |
| `accounts:two_factor_reset` | `/comptes/<id>/double-authentification/` | GET, POST | direction | GET confirmation ; POST → 302 vers la fiche ; son propre compte : 302 vers la fiche avec une erreur ; 404 compte inconnu |

Champs envoyés : `code` (connexion et confirmations), `remember` (case de l'appareil reconnu, pages de connexion), `action` (`confirm` ou `generate` / `activate`). Aucun secret ni code dans une adresse.

Cookies : `fildeau_2fa_appareil` (appareil reconnu, chemin `/connexion/`) ; `fildeau_appareil` (T111) posé désormais au code juste, plus seulement au mot de passe juste.

Commande : `python manage.py reset_two_factor --username <identifiant>` (sortie : « Double authentification de « … » réinitialisée ; sessions fermées. »).
