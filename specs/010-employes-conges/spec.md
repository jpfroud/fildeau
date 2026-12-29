# Feature Specification: Employés, congés et jours fériés

**Feature Branch**: `f4-employes-conges` (lot F4 du programme complet ; dossier `specs/010-employes-conges/`)

**Created**: 2026-12-18

**Status**: Spécifiée et planifiée ; construite sur la branche du lot (état réel : « Suites », en fin de document).

**Complément du 22.12.2026** (lot L6, branche `l6-employes`) : e-mail professionnel, date de retour d'un congé, documents d'un employé (US7 et US8, FR-025 à FR-032, D-420 à D-423) ; puis les écrans des employés, des congés, des absences, des comptes et de Paramètres (US9, FR-033 à FR-039, D-424 et D-426 à D-429) ; enfin le départ d'un employé, le téléphone perdu, les vacances d'un temps partiel et les groupes de discussion d'un compte qui change de rôle (US10, FR-040 à FR-042, D-540 à D-542, D-549). Les heures : spécification 015.

**Input**: Lot F4 du programme (`docs/plans/backlog.md`, section « F4 — Employés, congés et jours fériés ») : fiche de chaque employé, couleur de planning choisie par la Direction, droits annuels, demandes de congé et leur décision, jours fériés du canton choisi et fermetures, solde annuel avec demi-journées et fériés, effacement des absences anciennes selon la durée réglée par la Direction (rien n'est effacé tant qu'elle ne l'a pas fixée, D-075). Besoins B-43 (congés et absences) et B-52 (fiche employé). Écrans : « Employés » (maquette s1-16, la référence), « Fiche détaillée d'un employé » (s1-14, en plus simple), « Profil » (mes congés).

Contexte : depuis 002, le bureau saisit les absences des intervenants dans le planning ; depuis C1, la page « Employés » (liste des comptes, style s1-16) existe pour la Direction à l'adresse des comptes ; « Employés » et « Congés » étaient des pages « Bientôt » pour le Bureau (D-144). Décisions de ce lot : D-180 à D-189 (`docs/project/decisions.md`), qui complètent D-073, D-075, D-098, D-099 et D-100. Vocabulaire : « employé » = toute personne qui a un compte (Direction, Bureau, Technicien) ; « intervenant » = un employé qui apparaît au planning (technicien ou compte coché « intervenant ») ; « congé » au sens large = une demande de type « Vacances » ou « Congé ».

## Clarifications

### Session 2026-12-18

Consigne de JP du 18.12.2026 : l'agent applique l'option recommandée sans attendre de réponse. Chaque choix ci-dessous est consigné comme décision « à valider au premier usage ».

- Q: Où vivent les fiches et que devient « Comptes » ? → A: Une nouvelle application `staff`, au-dessus du planning : une fiche par compte, créée par la migration pour chaque compte existant (sans rien modifier ni supprimer), puis à chaque création de compte. « Employés » (`/employes/`) remplace « Comptes » : la Direction y fait tout, le Bureau consulte ; `/comptes/` renvoie vers `/employes/` ; les actions sur le compte (rôle, mot de passe, sessions, double authentification, désactivation) restent sur la page « Compte et accès » de chaque employé (D-180).
- Q: Que contient la fiche ? → A: Fonction (60 caractères), téléphone professionnel, date d'entrée, taux d'activité (5 à 100 %, par pas de 5), photo facultative. La photo n'est ajoutée qu'avec l'accord de la personne (case à cocher obligatoire, au journal) ; elle est réduite et enregistrée sans ses métadonnées (lieu, appareil), montrée seulement aux comptes du bureau et à la personne elle-même, et effacée la nuit qui suit la désactivation du compte. L'état du jour est calculé : Désactivé, En congé, Absent, En intervention, Férié, Fermé, En poste (D-181).
- Q: Qui choisit la couleur de planning ? → A: La Direction, sur la fiche d'un intervenant, parmi les 12 couleurs du planning ; une couleur déjà prise reste possible, avec un avertissement ; au journal. Sans choix, l'attribution automatique de 002 continue (D-182, remplace « jamais changée » de D-073).
- Q: Qui demande un congé, et comment ? → A: Chaque employé, pour lui seul, depuis « Mes congés » (dans « Profil ») : type (« Vacances » ou « Congé », montré « Congé spécial », D-202), premier et dernier jour, moment (Journée, Matin, Après-midi : il vaut chaque jour, comme une absence du planning), remarque facultative (200 caractères, jamais de motif de santé). Premier jour pas dans le passé ; pas de chevauchement avec ses autres demandes en attente ou acceptées ; il peut annuler une demande encore en attente (D-183).
- Q: Que fait la Direction ? → A: Elle accepte, ou refuse avec un motif facultatif, depuis « Congés / Vacances » ; elle peut retirer un congé accepté (l'absence quitte le planning) ; elle peut saisir directement des vacances ou un congé pour un employé depuis sa fiche (acceptés d'emblée, y compris pour elle-même). Acceptée, la demande d'un intervenant devient une absence « Congé » du planning (002), avec les alertes des rendez-vous déjà prévus ; si une absence du planning couvre déjà ces jours, l'acceptation est refusée avec un message et la demande reste en attente. Le Bureau voit les demandes, sans décider (D-183).
- Q: Comment le solde est-il calculé ? → A: Par année civile. Droit annuel (en jours, demi-journées admises) et report éventuel (positif ou négatif), saisis par la Direction. Jours pris = jours du lundi au vendredi des « Vacances » acceptées de l'année, hors jours fériés observés et fermetures (matin ou après-midi = 0,5 par jour) ; une demande à cheval sur deux années compte dans chacune pour ses jours. Restant = droit + report − pris ; les demandes en attente sont montrées à part ; un « Congé » ne compte pas dans le solde. Aucun calcul de droit légal ni de salaire ; le taux d'activité n'est qu'une information (D-184).
- Q: Quels jours fériés ? → A: Ceux du canton choisi par la Direction dans Paramètres, « Jours fériés et fermetures » : les jours fériés officiels des 26 cantons (dates fixes et dates liées à Pâques, calculées). Elle décoche ceux que l'entreprise travaille et ajoute ses fermetures (premier et dernier jour, libellé). Au planning, un jour férié ou une fermeture est « Fermé » avec son nom, jamais « Disponible » ; on peut y planifier (une urgence reste possible), avec une alerte. Tant que le canton n'est pas choisi, aucun jour férié n'est connu : le planning ne dit « Disponible » pour personne et explique pourquoi, comme pour les horaires (D-077) (D-185).
- Q: Quand efface-t-on les absences anciennes ? → A: La Direction choisit la durée de conservation (2, 3, 5 ou 10 ans après le dernier jour) ; tant qu'elle n'a pas choisi, rien n'est effacé (D-075). Chaque nuit, la purge existante efface les absences du planning, les demandes de congé et les droits annuels dont la durée est écoulée, et note les nombres au journal (D-186).
- Q: Quels écrans ? → A: La liste « Employés » quasi identique à s1-16 (recherche, ajout, une ligne par employé avec photo ou initiales, fonction et état, tuiles Planning, Heures, Congés / Vacances, Absences ; « Heures » mène à la page « Bientôt » jusqu'à F6). La fiche d'un employé d'après s1-14, en plus simple (le client l'a jugée trop chargée) : un en-tête (photo, nom, fonction, téléphone, état, taux d'activité, entrée en fonction) puis des tuiles, une page par tuile. « Congés / Vacances » : les demandes à décider, les congés à venir et les soldes de l'année (D-187).
- Q: Et les notifications ? → A: Elles arrivent avec F2. Un seul point d'appel documenté, `apps.staff.notify.notify_leave_decision`, appelé après l'enregistrement de chaque demande, décision, annulation ou retrait ; il ne fait rien d'ici là. Aucun système de notification dans ce lot (D-188).
- Q: « Mes congés » sur le téléphone ? → A: Les pages et leurs tests sont prêts dans ce lot (`/profil/conges/`) ; le lien dans « Profil » et la finition au téléphone viennent après la fusion de la partie C2 du look, sur signal de la session parente (D-189).

### Session 2026-12-22 (lot L6)

Contrôle des demandes du client (rang 16 du plan) : la maquette s1-14 montre un e-mail sous le téléphone, « Congé (jusqu'au …) » dans la liste et un onglet « Documents » ; l'application n'avait aucun des trois. Même consigne : option recommandée appliquée, décision « à valider au premier usage ».

- Q: Quel e-mail, vu par qui ? → A: Un e-mail professionnel facultatif sur la fiche, saisi par la Direction, montré à la Direction et au Bureau avec un lien pour écrire. L'application n'y envoie rien ; l'adresse n'est jamais écrite au journal (D-420).
- Q: Comment dire la fin d'un congé ? → A: « En congé jusqu'au 24.12 », dernier jour compris, partout où l'état du jour paraît. Le dernier jour : « En congé aujourd'hui » ; une demi-journée : « En congé ce matin » ou « En congé cet après-midi » ; deux congés qui se suivent n'en font qu'un. « Absent » reçoit la même date, pour la même question (D-421).
- Q: Quels documents, et pour qui ? → A: Quatre sortes : contrat, permis, attestation, certificat de formation. La Direction ajoute, ouvre et retire ; la personne ouvre les siens depuis « Profil », sans rien changer. Personne d'autre ne sait même qu'ils existent, le Bureau non plus (D-422).
- Q: Et les certificats médicaux ? → A: Jamais dans l'application : « Pas de certificat médical ni de document de santé. » est écrit au-dessus du bouton d'ajout, et aucune sorte ne leur correspond (D-422).
- Q: Comment ajouter un employé ? → A: D'une page : la personne et ce que l'on sait de sa fiche, puis sa connexion ; l'identifiant est proposé d'après le prénom et le nom (« prenom.nom », un nombre s'il est pris) et reste modifiable ; la photo vient ensuite, avec l'accord (D-427).
- Q: Que faut-il voir avant d'accepter un congé ? → A: Ce qu'il restera après, année par année : « Restant 2027 : 25 jours, 15 après ce congé », en ambre s'il manque des jours. La Direction reste libre d'accepter (D-426).
- Q: Quand un document est-il effacé ? → A: Tout de suite quand la Direction le retire. Après un départ, avec la durée de conservation que la Direction a choisie (2, 3, 5 ou 10 ans, D-186), comptée depuis la désactivation du compte ; tant qu'aucune durée n'est choisie, rien ne s'efface seul (D-423).
- Q: Que montrer avant de désactiver un compte ? → A: Ce qui est encore à son nom, avec le nombre et un lien : interventions à venir ou en cours, étapes de chantier, chantiers ouverts dont elle est responsable ou dans l'équipe par défaut, véhicules, demandes de congé en attente, semaines d'heures pas encore validées. La Direction reste libre de désactiver ; la même liste reste sur la page du compte tant qu'elle n'est pas vide (D-540).
- Q: Et si la personne a perdu son téléphone ? → A: Fermer ses sessions, lui donner un mot de passe provisoire ou réinitialiser sa double authentification retire aussi ses appareils des notifications, comme la désactivation ; le message le dit. Elle les active de nouveau dans « Profil » (D-541).
- Q: Combien coûte une semaine de vacances à qui travaille quatre jours ? → A: Quatre jours. Si la personne a des jours de travail réglés (015, FR-030), un congé ne prend que ses demi-journées travaillées, au jour où il tombe ; sans réglage, rien ne change. Le droit annuel se compte donc en jours de travail de la personne, et l'écran où il se saisit le dit (D-542).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - La Direction tient la liste des employés et leurs fiches (Priority: P1)

La Direction ouvre « Employés » : elle cherche un employé, voit sa fonction et son état du jour, en ajoute un. Elle ouvre une fiche : en-tête avec photo, fonction, téléphone, état, taux d'activité et date d'entrée, puis les tuiles Planning, Heures, Congés / Vacances, Absences. Elle modifie la fiche (et la couleur de planning d'un intervenant), ajoute ou retire une photo avec l'accord de la personne. Le Bureau voit la même liste et les mêmes fiches, sans rien modifier.

**Why this priority**: c'est la porte d'entrée du lot (B-52) et la page de référence du client (« Voilà exactement »).

**Independent Test**: sur une instance locale fictive, la Direction ouvre `/employes/`, cherche, ouvre une fiche, la modifie ; le Bureau voit les pages sans les boutons de modification et reçoit 403 sur les envois ; un technicien reçoit 403.

**Acceptance Scenarios**:

1. **Given** des comptes existants avant la mise en ligne, **When** la migration passe, **Then** chaque compte a exactement une fiche vide (taux 100 %), et aucun compte n'est modifié.
2. **Given** la Direction sur `/employes/`, **When** elle cherche « mart », **Then** seuls les employés dont le prénom, le nom, l'identifiant ou la fonction contient « mart » restent ; chaque ligne montre photo ou initiales, nom, fonction (ou rôle) et état du jour.
3. **Given** la fiche d'un intervenant, **When** la Direction choisit « Vert » comme couleur de planning, **Then** le planning le montre en vert, l'avertissement dit si un autre intervenant l'a déjà, et le changement est au journal.
4. **Given** la page de modification, **When** la Direction envoie une photo sans cocher l'accord, **Then** rien n'est enregistré et le champ dit pourquoi ; **When** elle coche l'accord, **Then** la photo réduite remplace l'initiale, l'ancienne est effacée, et l'ajout est au journal.
5. **Given** le Bureau, **When** il ouvre une fiche, **Then** il voit l'en-tête et les tuiles, sans « Modifier la fiche » ni « Compte et accès » ; un envoi vers une adresse de modification répond 403.
6. **Given** un employé désactivé avec une photo, **When** la purge de la nuit passe, **Then** sa photo est effacée.

---

### User Story 2 - Demander un congé, le décider, le voir au planning (Priority: P1)

Un employé demande des vacances depuis « Mes congés ». La Direction voit la demande dans « Congés / Vacances » et l'accepte : pour un intervenant, une absence « Congé » apparaît au planning ; l'employé voit sa demande acceptée. Elle peut aussi refuser (motif facultatif), retirer un congé accepté, ou saisir directement un congé depuis la fiche d'un employé.

**Why this priority**: c'est le besoin B-43 du client (« les ouvriers peuvent faire des demandes ») et le critère d'acceptation du lot.

**Independent Test**: un technicien fictif demande 3 jours ; la Direction accepte ; l'absence est au planning ces jours-là ; le technicien ne voit que ses demandes (403 sur les pages du bureau, 404 sur la demande d'un autre).

**Acceptance Scenarios**:

1. **Given** un technicien dans « Mes congés », **When** il demande des vacances du lundi au mercredi suivants, **Then** la demande est « En attente », compte 3 jours, et la Direction est appelée par `notify_leave_decision`.
2. **Given** une demande en attente d'un intervenant, **When** la Direction l'accepte, **Then** une absence « Congé » du même moment couvre ces jours au planning, les rendez-vous déjà prévus ces jours-là sont signalés, et la demande est « Acceptée ».
3. **Given** une demande en attente, **When** la Direction la refuse avec « Période chargée », **Then** la demande est « Refusée » avec ce motif, visible par l'employé.
4. **Given** une absence du planning qui couvre déjà un des jours, **When** la Direction accepte, **Then** l'acceptation est refusée avec un message clair et la demande reste en attente.
5. **Given** un congé accepté, **When** la Direction le retire, **Then** l'absence quitte le planning et la demande est « Retirée ».
6. **Given** un technicien, **When** il ouvre `/conges/`, `/employes/` ou la fiche d'un autre, **Then** il reçoit 403 ; **When** il tente d'annuler la demande d'un autre, **Then** il reçoit 404.
7. **Given** deux personnes de la Direction qui décident la même demande en même temps, **When** les deux envois arrivent, **Then** une seule décision est enregistrée et l'autre reçoit « déjà décidée ».

---

### User Story 3 - Jours fériés et fermetures (Priority: P1)

Dans Paramètres, « Jours fériés et fermetures », la Direction choisit le canton (Genève) : la liste de l'année s'affiche avec les dates. Elle décoche un jour que l'entreprise travaille et ajoute une fermeture entre Noël et Nouvel An. Au planning, ces jours sont « Fermé » avec leur nom, jamais « Disponible ».

**Why this priority**: sans jours fériés, le planning dit « Disponible » un jour férié, ce qui est faux (critère du lot).

**Independent Test**: choisir Genève ; le jour, le mois et la semaine de l'Ascension 2027 montrent « Fermé · Ascension » ; une fermeture du 24 au 31 décembre est « Fermé » ; planifier le 6 mai 2027 affiche une alerte sans bloquer.

**Acceptance Scenarios**:

1. **Given** aucun canton choisi, **When** le bureau ouvre le planning d'un jour, **Then** il ne lit « Disponible » pour personne, et un avis dit que la Direction doit choisir le canton.
2. **Given** le canton de Genève, **When** la page montre 2026, **Then** elle liste les 9 jours fériés genevois avec leurs dates (dont Jeûne genevois le jeudi 10 septembre 2026 et Restauration de la République le 31 décembre).
3. **Given** le lundi de Pentecôte décoché, **When** on ouvre ce jour au planning, **Then** il n'est pas fermé (jour ouvré ordinaire) et il compte dans les congés pris.
4. **Given** une fermeture, **When** on planifie un rendez-vous ce jour-là, **Then** le rendez-vous est enregistré et une alerte rappelle la fermeture.

---

### User Story 4 - Solde annuel des vacances (Priority: P2)

La Direction saisit le droit annuel et le report de chaque employé. La fiche (tuile Congés / Vacances), la page « Congés / Vacances » et « Mes congés » montrent le droit, les jours pris, les jours en attente et le restant.

**Why this priority**: c'est l'information demandée par la maquette secondaire ; elle suppose les demandes (US2) et les jours fériés (US3).

**Independent Test**: droit 25, report 2,5 ; vacances acceptées du lundi au vendredi de la semaine de l'Ascension (5 jours ouvrés dont 1 férié) et un matin seul : pris 4,5, restant 23.

**Acceptance Scenarios**:

1. **Given** aucun droit saisi pour l'année, **When** l'employé ouvre « Mes congés », **Then** il lit « Droit annuel pas encore saisi » et les jours pris.
2. **Given** des vacances du 28 décembre au 8 janvier, **When** on lit les soldes, **Then** les jours de décembre comptent dans la première année et ceux de janvier dans la suivante, hors fériés et fermetures.
3. **Given** un « Congé » accepté, **When** on lit le solde, **Then** il ne change pas.

---

### User Story 5 - Effacer les absences anciennes (Priority: P2)

La Direction choisit la durée de conservation des absences et des congés. Chaque nuit, ce qui est terminé depuis plus longtemps est effacé ; tant qu'elle n'a pas choisi, rien ne l'est.

**Why this priority**: obligation de protection des données (nLPD, D-075), sans urgence tant que la durée n'est pas choisie.

**Independent Test**: durée 2 ans ; une absence terminée il y a 3 ans et sa demande de congé sont effacées par `purge_expired` ; une absence d'il y a un an reste ; sans durée choisie, rien n'est effacé.

**Acceptance Scenarios**:

1. **Given** aucune durée choisie, **When** la purge passe, **Then** aucune absence, demande ni droit n'est effacé.
2. **Given** 3 ans choisis, **When** la purge passe, **Then** les absences, demandes et droits annuels terminés depuis plus de 3 ans (dernier jour, ou fin de l'année du droit) sont effacés, avec les nombres au journal.

---

### User Story 6 - « Mes congés » au téléphone (Priority: P3)

Au téléphone, un employé ouvre « Mes congés » depuis « Profil », voit son solde et ses demandes, en fait une nouvelle ou annule une demande en attente.

**Why this priority**: les pages servent dès ce lot (adresse directe et lien depuis la fiche) ; l'entrée dans « Profil » attend la partie C2 du look (D-189).

**Independent Test**: au format téléphone (390 × 844), les pages `/profil/conges/` et `/profil/conges/nouvelle/` s'affichent sans défilement horizontal et passent axe.

**Acceptance Scenarios**:

1. **Given** un technicien au téléphone, **When** il envoie une demande valide, **Then** il revient à « Mes congés » avec la demande en attente en tête.

---

### User Story 7 - Écrire à un employé et savoir quand il revient (Priority: P1)

Le Bureau ouvre « Employés » : sous chaque nom, l'état du jour dit aussi jusqu'à quand la personne est en congé. Sur la fiche, il touche l'e-mail professionnel pour écrire.

**Why this priority**: demandé par la maquette s1-14 ; « En congé » sans date oblige à ouvrir le planning pour répondre « il revient quand ? ».

**Independent Test**: un congé accepté du lundi au vendredi ; le lundi, la liste, la fiche, le tableau de bord et l'envoi d'une urgence disent « En congé jusqu'au » et la date du vendredi ; le vendredi, « En congé aujourd'hui ». La fiche avec un e-mail porte un lien `mailto:`.

**Acceptance Scenarios**:

1. **Given** un congé accepté jusqu'au 24 décembre, **When** le Bureau ouvre « Employés » le 22, **Then** il lit « En congé jusqu'au 24.12 » ; le 24, « En congé aujourd'hui » ; le 25, plus rien sur ce congé.
2. **Given** un congé du matin seulement, **When** le Bureau lit l'état du jour, **Then** il lit « En congé ce matin ».
3. **Given** des vacances jusqu'au vendredi, puis un congé spécial dès le lundi suivant jusqu'au mercredi, **When** on lit l'état pendant la première semaine, **Then** la date est celle du mercredi.
4. **Given** la Direction sur « Modifier la fiche », **When** elle saisit une adresse mal écrite, **Then** rien n'est enregistré et le champ dit pourquoi ; **When** l'adresse est juste, **Then** la fiche la montre sous le téléphone avec un lien pour écrire, et le journal note le changement sans l'adresse.
5. **Given** un technicien, **When** il ouvre une fiche, **Then** il reçoit 403 : il ne lit l'e-mail de personne.

---

### User Story 8 - Les documents d'un employé (Priority: P1)

La Direction range le contrat, le permis, une attestation ou un certificat de formation sur la fiche d'un employé. L'employé retrouve les siens dans « Profil », « Mes documents », et les ouvre. Personne d'autre ne les voit.

**Why this priority**: onglet « Documents » de la maquette s1-14, promis « plus tard » par le lot F4 ; ce sont les fichiers les plus personnels de l'application, donc les droits passent avant l'écran.

**Independent Test**: la Direction ajoute un contrat à un technicien ; il l'ouvre depuis « Profil » ; le Bureau, un autre technicien, un intervenant du bureau, un sous-traitant et une personne non connectée ne trouvent ni la page, ni le nombre, ni le nom, ni le fichier, par aucune adresse ni par la recherche.

**Acceptance Scenarios**:

1. **Given** la Direction sur la page « Documents » d'un employé, **When** elle choisit « Contrat » et un PDF, **Then** le document est dans la liste avec sa sorte, son nom, sa date et son auteur, et le journal note l'ajout sans le nom du fichier.
2. **Given** un fichier qui n'est ni un PDF ni une image, trop lourd, ou dont le nom ne correspond pas au contenu, **When** la Direction l'envoie, **Then** rien n'est enregistré et le champ dit pourquoi.
3. **Given** un employé connecté, **When** il ouvre « Profil », « Mes documents », **Then** il voit ses documents seulement, les ouvre, et ne trouve aucun bouton pour ajouter ou retirer ; chaque ouverture est au journal.
4. **Given** le Bureau, **When** il ouvre la fiche d'un employé qui a des documents, **Then** il ne voit ni tuile, ni nombre ; l'adresse de la page et celle du fichier répondent 403.
5. **Given** un technicien, **When** il ouvre l'adresse du document d'un autre par la sienne (`/profil/documents/<n>/`), **Then** il reçoit 404, comme pour un numéro qui n'existe pas.
6. **Given** un document retiré par la Direction après confirmation, **When** on ouvre son ancienne adresse, **Then** elle répond 404, et le fichier n'existe plus sur le serveur.
7. **Given** une recherche générale du nom du fichier par la Direction, **When** les résultats paraissent, **Then** aucun ne vient de ces documents ; « Documents » et « Documents récents » ne les montrent pas non plus.
8. **Given** une durée de conservation de 2 ans et un compte désactivé depuis plus de 2 ans, **When** la purge de la nuit passe, **Then** ses documents sont effacés, avec leur nombre au journal ; sans durée choisie, ils restent.

---

### User Story 11 - Les fiches de salaire (Priority: P1)

Demande du client du 29.12.2026 : la secrétaire (Bureau) dépose le PDF de chaque employé, et chaque employé consulte uniquement ses propres fiches.

**Independent Test**: le Bureau dépose une fiche à un technicien ; il l'ouvre depuis « Profil », « Mes fiches de salaire » ; un autre technicien, un sous-traitant et une personne non connectée n'y arrivent par aucune adresse, et le Bureau n'apprend toujours rien des autres documents.

**Acceptance Scenarios**:

1. **Given** le Bureau ou la Direction sur « Fiches de salaire » d'un employé, **When** il choisit le mois et un PDF, **Then** la fiche est dans la liste, le mois le plus récent d'abord ; si le mois en avait déjà une, la page le dit sans bloquer (13e salaire).
2. **Given** une image, un fichier trop lourd ou un mois futur, **When** le Bureau l'envoie, **Then** rien n'est enregistré et le champ dit pourquoi.
3. **Given** un employé, **When** il ouvre « Mes fiches de salaire », **Then** il voit et ouvre les siennes seulement, sans rien pouvoir changer ; l'adresse de celle d'un autre répond 404.
4. **Given** le Bureau, **When** il ouvre le numéro d'un contrat par l'adresse des fiches de salaire, **Then** il reçoit 404 ; la page « Documents » lui répond toujours 403.
5. **Given** une fiche déposée par erreur, **When** le Bureau la retire et confirme, **Then** la ligne et le fichier sont effacés, et le journal le note.

---

### User Story 12 - Archiver un employé qui part (Priority: P1)

Demande du client du 29.12.2026 : « Dans la fiche d'un employé, ajouter une action d'archivage lorsqu'il quitte l'entreprise, avec sa date de sortie. L'employé doit apparaître comme inactif, tout en conservant son historique et sans conserver son accès à l'application après son départ. »

**Independent Test**: la Direction note un départ au lendemain ; la personne travaille jusqu'à la fin de ce jour, puis sa session et sa connexion sont refusées dès 0 h, sans tâche de nuit ; sa fiche est sous « Anciens employés », ses interventions et ses heures gardent son nom, et le Bureau y ajoute sa dernière fiche de salaire.

**Acceptance Scenarios**:

1. **Given** la fiche d'un employé, **When** la Direction ouvre « Archiver l'employé », **Then** elle lit ce qui est encore à son nom et ce qui se passe ; rien ne change avant l'envoi de la page.
2. **Given** une date passée, **When** elle l'envoie, **Then** le compte est fermé tout de suite, ses sessions et ses appareils avec.
3. **Given** aujourd'hui ou une date à venir, **When** elle l'envoie, **Then** l'accès reste jusqu'à la fin de ce jour, heure suisse, puis se ferme à la requête suivante ; « Couper l'accès tout de suite » le ferme aussitôt.
4. **Given** un employé parti, **When** le Bureau ouvre « Employés », **Then** il le trouve sous « Anciens employés », « Inactif, parti le … », lit sa fiche et y range une fiche de salaire ; « Documents » lui répond toujours 403.
5. **Given** un employé archivé, **When** la Direction change la date ou le réintègre, **Then** l'accès, les heures et la conservation suivent, et le journal le note.
6. **Given** la dernière personne de la Direction sans départ noté, ou son propre compte, **When** on veut l'archiver, **Then** c'est refusé avec la raison.

---

### User Story 9 - Travailler d'une page, sans rien perdre (Priority: P2)

La Direction ajoute une personne, complète sa fiche et sa photo, décide d'un congé, note une absence et règle Paramètres sans chercher où agir, sans refaire deux fois le même choix et sans perdre ce qu'elle a écrit.

**Why this priority**: relecture des écrans du 22.12.2026 ; les fonctions existent, mais une page en efface une autre, un bouton répond toujours non, et l'information qui décide est ailleurs.

**Independent Test**: ajouter une personne avec une erreur dans le mot de passe, puis sa photo sans l'accord : rien de ce qui est écrit ne disparaît. Une demande de vacances du 28 décembre au 8 janvier montre le restant des deux années avant « Accepter ».

**Acceptance Scenarios**:

1. **Given** la Direction sur « Ajouter un employé », **When** elle écrit « Élodie » et « de l'Essai », **Then** l'identifiant proposé est « elodie.de-l-essai » ; s'il est pris, il reçoit un nombre ; si elle l'a changé, il reste tel quel ; **When** les deux mots de passe diffèrent, **Then** tout reste écrit, sauf les mots de passe.
2. **Given** « Modifier la fiche », **When** elle change la fonction et choisit une photo sans cocher l'accord, **Then** rien n'est enregistré, la fonction écrite reste, et la page demande de choisir à nouveau la photo.
3. **Given** une demande de vacances à cheval sur deux années, **When** la Direction ouvre « Congés / Vacances », **Then** elle lit sous la demande ce qu'il restera de chaque année, avant « Accepter ».
4. **Given** l'absence d'un congé accepté, **When** le bureau ouvre « Absences », **Then** il trouve « Voir le congé », pas un « Retirer » qui serait refusé ; **Given** une absence saisie par erreur à l'année d'avant, **When** il ouvre la page « Absences » de la personne, **Then** « Retirer » l'enlève, et une semaine déjà validée garde son relevé.
5. **Given** un canton choisi, **When** la Direction enregistre la liste vide, **Then** le champ répond « Choisissez un canton. » et aucun jour férié ne change.
6. **Given** « Modifier la fiche » ouverte avant une mise en ligne, **When** l'ancien bouton « Ajouter la photo » est touché, **Then** rien ne change et un message dit où la photo se choisit maintenant.

---

### User Story 10 - Un employé part, perd son téléphone ou travaille à temps partiel (Priority: P1)

Un employé quitte l'entreprise : la Direction désactive son compte en sachant ce qu'il laisse, le confie à quelqu'un d'autre et valide ses dernières heures. Un employé perd son téléphone : la Direction ferme ses sessions, et ce téléphone n'affiche plus rien. Un employé travaille quatre jours : une semaine de vacances lui en prend quatre.

**Why this priority**: un rendez-vous resté au nom d'une personne partie n'est fait par personne, et ses heures ne se valident plus une fois le compte désactivé ; un téléphone perdu ne doit plus rien recevoir ; un temps partiel perdait un jour de vacances par semaine prise.

**Independent Test**: une personne a deux rendez-vous, une étape, une demande de congé et trois semaines à valider : la confirmation de désactivation donne ces quatre nombres, chacun mène à sa liste. Une fois le compte désactivé, sa page montre la même liste, qui se vide à mesure. Un appareil inscrit aux notifications ne reçoit plus rien dès que la Direction déconnecte le compte.

**Acceptance Scenarios**:

1. **Given** un technicien avec des rendez-vous, une étape de chantier, une demande en attente et des semaines terminées, **When** la Direction ouvre « Désactiver le compte », **Then** la confirmation dit pour chacun combien, avec un lien vers la liste, et « Désactiver le compte » reste possible.
2. **Given** ce compte désactivé, **When** la Direction ouvre sa page, **Then** « Encore à son nom » est en tête ; **When** le dernier point est réglé, **Then** la carte n'est plus là.
3. **Given** une personne dont rien n'est au nom, **When** la Direction ouvre « Désactiver le compte », **Then** la confirmation est la phrase habituelle, sans liste vide.
4. **Given** des semaines pas encore validées, **When** la Direction lit la confirmation, **Then** elle apprend qu'il faut les valider avant ; **Given** le compte désactivé, **Then** la page dit de le réactiver pour les valider (015, FR-013).
5. **Given** un technicien dont le téléphone est inscrit aux notifications, **When** la Direction le déconnecte, lui donne un mot de passe provisoire, réinitialise sa double authentification ou désactive son compte, **Then** aucun de ses appareils ne reçoit plus rien, le message le dit, et ceux des autres ne changent pas.
6. **Given** le Bureau ou un technicien, **When** il ouvre une de ces adresses, **Then** il reçoit 403.
7. **Given** une personne qui travaille du lundi au jeudi et un droit de 20 jours, **When** elle demande une semaine de vacances, **Then** l'aperçu, la demande à décider, sa liste et son solde disent tous 4 jours, et 16 après ce congé ; un collègue sans jours de travail réglés en prend 5.
8. **Given** une personne responsable d'un chantier en cours, dans l'équipe par défaut d'un autre et conducteur habituel d'un véhicule, **When** la Direction ouvre « Désactiver le compte », **Then** chacun a sa ligne et mène à la fiche où quelqu'un d'autre se choisit ; un chantier terminé, facturé ou annulé et un véhicule retiré du parc n'y sont pas.

---

### Edge Cases

- Demande dont tous les jours sont un week-end, un férié ou une fermeture : acceptée, elle compte 0 jour (le nombre de jours comptés est affiché avant l'envoi de la décision).
- Décision tardive : accepter une demande dont le premier jour est passé reste possible (régularisation) ; l'absence est créée à ces dates.
- Employé désactivé avec une demande en attente : la Direction peut la refuser ; l'accepter pour un intervenant désactivé est refusé avec le message du planning.
- Un employé change de rôle : ses demandes et congés restent ; un congé accepté avant le changement garde son absence.
- Absence liée à un congé retirée à la main dans le planning : le congé reste accepté ; « Retirer » dans « Congés / Vacances » ne la retire pas deux fois.
- Canton changé : les jours fériés et les soldes sont recalculés ; les jours décochés gardent leur choix quand le nouveau canton les a aussi.
- Fermeture ajoutée après des congés acceptés : ses jours ne comptent plus dans les congés pris.
- Envoi double d'une demande : la seconde chevauche la première et est refusée.
- Une demande d'un compte du bureau qui n'est pas intervenant : acceptée, elle compte dans le solde, sans absence au planning (il n'y figure pas).
- Congé de plus de six mois : l'année est écrite (« En congé jusqu'au 24.12.2027 »), sinon la date se lirait comme celle de cette semaine.
- Deux demi-journées de congé le même jour (deux demandes) : c'est un jour entier.
- Compte réactivé : le compte à rebours de l'effacement des documents repart de zéro à la prochaine désactivation.
- Document ajouté après le départ (attestation de travail) : gardé au moins toute la durée choisie depuis son ajout.
- Deux retraits du même document en même temps : le second apprend qu'il était déjà retiré.
- Fichier disparu du serveur : 404 à l'ouverture ; la Direction peut toujours retirer le document.
- Nom sans lettre latine : aucun identifiant n'est proposé, la Direction l'écrit.
- Personne partie depuis longtemps sans que ses semaines aient été validées : les douze plus anciennes sont listées, puis « Et n autres, plus récentes. » ; rien n'est compté après le jour où la purge a vu le compte désactivé, ni avant l'entrée ou la création du compte.
- Étape terminée ou retirée, chantier annulé, intervention à contrôler ou terminée : plus à son nom, puisqu'il n'y a plus rien à y faire.
- Son propre compte : aucune liste, il ne se désactive pas.
- Jours de travail qui changent pendant un congé : chaque jour compte d'après le réglage de ce jour-là ; un réglage enregistré plus tard avec une date passée change aussi les jours pris, comme un jour férié ajouté.
- Congé d'un après-midi où la personne ne travaille pas, ou jour férié un jour où elle ne travaille pas : 0 jour, rien n'est retiré deux fois.
- Compte du bureau qui n'intervient pas sur le terrain : aucune semaine d'heures ; ses demandes de congé se voient.
- Jour férié qui ne tombe pas l'année montrée (report neuchâtelois) : son choix « travaillé » ou non est gardé quand on enregistre cette année-là.

## Requirements *(mandatory)*

### Functional Requirements

**Fiches et liste « Employés » (US1)**

- **FR-001**: Le système DOIT tenir une fiche par compte (fonction, téléphone professionnel, date d'entrée, taux d'activité de 5 à 100 % par pas de 5, photo facultative), créée par la migration pour chaque compte existant sans modifier aucune autre table, puis à la création de chaque compte ; une fiche manquante (compte créé par l'ancienne version pendant un déploiement) DOIT se lire comme une fiche vide et être créée à la première modification.
- **FR-002**: `/employes/` DOIT lister les employés (actifs d'abord, puis désactivés) avec photo ou initiales, nom, fonction (sinon rôle) et état du jour, avec une recherche sur le prénom, le nom, l'identifiant et la fonction ; la Direction y DOIT trouver « Ajouter un employé ». L'adresse `/comptes/` DOIT renvoyer vers `/employes/`. Le Bureau DOIT voir les seuls employés actifs, sans identifiant, dernière connexion ni double authentification, et recevoir 404 sur la fiche, les congés, les absences et la photo d'un employé désactivé (revue : R2, R10). La liste NE DOIT montrer, pour personne, ni l'identifiant, ni la dernière connexion, ni la double authentification : la Direction les lit dans « Compte et accès » (maquette s1-16, D-201).
- **FR-003**: L'état du jour DOIT suivre cet ordre : Désactivé ; En congé (congé accepté ou absence « Congé » ce jour) ; Absent (autre absence) ; En intervention (rendez-vous ce jour, même un jour fermé : une urgence) ; Férié (jour férié observé) ou Fermé (fermeture, jour fermé selon les horaires) ; En poste. Recette finale (look-c n° 6, B-G12, D-394 ; même règle pour la liste « Employés », la fiche et l'envoi d'une urgence) : aujourd'hui, « En intervention » ne s'affiche plus toute la journée, le soir compris ; à sa place, l'état du moment, avec le moment en petit sous l'état : « En intervention » ou « En rendez-vous » « jusqu'à 11:30 » pendant un rendez-vous à l'heure ; « Rendez-vous » « aujourd'hui, matin » pour un rendez-vous sans heure de ce moment ou à venir ; « Libre » « jusqu'à 14:00 » avant le prochain rendez-vous à l'heure ; une visite terminée ou « à poursuivre » ne compte plus ; sans rendez-vous à venir, l'état du jour ci-dessus. Le soir (recette R15-1, D-812), après la dernière plage de travail de la personne et son dernier rendez-vous, « Journée finie », en gris, à la place de « En poste » ; « En intervention » seulement pendant un rendez-vous à l'heure ou si un chronomètre tourne encore. Congé et absence restent avant. Un autre jour que celui d'aujourd'hui garde l'état du jour.
- **FR-004**: La fiche DOIT montrer un en-tête (photo ou initiales, nom, fonction, téléphone, état, taux d'activité, entrée en fonction) et quatre tuiles : Planning, Heures (page « Bientôt » jusqu'à F6), Congés / Vacances, Absences ; pour la Direction, les boutons « Modifier la fiche » et « Compte et accès ».
- **FR-005**: Seule la Direction DOIT pouvoir modifier une fiche, choisir la couleur de planning d'un intervenant (12 couleurs, avertissement si déjà prise) et ajouter ou retirer une photo ; chaque changement DOIT être journalisé (sans la valeur du téléphone).
- **FR-006**: Une photo DOIT exiger la case « La personne a donné son accord » ; elle DOIT être contrôlée comme les photos d'intervention (PNG, JPEG, WebP ; 20 Mo au plus), réduite à 512 pixels de côté et enregistrée en JPEG sans métadonnées ; servie seulement aux comptes du bureau et à la personne elle-même, avec un cache privé ; l'ancienne photo DOIT être effacée quand elle est remplacée ou retirée, et la photo d'un compte désactivé à la purge de la nuit.

**Demandes de congé et décisions (US2)**

- **FR-007**: Tout employé actif DOIT pouvoir demander pour lui-même des « Vacances » ou un « Congé » (premier et dernier jour, moment Journée, Matin ou Après-midi valant chaque jour, remarque de 200 caractères au plus) ; le premier jour NE DOIT pas être passé ; une demande NE DOIT pas chevaucher une autre de ses demandes en attente ou acceptées ; durée de 366 jours au plus.
- **FR-008**: L'employé DOIT voir ses seules demandes (en attente, acceptées, refusées avec le motif, annulées, retirées) et pouvoir annuler une demande en attente ; une demande d'un autre NE DOIT jamais lui être montrée (404).
- **FR-009**: La Direction DOIT pouvoir accepter ou refuser (motif facultatif de 200 caractères) une demande en attente, retirer un congé accepté (motif facultatif de 200 caractères, constat R46-6, D-641) et saisir directement un congé accepté pour un employé ; le Bureau DOIT voir les demandes sans pouvoir décider (403) ; la remarque d'une demande et le motif d'un refus ou d'un retrait NE SONT montrés qu'à la Direction et à l'employé (D-183, D-560).
- **FR-010**: Accepter la demande d'un intervenant DOIT créer, dans la même transaction, une absence « Congé » du planning (002) aux mêmes jours et moment, avec les alertes du travail déjà prévu (interventions, rendez-vous et étapes de chantier de son équipe : recette R28-7, R46-1, D-648) ; avant « Accepter », la demande DOIT montrer ce même travail, avec un lien vers chacun, et le congé accepté le garder tant qu'il n'est pas fini, sur les pages du bureau seulement (recette R46-4, D-649) ; si le planning refuse l'absence (chevauchement, compte inactif), la demande DOIT rester en attente avec le message du planning ; retirer le congé DOIT retirer l'absence (si elle est encore là). Tant que le congé est accepté, le planning DOIT refuser de retirer cette absence, avec un message qui renvoie à « Congés / Vacances » (revue : R9).
- **FR-011**: Une demande DOIT être décidée une seule fois (ligne verrouillée) ; une décision sur une demande déjà décidée DOIT être refusée avec un message, sans rien changer.
- **FR-012**: Chaque demande, décision, annulation et retrait DOIT être journalisé, sans la remarque ni le motif, et DOIT appeler `notify_leave_decision` après l'enregistrement. L'alerte d'un congé ouvre « Mes congés » à l'année de son premier jour (constat R44-2).

**Jours fériés et fermetures (US3)**

- **FR-013**: La Direction DOIT pouvoir choisir le canton dans Paramètres, « Jours fériés et fermetures » ; le système DOIT calculer les jours fériés officiels du canton pour toute année de 2000 à 2100 (dates fixes, dates liées à Pâques, Jeûne genevois, lundi du Jeûne, Näfelser Fahrt, report neuchâtelois du dimanche). La page DOIT montrer la liste de l'année avec ses dates et une phrase d'aide : vérifier la liste ; ajouter en fermeture un jour communal ou une demi-journée ; le report au lendemain d'un jour férié genevois tombant un dimanche (loi genevoise, art. 1 al. 2, réservé aux entreprises non soumises à la loi sur le travail) n'est pas appliqué (revue : R13).
- **FR-014**: La Direction DOIT pouvoir décocher les jours fériés que l'entreprise travaille (choix par jour férié, valable chaque année) et ajouter ou retirer des fermetures (premier et dernier jour, libellé de 60 caractères) ; chaque changement au journal.
- **FR-015**: Au planning (mois, semaine, jour), un jour férié observé ou une fermeture DOIT être « Fermé » avec son nom et JAMAIS « Disponible » ; tant que le canton n'est pas choisi, le planning NE DOIT dire « Disponible » pour personne et DOIT afficher, au mois, à la semaine et au jour, un avis qui dit qui règle cela et où, avec le lien « Choisir le canton » pour la Direction (revue : R3, R8).
- **FR-016**: Planifier un rendez-vous un jour férié observé ou de fermeture DOIT rester possible et DOIT afficher une alerte.

**Solde (US4)**

- **FR-017**: La Direction DOIT pouvoir saisir pour chaque employé et chaque année un droit annuel (0 à 365 jours) et un report (−365 à 365), par demi-journées, et les jours « déjà pris avant Fildeau » (0 à 365, 0 par défaut) d'une entreprise qui commence en cours d'année : ils comptent dans « Pris » et sont retirés du solde (D-790).
- **FR-018**: Le solde d'une année DOIT valoir : droit + report − jours pris, où les jours pris comptent les jours du lundi au vendredi des « Vacances » acceptées dans l'année, hors jours fériés observés et fermetures, 1 par jour en Journée et 0,5 en Matin ou Après-midi, moins ce qu'un temps partiel ne travaille pas (FR-042), et les jours « déjà pris avant Fildeau » (FR-017) ; les jours des demandes en attente DOIVENT être montrés à part ; un « Congé » NE DOIT pas compter. Le solde est calculé avec les jours fériés et fermetures actuels, ce que l'écran DOIT dire ; tant que le canton n'est pas choisi, un avis DOIT dire que les jours fériés ne sont pas encore déduits (revue : R11, R12).

**Conservation (US5)**

- **FR-019**: La Direction DOIT pouvoir choisir la durée de conservation (2, 3, 5 ou 10 ans) ; sans choix, rien NE DOIT être effacé. Une durée qui efface quelque chose dès la prochaine nuit NE DOIT être enregistrée qu'après une question qui dit combien de congés, d'absences, de droits annuels et de documents partiront pour toujours ; ces nombres DOIVENT être ceux de la purge de la nuit (FR-020, FR-032), relus à la réponse (D-711).
- **FR-020**: La purge de chaque nuit DOIT effacer les demandes de congé, les absences du planning (retirées ou non) dont le dernier jour est plus ancien que la durée, et les droits annuels des années terminées depuis plus longtemps ; elle DOIT noter les nombres au journal, sans autre donnée. L'écran de la durée DOIT toujours dire ce que la prochaine nuit effacera et ce que la dernière a effacé, en nombres seulement (D-711).

**E-mail et date de retour (US7, lot L6)**

- **FR-025**: La fiche DOIT pouvoir porter un e-mail professionnel facultatif, saisi par la Direction seule et contrôlé (forme d'une adresse) ; elle DOIT le montrer sous le téléphone, à la Direction et au Bureau, avec un lien pour écrire. Aucun technicien ni sous-traitant NE DOIT le voir. Le journal DOIT noter le changement sans la valeur ; l'application NE DOIT rien envoyer à cette adresse.
- **FR-026**: L'état du jour d'une personne en congé ou absente DOIT dire jusqu'à quand : « En congé jusqu'au 24.12 » (dernier jour compris, année écrite au-delà de six mois), « En congé aujourd'hui » le dernier jour, « En congé ce matin » ou « En congé cet après-midi » pour une demi-journée ; de même « Absent … ». Deux périodes du même état qui se suivent, un week-end entre elles compris, DOIVENT n'en faire qu'une. Le texte DOIT être le même partout où l'état du jour paraît : liste « Employés », fiche, tableau de bord, envoi d'une urgence. Le nombre de lectures NE DOIT pas dépendre du nombre d'employés.

**Documents d'un employé (US8, lot L6)**

- **FR-027**: La Direction DOIT pouvoir ajouter à la fiche d'un employé des documents de quatre sortes (contrat, permis, attestation, certificat de formation), les ouvrir, et les retirer après une confirmation. Un fichier DOIT être un PDF ou une image JPEG, PNG ou WebP de 20 Mo au plus, reconnu sur son contenu et enregistré sous un nom aléatoire, avec les contrôles communs de l'application (une image, sans la position ni les informations du téléphone, D-554). La phrase « Pas de certificat médical ni de document de santé. » DOIT être écrite au-dessus du bouton d'ajout.
- **FR-028**: Seules la Direction et la personne elle-même DOIVENT voir ces documents, contrôlé par le serveur à chaque adresse. La personne DOIT trouver les siens, et eux seuls, dans « Profil », « Mes documents », en lecture. Tout autre compte (Bureau, autre technicien, intervenant du bureau, sous-traitant) et toute personne non connectée NE DOIVENT en apprendre ni la liste, ni le nombre, ni le nom, ni le contenu : 403 sur les pages de la Direction, 404 sur le document d'un autre, page de connexion sinon.
- **FR-029**: Ces documents NE DOIVENT jamais paraître dans la recherche générale, dans la rubrique « Documents » (tous les fichiers compris) ni dans « Documents récents ». Un fichier DOIT être servi par une adresse protégée, sans mise en cache, avec le type reconnu à l'envoi.
- **FR-030**: Chaque ajout, ouverture et retrait DOIT être noté au journal avec son auteur, l'employé concerné et la sorte du document ; le nom du fichier NE DOIT jamais y être écrit.
- **FR-031**: Retirer un document DOIT effacer sa ligne tout de suite et son fichier dès l'enregistrement du retrait ; un effacement de fichier manqué DOIT être signalé dans les journaux techniques. Les copies chiffrées des sauvegardes gardent le fichier jusqu'à leur rotation (politique de données).
- **FR-032**: Avec une durée de conservation choisie (FR-019), la purge de la nuit DOIT effacer les documents d'un compte désactivé depuis plus longtemps que cette durée, et ajoutés depuis plus longtemps qu'elle ; elle DOIT noter leur nombre au journal, sans autre donnée. Sans durée choisie, ou si le compte est actif, elle NE DOIT rien effacer. L'écran où la durée se choisit DOIT dire qu'elle vaut aussi pour ces documents.

**Fiches de salaire (US11, D-864)**

- **FR-043**: Le Bureau et la Direction DOIVENT pouvoir déposer, ouvrir et retirer (après confirmation) les fiches de salaire de chaque employé : un mois (le mois en cours proposé, jamais un mois futur) et un PDF de 20 Mo au plus. Une seconde fiche du même mois DOIT être acceptée et signalée. Pour un compte désactivé sans date de sortie, la Direction seule (404 pour le Bureau, comme le reste de sa fiche) ; pour un employé archivé, le Bureau aussi (FR-050).
- **FR-044**: La personne DOIT trouver les siennes, et elles seules, dans « Profil », « Mes fiches de salaire », en lecture. Celle d'un autre par cette adresse : 404 ; un technicien ou un sous-traitant sur les pages du bureau : 403 ; un sous-traitant n'a pas la page.
- **FR-045**: Les fiches de salaire et les autres documents d'un employé NE DOIVENT jamais s'ouvrir ni se retirer par les adresses les uns des autres. Le Bureau NE DOIT toujours rien savoir des autres (FR-028).
- **FR-046**: FR-029 à FR-032 valent aussi pour les fiches de salaire ; le journal note en plus le mois.

**Départ d'un employé (US12, D-868)**

- **FR-047**: La Direction seule DOIT pouvoir noter, changer et retirer la date de sortie d'un employé, jamais la sienne ; le service DOIT contrôler lui-même le rôle. La date est le dernier jour, compris : pas avant l'entrée en fonction (sans elle, la création du compte), pas à plus de 366 jours ; « Modifier la fiche » refuse de même une entrée en fonction après elle. Il DOIT toujours rester une Direction active sans départ noté : archiver, désactiver ou changer de rôle la dernière est refusé.
- **FR-048**: Le lendemain du dernier jour à 0 h, heure suisse, toute requête, connexion, connexion en attente de son code et notification DOIVENT être refusées, sans dépendre d'une tâche de nuit, et la personne NE DOIT plus être proposée ni alertée nulle part. La purge de la nuit désactive ensuite le compte, au journal.
- **FR-049**: L'archivage NE DOIT rien effacer. Les heures comptent jusqu'au dernier jour compris ; la conservation (FR-032) se compte depuis le lendemain ; la photo suit la règle d'un compte désactivé (FR-006).
- **FR-050**: Le Bureau DOIT voir les employés archivés en lecture, et pouvoir déposer, ouvrir et retirer leurs fiches de salaire (complète R10 et FR-043). Un compte désactivé sans date de sortie reste réservé à la Direction ; les autres documents restent inconnus du Bureau (FR-028).
- **FR-051**: Une date changée par quelqu'un d'autre depuis l'ouverture de la page DOIT être signalée, sans rien enregistrer. « Réactiver le compte » DOIT retirer une date passée, qui refermerait l'accès.

**Écrans du lot L6 (US9)**

- **FR-033**: « Ajouter un employé » DOIT demander d'une page la personne (prénom et nom obligatoires ; fonction, téléphone, e-mail et date d'entrée facultatifs) et sa connexion (rôle, identifiant, mot de passe provisoire). Le serveur DOIT proposer l'identifiant quand il est laissé vide ; la page le montre pendant la saisie. Le compte et la fiche DOIVENT être créés ensemble ou pas du tout. L'ancienne adresse DOIT y renvoyer sans perdre un envoi en cours. « Compte et accès » DOIT refuser un prénom ou un nom vide et garder en tête le compte enregistré, pas la saisie refusée.
- **FR-034**: « Modifier la fiche » DOIT enregistrer la fiche, la couleur de planning et la photo d'un seul geste ; une erreur NE DOIT rien enregistrer ni rien effacer de ce qui est écrit. Une photo sans l'accord, ou l'accord sans photo, DOIT être refusée. Un envoi de l'ancienne page NE DOIT pas échouer en silence.
- **FR-035**: Sous chaque demande de vacances et à côté de chaque formulaire de congé, l'écran DOIT dire, pour chaque année touchée, ce qu'il reste et ce qu'il resterait après ce congé, ou que le droit de l'année est à saisir. La personne ne lit que le sien.
- **FR-036**: La Direction DOIT pouvoir saisir un congé depuis « Congés / Vacances » en choisissant la personne, et les droits de toute l'équipe pour une année d'un seul enregistrement, tout ou rien. Après une saisie ou une décision, la page DOIT montrer l'année du congé. Les congés acceptés de toute l'année DOIVENT se lire sur cette page.
- **FR-037**: Une absence DOIT pouvoir s'ajouter depuis la page de la personne, déjà choisie, avec retour à cette page. Pour l'absence d'un congé accepté, l'écran DOIT mener au congé au lieu de proposer un retrait refusé (FR-010). Toute autre absence DOIT pouvoir se retirer de cette page, quel que soit son âge ; la liste du planning, limitée à 30 jours (002, FR-015), DOIT dire où sont les plus anciennes.
- **FR-038**: Une fois un canton choisi, le système DOIT refuser de le remettre à vide ; le choix d'un jour férié que l'année montrée n'a pas DOIT être gardé. Chaque jour férié DOIT être montré avec son jour de la semaine.
- **FR-039**: La durée de conservation (FR-019) DOIT se choisir dans Paramètres, onglet « Conservation », Direction seule.

**Départ et téléphone perdu (US10, lot L6)**

- **FR-040**: Avant de désactiver un compte, la confirmation DOIT montrer ce qui est encore au nom de la personne, avec le nombre et un lien vers la liste : interventions à venir ou en cours (« À planifier », « Planifiée », « En cours », « À poursuivre »), étapes de chantier gardées et pas terminées d'un chantier non annulé, chantiers en préparation ou en cours dont elle est responsable, et ceux où elle est dans l'équipe par défaut (011), véhicules du parc dont elle est le conducteur habituel (019), demandes de congé en attente, semaines d'heures commencées et pas encore validées, groupes de discussion dont elle est membre (012, FR-031). La désactivation DOIT rester possible. La même liste DOIT rester sur la page du compte désactivé tant qu'elle n'est pas vide. Direction seule ; le nombre de lectures NE DOIT pas dépendre de ce que la personne laisse. La liste DOIT aussi citer ses rendez-vous simples à venir (une offre pas encore rendue comprise) et ses demandes de correction d'heures en attente, chacun avec la page où il se règle (recette R48-3, D-652).
- **FR-041**: Fermer les sessions d'un compte, lui donner un mot de passe provisoire, réinitialiser sa double authentification ou le désactiver DOIT retirer dans le même enregistrement tous ses appareils des notifications, et l'écran DOIT le dire, avant et après. La même règle DOIT valoir pour un sous-traitant (018).

**Vacances d'un temps partiel (US10, lot L6)**

- **FR-042**: Si la personne a des jours de travail réglés (015, FR-030), un congé DOIT ne compter que ses demi-journées travaillées, du lundi au vendredi, d'après le réglage en vigueur chaque jour ; sans réglage, le calcul de FR-018 NE DOIT pas changer. Le même calcul DOIT servir partout : aperçu du formulaire, demande à décider, listes, solde. Là où le droit annuel se saisit, l'écran DOIT dire : « Temps partiel : comptez en jours de travail de la personne, par exemple 20 pour cinq semaines de quatre jours. »

**Commun**

- **FR-021**: Toutes les nouvelles adresses DOIVENT déclarer leur politique d'accès (Direction, bureau, ou connecté pour « Mes congés » et la photo avec contrôle de l'objet) ; un technicien NE DOIT jamais voir la page d'un autre employé, une demande d'un autre, ni aucun prix.
- **FR-022**: Les migrations DOIVENT être additives et compatibles avec la version en service (ADR-0002, D-071) ; aucune migration dans `apps/interventions`.
- **FR-023**: Les écrans DOIVENT reprendre les composants du look (C1) sans renommer de classe partagée ; les nouvelles classes DOIVENT commencer par `emp-` ; CSP stricte (aucun style ni script en ligne), français simple, accessibilité (axe sans violation au bureau et au téléphone).
- **FR-024**: `notify_leave_decision(leave, event, actor)` DOIT être le seul point d'appel des notifications de congé, documenté pour F2, sans effet dans ce lot.
- **FR-025**: La Direction DOIT voir, en haut de son tableau de bord (bureau et téléphone), une carte « À faire pour démarrer » qui ne liste que les réglages encore manquants, dans l'ordre de la mise en route (sa propre double authentification et sa date, D-720, sans l'avis du haut qui la répétait, D-725 ; nom de l'entreprise, horaires, canton des jours fériés, premier employé de terrain, droits de vacances, case « absences tenues dans Fildeau » ; puis, au choix, « Reprendre vos fichiers Excel (facultatif) », qui part après un premier import ou avec le dernier réglage de l'entreprise, D-739), une ligne chacun, qui ouvre l'écran à remplir ; un réglage ouvert depuis cette liste, puis enregistré, DOIT proposer sous son message le point suivant et « Revenir à la liste » (D-721) ; la carte disparaît d'elle-même quand tout est fait (rien d'enregistré, ni bouton pour la masquer) ; le Bureau et le terrain ne la voient jamais *(lot « premiers pas » et relecture iOS, 22.12.2026)* (D-532).

### Key Entities

- **Fiche d'employé** (`Employee`) : une par compte ; fonction, téléphone et e-mail professionnels, date d'entrée, taux d'activité, photo (nom du fichier enregistré), date depuis laquelle la purge voit le compte désactivé.
- **Document d'un employé** (`EmployeeDocument`) : employé, sorte (contrat, permis, attestation, certificat de formation, fiche de salaire), mois (fiche de salaire seulement), fichier, nom d'origine, type, taille, empreinte, auteur et date de l'ajout.
- **Réglages des employés** (`StaffSettings`, une seule ligne) : canton, jours fériés travaillés, durée de conservation.
- **Fermeture** (`Closure`) : premier et dernier jour, libellé, auteur.
- **Droit annuel** (`LeaveEntitlement`) : employé, année, droit, report, jours déjà pris avant Fildeau.
- **Demande de congé** (`LeaveRequest`) : employé, type, jours, moment, remarque, état, décision (auteur, date, motif), absence du planning liée.
- **Absence** et **couleur de planning** : celles de 002 (`apps/interventions`), sans migration.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Demande, acceptation et absence au planning se font chacune en moins d'une minute (parcours E2E : demande par un technicien, acceptation par la Direction, absence visible au planning).
- **SC-002**: Les jours fériés liés à Pâques sont justes de 2026 à 2035 (Vendredi saint, lundi de Pâques, Ascension, lundi de Pentecôte, Fête-Dieu comparés à une table de référence), ainsi que les 9 jours fériés genevois 2026 et 2027.
- **SC-003**: Le solde est exact avec demi-journées, jours fériés, fermetures et demandes à cheval sur deux années (tests).
- **SC-004**: Un technicien reçoit 403 sur chaque page du bureau du lot et 404 sur toute demande d'un autre ; le Bureau reçoit 403 sur chaque envoi réservé à la Direction (tests négatifs).
- **SC-005**: Un jour férié observé ou une fermeture n'est jamais « Disponible » au planning (jour, mois, semaine), et sans canton personne n'est « Disponible » (tests).
- **SC-006**: La migration crée exactement une fiche par compte existant et ne change aucune autre table (test d'empreinte).
- **SC-007**: La liste « Employés » est quasi identique à s1-16 et la fiche suit s1-14 simplifiée (planches côte à côte).
- **SC-008**: Le Bureau répond « il revient le … » depuis la liste, sans ouvrir une autre page : la date est juste pour un congé simple, une demi-journée, deux congés qui se suivent et le dernier jour (tests).
- **SC-009**: Pour chaque adresse des documents d'un employé, un essai négatif par rôle : Bureau, autre technicien, intervenant du bureau, sous-traitant, personne non connectée ; aucun n'apprend le nom, le nombre ni le contenu (tests).
- **SC-010**: Le nom d'un document d'employé n'est trouvé par aucune recherche ni aucune liste de documents de l'application, et n'est écrit dans aucune ligne du journal (tests).
- **SC-011**: Aucune saisie n'est perdue par une erreur sur « Ajouter un employé », « Modifier la fiche », « Droits annuels » ni « Jours fériés » : tout reste écrit, sauf un mot de passe et un fichier (tests).
- **SC-013**: Aucune des huit sortes de choses laissées par une personne partie n'est oubliée à l'écran, et chaque lien de la liste s'ouvre encore une fois le compte désactivé (tests) ; un téléphone perdu ne reçoit plus aucune notification après l'un des quatre gestes (tests, SC-004 de la spécification 004 gardé).
- **SC-012**: Chaque écran du lot tient sans défilement de côté à 320 px avec un mot de 30 lettres larges, et se lit sans défaut d'accessibilité grave au téléphone et au bureau (E2E).

## Assumptions

- Les jours fériés retenus sont les jours fériés officiels (assimilés au dimanche) de chaque canton ; un jour usuel non officiel (2 janvier, 26 décembre dans certains cantons) s'ajoute comme fermeture.
- La semaine de travail personnelle est du lundi au vendredi pour le solde, quels que soient les horaires de l'entreprise (un samedi ouvert reste hors solde) ; les jours de travail d'un temps partiel n'y retirent que des demi-journées, sans jamais y ajouter un samedi (D-542).
- Les notifications (F2) et les heures (F6) ne sont pas dans ce lot ; les documents de l'employé sont venus avec le lot L6 (US8).
- Un document d'employé n'a ni libellé ni date d'échéance : la sorte, le nom du fichier et la date d'ajout suffisent à le retrouver ; une échéance (permis, certificat) serait une demande de plus (D-422).
- La personne concernée n'est pas prévenue d'un ajout ou d'un retrait : la Direction le lui dit (aucune notification dans ce lot).
- Tout compte de l'application est un employé (fiche, état, solde) ; un compte technique se désactive. Un employé sans compte n'existe pas dans ce lot (revue : R17).
- Le journal garde ses lignes (absences et congés : dates, type, moment) selon sa propre règle de conservation, même après la purge : risque résiduel écrit dans D-186 et le modèle de menaces ; la durée du journal reste une décision du client (revue : R5, R16).

## Suites

État réel à la fin du lot : voir `tasks.md` et `docs/plans/current.md`, section « Lot F4 ».
