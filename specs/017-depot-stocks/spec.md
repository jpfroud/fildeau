# Feature Specification: Dépôt et stocks

**Feature Branch**: `f9-depot-stocks` (lot F9 du programme complet ; dossier `specs/017-depot-stocks/`)

**Created**: 2026-12-19

**Status**: Clarifiée le 19.12.2026 (cinq questions, D-290 à D-294). Rédigée en autonomie sur consigne de la session principale du 19.12.2026 (choix recommandés, consignés comme décisions « proposé (agent), à valider au premier usage »). Amendée le 19.12.2026 après la fusion du lot F8 (documents et recherche) : « Dépôt » après « Documents » au menu et à l'accès rapide, groupe « Dépôt » de la recherche globale (FR-031).

**Input**: Lot F9 du programme (`docs/plans/backlog.md`, section « F9 — Dépôt / stocks ») : savoir ce qui sort du dépôt, sans commandes ni prix (D-106). Familles et articles (unité, quantité, seuil, emplacement) ; « J'ai pris » sur le téléphone, avec la ligne de matériel ajoutée à l'intervention ou au chantier ; notification à la Direction à chaque prise (désactivable) et sous le seuil ; entrées et inventaires avec journal ; stock négatif signalé. Besoin B-56 de la discovery : le client a demandé « Dépôt / gestion des stocks » en dernier [F240], et pas de gestion des commandes dans l'application [F118].

Contexte : aujourd'hui, rien dans Fildeau ne dit ce qu'il reste au dépôt ni qui a pris quoi. Le technicien écrit à la main le matériel utilisé sur l'intervention (écran « Matériel » de la V1 : quantité, unité, libellé, jamais de prix). Les chantiers (F5) n'ont pas de lignes de matériel. Les notifications existent depuis F2 (spécification 004). Décisions de ce lot : D-290 à D-299 (`docs/project/decisions.md`) ; menaces : TM-065 à TM-069.

Vocabulaire : « dépôt » = l'endroit où l'entreprise garde son matériel ; « article » = une sorte de matériel suivie au dépôt (par exemple « Joint 40 mm ») ; « famille » = un groupe d'articles (par exemple « Raccords ») ; « stock » = la quantité d'un article au dépôt ; « seuil d'alerte » = la quantité à partir de laquelle il faut racheter ; « prise » = ce qu'une personne signale avoir pris au dépôt (« J'ai pris ») ; « entrée » = du matériel qui arrive au dépôt (livraison, retour) ; « inventaire » = le compte réel d'un article, qui remplace le stock affiché ; « mouvement » = le stock de départ, et toute prise, annulation, entrée ou inventaire ; « bureau » = les comptes Direction et Bureau ; « terrain » = les comptes qui vont sur le terrain (techniciens, et personnes du bureau qui interviennent).

## Clarifications

### Session 2026-12-19

Consigne de la session principale du 19.12.2026 : l'agent applique l'option recommandée sans attendre de réponse. Chaque choix ci-dessous est consigné comme décision « proposé (agent), à valider au premier usage ».

- Q: Que voit une personne du terrain quand elle choisit l'article qu'elle a pris ? → A: La famille, le nom, le stock, l'unité et l'emplacement ; jamais de prix, ni la liste du bureau, ni les mouvements des autres : seulement ses prises du jour (D-290) ; l'encadré d'un chantier montre toutefois, à qui peut ouvrir ce chantier, les prises qui lui sont rattachées (FR-028 ; précisé par la revue technique du 19.12.2026).
- Q: Quand la Direction reçoit-elle l'alerte d'un article à racheter ? → A: Quand un mouvement amène le stock à son seuil ou en dessous alors qu'il était au-dessus, une seule fois jusqu'à une remontée au-dessus du seuil ; sans seuil, quand le stock devient négatif ; chaque compte Direction actif, auteur compris (D-291).
- Q: Comment corrige-t-on une prise faite par erreur ? → A: Son auteur l'annule le jour même dans « Mes prises du jour » ; le retrait par son auteur d'une ligne venue du dépôt, sur l'écran « Matériel » de l'intervention, l'annule aussi ; ensuite, le bureau fait une entrée ou un inventaire (D-292).
- Q: Combien de notifications la Direction reçoit-elle pour les prises, et qui les reçoit ? → A: Une ligne non lue par compte Direction, qui compte les prises (« 3 prises au dépôt »), jamais pour l'auteur, « Prise au dépôt » seulement vers l'appareil ; coupable dans Paramètres › Dépôt, activée par défaut ; ni technicien ni Bureau (D-293).
- Q: Qui peut signaler une prise, et à quoi la rattacher ? → A: Toute personne active qui va sur le terrain, pour une intervention qui lui est affectée et encore « Planifiée » ou « En cours », un chantier en préparation ou en cours qu'elle peut ouvrir, ou rien ; ouverte depuis une fiche, la page l'a déjà choisi (D-294).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Signaler ce qu'on prend au dépôt depuis le téléphone (Priority: P1)

Lou F., technicien, passe au dépôt avant son intervention. Sur son téléphone, il ouvre « J'ai pris au dépôt » depuis la fiche de l'intervention (ou la tuile « Dépôt » de l'accueil, ou la fiche d'un chantier). Il tape quelques lettres (« joint »), choisit « Joint 40 mm », écrit 2 et enregistre. L'intervention est déjà choisie : le stock baisse de 2 et la ligne « 2 pce Joint 40 mm » apparaît dans le matériel de l'intervention, à son nom, comme s'il l'avait écrite lui-même. Pour un chantier, la prise apparaît dans « Matériel pris au dépôt » sur la fiche du chantier. Il peut aussi prendre sans intervention ni chantier (par exemple pour son camion).

**Why this priority**: c'est le cœur du lot (« savoir ce qui sort du dépôt ») et le critère d'acceptation principal : une prise depuis une intervention baisse le stock et ajoute la ligne de matériel. Sans elle, le dépôt n'est qu'une liste.

**Independent Test**: avec un article et une intervention affectée au technicien, faire « J'ai pris » au téléphone et vérifier le stock, la ligne de matériel de l'intervention et le mouvement.

**Acceptance Scenarios**:

1. **Given** l'article « Joint 40 mm » à 10 pce et une intervention « Planifiée » affectée à Lou F., **When** il signale avoir pris 2 pce pour cette intervention, **Then** le stock passe à 8, l'intervention a une nouvelle ligne de matériel « 2 pce Joint 40 mm » ajoutée par lui, et un mouvement « Prise » dit qui, quand, combien et pour quoi.
2. **Given** un chantier « En cours » dont Lou F. fait partie, **When** il signale 3 m de tube pour ce chantier, **Then** le stock baisse de 3 et la fiche du chantier montre la prise dans « Matériel pris au dépôt ».
3. **Given** aucune intervention ni chantier choisi, **When** il enregistre la prise, **Then** le stock baisse et le mouvement dit « Sans intervention ni chantier ».
4. **Given** le même formulaire envoyé deux fois (double appui, page rechargée), **When** le second envoi arrive, **Then** une seule prise et une seule ligne de matériel existent.
5. **Given** deux techniciens qui prennent le même article au même moment, **When** leurs deux prises arrivent, **Then** toutes les deux comptent : le stock baisse de la somme.
6. **Given** un stock de 1 pce, **When** Lou F. signale en avoir pris 3, **Then** la prise est enregistrée (le dépôt ne bloque jamais), le stock passe à −2 et il est signalé comme négatif.
7. **Given** une intervention qui n'est pas affectée à Lou F., ou qui n'est plus « Planifiée » ni « En cours », **When** il tente d'y rattacher une prise (même par un envoi forgé), **Then** elle ne lui est pas proposée, rien n'est enregistré et le stock ne change pas.

---

### User Story 2 - Tenir la liste des articles du dépôt (Priority: P1)

Camille R., au bureau, ouvre « Dépôt » dans le menu. Elle crée les familles (« Raccords », « Tubes ») puis les articles : nom, unité (pce, m, kg…), quantité de départ, seuil d'alerte facultatif et emplacement facultatif (« Étagère 3 »). La liste montre les articles par famille, avec leur quantité et leur unité ; ceux qui ont atteint leur seuil et ceux en négatif ressortent. Elle cherche un article, le modifie, ou l'archive quand l'entreprise ne le suit plus.

**Why this priority**: sans articles, rien ne peut être pris ; c'est la base que le client remplit en premier (D-106).

**Independent Test**: créer une famille et un article, le retrouver dans la liste par la recherche et les filtres, le modifier puis l'archiver.

**Acceptance Scenarios**:

1. **Given** la famille « Raccords », **When** Camille R. crée « Joint 40 mm » (pce, 10, seuil 5, « Étagère 3 »), **Then** l'article apparaît dans sa famille avec 10 pce, et le journal dit qui l'a créé avec quel stock de départ.
2. **Given** un article à 4 pce avec un seuil de 5, **When** la liste s'ouvre, **Then** il porte « À racheter » et le filtre « À racheter » le montre ; un article à −2 porte « Stock négatif ».
3. **Given** un article archivé, **When** un technicien cherche un article à prendre, **Then** il ne le trouve pas ; au bureau, le filtre « Archivés » le montre avec son historique, et il peut être réactivé.
4. **Given** une famille qui contient des articles, **When** Camille R. veut la retirer, **Then** c'est refusé avec la raison ; une famille vide se retire.
5. **Given** un technicien, **When** il ouvre une page de gestion du dépôt (liste du bureau, fiche, formulaires, entrées, inventaires, familles, mouvements), **Then** il reçoit un refus (403), quelle que soit l'adresse ou la méthode.

---

### User Story 3 - Être prévenu de ce qui sort et de ce qui manque (Priority: P1)

Dana Direction veut savoir ce qui sort du dépôt sans y être. À chaque prise, elle reçoit une notification (« Prise au dépôt : 2 pce Joint 40 mm (Lou F.) »), regroupée tant qu'elle ne l'a pas lue (« 3 prises au dépôt »). Quand un article atteint son seuil, elle reçoit une alerte une seule fois (« À racheter : Joint 40 mm, 4 pce »). Si les notifications à chaque prise sont trop nombreuses, elle les coupe dans Paramètres › Dépôt ; les alertes de seuil restent.

**Why this priority**: c'est la deuxième moitié du critère d'acceptation (« la Direction est notifiée ») et l'attente exprimée du client (« le patron reçoit une alerte », D-106).

**Independent Test**: faire une prise et vérifier la notification de chaque compte Direction actif ; faire passer un article sous son seuil et vérifier une seule alerte ; couper le réglage et vérifier qu'aucune notification de prise ne part.

**Acceptance Scenarios**:

1. **Given** deux comptes Direction actifs, **When** Lou F. fait une prise, **Then** chacun a une notification de prise dans la cloche, et l'appareil ne reçoit que « Prise au dépôt » (ni article ni nom).
2. **Given** une notification de prise non lue, **When** une deuxième prise arrive, **Then** la cloche montre une seule ligne « 2 prises au dépôt », qui ouvre les mouvements.
3. **Given** un article à 6 pce avec un seuil de 5, **When** deux prises de 1 pce arrivent, **Then** une seule alerte « À racheter » part (à la première), et une nouvelle alerte ne partira qu'après une remontée au-dessus du seuil.
4. **Given** le réglage « Prévenir la Direction à chaque prise » coupé, **When** une prise arrive, **Then** aucune notification de prise ne part, mais l'alerte de seuil part quand elle est due.
5. **Given** Dana Direction qui fait elle-même une prise, **When** elle enregistre, **Then** elle ne reçoit pas la notification de sa propre prise.
6. **Given** un technicien ou une personne du Bureau, **When** une prise ou une alerte part, **Then** ils ne reçoivent rien (la Direction seulement).

---

### User Story 4 - Enregistrer les entrées et les inventaires, et suivre le journal (Priority: P2)

Une livraison arrive : Camille R. ouvre l'article et fait « Entrée » (20 pce, « Livraison »). Une fois par trimestre, elle compte les étagères et fait « Inventaire » pour chaque article : le stock affiché est remplacé par le compte réel et l'écart est noté. Dana Direction ouvre « Mouvements » pour voir tout ce qui est entré et sorti, du plus récent au plus ancien, filtré par type.

**Why this priority**: sans entrées ni inventaires, le stock dérive et les alertes perdent leur sens ; mais les prises et la liste suffisent à un premier usage.

**Independent Test**: faire une entrée puis un inventaire sur un article et vérifier le stock, les mouvements (qui, quand, quantité, stock après, note) et la liste « Mouvements ».

**Acceptance Scenarios**:

1. **Given** un article à 3 pce, **When** Camille R. enregistre une entrée de 20 pce « Livraison », **Then** le stock passe à 23 et le mouvement « Entrée » dit qui, quand, +20, 23 après, « Livraison ».
2. **Given** un article affiché à 23 pce, **When** l'inventaire compte 21, **Then** le stock passe à 21 et le mouvement « Inventaire » note 21 comptés et l'écart de −2.
3. **Given** un inventaire ouvert à 23 pce, **When** une prise de 2 arrive avant l'enregistrement, **Then** l'inventaire est refusé sans rien écraser, avec le nouveau stock affiché (21) et l'invitation à vérifier le compte.
4. **Given** des mouvements de plusieurs types, **When** Dana Direction filtre « Prises », **Then** seules les prises s'affichent, avec l'article, la quantité, la personne et l'intervention ou le chantier.

---

### User Story 5 - Corriger une prise faite par erreur (Priority: P2)

Lou F. s'est trompé : il a signalé 3 pce au lieu de 2. Dans « Mes prises du jour », il annule la prise : le matériel revient au dépôt et la ligne disparaît de l'intervention. Il refait la bonne prise. S'il retire lui-même la ligne de l'écran « Matériel » de l'intervention, le matériel revient aussi au dépôt.

**Why this priority**: les erreurs de saisie au téléphone sont fréquentes ; sans correction simple, le stock devient faux et seul un inventaire le rattrape.

**Independent Test**: faire une prise, l'annuler, puis vérifier le stock, la ligne de l'intervention et le mouvement « Prise annulée ».

**Acceptance Scenarios**:

1. **Given** une prise du jour de Lou F. pour une intervention encore ouverte, **When** il l'annule, **Then** le stock remonte de la quantité, la ligne de matériel est retirée de l'intervention et un mouvement « Prise annulée » est noté.
2. **Given** une ligne venue du dépôt, **When** Lou F. la retire depuis l'écran « Matériel » de l'intervention, **Then** la prise est annulée de la même façon (stock remonté, mouvement noté).
3. **Given** une prise dont la ligne fait partie d'un passage signé, **When** Lou F. veut l'annuler, **Then** c'est refusé avec la raison de la V1 (« seul le bureau peut la corriger ») et rien ne change.
4. **Given** une prise d'un autre jour, ou d'une autre personne, **When** Lou F. ouvre « Mes prises du jour », **Then** elle n'y est pas et ne peut pas être annulée par lui (un envoi forgé est refusé).

---

### User Story 6 - Reconnaître le dépôt sur tous les écrans (Priority: P3)

Le menu du bureau montre « Dépôt » à côté des autres rubriques ; au téléphone, le menu et l'accès rapide de l'accueil montrent « Dépôt » à ceux qui vont sur le terrain. La fiche d'une intervention au téléphone a « J'ai pris au dépôt » à côté du matériel ; la fiche d'un chantier a son encadré « Matériel pris au dépôt ». Les écrans ressemblent aux maquettes « Noir Premium », au bureau comme au téléphone, jusqu'à 320 px de large.

**Why this priority**: les écrans existent déjà par les histoires précédentes ; cette histoire assure les accès et le look.

**Independent Test**: ouvrir chaque écran au bureau et au téléphone (320 px compris) et comparer aux maquettes ; vérifier les accès par rôle.

**Acceptance Scenarios**:

1. **Given** un compte du bureau, **When** il ouvre le menu, **Then** « Dépôt » y est, après « Documents » (qui suit « Employés »), et mène à la liste des articles.
2. **Given** un technicien, **When** il ouvre l'accueil du téléphone, **Then** l'accès rapide montre « Dépôt », qui ouvre « J'ai pris au dépôt ».
3. **Given** un écran de 320 px et un article au nom très long, **When** la page s'affiche, **Then** rien ne défile de côté.

---

### Edge Cases

- Dépôt neuf, sans aucune famille : « Nouvel article » dit qu'un article se range dans une famille et donne le lien « Créer une famille » (relecture du vrai Safari d'iPhone R-18, 22.12.2026).
- « Chercher » envoyé sans rien taper (ou une seule lettre) au téléphone : « Tapez le nom d'un article. » (R-91).
- Quantité refusée (rien n'est enregistré, le formulaire est réaffiché avec le message près du champ) : prise ou entrée à 0 ou négative : « La quantité doit être plus grande que 0. » ; inventaire, stock de départ ou seuil négatif : « La quantité doit être 0 ou plus. » ; plus de deux décimales : « Quantité : deux décimales au plus. » ; au-delà de 9 999 999,99, ou stock qui sortirait des bornes (±9 999 999,99) : « Cette quantité est trop grande. » ; texte illisible : « Quantité : un nombre, par exemple 2 ou 1,5. » ; « 1,5 », « 1.5 », « 1'000 » et « 1 000 » sont acceptés (lecture de la V1).
- Article renommé ou changé d'unité après des prises : les lignes de matériel et les mouvements passés gardent le nom et l'unité du moment.
- Article archivé alors qu'il reste du stock : permis ; il n'est plus proposé aux prises, son stock et son historique restent visibles au bureau ; il reste modifiable, ouvert aux entrées et aux inventaires, et ses prises déjà faites s'annulent encore (le stock remonte) ; il n'apparaît et ne compte que dans « Archivés » ; son nom reste pris dans sa famille ; ni un inventaire ni la réactivation n'envoient d'alerte.
- Intervention encore parmi celles de la personne mais plus « Planifiée » ni « En cours » (terminée, à poursuivre) entre l'ouverture du formulaire et l'enregistrement : message de la V1 (« L'intervention <n°> est « <état> » : vous ne pouvez plus la modifier. »), rien n'est enregistré ; intervention annulée ou retirée à la personne, ou numéro forgé : « Cette intervention n'est pas ou plus parmi les vôtres : rien n'est enregistré. », sans dire si elle existe (formulaire réaffiché, jamais une page 404).
- Chantier que la personne voit encore mais plus « En préparation » ni « En cours » (terminé ; annulé, pour une personne du bureau) : « Ce chantier n'est plus en cours : rien n'est enregistré. » ; chantier qu'elle ne voit plus (annulé, pour un technicien ; quitté ; numéro forgé) : « Ce chantier n'est pas ou plus parmi les vôtres : rien n'est enregistré. », sans dire s'il existe.
- Article archivé entre l'ouverture du formulaire et l'enregistrement : « Cet article est archivé : il ne peut plus être pris. », rien n'est enregistré. Article non choisi, ou qui n'existe pas : « Choisissez un article. » ; « Pour » non choisi (un seul choix : une intervention proposée, un chantier proposé ou « Rien de précis ») : « Choisissez pour quoi : une intervention, un chantier ou rien de précis. » ; rien n'est enregistré, le message est près du champ.
- Chantier terminé ou annulé, ou quitté par la personne, après une prise du jour : son auteur peut encore l'annuler le jour même (le matériel revient au dépôt) ; elle disparaît de l'encadré du chantier.
- Inventaire ouvert pendant qu'un mouvement arrive : l'enregistrement est refusé sans rien écraser, avec le stock à jour ; une modification d'article n'est refusée que si une autre modification, un archivage ou une réactivation est passé entre-temps ; une prise, une entrée ou un inventaire dont l'unité a changé entre l'ouverture et l'envoi est refusé (« L'unité de l'article a changé : vérifiez la quantité. »).
- Ligne d'une prise corrigée ou retirée par le bureau (à tout statut), ou retirée par la version d'avant (pendant un retour arrière ou pendant la mise en ligne de F9) : le stock ne change pas ; la prise reste « Prise » et ne s'annule plus (« Cette ligne a déjà été retirée ou corrigée : le stock ne change pas. ») ; le bureau corrige au besoin par une entrée ou un inventaire (D-292).
- Unité de l'article changée entre une prise et son annulation : le stock ne change pas ; « Annuler » est refusé (« L'unité de l'article a changé depuis la prise : le stock ne change pas. ») ; le retrait de la ligne depuis l'écran « Matériel » se fait quand même (le dépôt ne bloque jamais la V1) et la prise reste « Prise » ; le bureau corrige au besoin par une entrée ou un inventaire (D-292). De même pour une annulation qui ferait sortir le stock des bornes (au-delà de 9 999 999,99) : « Annuler » est refusé (« Cette quantité est trop grande. »), rien ne change ; le retrait depuis l'écran « Matériel » se fait quand même et la prise reste « Prise ».
- Seuil modifié alors que l'article est déjà en dessous : pas d'alerte à ce moment ; la liste le montre « À racheter ».
- Article sans seuil : aucune alerte de seuil ; s'il devient négatif, une alerte « Stock négatif » part une fois.
- Aucun compte Direction actif : rien n'est envoyé, la prise est enregistrée quand même.
- Une notification qui ne part pas (appareil injoignable) n'empêche jamais la prise.
- Nom d'article très long ou sans espace au téléphone de 320 px : il passe à la ligne, sans défilement de côté.
- 1 000 articles et 10 000 mouvements : la liste et les mouvements s'ouvrent aussi vite qu'avec 10 ; la recherche du téléphone montre au plus 20 résultats et invite, sous la liste, à préciser ; une famille montre tous ses articles, par pages (D-695).
- Une ligne de matériel venue du dépôt corrigée par le bureau sur un passage signé : le stock ne change pas (le bureau fait une entrée ou un inventaire au besoin).
- Une personne du bureau qui ne va pas sur le terrain : elle gère le dépôt mais ne fait pas « J'ai pris ».

## Requirements *(mandatory)*

### Functional Requirements

**Familles et articles (bureau)**

- **FR-001**: Le bureau DOIT pouvoir créer, renommer et retirer des familles ; un nom de famille est unique (sans tenir compte des majuscules ni des espaces en trop) ; une famille qui contient au moins un article, archivé compris, ne se retire pas ; « Nouvel article », ouvert depuis une famille, la choisit d'avance (R51-8) ; le nom d'une famille, lu par le terrain, refuse une somme d'argent comme ceux de FR-002 (D-290).
- **FR-002**: Le bureau DOIT pouvoir créer un article avec sa famille, son nom, son unité, son stock de départ, un seuil d'alerte facultatif et un emplacement facultatif ; deux articles de la même famille ne portent pas le même nom. Aucun champ de prix, de fournisseur ni de commande n'existe ; le nom, la famille, l'unité et l'emplacement, lus par le terrain, refusent une somme d'argent (« CHF », « Fr. », « € », « 12.– »…) : « Les techniciens lisent ce texte : n'y écrivez aucune somme d'argent. » (D-290).
- **FR-003**: Les quantités DOIVENT accepter au plus deux décimales ; ce qui se compte (pièces, boîtes, rouleaux, sacs) est un nombre entier, dans chaque saisie et à l'import, et son unité s'accorde (« 3 boîtes ») (D-690) ; une prise et une entrée sont plus grandes que 0 ; un inventaire, un stock de départ et un seuil sont à 0 ou plus ; le stock peut devenir négatif ; les bornes sont les mêmes que pour une ligne de matériel de la V1.
- **FR-004**: La liste du bureau DOIT montrer les articles par famille, avec le nom, l'emplacement, le stock et l'unité, et signaler « Stock négatif » (stock sous zéro) ou, sinon, « À racheter » (seuil rempli, stock au seuil ou en dessous) ; elle DOIT offrir une recherche (chaque mot tapé est un morceau du nom, de la famille ou de l'emplacement, accents et majuscules ignorés) et les filtres « Tous », « À racheter » (tout article avec un seuil, au seuil ou en dessous, négatifs compris), « Négatif » (« Stock négatif » sur la rangée ; libellé court du filtre, relecture du vrai Safari d'iPhone R-90, 22.12.2026) et « Archivés », chacun avec son nombre ; un article archivé n'apparaît et ne compte que dans « Archivés ». « À racheter » DOIT s'imprimer sur une feuille faite pour le papier : le titre, la date, la recherche ou la famille choisie, puis une ligne par article (nom entier, ce qu'il reste, seuil, le moins à acheter), toute la liste, sans recherche, bouton ni prix (D-691). Complété le 23.12.2026 (recette R51-7, R51-8) : les quantités dans une même colonne, les pastilles dans la suivante, au téléphone le stock à droite du nom ; « ‹ » de la fiche d'un article ramène à la liste laissée, sa famille, ses filtres et sa page compris.
- **FR-005**: La fiche d'un article DOIT montrer ses informations, son stock et ses mouvements du plus récent au plus ancien, par pages.
- **FR-006**: Le bureau DOIT pouvoir modifier le nom, la famille, l'unité, le seuil et l'emplacement d'un article ; le stock ne change que par une prise, une annulation, une entrée, un inventaire ou un changement d'unité. Changer l'unité d'un article qui a un stock ou un seuil DOIT demander le stock compté et le seuil dans la nouvelle unité ; un mouvement « Unité changée » garde l'ancien stock avec son unité (D-693). Une modification faite sur un écran périmé (une autre modification, un archivage ou une réactivation passés entre-temps) est refusée sans rien écraser, le champ changé par l'autre personne est nommé et la saisie reste (D-661) ; une prise ou un autre mouvement ne la fait pas refuser.
- **FR-007**: Le bureau DOIT pouvoir archiver et réactiver un article ; un article ne se supprime jamais. Un article archivé n'est plus proposé aux prises.

**« J'ai pris » (terrain)**

- **FR-008**: Toute personne active qui va sur le terrain DOIT pouvoir signaler une prise ; les autres comptes reçoivent un refus (403) (D-294).
- **FR-009**: Le choix de l'article DOIT se faire en tapant au moins deux lettres ou par famille ; chaque résultat montre la famille, le nom, le stock, l'unité et l'emplacement (D-290) ; jamais d'article archivé. La recherche couvre tout le dépôt, même tapée dans une famille, et le dit ; au plus 20 résultats. Une famille est une page à elle : son nom en titre, tous ses articles, 50 par page, « ‹ » vers les familles (D-695).
- **FR-010**: La prise DOIT pouvoir être rattachée, au choix, à une intervention affectée à la personne et encore « Planifiée » ou « En cours », ou finie aujourd'hui (« Terminée », pour un oubli : D-809), à un chantier en préparation ou en cours qu'elle peut ouvrir, ou à rien. Ouverte depuis une intervention ou un chantier, la page l'a déjà choisi (D-294) et le dit sur une ligne, « Pour : … · Changer » ; sinon la liste est ouverte, les travaux du jour d'abord (D-688).
- **FR-011**: Enregistrer une prise DOIT, en une seule opération : baisser le stock de la quantité ; noter un mouvement « Prise » (personne, moment, article, quantité, unité, stock après, intervention ou chantier) ; pour une intervention, y ajouter la ligne de matériel par les règles de la V1 (quantité, unité, nom de l'article, à son nom) ; pour un chantier, la montrer sur la fiche du chantier. Si une partie échoue, rien n'est enregistré.
- **FR-012**: Le stock NE DOIT JAMAIS bloquer une prise : une prise plus grande que le stock est enregistrée et le stock devient négatif ; seule exception, un stock qui sortirait des bornes (−9 999 999,99) : « Cette quantité est trop grande. » (D-299).
- **FR-013**: Un même formulaire envoyé plusieurs fois, même au même instant (double appui), DOIT n'enregistrer qu'une prise, sans page d'erreur : renvoyé avec le même article, la même cible et la même quantité, il reçoit la réponse normale (« C'est noté »), rien de plus ; sinon (retour arrière, puis autre choix), « Ce formulaire a déjà servi pour un autre envoi. Rechargez la page, puis recommencez. » et rien n'est enregistré.
- **FR-014**: Des prises, annulations, entrées et inventaires simultanés DOIVENT tous compter : le stock d'un article est toujours égal à la somme de ses mouvements, stock de départ compris (le stock de départ est son premier mouvement).
- **FR-015**: La personne DOIT voir ses prises du jour (« Mes prises du jour »), avec l'article, la quantité et l'intervention ou le chantier, et « Annuler la prise », avec sa question, pour chacune (D-688), sauf une prise dont la ligne a été retirée ou corrigée sans annulation, ou dont l'unité de l'article a changé (FR-017) : elle reste affichée, sans « Annuler la prise », avec la raison. La page reste sur le travail d'où l'on vient.

**Correction d'une prise**

- **FR-016**: L'auteur d'une prise DOIT pouvoir l'annuler le jour même (jour suisse) : le stock remonte de la quantité, un mouvement « Prise annulée » est noté ; pour une intervention, la ligne de matériel est retirée par les règles de la V1 (refus avec la raison de la V1 ou de FR-017 si elle ne peut plus l'être, et rien ne change ; intervention qui n'est plus affectée à la personne : « Cette intervention n'est pas ou plus parmi les vôtres : rien ne change. ») ; pour un chantier, la prise disparaît de la fiche, même si le chantier a été terminé ou annulé depuis, ou si la personne ne peut plus l'ouvrir (D-292).
- **FR-017**: Le retrait par son auteur, depuis l'écran « Matériel » de l'intervention, d'une ligne venue du dépôt DOIT annuler la prise de la même façon, le jour même seulement (revu le 23.12.2026, recette R50-5, D-689) : la question et le message disent que le matériel revient au dépôt ; ensuite la ligne n'a plus « Retirer » mais « Pris au dépôt le JJ.MM.AAAA : demandez au bureau. », et le serveur refuse. Les corrections du bureau (correction ou retrait d'une ligne, à tout statut, passage signé ou non) NE DOIVENT JAMAIS changer le stock : la prise reste « Prise » et ne s'annule plus (« Cette ligne a déjà été retirée ou corrigée : le stock ne change pas. ») ; le bureau fait une entrée ou un inventaire au besoin (D-292). Autres cas où le stock ne change pas et où la prise reste « Prise » sans pouvoir être annulée (le bureau corrige par une entrée ou un inventaire) : ligne retirée par la version d'avant (retour arrière ou mise en ligne de F9) ; unité de l'article changée depuis la prise (« Annuler » refusé : « L'unité de l'article a changé depuis la prise : le stock ne change pas. ») ; remise qui ferait sortir le stock des bornes (« Annuler » refusé : « Cette quantité est trop grande. »). Le jour même, le dépôt ne bloque pas le retrait d'une ligne depuis l'écran « Matériel ».

**Entrées, inventaires et mouvements (bureau)**

- **FR-018**: Le bureau DOIT pouvoir enregistrer une entrée : quantité et note facultative (« Livraison », « Retour de chantier ») ; le stock augmente d'autant, une seule fois même si le même formulaire arrive deux fois (« Déjà enregistré », D-562).
- **FR-019**: Le bureau DOIT pouvoir enregistrer un inventaire : quantité comptée et note facultative ; le stock devient la quantité comptée et le mouvement note l'écart. Un inventaire est refusé si un mouvement est passé ou si l'unité a changé depuis l'ouverture de l'écran : rien n'est écrasé et le nouveau stock est affiché.
- **FR-020**: Le bureau DOIT voir « Mouvements » : tous les mouvements du plus récent au plus ancien, par pages, filtrés par type (prises, annulations, entrées, inventaires, stocks de départ) ou par chantier, avec l'article, la quantité, le stock après, la personne, la note et l'intervention ou le chantier. Une prise annulée y reste, barrée, « Prise annulée », avec le jour et la personne, et ne compte dans aucun nombre ; le mouvement qui l'a rendue, « Annulation », garde le chantier ou l'intervention de la prise (D-686). Complété le 22.12.2026 (relecture, D-570), limite revue le 23.12.2026 (recette R51-9) : au téléphone, jusqu'à 767 px, une carte par mouvement (l'article en titre et en entier, puis la sorte, la quantité et le stock après, puis la date et la personne, puis la cible) et les types dans une liste, qui agit au choix ; dès 768 px, le tableau et les liens, sans défiler de côté (la personne sous la date et le stock après sous la quantité quand la place manque).
- **FR-021**: La création, le renommage (ancien et nouveau nom) et le retrait (nom) d'une famille ; la création (avec son stock de départ), chaque modification (un enregistrement par champ changé : ancienne et nouvelle valeur), l'archivage et la réactivation d'un article ; le réglage des notifications (ancienne et nouvelle valeur) DOIVENT être notés au journal avec la personne et le moment.

**Notifications (Direction)**

- **FR-022**: À chaque prise, chaque compte Direction actif sauf l'auteur DOIT recevoir une notification « Prise au dépôt : <quantité> <unité> <article> (<personne>) » ; tant qu'elle n'est pas lue, les prises suivantes s'ajoutent à la même ligne (« 3 prises au dépôt ») ; une prise annulée le dit dans cette ligne (« Prise au dépôt annulée : … », « 3 prises au dépôt, et 2 annulées »), sans nouvel envoi (D-686) ; l'appareil reçoit « Prise au dépôt » seulement, une alerte à chaque prise même quand la cloche les regroupe (revue R5) ; la notification ouvre « Mouvements » ; ni technicien ni Bureau ne la reçoivent (D-293).
- **FR-023**: La Direction DOIT pouvoir couper et rétablir les notifications de prise dans Paramètres › Dépôt (« Prévenir la Direction à chaque prise », activé par défaut) ; les alertes de seuil ne se coupent pas (D-293).
- **FR-024**: Quand une prise ou un inventaire fait baisser un article, chaque compte Direction actif, auteur du mouvement compris, DOIT recevoir une alerte : avec un seuil (0 compris), « À racheter : <article>, il en reste <stock> (seuil <seuil>) » quand le stock passe du dessus du seuil au seuil ou en dessous, même directement sous zéro ; déjà au seuil ou en dessous, devenir négatif n'envoie rien ; sans seuil, « Stock négatif : <article>, <stock> <unité> » quand le stock passe de 0 ou plus à moins de 0. Une nouvelle alerte suppose un retour au-dessus du seuil (sans seuil : à 0 ou plus). La création, l'annulation, l'entrée, la modification du seuil et la réactivation n'alertent jamais ; aucune alerte pour un article archivé. Une seule ligne non lue par article : elle suit le stock et le seuil sans nouvel envoi, et dit « Stock suffisant : … » quand il n'y a plus rien à racheter (D-687). L'appareil reçoit « Stock à racheter » seulement ; l'alerte ouvre la fiche de l'article (D-291).
- **FR-025**: Une notification qui ne peut pas être envoyée NE DOIT JAMAIS empêcher ni défaire un mouvement.

**Droits, prix et accès**

- **FR-026**: La liste du bureau, la fiche, les formulaires d'article et de famille, les entrées, les inventaires et les mouvements DOIVENT être réservés au bureau ; Paramètres › Dépôt à la Direction ; tout autre compte reçoit un refus (403), pour chaque adresse et chaque méthode.
- **FR-027**: Aucune page du dépôt NE DOIT montrer de prix, de montant, de statut de facturation ni « à facturer », à aucun rôle ; les listes d'interventions et de chantiers proposées au terrain montrent seulement ce que le technicien voit déjà sur ses écrans ; le terrain ne voit ni la liste du bureau ni les mouvements des autres (D-290), sauf, sur la fiche d'un chantier qu'il peut ouvrir, les prises rattachées à ce chantier (FR-028).
- **FR-028**: Le menu du bureau DOIT montrer « Dépôt » après « Documents » (qui suit « Employés ») ; le menu et l'accès rapide du téléphone DOIVENT montrer « Dépôt » à ceux qui vont sur le terrain, après « Documents » ; la fiche d'une intervention au téléphone DOIT offrir « J'ai pris au dépôt » à côté du matériel ; la fiche d'un chantier DOIT montrer, à qui peut l'ouvrir, l'encadré « Matériel pris au dépôt » : les dix dernières prises non annulées (article, quantité, personne, jour) et leur nombre total, ou « Aucune prise pour ce chantier » ; « Voir les prises » au bureau seulement ; l'encadré offre « J'ai pris au dépôt » (chantier déjà choisi) à qui peut y rattacher une prise (FR-008, FR-010), seulement si le chantier est « En préparation » ou « En cours ».

**Look et volume**

- **FR-029**: Les écrans DOIVENT suivre les maquettes « Noir Premium » : les listes comme la liste « Employés » (s1-16), les écrans du téléphone comme l'accueil et la fiche (s1-07, s1-08) ; jusqu'à 320 px de large, sans défilement de côté.
- **FR-030**: La liste, la fiche, les mouvements et la recherche du téléphone DOIVENT rester aussi rapides avec 1 000 articles et 10 000 mouvements qu'avec 10.

**Recherche globale (bureau)**

- **FR-031**: La recherche globale du bureau DOIT montrer un groupe « Dépôt », après « Employés » : les articles non archivés trouvés par la règle de la recherche de la liste « Dépôt » (FR-004), avec le nom, la famille, l'emplacement, le stock et l'unité, le même nombre que cette liste et « Voir tout » vers la liste filtrée ; jamais au terrain, qui n'a pas la recherche globale (D-091, D-283).

**Accessibilité**

- **FR-032**: Les écrans du dépôt DOIVENT être utilisables au clavier et au lecteur d'écran : une étiquette visible pour chaque champ ; chaque erreur écrite près de son champ et liée à lui ; les résultats de la recherche du téléphone annoncés (« Dans tout le dépôt : 12 articles », ou « plus de 20 articles », avec « Précisez votre recherche » sous la liste ; dans une famille, son nombre d'articles, D-695) ; filtres, nombres et pastilles écrits, jamais la couleur seule ; focus visible et ordre de tabulation logique ; aucune violation relevée par axe dans les tests de bout en bout (`docs/design/look-noir-premium.md`, « Accessibilité et fluidité »).

### Key Entities *(include if feature involves data)*

- **Famille** : nom ; contient des articles.
- **Article** : famille, nom, unité, stock, seuil d'alerte (facultatif), emplacement (facultatif), archivé ou non ; jamais de prix.
- **Mouvement** : article, type (stock de départ, prise, prise annulée, entrée, inventaire), quantité (positive ou négative), unité du moment, stock après, personne, moment, note ; pour une prise : l'intervention et sa ligne de matériel, ou le chantier, ou rien ; pour une annulation : la prise annulée.
- **Réglage du dépôt** : « Prévenir la Direction à chaque prise » (oui par défaut), qui l'a changé et quand.

L'alerte « À racheter » ne garde aucun état : elle se déduit du stock avant et après chaque mouvement.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Dix prises simultanées de 1 pce sur un article à 10 pce (dix formulaires) laissent exactement 0 pce et dix mouvements « Prise », sans erreur ni interblocage, dans chaque cas : pour une intervention (dix lignes de matériel), pour un chantier (dix prises rattachées, l'encadré en compte 10), sans rien (dix prises sans intervention ni chantier).
- **SC-002**: Depuis la fiche d'une intervention au téléphone, une prise s'enregistre en quatre gestes au plus (ouvrir, choisir l'article, écrire la quantité, enregistrer), en moins de 30 secondes.
- **SC-003**: Un formulaire envoyé deux fois n'enregistre jamais deux prises ni deux lignes (0 doublon dans tous les tests de renvoi).
- **SC-004**: Après une prise, chaque compte Direction concerné voit la notification à l'ouverture suivante de la cloche ; une alerte de seuil part exactement une fois à chaque passage du dessus du seuil au seuil ou en dessous (sans seuil : de 0 ou plus à moins de 0) ; une baisse de plus n'en envoie aucune ; une remontée au-dessus puis une nouvelle baisse en envoie une seconde (seuil 5 : 6 → 5 → 4 → 7 → 5 donne deux alertes, sur une seule ligne tant qu'elle n'est pas lue, D-687).
- **SC-005**: Après toute suite de prises, annulations, entrées et inventaires (500 au hasard dans un test), le stock de chaque article est égal à la somme de ses mouvements.
- **SC-006**: Pour chaque rôle (Direction, Bureau, technicien, personne du bureau qui va sur le terrain) et chaque page du dépôt qu'il peut ouvrir — terrain : « J'ai pris au dépôt », ses résultats de recherche, « Mes prises du jour », la fiche d'un chantier avec son encadré et la fiche du terrain avec son action (pages entières pour un compte hors du bureau ; pour un compte du bureau, l'encadré seul, car sa fiche d'un chantier montre aussi le panneau du bureau) ; bureau : liste, fiche, formulaires, familles, mouvements, réglages et l'encadré du chantier (son seul contenu) — aucun des mots « prix », « montant », « CHF » ni « factur » (à facturer, facturé, facturation, non facturable), sans tenir compte des majuscules (tests négatifs, données fictives ; les noms saisis par le bureau suivent FR-002).
- **SC-007**: Avec 1 000 articles et 10 000 mouvements, chaque page du dépôt s'ouvre en moins d'une seconde, comme avec 10 articles, que PostgreSQL ait ses statistiques ou non (base restaurée, envoi en masse).

## Assumptions

- Un seul dépôt : l'emplacement est un texte libre à l'intérieur (étagère, camion). Plusieurs dépôts ou des camions suivis comme des dépôts sont hors du lot.
- Aucun prix, aucun fournisseur, aucune commande, aucun code-barres, aucune photo d'article dans ce lot (D-106, [F118]).
- Les articles sont saisis par le client (ou importés plus tard avec F15) ; aucune donnée n'est préremplie sur le serveur.
- Le stock dit ce qui est sorti du dépôt ; les lignes de matériel de l'intervention restent la base de la facturation, comme dans la V1.
- Une prise rattachée à une intervention n'ajoute qu'une ligne de matériel ; ce lot ne change ni l'écran « Matériel » ni les corrections du bureau de la V1, sauf le lien « J'ai pris au dépôt » et l'annulation de la prise quand son auteur retire la ligne.
- Les notifications sont celles de F2 (cloche, appareils, réglages de chacun).
- Conservation : articles (archivés compris), mouvements et journal du dépôt sont gardés sans limite de durée, comme les interventions ; données personnelles : le compte de l'auteur de chaque mouvement, de chaque famille, de chaque création ou archivage d'un article et de chaque modification du réglage, et l'auteur de chaque enregistrement du journal, dont le nom reste affiché quand le compte est désactivé ; le nom court de l'auteur d'une prise dans le texte des notifications ; les notifications du dépôt sont effacées après 90 jours, comme toutes les notifications (F2). Ligne « Fildeau, dépôt et stocks » de `docs/security/policy.md`.
- Le look suit les maquettes : aucune maquette ne montre le dépôt (le client l'a demandé en dernier, sans image) ; les listes suivent « Employés » (s1-16), les écrans du téléphone l'accueil et la fiche (s1-07, s1-08).
- Aucune étape serveur n'est attendue (pas de tâche planifiée) ; si le plan en trouve une, elle est décrite dans la note `fildeau-F9-stocks.md`.
- Les décisions D-290 à D-299 sont proposées par l'agent et à valider par le client au premier usage.

## Questions pour le client

- Faut-il suivre plusieurs dépôts, ou le contenu des camions ?
- L'alerte doit-elle partir quand le stock atteint le seuil (choix de ce lot) ou seulement quand il passe en dessous ?
- Les prises sans intervention ni chantier (pour le camion) sont-elles utiles, ou faut-il toujours dire pour quoi ?
- Faudra-t-il des prix d'achat plus tard (hors de ce lot, jamais visibles des techniciens) ?
