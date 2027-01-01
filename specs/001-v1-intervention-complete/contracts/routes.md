# Contrat des écrans et politique d'accès

Chaque route déclare une politique ; un test échoue si une route n'en a pas. Refus : page « Accès refusé » (403) pour un utilisateur connecté, redirection vers la connexion sinon. Politiques : `public` (sans connexion), `authenticated`, `office` (Direction ou Bureau), `direction`, `field` (intervenant, et seulement pour ses interventions), `office_or_field` (Direction, Bureau ou intervenant, avec un contrôle par objet : depuis L2, pour les pièces jointes).

Envoi sans connexion (D-550) : refusé d'après l'adresse et la session, sans être lu. Redirection vers la connexion, qui ramène à la page du formulaire (`HX-Redirect` pour HTMX, une lecture comprise, D-722) ; 405 pour une page publique sans formulaire. Seules lisent un envoi sans compte les pages de connexion (64 000 octets au plus, sinon 413) et la réception des traceurs (spécification 019).

## L0

| Route | Méthodes | Politique | Comportement |
|---|---|---|---|
| `/connexion/` | GET, POST | public | Formulaire identifiant + mot de passe ; message générique en cas d'échec ; blocage après 5 échecs (429, 15 min, jamais prolongé par un essai) : page « Connexion bloquée » avec l'heure de la fin (D-712, D-713) ; au-delà de 10 échecs par compte ou de 30 par adresse, refus 429 avec message dédié et la même heure, sauf depuis un appareil déjà connu (cookie `fildeau_appareil`, signé, chemin `/connexion/`) ; bon mot de passe d'un compte qui n'entre plus (mot de passe provisoire de plus de 30 jours, D-556 ; compte désactivé, D-722) : 403 avec la raison |
| `/deconnexion/` | POST | authenticated | Ferme la session, retour à la connexion |
| `/mot-de-passe/` | GET, POST | authenticated | Changement de mot de passe ; imposé tant que `must_change_password` est vrai ; après 5 essais faux du mot de passe actuel, 429 avec l'heure de reprise (D-555) ; case `forget_devices` pour retirer ses appareils des notifications, montrée si la personne en a (D-884) |
| `/` | GET | authenticated | Accueil selon le rôle (L0 : page d'accueil simple avec nom et rôle ; depuis L2 : résumé et planning pour le bureau, « Mon planning » pour un intervenant ; voir L2) |
| `/comptes/` | GET | direction | Liste des comptes (nom, rôle, terrain, actif, dernière connexion) |
| `/comptes/nouveau/` | GET, POST | direction | Création avec mot de passe provisoire ; depuis D-427, renvoie vers `/employes/nouveau/` |
| `/comptes/<id>/` | GET, POST | direction | Modifier rôle, nom, « intervient sur le terrain » ; rôle Bureau ou Direction donné : sessions fermées (D-551) ; dit jusqu'à quand vaut un mot de passe provisoire (D-556) |
| `/comptes/<id>/desactiver/`, `/comptes/<id>/reactiver/` | POST | direction | Une Direction ne peut pas se désactiver elle-même ; ce qui reste au nom de la personne est montré avant (010, FR-040) |
| `/comptes/<id>/mot-de-passe/` | GET, POST | direction | GET : formulaire. POST : mot de passe provisoire valable 30 jours, `must_change_password` vrai, sessions fermées, attente du mot de passe actuel levée, connexion débloquée (D-712), appareils retirés des notifications (010, FR-041) ; son propre compte : renvoi vers `/mot-de-passe/`, rien n'est changé (D-882) |
| `/comptes/<id>/debloquer/` | POST | direction | « Débloquer » après trop de mots de passe faux (D-713) ; sans effet ni journal si rien n'est bloqué |
| `/comptes/<id>/fermer-sessions/` | POST | direction | Pose `sessions_revoked_at` : toute session ouverte avant est refusée (revue D6) ; appareils retirés des notifications (010, FR-041) |
| `/healthz` | GET | public | Voir `health.md` |
| `/static/…` | GET | public | Fichiers statiques (whitenoise) |

Toutes les actions de `/comptes/…` écrivent une entrée de journal. Les formulaires sont protégés contre la falsification de requête (CSRF).

## L1 (détaillé le 12.12.2026)

`<numéro>` : numéro de l'intervention, `AAAA-NNNN`. En L1, aucune route n'est ouverte au technicien : toutes sont `office`, sauf les réglages (`direction`) et le logo (`authenticated`).

| Route | Méthodes | Politique | Comportement |
|---|---|---|---|
| `/interventions/` | GET | office | « Demandes » : badge « Urgent », urgentes d'abord, puis les entretiens en retard, puis les plus anciennes (FR-030, D-780) |
| `/interventions/nouvelle/` | GET, POST | office | Saisie sur un seul écran ; éléments inconnus créés à l'enregistrement (FR-021, FR-024). Depuis une fiche du répertoire, `demandeur`, `immeuble`, `logement` ou `contact` (identifiants) préremplissent la page ; un identifiant inconnu est ignoré (D-597). `contact` : la personne, contact sur place, dans le logement qu'elle habite, ou dans l'immeuble dont elle est le concierge (D-785) ; `personne` reste l'intervenant choisi au planning (spéc. 023) |
| `/interventions/<numéro>/` | GET | office | Fiche de la demande et de ses pièces jointes |
| `/interventions/<numéro>/modifier/` | GET, POST | office | Correction de la demande, journalisée ; refus d'une modification simultanée (FR-047) |
| `/interventions/<numéro>/occupant/` | POST | office | Réponse à « Le répertoire note encore … dans ce logement » (D-782) : `reponse=habite` avec `start_date` enregistre le contact comme occupant, `reponse=laisser` ne change rien et ne redemande plus ; `vu` porte la question montrée, une autre depuis : rien n'est enregistré |
| `/interventions/<numéro>/pieces-jointes/` | POST | office | Joindre un bon (et sa référence) ou des documents (FR-025, FR-026) |
| `/pieces-jointes/<id>/` | GET | office (depuis L2 : `office_or_field`, voir L2) | Fichier servi après contrôle ; retiré → 404 (FR-027) |
| `/pieces-jointes/<id>/visibilite/` | POST | office | Case « visible par le technicien », journalisée (D-020) |
| `/pieces-jointes/<id>/retirer/` | GET, POST | office | Confirmation, puis retrait journalisé (FR-028) |
| `/repertoire/` | GET | office | Recherche dans les demandeurs, immeubles, personnes et entreprises, par un nom, une adresse ou un numéro de téléphone (D-781) |
| `/repertoire/demandeurs/<id>/` | GET | office | Fiche d'un client ou d'une régie en cartes : coordonnées, interventions, chantiers, immeubles gérés (lot L5, D-490, C-G7) |
| `/repertoire/demandeurs/<id>/modifier/` | GET, POST | office | Correction d'un client ou d'une régie, journalisée élément par élément (lot L5, C-G7) |
| `/repertoire/immeubles/<id>/` | GET | office | Fiche, logements avec leur occupant du jour (D-777) et parties communes, historique (FR-029) |
| `/repertoire/immeubles/<id>/modifier/` | GET, POST | office | Correction de l'adresse ou de la régie ; adresse déjà connue refusée, avec le lien vers sa fiche |
| `/repertoire/<demandeurs, immeubles, lieux ou personnes>/<id>/supprimer/` | POST | office | Fiche à laquelle rien ne se rattache, supprimée avec une ligne au journal ; sinon refusée, avec ce qui la garde (D-784) |
| `/repertoire/lieux/<id>/` | GET | office | Fiche d'un logement ou d'une partie commune, occupants successifs, historique (FR-029, CA-9) |
| `/repertoire/lieux/<id>/modifier/` | GET, POST | office | Correction de l'étage ou de la désignation |
| `/repertoire/lieux/<id>/occupant/` | GET, POST | office | Nouvel occupant, choisi ou écrit (`contact_id`, `contact_name`, `contact_phone`) avec `start_date` ; l'occupation courante est close (D-024). Entré avant le dernier : `previous_start` corrige la date de celui-ci (D-782) |
| `/repertoire/occupants/<id>/modifier/` | GET, POST | office | Dates d'un occupant : entrée, sortie ; `?depart=1` propose aujourd'hui comme sortie (D-782) |
| `/repertoire/occupants/<id>/retirer/` | POST | office | Occupant enregistré par erreur : la ligne est retirée, au journal ; celui d'avant reprend sa place (D-782) |
| `/repertoire/personnes/<id>/` | GET, POST | office | Fiche et correction des coordonnées (FR-053) ; ses logements, ses interventions et celles de son logement (D-785) |
| `/repertoire/personnes/<id>/effacer/` | POST | office | Effacement des coordonnées (téléphone, e-mail, notes), journalisé sans valeurs (D-027) |
| `/suggestions/<type>/` | GET | office | Fragment HTMX : propositions pendant la frappe (demandeurs, immeubles, lieux, personnes) ; pour un immeuble, le numéro tapé se compare au numéro de l'immeuble et le NPA à son NPA (D-740) |
| `/suggestions/<type>/choix/` | GET | office | Fragment HTMX : sélecteur avec l'élément choisi, ou vide. Le choix d'un immeuble ramène aussi le lieu et le concierge, avec ce qui y est déjà écrit (`location_id`, `location_kind`, `floor`, `designation`, `concierge_id`, `concierge_name`, `concierge_phone`, envoyés par la page, D-740) ; `demandeur` prend l'adresse d'un client privé (D-731) ; `adresse=1` demande la ligne « Son adresse ». Le choix d'un lieu ne remplace pas un contact déjà écrit |
| `/reglages/` | GET, POST | direction | Nom et logo de l'entreprise (FR-052) |
| `/reglages/logo/` | GET | authenticated | Logo affiché en tête des pages, lisible sur le fond noir (D-715) |
| `/reglages/logo/papier/` | GET | direction | Le même, lisible sur le papier du rapport PDF : aperçu des réglages (D-715) |

Les fichiers ne sont jamais servis par une adresse sous `/media/`. Les fiches de l'immeuble et du lieu sont des vues du répertoire ; leur historique est fourni par l'app `interventions`, qui s'enregistre au démarrage auprès du répertoire : `directory` n'importe ni n'appelle jamais `interventions` (frontière vérifiée par `tests/test_boundaries.py`).

## L2 (détaillé le 12.12.2026)

Un intervenant est un compte qui « intervient sur le terrain » (technicien, ou Direction et Bureau qui interviennent). Il ne voit que ses interventions **planifiées** (statuts Planifiée et suivants, hors Annulée ; « Facturée » et « Non facturable » montrées « Terminée ») et en lecture seule jusqu'à L3 (D-031). Une intervention non affectée, ou affectée mais pas encore planifiée, donne 404 : le refus ne dit pas si elle existe.

| Route | Méthodes | Politique | Comportement |
|---|---|---|---|
| `/` | GET | authenticated | Bureau et Direction : résumé (à planifier, urgentes, aujourd'hui, à reprogrammer, à facturer ; ces deux derniers sans lien avant L4) puis planning de la semaine (D-034). Intervenant du terrain qui n'est pas du bureau : « Mon planning ». Autre compte : accueil simple |
| `/planning/` | GET | office | Planning de la semaine par intervenant, du lundi au dimanche ; `?semaine=AAAA-MM-JJ` (un jour quelconque de la semaine ; valeur invalide → semaine courante) ; semaines précédente et suivante (FR-032) |
| `/a-planifier/` | GET | office | Interventions « À planifier » : urgentes d'abord, puis les entretiens en retard, puis les plus anciennes ; pages de 50 ; planification partielle affichée (US3-5) |
| `/interventions/<numéro>/planifier/` | GET, POST | office | Rendez-vous (jours, créneau ou heures) et intervenants ; « Planifiée » dès qu'il y a une date et un intervenant, « À planifier » sinon ; journalisé ; modification simultanée refusée (FR-047) ; chevauchement signalé sans bloquer (FR-033) ; seulement « À planifier » ou « Planifiée » en L2 (D-032) |
| `/mes-interventions/` | GET | field | « Mon planning » : ses interventions planifiées de la semaine, jour par jour ; `?semaine=` comme le planning (US3-3) |
| `/mes-interventions/<numéro>/` | GET | field (affecté, intervention planifiée) | Fiche en lecture seule : rendez-vous, adresse et lieu, contact sur place, description, collègues affectés, pièces jointes visibles ; ni demandeur, ni facture, ni référence du bon (D-031) |
| `/pieces-jointes/<id>/` | GET | office_or_field | Bureau et Direction : toutes les pièces non retirées. Intervenant : seulement une pièce visible et non retirée d'une intervention planifiée qui lui est affectée ; sinon 404 (FR-027, D-020) |

Les autres routes des pièces jointes (`visibilite/`, `retirer/`) et toutes celles de L1 restent `office`.

## L3 (détaillé le 12.12.2026)

Toutes les nouvelles routes sont `field` : l'intervenant affecté, sur une intervention planifiée ; sinon 404, sans dire si elle existe (403 pour un compte qui n'intervient pas sur le terrain). Une écriture exige en plus une intervention « Planifiée » ou « En cours » : sinon, message et rien n'est modifié (FR-041, D-035). Formulaires : jeton CSRF et jeton d'envoi à usage unique (D-040) ; envoyés par HTMX, ils reçoivent en cas de succès une redirection par l'en-tête `HX-Redirect` ; sans JavaScript, une redirection classique. Jeton déjà reçu : la même redirection, avec « Déjà enregistré » et quoi faire si la saisie avait changé (D-566).

| Route | Méthodes | Politique | Comportement |
|---|---|---|---|
| `/` | GET | authenticated | Intervenant du terrain qui n'est pas du bureau : « Mon planning » (comme `/mes-interventions/`) ; le reste comme en L2 |
| `/mes-interventions/` | GET | field | « Mon planning » : « Aujourd'hui », « À venir » (les 20 suivantes) et « Pas encore terminées » (US4-1, FR-035, D-035) |
| `/mes-interventions/semaine/` | GET | field | Ses interventions de la semaine, jour par jour ; `?semaine=AAAA-MM-JJ` ; semaines passées (FR-035 ; vue de L2, déplacée ici) |
| `/mes-interventions/<numéro>/` | GET | field (affecté, planifiée) | Fiche de L2, plus l'itinéraire, l'appel du contact, les heures, le matériel, les photos, le compte rendu et le motif ; les actions seulement si l'intervention est modifiable (US4-2, FR-036) |
| `/mes-interventions/<numéro>/demarrer/` | POST | field (modifiable) | « Démarrer » : heure notée, « En cours » au premier démarrage (US4-3) |
| `/mes-interventions/<numéro>/heures/` | GET, POST | field (modifiable) | Saisie d'heures pour soi ou un collègue affecté ; `?terminer=1` reprend l'heure du démarrage (FR-037, D-036) |
| `/mes-interventions/<numéro>/heures/<id>/retirer/` | POST | field (modifiable) | Retire des heures qu'il a saisies ou qui le concernent ; sinon 404 |
| `/mes-interventions/<numéro>/materiel/` | GET, POST | field (modifiable) | Matériel de l'intervention et ajout d'une ligne, avec suggestions (FR-038, D-037) |
| `/mes-interventions/<numéro>/materiel/<id>/retirer/` | POST | field (modifiable) | Retire une de ses lignes ; sinon 404 |
| `/mes-interventions/<numéro>/photos/` | GET, POST | field (modifiable) | Photos depuis l'appareil photo ou la galerie, réduites (US4-7, D-038) |
| `/mes-interventions/<numéro>/photos/<id>/retirer/` | POST | field (modifiable) | Retire une de ses photos ; sinon 404 |
| `/mes-interventions/<numéro>/compte-rendu/` | GET, POST | field (modifiable) | Compte rendu commun ; une modification simultanée est montrée, rien n'est écrasé (US4-8, D-039) |
| `/mes-interventions/<numéro>/fin/` | GET, POST | field (modifiable) | Récapitulatif et avertissements, puis « Intervention terminée » ou « À poursuivre » avec un motif (US4-9, FR-039) |
| `/interventions/<numéro>/planifier/` | GET, POST | office | Comme en L2, et aussi pour une intervention « En cours » : une date et un intervenant gardés, elle reste « En cours » (D-043) |

Les photos s'ouvrent par `/pieces-jointes/<id>/` (`office_or_field`, L2), qui reste la seule route mixte (un test l'impose). La fiche de la demande du bureau (`/interventions/<numéro>/`) montre les saisies du terrain, en lecture jusqu'à L4.

## L4 (détaillé le 12.12.2026)

Toutes les nouvelles routes sont `office` (Bureau et Direction) : un technicien reçoit 403, en lecture comme en écriture, et rien n'est modifié (FR-005, US5-8). Aucune nouvelle route mixte : `office_or_field` reste réservé à `/pieces-jointes/<id>/` (un test l'impose). Chaque formulaire porte la version de l'intervention affichée ; une version périmée n'enregistre rien, montre l'état actuel et garde la saisie (FR-047, D-048).

| Route | Méthodes | Politique | Comportement |
|---|---|---|---|
| `/` | GET | authenticated | Comme en L3 ; les compteurs « À reprogrammer » et « À facturer » du bureau mènent à leurs listes (D-049) |
| `/a-facturer/` | GET | office | Interventions « Terminée » : urgentes d'abord, puis les plus anciennes ; date, demandeur, destinataire de la facture, lieu, total des heures ; pages de 50 (US5-1, FR-042, CA-7, D-049) |
| `/a-reprogrammer/` | GET | office | Interventions « À poursuivre » : urgentes d'abord, puis les plus anciennes ; motif, dernier rendez-vous, intervenants, lien « Reprogrammer » ; pages de 50 (US5-5, D-049) |
| `/suivi/` | GET | office | Vue de suivi : filtres état (« À traiter » par défaut), demandeur, période (`du`, `au`), priorité, adresse, et recherche (`q`) ; filtres cachés exacts `immeuble`, `lieu` et `personne` (identifiants), posés par « Voir toutes » de la fiche d'un immeuble, d'un lieu ou d'une personne (D-785) et écrits au-dessus de la liste avec « Retirer ce filtre » ; inconnu ⇒ message, aucune liste (lot L5, I-4, D-491) ; colonnes numéro, date, demandeur, adresse, état, référence de facture ; la plus récente d'abord ; pages de 50 ; filtre invalide ⇒ message, aucune liste (US5-7, FR-045, FR-046, D-050) |
| `/interventions/<numéro>/statut/` | GET, POST | office | « Statut et facturation » : seulement les transitions permises par le statut actuel (D-044 à D-046) : facturer avec la référence bexio, corriger ou effacer la référence, « Non facturable » avec un motif, revenir à « Terminée », terminer, rouvrir, annuler avec un motif, réactiver |
| `/interventions/<numéro>/heures/` | GET, POST | office | Heures actives de l'intervention, par intervenant ; ajout pour un intervenant affecté ou qui a déjà des heures (D-047) |
| `/interventions/<numéro>/heures/<id>/corriger/` | GET, POST | office | Corriger une ligne : marquée retirée et remplacée, une entrée de journal avant et après |
| `/interventions/<numéro>/heures/<id>/retirer/` | POST | office | Retirer une ligne (marque de retrait, journal) |
| `/interventions/<numéro>/materiel/` | GET, POST | office | Matériel actif de l'intervention ; ajout d'une ligne (D-047) |
| `/interventions/<numéro>/materiel/<id>/corriger/` | GET, POST | office | Corriger une ligne de matériel, comme les heures |
| `/interventions/<numéro>/materiel/<id>/retirer/` | POST | office | Retirer une ligne de matériel |
| `/interventions/<numéro>/compte-rendu/` | GET, POST | office | Corriger le compte rendu ; avant et après au journal |
| `/interventions/<numéro>/journal/` | GET | office | Journal de l'intervention et de ses pièces jointes : date, qui, action, élément, avant, après ; le plus récent d'abord ; 100 par page (US5-4, CA-6, D-051) |
| `/interventions/<numéro>/planifier/` | GET, POST | office | Comme en L3, et aussi pour une « À poursuivre » : un jour et au moins un intervenant ⇒ « Planifiée » (reprogrammer, US5-5) ; sinon rien n'est enregistré et elle reste « À poursuivre » (D-044) |

Sur les routes `<id>`, une ligne d'une autre intervention répond 404 ; une ligne déjà retirée ou corrigée renvoie à la liste avec un message, sans rien changer (D-048). La fiche de la demande (`/interventions/<numéro>/`) montre le statut, la référence de facture ou le motif, et les liens vers ces écrans.

## L5 (détaillé le 12.12.2026)

Toutes les nouvelles routes sont `office` (Bureau et Direction) et en lecture seule (GET) : un technicien reçoit 403, même par l'adresse directe, sans fichier ni entrée de journal (FR-005, US6-3). Aucune nouvelle route mixte. Chaque téléchargement est une pièce jointe (`Content-Disposition: attachment`) jamais mise en cache (`Cache-Control: no-store`), au nom sans donnée personnelle, et laisse une entrée de journal (D-056).

| Route | Méthodes | Politique | Comportement |
|---|---|---|---|
| `/exports/liste.xlsx` | GET | office | Mêmes paramètres que `/suivi/` (sauf `page`, ignoré) : toute la liste filtrée, dans l'ordre de l'écran, avec ses colonnes et ses valeurs ; feuille « Suivi », dates JJ.MM.AAAA ; fichier `suivi-AAAA-MM-JJ.xlsx` ; filtre invalide ⇒ retour à `/suivi/` avec les mêmes paramètres, aucun fichier (US6-1, CA-8, D-053, D-054) |
| `/exports/liste.csv` | GET | office | Comme le tableur ; UTF-8 avec BOM, point-virgule, fins de ligne CRLF ; fichier `suivi-AAAA-MM-JJ.csv` (D-054) |
| `/interventions/<numéro>/rapport.pdf` | GET | office | Rapport d'intervention A4, à tout statut : entreprise, numéro, demandeur, lieu, description, heures par intervenant et par jour, matériel, compte rendu, photos visibles par le technicien et non retirées ; jamais de prix ni de facturation ; fichier `rapport-AAAA-NNNN.pdf` (US6-2, FR-049, D-055) |

La vue de suivi montre « Exporter en tableur (.xlsx) » et « Exporter en CSV » quand la liste est valide et non vide, avec le conseil de préférer le tableur pour Excel (D-054) ; la fiche de la demande montre « Rapport PDF ». Ce sont des liens ordinaires : le serveur demande le téléchargement ; si la session a pris fin, le lien mène à la connexion.

Tests négatifs exigés pour chaque route `office` et `direction` avec un compte technicien, et pour chaque route `field` avec un intervenant non affecté (CA-4).
