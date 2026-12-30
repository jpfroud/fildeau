# Data Model — V1 (phase 1)

Noms de code en anglais, libellés en français. Clés primaires entières auto-incrémentées. Horodatages en UTC, affichage en Europe/Zurich. Aucune suppression physique des objets métier : désactivation, statut ou marque de retrait ; seules exceptions, dans le répertoire, une fiche à laquelle rien ne se rattache (D-784) et un occupant enregistré par erreur (D-782), avec une ligne au journal. Les livraisons indiquent quand chaque modèle apparaît ; une migration ne fait qu'ajouter (FR-019).

## L0

### accounts.User (hérite de `AbstractUser`)

| Champ | Type | Règles |
|---|---|---|
| `username` | texte 150, unique | Enregistré en minuscules ; identifiant de connexion |
| `first_name`, `last_name` | texte | Affichés dans le planning et les rapports |
| `role` | choix : `direction`, `bureau`, `technicien` | Obligatoire |
| `is_field_worker` | booléen | Vrai par défaut pour `technicien` ; affectable aux interventions |
| `must_change_password` | booléen | Vrai après création ou réinitialisation par la Direction |
| `provisional_since` | horodatage (migration `accounts/0004`) | Mot de passe provisoire donné le ; ne compte que tant que `must_change_password` est vrai, 30 jours (D-556). Heure de la migration pour les comptes déjà créés, remplie par la base elle-même si la version précédente écrit un compte |
| `password_failures`, `last_password_failure_at` | petit entier positif (0) et horodatage, nullable (migration `accounts/0004`) | Essais faux de suite du mot de passe actuel, demandé pour le changer : attente de D-555 ; remis à zéro par un essai juste ou un nouveau mot de passe provisoire |
| `is_active` | booléen | Faux = connexion et sessions refusées, la raison dite après le mot de passe juste seulement (D-722) ; l'historique reste attribué |
| `sessions_revoked_at` | horodatage, nullable | Posé par « Fermer les sessions », par la réinitialisation du mot de passe et quand le compte reçoit le rôle Bureau ou Direction (D-551) ; toute session ouverte avant est refusée (revue D6) |
| `email` | texte, facultatif | Non utilisé en V1 |
| `is_staff`, `is_superuser` | booléens hérités | Faux pour tous les comptes de l'interface ; administration Django désactivée sur le dev partagé |

Invariants : un compte `technicien` n'a jamais accès aux écrans du bureau, quel que soit `is_staff` ; le rôle est vérifié côté serveur à chaque requête.

### core.AuditEntry (journal)

| Champ | Type | Règles |
|---|---|---|
| `at` | horodatage | Défaut : maintenant |
| `actor` | FK User, nullable | Nul pour une action système (commande, migration) |
| `action` | texte court | Ex. `account.create`, `account.role_change`, `account.deactivate`, `account.password_reset`, `account.sessions_closed` ; `auth.login_refused` (bon mot de passe d'un compte qui n'entre plus, avec la raison, D-556 ; compte désactivé compris, D-722), `auth.current_password_failed` et `auth.current_password_throttled` (essai faux du mot de passe actuel, essai refusé par l'attente avec l'heure de reprise, D-555) ; en L1+ `intervention.update`, `attachment.remove`… |
| `object_type`, `object_id` | texte, texte | Objet concerné |
| `field` | texte, facultatif | Élément modifié |
| `old_value`, `new_value` | texte, facultatif | Jamais de mot de passe ni de secret |

Invariants : entrée ajoutée dans la même transaction que la modification ; jamais modifiée ni supprimée par l'application.

### Tables techniques

Sessions Django (base), tables de django-axes (tentatives et échecs, purge automatique au-delà de 90 jours), `django_migrations`.

## L1 — Demandes et répertoire

Normalisation (D-023, `apps/directory/normalize.py`) : minuscules, sans accents, ponctuation et espaces réduits ; abréviations courantes des rues développées (« av. » → avenue, « ch. » → chemin, « rte » → route, « bd » → boulevard, « pl. » → place, « st » → saint…) ; étages ramenés à un chiffre ou à « rez ». Les clés normalisées sont calculées à l'enregistrement, jamais saisies.

### directory.Requester (demandeur)

`kind` (`regie`, `proprietaire`, `particulier`, `administration`), `name`, `name_key` (nom normalisé, indexé : recherche et reprise d'un demandeur existant de même type et même nom, D-023), `phone`, `email` (facultatif), `address` (texte libre facultatif), `notes`.

### directory.Building (immeuble)

`street`, `number` (facultatif), `postal_code` (4 ou 5 chiffres), `city`, `normalized_key` (unique : rue + numéro + code postal + localité normalisés ; sert aussi à la recherche), `managing_agency` (FK Requester de type `regie`, nullable ; pour un nouvel immeuble, le demandeur s'il est une régie, D-025).

### directory.Location (logement ou partie commune)

`building` (FK), `kind` (`logement`, `partie_commune`), `floor` (texte, facultatif), `designation` (texte : n° ou désignation du logement, ou emplacement de la partie commune, proposé ou libre), `floor_key` et `designation_key` (normalisés) ; clé unique (`building`, `kind`, `floor_key`, `designation_key`). Un logement a un étage ou une désignation ; une partie commune a un emplacement. L'adresse seule (une maison, une ligne reprise d'Excel) est la partie commune de désignation « Lieu non précisé » (`UNSPECIFIED`), une par immeuble : `Location.place` est alors vide, jamais ces mots à l'écran (D-475, D-737).

### directory.Person (occupant ou contact)

`name`, `name_key` (nom normalisé, indexé), `phone`, `email` (facultatif), `notes`. Coordonnées corrigeables ou effaçables (FR-053) sans supprimer la personne liée aux interventions ; le journal note l'élément modifié sans ses valeurs (D-027). Écrite avec le même nom et le même numéro, une personne est reprise, jamais créée deux fois (D-782).

### directory.Occupancy (occupation)

`location` (FK, `kind = logement`), `person` (FK), `start_date`, `end_date` (nullable, postérieure ou égale à l'entrée). Invariant : au plus une occupation sans date de fin par logement (contrainte en base) ; l'enregistrement d'un nouvel occupant clôt l'occupation courante à sa date d'entrée, qui ne peut pas précéder celle du dernier entré (D-024). « Qui habite là » se lit toujours pour un jour (`OccupancyQuerySet.on`, `services.current_occupants`) : entrée au plus tard ce jour-là, sortie après ; le jour de la sortie est celui où le suivant entre. Un occupant annoncé garde sa date quand un autre entre avant lui (D-777). Ses dates se corrigent (`occupancy.update` au journal), et une ligne enregistrée par erreur se retire de la base (`occupancy.remove`, avec le nom, le lieu et les dates ; D-782).

### interventions.Intervention

| Champ | Type | Règles |
|---|---|---|
| `number` | texte unique `AAAA-NNNN` | Attribué à la création par le compteur annuel verrouillé `InterventionCounter` ; année du jour à Zurich |
| `requester` | FK Requester | Obligatoire |
| `location` | FK Location | Obligatoire |
| `onsite_contact` | FK Person, nullable | + `onsite_contact_role` (`occupant`, `concierge`, `autre`) |
| `more_contacts` | table `OnsiteContact` | Contacts sur place après le premier (spec 023, FR-033, D-872) : personne (FK Person), rôle, ordre ; une personne une seule fois par intervention |
| `invoice_recipient` | FK Requester, nullable | Nul = le demandeur |
| `work_order_ref` | texte, facultatif | Référence du bon (complétable plus tard, B-78) |
| `description` | texte | Obligatoire |
| `priority` | choix `normal`, `urgent` | Défaut `normal` |
| `status` | choix (voir états) | Défaut `a_planifier` |
| `appointment_start_date`, `appointment_end_date` | dates, nullables (L2) | Toutes deux vides (pas de rendez-vous) ou toutes deux remplies ; fin ≥ début (un seul jour : fin = début) ; 31 jours au plus (contrôle du service, D-032) |
| `appointment_slot` | choix `heure`, `matin`, `apres_midi`, `journee`, ou vide (L2 ; vide par défaut en base) | Vide ⇔ pas de date ; `heure` impose `start_time` < `end_time` ; les autres créneaux n'ont pas d'heures. Le créneau ou les heures valent pour chaque jour de la période (D-032) |
| `start_time`, `end_time` | heures, nullables (L2) | Seulement avec le créneau `heure` |
| `report` | texte (L3 ; vide par défaut en base) | Compte rendu commun aux intervenants affectés (D-039) |
| `report_updated_at`, `report_updated_by` | horodatage et FK User, nullables (L3) | Dernière modification du compte rendu : affichée, et montrée en cas de conflit (D-039) |
| `continue_reason_kind` | choix `piece_manquante`, `acces_impossible`, `autre`, ou vide (L3 ; vide par défaut en base) | Obligatoire pour « À poursuivre » (contrainte en base) ; gardé ensuite, le journal garde les précédents |
| `continue_reason` | texte (L3 ; vide par défaut en base) | Précision du motif : obligatoire avec `autre` (contrainte en base), facultative sinon (D-035) |
| `invoice_ref` | texte de 40 caractères au plus (L4 ; vide par défaut en base) | Référence de la facture bexio : non vide ⇔ `facturee` (contrainte en base) ; 1 à 40 caractères, lettres, chiffres, espaces et `- / . _ #`, commençant par une lettre ou un chiffre, espaces en trop retirés (contrôle du service) ; doublons permis et signalés (D-045) |
| `closing_reason` | texte (L4 ; vide par défaut en base) | Motif de « Non facturable » ou de « Annulée » (libellés distincts à l'écran) : non vide ⇔ `non_facturable` ou `annulee` (contrainte en base) ; 1 000 caractères au plus ; effacé quand l'intervention quitte ces statuts, le journal le garde (D-044, D-046) |
| `created_by`, `created_at`, `updated_at` | | |
| `version` | entier | Verrou optimiste (FR-047) : incrémenté à chaque enregistrement ; vérifié par l'écran de modification dès L1 |

Les choix de `status` sont tous déclarés dès L1 (contrainte en base) ; seules les transitions arrivent avec leurs livraisons. Depuis L2, une contrainte en base impose une date de rendez-vous à une intervention « Planifiée ».

### interventions.InterventionCounter (compteur annuel, L1)

`year` (entier, clé primaire), `last_number` (entier). Ligne verrouillée (`SELECT … FOR UPDATE`) pendant l'attribution : deux créations simultanées reçoivent deux numéros distincts.

### interventions.Assignment (affectation, L2)

`intervention` (FK), `worker` (FK User, `is_field_worker` vrai), `assigned_by`, `assigned_at` ; unique (`intervention`, `worker`). Seul un compte actif qui intervient sur le terrain peut être ajouté (contrôle du service). L'affectation est un lien : retirer un intervenant supprime la ligne, et le journal de l'intervention garde qui l'a retiré, quand et le nom de l'intervenant (D-033). Un compte désactivé, ou qui n'intervient plus sur le terrain, garde ses affectations (historique, planning du bureau).

`started_at` (horodatage, nullable, L3) : heure à laquelle l'intervenant a touché « Démarrer » ; reprise par « Terminer » pour préremplir ses heures, puis effacée ; effacée aussi quand l'intervention devient « Terminée » ou « À poursuivre » (D-035).

### interventions.TimeEntry (heures, L3)

`intervention`, `worker`, `day`, `start_time` et `end_time` ou `duration_minutes`, `entered_by`, `created_at`, `removed_at`, `removed_by`. Règles (D-036) :

- en base : début et fin, la fin après le début, sans durée ; ou une durée de 1 à 1 440 minutes, sans début ni fin ; retrait complet (date et auteur ensemble) ;
- dans le service : `worker` affecté à l'intervention et qui intervient encore sur le terrain ; jour entre la création de la demande et aujourd'hui (Zurich) ; pas de chevauchement avec les autres heures actives du même intervenant ce jour-là, toutes interventions confondues (les durées n'ont pas de place dans la journée) ; 24 h au plus au total dans la journée ; intervenants verrouillés pendant l'enregistrement (test à deux connexions) ;
- retrait par l'auteur de la saisie ou par l'intervenant concerné, tant que l'intervention est « Planifiée » ou « En cours » : la ligne reste, marquée retirée, avec une entrée de journal.

### interventions.MaterialLine (matériel, L3)

`intervention`, `quantity` (décimal > 0, deux décimales), `unit` (texte court, non vide), `label` (non vide), `added_by`, `created_at`, `removed_at`, `removed_by` (retrait complet en base). Aucun prix. Suggestions (D-037) : libellés actifs employés sur au moins deux interventions différentes, plus ceux de l'intervenant lui-même. Retrait par son auteur seulement, avant la fin de l'intervention.

### interventions.FieldSubmission (jeton d'envoi, L3)

`token` (UUID, clé primaire), `intervention`, `actor`, `created_at`. Écrit dans la même transaction que la saisie du terrain qu'il accompagne : un formulaire renvoyé (réponse perdue sur un réseau faible) est reconnu et n'enregistre rien deux fois (D-040).

### core.FormSubmission (jeton d'envoi hors des interventions, 22.12.2026)

`token` (UUID, clé primaire), `path` (adresse du formulaire), `actor`, `created_at`. Même règle que `interventions.FieldSubmission`, pour les formulaires qui n'ont pas d'intervention : photos, observation, travail supplémentaire et document d'un chantier, heures supplémentaires, entrée au dépôt (D-562). Jamais effacé ; un jeton d'un autre compte ou d'une autre adresse est refusé.

Photos du terrain (L3, D-038) : des `Attachment` de nature `photo`, visibles par le technicien, enregistrées après réduction (JPEG, 2048 px au plus, sans métadonnées).

### interventions.Attachment (pièce jointe, L1/L3)

`intervention`, `file` (chemin sous `media/`, nom généré), `original_name`, `content_type` (PDF ou image JPEG, PNG ou WebP, vérifié sur le contenu, D-026 ; image enregistrée sans la position ni les informations du téléphone, D-554), `size` (≤ 20 Mo) et `sha256` du fichier enregistré, `kind` (`bon`, `photo`, `document` ; `photo` à partir de L3), `visible_to_field` (défaut : faux pour `bon` et `document`, vrai pour `photo` ; D-643), `has_prices` (« Contient des prix », faux par défaut ; un tel document n'est jamais montré au technicien, D-643), `uploaded_by`, `uploaded_at`, `removed_at`, `removed_by`. Retrait : fichier effacé du disque, ligne conservée avec métadonnées et entrée de journal. Servie uniquement par une vue qui vérifie les droits (L1 : Bureau et Direction ; à partir de L2 : intervenant affecté, si visible).

### core.SiteSettings (réglages, L1)

Instance unique (identifiant 1, contrainte en base) : `company_name` (80 lettres au plus dans le formulaire, D-716), `logo` (image PNG, JPEG ou WebP de 2 Mo et 4 000 points de côté au plus (D-057, D-716), lue en entier avant d'être gardée, nom de fichier généré ; gardée telle quelle, ses versions pour l'écran et pour le papier sont calculées, D-715). Créée au premier enregistrement de `/reglages/`, jamais à la lecture.

Journal (L1) : les actions sur une demande et ses pièces jointes portent `object_type = intervention` et l'identifiant de la demande (le journal d'une intervention se lit d'une seule requête, L4) ; celles du répertoire portent le type de la fiche (`requester`, `building`, `location`, `person`, `occupancy`).

## États d'une intervention

```text
a_planifier ──planifier──▶ planifiee ──démarrer──▶ en_cours ──terminer──▶ terminee ──réf. facture──▶ facturee
     ▲            │  ▲            │                   │                       │
     └─retirer RDV┘  └─reprogrammer── a_poursuivre ◀──┘(motif)                 └──motif──▶ non_facturable
toute étape avant terminee ──motif──▶ annulee ──réactiver──▶ a_planifier
bureau : terminee ──rouvrir──▶ en_cours ; planifiee, en_cours, a_poursuivre ──terminer──▶ terminee ; facturee, non_facturable ──retour──▶ terminee
```

| Transition | Qui | Conditions |
|---|---|---|
| `a_planifier` → `planifiee` | Bureau, Direction | Rendez-vous complet et au moins un intervenant |
| `planifiee` → `a_planifier` | Bureau, Direction | Rendez-vous ou tous les intervenants retirés |
| `planifiee` → `en_cours` | Intervenant affecté | « Démarrer » ou première saisie d'heures |
| `planifiee`/`en_cours` → `terminee` | Intervenant affecté ; Bureau, Direction (D-044) | Démarrages effacés |
| `planifiee`/`en_cours` → `a_poursuivre` | Intervenant affecté | Motif obligatoire ; le bureau, lui, reprogramme ou termine (D-044) |
| `a_poursuivre` → `planifiee` | Bureau, Direction | « Planifier » avec un jour et au moins un intervenant ; sinon rien n'est enregistré (D-044) |
| `a_poursuivre` → `terminee` | Bureau, Direction | Démarrages effacés (D-044) |
| `terminee` → `facturee` | Bureau, Direction | Référence de facture valide (D-045) |
| `facturee` → `facturee` | Bureau, Direction | Référence corrigée |
| `facturee` → `terminee` | Bureau, Direction | Référence effacée |
| `terminee` → `non_facturable` | Bureau, Direction | Motif obligatoire |
| `non_facturable` → `terminee` | Bureau, Direction | Motif effacé |
| `terminee` → `en_cours` | Bureau, Direction | « Rouvrir » : l'intervenant peut de nouveau saisir (D-044) |
| `a_planifier`/`planifiee`/`en_cours`/`a_poursuivre` → `annulee` | Bureau, Direction | Motif obligatoire ; démarrages effacés (D-046) |
| `annulee` → `a_planifier` | Bureau, Direction | « Réactiver » : motif effacé, rendez-vous et intervenants gardés (D-046) |

Toute transition est journalisée (statut, référence et motif avant et après) dans la même transaction, sous le verrou de l'intervention, avec la version vérifiée (D-048). Aucune autre transition n'existe (D-044).

Après `terminee`, un intervenant ne modifie plus l'intervention, sauf si le bureau la rouvre. Le technicien voit `facturee` et `non_facturable` comme « Terminée » ; il ne voit plus une intervention `annulee` (404, D-046). « À facturer » = `status = terminee` ; « À reprogrammer » = `status = a_poursuivre`.

L2 (D-032) : la planification partielle (date sans intervenant, ou intervenant sans date) reste `a_planifier` ; le rendez-vous et les intervenants ne se modifient que pour `a_planifier` et `planifiee` (`en_cours` en L3, `a_poursuivre` → `planifiee` en L4).

L3 (D-035, D-043) : un intervenant affecté passe son intervention de `planifiee` à `en_cours` (« Démarrer » ou première saisie d'heures), puis de `planifiee` ou `en_cours` à `terminee` ou `a_poursuivre` ; il ne saisit, ne retire et ne démarre que sur une intervention `planifiee` ou `en_cours`. Le bureau modifie le rendez-vous et les intervenants d'une intervention `en_cours` en gardant une date et au moins un intervenant : elle reste `en_cours`. Un intervenant voit une intervention qui lui est affectée à partir de `planifiee` (tous les statuts sauf `a_planifier` et `annulee`, D-031).

L4 (D-044 à D-048) : le bureau corrige les heures et le matériel en marquant la ligne d'origine retirée et en la remplaçant par une nouvelle, en une seule action et une seule entrée de journal (`time_entry.update`, `material.update` : ancienne et nouvelle valeur) ; ajouts (`time_entry.add`, `material.add`) et retraits (`time_entry.remove`, `material.remove`) comme au terrain, à tout statut ; mêmes contrôles des heures qu'au terrain (D-036), pour un intervenant affecté ou qui a déjà des heures sur l'intervention. Le compte rendu corrigé garde avant et après au journal. Toute correction ou transition du bureau augmente `version` et vérifie celle de l'écran ; rien n'est jamais supprimé.

## Empreintes (CA-10, FR-017)

Manifeste JSON produit par `data_fingerprint` : `{"tables": {"<table>": <nombre de lignes>, …}, "files": {"count": n, "sha256": "<empreinte globale>"}, "version": "<commit>"}`. Aucune valeur de donnée. Comparaison : toute table présente avant doit exister après avec le même nombre de lignes (hors `django_migrations`, tables volatiles : sessions et journaux de django-axes, et métadonnées recréées par Django après chaque migration : `django_content_type`, `auth_permission` ; liste tenue dans `apps/core/fingerprint.py`), empreinte des fichiers identique ; une table ajoutée par la migration est acceptée.
