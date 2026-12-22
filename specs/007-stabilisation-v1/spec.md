# Feature Specification: Stabilisation de la V1

**Feature Branch**: `t1-stabilisation` (lot T1 du programme complet ; dossier `specs/007-stabilisation-v1/`)

**Created**: 2026-12-18

**Status**: Construite sur la branche du lot. Ce qui reste après la fusion est listé dans « Suites ».

**Input**: Lot T1 du programme (`docs/plans/backlog.md`, section « T1 — Stabilisation de la V1 ») : « retirer les limites connues de la V1 et prendre les retours du premier usage (D-113) ; poser l'accueil au téléphone (D-119) ».

Contexte : la V1 tourne sur le dev partagé depuis le 13.12.2026. Ses limites connues sont notées dans `docs/plans/current.md` et les décisions D-059, D-061, D-065, D-067 et D-113 : une photo de 12 Mpx met 95 s à partir en « 4G lente » (D-061) ; une photo HEIC qui arrive au serveur est refusée (D-038) ; « À poursuivre » n'a qu'un motif court, sans les précisions demandées par le client ([F160], [F162]) ; les pages refusent `HEAD` (405) ; un logo absent du disque s'affiche comme une image cassée ; pas d'icône d'onglet ; le journal n'a pas d'index par objet ; rien ne limite le nombre de plages d'heures d'une personne sur un jour ; le logo est décodé hors du tour de décodage des photos ; le service `db` n'a pas de limite de mémoire. Aucun retour du premier usage n'est arrivé : depuis le 18.12.2026, le client ne teste pas de version intermédiaire (consigne de JP).

Décisions : D-150 à D-159 (`docs/project/decisions.md`), à valider au premier usage.

## Clarifications

### Session 2026-12-18

Consigne de JP du 18.12.2026 : l'agent applique l'option recommandée sans attendre de réponse. Chaque choix ci-dessous est à revoir au premier usage.

- Q: Jusqu'où réduire la photo dans le téléphone ? → A: Comme le serveur aujourd'hui : 2048 points au plus sur le grand côté, en JPEG, orientation appliquée, sans métadonnées. Le serveur garde sa réduction : la photo enregistrée a la même taille qu'avant (D-038). Si le fichier dépasse 700 Ko (1 Mo d'abord prévu, abaissé après la mesure du pire cas pour garder de la marge sous 15 s), la qualité baisse par paliers jusqu'à tenir le budget d'envoi (D-150).
- Q: Que fait le téléphone s'il ne sait pas lire la photo ? → A: Il envoie l'original, comme aujourd'hui : le serveur la réduit, ou la refuse avec son message habituel. La préparation ne bloque jamais un envoi.
- Q: Comment une photo HEIC de l'iPhone passe-t-elle ? → A: Le téléphone la lit (Safari décode le HEIC) et l'envoie en JPEG. Le serveur n'apprend pas le HEIC : aucune bibliothèque système de plus (D-038).
- Q: Quels motifs précis pour « Accès impossible » ? → A: Occupant absent, Clé non disponible, Accès refusé, Autre raison (D-113) ; le commentaire est facultatif, sauf pour « Autre raison ».
- Q: La photo de « À poursuivre » est-elle réservée à « Pièce manquante » ? → A: Non : facultative pour chaque motif (la pièce à commander, la porte fermée…). Elle rejoint les photos de l'intervention et reste attachée au motif (D-151).
- Q: Que répond `HEAD` ? → A: La même chose que `GET`, sans le contenu. Exception : les exports (tableur, CSV, rapport PDF) répondent 405 à `HEAD`, pour ne pas produire ni journaliser un fichier que personne ne reçoit (D-152).
- Q: Combien de plages d'heures par personne et par jour ? → A: 48 au plus, toutes interventions confondues (une toutes les demi-heures en moyenne) ; les plages retirées ne comptent pas (D-156).
- Q: Quelle limite de mémoire pour la base ? → A: 1 Go (`mem_limit: 1g`) : la base en utilise une petite partie ; la limite protège l'application et Caddy d'un excès de la base (D-158).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Envoyer une photo vite, même sur un réseau faible (Priority: P1)

Le technicien choisit une photo (appareil photo ou galerie). Avant l'envoi, son téléphone la réduit à la taille que le serveur garde. La photo part en quelques secondes, même en « 4G lente », et une photo HEIC d'iPhone est acceptée.

**Why this priority**: 95 s pour une photo en « 4G lente » (D-061), c'est un technicien qui attend devant la porte ; les photos sont dans chaque rapport.

**Independent Test**: dans un navigateur de téléphone réglé en « 4G lente », choisir une photo de 12 Mpx (9 Mo, pire cas) et l'envoyer : la confirmation arrive en moins de 15 s ; le fichier reçu est un JPEG de 2048 points au plus.

**Acceptance Scenarios**:

1. **Given** une photo de 12 Mpx choisie dans la galerie, **When** le technicien l'envoie en « 4G lente », **Then** « Photo ajoutée. » s'affiche moins de 15 s après le choix de la photo, et la photo enregistrée mesure 2048 points au plus sur son grand côté, comme avant.
2. **Given** une photo dans un format que le téléphone sait afficher mais que le serveur refuse (HEIC sur iPhone ; en essai automatique, un format que le navigateur d'essai lit et que le serveur refuse), **When** le technicien l'envoie, **Then** elle part en JPEG et elle est acceptée.
3. **Given** une photo que le téléphone ne sait pas lire, **When** le technicien l'envoie, **Then** l'original part ; le serveur le réduit ou le refuse avec son message habituel, comme aujourd'hui.
4. **Given** la préparation en cours, **When** le technicien regarde l'écran, **Then** « Préparation des photos… » s'affiche et le bouton d'envoi attend la fin de la préparation.
5. **Given** une photo avec une position GPS, **When** elle part, **Then** la position ne quitte pas le téléphone (le serveur l'enlevait déjà).

---

### User Story 2 - Dire précisément pourquoi il faut revenir (Priority: P1)

Le technicien met une intervention « À poursuivre ». Pour « Pièce manquante », il décrit la pièce et peut joindre une photo [F160]. Pour « Accès impossible », il choisit pourquoi (occupant absent, clé non disponible, accès refusé, autre raison) et peut ajouter un commentaire [F162]. Le bureau lit ce motif dans « À reprogrammer », sur la fiche et au journal.

**Why this priority**: le bureau commande la pièce ou rappelle l'occupant sans téléphoner au technicien ; c'est la demande du client pour « À poursuivre » ([F156] à [F162]).

**Independent Test**: au téléphone, « À poursuivre » sans description de pièce est refusé ; avec une description et une photo, l'intervention passe « À poursuivre » et le bureau voit « Pièce manquante : … » et la photo dans « À reprogrammer ».

**Acceptance Scenarios**:

1. **Given** « Pièce manquante » sans description, **When** le technicien envoie, **Then** rien n'est enregistré et « Décrivez la pièce manquante. » s'affiche sous le champ.
2. **Given** « Pièce manquante », une description et une photo, **When** il envoie, **Then** l'intervention passe « À poursuivre », la photo rejoint les photos de l'intervention et « À reprogrammer » montre « Pièce manquante : <description> » avec un lien vers la photo.
3. **Given** « Accès impossible » sans raison précise, **When** il envoie, **Then** rien n'est enregistré et « Choisissez pourquoi l'accès est impossible. » s'affiche.
4. **Given** « Accès impossible » et « Clé non disponible », sans commentaire, **When** il envoie, **Then** l'intervention passe « À poursuivre » ; le bureau lit « Accès impossible (clé non disponible) ».
5. **Given** « Accès impossible » et « Autre raison » sans commentaire, **When** il envoie, **Then** rien n'est enregistré et « Précisez pourquoi l'accès est impossible. » s'affiche.
6. **Given** un envoi qui contourne le formulaire (requête fabriquée), **When** une règle manque, **Then** le serveur refuse de la même façon et rien n'est enregistré.
7. **Given** un ancien motif « Accès impossible » sans raison précise (avant ce lot), **When** le bureau l'affiche, **Then** il lit « Accès impossible » et le commentaire, comme avant.

---

### User Story 3 - Des pages correctes pour les outils et les navigateurs (Priority: P2)

Un outil de surveillance, un aperçu de lien ou un navigateur qui demande `HEAD` reçoit la même réponse que pour `GET`, sans contenu. L'onglet du navigateur montre l'icône de Fildeau. Si le fichier du logo manque sur le disque, le nom de l'entreprise s'affiche à sa place.

**Why this priority**: ce sont des défauts relevés par la QA de la V1 (T110) ; invisibles au quotidien, mais une image cassée en tête de chaque page fait mauvaise impression.

**Independent Test**: `HEAD /connexion/` et `HEAD /healthz` répondent 200 sans contenu ; un logo dont le fichier a disparu laisse le nom de l'entreprise en tête des pages.

**Acceptance Scenarios**:

1. **Given** une personne non connectée, **When** elle demande `HEAD /connexion/` ou `HEAD /healthz`, **Then** la réponse est 200, avec les mêmes en-têtes que `GET` et aucun contenu.
2. **Given** une personne connectée, **When** elle demande `HEAD` sur une page, **Then** le statut est celui de `GET` (200, 302, 403 ou 404) et la réponse n'a aucun contenu.
3. **Given** un export (tableur, CSV, rapport PDF), **When** `HEAD` est demandé, **Then** 405 avec `Allow: GET` ; aucun fichier n'est produit, rien n'est journalisé.
4. **Given** un logo enregistré dont le fichier manque, **When** une page s'affiche, **Then** le nom de l'entreprise remplace le logo ; « Réglages » dit que le fichier est introuvable et propose d'en envoyer un nouveau.
5. **Given** n'importe quelle page, la connexion comprise, **When** elle s'ouvre, **Then** l'onglet montre l'icône de Fildeau (la goutte), jamais le logo de l'entreprise (D-029).

---

### User Story 4 - Un serveur et des données bornés (Priority: P2)

Le journal d'une intervention s'ouvre vite même quand le journal grossit ; une personne ne peut pas avoir plus de 48 plages d'heures sur un jour ; le logo du rapport ne se décode plus en même temps qu'une photo ; la base de données a sa limite de mémoire.

**Why this priority**: limites relevées par les revues de la V1 (B1, B4, D-065, revue de L4) ; elles protègent le serveur partagé par tous.

**Independent Test**: tests du plafond (bureau et terrain), du tour de décodage du logo, de la migration et de la configuration de Compose.

**Acceptance Scenarios**:

1. **Given** une personne avec 48 plages d'heures actives le même jour, **When** quelqu'un en saisit une 49e (terrain ou bureau), **Then** rien n'est enregistré et le message le dit.
2. **Given** une plage corrigée par le bureau, **When** la personne a déjà 48 plages ce jour-là, **Then** la correction passe (elle remplace une plage, elle n'en ajoute pas).
3. **Given** un décodage de photo en cours, **When** un rapport PDF a besoin du logo, **Then** le logo attend son tour ; après 30 s d'attente, le rapport sort sans logo, avec un avertissement dans les journaux techniques.
4. **Given** le journal d'une intervention, **When** il s'affiche, **Then** la base lit l'index par objet (vérifié par le plan de la requête).
5. **Given** la configuration de production, **When** Compose la lit, **Then** le service `db` a `mem_limit: 1g`.

---

### User Story 5 - L'accueil au téléphone (Priority: P3)

Sur un téléphone, l'accueil montre les chiffres du jour, un « Accès rapide » vers les rubriques permises au rôle, « Mes interventions du jour », « Nouvelle intervention » pour le bureau, « Ajouter des photos » quand une intervention est en cours, et, pour le bureau, les « Dernières activités ». Sur grand écran, le tableau de bord du bureau reste celui de la maquette de référence (D-119).

**Why this priority**: l'accueil est le premier écran du téléphone ; mais il dépend de la refonte des écrans du téléphone par le lot look (partie C2) : il vient en dernier.

**Independent Test**: au téléphone, l'accueil d'un compte du bureau montre ces blocs ; celui d'un technicien ne montre ni « Nouvelle intervention », ni rubrique du bureau, ni activité du bureau (tests négatifs).

**Acceptance Scenarios**:

1. **Given** un compte du bureau au téléphone, **When** il ouvre l'accueil, **Then** il voit les chiffres du jour (interventions du jour, dont urgentes ; à planifier), l'« Accès rapide » de ses rubriques, « Nouvelle intervention » et les dernières activités du bureau (demande reçue, intervention terminée, mise « À poursuivre »…).
2. **Given** un technicien au téléphone, **When** il ouvre l'accueil, **Then** il voit ses chiffres, ses interventions du jour et l'« Accès rapide » de ses rubriques ; jamais « Nouvelle intervention », « À facturer », « Suivi », « Répertoire » ni une activité du bureau.
3. **Given** une intervention « En cours » où la personne intervient, **When** elle ouvre l'accueil, **Then** « Ajouter des photos » mène aux photos de cette intervention.
4. **Given** un écran large, **When** le bureau ouvre l'accueil, **Then** il voit le tableau de bord de la maquette de référence, inchangé.

---

### Edge Cases

- Navigateur sans JavaScript, ou trop ancien (pas de lecture d'image, pas de remplacement de fichier) : l'original part, comme en V1.
- Photo déjà petite (2048 points ou moins, JPEG, 700 Ko au plus) : elle part telle quelle, sans perte de qualité.
- PNG avec transparence : fond blanc, comme sur le serveur.
- Photo de 48 Mpx : lue et réduite par le téléphone ; s'il n'y arrive pas (mémoire), l'original part et le serveur fait comme aujourd'hui (D-065).
- Dix photos à la fois : préparées l'une après l'autre ; le bouton attend la dernière.
- Formulaire modifié à la main pour envoyer une photo non réduite : le serveur contrôle et réduit comme avant (rien ne dépend du téléphone).
- « À poursuivre » renvoyé après une réponse perdue : jeton d'envoi, rien n'est enregistré deux fois (D-040), photo comprise.
- Intervention close entre l'ouverture et l'envoi de « À poursuivre » : refus habituel, la photo n'est pas décodée (D-065).
- Serveur occupé (un décodage à la fois) au moment de « À poursuivre » avec photo : message habituel, rien n'est enregistré, le motif saisi reste à l'écran.
- Motif d'accès choisi puis motif changé pour « Pièce manquante » : le motif d'accès est ignoré.
- Nouvel « À poursuivre » sans photo sur une intervention reprogrammée : l'ancienne photo reste parmi les photos, elle n'est plus liée au motif.
- Ancienne version en service pendant la mise en ligne (D-071) : elle ignore les nouvelles colonnes ; aucune contrainte nouvelle ne refuse ce qu'elle écrit.
- `HEAD` sur une adresse inconnue : 404 sans contenu ; `HEAD` d'une personne non connectée sur une page protégée : 302 vers la connexion, comme `GET`.
- `HEAD` sur une pièce jointe ou le logo : en-têtes du fichier, aucun contenu ; le fichier n'est pas lu.
- Logo retiré pendant qu'une page s'affiche : le nom s'affiche.
- 48 plages atteintes par des saisies sur plusieurs interventions : la 49e est refusée sur n'importe laquelle.

## Requirements *(mandatory)*

### Functional Requirements

**Photos (US1)**

- **FR-001**: Avant l'envoi, chaque photo choisie DOIT être lue et réduite par le téléphone : 2048 points au plus sur le grand côté, en JPEG de qualité 82 %, orientation appliquée, fond blanc sous une transparence, sans métadonnées.
- **FR-002**: Si le fichier réduit dépasse 700 Ko, le téléphone DOIT le refaire avec une qualité plus basse (paliers de 72, 62, 52 et 42 %) et garder le premier qui tient en 700 Ko, sinon le plus petit.
- **FR-003**: Une photo qui ne gagne rien à être réduite (JPEG de 2048 points au plus et de 700 Ko au plus) DOIT partir telle quelle.
- **FR-004**: Si le téléphone ne sait pas lire ou réduire une photo, l'original DOIT partir, sans message d'erreur de la préparation ; le serveur décide comme aujourd'hui.
- **FR-005**: Pendant la préparation, l'écran DOIT dire « Préparation des photos… » et le bouton d'envoi DOIT rester inactif jusqu'à la fin ; l'avancement de l'envoi (pourcentage) reste affiché.
- **FR-006**: Le serveur DOIT garder tous ses contrôles et sa réduction (D-038, D-065) pour chaque photo reçue, réduite ou non par le téléphone.
- **FR-007**: Les mêmes règles DOIVENT s'appliquer à la photo facultative de « À poursuivre ».

**« À poursuivre » (US2)**

- **FR-010**: « Pièce manquante » DOIT exiger une description (1 000 caractères au plus), refusée vide par le serveur.
- **FR-011**: « Accès impossible » DOIT exiger une raison parmi « Occupant absent », « Clé non disponible », « Accès refusé » et « Autre raison » ; le commentaire est facultatif, sauf pour « Autre raison ».
- **FR-012**: « Autre » DOIT toujours exiger une précision (V1).
- **FR-013**: Une photo facultative DOIT pouvoir accompagner « À poursuivre », pour chaque motif : elle suit le parcours des photos (FR-006), rejoint les photos de l'intervention (visible du bureau et des intervenants affectés) et reste liée au motif.
- **FR-014**: Ces règles DOIVENT être vérifiées par le serveur, formulaire contourné compris ; un refus n'enregistre rien (ni statut, ni motif, ni photo).
- **FR-015**: Le motif DOIT se lire en clair au bureau (« À reprogrammer », fiche, « Planifier ») et au terrain (fiche) : « Pièce manquante : … », « Accès impossible (clé non disponible) : … », avec un lien vers la photo liée s'il y en a une et qu'elle est visible.
- **FR-016**: Chaque changement (motif, raison d'accès, précision, photo liée) DOIT être journalisé.
- **FR-017**: La raison d'accès DOIT être ignorée pour un autre motif ; un nouvel « À poursuivre » sans photo DOIT délier l'ancienne photo, qui reste parmi les photos.
- **FR-018**: Les données existantes DOIVENT rester lisibles : un ancien « Accès impossible » sans raison s'affiche comme avant.

**Pages et fichiers (US3)**

- **FR-020**: Toute adresse DOIT répondre à `HEAD` comme à `GET` (statut, en-têtes), sans contenu ; `/connexion/` et `/healthz` répondent 200.
- **FR-021**: Les exports (tableur, CSV, rapport PDF) DOIVENT répondre 405 à `HEAD`, sans produire ni journaliser de fichier.
- **FR-022**: Un logo enregistré dont le fichier manque DOIT laisser place au nom de l'entreprise, en tête des pages ; « Réglages » DOIT le signaler.
- **FR-023**: Chaque page DOIT déclarer une icône d'onglet (la goutte de Fildeau), servie comme fichier statique, sans changer la politique de sécurité du contenu.

**Bornes (US4)**

- **FR-030**: Le serveur DOIT refuser une 49e plage d'heures active pour une personne et un jour, au terrain comme au bureau ; une correction qui remplace une plage reste permise.
- **FR-031**: Le journal DOIT avoir un index par objet (type, identifiant, date), créé par une migration compatible avec la version en service (D-071).
- **FR-032**: Le décodage du logo pour le rapport PDF DOIT prendre le même tour que les photos (un décodage à la fois dans le conteneur, D-065) ; serveur occupé : rapport sans logo, avertissement technique, nouvel essai au rapport suivant.
- **FR-033**: Le service `db` de la production DOIT avoir une limite de mémoire (1 Go).

**Accueil au téléphone (US5)**

- **FR-040**: Sur un téléphone, l'accueil DOIT montrer, dans la structure de la maquette de l'accueil du téléphone (s1-07) : les chiffres du jour, l'« Accès rapide » vers les seules rubriques permises au rôle, « Mes interventions du jour » pour qui intervient, « Ajouter des photos » si une intervention où la personne intervient est « En cours ». Lot L4b (relecture de l'iPhone du groupe 2, R-138, décision 10 de la passe mobile) : la tuile de la géolocalisation s'appelle « Carte » (« Géo-localisation » s'y coupait en deux) ; le menu garde « Géolocalisation », comme la maquette.
- **FR-041**: Pour le bureau seulement : « Nouvelle intervention » et « Dernières activités » (dix derniers événements des interventions : demande reçue, planifiée, démarrée, terminée, mise « À poursuivre », facturée…), sans données de facturation pour qui n'est pas du bureau. Lot L4b (R-137) : une demande créée avec son rendez-vous (« Demande reçue » puis « Intervention planifiée » par la même personne dans la même minute) fait une seule carte, « Reçue et planifiée » ; la liste garde ses dix cartes quand il y a de quoi.
- **FR-042**: Un technicien NE DOIT voir ni rubrique, ni bouton, ni activité du bureau ; contrôlé côté serveur (les blocs ne sont pas produits), tests négatifs.
- **FR-043**: Sur grand écran, le tableau de bord du bureau DOIT rester celui de la maquette de référence (s1-13).
- **FR-044** (lot L4b, relecture du vrai iPad à 820 px du groupe 2, décision 13 de la passe tablette, TAB-G6, D-527) : De 768 à 1023 px, l'accueil du bureau et de la Direction DOIT montrer sous les chiffres, sur deux colonnes de même hauteur, « Interventions urgentes » et « Interventions du jour » avec les lignes du tableau de bord (44 px au doigt, « Voir tout ») ; puis « Nouvelle intervention », l'« Accès rapide » sans case vide (cinq tuiles par rangée, six dès onze) et « Dernières activités ». Au téléphone, l'accueil reste celui de s1-07 ; dès 1024 px, le tableau de bord (FR-043) (R-112 : aucune urgence ni intervention du jour n'était nommée, et les raccourcis laissaient un trou de deux cases).
- **FR-045** (recette finale, look-c n° 4 et 5 ; décisions 27 et 30, N-G5) : « Voir tout » des « Interventions urgentes » (tableau de bord, accueil du téléphone et de la tablette) DOIT ouvrir le suivi des urgentes, `/suivi/?priorite=urgent`, et plus la liste des demandes. « Interventions du jour » DOIT montrer d'abord celles qui restent à faire ou sont en cours, puis celles dont la visite du jour est finie (terminées, à poursuivre), chacune dans l'ordre des rendez-vous : à 16 h, les cinq du matin, finies, ne remplissent plus le bloc.
- **FR-046** (recette finale, look-c n° 7 ; N-G6, décision 30) : dans « Échéances chantiers », une étape DOIT s'écrire « nom du chantier – étape » sans le mot « Chantier » (il reste lu par le lecteur d'écran et dans l'infobulle, avec le texte entier) ; quand la place manque, le nom du chantier, avec son tiret, est coupé d'abord, l'étape seulement ensuite. Le casque est au milieu de sa rangée et « En retard » ne touche pas le bas de la sienne. Une ligne des « Interventions urgentes » DOIT écrire la rue d'abord, puis le début du travail.
- **FR-047** (recette finale, look-c n° 17 ; T-A17) : dans « Ma semaine » du technicien et du sous-traitant, 12 px DOIVENT séparer le nom du jour de sa carte (4 px avant).
- **FR-048** (recette finale, look-c n° 15 ; A-F15) : chaque ligne des « Dernières activités » de l'accueil du bureau au téléphone DOIT porter la flèche des rangées qui s'ouvrent, à droite.
- **FR-049** (recette finale, look-c n° 11 ; décision 30) : au bureau, chaque bloc du tableau de bord
  DOIT montrer deux lignes de plus quand l'écran a la hauteur : quatre urgentes et cinq échéances dès
  55rem de haut (la colonne de droite suit la hauteur du planning) ; sept interventions du jour, cinq
  chantiers en cours et cinq documents récents dès 61rem (le planning leur cède leur hauteur). La page
  tient toujours sur l'écran (D-138) ; « Voir tout » des urgentes paraît s'il y en a plus que de lignes
  montrées ; au téléphone, à la tablette et sur un écran plus bas, les blocs gardent leur nombre (D-207).
- **FR-050** (recette finale, look-c n° 13 et 14 ; N-G4, T-A23, D-598) : une chose DOIT garder un seul
  dessin : « À facturer » le document coché du tableau de bord du bureau, aussi au téléphone et à la
  tablette ; le compte rendu la plume (menu, page, carte du rapport) ; le planning du technicien le
  calendrier de l'onglet « Planning » (menu, tuile « Mon planning », titres « Mon planning » et
  « Ma semaine »).
- **FR-051** (recette finale, look-c, retouches 4 et 7) : un mot d'en-tête ou de repère DOIT rester
  entier : « Équipes / Ouvriers », en-tête de la colonne des noms du planning du tableau de bord,
  passe sur deux lignes quand la colonne est trop étroite pour la police (il était coupé en
  « Équipes / Ouvrie » à 1180, 1280 et 1440 px ; la rangée des jours a déjà deux lignes, sa
  hauteur ne change pas) ; au mois du téléphone, l'offre à rendre n'est plus que son icône (le mot
  « Offre » touchait « Fermé » de la case voisine), la phrase de la case la nommant aux lecteurs
  d'écran (« offre à rendre »).

### Key Entities *(include if feature involves data)*

- **Intervention** : gagne la raison d'accès de « À poursuivre » (vide, ou une des quatre raisons) et la photo liée au motif (facultative) ; motif et précision existants inchangés.
- **Pièce jointe (photo)** : la photo de « À poursuivre » est une photo de l'intervention comme les autres (même stockage, mêmes droits, même retrait).
- **Plage d'heures** : nombre de plages actives par personne et par jour borné à 48.
- **Entrée de journal** : index par objet.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Une photo de 12 Mpx de 9 Mo (pire cas de la mesure de L6) part et est confirmée en moins de 15 s en « 4G lente » (750 kbit/s montant, 150 ms), choix de la photo compris (95 s avant ce lot).
- **SC-002**: Une photo dans un format que le téléphone lit mais que le serveur refuse est acceptée après sa réduction dans le téléphone ; sur iPhone, c'est le cas du HEIC (à confirmer sur un vrai iPhone à la recette, lot R).
- **SC-003**: Chaque règle des motifs (description de la pièce, raison d'accès, précision de « Autre » et de « Autre raison ») est refusée par le serveur quand elle manque, dans le formulaire et hors formulaire (tests).
- **SC-004**: `HEAD` répond 200 sur `/connexion/` et `/healthz`, et le statut de `GET` ailleurs, sans contenu ; 405 sur les exports (tests).
- **SC-005**: L'accueil d'un technicien au téléphone ne montre aucune rubrique ni activité du bureau (tests négatifs).
- **SC-006**: Aucune régression : toute la suite et tous les parcours E2E passent ; la photo enregistrée garde la taille d'avant (2048 points au plus, JPEG).
- **SC-007**: Les migrations sont compatibles avec la version en service (contrôle de la CI) et le harnais CA-10 passe.

## Assumptions

- La photo réduite est prête avant l'envoi : le téléphone la prépare dès qu'elle est choisie (quelques dixièmes de seconde par photo sur un téléphone récent).
- Le navigateur lit les photos que son système sait afficher : HEIC sur iPhone et Mac, JPEG, PNG et WebP partout. Rien n'est envoyé ailleurs qu'au serveur de Fildeau ; la politique de sécurité du contenu ne change pas (lecture par `data:`, déjà permise pour les images).
- La qualité d'une photo exceptionnellement détaillée peut baisser un peu pour tenir le budget d'envoi ; sa taille en points ne change pas (D-150).
- La photo facultative de « À poursuivre » est une seule photo ; elle suit les plafonds et le tour de décodage des photos (D-065).
- La limite de 1 Go de la base s'applique quand le service `db` est recréé : après l'étape `files`, hors des heures de travail (D-071, runbook).
- Les retours du premier usage (T092) s'ajouteront au lot suivant qui touche l'écran concerné : il n'y en a aucun à ce jour.

## Suites

État au 18.12.2026, à la livraison de la PR du lot :

- **US1 à US4** : construites et vérifiées (tests, 35 parcours E2E en local) ; SC-001 mesuré : 7,0 s en « 4G lente » pour la photo de 12 Mpx (95 s avant), préparation comprise.
- **US5, accueil au téléphone (D-119)** : faite après la fusion de C2 par le lot F1 (T027 de la spécification 003, PR suivant la PR 32, 18.12.2026), dans la structure des maquettes s1-07 (technicien) et s1-17 (bureau) : FR-040 à FR-043 et SC-005 couverts par `tests/interventions/test_home_phone.py` (tests négatifs du technicien compris) et `tests/e2e/test_home_phone.py` ; tableau de bord du grand écran inchangé. Les notifications du technicien parmi les activités viendront avec F2 (D-119).
- **Limite de mémoire de la base (D-158)** : en service seulement après l'étape `files` et la recréation de `db`, hors des heures de travail (`docs/plans/current.md`, section T1, et runbook).
- **SC-002 sur un vrai iPhone** : photo HEIC de la galerie et de l'appareil photo, à essayer à la recette (lot R) ; en E2E, une image BMP (lue par Chromium, refusée par le serveur) tient lieu de HEIC.
- **Retours du premier usage (T092)** : aucun à ce jour.
- **Repéré hors du lot** : « Nouvel occupant » n'affiche pas l'occupant actuel (variable `current` de la vue masquée par celle du gabarit de base) ; à corriger dans le gabarit de base (look) ou la vue.
