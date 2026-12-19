# Research: Groupes de discussion (lot F10)

Choix techniques du lot, faits sans attendre (consigne de la session principale du 19.12.2026) ; chacun est repris dans une décision proposée D-230 à D-238 (`docs/project/decisions.md`).

## R1. Rafraîchissement : requêtes courtes toutes les 15 s

- **Decision** : `chat.js` relit la conversation toutes les 15 s **seulement si la page est visible** (`document.visibilityState`), et aussitôt quand elle le redevient, par `fetch` vers `chat:poll` ; la vue est passive (`accounts.sessions.passive_view`) : elle ne prolonge pas la session et ne fait pas le rappel du jour de la double authentification (R17 de F2). `redirect: "manual"` : une session terminée arrête le rafraîchissement au lieu d'insérer la page de connexion (R7 de F2).
- **Rationale** : D-107 demande « environ 15 s » ; gunicorn tourne en fils (`gthread`, 12 fils en tout) : une connexion tenue ouverte par page occuperait un fil chacune. Une requête vide coûte quelques centaines d'octets et une lecture indexée. La CSP reste `script-src 'self'` : ni `eval` ni script en ligne.
- **Alternatives** : HTMX `hx-trigger="every 15s"` (relit aussi une page cachée ; le filtre `[document.visibilityState…]` demande `eval`, refusé par la CSP) ; Server-Sent Events (un fil de gunicorn tenu par page ouverte) ; WebSocket (Channels, Redis et un serveur ASGI : nouvelle infrastructure, contre le principe II).

## R2. Ordre des messages et aucun oubli : verrou de la ligne du groupe

- **Problème** : un identifiant est attribué à l'insertion, visible à la validation. Si l'envoi A obtient 10 et valide après l'envoi B qui obtient 11, un rafraîchissement qui a déjà reçu 11 demande « après 11 » et ne verra jamais 10.
- **Decision** : chaque écriture des messages d'un groupe (envoi, ligne d'information, retrait) commence par `select_for_update` sur la ligne du groupe (requêtes atomiques, `ATOMIC_REQUESTS`) : dans un groupe, un identifiant n'est attribué qu'après la validation du précédent, donc « après n » est complet. Le travail lent (contrôle et réduction des photos, écriture des fichiers) se fait **avant** le verrou ; le verrou ne couvre que des insertions courtes. Les retraits sont rendus comme une liste d'identifiants parmi ceux affichés (`id >= plus ancien affiché` et `retracted_at` non vide) : sans horloge, sans oubli, idempotent. Test : deux envois simultanés en vraies transactions, puis contrôle de l'ordre et du rafraîchissement.
- **Alternatives** : curseur d'horodatage (décalage d'horloge et délai de validation : même oubli) ; numéro par groupe tenu à part (même verrou au fond, une colonne de plus) ; verrou consultatif PostgreSQL (même effet, moins visible).

## R3. Présence : pas de notification pour qui lit la conversation

- **Decision** : `Membership.present_until` = maintenant + 30 s à l'ouverture de la page et à chaque rafraîchissement envoyé avec `actif=1` (une touche, un clic, un toucher ou un défilement sur la page dans les 2 dernières minutes) ; vidé quand la page est cachée (`visibilitychange` → `navigator.sendBeacon` vers `chat:away`, formulaire avec le jeton CSRF ; vue passive, 204). À l'envoi, un membre présent n'est pas prévenu ; le rafraîchissement suivant (15 s au plus) lui montre le message et le marque lu (FR-019).
- **Rationale** : sans présence, le téléphone sonnerait à chaque message pendant qu'on lit la conversation ; avec la seule visibilité, un poste laissé ouvert sur la conversation couperait pour toujours les notifications du téléphone. 30 s couvrent un rafraîchissement manqué ; une sortie sans signal (couvercle fermé) rend les notifications au bout de 30 s.
- **Alternatives** : notifier toujours (bruit) ; filtrer dans le service worker selon les fenêtres ouvertes (Safari retire l'autorisation d'un site dont un envoi n'affiche rien : règle de F2, le service worker affiche toujours) ; visibilité seule (poste laissé ouvert).

## R4. Une ligne de cloche par groupe, une alerte par message

- **Decision** : `notifications.services.notify_chat_message` reprend, pour chaque destinataire, sa ligne `chat_message` non lue de ce groupe (nombre + 1, texte « n nouveaux messages », heure remise à maintenant) ou la crée ; contrainte unique partielle `(recipient, chat_group)` pour `kind = chat_message` et `read_at` vide (le verrou du groupe sérialise déjà les envois d'un groupe). L'appareil reçoit un envoi par message, avec une étiquette propre à chaque message (`fildeau-<id>-<nombre>`) : chaque message alerte, sur tous les navigateurs ; le toucher ouvre `/notifications/<id>/`, donc la conversation. Le service worker ne change pas.
- **Rationale** : [F227] demande une notification à chaque message ; la cloche reste lisible (D-235). Une étiquette répétée remplace la notification précédente **sans alerte** ; l'option `renotify` qui la ferait sonner est marquée expérimentale et n'est pas prise en charge partout (tables de compatibilité de caniuse consultées le 19.12.2026 : absente de Firefox pour Android, non confirmée pour Safari).
- **Alternatives** : une ligne de cloche par message (cloche noyée) ; même étiquette avec `renotify` (silencieux là où l'option manque) ; regrouper aussi les envois aux appareils (contre [F227]).

## R5. Fichiers : contrôles de la V1 et chaîne des photos du terrain

- **Decision** : 10 fichiers au plus par message, 20 Mo chacun ; chaque fichier passe par `apps/core/uploads.check_file` (PDF ou image JPEG, PNG, WebP reconnue sur le contenu, extension cohérente, conseil pour le HEIC, nom affiché assaini) ; une photo est ensuite réduite par `apps/interventions/photos.reduce` (tournée, 2048 px, JPEG sans métadonnées, un décodage à la fois, D-038, D-065), un PDF est gardé tel quel. Écriture sous `discussions/<année>/<nom aléatoire>` (`generated_name`, `save_upload`) ; un échec efface les fichiers déjà écrits ; un retrait les efface après la validation. Au téléphone, le champ porte `data-reduce` : `core/field.js` prépare les photos avant l'envoi (T1, D-150) ; un document qui n'est pas une image est ignoré par la préparation (petit garde ajouté au début de `reduced`). Service : `FileResponse` après le contrôle d'appartenance, type reconnu à l'envoi, `nosniff`, `no-store` ; vignettes par `photos.thumbnail`, gardées dans le cache `vignettes` comme celles du terrain.
- **Rationale** : la consigne du lot (« mêmes contrôles que les pièces jointes de la V1 ») ; une photo de téléphone porte la position GPS : la règle des photos du terrain s'applique.
- **Alternatives** : garder les photos telles quelles (position GPS, tailles de 10 Mo) ; accepter d'autres types (Word, Excel, vidéos : hors des contrôles de la V1, question au client pour les vidéos).

## R6. Liens dans le texte

- **Decision** : `chat.text.linkify(text)` découpe le texte brut sur `(https?://|www\.)[^\s<>"]+` (ponctuation finale rendue au texte), échappe chaque morceau, entoure chaque adresse d'un lien `rel="noopener noreferrer" target="_blank"` (`www.` → `https://www.`) et rend le tout sûr ; aucun autre schéma (`javascript:`, `data:`) ; retours à la ligne par `white-space: pre-wrap` en CSS. Tests : balises, attributs, guillemets, adresses piégées.
- **Alternatives** : le filtre `urlize` de Django (fait aussi les adresses e-mail et ne pose pas `target`) ; aucun lien (contre FR-010).

## R7. Envoi idempotent : jeton d'envoi

- **Decision** : la page porte un jeton (uuid) caché ; `Message.token` est unique par auteur ; un nouvel essai avec le même jeton rend le message déjà créé, sans rien écrire (réseau faible sur un chantier, double toucher). Le jeton est renouvelé après chaque envoi réussi (réponse JSON, ou nouvelle page sans script).
- **Alternatives** : aucun jeton (doublons de photos après un délai dépassé) ; désactiver le bouton seulement (ne couvre pas la requête arrivée au serveur sans réponse reçue).

## R8. Retour arrière et types de notification inconnus

- **Constat** : la version en service (F2) lit `KINDS[note.kind]` : après un retour arrière vers elle, la liste des notifications d'une personne qui a reçu `chat_message` ou `chat_added` échoue (erreur 500), jusqu'à la remise en ligne d'une version F10 ou plus récente. La cloche (comptage) et les autres pages restent bonnes ; aucune donnée n'est perdue.
- **Decision** : risque accepté et écrit au runbook (« Revenir en arrière ») : un retour arrière est un état court, suivi d'une remise en ligne. Dès ce lot, les notifications lisent `KINDS.get(kind, FALLBACK)` (« Notification », sans lien) : un type inconnu ne casse plus la liste, pour les retours arrière des lots suivants. Test.
- **Alternatives** : ranger les messages sous un type existant (textes faux) ; effacer les lignes au retour arrière (pas de migration arrière au retour arrière, D-071 ; effacer des données demande un accord).

## R9. Place de l'app et point d'appel

- **Decision** : `chat` au-dessus d'`interventions` (chaîne des photos) et sous `notifications` ; il n'importe ni `staff`, ni `exports`, ni `intake`, ni `notifications`. Les événements partent par `apps/chat/notify.py` (`message_posted`, `member_added`, `group_read`), appelés dans la transaction : un auditeur qui lève fait échouer l'enregistrement (pas de message sans sa notification), comme le planning de F2 ; les congés (F4) appellent après la validation parce que leurs règles existaient avant les notifications.
- **Alternatives** : `chat` au-dessus de `notifications` (il les importerait : contraire à D-216, « un seul créateur de notifications ») ; signaux Django (ordre et erreurs moins visibles que la liste d'auditeurs de F4).
