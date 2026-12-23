# Routes : Groupes de discussion

Pages rendues par le serveur sous la CSP stricte ; `chat.js` ajoute l'envoi sans rechargement, le rafraîchissement, les messages précédents et la présence, et chaque page marche sans script (formulaires classiques, liens). `connecté` : tout compte actif ; `office` : Direction et Bureau ; `direction` : Direction seule. **membre** : la vue contrôle ensuite l'appartenance au groupe (404 si le groupe n'existe pas, 403 si la personne n'en est pas membre, Direction comprise, FR-020) ; **gestion** : membre du bureau du groupe, ou Direction (403 sinon). Toute action modifiante est un `POST` avec jeton CSRF ; création, renommage, membres, archivage, réactivation et retrait vont au journal, sans le texte d'un message ni le nom d'un fichier.

## Groupes

| Méthode | Adresse | Nom | Droit | Rôle |
|---|---|---|---|---|
| GET | `/discussions/` | `chat:groups` | connecté | ses groupes actifs, du plus récemment actif au plus ancien (nom, aperçu du dernier message, heure, non-lus, notifications coupées), puis « Groupes archivés » ; « Nouveau groupe » (bureau), « Tous les groupes » (Direction) ; remplace la page « Bientôt » à la même adresse (D-144) |
| GET | `/discussions/tous/` | `chat:all` | direction | tous les groupes, les actifs (du plus récemment actif au plus ancien) puis les archivés (du plus récemment archivé) : nom, membres, heure du dernier message, jamais un message ; « M'ajouter » et « Membres » (FR-002a) |
| GET, POST | `/discussions/nouveau/` | `chat:create` | office | nom et membres (comptes actifs, par rôle) ; l'auteur en est ; ligne « a créé le groupe », ligne « a ajouté » et notification `chat_added` pour chaque membre ; puis la conversation |
| GET | `/discussions/<id>/membres/` | `chat:members` | connecté, membre ou Direction | membres (nom, rôle, ajouté par et quand, « Accès terminé » : un compte fermé pour tous, la fin d'accès d'un sous-traitant pour le bureau seul, D-704) ; formulaires de gestion pour la gestion seulement |
| POST | `/discussions/<id>/membres/` | `chat:members` | gestion, groupe actif | `action=add` (comptes actifs non membres ; une personne déjà membre est passée, sans erreur, D-710), `action=remove` (un membre ; valeur qui n'est pas un numéro : 400), `action=rename` (`name`, et `seen`, l'empreinte du nom montré : changé entre-temps par quelqu'un d'autre, rien n'est écrit et la page revient avec la saisie, 200 ; sans `seen`, comme avant, D-710) ; ligne d'information et journal pour chacun ; notification `chat_added` à chaque ajouté |
| POST | `/discussions/<id>/membres/<compte>/retirer/` | `chat:take_out` | direction | depuis « Encore à son nom » : retire un employé d'un groupe, archivé ou non (ligne d'information, journal), puis revient à cette liste ; sous-traitant : 404 (FR-031) |
| POST | `/discussions/<id>/rejoindre/` | `chat:join` | direction, groupe actif | la Direction s'ajoute (ligne « a rejoint le groupe », journal), puis la conversation |
| POST | `/discussions/<id>/archiver/` | `chat:archive` | direction | groupe actif → archivé (ligne d'information, journal) ; 400 s'il l'est déjà |
| POST | `/discussions/<id>/reactiver/` | `chat:reactivate` | direction | groupe archivé → actif (ligne d'information, journal) ; refusé (message) si un groupe actif porte déjà ce nom ; 400 s'il est déjà actif |

## Conversation

| Méthode | Adresse | Nom | Droit | Rôle |
|---|---|---|---|---|
| GET | `/discussions/<id>/` | `chat:conversation` | connecté, membre | 50 derniers messages (`?avant=<id>` : les 50 d'avant, sans script), la ligne « Nouveaux messages » devant le premier non lu (D-706) ; tout marqué lu, ligne de cloche lue, présence notée ; zone d'écriture si le groupe est actif, avec un jeton d'envoi neuf |
| GET | `/discussions/<id>/nouveaux/` | `chat:poll` | connecté, membre ; **passive** | `?apres=<id>&depuis=<id>&actif=0\|1` ; JSON `{"html": "…", "last": n, "more": bool, "retracted": [ids], "thumbs": {id: état}, "writable": bool, "notice": "…"}` (`more` : d'autres messages attendent au-delà des 50 rendus, le script redemande aussitôt ; `thumbs`, 22.12.2026, D-511 : état `{"count", "mine", "names" (tous, « Vous » pour le sien), "shown" (deux noms, puis « et n autres »)}` pour chaque message affiché non retiré qui a au moins un pouce, à partir de `depuis` ; le script remet à zéro les autres, sauf un message touché par un appui parti après ce rafraîchissement, D-517) ; marque lu jusqu'au dernier rendu, présence si `actif=1` ; `Cache-Control: no-store` ; anonyme : redirection (le script s'arrête) ; non-membre : 403 |
| GET | `/discussions/<id>/precedents/` | `chat:older` | connecté, membre | `?avant=<id>` ; JSON `{"html": "…", "oldest": n, "more": bool}` : les 50 messages d'avant |
| POST | `/discussions/<id>/envoyer/` | `chat:send` | connecté, membre, groupe actif | `text`, `files` (10 au plus), `token`, `apres` ; avec `Accept: application/json` : `{"html": "…", "last": n, "more": bool, "token": "…"}` ou 400 `{"errors": [...]}` ; sans script : redirection vers la conversation (erreurs en messages) ; jeton déjà vu : le message existant, rien n'est créé ; groupe archivé : 409 et avis, le texte refusé reste à l'écran, à copier (sans script comme avec) ; après un envoi abouti, le script ne vide que ce qui est parti |
| POST | `/discussions/<id>/absent/` | `chat:away` | connecté, membre ; **passive** | présence vidée (`navigator.sendBeacon`, jeton CSRF dans le corps) ; 204 |
| POST | `/discussions/<id>/notifications/` | `chat:mute` | connecté, membre | `muted=1\|0` : notifications coupées ou rétablies pour soi (FR-016) ; avec `Accept: application/json` : `{"muted": bool, "button": "…", "line": "…"}` (le mot du bouton et la phrase sous l'en-tête, D-702) ; sinon retour à la conversation |
| POST | `/discussions/<id>/messages/<message_id>/retirer/` | `chat:retract` | connecté, auteur du message, groupe actif | « Message retiré » : texte vidé, fichiers effacés après la validation, journal sans contenu ; 403 pour le message d'un autre, Direction comprise ; 404 si le message n'est pas de ce groupe |
| POST | `/discussions/<id>/messages/<message_id>/pouce/` | `chat:thumbs_up` | connecté, membre, groupe actif, message d'un autre membre (22.12.2026, D-511) | `pouce=1` met le pouce, `pouce=0` le retire (répéter ne change rien) ; JSON `{"thumbs": {id: état}}` pour le script, sinon retour à la conversation ; 200 `{"retracted": id}` pour un message retiré entre-temps (le script le retire de l'écran, sans erreur) ; 403 pour un non-membre ou son propre message, 404 pour un message d'un autre groupe, hors de l'historique d'un sous-traitant ou une ligne d'information (403 pour un sous-traitant : liste fermée, D-306), 409 pour un groupe archivé (lecture seule) ; le script ne ferme jamais la conversation sur un autre échec du pouce (« Le pouce n'a pas abouti : réessayez. ») : le rafraîchissement suivant décide (revue du 22.12.2026, D-517) ; ni notification ni journal |

## Fichiers

| Méthode | Adresse | Nom | Droit | Rôle |
|---|---|---|---|---|
| GET, HEAD | `/discussions/fichiers/<id>/` | `chat:file` | connecté, membre du groupe du message | servi par plages (`core.ranges`, 22.12.2026, D-510 : 200, 206 pour une plage, 416) et affiché dans le navigateur (`inline`, comme les pièces jointes de la V1) : type reconnu à l'envoi, nom d'origine assaini, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store` ; 404 si le message est retiré ou le fichier absent ; `HEAD` : mêmes en-têtes sans corps (`require_safe`, comme « Documents », D-518) ; jamais passive (ouvrir ou lire est une utilisation), mais le lecteur vidéo ne la demande qu'à la lecture (`preload="none"`, D-515) |
| GET | `/discussions/fichiers/<id>/vignette/` | `chat:thumb` | connecté, membre du groupe du message | vignette JPEG de 480 px d'une photo (`photos.thumbnail`, cache `vignettes`) ; 404 pour un PDF ou une vidéo |

## Ailleurs

- Menu (`base.html`) : « Groupes de discussion » → `chat:groups`, au bureau et au téléphone, avec la pastille rouge `nav_chat` (non-lus des groupes actifs, « 99+ ») ; « Accès rapide » du téléphone (`core/sections.py`, `_home_quick.html`) : même lien et même pastille (D-119).
- Notifications (`notifications:open`) : une ligne `chat_message` ou `chat_added` ouvre `chat:conversation` si la personne est encore membre, sinon la notification seule.
- Aucune route publique ajoutée (`tests/test_access_inventory.py`).
