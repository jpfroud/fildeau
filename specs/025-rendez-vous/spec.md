# Spécification : rendez-vous simples dans l'agenda et échéance d'une offre

**Branche** : `s025-rendez-vous` (depuis `l4b-planning`, commit 9fb3b2e ; reprend b326fd2)

**Créée** : 22.12.2026

**Statut** : brouillon

**Entrée** : rangs 6 et 20 du plan des manques de la recette finale (demandes C5 et D30 du client).
Rang 6 : noter un simple rendez-vous dans l'agenda, sans client ni bon (une visite, une séance, un
passage à l'atelier ou au dépôt), visible au planning, sur l'accueil et sur le planning de la
personne, compté dans la disponibilité, jamais « à facturer », notifié comme une affectation.
Rang 20 : un rendez-vous « Offre à rendre » paraît dans « Échéances chantiers » du tableau de bord.

Aujourd'hui, le planning ne connaît que deux sortes d'intervention, « Dépannage » et « Entretien »,
avec un client, un lieu et une description obligatoires : pour noter une séance ou un passage à
l'atelier, le bureau doit créer un faux dépannage, puis le classer « Non facturable ». « Échéances
chantiers » ne montre que des fins d'étapes.

Mots employés : un **rendez-vous simple** est ce que cette spécification ajoute ; le **rendez-vous
d'une intervention** est la date et l'heure d'une intervention (spécification 002). La liste
« Rendez-vous » de la page du jour montre les deux. À l'écran, on écrit « Rendez-vous » et « Nouveau
rendez-vous », jamais « Événement » (D-523).

## Clarifications

### Session 2026-12-22

- Q: Quel mot l'écran emploie-t-il pour la chose notée : « Rendez-vous » ou « Événement » ? → A:
  « Rendez-vous » (« Nouveau rendez-vous », « Retirer le rendez-vous »), le mot du client dans ses
  messages ; la liste « Rendez-vous » du jour réunit déjà tout ce qui est prévu ce jour-là (D-523).
- Q: Qui peut noter, modifier ou retirer un rendez-vous simple ? → A: le bureau et la Direction
  seulement, comme la planification d'une intervention ; le technicien voit les siens et en est
  averti, mais n'en note aucun, même pour lui (D-524).
- Q: Une « Offre à rendre » occupe-t-elle des personnes ? → A: non : c'est une échéance, un seul
  jour, sans moment, sans heures et sans personne ; elle paraît dans « Échéances chantiers », en tête
  de la liste du jour et sur la case du mois, n'occupe ni ne notifie personne, et aucun technicien
  ne la voit (D-525).
- Q: Comment le mois montre-t-il un rendez-vous simple et une offre ? → A: un rendez-vous compte ses
  personnes comme prises, comme une intervention (repère plein au bureau, chiffre plein au
  téléphone ; légende « Repère plein : en intervention ou en rendez-vous ») ; une offre écrit
  « Offre » sur la case de son jour, au bureau et au téléphone, sans compter personne (D-526).

### Session 2026-12-22 (relecture de la session principale)

- Q: Qui peut-on ajouter à un rendez-vous ? → A: toutes les personnes actives, celles du terrain
  d'abord, puis le bureau et la Direction : la visite la plus courante est celle du patron, qui va
  voir un chantier avant de faire une offre. Une personne sans ligne au planning en a une les
  semaines où elle a un rendez-vous, comme pour une intervention, et le voit sur son accueil. Les
  sous-traitants ne sont jamais proposés (D-528).

## Scénarios et essais *(obligatoire)*

### Histoire 1 — Noter un rendez-vous simple (priorité P1)

Au bureau, une personne note en une fois une visite chez un fournisseur, une séance d'équipe ou un
passage au dépôt : un titre, une sorte, le jour ou les jours, le moment ou les heures, les personnes,
et si besoin un lieu et une note. Le rendez-vous paraît aussitôt au planning de chaque personne.

**Pourquoi cette priorité** : c'est la demande C5 ; sans elle, le planning ment (la personne paraît
libre) ou se remplit de faux dépannages.

**Essai indépendant** : noter « Séance sécurité », mardi de 10:00 à 11:30, pour deux personnes ; la
semaine montre une barre sur la ligne de chacune, le mois les compte ce jour-là, le jour liste le
rendez-vous à 10:00.

**Scénarios d'acceptation** :

1. **Étant donné** le bureau sur la semaine du planning, **quand** il choisit « Nouveau rendez-vous »,
   remplit le titre, la sorte, le jour, les heures et deux personnes, puis enregistre, **alors** la
   semaine montre une barre sur la ligne de chacune, avec la sorte, le titre et l'heure, sans numéro
   d'intervention, sans client, sans prix et sans « À facturer ».
2. **Étant donné** un passage à l'atelier du lundi au mercredi, toute la journée, **quand** il est
   enregistré, **alors** la barre couvre les trois jours et écrit « du lundi … au mercredi … ».
3. **Étant donné** la page d'un jour (ou une case du mois), **quand** le bureau choisit « Nouveau
   rendez-vous », **alors** ce jour est déjà rempli ; depuis le planning d'une personne, cette
   personne est déjà cochée.
4. **Étant donné** un titre vide, un dernier jour avant le premier ou une heure de fin avant celle du
   début, **quand** le bureau enregistre, **alors** chaque erreur est dite en français à côté de son
   champ et rien n'est enregistré.
5. **Étant donné** une personne absente ce jour-là ou déjà prise à cette heure, **quand** le bureau
   enregistre, **alors** une alerte dit ce qu'elle a déjà ce jour-là (comme « Planifier » une
   intervention), sans l'empêcher d'être ajoutée.
6. **Étant donné** la Direction, qui n'a pas de ligne au planning, **quand** le bureau la met sur une
   visite de chantier jeudi, **alors** elle a une ligne dans la semaine de jeudi (et seulement
   celle-là), avec la barre de la visite, et son accueil montre la visite.

---

### Histoire 2 — La personne voit ses rendez-vous et en est avertie (priorité P1)

Le technicien trouve ses rendez-vous sur son accueil et dans sa semaine, et reçoit une notification
quand on l'ajoute, quand le rendez-vous change de jour ou d'heure, et quand il est retiré.

**Pourquoi cette priorité** : un rendez-vous que la personne ne voit pas ne sert à rien ; la demande
dit « notification comme une affectation ».

**Essai indépendant** : noter un rendez-vous pour un technicien demain ; il reçoit « Rendez-vous »
avec le titre, le jour et l'heure ; son accueil le montre dans « À venir », puis dans
« Aujourd'hui » le jour venu.

**Scénarios d'acceptation** :

1. **Étant donné** un rendez-vous noté pour un technicien, **quand** il est enregistré, **alors** le
   technicien reçoit une notification (cloche, et sur son téléphone s'il les a activées) avec le
   titre, le jour et l'heure.
2. **Étant donné** ce rendez-vous déplacé à un autre jour, **quand** il est enregistré, **alors** le
   technicien reçoit « Rendez-vous déplacé » ; retiré, ou le technicien ôté de la liste : « Rendez-vous
   retiré ».
3. **Étant donné** le jour du rendez-vous, **quand** le technicien ouvre son accueil, **alors**
   « Aujourd'hui » le montre à son heure, parmi ses interventions, avec la sorte, le titre, le lieu et
   la note, sans « Démarrer » ni rapport.
4. **Étant donné** un rendez-vous où il ne figure pas, **quand** le technicien en ouvre l'adresse,
   **alors** la réponse est un refus (403) et aucune de ses pages ne le montre.

---

### Histoire 3 — Une disponibilité honnête (priorité P2)

« Qui est disponible » (page du jour, envoi d'une urgence, planification d'une intervention) tient
compte des rendez-vous simples : une personne en rendez-vous n'est jamais « Disponible » pendant ce
temps.

**Pourquoi cette priorité** : le planning sert à décider qui envoyer ; une urgence envoyée à
quelqu'un qui est en séance coûte du temps.

**Essai indépendant** : un technicien a une séance de 10:00 à 11:30 ; la page du jour écrit « En
rendez-vous 10:00–11:30 » à son nom et ses plages libres ne couvrent plus ce moment.

**Scénarios d'acceptation** :

1. **Étant donné** une séance de 10:00 à 11:30, **quand** le bureau ouvre le jour, **alors** la
   personne est « En rendez-vous 10:00–11:30 » et n'est « Disponible » qu'en dehors.
2. **Étant donné** un rendez-vous d'une journée, **quand** le bureau envoie une urgence ce jour-là,
   **alors** la journée de la personne dit « En rendez-vous » et elle n'est pas proposée comme
   disponible.
3. **Étant donné** le mois au téléphone, **quand** un jour a un rendez-vous, **alors** ses personnes
   sont comptées dans le chiffre plein (D-521), et la phrase lue du jour dit « en rendez-vous : … ».

---

### Histoire 4 — L'échéance d'une offre sur le tableau de bord (priorité P2)

La Direction note « Offre à rendre » au jour où l'offre doit partir ; ce jour-là et avant, la ligne
paraît dans « Échéances chantiers », mêlée aux fins d'étapes, et la rangée devient rouge « En retard »
si le jour passe sans que l'offre soit marquée rendue.

**Pourquoi cette priorité** : c'est la demande D30 ; elle est petite, mais l'offre oubliée coûte un
chantier.

**Essai indépendant** : noter « Offre à rendre : rénovation de l'immeuble Exemple » pour vendredi ;
le tableau de bord la montre dans « Échéances chantiers » avec la date ; après « Rendue », elle en
sort.

**Scénarios d'acceptation** :

1. **Étant donné** une offre à rendre vendredi et deux étapes de chantier, **quand** la Direction
   ouvre le tableau de bord, **alors** les trois lignes sont rangées par date, en retard d'abord, trois
   au plus (D-207 ; cinq sur un écran assez haut, décision 30), l'offre écrite « Offre à rendre –
   titre » avec sa date.
2. **Étant donné** une offre dont le jour est passé, **quand** elle n'est pas marquée rendue,
   **alors** sa ligne est rouge avec « En retard » écrit, comme une étape en retard.
3. **Étant donné** la fiche d'une offre, **quand** le bureau la marque « Rendue », **alors** elle
   quitte « Échéances chantiers » ; la fiche garde la date et l'auteur, et « Pas encore rendue »
   annule le geste.

---

### Histoire 5 — Modifier et retirer (priorité P2)

Le bureau corrige un rendez-vous (heure, personnes, lieu) ou le retire ; rien ne s'efface du
journal.

**Essai indépendant** : changer l'heure d'une séance ; la barre se déplace, les personnes reçoivent
« Rendez-vous déplacé » ; la retirer après confirmation : elle quitte toutes les vues.

**Scénarios d'acceptation** :

1. **Étant donné** la fiche d'un rendez-vous, **quand** le bureau change l'heure et enregistre,
   **alors** toutes les vues suivent et le journal garde l'ancien et le nouveau moment.
2. **Étant donné** deux personnes du bureau sur le même rendez-vous, **quand** la seconde enregistre
   une version dépassée, **alors** son enregistrement est refusé avec un message, rien n'est écrasé.
3. **Étant donné** « Retirer le rendez-vous », **quand** le bureau confirme, **alors** il quitte le
   planning, l'accueil, la disponibilité et « Échéances chantiers », et reste au journal.

### Cas limites

- Rendez-vous sur un jour fermé (jour férié, fermeture) : enregistré, le formulaire le signale.
- Rendez-vous sur plusieurs semaines ou par-dessus un week-end : chaque semaine montre sa part et
  ses jours (R-12 de la relecture sur iPhone).
- Deux rendez-vous ou un rendez-vous et une intervention en même temps pour la même personne :
  tous deux montrés ; le formulaire l'a signalé.
- Sorte changée en « Offre à rendre » : ses personnes sont ôtées et reçoivent « Rendez-vous retiré » ;
  l'inverse demande au moins une personne (D-525).
- Personne désactivée : plus proposée, plus notifiée ; ses rendez-vous passés restent. Une personne
  active qui n'intervient plus sur le terrain reste proposée, dans le groupe du bureau (D-528 ;
  D-529, session principale, 22.12.2026, relecture de f4 n° 16 : la phrase disait « plus
  proposée » et contredisait D-528).
- Rendez-vous passé : modifiable par le bureau, sans notification.
- Titre ou lieu très longs, mot de 30 lettres, balises : écrits tels quels, coupés à la ligne, sans
  barre de défilement horizontale, jamais interprétés.
- Rendez-vous retiré, puis adresse de sa fiche ouverte : page « n'existe plus » pour le bureau, 403
  pour un technicien qui n'y figurait pas.

## Exigences *(obligatoire)*

### Exigences fonctionnelles

**Noter**

- **FR-001** : Le bureau et la Direction DOIVENT pouvoir noter un rendez-vous simple : titre
  (obligatoire, 120 caractères au plus), sorte (« Visite », « Séance », « Atelier ou dépôt »,
  « Offre à rendre », « Autre »), premier jour, dernier jour (le premier par défaut), moment
  (« Matin », « Après-midi », « Journée ») ou heures précises de début et de fin, personnes, lieu
  (texte libre facultatif, 200 caractères au plus) et note (facultative, 1 000 caractères au plus).
  Une « Offre à rendre » n'a qu'un jour, sans moment ni heures (D-525). Un technicien ne note aucun
  rendez-vous, même pour lui (D-524).
- **FR-002** : « Nouveau rendez-vous » DOIT paraître sur la rangée de la date de la semaine, du
  mois, du jour et du planning d'une personne, avec « Nouvelle intervention » sous 1024 px (look-c,
  retouches 1 et 2 ; spécification 002, FR-038) ; venu d'un jour, ce jour est rempli ; venu du
  planning d'une personne, elle est cochée.
- **FR-003** : Les personnes proposées DOIVENT être toutes les personnes actives : celles du terrain
  d'abord, puis le bureau et la Direction, chaque groupe par nom ; jamais un sous-traitant (D-528).
  Une personne absente ou déjà prise (absence, intervention, autre rendez-vous) est signalée par
  une alerte après l'enregistrement, comme pour planifier une intervention, jamais refusée.
- **FR-003a** : Une personne sans ligne au planning (bureau, Direction) DOIT en avoir une dans
  chaque semaine où elle a un rendez-vous, comme une personne affectée à une intervention, et
  seulement ces semaines-là ; son accueil DOIT montrer ses rendez-vous à venir (D-528).
- **FR-004** : Un rendez-vous DOIT avoir au moins une personne ; une « Offre à rendre » n'en a
  aucune : elle n'occupe et ne notifie personne (D-525).
- **FR-005** : Les erreurs DOIVENT être dites en français à côté de leur champ ; rien n'est
  enregistré tant qu'il en reste une.

**Montrer**

- **FR-006** : La semaine (planning du bureau, bloc du tableau de bord, planning d'une personne,
  semaine du technicien) DOIT montrer chaque rendez-vous par une barre sur la ligne de chacune de
  ses personnes, sur ses jours et son moment, avec la sorte, le titre, les jours et l'heure, et un
  lien vers sa fiche. La barre se distingue de celles des interventions, des étapes et des absences
  par sa forme (son icône), pas seulement par sa couleur (D-521). Une « Offre à rendre », sans
  personne, n'a pas de barre (D-525).
- **FR-007** : Le mois DOIT compter les personnes d'un rendez-vous parmi les personnes prises ce
  jour-là (chiffre plein au téléphone, repère plein au bureau, D-521 ; légende « Repère plein : en
  intervention ou en rendez-vous ») ; la phrase lue du jour dit « en rendez-vous : » suivi des noms.
  Une « Offre à rendre » écrit « Offre » sur la case de son jour, au bureau et au téléphone, sans
  compter personne (D-526).
- **FR-008** : La page du jour DOIT lister le rendez-vous dans « Rendez-vous », dans l'ordre de la
  spécification 002 (FR-007, D-522), avec son moment, sa sorte, son titre, son lieu et ses
  personnes ; une « Offre à rendre » y paraît en tête, sans heure (D-525).
- **FR-009** : « Qui est disponible » (jour, envoi d'une urgence, planification d'une intervention)
  DOIT écrire « En rendez-vous » suivi du moment ou des heures pour la personne, et ses plages libres
  DOIVENT exclure ce moment ; elle n'est jamais « Disponible » pendant un rendez-vous. Une « Offre à
  rendre » n'y compte jamais (D-525).
- **FR-010** : L'accueil du technicien DOIT montrer ses rendez-vous dans « Aujourd'hui » et « À
  venir », avec la sorte, le titre, le moment, le lieu et la note, sans « Démarrer » ni rapport ; un
  rendez-vous n'entre jamais dans « Pas encore terminées » ; une « Offre à rendre » n'y paraît jamais.
  L'accueil du bureau et de la Direction DOIT montrer, à qui y figure, ses rendez-vous d'aujourd'hui
  et des jours qui suivent (FR-003a) : au tableau de bord, « Mes rendez-vous » dans la colonne de
  droite sous « Échéances chantiers », seulement s'il y en a, jamais au-dessus des quatre tuiles
  (s1-13 prime ; look-c, retouche 3) ; les deux cartes s'y partagent la place laissée par les
  urgentes, chacune avec son titre et au moins une ligne, la suite défilant dans la carte ; sur un
  écran bas (1280 × 720), le planning et la colonne grandissent juste assez (56 px). Au téléphone
  et à la tablette, après les tuiles.
- **FR-011** : La fiche d'un rendez-vous DOIT montrer sa sorte, son titre, ses jours et son moment,
  ses personnes, son lieu et sa note ; au bureau, les gestes « Modifier » et « Retirer le
  rendez-vous », et pour une offre « Rendue » ou « Pas encore rendue ».

**Offre à rendre**

- **FR-012** : Une « Offre à rendre » ni rendue ni retirée DOIT paraître dans « Échéances
  chantiers » du tableau de bord (spécification 011, FR-051) à sa date, mêlée aux
  fins d'étapes : en retard d'abord, puis par date, trois lignes au plus (D-207 ; cinq sur un écran
  assez haut, décision 30), écrite « Offre à
  rendre – titre », avec son icône et un lien vers sa fiche ; passée, la ligne est rouge et « En
  retard » est écrit.
- **FR-013** : Le bureau et la Direction DOIVENT pouvoir marquer une offre « Rendue » et annuler ce
  geste ; rendue, elle quitte « Échéances chantiers » ; la fiche garde la date et l'auteur.

**Modifier et retirer**

- **FR-014** : Le bureau et la Direction DOIVENT pouvoir modifier et retirer un rendez-vous ; le
  retrait demande une confirmation, ôte le rendez-vous de toutes les vues et le garde au journal.
- **FR-015** : Un enregistrement fait sur une version dépassée DOIT être refusé avec un message ;
  rien n'est écrasé.

**Avertir**

- **FR-016** : Chaque personne ajoutée à un rendez-vous à venir DOIT recevoir une notification
  « Rendez-vous » (cloche, et téléphone si elle les a activées), comme une affectation ; un
  changement de jour, d'heure ou de lieu envoie « Rendez-vous déplacé » (le lieu : D-600, session
  principale, 22.12.2026, relecture de f4 n° 17 ; la cloche dit le nouveau lieu), un retrait (du
  rendez-vous ou de la liste) « Rendez-vous retiré » ; un titre seul changé ne notifie personne. La notification dit le titre, le jour et le moment, jamais un prix ; la cloche garde le titre et le lieu tels que la personne les connaissait à l'envoi : « Rendez-vous déplacé » dit le nouveau jour et moment, ou « nouveau lieu », et la personne ôtée garde l'ancien titre et l'ancien lieu, jamais les nouveaux, sans lien (D-625, recette du 22.12.2026) ;
  un rendez-vous passé ne notifie plus ; une « Offre à rendre » ne notifie personne (D-525).

**Droits et confidentialité**

- **FR-017** : Un technicien NE DOIT voir que les rendez-vous où il figure (fiche, accueil, sa
  semaine), jamais une « Offre à rendre » ; toute autre fiche de rendez-vous, et toute création,
  modification, retrait ou « Rendue » lui sont refusés (403, D-524) ; aucune liste ne lui montre les
  rendez-vous des autres.
- **FR-018** : Un sous-traitant NE DOIT avoir accès à aucune adresse de rendez-vous (403, liste
  fermée inchangée) et n'est jamais proposé comme personne ; un compte de sous-traitant envoyé à la
  main dans le formulaire est refusé (D-528).
- **FR-019** : Aucune page, notification ni liste de rendez-vous NE DOIT montrer de prix, de
  facturation, de statut « À facturer » ni de nom de régie, pour aucun rôle ; un rendez-vous n'entre
  dans aucune liste de facturation, aucun compteur « À planifier » ni aucune feuille d'heures.
- **FR-020** : La création, la modification, le retrait et « Rendue » DOIVENT être écrits au journal
  avec leur auteur.

**Écrans**

- **FR-021** : Le formulaire, la fiche et les barres DOIVENT tenir de 320 à 1 440 px sans barre de
  défilement horizontale, avec des cibles de 44 px au téléphone et les mots longs coupés, au style
  des pages du planning (plan commun du bureau).
- **FR-022** : Un titre, un lieu ou une note piégés (balises, très longs) DOIVENT s'écrire tels
  quels, jamais interprétés.

### Entités clés

- **Rendez-vous simple** : titre, sorte, premier et dernier jour, moment ou heures, lieu et note
  facultatifs, personnes ; pour une offre, un seul jour, ni moment ni personne (D-525), et la date
  et l'auteur de « Rendue » ; retrait (date,
  auteur) ; version pour refuser un enregistrement dépassé. Jamais de client, de lieu du répertoire,
  de bon ni de prix.
- **Personne d'un rendez-vous** : une personne active du personnel (terrain, bureau ou Direction),
  jamais un sous-traitant ; reçoit ses notifications, a une ligne au planning les semaines de ses
  rendez-vous et les voit sur son accueil.

## Critères de réussite *(obligatoire)*

### Résultats mesurables

- **SC-001** : Depuis le planning, le bureau note un rendez-vous pour deux personnes en moins d'une
  minute, en un seul écran.
- **SC-002** : Dans les essais, un rendez-vous paraît au bon jour et au bon moment pour chacune de
  ses personnes sur les neuf vues concernées (semaine, bloc du tableau de bord, mois, jour, planning
  d'une personne, semaine et accueil du technicien, accueil du bureau, envoi d'une urgence).
- **SC-003** : Aucun prix, aucune facturation, aucun « À facturer » ni nom de régie sur aucune page
  ni notification de rendez-vous, pour aucun rôle ; 403 pour un technicien sur le rendez-vous d'un
  autre et pour un sous-traitant sur toute adresse de rendez-vous (essais négatifs sur chaque
  adresse, en lecture et en écriture).
- **SC-004** : À 320, 390, 440, 820, 1 180, 1 280 et 1 440 px, avec le pire cas fixe de texte,
  aucune barre de défilement horizontale et des cibles de 44 px au téléphone.
- **SC-005** : Une offre à rendre paraît dans « Échéances chantiers » le jour même de son
  enregistrement et en sort dès « Rendue ».
- **SC-006** : Chaque personne reçoit sa notification au moment de l'enregistrement, comme pour une
  affectation.

## Hypothèses

- Les personnes d'un rendez-vous sont les personnes actives du personnel, terrain, bureau et
  Direction (D-528) ; Fildeau ne tient pas tout l'agenda du bureau : seulement ses rendez-vous
  notés ici.
- Pas de rendez-vous qui se répète (chaque semaine) dans cette spécification.
- Le lieu est un texte libre, sans lien vers le répertoire ni itinéraire.
- Un rendez-vous ne crée ni heures ni facture ; les heures restent saisies comme aujourd'hui.
- La validité des devis de bexio viendra plus tard (plan des manques, rang 20).
- La pastille de présence de la liste des employés (D-181) reste celle des interventions.
- Le planning, l'ordre du jour (D-522), les chiffres du mois au téléphone (D-521) et les jours des
  barres (R-12) sont ceux de `l4b-planning` ; « Nouvelle intervention » est celle de L4a
  (spécification 023), réunie avec L4b dans le groupe 3.
