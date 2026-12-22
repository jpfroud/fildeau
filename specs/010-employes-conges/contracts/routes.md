# Contrat des adresses : Employés, congés et jours fériés

Application `staff` (`app_name = "staff"`), incluse dans `config/urls.py` avant les pages « Bientôt ». Chaque vue déclare sa politique (`apps.core.policies`) ; l'inventaire (`tests/test_access_inventory.py`) le vérifie. Anonyme : 302 vers `/connexion/?next=…`. `<pk>` = identifiant du compte ; `<id>` = identifiant de la demande ou de la fermeture.

| Méthode | Adresse | Nom | Politique | Rôle |
|---|---|---|---|---|
| GET | `/employes/` | `staff:list` | office | liste « Employés » (s1-16), recherche `?q=` ; remplace `soon:employes` |
| GET | `/employes/<pk>/` | `staff:detail` | office | fiche : en-tête et tuiles |
| GET, POST | `/employes/<pk>/modifier/` | `staff:edit` | direction | fiche et couleur de planning |
| POST | `/employes/<pk>/photo/ajouter/` | `staff:photo_set` | direction | photo avec la case d'accord |
| POST | `/employes/<pk>/photo/retirer/` | `staff:photo_remove` | direction | retire la photo |
| GET | `/employes/<pk>/photo/` | `staff:photo` | authenticated + objet | bureau, ou la personne elle-même ; sinon 404 |
| GET | `/employes/<pk>/conges/` | `staff:employee_leave` | office | solde, demandes et congés d'un employé |
| POST | `/employes/<pk>/conges/droit/` | `staff:entitlement` | direction | droit annuel et report d'une année |
| GET, POST | `/employes/<pk>/conges/ajouter/` | `staff:leave_add` | direction | saisie directe d'un congé accepté |
| GET | `/employes/<pk>/absences/` | `staff:employee_absences` | office | absences du planning de l'employé (lecture) |
| GET, POST | `/employes/<pk>/documents/` | `staff:documents` | direction | documents de l'employé ; POST : ajoute un document (lot L6, FR-027) |
| GET | `/employes/<pk>/documents/<id>/` | `staff:document_file` | direction + objet | ouvre le fichier, au journal ; document d'un autre employé : 404 |
| GET, POST | `/employes/<pk>/documents/<id>/retirer/` | `staff:document_remove` | direction + objet | confirmation, puis retrait |
| GET | `/conges/` | `staff:leave` | office | demandes à décider, congés à venir, soldes ; remplace `soon:conges` |
| POST | `/conges/<id>/accepter/` | `staff:leave_accept` | direction | accepte ; absence au planning pour un intervenant |
| POST | `/conges/<id>/refuser/` | `staff:leave_refuse` | direction | refuse, motif facultatif |
| POST | `/conges/<id>/retirer/` | `staff:leave_withdraw` | direction | retire un congé accepté |
| GET, POST | `/conges/conservation/` | `staff:retention` | direction | onglet « Conservation » de Paramètres (D-428) : durée de conservation des absences, des congés et des documents d'un employé parti |
| GET | `/profil/conges/` | `staff:my_leave` | authenticated | « Mes congés » : solde et demandes de la personne |
| GET, POST | `/profil/conges/nouvelle/` | `staff:my_leave_new` | authenticated | nouvelle demande pour soi |
| POST | `/profil/conges/<id>/annuler/` | `staff:my_leave_cancel` | authenticated + objet | annule sa demande en attente ; celle d'un autre : 404 |
| GET | `/profil/documents/` | `staff:my_documents` | authenticated | « Mes documents » : ceux de la personne, en lecture (lot L6, FR-028) |
| GET | `/profil/documents/<id>/` | `staff:my_document_file` | authenticated + objet | ouvre son document, au journal ; celui d'un autre : 404 |
| GET, POST | `/reglages/jours-feries/` | `staff:holidays` | direction | canton, jours fériés travaillés (`?annee=`), fermetures |
| POST | `/reglages/jours-feries/fermetures/` | `staff:closure_add` | direction | ajoute une fermeture |
| POST | `/reglages/jours-feries/fermetures/<id>/retirer/` | `staff:closure_remove` | direction | retire une fermeture |

Adresses existantes modifiées :

| Adresse | Nom | Changement |
|---|---|---|
| `/comptes/` | `accounts:list` | renvoie (302) vers `/employes/` ; politique direction inchangée |
| `/comptes/nouveau/` | `accounts:create` | titre « Ajouter un employé » ; après création, vers la fiche (`staff:detail`) |
| `/comptes/<pk>/` | `accounts:detail` | titre « Compte et accès » ; lien de retour vers la fiche |
| `/employes/`, `/conges/` | `soon:employes`, `soon:conges` | retirées des pages « Bientôt » (la rubrique garde son adresse, D-144) |

Employé désactivé : le Bureau reçoit 404 sur `staff:detail`, `staff:employee_leave`, `staff:employee_absences` et `staff:photo` (R10) ; la Direction y accède. Absence du planning liée à un congé accepté : `planning:absence_remove` la refuse avec un message vers « Congés / Vacances » (R9).

Documents d'un employé : pour un sous-traitant, chaque adresse répond 403 (liste fermée de spec 018) ; pour le Bureau et un technicien, celles de la Direction répondent 403, avant toute lecture. Une ouverture (GET) écrit une ligne au journal : aucune autre donnée ne change.

Règles communes : les envois (POST) passent par le jeton CSRF ; une erreur de formulaire répond 200 avec le message lié au champ ; une décision sur une demande déjà décidée répond par un message et une redirection, sans rien changer ; aucune adresse ne porte de donnée personnelle dans sa requête (`?q=` de recherche excepté, comme la liste des comptes avant). Rubrique du menu : `staff:my_leave*` et `staff:my_document*` → « Profil » ; `staff:holidays` et les fermetures → « Paramètres » (onglet « Jours fériés ») ; le reste de `staff:` → « Employés ».
