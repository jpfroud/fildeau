# Routes et contrats (lot F8)

Toutes les pages demandent une connexion (aucune route publique : `tests/test_access_inventory.py`). « 404 » = la personne ne peut pas ouvrir cet objet (D-280) ; « 403 » = son rôle n'a pas accès à la page.

## Rubrique « Documents » (`apps/documents/urls.py`, préfixe `documents/`, espace `documents`)

| Route | Adresse | Méthodes | Qui | Contrat |
|---|---|---|---|---|
| `documents:list` | `documents/` | GET | connecté (bureau : tout ; terrain : ses documents) | paramètres `vue` (`documents` par défaut, `tous`), `nature` (`document`, `plan`, `photo`, `video`, `bon`), `rattachement` (`entreprise`, `immeubles`, `chantiers`, `interventions`), `periode` (`7j`, `30j`), `q` (100 caractères), `page` ; valeur inconnue = ignorée ; 25 rangées par page |
| `documents:add` | `documents/ajouter/` | GET, POST | bureau (403 sinon) | GET : rattachement prérempli par `intervention=<numéro>`, `immeuble=<id>` ou `lieu=<id>`, ou, depuis la fiche d'un chantier, `chantier=<numéro>` qui ne propose que son immeuble (D-289) (objet introuvable : 404) ; vue hors de la transaction de la requête (`non_atomic_requests`, D-065) ; POST : 1 à 10 fichiers, 200 Mo au plus ; `rattachement` parmi les choix proposés, ou `recherche` avec `recherche` (texte) et `choix` (clé de la ligne touchée) depuis la rubrique (D-692 ; une page d'avant envoie encore `intervention` et `numero`) ; `libelle` (un seul fichier), `plan`, `visibilite` (`bureau`, `equipe`), `prix` ; refus : formulaire rendu avec ses valeurs et un message, rien n'est rangé ; succès : retour à l'objet de départ ou à la liste, message « 2 documents ajoutés » |
| `documents:suggest` | `documents/rattacher/` | GET | bureau (403 sinon) | aide à la frappe de « Rattaché à » (D-692) : `recherche` (coupé à 100 caractères), `sans=chantier` depuis « Modifier » ; moins de deux lettres ou chiffres : rien ; huit lignes au plus, une part de chaque sorte (immeubles, chantiers, interventions), « Précisez… » au-delà |
| `documents:choose` | `documents/rattacher/choix/` | GET | bureau (403 sinon) | la ligne touchée (`cle=intervention-<id>`, `chantier-<id>` ou `immeuble-<id>`), relue parmi ce que la personne peut ouvrir : la carte choisie et « Changer » ; clé inventée ou objet disparu : le champ vide ; ou `recherche` : le texte tapé, contrôlé avant l'envoi (un refus ferait perdre les fichiers choisis) |
| `documents:detail` | `documents/<id>/` | GET | qui peut ouvrir le document (404 sinon) | fiche C2 : titre, nature, rattachement (lien) et rue, date, auteur, taille, visibilité (bureau), aperçu (image, vidéo, PDF), « Télécharger » ; gestes du bureau. « ‹ » : la page quittée, ou la fiche que nomme `intervention=<numéro>` ou `chantier=<numéro>` si la personne l'ouvre (D-696) |
| `documents:attachment` | `documents/pieces-jointes/<id>/` | GET | qui voit l'intervention et cette pièce jointe (404 sinon ; sous-traitant : 403) | la même fiche pour une pièce jointe d'intervention ; geste du bureau : « Retirer » (D-696) |
| `documents:worksite_document` | `documents/chantiers/<id>/` | GET | qui voit le chantier et ce document (404 sinon ; sous-traitant : 403) | la même fiche pour un plan ou un document de chantier ; gestes du chantier, sauf sur un chantier annulé (D-696) |
| `documents:worksite_photo` | `documents/photos/<id>/` | GET | qui voit le chantier (404 sinon ; sous-traitant : 403) | la même fiche pour une photo de chantier (D-696) |
| `documents:file` | `documents/<id>/fichier/` | GET, HEAD | idem | réponse par plages (R5) : sans `Range` ou `Range` mal formé, multiple ou avec `If-Range` → 200 entier ; `bytes=a-b` ou `bytes=-n` → 206 tel quel ; `bytes=a-` → 206 de 4 Mio au plus ; `bytes=0-1` → 206 de deux octets ; hors du fichier → 416 (`Content-Range: bytes */taille`) ; `Content-Type` de la ligne, `Accept-Ranges: bytes`, `nosniff`, `Cache-Control: no-store, no-transform` ; `Content-Disposition: inline`, ou `attachment` avec `?telecharger=1` (toujours `attachment` pour un tableur, lot L5, D-489), et le nom d'origine assaini comme nom du fichier (comme les pièces jointes de la V1) ; HEAD et téléchargement suivent la même règle et le même 404 |
| `documents:edit` | `documents/<id>/modifier/` | GET, POST | bureau ; document visible et non retiré (404 sinon) | libellé, plan (PDF et image), rattachement, visibilité, prix ; « montré à l'équipe » avec « prix » : refus clair |
| `documents:remove` | `documents/<id>/retirer/` | GET, POST | bureau ; idem | GET : confirmation (document déjà retiré : 404) ; POST : retrait (verrou de la ligne) ; POST sur un document retiré entre-temps (deux retraits en même temps) : message « Ce document était déjà retiré », rien d'autre ; échec de l'effacement du fichier : retrait gardé, échec noté pour l'exploitation |

Un document retiré : 404 sur la fiche, le fichier, la modification ; il n'apparaît dans aucune liste, recherche ou encadré.

## Recherche globale (`config/urls.py`, sans espace : le socle n'a pas de fichier de routes)

| Route | Adresse | Méthodes | Qui | Contrat |
|---|---|---|---|---|
| `search` | `recherche/` | GET | bureau (403 au terrain) | `q` (coupé à 100 caractères) ; moins de deux lettres ou chiffres : « Tapez au moins deux lettres ou chiffres », aucune recherche ; sinon groupes dans l'ordre de `ORDER` (D-283), chacun avec son nombre (celui de sa liste « Voir tout », même prédicat), dix résultats au plus et « Voir tout » quand une liste filtrée existe ; aucun résultat : « Aucun résultat pour « … » », et au plus cinq noms ou rues du répertoire à une ou deux lettres près (D-783) |

## Adresses existantes qui changent

| Route | Changement |
|---|---|
| `attachments:serve`, `worksites:document_file`, `worksites:photo` | `?telecharger=1` : le même fichier, en `attachment` (D-696) |
| `home` | troisième tuile « Documents récents » et bloc du même nom (D-281) ; plus de tuile « À planifier » (D-282) |
| listes qui cherchent avec `tracking.searched` (demandes, suivi, facturation, à planifier, rattachement d'un bon) | trouvent aussi par l'objet et la description (R7) ; tout ce qu'elles trouvaient reste trouvé (revue, R6) |
| liste des employés, liste des bons reçus (`q`) | même règle (morceau de mot ou du texte), sans accents ; le Bureau ne voit toujours que les comptes actifs (revue, R5) |
| `intake:inbox` | `etat=tous` : tous les bons, les plus récents d'abord, sans onglet (le « Voir tout » du groupe « Bons reçus ») ; tout autre état inconnu ramène à « À traiter » comme avant |
| `worksites:list` (`q`) | même règle (chaque mot, un morceau du nom, du numéro, de la rue, de la localité ou du client pour le bureau), sans accents |
| `directory:index` (`q`) | même recherche ; « Les 20 premiers sur N : précisez la recherche » sous un type coupé à 20 |
| fiche d'une intervention (bureau et terrain) | téléphone : documents rangés (intervention, lieu, immeuble) dans la carte « Documents / Photos », comptés avec les pièces jointes ; bureau : sous-liste « Documents rangés » et « Ajouter un document » sous « Pièces jointes » (revue, R4) |
| `directory:building`, `directory:location` | bloc « Documents » et « Ajouter un document » |
| fiche d'un chantier (après F5) | documents de son immeuble, dans les mêmes listes que ses plans et documents (D-289, R52-4) ; « Ajouter à l'immeuble » au bureau |
| menu (`base.html`) | « Documents » (bureau, après « Employés » ; terrain, après « Chantiers ») ; pastille « n à planifier » sur « Planning » (bureau) ; champ de recherche du bureau vers `search` ; loupe au téléphone |
| `planning:week`, `planning:month` | nombre sur le bouton « À planifier » |
| accueil du téléphone | tuile « Documents » de l'« Accès rapide » (bureau et terrain) |

## Registres (contrats entre apps)

- `apps/core/search.py` : `ORDER` (clés des groupes dans l'ordre de D-283) ; `register(key, provider)` (clé hors de `ORDER` refusée) ; un fournisseur : `title`, `search(user, text) -> Group | None` (droits appliqués par le fournisseur, avec le prédicat de sa liste « Voir tout » ; au plus dix résultats ; une requête pour le nombre et les résultats ; exception du groupe « Documents », quatre sortes réunies : le nombre en une lecture, les dix rangées en une, puis une lecture par sorte d'objet lié, nombre fixe quel que soit le nombre de résultats) ; la correspondance du texte (normalisation SQL, motif échappé) ; un test vérifie que chaque clé a son fournisseur et chaque fournisseur sa clé.
- `apps/interventions/library.py` : `register(provider)`, `provider().office(user, today) -> OfficeLibrary` (`recent`, `recent_url`, `recent_box`, `active`) ; sans fournisseur, le tableau de bord du lot F5 ; celui de `documents` lit deux fois (nombre de la vue « Documents » des sept derniers jours, trois dernières rangées).
- `apps/interventions/extensions.py` (existant) : nouveau `register_file_tiles(maker)` et `file_tiles(request, intervention, *, for_field) -> list[Tile]` (titre, nature, adresse, icône, geste ; une lecture) : tuiles de la carte « Documents / Photos » au téléphone et sous-liste « Documents rangés » au bureau ; `register_detail_box` reste tel quel, sans emploi par ce lot.
- `apps/directory/history.py` (existant) : `register(provider)` ; `provider(request, building=None, location=None)` rend le bloc « Documents ».
- `apps/worksites/boxes.py` (nouveau, après la fusion de F5) : `register(maker)`, `boxes(request, worksite) -> list[SafeString]` (blocs déjà rendus : documents de l'immeuble du chantier, D-289).
