# Feature Specification: Géolocalisation et véhicules

**Feature Branch**: `f12-geolocalisation-vehicules` (lot F12 du programme complet ; dossier `specs/019-geolocalisation-vehicules/`)

**Created**: 2026-12-19

**Status**: Clarifiée le 19.12.2026 (quatre questions, D-310 à D-313). Rédigée en autonomie sur consigne de la session principale du 19.12.2026 (choix recommandés, consignés comme décisions « proposé (agent), à valider au premier usage » ; numéros réservés : D-310 à D-319, TM-075 à TM-079).

**Input**: Lot F12 du programme (`docs/plans/backlog.md`, section « F12 — Géolocalisation et véhicules ») : voir sur une carte où l'équipe travaille aujourd'hui ; gérer les véhicules et leurs échéances ; position des véhicules seulement si le client équipe ses véhicules de traceurs (D-109, besoin B-53). Rubrique « Géolocalisation » du menu final (maquette s1-16), avec un onglet « Véhicules » ; listes comme s1-16, tuiles et cartes comme s1-13. Fond de carte et conversion des adresses gratuits, sans clé ni compte, adaptés à la Suisse ; seules les adresses des lieux partent chez le fournisseur, jamais un nom. Réception des positions des traceurs construite mais désactivée, visible par la Direction seulement, pendant les heures de travail, gardée 30 jours ; jamais de localisation des téléphones. Ce qui attend JP : choix des traceurs avec le client (achat, abonnement), information écrite des employés et règlement (nLPD, OLT 3), secret du fournisseur sur le serveur ; en attendant, carte et véhicules sans position.

## Clarifications

### Session 2026-12-19

Consigne de la session principale du 19.12.2026 : l'agent applique l'option recommandée sans attendre de réponse. Chaque choix ci-dessous est consigné comme décision « proposé (agent), à valider au premier usage ».

- Q: Comment placer sur la carte un lieu en France voisine, puisque le répertoire accepte les NPA français à 5 chiffres ? → A: Par deux services publics gratuits, sans clé ni compte : le service suisse pour un NPA à 4 chiffres, le service français pour un NPA à 5 chiffres ; seule l'adresse part chez chacun ; des coordonnées hors du pays de l'adresse sont refusées (D-310).
- Q: Le secret du fournisseur posé sur le serveur suffit-il à activer la réception des positions ? → A: Non, deux clés : le secret sur le serveur (JP), puis l'activation par la Direction dans Fildeau, qui exige la date de l'information écrite des employés et la confirmation du règlement ; la Direction peut couper la réception à tout moment ; chaque activation et chaque coupure passent au journal (D-311).
- Q: Combien de jours avant une échéance de service ou d'expertise la Direction est-elle avertie ? → A: 30 jours pour les deux échéances, le même seuil que l'état « Échéance proche » de la liste ; une seconde alerte le lendemain de l'échéance si elle n'a pas été reportée (D-312).
- Q: La carte montre-t-elle seulement aujourd'hui, ou peut-on choisir un autre jour ? → A: Aujourd'hui seulement, avec un lien vers le planning pour les autres jours ; les positions ne concernent que la journée (D-313).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Voir où l'équipe travaille aujourd'hui (Priority: P1)

La Direction ou le Bureau ouvre la rubrique « Géolocalisation » : une carte montre chaque lieu prévu aujourd'hui (interventions et étapes de chantier que le planning montre ce jour-là), avec, à côté, la liste de ces lieux : adresse, heure ou journée, intervenants prévus, état. Toucher un lieu de la liste le montre sur la carte et mène à sa fiche.

**Why this priority**: c'est le but du lot (D-109) et le seul usage possible sans traceur : savoir d'un coup d'œil où sont les équipes, sans ouvrir le planning ligne par ligne.

**Independent Test**: avec les données fictives, deux interventions planifiées aujourd'hui à deux adresses suisses, une intervention en France voisine et une étape de chantier du jour donnent quatre lieux dans la liste et quatre repères sur la carte, chacun avec ses intervenants prévus ; une intervention planifiée demain et une intervention annulée n'apparaissent pas.

**Acceptance Scenarios**:

1. **Given** deux interventions planifiées aujourd'hui à deux adresses différentes, **When** la Direction ouvre « Géolocalisation », **Then** la liste montre les deux lieux, avec l'adresse, la plage horaire, les intervenants prévus et l'état, et la carte un repère pour chacun.
2. **Given** une étape de chantier qui occupe aujourd'hui au planning, avec deux intervenants de son équipe, **When** le Bureau ouvre la carte, **Then** le chantier figure comme lieu du jour, avec le nom du chantier, l'étape et les deux intervenants.
3. **Given** deux interventions du jour à la même adresse, **When** la carte s'affiche, **Then** un seul repère porte les deux, et la liste les montre toutes les deux.
4. **Given** un lieu du jour dont l'adresse n'a pas pu être placée, **When** la carte s'affiche, **Then** le lieu reste dans la liste avec la mention « Pas placé sur la carte », et rien d'autre n'est caché.
5. **Given** aucun lieu prévu aujourd'hui, **When** la page s'ouvre, **Then** elle le dit en une phrase et mène au planning ; aucun lieu n'est inventé.
6. **Given** un lieu de la liste, **When** l'utilisateur le touche, **Then** la carte montre son repère et un lien mène à la fiche de l'intervention ou du chantier.
7. **Given** une intervention du jour dans une commune française voisine (NPA à 5 chiffres), **When** la carte s'affiche, **Then** le lieu a son repère comme les lieux suisses.

---

### User Story 2 - Gérer les véhicules et leurs échéances (Priority: P1)

Le bureau ouvre « Véhicules » : la liste des véhicules de l'entreprise (nom, plaque, conducteur habituel, état de ses échéances), avec des tuiles qui comptent les véhicules et les échéances proches ou dépassées. Il ajoute un véhicule, corrige ses échéances de service et d'expertise après un passage au garage, ou le retire du parc.

**Why this priority**: D-109 : utile sans aucun appareil ni coût ; une expertise oubliée immobilise un véhicule et coûte une amende.

**Independent Test**: le bureau ajoute « Fourgon 1 », plaque fictive, conducteur habituel un technicien fictif, expertise dans 20 jours : la liste le montre avec « Échéance proche » ; il reporte l'expertise d'un an : l'état passe à « À jour » et le journal garde l'avant et l'après.

**Acceptance Scenarios**:

1. **Given** le bureau dans « Véhicules », **When** il ajoute un véhicule avec un nom, une plaque, un conducteur habituel et ses deux échéances, **Then** le véhicule apparaît dans la liste et le journal garde l'ajout.
2. **Given** un véhicule dont l'expertise tombe dans 30 jours ou moins, **When** la liste s'affiche, **Then** il porte « Échéance proche » avec la date, en mots et pas seulement en couleur, et la tuile des échéances proches le compte.
3. **Given** un véhicule dont le service est dépassé, **When** la liste s'affiche, **Then** il porte « Échéance dépassée » et la tuile des échéances dépassées le compte.
4. **Given** un véhicule plus utilisé, **When** le bureau le retire du parc, **Then** il quitte la liste et les tuiles, reste dans le journal et ne reçoit plus d'alerte ; rien n'est effacé ; il peut être remis au parc.
5. **Given** une plaque déjà portée par un véhicule du parc, **When** le bureau l'entre pour un autre véhicule, **Then** l'enregistrement est refusé avec un message clair ; la plaque d'un véhicule retiré du parc peut être reprise (en Suisse, la plaque suit son détenteur d'un véhicule à l'autre).
6. **Given** un conducteur habituel dont le compte est ensuite désactivé, **When** la liste s'affiche, **Then** le véhicule garde son nom, marqué « compte désactivé ».
7. **Given** le bureau dans la recherche de l'en-tête, **When** il tape une partie du nom ou de la plaque d'un véhicule, **Then** le véhicule figure dans un groupe « Véhicules » des résultats.

---

### User Story 3 - Être averti avant une échéance (Priority: P2)

La Direction reçoit une notification (cloche et appareils abonnés) 30 jours avant l'échéance de service ou d'expertise d'un véhicule, puis une seconde quand elle est dépassée sans avoir été reportée.

**Why this priority**: l'alerte évite l'oubli, mais la liste (US2) montre déjà les échéances ; l'alerte vient en second.

**Independent Test**: un véhicule fictif a son expertise dans 30 jours : la passe des notifications envoie une alerte à chaque compte de la Direction, une seule fois ; le lendemain de l'échéance, une seconde ; aucune au bureau ni aux techniciens.

**Acceptance Scenarios**:

1. **Given** une échéance dans 30 jours ou moins, **When** la passe des notifications tourne, **Then** chaque compte actif de la Direction reçoit une notification « Échéance proche » qui nomme le véhicule, l'échéance et sa date, et mène à la fiche du véhicule.
2. **Given** la même échéance, **When** la passe tourne de nouveau, **Then** aucune nouvelle notification n'est créée pour ce seuil.
3. **Given** une échéance dépassée et non reportée, **When** la passe tourne, **Then** une notification « Échéance dépassée » part une seule fois.
4. **Given** une échéance reportée après une alerte, **When** la nouvelle date approche à son tour, **Then** les alertes repartent pour la nouvelle date.
5. **Given** un véhicule retiré du parc, **When** son échéance approche, **Then** aucune alerte ne part.

---

### User Story 4 - Positions des véhicules, une fois les traceurs posés (Priority: P3)

Quand le client aura équipé ses véhicules de traceurs, que JP aura posé le secret du fournisseur sur le serveur et que la Direction aura activé la réception (après l'information écrite des employés), la Direction verra sur la carte du jour la dernière position du jour de chaque véhicule équipé, avec son heure. Jusque-là, la réception est construite mais coupée : aucune position n'est reçue, gardée ni montrée.

**Why this priority**: dépend de décisions de JP et du client (coût, information écrite des employés, règlement) ; le reste du lot est utile sans elle.

**Independent Test**: sans secret, puis avec le secret mais sans activation, un envoi de position de test est refusé et rien n'est gardé ; une fois la réception activée par la Direction en test, une position envoyée avec le bon secret pendant les heures de travail apparaît pour la Direction, jamais pour le Bureau ni un technicien, et disparaît après 30 jours ; après une coupure par la Direction, tout envoi est de nouveau refusé.

**Acceptance Scenarios**:

1. **Given** le secret du fournisseur absent du serveur (cas actuel), **When** un appareil envoie une position, **Then** elle est refusée, rien n'est gardé, et la carte n'a ni repère de véhicule ni mention de position ; la Direction ne peut pas activer la réception et voit pourquoi.
2. **Given** le secret posé mais la réception pas encore activée par la Direction, **When** un traceur envoie une position, **Then** elle est refusée et rien n'est gardé.
3. **Given** le secret posé, **When** la Direction active la réception, **Then** Fildeau exige la date de l'information écrite des employés et la confirmation du règlement, et le journal garde l'activation (qui, quand, date de l'information).
4. **Given** la réception activée et un véhicule du parc portant l'identifiant de son traceur, **When** le traceur envoie une position avec le bon secret pendant les heures de travail, **Then** la position est gardée et la Direction voit le véhicule sur la carte du jour, avec l'heure de la position.
5. **Given** la réception activée, **When** une position arrive hors des heures de travail, **Then** elle n'est pas gardée.
6. **Given** une position arrivée avec un secret faux, d'un traceur inconnu ou d'un véhicule retiré du parc, **When** elle est reçue, **Then** elle est refusée et rien n'est gardé.
7. **Given** la réception activée, **When** la Direction la coupe, **Then** tout envoi suivant est refusé, le journal garde la coupure, et les positions déjà gardées s'effacent à leurs 30 jours.
8. **Given** des positions de plus de 30 jours, **When** l'effacement de la nuit passe, **Then** elles sont effacées et leur nombre est noté au journal du serveur.
9. **Given** un compte du Bureau ou un technicien, **When** il ouvre une page du lot, **Then** il ne voit aucune position de véhicule ni le réglage de la réception, même la réception activée.

---

### User Story 5 - Le technicien n'a pas accès à la rubrique (Priority: P1)

Un technicien ne voit ni la rubrique « Géolocalisation » dans son menu, ni « Véhicules », et chaque adresse du lot lui répond « accès refusé » (403). Aucune page de Fildeau ne demande la position du téléphone.

**Why this priority**: protection des employés (nLPD, OLT 3) et règle des droits côté serveur ; un oubli serait une surveillance non annoncée.

**Independent Test**: un technicien fictif tente chaque adresse du lot (carte, données de la carte, véhicules, ajout, modification, retrait, remise au parc, activation et coupure de la réception) : 403 partout ; les réponses de Fildeau gardent l'interdiction de la localisation pour toutes les pages.

**Acceptance Scenarios**:

1. **Given** un technicien connecté, **When** il ouvre une page du lot, directement, **Then** il reçoit 403 et aucune donnée du lot.
2. **Given** un technicien connecté, **When** il ouvre le menu, **Then** la rubrique « Géolocalisation » n'y figure pas.
3. **Given** n'importe quel compte, **When** il utilise Fildeau, **Then** aucune page ne demande l'accès à la position de l'appareil, et le navigateur la refuse à toute page de Fildeau (réglage de sécurité actuel, gardé).

---

### User Story 6 - La rubrique au style des maquettes (Priority: P2)

La rubrique a sa ligne « Géolocalisation » dans le menu, avec l'icône de repère de la maquette s1-16, et « Véhicules » la sienne (D-866) ; la liste des véhicules a les lignes de la liste des employés de s1-16 ; les tuiles et la liste des lieux ont le style des tuiles et du bloc « Interventions du jour » de s1-13. Au téléphone, tout se lit sans défilement horizontal.

**Why this priority**: look quasi identique aux maquettes demandé par JP ; vient après les fonctions qu'il habille.

**Independent Test**: les planches côte à côte (maquette | Fildeau) de la rubrique, en ordinateur et en téléphone, montrent la même structure et le même style ; à 320 px de large, aucun élément ne dépasse, même avec des noms très longs.

**Acceptance Scenarios**:

1. **Given** un compte du bureau, **When** il ouvre le menu, **Then** « Géolocalisation » y figure à la place de la maquette s1-16, et la page « bientôt » actuelle est remplacée, à la même adresse.
2. **Given** la liste des véhicules, **When** elle s'affiche, **Then** chaque ligne suit la ligne d'employé de s1-16 : nom en gras, plaque et conducteur dessous, pastille d'état avec un mot, chevron.
3. **Given** un téléphone de 320 px de large et des noms de 30 caractères sans espace, **When** chaque page du lot s'affiche, **Then** rien ne dépasse et chaque bouton mesure au moins 44 px.
4. **Given** un lecteur d'écran, **When** il parcourt la carte du jour, **Then** la liste des lieux donne la même information que les repères de la carte.

---

### Edge Cases

- **Adresse introuvable, ambiguë ou fournisseur injoignable** : le lieu reste dans la liste, marqué « Pas placé sur la carte » ; la conversion est retentée plus tard, sans bloquer la page ; jamais d'adresse inventée ni de repère au hasard.
- **Coordonnées reçues hors du pays de l'adresse** (Suisse pour un NPA à 4 chiffres, France pour 5 chiffres) : refusées comme une conversion en échec.
- **Adresse modifiée** (immeuble corrigé) : la nouvelle adresse est convertie à son tour ; l'ancienne conversion ne sert plus à ce lieu.
- **Beaucoup de lieux** (une trentaine) : la carte cadre tous les repères ; la liste reste lisible ; la conversion des adresses nouvelles est bornée en nombre et en temps par ouverture, le reste se fait à l'ouverture suivante.
- **Fond de carte indisponible** : la liste du jour reste complète et utilisable ; la page dit que la carte ne s'affiche pas.
- **Feuille de style lente ou cadre qui change de taille** (vrai iPad, relecture R-110 du 22.12.2026 : la carte ne se dessinait que sur 52 px en haut de son cadre) : les styles de la carte sont dans l'en-tête de la page, et la carte recalcule sa taille chaque fois que son cadre change ; elle remplit toujours tout son cadre.
- **Navigateur sans scripts** : la liste du jour suffit ; aucune information n'existe seulement sur la carte.
- **Intervention annulée ou déplacée** après l'ouverture de la page : la page suivante (ou son rechargement) suit le planning du moment.
- **Intervention sur plusieurs jours** : elle est un lieu de chaque jour qu'elle couvre, comme au planning.
- **Étape de chantier sans intervenant pour aujourd'hui** : le chantier est un lieu du jour seulement si le planning le montre aujourd'hui sur la ligne d'au moins un intervenant de son équipe.
- **Échéance saisie déjà dépassée** : l'état est « Échéance dépassée » tout de suite, et seule l'alerte « dépassée » part, une fois.
- **Véhicule sans échéance saisie** : état « Aucune échéance saisie », aucune alerte.
- **Deux véhicules du parc, même traceur** : refusé à l'enregistrement.
- **Traceur qui envoie trop souvent ou un message trop gros** : refusé sans rien garder ; les autres pages de Fildeau restent disponibles.
- **Position datée du futur ou de plus de 30 jours** : ignorée, rien n'est gardé.
- **Positions d'un véhicule retiré du parc** : plus reçues ; celles déjà gardées s'effacent au bout de 30 jours, comme les autres.
- **Secret retiré du serveur alors que la réception est activée** : la réception est de fait coupée (tout envoi refusé) ; la Direction voit que le secret manque. Dans ce cas comme après une coupure par la Direction, les positions déjà gardées ne sont plus montrées ; elles s'effacent au bout de 30 jours, comme les autres.
- **Heures de l'entreprise non saisies** : heures de travail par défaut, du lundi au vendredi de 7 h à 19 h, jours fériés et fermetures exclus.

## Requirements *(mandatory)*

### Functional Requirements

**Rubrique et carte du jour**

- **FR-001**: Le système DOIT offrir, à la Direction et au Bureau, une rubrique « Géolocalisation » qui remplace la page « bientôt » actuelle, à la même adresse, et dont la première page est la carte d'aujourd'hui (aucun autre jour ; un lien mène au planning).
- **FR-002**: Les lieux du jour DOIVENT être exactement ce que le planning de l'équipe montre aujourd'hui : chaque intervention affectée à un intervenant dont le rendez-vous couvre aujourd'hui, dans un état du planning (jamais une annulée), et chaque étape de chantier que le planning place aujourd'hui sur la ligne d'au moins un intervenant de son équipe.
- **FR-003**: Chaque lieu DOIT figurer dans une liste à côté de la carte (au-dessous au téléphone), avec son adresse, sa plage horaire (ou « Journée » pour un chantier), le titre de l'intervention ou le chantier et l'étape, les intervenants prévus et son état en mots ; la liste suit l'ordre des heures.
- **FR-004**: Les lieux à la même adresse DOIVENT partager un repère ; chaque repère DOIT donner, au toucher, la liste de ses lieux.
- **FR-005**: Toucher un lieu de la liste DOIT montrer son repère sur la carte ; chaque lieu DOIT mener à la fiche de son intervention ou de son chantier.
- **FR-006**: Un lieu dont l'adresse n'est pas placée DOIT rester dans la liste, marqué « Pas placé sur la carte » ; aucun lieu ne DOIT être omis de la liste.
- **FR-007**: Une journée sans lieu prévu DOIT le dire en une phrase, avec un lien vers le planning.

**Fond de carte et conversion des adresses**

- **FR-008**: La carte DOIT être dessinée par une bibliothèque libre, à version fixée et servie par Fildeau lui-même (aucun script tiers), sur un fond de carte public, gratuit, sans clé ni compte, adapté à la Suisse et à la région de Genève ; la politique de sécurité du contenu n'est élargie qu'aux images de ce fond de carte, par une décision écrite. Le fond de carte ne DOIT recevoir que des demandes d'images (zone et niveau de zoom), sans adresse, nom ni adresse de page de Fildeau.
- **FR-009**: Les adresses DOIVENT être converties en coordonnées par le serveur, jamais par le navigateur, auprès d'un service public gratuit, sans clé ni compte : le service suisse pour un NPA à 4 chiffres, le service français pour un NPA à 5 chiffres ; les résultats sont gardés en cache : une adresse inchangée n'est convertie qu'une fois.
- **FR-010**: Seule l'adresse (rue, numéro, NPA, localité) DOIT partir chez le fournisseur de la conversion : jamais un nom de personne, de client, de chantier ou d'intervention, ni un identifiant de Fildeau.
- **FR-011**: La liste du jour NE DOIT PAS attendre la conversion des adresses ni le fond de carte. La conversion DOIT être bornée en nombre d'adresses et en temps par ouverture de la carte (valeurs fixées au plan) ; un échec (adresse introuvable, réponse ambiguë ou hors du pays de l'adresse, fournisseur injoignable ou lent) DOIT être retenté plus tard, après un délai fixé au plan.
- **FR-012**: La position du téléphone ou de l'ordinateur de l'utilisateur NE DOIT JAMAIS être demandée ni utilisée par aucune page de Fildeau ; l'interdiction actuelle de la localisation, envoyée à chaque page, DOIT rester.

**Véhicules et échéances**

- **FR-013**: Le Bureau et la Direction DOIVENT pouvoir lister, ajouter, modifier, retirer du parc et remettre au parc les véhicules : nom, plaque, conducteur habituel (un compte actif, facultatif), prochaine échéance de service, prochaine échéance d'expertise (facultatives), identifiant du traceur (facultatif, montré et modifiable par la Direction seulement).
- **FR-014**: Une plaque et un identifiant de traceur DOIVENT être uniques parmi les véhicules du parc (la plaque d'un véhicule retiré peut être reprise) ; la plaque suit le format suisse (code du canton, puis numéro), enregistrée en majuscules.
- **FR-015**: Chaque véhicule DOIT porter un état d'échéances, en mots : « Échéance dépassée », « Échéance proche » (30 jours ou moins), « À jour » ou « Aucune échéance saisie » ; la liste DOIT montrer chaque échéance saisie avec sa date, la plus proche d'abord, et « Sans conducteur » quand personne n'est noté (D-866).
- **FR-016**: La page « Véhicules » DOIT montrer des tuiles : nombre de véhicules du parc, échéances proches, échéances dépassées.
- **FR-017**: Retirer un véhicule du parc NE DOIT RIEN effacer : il quitte la liste, les tuiles et les alertes, et reste au journal ; il peut être remis au parc. La fiche d'un véhicule retiré garde « Modifier » ; « Remettre au parc » y est un bouton ordinaire, confirmé, pas rouge ; une remise refusée parce que sa plaque (ou son traceur, pour la Direction) est reprise par un véhicule du parc porte le lien vers la case à corriger (recette R54-3, D-660).
- **FR-018**: Chaque ajout, modification, retrait et remise au parc DOIT passer au journal, avec l'avant et l'après des champs changés.
- **FR-019**: La recherche de l'en-tête DOIT trouver, pour le Bureau et la Direction seulement, un véhicule du parc par son nom ou sa plaque, dans un groupe « Véhicules ».

**Notifications des échéances**

- **FR-020**: Le système DOIT notifier chaque compte actif de la Direction (cloche et appareils abonnés) quand une échéance d'un véhicule du parc est à 30 jours ou moins, puis quand elle est dépassée, une seule fois par seuil et par date d'échéance.
- **FR-021**: Une échéance reportée DOIT relancer les alertes pour sa nouvelle date ; un véhicule retiré du parc NE DOIT recevoir aucune alerte.
- **FR-022**: Le texte d'une notification DOIT nommer le véhicule (nom et plaque), l'échéance et sa date, et mener à la fiche du véhicule ; aucun autre rôle ne la reçoit.

**Positions des traceurs (construites, désactivées)**

- **FR-023**: Le système DOIT offrir une réception des positions des traceurs de véhicule, dans un format ouvert et documenté, protégée par un secret du fournisseur gardé sur le serveur, hors du dépôt.
- **FR-024**: La réception DOIT rester coupée (tout envoi refusé, rien n'est gardé) tant que les deux clés ne sont pas réunies : le secret du fournisseur posé sur le serveur, et l'activation par la Direction dans Fildeau. L'activation n'est possible qu'avec le secret posé, et exige la date de l'information écrite des employés et la confirmation du règlement ; la Direction DOIT pouvoir couper la réception à tout moment ; chaque activation et chaque coupure passent au journal (qui, quand, date de l'information).
- **FR-025**: Une position DOIT être gardée seulement si elle vient d'un traceur connu d'un véhicule du parc, avec le bon secret, mesurée pendant les heures de travail de l'entreprise (plages du matin et de l'après-midi des jours ouverts saisies dans les Paramètres, hors jours fériés et fermetures de l'entreprise ; à défaut d'heures saisies, du lundi au vendredi de 7 h à 19 h) ; sinon elle est refusée ou ignorée, sans rien garder.
- **FR-026**: Seule la Direction DOIT voir les positions et le réglage de la réception : sur la carte du jour, la dernière position du jour de chaque véhicule équipé, avec son heure ; aucun autre rôle ne voit de position, ni dans les pages ni dans les réponses du serveur.
- **FR-027**: Les positions DOIVENT être effacées automatiquement après 30 jours, chaque nuit, avec leur nombre au journal du serveur.
- **FR-028**: La réception DOIT refuser un envoi trop gros ou trop fréquent d'un même traceur, sans gêner les autres pages de Fildeau.

**Droits**

- **FR-029**: Chaque page du lot DOIT être refusée (403) à un technicien (la réception des traceurs, qui n'est pas une page, répond 404 à tout envoi sans le bon secret, FR-024), contrôlée par le serveur ; le menu d'un technicien NE DOIT PAS montrer la rubrique.
- **FR-030**: Les tests DOIVENT couvrir, pour chaque adresse du lot, chaque rôle (Direction, Bureau, technicien, personne non connectée), y compris les refus.

**Look, accessibilité et téléphone**

- **FR-031**: La rubrique DOIT reprendre le style des maquettes : entrée du menu et icône de s1-16 ; « Véhicules » a sa propre entrée de menu, juste après, avec une camionnette, et un lien relie la carte et la liste dans les deux sens (D-866, retour du client : ce n'est plus un onglet) ; lignes de la liste des véhicules comme celles des employés de s1-16, tuiles et liste des lieux comme les tuiles et le bloc « Interventions du jour » de s1-13.
- **FR-032**: Chaque page du lot DOIT s'utiliser au téléphone sans défilement horizontal à 320 px, avec des cibles d'au moins 44 px, et rester rapide en « 4G lente » (D-042).
- **FR-033**: Les états DOIVENT être dits en mots, jamais par la couleur seule ; la carte DOIT avoir un équivalent textuel complet (la liste des lieux), lisible par un lecteur d'écran.

**Journal, conservation et exploitation**

- **FR-034**: Chaque nouvelle donnée DOIT avoir une durée de conservation écrite, appliquée par l'effacement de la nuit : positions 30 jours ; adresses converties effacées après 13 mois sans servir à aucun lieu (aucun nom) ; véhicules, traces de leurs alertes et réglage de la réception gardés, jamais effacés (B-77). Les sauvegardes chiffrées de la nuit, faites après l'effacement, gardent ces données jusqu'à leur rotation (12 mois au plus) et ne servent qu'à une restauration ; une position restaurée de plus de 30 jours n'est jamais montrée et s'efface la nuit suivante.
- **FR-035**: Le runbook DOIT décrire l'activation des positions (secret du fournisseur, identifiants des traceurs, activation par la Direction, essai, retour à l'état coupé), le changement du secret, les points que l'information écrite des employés doit couvrir (données gardées et but, heures, durées dans la base et dans les sauvegardes, qui les voit, droit d'accès) et ce qui attend JP ; aucune étape n'est faite sur le serveur réel dans ce lot sans cet accord.
- **FR-036**: Les données fictives de démonstration DOIVENT comprendre des véhicules et des lieux du jour (dont un en France voisine), pour les parcours et la préproduction ; aucune donnée réelle.

### Key Entities

- **Lieu du jour** : un endroit où l'équipe travaille aujourd'hui, calculé à chaque ouverture depuis le planning (intervention ou étape de chantier) ; jamais enregistré. Porte une adresse, une plage horaire, un titre, les intervenants prévus et un état.
- **Adresse convertie** : une adresse (texte normalisé, sans nom), son pays (déduit du NPA) et ses coordonnées, ou l'échec de sa conversion avec la date du prochain essai, et la date de son dernier usage ; partagée par tous les lieux à cette adresse.
- **Véhicule** : nom, plaque, conducteur habituel (compte), échéances de service et d'expertise, identifiant du traceur, au parc ou retiré ; jamais effacé.
- **Alerte d'échéance** : le fait qu'une alerte a été envoyée pour un véhicule, une échéance, une date et un seuil (proche ou dépassée) ; empêche les doublons.
- **Position** : un véhicule, l'heure de la mesure, des coordonnées (et, si le traceur les donne, vitesse et cap) ; gardée 30 jours.
- **Réglage de la réception** : activée ou coupée par la Direction (qui, quand, date de l'information écrite des employés, règlement confirmé) ; n'a d'effet qu'avec le secret du fournisseur posé sur le serveur.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Sur une journée fictive de 20 lieux à des adresses existantes (dont une en France voisine), 100 % des lieux figurent dans la liste et 100 % ont leur repère sur la carte dès la première ouverture.
- **SC-002**: Une adresse inchangée n'est convertie qu'une seule fois, quel que soit le nombre d'ouvertures de la carte.
- **SC-003**: Aucune demande envoyée à un fournisseur de la conversion ne contient autre chose qu'une adresse (contrôlé par les tests sur chaque demande).
- **SC-004**: Réception coupée (secret absent, ou réception non activée par la Direction, ou coupée) : 0 position gardée et 0 position montrée, quel que soit l'envoi reçu.
- **SC-005**: Réception activée en test : 100 % des positions valides reçues pendant les heures de travail sont montrées à la Direction, 0 au Bureau et aux techniciens, et 100 % sont effacées après 30 jours.
- **SC-006**: Un technicien reçoit 403 sur 100 % des pages du lot.
- **SC-007**: Chaque échéance donne au plus une alerte « proche » et une alerte « dépassée » par date, et seulement à la Direction.
- **SC-008**: Le bureau ajoute un véhicule avec ses échéances en moins d'une minute.
- **SC-009**: À 320 px de large, aucune page du lot ne défile horizontalement, avec des noms de 30 caractères sans espace ; aucun défaut grave d'accessibilité aux contrôles automatiques.
- **SC-010**: En « 4G lente », la liste du jour est lisible avant que le fond de carte ait fini de s'afficher.

## Assumptions

- Le fond de carte et la conversion des adresses viennent de services publics gratuits, sans clé ni compte, de préférence suisses (D-109), et du service public français pour les adresses françaises (D-310) ; le choix exact, ses conditions d'utilisation et la mention de la source sont arrêtés au plan. Si un choix demandait un compte ou un coût, il irait à « Pour JP » et le lot serait construit sans lui.
- Les lieux viennent du planning existant (interventions avec leurs intervenants, étapes de chantier du lot F5 avec leur équipe) ; leur adresse est celle du lieu ou de l'immeuble déjà saisi au répertoire (NPA à 4 chiffres en Suisse, 5 en France).
- Les heures de travail sont celles des Paramètres de l'entreprise (horaires) ; les jours fériés sont ceux déjà connus de Fildeau.
- Les notifications passent par la cloche et les appareils abonnés existants (spec 004), dans la passe régulière des notifications.
- L'effacement des positions et des adresses converties se fait dans l'effacement de la nuit existant (avant la sauvegarde), par le crochet de la nouvelle application.
- Le format des positions est un format ouvert répandu chez les traceurs du marché, choisi au plan ; le choix final des traceurs revient à JP et au client.
- Le tableau de bord ne change pas : aucun bloc ni tuile de véhicules, pour rester identique à la maquette s1-13 ; les échéances arrivent par les notifications et l'onglet « Véhicules ».
- Hors du lot : suivi des téléphones, carte d'un autre jour que le jour même, trajets ou historique de parcours, optimisation des tournées, kilométrage, carburant, réservation de véhicule, accès des techniciens à la carte.

## Dependencies

- Lots livrés : planning (002), notifications (004), chantiers (F5, spec 011), employés (F4, spec 010), recherche globale (F8, spec 016), look « Noir Premium ».
- Ce qui attend JP (activation seulement) : traceurs choisis avec le client (achat et abonnement) et leur fournisseur, qui reçoit les positions avant Fildeau (sous-traitant au sens de la nLPD : contrat, pays et durée de conservation de ses données) ; information écrite des employés et règlement (nLPD, OLT 3) ; secret du fournisseur posé sur le serveur ; format du fournisseur s'il ne parle pas OsmAnd ; contact éventuel dans le User-Agent de la conversion ; puis l'activation par la Direction dans Fildeau.
