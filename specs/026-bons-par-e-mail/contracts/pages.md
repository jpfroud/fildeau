# Contrat des pages : Bons par e-mail (spéc. 026)

Aucune route nouvelle ni retirée : les adresses de la spéc. 009 (`apps/intake/urls.py`) gardent leurs noms et leurs méthodes. Toutes restent réservées au bureau (`@office` : Direction et Bureau) ; un technicien reçoit 403 sur chacune (009/FR-029, FR-015).

| Route | Méthodes | Changement |
|---|---|---|
| `intake:inbox` `bons/` | GET | Aucun pour l'écran. La liste ne charge plus le texte du message ni le problème proposé (`defer`). |
| `intake:detail` `bons/<pk>/` | GET | Voir « Fiche du bon » ci-dessous. |
| `intake:create_request` `bons/<pk>/creer-la-demande/` | GET, POST | Possible pour une ligne « aucune pièce jointe » (D-449), refusé comme aujourd'hui pour une ligne dont une pièce a été écartée ; voir « Créer l'intervention » ci-dessous. |
| `intake:attach` `bons/<pk>/rattacher/` | GET, POST | Bon sans fichier : refusé et retour à la fiche, avec « Ce bon n'a pas de fichier : créez l'intervention ou classez-le sans suite. » pour une ligne « aucune pièce jointe », et le message d'aujourd'hui, « Ce bon n'a pas de fichier : il ne peut être que classé sans suite. », pour une ligne dont une pièce a été écartée (`services.no_file_message`). Bon avec fichier : inchangé, plus l'effacement des propositions personnelles (D-446). |
| `intake:dismiss`, `intake:restore` | GET/POST, POST | Aucun : le texte et les propositions restent. |
| `intake:detach` | POST | Aucun : le bon revient sans les propositions effacées à son traitement. Un bon sans fichier devenu intervention n'a pas de « Bon de travail » joint : « Détacher ce bon » n'est pas montré (`joined_attachment`) et un envoi forgé est refusé, sans rien changer. |
| `intake:file` | GET | Aucun (un bon sans fichier : 404, comme aujourd'hui). |

## Fiche du bon (`intake/detail.html`)

- **Actions** d'un bon à traiter : « Créer l'intervention » avec un fichier ou pour une ligne « aucune pièce jointe » (D-449) ; « Rattacher à une intervention » seulement avec un fichier ; « Classer sans suite » toujours.
- **Raison** d'un bon sans fichier (encadré existant) : pour « aucune pièce jointe », le conseil devient « Créez l'intervention d'après le texte de l'e-mail, ou classez-le sans suite » ; les autres raisons gardent leur conseil.
- **Déjà une intervention ?** (ligne sans fichier) : les interventions du même immeuble, sinon de la même régie, cinq au plus, avec lien (règle de « Rattacher ») ; rien si aucune ne correspond (D-449).
- **Texte de l'e-mail** (si `message_text`) : carte titrée « Texte de l'e-mail », texte échappé en `white-space: pre-wrap`, `overflow-wrap: anywhere` ; « Texte coupé à 5 000 caractères : la suite est dans la boîte des bons. » si `message_cut`. Montrée pour un bon à traiter ou sans suite.
- **Propositions** (bon à traiter, liste `dl.intake-facts` existante), après « Référence du bon » : « Contact sur place » (nom, rôle en indication s'il est lu), « Téléphone du contact », « Étage », « Problème » (texte en `pre-wrap`) ; chacune avec sa provenance en indication (« · lu dans le PDF », « · lu dans l'e-mail ») ou « Aucun » / « Aucune ». Pour un bon sans fichier sans problème lu : « Aucun : la description reprendra le texte de l'e-mail ».
- Rien de nouveau sur la fiche d'un bon traité (les propositions effacées n'y sont plus).

## « Créer l'intervention » (`intake/create_request.html`)

- **Bon avec fichier** : inchangé (lien « Ouvrir le bon », ligne « Bon de travail … joint à l'intervention »), plus le préremplissage du contact, du téléphone, du rôle, de l'étage et de la description (data-model, « Formulaire prérempli »).
- **Bon sans fichier** : phrase d'en-tête « Prérempli d'après l'e-mail <titre> : vérifiez chaque champ, puis complétez le lieu, le contact et la description. » ; partie repliable ouverte (`details class="fold" open`, résumé « Texte de l'e-mail ») avec le texte échappé, au-dessus du formulaire ; sans « Ouvrir le bon » ni ligne « Bon de travail ». Sans texte (bon reçu avant ce changement, e-mail illisible) : rien de plus, formulaire prérempli par ce qui existe.
- **Enregistrement réussi** (bon sans fichier) : message « Intervention <numéro> enregistrée. » ou « Intervention <numéro> enregistrée, avec <n> document(s) en pièce(s) jointe(s). » ; redirection vers l'intervention, comme aujourd'hui. Le compte des documents dépend du fichier du bon, retenu avant l'enregistrement (revue technique, R6) : sans fichier, aucune pièce n'est le bon.
- **Bon traité entre-temps** : message existant (« Ce bon est déjà … »), retour à la fiche ; rien n'est créé.

## Mise en page

De 390 à 1440 px, sans défilement horizontal (FR-016) : le texte long se coupe dans sa carte ; la partie repliable suit la classe `fold` existante ; cibles d'au moins 44 px au téléphone. Aucune règle CSS nouvelle hors d'une classe `.message-text` (texte préformaté) et de sa hauteur bornée dans « Créer l'intervention » (défilement dans la partie repliable au-delà de 16 rem).
