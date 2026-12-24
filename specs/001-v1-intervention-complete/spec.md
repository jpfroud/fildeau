# Feature Specification: V1 — une intervention complète, de la demande à la facturation

**Feature Branch**: `001-v1-intervention-complete`

**Created**: 2026-12-11

**Status**: Validée par JP le 11.12.2026 (T064). Rédigée d'après le cadrage validé par JP le 11.12.2026 (D-001) et les décisions validées D-002 et D-020 à D-022 ; choix par défaut listés dans « Assumptions », à revoir pendant les itérations

**Input**: User description: « V1 de Fildeau : suivre une intervention de sanitaire de la demande jusqu'à la facturation, d'après `docs/project/cadrage-v1.md` (validé par JP le 11.12.2026) et les décisions D-002 et D-020 à D-022 de `docs/project/decisions.md`. »

Contexte : une PME de sanitaire reçoit ses demandes d'intervention par e-mail, téléphone et papier. Le bureau crée l'intervention avec le PDF du bon et la planifie ; le technicien la consulte sur son téléphone et saisit heures, matériel, photos et compte rendu ; le bureau contrôle, puis tient la liste « À facturer », où la référence de la facture bexio est saisie à la main. Les identifiants B-xx renvoient à la discovery (dossier privé, hors dépôt).

## Clarifications

### Session 2026-12-11

Réponses par défaut : l'option recommandée a été appliquée sans attendre JP (consigne du 11.12.2026 : ne pas bloquer, avancer avec les choix recommandés). Chacune est à revoir avec lui ou le client à l'itération suivante.

- Q: Qui peut faire passer une intervention d'un statut à l'autre, et quelles transitions sont permises ? → A: Planifier (date et au moins un intervenant) fait passer « À planifier » à « Planifiée », retirer la date ou tous les intervenants ramène à « À planifier » ; un intervenant affecté fait passer ses interventions de « Planifiée » à « En cours », et de « Planifiée » ou « En cours » à « Terminée » ou « À poursuivre », puis ne peut plus les modifier ; le Bureau et la Direction peuvent faire toutes les transitions, y compris les retours en arrière, toujours journalisées ; « Annulée » peut être réactivée en « À planifier » ; une intervention « Facturée » revient à « Terminée » seulement si le bureau efface sa référence de facture.
- Q: Les échecs de sauvegarde et les indisponibilités doivent-ils déclencher une alerte ? → A: Oui, par e-mail, via un service de surveillance externe gratuit : sauvegarde en échec ou absente depuis plus de 26 heures, application injoignable plus de 5 minutes ; obligatoire avant les premières données réelles, comme la copie des sauvegardes hors du serveur (D-009).
- Q: Comment éviter les doublons d'immeubles et de logements dans le répertoire ? → A: Un immeuble est identifié par son adresse normalisée (rue, numéro, code postal, localité) : saisir une adresse déjà connue reprend l'immeuble existant ; un logement est unique dans son immeuble par étage et désignation.
- Q: Une courte interruption du service pendant une mise à jour est-elle acceptable ? → A: Oui, moins de 2 minutes, de préférence hors des heures de travail ; pas d'engagement formel de disponibilité pendant le pilote (un seul serveur).
- Q: Comment nomme-t-on les personnes qui travaillent sur une intervention ? → A: « Intervenant » : tout compte affecté à une intervention, technicien ou membre de la Direction qui intervient sur le terrain ; « Technicien » désigne le rôle et ses restrictions.

### Session 2026-12-13

- Q: Une mise à jour peut-elle encore interrompre le travail ? → A: Non (exigence de JP, D-071) : un déploiement ou un retour arrière ne doit pas interrompre le travail (ni page de maintenance, ni saisie perdue, ni déconnexion). Seule une migration incompatible, exceptionnelle, se déploie hors des heures de travail avec la page de maintenance (ADR-0004). Remplace la réponse du 11.12.2026 sur les interruptions courtes ; voir SC-012.

## User Scenarios & Testing *(mandatory)*

Les parcours suivent l'ordre des livraisons L0 à L5 du backlog (`docs/plans/backlog.md`) ; L6 (clôture) vérifie l'ensemble. Chaque parcours est démontrable seul, sur une instance locale avec des données fictives ; le dev partagé ne reçoit que de vraies données, à partir du premier usage par le client (T092), jamais de démonstration (US1-7).

### User Story 1 - Accès sécurisé et données durables (Priority: P1) — livraison L0

La Direction ouvre l'adresse de l'application, se connecte avec son compte personnel et crée les comptes de son équipe (Bureau, Technicien). Tout ce qui est saisi est conservé à travers les mises à jour, sauvegardé chaque jour et restaurable.

**Why this priority**: sans accès sécurisé ni garantie de conservation, aucune donnée réelle ne peut être saisie ; tous les autres parcours en dépendent.

**Independent Test**: ouvrir l'adresse publique, se connecter avec un compte Direction, créer un compte Technicien, se connecter avec ce compte ; déployer une nouvelle version et vérifier que les comptes sont intacts ; restaurer une sauvegarde sur une copie et comparer les comptages.

**Acceptance Scenarios**:

1. **Given** une personne non connectée, **When** elle ouvre n'importe quelle page, **Then** elle est dirigée vers la page de connexion, et seule la connexion sécurisée est possible (une adresse non sécurisée redirige vers la version sécurisée).
2. **Given** un compte Direction, **When** il crée un compte avec le rôle Bureau ou Technicien et un mot de passe provisoire, **Then** la personne se connecte avec ses propres identifiants et doit choisir un nouveau mot de passe à sa première connexion, dans les 30 jours (D-556).
3. **Given** cinq échecs de connexion successifs pour un même compte depuis une même origine, **When** une sixième tentative a lieu dans les 15 minutes, **Then** elle est refusée avec un message clair, et l'événement est journalisé.
4. **Given** un compte désactivé par la Direction, **When** la personne tente de se connecter ou d'utiliser une session ouverte, **Then** l'accès est refusé, et la page de connexion en dit la raison après son mot de passe juste seulement (D-722) ; ses saisies passées restent attribuées à son nom.
5. **Given** des données existantes sur le dev partagé, **When** une nouvelle version comportant une migration est déployée, **Then** une sauvegarde vérifiée a été faite juste avant, et les comptages et empreintes des données et des fichiers sont identiques après le déploiement.
6. **Given** une sauvegarde, **When** le test de restauration s'exécute, **Then** une copie restaurée séparée est complète (comptages et empreintes identiques à la source) et le résultat est consigné.
7. **Given** l'environnement du dev partagé, **When** quelqu'un lance une remise à zéro, une suppression de volume ou un chargement de données de démonstration avec les outils du projet, **Then** l'outil refuse et explique pourquoi.
8. **Given** une version dont les contrôles automatiques ne sont pas tous verts, **When** on demande son déploiement, **Then** le déploiement est refusé.

---

### User Story 2 - Saisir une demande et alimenter le répertoire (Priority: P2) — livraison L1

Le bureau reçoit un appel ou un e-mail et crée la demande : demandeur, lieu, contact sur place, destinataire de la facture, référence et PDF du bon, description, priorité. Les régies, immeubles, logements et occupants connus sont proposés pendant la frappe ; les nouveaux sont créés sans quitter le formulaire.

**Why this priority**: c'est le point d'entrée de tout le suivi ; il remplace la ressaisie et les pense-bêtes (B-01 à B-05, B-78).

**Independent Test**: saisir une demande téléphonique complète avec un immeuble et un occupant inconnus, puis une deuxième au même logement : le lieu est proposé ; consulter l'historique du logement.

**Acceptance Scenarios**:

1. **Given** le bureau au téléphone, **When** il saisit demandeur, lieu, contact, description et priorité, **Then** la demande est créée au statut « À planifier » en moins de 2 minutes, sans écran supplémentaire pour un lieu ou un contact inconnu (CA-1).
2. **Given** une régie, un immeuble, un logement ou un occupant déjà connus, **When** le bureau tape les premières lettres, **Then** ils sont proposés et sélectionnables ; un élément inconnu est ajouté au répertoire à l'enregistrement de la demande (B-04).
3. **Given** une demande, **When** le bureau ne précise pas le destinataire de la facture, **Then** c'est le demandeur ; il peut en choisir un autre (régie, propriétaire, particulier, administration publique).
4. **Given** un lieu en partie commune, **When** le bureau le saisit, **Then** il choisit un emplacement proposé (buanderie, cave, cage d'escalier…) ou en saisit un librement (B-05).
5. **Given** un PDF du bon joint à la demande, **When** il est enregistré, **Then** il n'est pas visible par les techniciens tant que le bureau n'a pas coché « visible par le technicien » ; les autres documents restent aussi « Bureau seulement » d'avance, sauf si le bureau choisit « Montré au technicien » ; « Contient des prix » les garde au bureau, et « Montrer au technicien » se fait en un toucher sur la fiche (D-020, D-643).
6. **Given** une pièce jointe de plus de 20 Mo ou d'un type autre que PDF ou image, **When** le bureau l'ajoute, **Then** elle est refusée avec un message clair (CA-2).
7. **Given** une demande créée sans bon (appel), **When** le bon arrive plus tard, **Then** le bureau le joint et renseigne sa référence sur la même intervention, sans doublon (B-78).
8. **Given** une demande « urgente », **When** elle figure dans une liste, **Then** elle porte un badge « Urgent » et apparaît avant les demandes normales (D-021).
9. **Given** un logement dont l'occupant change, **When** le bureau enregistre le nouvel occupant, **Then** l'ancien reste dans l'historique avec ses dates d'occupation, et l'historique du logement et de l'immeuble liste toutes leurs interventions, y compris celles des anciens occupants (B-51, CA-9).

---

### User Story 3 - Planifier les interventions (Priority: P3) — livraison L2

Le bureau fixe un rendez-vous (heure de début et de fin, ou demi-journée, ou journée, éventuellement sur plusieurs jours) et affecte un ou plusieurs techniciens. Il voit le planning de la semaine par technicien, la liste « À planifier » et un accueil qui résume la situation.

**Why this priority**: la planification relie la demande au terrain ; c'est la vue quotidienne de la direction (B-20 à B-22).

**Independent Test**: planifier une demande sur deux techniciens, vérifier qu'elle apparaît dans le planning des deux et disparaît de « À planifier ».

**Acceptance Scenarios**:

1. **Given** une intervention « À planifier », **When** le bureau fixe une date et une heure de début et de fin et affecte un technicien, **Then** elle passe à « Planifiée » et apparaît dans le planning de la semaine de ce technicien.
2. **Given** une intervention à planifier sans heure précise, **When** le bureau choisit « matin », « après-midi » ou « journée », **Then** le planning l'affiche sur ce créneau (B-20).
3. **Given** une intervention affectée à deux techniciens, **When** chacun consulte son planning ou son téléphone, **Then** elle apparaît chez les deux (CA-3).
4. **Given** un technicien déjà occupé sur un créneau, **When** le bureau l'affecte à une autre intervention qui chevauche ce créneau, **Then** un avertissement s'affiche, sans empêcher l'affectation.
5. **Given** des interventions non planifiées, **When** le bureau ouvre « À planifier », **Then** il les voit toutes, les urgentes en premier, puis les plus anciennes.
6. **Given** la Direction ou le Bureau à l'accueil, **When** la page s'affiche, **Then** un résumé (à planifier, urgentes, aujourd'hui, à reprogrammer, à facturer) précède le planning de la semaine (B-22).
7. **Given** une intervention planifiée, **When** le bureau la déplace ou retire un technicien, **Then** le planning et le téléphone des personnes concernées sont à jour, et l'ancien rendez-vous reste dans le journal.

---

### User Story 4 - Le technicien traite l'intervention sur son téléphone (Priority: P4) — livraison L3

Le technicien voit « Aujourd'hui » et « À venir », ouvre la fiche (adresse avec itinéraire, contact à appeler en un geste, description, documents visibles), puis saisit heures, matériel, photos et compte rendu, et termine l'intervention ou la met « À poursuivre » avec un motif.

**Why this priority**: c'est la source des informations à facturer et le principal gain de temps pour le terrain (B-30 à B-34, B-08, B-09, B-75).

**Independent Test**: sur un téléphone, avec un compte Technicien, traiter une intervention de bout en bout ; vérifier qu'aucune donnée d'un autre technicien ou de facturation n'est accessible.

**Acceptance Scenarios**:

1. **Given** un technicien connecté sur son téléphone, **When** il ouvre l'application, **Then** il voit ses interventions du jour (« Aujourd'hui ») et les suivantes (« À venir »), et aucune autre.
2. **Given** la fiche d'une intervention, **When** il touche l'adresse, **Then** l'itinéraire s'ouvre dans Google Maps, sur tous les téléphones (D-480, 22.12.2026 : demande B5 du client) ; **When** il touche le contact, **Then** l'appel est proposé (B-75).
3. **Given** une intervention planifiée, **When** il touche « Démarrer » puis « Terminer », **Then** les heures de début et de fin sont préremplies et modifiables, et l'intervention passe à « En cours » au premier démarrage.
4. **Given** une intervention à deux techniciens, **When** l'un saisit ses heures, **Then** il peut appliquer les mêmes heures à son collègue affecté ; chaque saisie indique qui l'a faite (B-31).
5. **Given** une intervention sur plusieurs jours, **When** les techniciens saisissent leurs heures chaque jour, **Then** toutes les journées sont conservées et le compte rendu reste unique (B-09).
6. **Given** la fiche, **When** il ajoute du matériel, **Then** il saisit quantité, unité et libellé, avec des suggestions tirées des libellés déjà utilisés ; aucun prix n'est demandé ni affiché (B-33).
7. **Given** la fiche, **When** il ajoute des photos avec l'appareil photo ou la galerie, **Then** elles sont jointes à l'intervention, visibles par le bureau et les techniciens affectés ; il peut retirer ses propres photos tant que l'intervention n'est pas terminée.
8. **Given** la fiche, **When** il écrit le compte rendu (clavier ou dictée du clavier du téléphone), **Then** le texte est enregistré et partagé par les techniciens affectés.
9. **Given** une intervention planifiée ou en cours, **When** il choisit « Terminée », **Then** elle passe à « Terminée » et il ne peut plus la modifier ; **When** il choisit « À poursuivre », **Then** un motif est obligatoire (motifs proposés : pièce manquante, accès impossible, autre) et l'intervention rejoint la liste « À reprogrammer » du bureau (B-08).
10. **Given** un technicien, **When** il tente d'ouvrir par adresse directe une intervention qui ne lui est pas affectée, une page du bureau, le répertoire ou une donnée de facturation, **Then** l'accès est refusé (CA-4).
11. **Given** un réseau faible, **When** un enregistrement échoue, **Then** un message clair s'affiche et la saisie reste à l'écran pour réessayer ; aucun fichier partiel n'est conservé.

---

### User Story 5 - Contrôler et suivre la facturation (Priority: P5) — livraison L4

Le bureau relit et corrige le dossier (chaque modification est journalisée), tient la liste « À facturer » des interventions terminées, saisit la référence de la facture bexio (« Facturée ») ou marque « Non facturable » avec un motif, et reprogramme les interventions « À poursuivre ». Une vue de suivi globale, filtrable, remplace les tableaux tenus à côté.

**Why this priority**: c'est la finalité du produit : aucune intervention terminée oubliée dans la facturation (B-06, B-07, B-37, B-77, B-79).

**Independent Test**: terminer une intervention sur le téléphone, la retrouver dans « À facturer », corriger une heure, saisir une référence de facture, vérifier le journal et la vue de suivi.

**Acceptance Scenarios**:

1. **Given** une intervention que le technicien a terminée, **When** le bureau ouvre « À facturer », **Then** elle y figure ; la liste contient exactement les interventions terminées, ni facturées ni non facturables (CA-7).
2. **Given** une intervention dans « À facturer », **When** le bureau saisit la référence de la facture bexio, **Then** elle passe à « Facturée », quitte la liste, et la référence apparaît dans la vue de suivi.
3. **Given** une intervention terminée, **When** le bureau la marque « Non facturable », **Then** un motif est obligatoire et elle quitte « À facturer ».
4. **Given** une intervention, **When** le bureau corrige une heure, un matériel, le compte rendu ou une information de la demande, **Then** le journal enregistre qui, quand, l'élément modifié, l'ancienne et la nouvelle valeur ; le journal est consultable par la Direction et le Bureau (CA-6, B-37).
5. **Given** une intervention « À poursuivre », **When** le bureau fixe un nouveau rendez-vous, **Then** elle repasse à « Planifiée » et quitte « À reprogrammer ».
6. **Given** une demande sans suite, **When** le bureau l'annule, **Then** un motif est obligatoire, elle passe à « Annulée » et reste consultable ; aucune intervention n'est jamais supprimée (B-77).
7. **Given** la vue de suivi, **When** le bureau filtre par état, demandeur, période, priorité ou adresse, **Then** il voit pour chaque intervention son numéro, sa date, son demandeur, son adresse, son état et sa référence de facture (B-79).
8. **Given** un technicien, **When** il consulte une intervention terminée ou facturée, **Then** il voit seulement « Terminée », sans référence de facture ni statut de facturation (B-07).
9. **Given** deux personnes du bureau qui modifient la même intervention en même temps, **When** la seconde enregistre, **Then** elle est avertie du conflit et rien n'est écrasé sans qu'elle le voie.

---

### User Story 6 - Exporter la liste et le rapport d'intervention (Priority: P6) — livraison L5

Le bureau exporte une liste filtrée (à facturer, période, demandeur) en fichier tableur et produit, pour chaque intervention, un rapport PDF avec les informations, les heures, le matériel, le compte rendu et les photos, à joindre à la facture ou à envoyer à la régie.

**Why this priority**: les exports relient Fildeau à bexio et aux régies sans intégration (B-36, B-74).

**Independent Test**: filtrer « À facturer » sur un mois, exporter en tableur et en CSV, comparer avec la liste affichée ; produire le PDF d'une intervention avec photos.

**Acceptance Scenarios**:

1. **Given** une liste filtrée, **When** le bureau l'exporte, **Then** le fichier tableur et le fichier CSV contiennent exactement les interventions affichées, avec les colonnes de la liste (CA-8).
2. **Given** une intervention, **When** le bureau demande son rapport, **Then** le PDF contient le nom et le logo de l'entreprise, le numéro, le demandeur, le lieu, la description, les heures par technicien et par jour, le matériel, le compte rendu et les photos, sans aucun prix (B-36).
3. **Given** un technicien, **When** il tente d'exporter une liste ou d'obtenir un rapport PDF, **Then** l'accès est refusé.
4. **Given** un export, **When** il est produit, **Then** il ne contient que des données de l'instance qui l'a produit (aucune donnée d'une autre entreprise ou d'un autre environnement).

---

### Edge Cases

- Technicien retiré d'une intervention pendant qu'il la consulte : il perd l'accès à la prochaine action, sans erreur technique affichée.
- Compte d'un technicien désactivé : ses interventions passées et ses heures restent consultables par le bureau, à son nom.
- Téléphone perdu : la Direction désactive le compte ou ferme ses sessions ; l'accès est coupé immédiatement.
- Heure de fin antérieure au début, durée nulle ou chevauchement de deux saisies du même technicien le même jour : la saisie est refusée avec un message clair.
- Intervention terminée puis corrigée par le bureau : la correction est journalisée ; si le statut revient avant « Terminée », elle quitte « À facturer ».
- Intervention facturée dont la référence est fausse : le bureau corrige la référence, la correction est journalisée.
- Doublon dans le répertoire (même immeuble saisi deux fois avec une orthographe différente) : les suggestions limitent les doublons ; le bureau peut corriger une fiche ; la fusion de doublons est hors V1.
- Téléversement interrompu (photo, PDF) : aucun fichier partiel n'est conservé, l'utilisateur peut réessayer.
- Photo très lourde (au-delà de 20 Mo) : refusée avec un message ; les photos acceptées sont réduites à une taille adaptée à l'écran et au rapport.
- Intervention reprogrammée plusieurs fois : toutes les heures saisies sont conservées.
- Demande urgente créée hors des heures de bureau : badge et tri seulement, pas de notification en V1.
- Mise à jour dont la migration échoue sur la copie de répétition : le déploiement s'arrête avant de toucher aux données, la version en service reste en place.
- Contrôle de santé en échec après un déploiement : la version précédente est remise en service, les données restent intactes.
- Espace disque insuffisant pour une sauvegarde : la sauvegarde et le déploiement échouent de façon visible ; rien n'est supprimé pour faire de la place sans décision humaine.

## Requirements *(mandatory)*

### Functional Requirements

**Accès, comptes et droits (L0, puis chaque livraison)**

- **FR-001**: Le système DOIT exiger une connexion pour toute page et toute donnée ; seule la connexion sécurisée est acceptée, et le navigateur est instruit de ne plus utiliser que celle-ci (CA-12). Un envoi sans connexion DOIT être refusé sans être lu ; la personne dont la session vient de finir arrive sur la page de connexion, qui le lui dit (D-722), puis revient à la page de son formulaire (D-550).
- **FR-002**: Chaque personne DOIT disposer d'un compte individuel (identifiant et mot de passe) ; aucun compte partagé.
- **FR-003**: Le système DOIT proposer trois rôles : Direction (tout, y compris comptes et réglages), Bureau (demandes, planning, répertoire, contrôle, facturation, exports ; pas la gestion des comptes), Technicien (uniquement ses interventions et leurs documents visibles).
- **FR-004**: Les droits DOIVENT être vérifiés côté serveur, pour chaque page, chaque action et chaque objet (intervention, pièce jointe, export), jamais par le seul masquage de l'interface ; chaque refus est couvert par un test négatif (CA-4).
- **FR-005**: Un technicien NE DOIT jamais voir de prix, de référence de facture, de statut « Facturée », « Non facturable » ou de liste « À facturer », ni le répertoire global (B-07).
- **FR-006**: La Direction DOIT pouvoir créer un compte, choisir son rôle, indiquer s'il intervient sur le terrain, le désactiver, réinitialiser son mot de passe (ce qui débloque aussi sa connexion, D-712 ; mot de passe provisoire à changer à la première connexion, par un mot de passe différent, dans les 30 jours : ensuite la page de connexion dit d'en demander un nouveau, sans rien dire du compte à qui n'a pas le bon mot de passe, D-556 ; de même pour un compte désactivé, D-722) et fermer ses sessions. Donner le rôle Bureau ou Direction DOIT fermer les sessions du compte (D-551).
- **FR-007**: Après 5 échecs de connexion successifs pour un même compte depuis une même origine, le système DOIT refuser les tentatives suivantes pendant 15 minutes, avec un message clair, et journaliser l'événement (CA-12). Au-delà de 10 échecs en 15 minutes sur un même compte, toutes origines confondues, ou de 30 depuis une même origine, tous comptes confondus, il DOIT aussi refuser les tentatives sans vérifier le mot de passe, pendant 15 minutes au plus, sauf depuis un navigateur où le compte s'est déjà connecté ; une origine IPv6 compte pour son bloc /64 (T111). Une tentative refusée NE DOIT PAS prolonger le blocage (D-712) ; la page DOIT dire l'heure de sa fin et ramener à la connexion, à l'identique pour un compte qui n'existe pas, et la Direction (le bureau pour un sous-traitant) DOIT voir le blocage d'un compte et pouvoir y mettre fin, au journal (D-713). Le mot de passe actuel, demandé pour le changer, DOIT suivre l'attente des codes de la double authentification, avec un compteur à part : 5 essais faux, puis 15 minutes, doublées à chaque nouvel essai faux, 24 heures au plus (D-555).
- **FR-008**: Les mots de passe DOIVENT compter au moins 12 caractères, ne pas figurer parmi les mots de passe courants et être stockés sous une forme non réversible conforme à l'état de l'art. Une règle non tenue se lit sous le nouveau mot de passe ; sous la confirmation, seulement que les deux ne sont pas les mêmes (D-723).
- **FR-009**: Une session DOIT expirer après 7 jours sans utilisation et au plus tard 30 jours après la connexion ; la déconnexion est possible sur chaque écran.
- **FR-010**: Les événements de sécurité (connexions, échecs, blocages, changements de rôle, désactivations, réinitialisations) DOIVENT être journalisés, sans mot de passe ni donnée sensible dans les journaux.

**Durabilité des données et exploitation (L0)**

- **FR-011**: Les données et les fichiers du dev partagé DOIVENT être conservés à travers les mises à jour, les redémarrages et les changements de version ; aucune mise à jour ne supprime ni ne réinitialise de données.
- **FR-012**: Le système DOIT être sauvegardé automatiquement chaque jour (base de données et fichiers), sous forme chiffrée, avec une rétention de 7 sauvegardes quotidiennes, 4 hebdomadaires et 12 mensuelles.
- **FR-013**: Une copie des sauvegardes DOIT être conservée hors du serveur, avec restauration testée, **avant la saisie des premières données réelles** (D-009) ; jusque-là, les sauvegardes sont locales et aucune donnée réelle n'est saisie.
- **FR-014**: La restauration DOIT être vérifiée automatiquement au moins une fois par semaine sur une copie séparée (comptages et empreintes identiques), et un exercice manuel de restauration DOIT être documenté (CA-11).
- **FR-015**: Chaque déploiement DOIT être précédé d'une sauvegarde vérifiée et d'une répétition des migrations sur une copie restaurée ; si l'une échoue, le déploiement s'arrête sans toucher aux données.
- **FR-016**: Seule une version ayant passé tous les contrôles automatiques PEUT être déployée, et c'est exactement l'artefact contrôlé qui est déployé ; le déploiement est déclenché par une personne autorisée.
- **FR-017**: Après chaque déploiement, un contrôle de santé DOIT vérifier que l'application répond et que les comptages et empreintes des données et fichiers sont inchangés ; en cas d'échec, la version précédente est remise en service (CA-10).
- **FR-018**: Les outils du projet DOIVENT refuser, dans un environnement qui contient des données réelles, toute remise à zéro, suppression de volume ou chargement de données de démonstration ; ce refus est testé.
- **FR-019**: Les évolutions du modèle de données DOIVENT être non destructives ; une suppression ou transformation irréversible se fait en deux versions successives, avec accord explicite du responsable technique.
- **FR-020**: L'environnement local et la CI DOIVENT utiliser uniquement des données fictives, générées par une commande dédiée.
- **FR-054**: Avant les premières données réelles, une alerte par e-mail DOIT prévenir le responsable de maintenance d'une sauvegarde en échec ou absente depuis plus de 26 heures, et d'une application injoignable depuis plus de 5 minutes ; les sauvegardes signalent leur résultat dès qu'une adresse de surveillance est configurée.

**Demandes et répertoire (L1)**

- **FR-021**: Le bureau DOIT pouvoir créer une intervention avec : demandeur, lieu, contact sur place, destinataire de la facture (par défaut le demandeur), référence du bon (facultative), description, priorité (normale ou urgente) et pièces jointes ; elle reçoit un numéro unique lisible (année et numéro d'ordre).
- **FR-022**: Les demandeurs DOIVENT être de type régie, propriétaire, particulier ou administration publique.
- **FR-023**: Le répertoire DOIT organiser les lieux en régie → immeuble (adresse) → logement (étage, désignation) ou partie commune (emplacement proposé ou libre), et conserver les occupants successifs d'un logement avec leurs dates (B-51). L'occupant actuel est celui du jour, heure suisse : entré ce jour-là au plus tard, pas encore sorti ; un occupant annoncé pour plus tard s'écrit « À partir du 01.03.2027 : … » et ne remplace personne avant ce jour, ni sur les fiches, ni dans les propositions, ni dans une demande (D-777). Un immeuble est unique par adresse normalisée (rue, numéro, code postal, localité) et un logement par immeuble, étage et désignation : saisir un lieu déjà connu le reprend au lieu d'en créer un doublon. L'étage et la désignation sont facultatifs : sans eux (une maison, un bon qui ne dit que la rue), le lieu est l'adresse seule, une par immeuble, écrite partout par l'adresse (R05-2, D-737). Quand le contact « Occupant » d'une demande à faire n'est pas l'occupant du jour, la fiche de l'intervention DOIT le dire au bureau et proposer de l'enregistrer, sans rien changer d'elle-même (D-782). Le bureau DOIT pouvoir corriger les dates d'un occupant, noter son départ sans remplaçant et retirer une ligne enregistrée par erreur, avec journalisation (D-782). La fiche d'un immeuble DOIT dire l'occupant du jour à côté de chaque logement.
- **FR-024**: La saisie d'une demande DOIT proposer les éléments connus du répertoire pendant la frappe et créer les éléments inconnus à l'enregistrement, sans écran supplémentaire (B-04, CA-1).
- **FR-025**: Le bureau DOIT pouvoir joindre un bon reçu plus tard et compléter sa référence sur une intervention existante (B-78).
- **FR-026**: Les pièces jointes DOIVENT être des PDF ou des images de 20 Mo au plus ; chacune porte une case « visible par le technicien », décochée par défaut pour le bon de travail et les autres documents, cochée pour les photos (D-020, D-643, CA-2) ; un document marqué « Contient des prix » NE DOIT JAMAIS être montré au technicien. Une image DOIT être enregistrée sans la position ni les informations du téléphone, ses points inchangés (D-554).
- **FR-027**: Les pièces jointes DOIVENT être servies uniquement après contrôle des droits ; un technicien n'accède qu'aux pièces jointes visibles des interventions qui lui sont affectées.
- **FR-028**: Le bureau DOIT pouvoir retirer une pièce jointe ajoutée par erreur ; l'action est journalisée.
- **FR-029**: L'historique d'un immeuble et d'un logement DOIT lister toutes leurs interventions, y compris celles des anciens occupants (CA-9). Lot L5 (I-4, D-491) : la fiche en montre les 20 plus récentes avec leur nombre ; « Voir toutes » ouvre le suivi filtré exactement sur cet immeuble ou ce logement, où elles sont toutes.
- **FR-030**: Les interventions urgentes DOIVENT porter un badge et être triées avant les autres dans les listes (D-021) ; dans « À planifier », les entretiens dont l'échéance est passée viennent juste après elles (D-780).

**Planification (L2)**

- **FR-031**: Le bureau DOIT pouvoir fixer un rendez-vous avec heure de début et de fin, ou par demi-journée (matin, après-midi) ou journée, sur un ou plusieurs jours consécutifs, et affecter une ou plusieurs personnes intervenant sur le terrain (B-20, B-21).
- **FR-032**: Le système DOIT afficher le planning de la semaine par intervenant, la liste « À planifier » et un accueil avec résumé et planning (B-22).
- **FR-033**: Le système DOIT avertir, sans bloquer, lorsqu'un intervenant est affecté à des créneaux qui se chevauchent.
- **FR-034**: Toute affectation ou reprogrammation DOIT être visible immédiatement dans le planning et sur le téléphone des personnes concernées, et l'ancien rendez-vous reste dans le journal.

**Terrain (L3)**

- **FR-035**: Un intervenant DOIT voir sur son téléphone ses interventions « Aujourd'hui » et « À venir », et ses interventions passées, à l'exclusion de toute autre.
- **FR-036**: La fiche DOIT offrir l'itinéraire vers l'adresse (Google Maps sur tous les téléphones, iPhone compris : D-480, 22.12.2026, demande B5 du client), l'appel du contact en un geste, la description et les documents visibles (B-30, B-75).
- **FR-037**: Les boutons « Démarrer » et « Terminer » DOIVENT préremplir les heures de début et de fin, modifiables ; les heures sont saisies par intervenant et par jour, en début/fin ou en durée, et un intervenant peut appliquer ses heures à un collègue affecté à la même intervention (B-31, B-32 simplifié).
- **FR-038**: L'intervenant DOIT pouvoir saisir le matériel utilisé (quantité, unité, libellé, avec suggestions), ajouter des photos depuis l'appareil photo ou la galerie et rédiger un compte rendu commun à l'intervention (B-33, B-34).
- **FR-039**: L'intervenant DOIT pouvoir terminer l'intervention (« Terminée ») ou la mettre « À poursuivre » avec un motif obligatoire (B-08). Ensuite plus rien ne s'y modifie sur le terrain, sauf un oubli (recette R60-1, D-809) : tant qu'elle est « Terminée », un intervenant affecté DOIT pouvoir ajouter du matériel ou une photo, et retirer son propre ajout le jour même, sans que le rapport signé change ; close par le bureau, le refus ne dit rien de la facture.
- **FR-040**: Les écrans du technicien DOIVENT être utilisables d'une main sur un téléphone, avec le moins d'informations et d'actions possible (B-38).

**Contrôle et facturation (L4)**

- **FR-041**: Le système DOIT suivre les statuts : À planifier → Planifiée → En cours → À poursuivre ou Terminée → Facturée ou Non facturable, plus Annulée ; le technicien voit seulement Planifiée, En cours, À poursuivre et Terminée (D-018). Transitions : la planification (date et au moins un intervenant) donne « Planifiée », son retrait ramène à « À planifier » ; un intervenant affecté passe ses interventions de « Planifiée » à « En cours », et de « Planifiée » ou « En cours » à « Terminée » ou « À poursuivre », après quoi il ne peut plus les modifier ; le Bureau et la Direction peuvent faire toute transition, retours en arrière compris, avec journalisation ; « Annulée » peut être réactivée en « À planifier » ; « Facturée » revient à « Terminée » seulement si la référence de facture est effacée.
- **FR-042**: Les interventions terminées, ni facturées ni non facturables, DOIVENT apparaître automatiquement dans « À facturer », et les interventions « À poursuivre » dans « À reprogrammer » (CA-7), avec leur motif entier, à l'ordinateur comme au téléphone (recette R12-3, D-812).
- **FR-043**: La saisie d'une référence de facture bexio DOIT faire passer l'intervention à « Facturée » ; « Non facturable » et « Annulée » exigent un motif.
- **FR-044**: Le bureau DOIT pouvoir corriger toute information d'une intervention (demande, heures, matériel, compte rendu, pièces jointes, statut) ; chaque modification est journalisée avec qui, quand, l'élément, l'ancienne et la nouvelle valeur (CA-6).
- **FR-045**: Aucune intervention NE DOIT être supprimée ; les interventions terminées, facturées ou annulées sont masquées par les filtres mais restent consultables et recherchables (B-77).
- **FR-046**: La vue de suivi DOIT lister toutes les interventions avec numéro, date, demandeur, adresse, état et référence de facture, et permettre de filtrer par état (une intervention terminée pas encore facturée s'y lit « À facturer », au bureau seulement ; D-798), intervenant (prévu, ou qui a des heures ; D-796), demandeur, période, priorité et adresse, et de rechercher par numéro, adresse, demandeur, occupant ou référence du bon (B-79).
- **FR-047**: Deux modifications simultanées d'une même intervention NE DOIVENT pas s'écraser en silence.

**Exports (L5)**

- **FR-048**: Le bureau DOIT pouvoir exporter la liste filtrée en fichier tableur et en CSV lisible par un tableur en français, avec exactement les interventions et colonnes affichées (CA-8).
- **FR-049**: Le bureau DOIT pouvoir produire le rapport PDF d'une intervention : nom et logo de l'entreprise, numéro, demandeur, lieu, description, heures par intervenant et par jour, matériel, compte rendu et photos, sans prix (B-36).

**Transverse**

- **FR-050**: L'interface, les messages et la documentation utilisateur DOIVENT être en français simple, utilisables sur un grand écran au bureau et sur un téléphone, et l'application doit pouvoir être ajoutée à l'écran d'accueil du téléphone.
- **FR-051**: L'interface DOIT respecter un contraste suffisant (niveau AA) et des cibles tactiles d'au moins 44 pixels sur téléphone.
- **FR-052**: La Direction DOIT pouvoir régler le nom et le logo de l'entreprise affichés en tête de l'application et dans les rapports (D-006, D-014).
- **FR-053**: Les coordonnées d'une personne (occupant, contact) DOIVENT pouvoir être corrigées ou effacées par le bureau, avec journalisation, sans supprimer les interventions liées. Une fiche à laquelle rien ne se rattache DOIT pouvoir être supprimée par le bureau, après confirmation et avec journalisation ; ce qui s'y rattache la garde (D-784).
- **FR-054**: Sans recherche, le répertoire DOIT montrer les dix premiers de chaque sorte (clients et régies, immeubles, personnes, entreprises sous-traitantes) par ordre alphabétique, leur nombre et « Voir tout » (pages de cinquante) ; vide, il DOIT dire qu'il se remplit avec les demandes et, pour la Direction, par l'import des fichiers Excel *(lot « premiers pas » et relecture iOS, 22.12.2026)* (D-533).
- **FR-055**: Les fiches du répertoire DOIVENT nommer « Interventions (n) » la liste des demandes d'un immeuble, d'un lieu, d'un demandeur ou d'une personne (celles dont elle est le contact sur place, et celles du logement qu'elle habite, dites « Dans son logement » : D-785), écrire « Rendez-vous le … » pour une demande qui a un rendez-vous (sinon « Reçue le … »), montrer le type d'un demandeur en petite ligne sous son nom, et placer rue et n°, puis NPA et localité, sur une rangée chacun dans le formulaire d'un immeuble *(lot « premiers pas » et relecture iOS, 22.12.2026)* (D-539). Les listes et les recherches DOIVENT ranger les personnes et les particuliers par nom de famille, sans la civilité, les régies et administrations avant eux, et les immeubles par rue puis par numéro ; une recherche qui ne trouve rien DOIT proposer les noms et les rues à une ou deux lettres près (D-783).

### Key Entities *(include if feature involves data)*

- **Compte utilisateur** : une personne ; rôle (Direction, Bureau, Technicien), intervient sur le terrain (oui/non ; « intervenant » quand il est affecté à une intervention), actif ou désactivé, date de dernière connexion.
- **Demandeur** : qui demande l'intervention ; type (régie, propriétaire, particulier, administration publique), nom, coordonnées.
- **Immeuble** : adresse (unique une fois normalisée) ; régie qui le gère (facultative).
- **Logement** : dans un immeuble ; étage, désignation (uniques ensemble dans l'immeuble).
- **Partie commune** : dans un immeuble ; emplacement proposé ou libre.
- **Occupant** : personne qui occupe un logement pendant une période (date d'entrée, date de sortie facultative).
- **Contact sur place** : personne à joindre pour l'accès (occupant, concierge ou autre) ; nom, téléphone.
- **Intervention** : numéro unique ; demandeur, lieu (logement ou partie commune), contact, destinataire de la facture, référence du bon, description, priorité, statut, rendez-vous courant, intervenants affectés, compte rendu, motif « À poursuivre », référence de facture, motif « Non facturable » ou « Annulée ».
- **Rendez-vous** : date ou période de jours consécutifs ; heure de début et de fin, ou créneau (matin, après-midi, journée).
- **Saisie d'heures** : intervenant, jour, début et fin ou durée, auteur de la saisie.
- **Matériel utilisé** : quantité, unité, libellé.
- **Pièce jointe** : fichier (PDF ou image), nature (bon de travail, photo, autre document), visible par le technicien (oui/non), contient des prix (oui/non, D-643), ajoutée par, date.
- **Entrée de journal** : qui, quand, objet, élément modifié, ancienne valeur, nouvelle valeur.
- **Réglages** : nom affiché et logo de l'entreprise.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Une personne du bureau saisit une demande téléphonique complète, avec un lieu et un contact inconnus, en moins de 2 minutes (CA-1).
- **SC-002**: Un technicien qui découvre l'application saisit heures, matériel, une photo et un compte rendu, puis termine, sans aide, en moins de 3 minutes lors de son premier essai (CA-5).
- **SC-003**: 100 % des interventions terminées et non facturées figurent dans « À facturer », et aucune autre (CA-7), vérifié par des tests automatisés.
- **SC-004**: 0 accès accordé dans les tests négatifs de droits : intervention d'un autre technicien, page du bureau, donnée de facturation, export, pièce jointe non visible (CA-4).
- **SC-005**: Après chaque mise à jour comportant une migration, 100 % des comptages et des empreintes des données et des fichiers sont identiques à ceux d'avant (CA-10), en CI et sur le dev partagé.
- **SC-006**: Au plus 24 heures de saisies perdues dans le pire cas (sauvegarde quotidienne) ; un test de restauration réussi au moins chaque semaine ; une restauration complète documentée et réalisable en moins de 2 heures (CA-11).
- **SC-007**: 100 % des corrections du bureau apparaissent dans le journal avec qui, quand, avant et après (CA-6).
- **SC-008**: Les écrans du technicien s'affichent en moins de 2 secondes sur un réseau mobile 4G pour 95 % des ouvertures.
- **SC-009**: Les exports contiennent exactement les interventions de la liste filtrée (100 % de concordance) et le rapport PDF contient tous les éléments prévus (CA-8).
- **SC-010**: 0 connexion possible sans chiffrement ; blocage effectif après 5 échecs ; 0 compte partagé (CA-12).
- **SC-011**: Aucune intervention terminée n'est oubliée dans la facturation pendant le pilote : le rapprochement mensuel entre « À facturer », « Facturée » et les factures bexio ne montre aucun écart non expliqué.
- **SC-012**: Une mise à jour ou un retour arrière n'interrompt pas le travail (D-071, ADR-0004 : aucune requête en erreur vue de l'extérieur pendant le déploiement) ; seule une migration incompatible, déployée hors des heures de travail avec la page de maintenance, interrompt le service, moins de 2 minutes ; une sauvegarde en échec ou une indisponibilité de plus de 5 minutes est signalée par e-mail au responsable de maintenance (dès la mise en place de la surveillance, avant les premières données réelles).

### Correspondance avec le cadrage

| Critère du cadrage | Parcours | Exigences | Résultats mesurables |
|---|---|---|---|
| CA-1 saisie en moins de 2 min | US2 | FR-021, FR-024 | SC-001 |
| CA-2 pièces jointes 20 Mo, visibilité | US2, US4 | FR-026, FR-027 | SC-004 |
| CA-3 plusieurs techniciens | US3, US4 | FR-031, FR-035 | — (scénario US3-3) |
| CA-4 cloisonnement des techniciens | US4, US5, US6 | FR-003 à FR-005, FR-027 | SC-004 |
| CA-5 saisie terrain sans formation | US4 | FR-037 à FR-040 | SC-002, SC-008 |
| CA-6 corrections tracées | US5 | FR-044 | SC-007 |
| CA-7 « À facturer » exact | US5 | FR-041 à FR-043 | SC-003, SC-011 |
| CA-8 exports | US6 | FR-048, FR-049 | SC-009 |
| CA-9 historique des lieux | US2 | FR-023, FR-029 | — (scénario US2-9) |
| CA-10 données intactes après migration | US1 | FR-011, FR-015, FR-017, FR-019 | SC-005 |
| CA-11 sauvegarde hors serveur, restauration | US1 | FR-012 à FR-014, FR-054 | SC-006, SC-012 |
| CA-12 HTTPS, comptes, blocage | US1 | FR-001, FR-002, FR-007 à FR-010 | SC-010 |

## Assumptions

Choix par défaut retenus sans question (consigne de JP du 11.12.2026 : avancer avec les choix recommandés) ; chacun peut être revu à l'itération suivante.

- Une seule entreprise par instance ; pas de multi-entreprise en V1 (vision à long terme seulement).
- Pas d'envoi d'e-mails ni de notifications en V1 : la Direction crée les comptes et réinitialise les mots de passe ; les urgences sont signalées par un badge et le tri.
- Double authentification hors V1, obligatoire avant la production (backlog technique).
- Session : 7 jours sans utilisation, 30 jours au plus, pour ne pas imposer une reconnexion quotidienne aux techniciens ; compensé par la désactivation et la fermeture des sessions par la Direction (téléphone perdu).
- Mot de passe : 12 caractères minimum, sans règle de composition, refus des mots de passe courants.
- Blocage : 5 échecs, 15 minutes, par compte et par origine, pour qu'un tiers ne puisse pas bloquer un compte à distance.
- Un compte Direction peut aussi intervenir sur le terrain (case « intervient sur le terrain ») ; les techniciens l'ont par défaut. Aucune restriction par type d'appareil (non vérifiable de façon fiable).
- Heures : chaque intervenant affecté peut saisir ses heures et appliquer les mêmes à un collègue affecté ; l'auteur de chaque saisie est conservé. Règles 8 h/jour, durée prévue et validation hebdomadaire hors V1 (D-016).
- « À poursuivre » : motif libre avec trois motifs proposés ; le circuit détaillé « pièce manquante » est hors V1.
- Photos réduites à une taille adaptée à l'écran et au rapport ; l'original n'est pas conservé.
- Les techniciens ont un téléphone récent avec données mobiles ; pas de mode hors ligne en V1 (réseau parfois faible : messages clairs et saisie conservée à l'écran).
- Volume : quelques dizaines d'interventions par semaine, une dizaine d'utilisateurs, photos de 2 à 5 Mo.
- Les données sont conservées sans limite de durée en V1 ; la correction ou l'effacement des coordonnées d'une personne se fait à la main par le bureau (nLPD), un outil dédié viendra plus tard.
- Fusion des doublons du répertoire hors V1. Reprise des éléments connus du répertoire et changement d'occupant : règles proposées D-023 à D-025 (`decisions.md`).
- Tri des urgences (FR-030) : les listes de travail (« Demandes », « À planifier », planning) mettent les urgentes d'abord ; l'historique d'un lieu reste chronologique, la plus récente d'abord, avec le badge « Urgent ».
- Planification (D-032, L2) : un rendez-vous couvre un ou plusieurs jours consécutifs, 31 au plus ; son créneau (matin, après-midi, journée) ou ses heures valent pour chaque jour. Pour signaler un chevauchement, le matin couvre la journée jusqu'à 12 h, l'après-midi à partir de 12 h et la journée tout le jour ; des heures qui se touchent ne se chevauchent pas. Une planification partielle (date sans intervenant, ou l'inverse) reste « À planifier ». En L2, seul le rendez-vous d'une intervention « À planifier » ou « Planifiée » se modifie ; reprogrammer une intervention « À poursuivre » arrive en L4.
- Accueil du bureau (D-034, L2) : « À planifier » compte le statut « À planifier », « Urgentes » les urgentes ni terminées ni annulées, « Aujourd'hui » les interventions planifiées ou en cours dont le rendez-vous couvre le jour (à Zurich), « À reprogrammer » le statut « À poursuivre » et « À facturer » le statut « Terminée » ; le planning va du lundi au dimanche, une ligne par intervenant.
- Intervenant en L2 (D-031) : il voit en lecture seule « Mon planning » et la fiche de ses interventions planifiées (rendez-vous, lieu, contact, description, collègues, pièces visibles) ; les saisies du terrain arrivent en L3. Retirer un intervenant supprime l'affectation ; le journal la garde (D-033).
- Terrain en L3 (D-035 à D-040) : « Mon planning » montre « Aujourd'hui », « À venir » et « Pas encore terminées », la semaine donne les interventions passées ; une page courte par saisie ; « Démarrer » note l'heure (journalisée depuis L6, D-069), « Terminer » la reprend dans la saisie des heures. Heures par intervenant et par jour, pour soi ou un collègue affecté ; refusées si elles chevauchent d'autres heures du même intervenant ce jour-là ou dépassent 24 h dans la journée. Chacun retire ses propres saisies (photos, matériel, heures qu'il a saisies ou qui le concernent) avant la fin, sans suppression : une marque de retrait et le journal. Motif « À poursuivre » : pièce manquante, accès impossible ou autre (avec un texte). Suggestions de matériel : libellés employés par des comptes Technicien sur au moins deux interventions, plus les siens (depuis L6 : jamais un libellé saisi par le bureau ou la Direction chez un autre, D-068). Photos : l'iPhone les envoie en JPEG, un HEIC reçu est refusé avec un message ; réduites à 2048 px en JPEG sans métadonnées ; depuis L6, une photo trop grande (JPEG de plus de 50 Mpx, ou de plus de 24 Mpx s'il est progressif ou non entrelacé ; WebP de plus de 10 Mpx ; PNG de plus de 20 Mpx, ou de 10 Mpx avec transparence) ou en CMJN est refusée avant tout décodage, avec un message qui dit quoi faire ; une seule photo est décodée à la fois sur le serveur, et un envoi qui attend son tour plus de 30 s est refusé avec un message, sans rien enregistrer (D-065). Compte rendu commun : une modification simultanée est montrée, rien n'est écrasé. Réseau faible : message, saisie gardée à l'écran, jamais de doublon ni de fichier partiel ; un formulaire renvoyé dit que le premier envoi était arrivé, et où vérifier si la saisie avait changé (D-566).
- Téléphone (D-041, D-042) : ajout à l'écran d'accueil par un manifeste, sans mode hors ligne ; « 4G » de SC-008 mesurée avec le profil « 4G lente » (1,6 Mbit/s, 150 ms d'aller-retour, cache vide). Le bureau peut modifier le rendez-vous d'une intervention « En cours » en gardant une date et un intervenant (D-043).
- Contrôle et facturation (D-044 à D-051, L4) : le bureau passe une intervention « Terminée » à « Facturée » avec la référence bexio (1 à 40 caractères ; doublons permis et signalés, une facture pouvant regrouper plusieurs interventions) ou à « Non facturable » avec un motif ; il corrige ou efface la référence (retour à « Terminée »), revient sur « Non facturable », termine à la place de l'intervenant, rouvre une intervention terminée (« En cours »), reprogramme une « À poursuivre » par « Planifier » avec un jour et un intervenant, annule avec un motif avant « Terminée » et réactive (« À planifier ») ; tout est journalisé et vérifie la version de l'écran (une modification simultanée est montrée, rien n'est écrasé). Le technicien ne voit plus une intervention annulée. Heures et matériel corrigés par le bureau : la ligne d'origine est marquée retirée et remplacée, une entrée de journal avant et après, mêmes contrôles qu'au terrain. Vue de suivi : « À suivre » par défaut (ancien « À traiter », D-808) ; date de l'intervention = premier jour du rendez-vous, sinon jour de réception ; la plus récente d'abord ; recherche aussi par référence de facture ; même filtre pour l'export de L5.
- Exports (D-052 à D-057, L5) : le tableur et le CSV reprennent toute la liste filtrée de la vue de suivi (toutes les pages, même ordre, mêmes colonnes et valeurs) ; le CSV est en UTF-8 avec BOM et point-virgule pour Excel en français ; une cellule qui commence par `=`, `+`, `-`, `@`, une tabulation ou un retour chariot reçoit une apostrophe devant, pour qu'un tableur ne l'exécute jamais. Le rapport PDF d'une intervention, à tout statut, reprend ce que voit le terrain : heures et matériel actifs, compte rendu et seulement les photos visibles par le technicien et non retirées (le bureau choisit les photos du rapport en masquant les autres) ; jamais de prix, de référence de facture, de statut de facturation, de journal ni de coordonnées. Chaque export est journalisé ; les fichiers portent un nom sans donnée personnelle et ne sont jamais mis en cache. Pour Excel, la vue de suivi conseille le tableur, qui garde chaque valeur telle quelle. Le logo de l'entreprise a au plus 16 millions de points (D-057).
- Le dev partagé reçoit des données réelles et durables ; aucune donnée réelle n'y est saisie avant la copie des sauvegardes hors du serveur (D-009).
- Hébergement en France (D-008), adresse provisoire fournie par l'hébergeur en attendant un sous-domaine du client (D-010).
- Hors V1 (backlog) : signature du client (D-022, en tête), circuit d'urgence (D-015), import des e-mails, chronométrage avancé, intégration bexio, chantiers, congés, récurrences, sous-traitants, stocks, géolocalisation, messagerie.
