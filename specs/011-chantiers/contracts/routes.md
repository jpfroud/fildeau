# Contrat des adresses : Chantiers

Application `worksites` (`app_name = "worksites"`), incluse dans `config/urls.py` sous `chantiers/`, avant les pages « Bientôt ». Le numéro dans l'adresse suit le convertisseur `worksite` (`CH-[0-9]{4}-[0-9]{3,}`). Chaque vue déclare sa politique (`apps.core.policies`) ; l'inventaire (`tests/test_access_inventory.py`) le vérifie (valeur d'exemple « CH-2026-001 » ajoutée). Anonyme : 302 vers `/connexion/?next=…`. « + objet » : la vue lit le chantier par `worksites_visible_to(user)` ; s'il n'est pas visible : 404. Un geste permis seulement à l'équipe de l'étape, au responsable ou au bureau répond 403 aux autres personnes qui voient le chantier. Sur un chantier annulé, tout geste est refusé au bureau avec un message, sauf la réactivation ; le terrain ne le voit pas (404). Les formulaires de `photo_add`, `observation_add` et `document_send` portent un jeton d'envoi caché (`token`) : renvoyé, le même formulaire mène à la même page avec « Déjà enregistré » et quoi faire (D-566), et rien n'est ajouté deux fois (D-562).

| Méthode | Adresse | Nom | Politique | Rôle |
|---|---|---|---|---|
| GET | `/chantiers/` | `worksites:list` | authenticated | bureau : tous, recherche `?q=`, filtre `?etat=` (`actifs` par défaut : en préparation et en cours ; `en-cours` : état « En cours », retards compris, cible du compteur du tableau de bord ; `preparation` ; `termines` : terminés et facturés ; `annules` ; `tous`) ; terrain : ses chantiers (FR-010), mêmes filtres sans `annules` ; remplace la page « Bientôt » `soon:chantiers` à la même adresse (D-144), route retirée de `apps/core/urls_soon.py` |
| GET, POST | `/chantiers/nouveau/` | `worksites:create` | office | fiche du chantier ; le numéro est attribué à l'envoi |
| GET | `/chantiers/<number>/` | `worksites:detail` | authenticated + objet | fiche ; onglet `?onglet=` (`etapes` par défaut, `photos`, `plans`, `documents`) ; le bureau voit en plus son panneau et l'historique |
| GET, POST | `/chantiers/<number>/modifier/` | `worksites:edit` | office | nom, client, lieu, devis, responsable, équipe par défaut, photo du chantier |
| POST | `/chantiers/<number>/annuler/` | `worksites:cancel` | office | refusé (message) s'il est facturé |
| POST | `/chantiers/<number>/reactiver/` | `worksites:restore` | office | chantier annulé seulement |
| POST | `/chantiers/<number>/facture/` | `worksites:invoice` | office | saisit, corrige ou efface la référence de facture d'un chantier terminé ; vide alors que rien n'est noté : refusée (message) ; déjà prise par un autre chantier : enregistrée et dite (D-677) |
| GET, POST | `/chantiers/<number>/etapes/nouvelle/` | `worksites:step_add` | office | libellé, dates, équipe (l'équipe par défaut proposée) ; refusé s'il est facturé |
| GET, POST | `/chantiers/<number>/etapes/<id>/modifier/` | `worksites:step_edit` | office | libellé, dates, équipe ; refusé s'il est facturé |
| POST | `/chantiers/<number>/etapes/<id>/retirer/` | `worksites:step_remove` | office | seulement une étape non terminée, sans photo ni observation |
| POST | `/chantiers/<number>/etapes/<id>/terminer/` | `worksites:step_done` | authenticated + objet | équipe de l'étape, responsable ou bureau (sinon 403) ; sans photo de l'étape et sans `sans_photo=1` : page de rappel (200), rien n'est changé ; fin déjà faite : message, sans erreur |
| POST | `/chantiers/<number>/etapes/<id>/rouvrir/` | `worksites:step_reopen` | authenticated + objet | mêmes personnes (sinon 403) ; refusé s'il est facturé |
| GET, POST | `/chantiers/<number>/photos/ajouter/` | `worksites:photo_add` | authenticated + objet | plusieurs photos, étape au choix (`?etape=<id>` la préchoisit) |
| POST | `/chantiers/<number>/photos/<id>/retirer/` | `worksites:photo_remove` | authenticated + objet | son auteur ou le bureau (sinon 403) ; pour un sous-traitant, chantier terminé ou facturé : message, rien n'est retiré (D-561) |
| GET | `/chantiers/<number>/photos/<id>/` | `worksites:photo` | office_or_field + objet | l'image réduite |
| GET | `/chantiers/<number>/photos/<id>/vignette/` | `worksites:photo_thumb` | office_or_field + objet | la vignette (480 px) |
| GET, POST | `/chantiers/<number>/observations/nouvelle/` | `worksites:observation_add` | authenticated + objet | texte, étape facultative, photos facultatives ; aucune notification |
| POST | `/chantiers/<number>/observations/<id>/retirer/` | `worksites:observation_remove` | authenticated + objet | son auteur ou le bureau (sinon 403) ; pour un sous-traitant, chantier terminé ou facturé : message, rien n'est retiré (D-561) |
| GET, POST | `/chantiers/<number>/documents/ajouter/` | `worksites:document_add` | office | plan ou document, « Contient des prix », « Visible par l'équipe » (jamais les deux) |
| GET, POST | `/chantiers/<number>/documents/envoyer/` | `worksites:document_send` | authenticated + objet | lot L5, rang 17 (D-488) : membre de l'équipe d'une étape non retirée (sinon 403 ; hors du chantier 404) ; une de ses étapes, le fichier, un libellé ; rangé dans « Documents », montré à l'équipe, sans prix, quelles que soient les valeurs envoyées ; chantier facturé ou, pour un sous-traitant, terminé : message, rien n'est ajouté ; le bureau est mené à `document_add` |
| GET, POST | `/chantiers/<number>/documents/<id>/modifier/` | `worksites:document_edit` | office | libellé, nature, les deux cases |
| POST | `/chantiers/<number>/documents/<id>/retirer/` | `worksites:document_remove` | office | retrait doux, fichier effacé après la validation |
| GET, HEAD | `/chantiers/<number>/documents/<id>/fichier/` | `worksites:document_file` | office_or_field + objet | bureau : tous ; terrain : seulement visibles par l'équipe et sans prix, sinon 404 ; réponse par plages comme `documents:file` (vidéo sur l'iPhone), toujours en téléchargement pour un tableur (D-694) |
| GET, POST | `/reglages/etapes-des-chantiers/` | `usual_steps:settings` | office | lot L5, rang 10 (D-485) : les étapes habituelles proposées à « Nouveau chantier », une par ligne, 10 au plus |

## Adresses existantes touchées

| Adresse | Nom | Changement |
|---|---|---|
| `/` | `home` | compteurs D-220, blocs « Échéances chantiers » et « Chantiers en cours (n) », barres vertes, accueil du technicien (compteur « Chantier », cartes vertes) |
| `/planning/`, `/planning/jour/`, `/planning/mois/` | `planning:week`, `planning:day`, `planning:month` | barres vertes, « Sur chantier », repères du mois |
| `/mes-interventions/`, `/mes-interventions/semaine/` | `field:planning`, `field:week` | cartes vertes des étapes (jours occupés, D-271) ; étapes en retard en tête de « Pas encore terminées » (D-272) |
| « À facturer » | `billing:to_invoice` | bloc « Chantiers terminés (n) » en tête |
| Notifications | `notifications:list`, `notifications:open` | type « Chantier en retard », lien vers la fiche si elle est encore visible |

Adresses lues dans `config/urls.py`, `apps/interventions/urls_planning.py` et `apps/interventions/urls_field.py`.

## Fichiers servis

En-têtes des pièces jointes (`apps/interventions/views_attachments.py`) : type déduit du nom gardé, `X-Content-Type-Options: nosniff`, `Content-Disposition` avec le nom nettoyé, `Cache-Control: no-store`. Une seule aide les écrit pour les cinq adresses de fichiers, pièces jointes comprises (revue du plan, R5) : `private_file` (`apps/core/uploads.py`) pour un fichier, `thumbnail_response` (`apps/interventions/photos.py`, cache `vignettes`, clé `vignette-chantier:{pk}` pour les chantiers) pour une vignette. Le choix des documents du terrain passe par `access.field_documents` (R4). Jamais de fichier d'un chantier non visible, d'un document à prix ou non choisi pour le terrain, ni d'un fichier retiré (404).

## Passe de la minute (`notifications_tick`)

Sortie : la ligne du lot F2, inchangée, puis `RESULT worksites late=<n> pushed=<n> failed=<n>` (des nombres seulement). Code 0 quand le contrôle des retards a réussi (rien à faire compris : avant 7 h, jour fermé, aucune étape à signaler) ; code 3 quand il échoue, après la livraison des urgences de la passe et l'écriture de leur ligne (D-273) ; tout autre code : la passe des urgences a échoué (lot F2). Le script du serveur (`deploy/bin/fildeau.py`) note la passe des urgences pour les codes 0 et 3 (avec leur ligne), et l'heure du contrôle des retards pour le code 0 seulement (`worksites-check`, créée si elle manque à la première passe en code 3) ; `watch` : motif « chantiers » après 10 minutes sans contrôle réussi.
