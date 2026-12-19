# Research: Sous-traitants (lot F11)

Choix techniques du plan, avec leurs raisons et les variantes écartées. Les décisions D-305 à D-309 de `docs/project/decisions.md` en reprennent l'essentiel (« proposé (agent), à valider au premier usage »).

## R1 : L'entreprise dans la table des comptes (D-305)

**Decision** : nouvelle table `accounts.Company` ; trois colonnes facultatives sur les comptes : `company` (lien vers l'entreprise, `PROTECT`), `access_ends_on` (date) et `phone` (texte, 30 caractères). Une contrainte en base lie le rôle et ces champs (sous-traitant ⇔ entreprise et fin d'accès ; sous-traitant ⇒ `is_field_worker` faux). Le Répertoire montre et modifie les entreprises (`directory` importe déjà les comptes). Seuls les comptes écrivent la table (revue technique du plan, R7) : `Company.objects.for_name(name, trade, actor)` crée ou reprend l'entreprise par la clé du nom (deux créations simultanées : l'erreur d'unicité est relue dans un point de sauvegarde), `company.update_from(data, actor)` modifie et recalcule la clé (clé prise → erreur du formulaire) ; les vues de `subcontractors` et de `directory` les appellent ; journal `company.create`, `company.update`. La clé vient de `core.normalize.name_key` : `text` et `name_key` quittent `directory/normalize.py` pour le socle, une seule règle pour les deux applications (revue technique, R1).

**Rationale** : FR-002 demande que la règle « pas de sous-traitant sans entreprise ni fin d'accès » soit garantie par la base. Une contrainte `CHECK` ne voit que sa ligne : l'entreprise et la date doivent donc être sur la ligne du compte. Les comptes sont tout en bas des couches : un lien vers une table du répertoire inverserait l'ordre des couches et des migrations (`accounts` dépendrait de `directory`). Le téléphone d'une personne n'existe aujourd'hui que sur la fiche d'un employé (`staff`), que le sous-traitant n'a pas (FR-001).

**Alternatives considered** :
- Table `Company` dans `directory`, et un profil de sous-traitant (compte, entreprise, date) dans une table à part : la règle ne tiendrait que par les formulaires ou par un déclencheur SQL (non portable dans les tests, invisible dans les modèles).
- Entreprise comme simple texte sur le compte : pas de fiche, pas de liste de ses sous-traitants (FR-006), doublons d'écriture.
- Réutiliser les demandeurs du répertoire (clients) : mélangerait clients et fournisseurs, et un sous-traitant verrait l'arbre des clients.
- Chaque vue écrit la table (plan relu) : deux règles du doublon, et une erreur 500 pour deux créations simultanées du même nom (revue technique, R7).

## R2 : Une application `subcontractors` tout en haut (D-306)

**Decision** : nouvelle application `apps/subcontractors`, au-dessus de toutes les autres (après `notifications`). Elle importe les comptes, les chantiers, les groupes et les notifications ; aucune ne l'importe. Les apps du dessous ne nomment ses routes qu'à deux endroits fixés par le test des frontières : `core/sections.py` (onglet « Sous-traitants ») et `core/templates/base.html` (« Accueil » du sous-traitant).

**Rationale** : le lot relie des apps qui ne doivent pas se connaître (`tests/test_boundaries.py` : les chantiers n'importent pas les groupes, ni l'inverse). Une app du dessus porte ces liens sans toucher aux frontières existantes, comme `documents` en F8.

**Alternatives considered** : tout dans `accounts` (imports interdits des chantiers et des groupes) ; tout dans `worksites` (les chantiers importeraient les groupes : interdit) ; relier par le socle (`core` ne connaît aucune app métier).

## R3 : Liste fermée des pages et 403 par défaut (D-306)

**Decision** (revue technique du plan, R4) : `subcontractors/scope.py` déclare `OPEN_TO_SUBCONTRACTORS`, la liste fermée des noms de routes ouvertes au sous-traitant. `SubcontractorScopeMiddleware`, placé après `TwoFactorPolicyMiddleware`, s'applique au seul sous-traitant connecté dont l'accès court. Dans `process_view` : une vue publique passe ; `home` redirige vers son accueil ; une route hors de la liste répond 403. Dans `__call__` : toute réponse 404 devient la page 403 — adresse inconnue (que `process_view` ne voit jamais : Django résout l'adresse avant d'appeler les intergiciels de vue), objet absent ou étranger d'une route ouverte —, sauf la redirection vers l'adresse avec barre oblique (`CommonMiddleware`). Aucune lecture dans l'intergiciel. Chaque vue ouverte garde sa règle de l'objet, la seule : branche du sous-traitant de `worksites_visible_to`, `field_documents`, `membership_or_403`, équipe de l'étape pour l'annonce. Les autres rôles gardent leurs réponses (404 pour le technicien hors de ses chantiers, F5).

**Rationale** : le critère « 403 sur toute adresse hors de ses chantiers » doit tenir pour toutes les pages, y compris celles des lots futurs (F7, F12, F13, F15) : seule une liste fermée le garantit. Les vues existantes ouvertes à tout compte connecté (`authenticated` : groupes, profil, notifications, logo, recherche…) seraient sinon ouvertes au sous-traitant. Le passage de 404 à 403 au même endroit donne la même réponse (403) pour une adresse inconnue, un objet absent ou un objet étranger (FR-019, FR-020), sans recopier la règle d'objet des vues ni changer les réponses des chantiers (404) et des groupes (404 pour un groupe absent) aux autres rôles.

**Alternatives considered** :
- Politique « sous-traitant » ajoutée vue par vue : chaque oubli ouvre une page ; rien ne protège les pages des lots futurs.
- 403 au lieu de 404 pour tous (techniciens compris) : changerait F5 et ses tests sans besoin.
- Contrôle de l'objet de chaque route avant la vue (plan relu) : dix règles d'objet recopiées de leurs vues, à tenir d'accord avec elles ; une adresse inconnue répondait encore 404, contre FR-019 (revue technique, R4).
- Contrôle de l'objet dans chaque vue sans liste fermée : une page d'un lot futur serait ouverte.

## R4 : Fin d'accès contrôlée à chaque requête, sans tâche de nuit (D-303)

**Decision** : `User.access_open(today)` (vrai tant que `today <= access_ends_on`, jour de `Europe/Zurich`) ; `allows()` refuse tout à un sous-traitant dont l'accès est terminé ; le formulaire de connexion (`confirm_login_allowed`, appelé seulement après un mot de passe juste), la connexion en attente du code (`_valid_pending`) et `SessionPolicyMiddleware` (session ouverte) refusent avec le message de FR-011. Le compte reste actif. « Mettre fin à l'accès » : date à hier, `sessions_revoked_at`, appareils supprimés. La tâche de nuit existante (`purge_expired`) supprime les appareils des accès arrivés à leur fin.

**Rationale** : la coupure à minuit est exacte sans tâche planifiée (aucune étape serveur) ; le message clair n'est possible que si le compte reste actif (Django refuse un compte inactif avec le message générique) ; le contrôle lit le compte déjà chargé par la session, sans requête de plus.

**Alternatives considered** : désactiver les comptes chaque nuit (nouvelle minuterie sur le serveur, coupure en retard si elle échoue, message générique) ; date et heure de fin (rien dans la demande ne le justifie ; la date suffit).

## R5 : Double authentification sans délai (D-307)

**Decision** : `REQUIRED_ROLES` reçoit le rôle des sous-traitants ; délai nul pour ce rôle. Après un mot de passe juste, un sous-traitant sans application active n'est jamais refusé : sa session s'ouvre avec une date limite déjà passée, donc `session_policy` répond « restrict » et seules l'activation, le changement de mot de passe et la déconnexion restent ouverts. Le rappel dit « Activez la double authentification pour continuer. ». L'ordre des intergiciels donne le mot de passe provisoire d'abord, puis l'activation, puis la liste fermée.

**Rationale** : FR-009 (pas de délai de grâce) ; la règle de T2 (« refusé après la date limite ») bloquerait le sous-traitant pour toujours, puisque sa date limite est passée dès la première connexion. Le mécanisme « restrict » de T2 (D-162) fait déjà exactement ce qu'il faut ; seul le cas « refusé » change pour ce rôle.

**Alternatives considered** : activation demandée avant la session (nouvel écran public : surface d'attaque, doublon de T2) ; délai d'un jour (contraire à FR-009).

## R6 : Groupe du chantier par signal et réconciliation (D-308)

**Decision** : les services des chantiers (`add_step`, `update_step` quand l'équipe change, `remove_step`, `cancel`, `restore`) envoient le signal `team_changed` avec le chantier et la personne qui agit, dans leur transaction. Un test en tableau vérifie chaque service, et une garde liste les fonctions publiques de `worksites.services` (une fonction nouvelle doit être classée « envoie » ou « n'envoie pas »). `subcontractors/groups.py` le reçoit : le verrou de la ligne du chantier, déjà pris par le service, sérialise (la réconciliation le prend elle-même seulement hors d'un service) ; liste des sous-traitants voulus (comptes actifs au sens de `is_active`, dans l'équipe d'une étape non retirée d'un chantier non annulé ; la fin d'accès ne change rien) ; création du groupe au premier (lien `WorksiteGroup`, nom « numéro · nom du chantier » coupé pour tenir dans 60 caractères avec son suffixe, « (2) »… si le nom est pris, chaque essai dans un point de sauvegarde ; responsable, équipe par défaut et équipes des étapes, comptes actifs seulement), ajouts et retraits ensuite. Un sous-traitant lit le groupe depuis la date d'ajout de son appartenance (dernière page, relève, plus anciens, aperçu de la liste, fichiers) ; les employés gardent toute la conversation (revue technique, R5). Trois services nouveaux des groupes (`linked_create`, `linked_add`, `linked_remove`) écrivent les lignes d'information et les notifications habituelles sans les contrôles « gère le groupe » et « groupe actif » ; un test vérifie que seule `subcontractors` les appelle. Les gestes à la main refusent un sous-traitant (liste des comptes proposés, création, ajout, retrait).

**Rationale** : la réconciliation recalcule tout à chaque changement : elle est idempotente, juste après une course (verrou) et ne dépend pas de l'ordre des changements. Un retrait d'équipe doit retirer le sous-traitant du groupe tout de suite (cloisonnement, TM-074), même si le groupe est archivé ou si la personne du bureau ne gère pas ce groupe.

**Alternatives considered** : un groupe par sous-traitant (B-59 dans la spécification 012 ; question au client, D-301) ; réconciliation périodique (retard du retrait) ; les chantiers appellent les groupes (frontière interdite) ; réutiliser `add_members` / `remove_member` (refus « groupe archivé », « vous ne gérez pas ce groupe ») ; toute la conversation pour le sous-traitant comme pour un employé (FR-002b du lot 012 : il lirait les échanges d'avant son arrivée, revue technique R5).

## R7 : Fiche du chantier et fin annoncée (D-302, D-309)

**Decision** : le sous-traitant voit la fiche et la liste du terrain ; il ne termine ni ne rouvre une étape (`can_act_on_step` faux) ; le choix de l'étape d'une photo ou d'une observation ne propose que ses étapes ; aucun encadré de la fiche ne lui est montré sauf inscription explicite (`register(maker, *, subcontractors=False)`) : documents de l'immeuble (F8), stock (F9) et encadrés des lots futurs restent cachés (revue technique, R3). Le bureau ne le propose que dans l'équipe d'une étape (`step_people`), jamais comme responsable ni dans l'équipe par défaut, qui donnent tout le chantier (revue technique, R2). La fin annoncée tient en quatre colonnes facultatives de l'étape (`announced_end`, `announced_note`, `announced_by`, `announced_at`, tout ou rien) : l'étape montre la dernière annonce ; chaque annonce est au journal (`worksite.step_announce`, ancienne et nouvelle date) ; le signal `end_announced` fait écrire une ligne dans le groupe du chantier.

**Rationale** : la spécification ne demande que la dernière annonce à l'écran (FR-025) ; l'historique est déjà dans le journal ; quatre colonnes facultatives suffisent et restent compatibles avec la version en service.

**Alternatives considered** : table des annonces (historique à l'écran que personne n'a demandé) ; annonce qui change la date de fin de l'étape (la date du bureau décide du planning : le bureau garde la main, D-302).

## R8 : Planning du bureau

**Decision** : `office_week` ajoute, après les lignes des employés, une ligne par sous-traitant qui a une étape dans la semaine (comptes lus en une requête avec leur entreprise), triées par nom ; le nom de l'entreprise suit le nom, entre parenthèses, à la place des remarques des intervenants (« compte désactivé ») : sur la carte étroite du tableau de bord, il passe sous le nom ; les couleurs viennent du mécanisme des intervenants (`colors.markers`), calculées en une fois pour toutes les lignes. Le mois et le jour, qui ajoutent déjà les personnes des étapes, placent les sous-traitants après les employés, avec leur entreprise (même remarque). Le compte et l'entreprise viennent avec l'étape (lecture des équipes) : aucune lecture de plus.

**Rationale** : aujourd'hui `office_week` ne garde que les barres des lignes existantes (techniciens actifs et affectés) : les étapes d'un sous-traitant disparaîtraient de la semaine et du tableau de bord.

**Alternatives considered** : ligne « Sous-traitants » commune (barres mêlées, illisible) ; une ligne pour chaque sous-traitant actif même sans étape (FR-029 l'exclut).

## R9 : Accueil, menus et profil

**Decision** : route `subcontractors:home` (`/sous-traitant/`, politique nouvelle `subcontractor`) ; la liste fermée redirige `home` vers elle (connexion, adresse tapée). Cartes au style de l'accueil du technicien (s1-07). `base.html` reçoit une branche « sous-traitant » (menu et onglets du bas) ; le profil montre l'entreprise et la fin d'accès, sans « Mes congés ». Les pages du personnel ne le comptent jamais : `User.objects.staff()` (tout compte sauf les sous-traitants) sert « Employés » et son groupe de la recherche globale, « Congés », les fiches d'employé et de compte (404) et le signal des employés (revue technique, R6).

**Rationale** : l'accueil du technicien parle d'interventions, d'heures et de « Démarrer » : rien de cela ne concerne le sous-traitant ; l'accueil appartient à `interventions`, qui ne peut pas nommer les routes de l'app du dessus.

**Alternatives considered** : brancher l'accueil du technicien sur le rôle (les chantiers et les groupes entreraient dans `interventions`) ; servir l'accueil du sous-traitant à « / » depuis l'intergiciel, sans redirection (route invisible pour l'inventaire des politiques).

## R10 : Notifications et défense en profondeur

**Decision** : `notify`, `notify_chat_message` et `notify_chat_added` écartent les comptes dont l'accès est terminé (filtre fourni par les comptes) ; les notifications qui ne viennent pas des groupes ne visent jamais un sous-traitant (leurs destinataires sont le bureau, la Direction ou des techniciens : vérifié par un test pour chaque sorte) ; « Mettre fin à l'accès » et la tâche de nuit suppriment ses appareils. Interventions, documents et recherche ne rendent rien à un sous-traitant : leurs filtres existants n'ouvrent rien à un compte qui n'est ni du bureau ni du terrain (contrôlé par des tests).

**Rationale** : FR-012 et FR-022 ; la liste fermée protège les pages, ces filtres protègent les données si une page s'ouvrait par erreur.

**Alternatives considered** : désinscrire les appareils seulement la nuit (une notification pourrait partir entre « Mettre fin » et la nuit) ; filtrer à l'envoi push seulement (la notification resterait visible à la reconnexion).
