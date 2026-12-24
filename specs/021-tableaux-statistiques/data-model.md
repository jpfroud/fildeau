# Modèle de données : Tableaux, statistiques et reprise des fichiers Excel (lot F15)

Le lot n'a **aucun modèle ni aucune migration** (D-345). Ce document décrit les lignes calculées des tableaux, les séries des statistiques et les colonnes des fichiers importés.

## Colonnes d'un tableau

Chaque tableau est une liste de colonnes déclarées une fois et servies à l'écran, au tri et à l'export :

| Champ | Sens |
|---|---|
| `key` | identifiant stable, en anglais (paramètre de tri et en-tête du CSV) |
| `label` | titre en français, à l'écran et dans le fichier |
| `kind` | `text`, `link` (texte qui mène à une fiche), `int`, `money` (Decimal, CHF, deux décimales), `minutes` (entier, écrit « 96 h 30 »), `date`, `days` (entier, « 12 jours ») |
| `roles` | `office` (Bureau et Direction) ou `direction` ; une colonne `direction` n'existe pas pour le Bureau, ni à l'écran, ni dans l'export, ni comme clé de tri ou de filtre |
| `sortable` | la colonne se trie (croissant, décroissant) ; valeurs vides toujours en dernier |

Une valeur absente s'écrit « — » à l'écran et laisse la cellule vide dans le fichier, jamais 0 (devis absent, heures pas disponibles, rentabilité sans coût horaire).

## Tableau « Chantiers » (US1, FR-003, FR-004)

Une ligne par chantier visible du bureau ; par défaut les chantiers actifs (en préparation, en cours), les autres avec leur filtre ou « Voir tous » (recette R55-4, D-658).

| Colonne | Kind | Rôle | Source |
|---|---|---|---|
| Nom, Numéro | link | office | fiche du chantier ; le nom d'abord, première colonne fixe (D-437) |
| Client, Lieu | text | office | fiche |
| Responsable | text | office | fiche |
| État | text | office | libellé français de l'état |
| Avancement | text | office | étapes terminées sur le total (« 3 / 5 ») |
| Échéance | date | office | prochaine échéance des étapes non terminées |
| Retard | days | office | jours de retard sur l'échéance, vide sinon |
| Devis | money | office | montant du devis |
| Acomptes | money | office | total des acomptes non retirés |
| Reste à facturer | money | office | règle du lot F7 |
| Budget d'heures | minutes | office | budget du chantier |
| Heures du chantier | minutes | office | registre des heures (lot F6) |
| Travaux à facturer | int | office | travaux supplémentaires classés « À facturer » |
| Rentabilité | money | direction | règle du lot F7 (devis moins heures fois coût horaire) |

Filtres : état, responsable, « En retard », « Reste à facturer », recherche dans le numéro, le nom, le client et le lieu.

## Tableau « Sans bon reçu » (US2, FR-005)

Une ligne par intervention visible du bureau, non annulée, sans aucune pièce jointe « Bon de travail » gardée (`AttachmentKind.BON`, `removed_at` vide). Une référence du bon écrite sans fichier joint ne suffit pas : la ligne reste.

| Colonne | Kind | Source |
|---|---|---|
| Numéro | link | fiche de l'intervention ; première colonne fixe (D-437) |
| Intervention (export : Date) | date | à l'écran, le jour du rendez-vous, « — » sans rendez-vous (D-586) ; dans l'export, la date d'intervention de « Suivi » : le rendez-vous, sinon la réception de la demande (D-470) |
| Reçue depuis | days | « Demande reçue depuis » dans la carte (D-586) ; jours depuis la création de la demande (heure suisse) ; pour une intervention importée, la demande date du jour d'intervention (D-476) |
| Demandeur, Lieu | text | fiche ; « Demandeur », le mot des pages des interventions (D-437) |
| Travail | text | objet, sinon début de la description, comme « Suivi » (D-470) |
| État | text | libellé français |
| Intervenants | text | personnes affectées, dans l'ordre du planning |
| N° de facture | text | référence de la facture, « — » sans facture (D-470) |

Filtres : plus de 7, 14 ou 30 jours ; état (« À traiter » par défaut, sans les closes : facturées et non facturables ; « Toutes » ; chaque état sauf « Annulée ») ; clients (sans les particuliers par défaut, particuliers seulement, tous) ; recherche (D-471).

## Tableau « Heures par mois » (US3, FR-006)

Une ligne par personne suivie qui a des heures dans le mois choisi, plus une ligne de total.

| Colonne | Kind | Source |
|---|---|---|
| Personne | text | employé, lien vers ses heures (lot F6) |
| Heures effectuées | minutes | total du mois, comme la carte « Heures » du mois de la personne (`rules.totals`) |
| Heures supplémentaires (« Suppl. » au téléphone, décision 23) | minutes | heures au-delà de la journée de base, même source |
| Semaines validées | text | « 3 sur 4 » : semaines du mois validées sur les semaines du mois qui ont des heures |

Une semaine à cheval sur deux mois compte dans les deux ; ses heures, jour par jour, dans le mois de chaque jour. Mois futur : le mois en cours.

## Tableau « À facturer » (US4, FR-007)

Les éléments de la page « À facturer », lus par les mêmes fournisseurs.

| Colonne | Kind | Source |
|---|---|---|
| Type | text | « Intervention » ou « Chantier » |
| Numéro | link | fiche |
| Objet ou nom du chantier | text | titre de l'intervention, nom du chantier (D-437) |
| Demandeur ou client, Lieu | text | fiche |
| Fin | date | date de fin |
| Heures facturables | minutes | interventions : durée comptée, sinon heures saisies (D-437) |
| Travaux supplémentaires | int | chantiers seulement |

Sous le tableau, un lien vers la page « À facturer », où l'on facture (D-437).

## Tableau « Entretiens à venir » (US4, FR-008)

Une ligne par prochaine échéance d'un entretien actif, dans la période choisie (30, 60 ou 90 jours).

| Colonne | Kind | Source |
|---|---|---|
| Échéance | date | prochaine échéance (lot F14) |
| Création de la demande | date | jour où la demande sera créée |
| Client, Lieu | text | entretien |
| Rythme | text | libellé du rythme |

## Séries des statistiques (US5, FR-015 à FR-017)

Période : les douze derniers mois civils (par défaut) ou une année civile ; un point par mois, heure suisse ; un mois sans donnée vaut 0.

| Série | Valeurs par mois | Règle |
|---|---|---|
| Interventions demandées | nombre | jour de la demande dans le mois, ou jour du rendez-vous s'il est plus tôt (travail saisi après coup) ; une intervention importée, le jour de son travail (D-656) |
| Interventions terminées | nombre | jour de la première entrée du journal `intervention.status` vers « Terminée », ou dernier jour du rendez-vous s'il est plus tôt (saisie après coup, fermeture tardive) ; une intervention importée, le jour de son travail, même remise à facturer après l'import (D-656) |
| Délai d'intervention | médiane en jours (au dixième) et nombre compté | de la création à la première entrée `assignment.start` (D-342) ; sans les importées ni les travaux saisis après coup, rendez-vous avant le jour de la demande (D-656) |
| Délai de fin | médiane en jours (au dixième) et nombre compté | de la création à la première entrée vers « Terminée » (D-342) ; sans les importées ni les travaux saisis après coup (D-656) |
| Heures par personne | total de la période, en minutes | heures effectuées (lot F6), comme le tableau « Heures par mois » |
| Rentabilité des chantiers terminés | montant par chantier terminé dans la période | règle du lot F7 ; sans coût horaire : la phrase « Coût horaire pas encore réglé » remplace le graphique |

## Import (US6, FR-018 à FR-026, FR-030)

Aucun enregistrement : le fichier est lu à la vérification, puis de nouveau à l'import (D-346).

**Jeton de l'aperçu** (signé, `django.core.signing`, sel propre à l'import) : `kind`, `user` (identifiant du compte), `sha256` du fichier ; valable 2 heures.

**Résultat d'une ligne** : numéro de ligne (titres en ligne 1), valeurs lues et nettoyées, puis l'un de : « à créer », « déjà présente dans Fildeau » (D-343), « erreur » avec la colonne et la raison (dont « déjà plus haut dans ce fichier, ligne N »).

**Journal** : `import.done`, objet `import`, avec la sorte et les nombres (créées, déjà présentes), jamais une valeur du fichier ; `export.table`, objet `export`, avec le tableau, le format, les filtres et le nombre de lignes.

Titres comparés sans majuscules, accents, signe final ni espaces en trop ; chaque colonne a aussi ses noms courants (`names`, D-734 : « Tél. », « Natel » et « Mobile » pour « Téléphone », « Mail » pour « E-mail », « Ville » pour « Localité », « Raison sociale » ou « Nom » et « Prénom » pour « Nom du client », « Adresse » avec le numéro à la fin pour « Rue » et « Numéro »…) ; deux colonnes du fichier pour la même : la première remplie, l'autre valeur est dite à l'aperçu ; « Obligatoire » : une ligne sans cette valeur est une erreur. Longueurs : celles des champs des apps.

### Répertoire (clients et immeubles)

Une ligne : un client, et au besoin un immeuble. Une même personne cliente peut revenir sur plusieurs lignes avec des immeubles différents.

| Colonne | Obligatoire | Règle |
|---|---|---|
| Type de client | oui | « Régie », « Propriétaire », « Particulier » ou « Administration publique » |
| Nom du client | oui | 200 caractères au plus |
| Téléphone, E-mail | non | e-mail valide |
| Remarques | non | notes internes du client, écrites seulement sur une fiche nouvelle (D-734) |
| Rue, Numéro, NPA, Localité | non, mais rue, NPA et localité ensemble | NPA de 4 ou 5 chiffres |

- Client déjà présent : un seul client de ce type et de ce nom normalisé (`normalize.name_key`) ; plusieurs : erreur « plusieurs clients portent ce nom ».
- Immeuble déjà présent : même adresse normalisée (`normalize.building_key`).
- Un immeuble créé sur la ligne d'une régie a cette régie pour gérance ; un immeuble déjà présent n'est jamais changé.
- Doublon dans le fichier : même client et même adresse qu'une ligne plus haut.
- Créations : `find_or_create_requester`, `find_or_create_building`, seulement pour ce qui manque.

### Chantiers

| Colonne | Obligatoire | Règle |
|---|---|---|
| Nom du chantier | oui | 120 caractères au plus |
| Type de client, Nom du client | oui | client déjà dans le répertoire (sinon : « client inconnu : importez d'abord le répertoire ») |
| Rue, Numéro, NPA, Localité | oui (sauf numéro) | immeuble repris ou créé |
| Référence du devis | non | 50 caractères au plus |
| Montant du devis | non | montant suisse, positif ou nul |
| Budget d'heures | non | heures entières, positives |
| Responsable | non | nom d'un compte actif (sans majuscules ni accents) ; inconnu ou ambigu : erreur |

- Chantier déjà présent : même référence de devis, si elle est donnée ; sinon même nom normalisé dans le même immeuble.
- Créé « En préparation », sans étape ni équipe (`create_worksite`) ; le bureau ajoute ensuite les étapes. Après l'import, la page compte les chantiers non annulés sans étape active (`worksites.waiting`, une requête) et donne le lien vers les chantiers en préparation (FR-031).

### Articles du dépôt

| Colonne | Obligatoire | Règle |
|---|---|---|
| Famille | oui | 60 caractères au plus ; famille absente : créée (nombre annoncé à l'aperçu) |
| Article | oui | 120 caractères au plus, sans montant (règle du dépôt) |
| Unité | oui | 20 caractères au plus |
| Stock de départ | oui | quantité suisse, positive ou nulle |
| Seuil d'alerte | non | quantité suisse, positive |
| Emplacement | non | 100 caractères au plus |

- Article déjà présent : même nom, sans majuscules, dans la même famille (contrainte du dépôt).
- Créé par `create_article`, qui note le stock de départ comme mouvement « START » du dépôt (FR-023).

### Interventions sans bon (lot L7, D-472 à D-479)

Sorte `interventions` (adresse du modèle : `/tableaux/import/modele/interventions.xlsx` ou `.csv`).

| Colonne | Obligatoire | Règle |
|---|---|---|
| Type de client, Nom du client | oui | client déjà dans le répertoire (sinon : « client inconnu : importez d'abord le répertoire ») ; homonymes : erreur ; nom de 200 caractères au plus |
| Rue, Numéro, NPA, Localité | oui (sauf numéro) | immeuble repris ou créé (gérance : la régie de la ligne) ; rue 200, numéro 20, localité 100 caractères au plus ; NPA de 4 ou 5 chiffres |
| Étage, Logement | non | logement repris ou créé dans l'immeuble, comparé comme au répertoire ; 50 et 100 caractères au plus ; vides : l'adresse seule (D-823) |
| Occupant | non | contact sur place « Occupant » : la personne déjà connue dans l'immeuble, sinon créée ; aucune occupation notée au répertoire ; 200 caractères au plus (D-823) |
| Travail | oui | description de l'intervention, 5 000 caractères au plus, comme la saisie ; objet vide ; le titre est le début de la description (D-478) |
| Date d'intervention | oui | date suisse, ni à venir (jour suisse) ni avant 2000 (D-474) |
| N° de facture | non | règle de la saisie au bureau : 40 caractères au plus, d'abord une lettre ou un chiffre, puis lettres, chiffres, espaces et - / . _ # ; jamais = + - @ en tête (D-045, D-478) |

- Intervention déjà présente : même client, même immeuble, même date d'intervention (date de « Suivi ») et même description comparée sans majuscules ni accents (D-473) ; deux logements connus et différents font deux interventions, l'adresse seule d'un côté suffit pour être la même (D-823) ; deux lectures pour tout le fichier : les clients par leur nom, puis les interventions de ces clients à ces immeubles et à ces dates ; jamais une lecture par ligne ni de toutes les interventions.
- Lieu : le logement de la ligne ; sans étage ni logement, l'adresse seule, en base la partie commune « Lieu non précisé » de l'immeuble, reprise ou créée par `find_or_create_location` (une seule fois par immeuble) ; à l'écran, dans les listes et le PDF, l'adresse sans rien de plus (D-475, D-737).
- Créée par `create_closed_intervention` (`apps/interventions/services.py`, D-476), seule fonction qui crée une intervention close, appelée par l'import seulement : « Terminée » sans numéro de facture, « Facturée » avec ; numéro de l'année de la date d'intervention (`allocate_number(day)`) ; date de la demande au début du jour d'intervention (heure suisse) ; rendez-vous d'un jour, « Toute la journée », sans intervenant ; une seule entrée de journal `intervention.import` (« Importée », avec l'auteur et l'instant réel de l'import) ; ni entrée de création ni entrée de statut ; aucune notification ; aucun bon de travail joint (D-472).
- Aperçu (D-479), sans refus : les lignes nouvelles qui ressemblent à une intervention de Fildeau (même client, même immeuble et même jour, ou même numéro de facture sans majuscules), avec leurs numéros de ligne (20 au plus, puis le nombre) ; « N interventions sans numéro de facture entreront dans « À facturer ». » ; l'attente des créations à la main, seulement si des lignes nouvelles sont de l'année en cours. Une lecture pour les ressemblances, rien gardé d'une étape à l'autre.
- Ligne d'exemple du modèle : client et adresse fictifs (« Exemple »), date passée écrite en texte (« 05.12.2026 »), numéro de facture conforme ; consigne : n'importer que les interventions pas encore dans Fildeau.
- Hors des statistiques des interventions (D-477).
