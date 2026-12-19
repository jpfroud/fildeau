# Routes et contrats (lot F8)

Toutes les pages demandent une connexion (aucune route publique : `tests/test_access_inventory.py`). « 404 » = la personne ne peut pas ouvrir cet objet (D-280) ; « 403 » = son rôle n'a pas accès à la page.

## Rubrique « Documents » (`apps/documents/urls.py`, préfixe `documents/`, espace `documents`)

| Route | Adresse | Méthodes | Qui | Contrat |
|---|---|---|---|---|
| `documents:list` | `documents/` | GET | connecté (bureau : tout ; terrain : ses documents) | paramètres `vue` (`documents` par défaut, `tous`), `nature` (`document`, `plan`, `photo`, `video`, `bon`), `rattachement` (`entreprise`, `immeubles`, `chantiers`, `interventions`), `periode` (`7j`, `30j`), `q` (100 caractères), `page` ; valeur inconnue = ignorée ; 25 rangées par page |
| `documents:add` | `documents/ajouter/` | GET, POST | bureau (403 sinon) | GET : rattachement prérempli par `intervention=<numéro>`, `chantier=<numéro>`, `immeuble=<id>` ou `lieu=<id>` (objet introuvable : 404) ; POST : 1 à 10 fichiers, 200 Mo au plus ; `rattachement` parmi les choix proposés ; `libelle` (un seul fichier), `plan`, `visibilite` (`bureau`, `equipe`), `prix` ; refus : formulaire rendu avec ses valeurs et un message, rien n'est rangé ; succès : retour à l'objet de départ ou à la liste, message « 2 documents ajoutés » |
| `documents:detail` | `documents/<id>/` | GET | qui peut ouvrir le document (404 sinon) | fiche C2 : titre, nature, rattachement (lien), date, auteur, taille, visibilité (bureau), aperçu (image, vidéo, PDF), « Télécharger » ; gestes du bureau |
| `documents:file` | `documents/<id>/fichier/` | GET, HEAD | idem | réponse par plages (R5) : 200 ou 206, 416 hors du fichier ; `Content-Type` reconnu, `nosniff`, `no-store` ; `?telecharger=1` : `Content-Disposition: attachment` |
| `documents:edit` | `documents/<id>/modifier/` | GET, POST | bureau ; document visible et non retiré (404 sinon) | libellé, plan (PDF et image), rattachement, visibilité, prix ; « montré à l'équipe » avec « prix » : refus clair |
| `documents:remove` | `documents/<id>/retirer/` | GET, POST | bureau ; idem | GET : confirmation ; POST : retrait (verrou de la ligne) ; déjà retiré : message « Ce document était déjà retiré », rien d'autre |

Un document retiré : 404 sur la fiche, le fichier, la modification ; il n'apparaît dans aucune liste, recherche ou encadré.

## Recherche globale (`apps/core/urls.py`, sans espace)

| Route | Adresse | Méthodes | Qui | Contrat |
|---|---|---|---|---|
| `search` | `recherche/` | GET | bureau (403 au terrain) | `q` (coupé à 100 caractères) ; moins de deux lettres ou chiffres : « Tapez au moins deux lettres ou chiffres », aucune recherche ; sinon groupes dans l'ordre de D-283, chacun avec son nombre, dix résultats au plus et « Voir tout » quand une liste filtrée existe ; aucun résultat : « Aucun résultat pour « … » » |

## Adresses existantes qui changent

| Route | Changement |
|---|---|
| `home` | troisième tuile « Documents récents » et bloc du même nom (D-281) ; plus de tuile « À planifier » (D-282) |
| `billing:tracking`, `interventions:list` (recherche `q`) | trouvent aussi par l'objet et la description (R7) |
| fiche d'une intervention (bureau et terrain) | encadré « Documents » (rubrique : intervention, lieu, immeuble) ; bureau : « Ajouter un document » |
| `directory:building`, `directory:location` | bloc « Documents » et « Ajouter un document » |
| fiche d'un chantier (après F5) | encadré « Documents de la rubrique » (chantier et immeuble) |
| menu (`base.html`) | « Documents » (bureau, après « Employés » ; terrain, après « Chantiers ») ; pastille « n à planifier » sur « Planning » (bureau) ; champ de recherche du bureau vers `search` ; loupe au téléphone |
| `planning:week`, `planning:month` | nombre sur le bouton « À planifier » |
| accueil du téléphone | tuile « Documents » de l'« Accès rapide » (bureau et terrain) |

## Registres (contrats entre apps)

- `apps/core/search.py` : `register(provider)` ; un fournisseur : `key`, `title`, `rank`, `search(user, text) -> Group | None` (droits appliqués par le fournisseur ; au plus dix résultats ; une requête pour le nombre et les résultats).
- `apps/interventions/library.py` : `register(provider)`, `provider().office(user, today) -> OfficeLibrary`.
- `apps/interventions/extensions.py` (existant) : `register_detail_box(maker)` ; `maker(request, intervention, for_field)` rend l'encadré « Documents ».
- `apps/directory/history.py` (existant) : `register(provider)` ; `provider(request, building=None, location=None)` rend le bloc « Documents ».
- `apps/worksites/boxes.py` (nouveau, après la fusion de F5) : `register(maker)`, `boxes(request, worksite) -> list[Box]`.
