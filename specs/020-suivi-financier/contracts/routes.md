# Contrat des adresses : Suivi financier des chantiers (lot F7)

Gestes d'un chantier : application `worksites` (`app_name = "worksites"`), sous `/chantiers/` (`apps/worksites/urls.py`). Onglet de Paramètres : `apps/worksites/urls_cost.py` (`app_name = "hourly_cost"`), inclus dans `config/urls.py` à la racine, comme les autres réglages sous `/reglages/` ; son nom `hourly_cost:settings`, cité par `apps/core/sections.py`, est vérifié par `COST_LINKS` dans `tests/test_boundaries.py` (revue technique, constat 1.6).

Règles communes, celles du lot F5 (`specs/011-chantiers/contracts/routes.md`) :

- chaque vue déclare sa politique (`apps.core.policies`) ; l'inventaire (`tests/test_access_inventory.py`) le vérifie ;
- anonyme : 302 vers `/connexion/?next=…` ;
- « + objet » : le chantier est lu par `worksites_visible_to(user)` ; s'il n'est pas visible : 404, et un travail supplémentaire, une photo ou un acompte d'un autre chantier : 404 ;
- politique refusée (technicien sur une adresse du bureau, Bureau sur une adresse de la Direction) : 403 ; la politique se vérifie avant l'objet, donc un technicien reçoit 403 sur une adresse du bureau, que le chantier existe ou non ;
- geste refusé par l'état (chantier annulé ou facturé, travail déjà classé pour son auteur) : retour à la fiche avec un message, rien n'est changé.

| Méthode | Adresse | Nom | Politique | Rôle |
|---|---|---|---|---|
| GET, POST | `/chantiers/<number>/travaux-supplementaires/nouveau/` | `worksites:extra_add` | authenticated + objet | description (dictée ou écrite), étape facultative (`?etape=<id>` préchoisit une étape non retirée de ce chantier, sinon il est ignoré ; une étape d'un autre chantier ou retirée est refusée à l'envoi), photos facultatives ; chantier annulé : refusé ; retour à l'onglet « Étapes » ; aucune notification ; `token` caché : un formulaire renvoyé ne note qu'un travail (« Déjà enregistré », D-562) |
| POST | `/chantiers/<number>/travaux-supplementaires/<id>/classer/` | `worksites:extra_classify` | office + objet | `state=billable`, `state=not_billable` ou, sur un chantier facturé, `state=included` (« Compris dans la facture », D-673) ; refusé (message) si le chantier est annulé ou si la facture a figé ce travail ; même décision : rien n'est écrit ; travail retiré : retour à la fiche avec un message, rien ne change |
| POST | `/chantiers/<number>/travaux-supplementaires/<id>/retirer/` | `worksites:extra_remove` | authenticated + objet | son auteur tant qu'il est « À classer » et le chantier non annulé ; le bureau tant que le chantier n'est pas annulé et que la facture n'a pas figé le travail (D-673) ; autrement 403 (personne qui n'en a pas le droit) ou message (état ; pour l'auteur, « Ce travail ne peut plus être retiré : demandez au bureau. », sans état) ; déjà retiré : rien ne change, avec un message |
| GET, POST | `/chantiers/<number>/acomptes/nouveau/` | `worksites:deposit_add` | office + objet | montant, date (aujourd'hui proposée), référence bexio facultative ; refusé (message) si le chantier est annulé ou facturé |
| POST | `/chantiers/<number>/acomptes/<id>/retirer/` | `worksites:deposit_remove` | office + objet | refusé (message) si le chantier est annulé ou facturé ; déjà retiré : rien ne change, avec un message |
| GET, POST | `/chantiers/<number>/recapitulatif/` | `worksites:recap` | office + objet | chantier « Terminé » ou « Facturé » ; sinon retour à la fiche avec un message ; devis, étapes, heures, travaux supplémentaires, acomptes (D-676) ; jamais la rentabilité ; imprimable. POST : la référence de facture, comme `worksites:invoice` ; refusée, la page revient avec l'erreur sous le champ (200) ; enregistrée, retour à la fiche (D-677) |
| GET, POST | `/reglages/cout-horaire/` | `hourly_cost:settings` | direction | coût horaire moyen actuel, dernier réglage, changements passés ; onglet « Coût horaire » de Paramètres |

## Adresses existantes touchées

| Adresse | Nom | Changement |
|---|---|---|
| `/chantiers/<number>/` | `worksites:detail` | tuile « Travaux supplémentaires » (sauf chantier annulé) ; bloc « Travaux supplémentaires (n) » de l'onglet « Étapes » ; au bureau : états, classement, carte « Suivi financier » ; à la Direction : rentabilité |
| `/chantiers/<number>/modifier/` | `worksites:edit` | champ « Budget d'heures (facultatif) » ; montant du devis en saisie suisse ; chantier facturé : numéro et montant du devis et budget lus, plus modifiés (D-674) |
| `/chantiers/<number>/etapes/<id>/retirer/` | `worksites:step_remove` | refusé aussi pour une étape qui a un travail supplémentaire non retiré |
| `/chantiers/<number>/photos/<id>/`, `…/vignette/` | `worksites:photo`, `worksites:photo_thumb` | servent aussi les photos des travaux supplémentaires, avec les mêmes droits |
| « À facturer » | `billing:to_invoice` | la ligne d'un chantier terminé montre ses travaux « À facturer » et « À classer » et mène toujours à la fiche ; le lien « Récapitulatif » la suit, jamais dedans ; nombres calculés au rendu de la boîte seulement (revue technique, constats 2.3 et 4.1) ; bloc à part « Travaux pas compris dans la facture » : chantiers facturés qui ont un travail à décider ou à facturer en plus de la facture, chacun menant à sa fiche, hors du compteur du tableau de bord (D-331, D-673) |
| Paramètres | onglets (`apps/core/sections.py`) | onglet « Coût horaire » (`hourly_cost:settings`), rubrique « Paramètres » |

Adresses lues dans `config/urls.py`, `apps/worksites/urls.py` et `apps/core/sections.py`.
