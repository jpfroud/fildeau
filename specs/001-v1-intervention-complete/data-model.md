# Data Model — V1 (phase 1)

Noms de code en anglais, libellés en français. Clés primaires entières auto-incrémentées. Horodatages en UTC, affichage en Europe/Zurich. Aucune suppression physique des objets métier : désactivation, statut ou marque de retrait. Les livraisons indiquent quand chaque modèle apparaît ; une migration ne fait qu'ajouter (FR-019).

## L0

### accounts.User (hérite de `AbstractUser`)

| Champ | Type | Règles |
|---|---|---|
| `username` | texte 150, unique | Enregistré en minuscules ; identifiant de connexion |
| `first_name`, `last_name` | texte | Affichés dans le planning et les rapports |
| `role` | choix : `direction`, `bureau`, `technicien` | Obligatoire |
| `is_field_worker` | booléen | Vrai par défaut pour `technicien` ; affectable aux interventions |
| `must_change_password` | booléen | Vrai après création ou réinitialisation par la Direction |
| `is_active` | booléen | Faux = connexion et sessions refusées ; l'historique reste attribué |
| `sessions_revoked_at` | horodatage, nullable | Posé par « Fermer les sessions » et par la réinitialisation du mot de passe ; toute session ouverte avant est refusée (revue D6) |
| `email` | texte, facultatif | Non utilisé en V1 |
| `is_staff`, `is_superuser` | booléens hérités | Faux pour tous les comptes de l'interface ; administration Django désactivée sur le dev partagé |

Invariants : un compte `technicien` n'a jamais accès aux écrans du bureau, quel que soit `is_staff` ; le rôle est vérifié côté serveur à chaque requête.

### core.AuditEntry (journal)

| Champ | Type | Règles |
|---|---|---|
| `at` | horodatage | Défaut : maintenant |
| `actor` | FK User, nullable | Nul pour une action système (commande, migration) |
| `action` | texte court | Ex. `account.create`, `account.role_change`, `account.deactivate`, `account.password_reset`, `account.sessions_closed` ; en L1+ `intervention.update`, `attachment.remove`… |
| `object_type`, `object_id` | texte, texte | Objet concerné |
| `field` | texte, facultatif | Élément modifié |
| `old_value`, `new_value` | texte, facultatif | Jamais de mot de passe ni de secret |

Invariants : entrée ajoutée dans la même transaction que la modification ; jamais modifiée ni supprimée par l'application.

### Tables techniques

Sessions Django (base), tables de django-axes (tentatives et échecs, purge automatique au-delà de 90 jours), `django_migrations`.

## L1 — Demandes et répertoire

### directory.Requester (demandeur)

`kind` (`regie`, `proprietaire`, `particulier`, `administration`), `name`, `phone`, `email` (facultatif), `address` (texte libre facultatif), `notes`. Index de recherche sur le nom normalisé (minuscules, sans accents).

### directory.Building (immeuble)

`street`, `number`, `postal_code`, `city`, `normalized_key` (unique : rue + numéro + code postal + localité normalisés), `managing_agency` (FK Requester de type `regie`, nullable).

### directory.Location (logement ou partie commune)

`building` (FK), `kind` (`logement`, `partie_commune`), `floor` (texte, facultatif), `designation` (texte : n° ou désignation du logement, ou emplacement de la partie commune), clé unique (`building`, `kind`, `floor` normalisé, `designation` normalisée).

### directory.Person (occupant ou contact)

`name`, `phone`, `email` (facultatif), `notes`. Coordonnées corrigeables ou effaçables (FR-053) sans supprimer la personne liée aux interventions.

### directory.Occupancy (occupation)

`location` (FK, `kind = logement`), `person` (FK), `start_date`, `end_date` (nullable). Invariant : au plus une occupation sans date de fin par logement ; l'enregistrement d'un nouvel occupant clôt l'occupation courante.

### interventions.Intervention

| Champ | Type | Règles |
|---|---|---|
| `number` | texte unique `AAAA-NNNN` | Attribué à la création par un compteur annuel verrouillé (`InterventionCounter`) |
| `requester` | FK Requester | Obligatoire |
| `location` | FK Location | Obligatoire |
| `onsite_contact` | FK Person, nullable | + `onsite_contact_role` (occupant, concierge, autre) |
| `invoice_recipient` | FK Requester, nullable | Nul = le demandeur |
| `work_order_ref` | texte, facultatif | Référence du bon (complétable plus tard, B-78) |
| `description` | texte | Obligatoire |
| `priority` | choix `normal`, `urgent` | Défaut `normal` |
| `status` | choix (voir états) | Défaut `a_planifier` |
| `appointment_start_date`, `appointment_end_date` | dates, nullables (L2) | Fin ≥ début |
| `appointment_slot` | choix `heure`, `matin`, `apres_midi`, `journee` (L2) | `heure` impose `start_time` < `end_time` |
| `start_time`, `end_time` | heures, nullables (L2) | |
| `report` | texte (L3) | Compte rendu commun |
| `continue_reason_kind`, `continue_reason` | choix + texte (L3) | Obligatoires pour « À poursuivre » |
| `invoice_ref` | texte (L4) | Non vide ⇔ `facturee` |
| `closing_reason` | texte (L4) | Obligatoire pour `non_facturable` et `annulee` |
| `created_by`, `created_at`, `updated_at` | | |
| `version` | entier | Verrou optimiste (FR-047) : incrémenté à chaque enregistrement |

### interventions.Assignment (affectation, L2)

`intervention` (FK), `worker` (FK User, `is_field_worker` vrai), `assigned_by`, `assigned_at` ; unique (`intervention`, `worker`).

### interventions.TimeEntry (heures, L3)

`intervention`, `worker`, `day`, `start_time` et `end_time` ou `duration_minutes`, `entered_by`, `created_at`. Règles : fin > début, durée > 0, pas de chevauchement pour un même intervenant le même jour (contrôle applicatif + test) ; `worker` doit être affecté à l'intervention.

### interventions.MaterialLine (matériel, L3)

`intervention`, `quantity` (décimal > 0), `unit` (texte court), `label`, `added_by`, `created_at`. Suggestions : libellés distincts déjà saisis. Aucun prix.

### interventions.Attachment (pièce jointe, L1/L3)

`intervention`, `file` (chemin sous `media/`, nom généré), `original_name`, `content_type` (PDF ou image, vérifié sur le contenu), `size` (≤ 20 Mo), `sha256`, `kind` (`bon`, `photo`, `document`), `visible_to_field` (défaut : faux pour `bon`, vrai sinon), `uploaded_by`, `uploaded_at`, `removed_at`, `removed_by`. Retrait : fichier effacé du disque, ligne conservée avec métadonnées et entrée de journal. Servie uniquement par une vue qui vérifie les droits.

### core.SiteSettings (réglages, L1)

Instance unique : `company_name`, `logo` (image).

## États d'une intervention

```text
a_planifier ──planifier──▶ planifiee ──démarrer──▶ en_cours ──terminer──▶ terminee ──réf. facture──▶ facturee
     ▲            │  ▲            │                   │                       │
     └─retirer RDV┘  └─reprogrammer── a_poursuivre ◀──┘(motif)                 └──motif──▶ non_facturable
toute étape non finale ──motif──▶ annulee ──réactiver──▶ a_planifier
```

| Transition | Qui | Conditions |
|---|---|---|
| `a_planifier` → `planifiee` | Bureau, Direction | Rendez-vous complet et au moins un intervenant |
| `planifiee` → `a_planifier` | Bureau, Direction | Rendez-vous ou tous les intervenants retirés |
| `planifiee` → `en_cours` | Intervenant affecté, Bureau, Direction | « Démarrer » ou première saisie d'heures |
| `planifiee`/`en_cours` → `terminee` | Intervenant affecté, Bureau, Direction | — |
| `planifiee`/`en_cours` → `a_poursuivre` | Intervenant affecté, Bureau, Direction | Motif obligatoire |
| `a_poursuivre` → `planifiee` | Bureau, Direction | Nouveau rendez-vous |
| `terminee` → `facturee` | Bureau, Direction | Référence de facture non vide |
| `terminee` → `non_facturable` | Bureau, Direction | Motif obligatoire |
| `facturee` → `terminee` | Bureau, Direction | Référence effacée (journalisé) |
| non final → `annulee` | Bureau, Direction | Motif obligatoire |
| `annulee` → `a_planifier` | Bureau, Direction | Réactivation |
| tout retour en arrière | Bureau, Direction | Journalisé |

Après `terminee`, un intervenant ne modifie plus l'intervention. Le technicien voit `facturee` et `non_facturable` comme « Terminée ». « À facturer » = `status = terminee` ; « À reprogrammer » = `status = a_poursuivre`.

## Empreintes (CA-10, FR-017)

Manifeste JSON produit par `data_fingerprint` : `{"tables": {"<table>": <nombre de lignes>, …}, "files": {"count": n, "sha256": "<empreinte globale>"}, "version": "<commit>"}`. Aucune valeur de donnée. Comparaison : toute table présente avant doit exister après avec le même nombre de lignes (hors `django_migrations`, tables volatiles : sessions et journaux de django-axes, et métadonnées recréées par Django après chaque migration : `django_content_type`, `auth_permission` ; liste tenue dans `apps/core/fingerprint.py`), empreinte des fichiers identique ; une table ajoutée par la migration est acceptée.
