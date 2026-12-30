# Routes et commandes : Bons régie et demandes reçues

Toutes les pages sont rendues par le serveur (formulaires sans script obligatoire), sous la CSP stricte. `office` : Direction et Bureau ; `direction` : Direction seule ; un technicien reçoit 403 partout (FR-029). Toute action modifiante est un `POST` avec jeton CSRF, suivi d'une redirection.

| Méthode | Adresse | Nom | Droit | Rôle |
|---|---|---|---|---|
| GET | `/bons/` | `intake:inbox` | office | « Bons reçus » : filtre `?etat=a-traiter|traites|sans-suite`, recherche `?q=`, page `?page=` (50) |
| GET, POST | `/bons/deposer/` | `intake:upload` | office | dépôt de 1 à 10 fichiers (PDF, JPEG, PNG, WebP ; 20 Mo chacun) ; redirige vers la fiche (un fichier) ou la liste |
| GET | `/bons/<id>/` | `intake:detail` | office | fiche du bon : fichier, provenance, propositions, doublon, actions |
| GET | `/bons/<id>/fichier/` | `intake:file` | office | fichier du bon, `inline`, type reconnu, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, nom assaini ; 404 sans fichier |
| GET, POST | `/bons/<id>/contact/` | `intake:contact` | office | « Contact avec le client » (D-870) ; `POST` enregistre et ramène à la fiche, ou la montre avec les erreurs ; `GET` ramène à la fiche |
| GET, POST | `/bons/<id>/creer-la-demande/` | `intake:create_request` | office | formulaire de la V1 prérempli ; `POST` crée la demande, joint le bon, redirige vers la demande |
| GET, POST | `/bons/<id>/rattacher/` | `intake:attach` | office | recherche `?q=` et choix d'une demande, référence ; `POST` joint le bon |
| GET, POST | `/bons/<id>/classer/` | `intake:dismiss` | office | motif obligatoire (200 caractères) |
| GET, POST | `/bons/<id>/supprimer/` | `intake:delete` | office | confirmation, puis effacement définitif d'un bon à traiter (D-867) ; `?q=` et `?page=` ramènent à la même liste ; bon traité ou absent : message, retour à la liste, rien ne change |
| POST | `/bons/<id>/remettre/` | `intake:restore` | office | remet à traiter un bon sans suite |
| GET | `/reglages/bons/` | `intake:mailbox` | direction | état de la relève et marche à suivre |

Réponses communes : bon inconnu → 404 ; action sur un bon déjà traité → message « Ce bon a déjà été traité » et redirection vers sa fiche, sans rien changer (FR-019) ; envoi refusé → la page revient avec le message sous le champ.

## Menu et onglets

- « Bons régie / Demandes » (menu du bureau) → `intake:inbox` ; pastille : nombre de bons `a_traiter` (texte caché autour du nombre : « (n à traiter) »). Les nombres passent aussi dans les onglets de la rubrique : « Bons reçus (n) », « À planifier (n) » (0 n'est pas montré, D-175) ; entre 1024 et 1151 px, la barre à quatre onglets passe sur deux lignes (recherche dessous).
- Onglets de la rubrique : « Bons reçus » (nombre), « Demandes », « À planifier » (nombre), « Répertoire ».
- Onglets de « Paramètres » : « Entreprise », « Horaires », « Bons régie » (Direction).

## Commande Django : `python manage.py intake_fetch`

| Option | Effet |
|---|---|
| (aucune) | une relève ; lit `FILDEAU_INTAKE_IMAP_HOST`, `FILDEAU_INTAKE_IMAP_PORT` (993 par défaut), `FILDEAU_INTAKE_IMAP_USER`, `FILDEAU_INTAKE_IMAP_PASSWORD` dans l'environnement du processus |
| `--check` | connexion et ouverture de la boîte en lecture seule, sans rien relever ni écrire |
| `--disable` | note la relève comme arrêtée (`MailboxState.enabled` faux) |

Sortie : une ligne `RESULT intake <état> <nombres>` (jamais d'adresse, d'objet ni de texte) ; quand un e-mail est signalé sans être lu (D-553), le type de l'erreur suit l'état entre parenthèses, par exemple `RESULT intake ok (DataError) emails=2 bons=1 lignes=1`. Codes de sortie : 0 relève faite (même sans e-mail nouveau) ; 3 configuration absente ; 4 identifiant refusé ; 5 serveur injoignable ou certificat refusé ; 6 limite du jour atteinte ; 7 autre relève en cours ; 1 autre erreur.

## Commandes du serveur (`deploy/bin/fildeau.py`, compte deploy)

| Commande | Effet |
|---|---|
| `fildeau intake-setup --address <adresse> --server <serveur IMAP> [--port 993]` | mot de passe saisi sans écho ; essai (`intake_fetch --check`) ; enregistré dans `config/intake.env` (0600) seulement s'il marche ; puis une première relève |
| `fildeau intake-fetch` | une relève avec la version en service (`compose run --rm --no-deps -T -e … app python manage.py intake_fetch`) ; rien sans `config/intake.env` (`RESULT intake off`) |
| `fildeau intake-off` | retire `config/intake.env` et note la relève comme arrêtée |

Minuteur : `fildeau-intake.timer` (toutes les 5 minutes) lance `fildeau-intake.service` (`Type=oneshot`, `User=deploy`, `ConditionPathExists=/srv/fildeau/config/intake.env`, `TimeoutStartSec=4min`). Installés et activés par `bootstrap.sh files`.
