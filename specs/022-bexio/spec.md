# Feature Specification: bexio : brouillons de factures, contacts et état des factures

**Feature Branch**: `f13-bexio` (lot F13 du programme complet ; dossier `specs/022-bexio/`)

**Created**: 2026-12-22

**Status**: Spécifiée et clarifiée le 22.12.2026 (décisions D-380 à D-384, proposées par l'agent, à valider au premier usage).

**Input**: Lot F13 du programme (`docs/plans/backlog.md`, section « F13 — bexio ») : préparer les factures dans bexio sans ressaisie et y relire leur état (D-110, besoin B-58). bexio garde les devis, les factures et la comptabilité ; Fildeau n'y crée que des brouillons de factures et, sur demande, des contacts. Aujourd'hui, la référence de la facture bexio se saisit à la main (D-045) : cela reste possible. Développé et recetté contre un faux serveur bexio local ; l'accès réel ne sert qu'à l'activation, faite plus tard par JP. Documentation publique de bexio lue le 22.12.2026 (pages citées dans `research.md`).

## Clarifications

### Session 2026-12-22

- Q: Quels états d'une facture dans bexio font passer l'intervention ou le chantier à « Facturée » ? → A: émise (en attente de paiement), payée, payée en partie ou impayée : « Facturée » avec le numéro de la facture ; encore brouillon : rien ne change ; annulée : signalé, reste à facturer ; remise en brouillon après « Facturée » : Fildeau garde « Facturée » et signale l'écart (D-382).
- Q: Que fait Fildeau si les heures, le matériel, les travaux ou le destinataire changent après la préparation du brouillon ? → A: il le signale seulement sur la ligne d'« À facturer », avec ce qui a changé ; le bureau corrige dans bexio ; Fildeau ne réécrit ni ne supprime jamais un brouillon (D-381).
- Q: Comment le rapport PDF de l'intervention accompagne-t-il le brouillon, puisque l'API publique de bexio ne documente aucune pièce jointe de facture ? → A: Fildeau ne dépose rien dans bexio ; la ligne d'« À facturer » propose « Rapport PDF » à télécharger, que le bureau joint à l'envoi dans bexio ; aucun droit « fichiers » n'est demandé (D-380).
- Q: Que veut dire « acomptes rapprochés de bexio » ? → A: lecture seule : pour chaque acompte qui porte une référence, Fildeau lit la facture bexio de même numéro et montre son état (payée et date, en attente, introuvable, montant différent) ; rien n'est créé ni corrigé, ni dans Fildeau ni dans bexio (D-383).
- Q: Quelle forme prend la ligne d'heures du brouillon ? → A: une seule ligne au total des heures facturables du lot F6, sur l'article de main-d'œuvre, en heures décimales au centième (2 h 30 → 2,5) ; les dates des travaux sont dans la ligne de rappel ; aucun nom d'employé (D-384).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - La Direction relie le compte bexio de l'entreprise (Priority: P1)

Camille Exemple (Direction) ouvre Paramètres, onglet « bexio ». Elle clique « Relier bexio » : bexio lui montre la liste des droits demandés, elle accepte dans bexio et revient dans Fildeau, qui affiche « Relié au compte bexio Exemple Sanitaire SA, par Camille Exemple, le 22.12.2026 ». Elle choisit ensuite l'article de main-d'œuvre de bexio qui portera les heures. Plus tard, elle peut « Déconnecter » : Fildeau oublie aussitôt l'accès et n'appelle plus bexio.

**Why this priority**: sans connexion, aucune autre histoire n'existe ; la connexion porte aussi l'essentiel du risque (accès à la facturation de l'entreprise).

**Independent Test**: contre le faux serveur bexio : relier, lire l'état, choisir l'article, déconnecter ; vérifier qu'après la déconnexion aucun accès n'est gardé et qu'aucune requête ne part plus.

**Acceptance Scenarios**:

1. **Given** l'activation faite sur le serveur et aucun compte relié, **When** la Direction ouvre l'onglet « bexio », **Then** elle voit « Non relié », la liste des droits qui seront demandés en français simple, et le bouton « Relier bexio ».
2. **Given** la Direction a cliqué « Relier bexio », **When** elle accepte dans bexio, **Then** Fildeau affiche le nom du compte bexio, qui l'a relié et quand ; le journal note « bexio relié » sans aucun secret.
3. **Given** la Direction refuse ou annule dans bexio, ou le retour ne correspond pas à sa demande, **When** elle revient dans Fildeau, **Then** rien n'est enregistré et un message dit que la connexion n'a pas été faite.
4. **Given** un compte relié, **When** la Direction clique « Déconnecter » et confirme, **Then** l'accès est effacé tout de suite, l'onglet montre « Non relié », le journal note « bexio déconnecté » ; les liens de contacts et les numéros des brouillons déjà préparés restent visibles dans Fildeau, mais aucune action bexio n'est plus proposée.
5. **Given** un compte relié, **When** la Direction choisit l'article de main-d'œuvre dans la liste des articles de bexio, **Then** son code et son nom sont enregistrés et montrés ; tant qu'aucun article n'est choisi, préparer une facture avec des heures est refusé avec un message qui dit quoi faire.
6. **Given** le Bureau, un technicien ou un sous-traitant, **When** il ouvre l'adresse de l'onglet « bexio », du retour de bexio ou de la déconnexion, **Then** l'accès est refusé côté serveur.
7. **Given** l'activation n'est pas faite (aucun secret posé sur le serveur), **When** n'importe qui utilise Fildeau, **Then** rien de bexio n'apparaît (ni onglet, ni bouton, ni message), aucune requête ne part vers bexio et la référence de facture se saisit à la main comme aujourd'hui.

---

### User Story 2 - Le bureau prépare la facture d'une intervention dans bexio (Priority: P1)

Sacha Exemple (Bureau) ouvre « À facturer ». Sur une intervention terminée, il clique « Préparer la facture dans bexio ». Fildeau crée dans bexio un brouillon pour le destinataire de la facture, avec les heures facturables sur l'article de main-d'œuvre, le matériel en lignes de texte (quantité, unité, libellé, sans prix) et une ligne qui rappelle l'intervention (numéro, lieu, dates des travaux). La ligne d'« À facturer » montre « Brouillon bexio préparé le 22.12.2026 par Sacha Exemple » avec son numéro. Sacha télécharge au besoin le « Rapport PDF » de l'intervention depuis la même ligne, termine le brouillon dans bexio (prix, textes), y joint le rapport et l'envoie depuis bexio.

**Why this priority**: c'est le gain annoncé du lot : plus de ressaisie des heures ni du matériel.

**Independent Test**: contre le faux serveur bexio : préparer le brouillon d'une intervention fictive et relire ce que le faux serveur a reçu (contact, lignes, quantités, textes) ; cliquer deux fois, ou à deux, ou relancer après une coupure : un seul brouillon existe.

**Acceptance Scenarios**:

1. **Given** une intervention « Terminée » dont le destinataire de la facture est relié à un contact bexio, et un article de main-d'œuvre choisi, **When** le bureau clique « Préparer la facture dans bexio », **Then** un seul brouillon est créé pour ce contact, avec une ligne d'heures (heures facturables du lot F6, sur l'article choisi), une ligne de texte par ligne de matériel encore présente, et une ligne de texte qui rappelle l'intervention ; aucun prix ni montant venant de Fildeau n'est envoyé : la ligne d'heures reprend le prix et la TVA de l'article tels que bexio les donne.
2. **Given** un brouillon déjà préparé pour cette intervention, **When** quelqu'un clique encore « Préparer » (même à deux en même temps, ou après une réponse perdue), **Then** aucun second brouillon n'est créé : Fildeau retrouve et montre le brouillon existant.
3. **Given** le destinataire de la facture n'est relié à aucun contact bexio, **When** le bureau clique « Préparer », **Then** Fildeau ne crée rien et propose d'abord de relier ou de créer le contact (histoire 3).
4. **Given** une intervention sans heure facturable et sans matériel, **When** le bureau prépare le brouillon, **Then** le brouillon ne porte que la ligne de rappel et un message dit qu'il n'y avait ni heure ni matériel à reprendre.
5. **Given** le brouillon préparé, **When** les heures ou le matériel changent ensuite dans Fildeau, **Then** la ligne d'« À facturer » signale « Modifiée depuis la préparation du brouillon » ; ce qui est déjà dans bexio n'est pas réécrit par Fildeau.
6. **Given** l'intervention, **Then** elle reste « Terminée » (donc dans « À facturer ») tant que bexio ne dit pas que la facture est émise ; la saisie à la main de la référence reste possible comme aujourd'hui.

---

### User Story 3 - Relier le répertoire aux contacts bexio (Priority: P1)

Sur la fiche d'un demandeur du répertoire (régie, propriétaire, particulier, administration), ou au moment de préparer une facture, le bureau cherche le contact dans bexio par son nom ; Fildeau montre les contacts trouvés avec leur numéro, leur adresse et leur e-mail. Le bureau choisit le bon contact et confirme. S'il n'existe pas, le bureau le crée dans bexio à partir de la fiche, après avoir relu ce qui sera envoyé.

**Why this priority**: un brouillon ne peut viser que le bon contact ; une erreur de destinataire est la faute la plus coûteuse du lot.

**Independent Test**: contre le faux serveur bexio : chercher un nom avec zéro, un et plusieurs résultats ; relier, défaire le lien, créer un contact ; vérifier qu'aucun lien n'est fait sans confirmation humaine.

**Acceptance Scenarios**:

1. **Given** un demandeur non relié, **When** le bureau cherche son nom, **Then** Fildeau montre au plus 20 contacts bexio avec numéro, nom, adresse et e-mail, et rien n'est relié tant que le bureau n'a pas choisi et confirmé.
2. **Given** plusieurs contacts de même nom, **Then** Fildeau le signale (« 3 contacts portent ce nom : vérifiez l'adresse ») et ne choisit jamais à la place du bureau.
3. **Given** aucun contact trouvé, **When** le bureau clique « Créer dans bexio », **Then** Fildeau montre ce qui sera envoyé (type entreprise ou personne, nom, adresse, e-mail, téléphone), crée le contact après confirmation et relie la fiche.
4. **Given** un demandeur relié, **When** le bureau défait le lien ou en choisit un autre, **Then** le changement est noté au journal ; les brouillons déjà préparés gardent leur contact dans bexio.
5. **Given** un contact relié supprimé ou fusionné dans bexio, **When** Fildeau s'en sert, **Then** il le dit (« Contact introuvable dans bexio : reliez de nouveau la fiche ») et ne crée rien.

---

### User Story 4 - L'état des factures revient tout seul dans Fildeau (Priority: P1)

Chaque nuit, et quand le bureau clique « Relire bexio maintenant », Fildeau relit dans bexio les brouillons qu'il a préparés. Une facture émise fait passer l'intervention ou le chantier à « Facturée » avec le numéro de la facture, exactement comme la saisie à la main d'aujourd'hui. Un brouillon supprimé ou une facture annulée dans bexio est signalé sur la ligne d'« À facturer ».

**Why this priority**: sans ce retour, le bureau devrait encore recopier les numéros de facture ; c'est le second critère d'acceptation du backlog.

**Independent Test**: contre le faux serveur bexio : faire passer un brouillon à « émise », « payée », « annulée », ou le supprimer ; lancer la relecture ; vérifier l'état de l'intervention, le numéro et le journal.

**Acceptance Scenarios**:

1. **Given** un brouillon préparé, **When** la facture est émise dans bexio (en attente de paiement, payée, payée en partie ou impayée) et que Fildeau relit bexio, **Then** l'intervention ou le chantier passe « Facturée » avec le numéro de la facture bexio ; le journal dit « Facturée d'après bexio ».
2. **Given** un brouillon encore brouillon dans bexio, **Then** rien ne change.
3. **Given** une facture annulée dans bexio ou un brouillon supprimé, **When** Fildeau relit bexio, **Then** la ligne d'« À facturer » le signale, l'intervention reste « Terminée » et le bureau peut préparer un nouveau brouillon.
4. **Given** une référence déjà saisie à la main, **When** bexio donne un autre numéro, **Then** Fildeau ne l'écrase pas et signale la différence.
5. **Given** bexio injoignable pendant la relecture de nuit, **Then** rien ne change dans Fildeau, le problème est noté dans l'état de la connexion, et la relecture suivante reprend tout.

---

### User Story 5 - La facture d'un chantier terminé (Priority: P2)

Pour un chantier terminé, présent dans « À facturer » (lot F7), le bureau prépare aussi un brouillon dans bexio : contact du client du chantier, ligne de rappel (chantier, référence du devis), travaux supplémentaires classés « À facturer » en lignes de texte, acomptes déjà reçus rappelés en lignes de texte avec leur référence. Les montants et les prix se règlent dans bexio.

**Why this priority**: moins fréquent que les interventions, mais même gain et même risque.

**Independent Test**: contre le faux serveur bexio : préparer le brouillon d'un chantier fictif terminé, avec deux travaux à facturer, un non facturable et un acompte ; relire ce qu'a reçu le faux serveur.

**Acceptance Scenarios**:

1. **Given** un chantier terminé avec travaux supplémentaires classés, **When** le bureau prépare le brouillon, **Then** seuls les travaux classés « À facturer » y figurent, en lignes de texte, sans prix ; les « Non facturable » et « À classer » n'y figurent pas.
2. **Given** le brouillon du chantier émis dans bexio, **When** Fildeau relit bexio, **Then** le chantier passe « Facturé » avec le numéro, comme la saisie à la main du lot F7.

---

### User Story 6 - Les devis acceptés proposés à la création d'un chantier (Priority: P3)

Quand le bureau crée un chantier, Fildeau propose les devis acceptés dans bexio qui ne sont encore liés à aucun chantier : numéro, titre, contact, montant. En choisir un remplit la référence du devis, le nom proposé du chantier, le montant du devis et, si le contact bexio est relié à un demandeur, le client. Le bureau relit et enregistre.

**Why this priority**: confort, pas indispensable : le chantier se crée déjà à la main.

**Independent Test**: contre le faux serveur bexio : deux devis acceptés, un refusé, un déjà utilisé ; seuls les deux premiers sont proposés.

**Acceptance Scenarios**:

1. **Given** des devis acceptés dans bexio, **When** le bureau ouvre la création d'un chantier, **Then** il voit au plus 20 devis acceptés non encore liés, les plus récents d'abord, et peut les ignorer.
2. **Given** un devis choisi dont le contact n'est relié à aucun demandeur, **Then** Fildeau le dit et laisse choisir le client à la main.
3. **Given** bexio injoignable, **Then** la création du chantier fonctionne comme aujourd'hui, avec un message discret « Devis bexio indisponibles pour le moment ».

---

### User Story 7 - Les acomptes rapprochés de bexio (Priority: P3)

Sur la carte « Suivi financier » d'un chantier (lot F7), chaque acompte qui porte une référence de facture bexio montre ce que bexio en dit : payé (et quand), en attente, introuvable, ou montant différent.

**Why this priority**: contrôle utile mais secondaire ; lecture seule.

**Independent Test**: contre le faux serveur bexio : un acompte payé, un en attente, une référence inconnue, un montant différent.

**Acceptance Scenarios**:

1. **Given** un acompte avec une référence trouvée dans bexio, **When** Fildeau relit bexio, **Then** la carte montre l'état bexio de cette facture et sa date de paiement s'il y en a une.
2. **Given** un montant différent entre Fildeau et bexio, **Then** la carte le signale sans rien corriger.
3. **Given** un technicien ou un sous-traitant, **Then** rien de ce rapprochement ne lui est jamais montré.

---

### User Story 8 - Une panne de bexio n'arrête rien d'autre (Priority: P1)

bexio peut être en panne, lent, en maintenance, refuser l'accès (jeton expiré ou retiré) ou demander d'attendre (trop de requêtes). Dans tous les cas, le reste de Fildeau fonctionne normalement, l'action bexio en cours se termine vite avec un message clair, et l'état de la connexion dit ce qui se passe.

**Why this priority**: critère d'acceptation du backlog ; Fildeau sert d'abord au travail de tous les jours.

**Independent Test**: contre le faux serveur bexio réglé pour répondre lentement, en erreur, en maintenance, « trop de requêtes » ou « jeton invalide » : chaque action bexio échoue proprement et vite, les autres pages restent normales.

**Acceptance Scenarios**:

1. **Given** bexio ne répond pas, **When** le bureau prépare un brouillon, **Then** il obtient en 15 secondes au plus « bexio ne répond pas : réessayez plus tard ; rien n'a été créé » (ou, si le brouillon a pu être créé, Fildeau le retrouve à la tentative suivante sans doublon).
2. **Given** bexio demande d'attendre, **Then** Fildeau n'envoie plus aucune requête avant le délai indiqué et dit combien de temps attendre.
3. **Given** l'accès refusé par bexio (jeton expiré qui ne se renouvelle pas, ou retiré dans bexio), **Then** l'onglet « bexio » montre « Connexion à renouveler » à la Direction, et le bureau lit « bexio est à reconnecter par la Direction ».
4. **Given** n'importe quelle panne de bexio, **Then** aucune autre page de Fildeau n'attend bexio, et aucun secret, aucune réponse brute de bexio n'apparaît dans une page, un message ou un journal.

---

### Edge Cases

- Deux personnes cliquent « Préparer » en même temps pour la même intervention : un seul brouillon.
- La réponse de bexio se perd après la création du brouillon (coupure) : la tentative suivante retrouve le brouillon grâce à la référence Fildeau gardée dans bexio, sans doublon.
- Le destinataire de la facture change dans Fildeau après la préparation : signalé comme une modification ; le brouillon existant n'est pas déplacé.
- L'article de main-d'œuvre est supprimé ou désactivé dans bexio : la préparation échoue avec un message qui renvoie la Direction à l'onglet « bexio ».
- Plus de lignes que bexio n'en conseille à la création (150) : le matériel au-delà est regroupé en une ligne de texte finale qui le dit.
- Quantités et heures : au plus 2 décimales, toujours sous la limite de bexio (6 décimales).
- Facture émise puis remise en brouillon dans bexio : Fildeau garde « Facturée » (comme une saisie à la main) et signale l'écart au bureau.
- Intervention annulée ou déclarée « Non facturable » dans Fildeau alors qu'un brouillon existe : signalé ; Fildeau ne supprime jamais rien dans bexio.
- Compte bexio relié par une personne qui quitte l'entreprise ou perd ses droits dans bexio : l'accès échoue ; « Connexion à renouveler ».
- Accès non renouvelé pendant un an : bexio le ferme ; même cas.
- Secrets d'activation retirés du serveur alors qu'un compte était relié : Fildeau se comporte comme non activé et n'utilise plus l'accès gardé.
- Changement de la clé du serveur qui protège les secrets : l'accès gardé reste lisible pendant la rotation (comme la double authentification), sinon « Connexion à renouveler ».
- Texte saisi dans Fildeau (libellés, noms) contenant des caractères spéciaux ou très long : envoyé tel quel comme texte, coupé à la longueur admise avec un signe de coupure.

## Requirements *(mandatory)*

### Functional Requirements

**Activation et connexion**

- **FR-001**: Tant que les secrets d'activation ne sont pas posés sur le serveur, le système DOIT se comporter exactement comme aujourd'hui : aucun élément de la liaison bexio dans les pages (seul le lien « Facturer » vers la page « Nouvelle facture » de bexio, qui n'envoie rien, y est toujours : FR-009a), aucune adresse bexio active (réponse « introuvable »), aucune requête vers bexio, saisie à la main de la référence de facture.
- **FR-002**: Le système DOIT permettre à la Direction seule de relier un compte bexio, une seule entreprise à la fois, par l'autorisation donnée dans bexio, avec une protection contre les retours qui ne correspondent pas à une demande en cours.
- **FR-003**: Le système DOIT demander à bexio uniquement les droits nécessaires aux fonctions du lot (lire et créer des contacts, créer et lire des factures, lire les devis, lire les articles, rester relié hors session), et les montrer en français à la Direction avant la connexion.
- **FR-004**: Le système DOIT garder l'accès à bexio chiffré au repos, avec le même mécanisme et la même rotation de clé que la double authentification, et ne jamais l'écrire dans un journal, une page, un message d'erreur, un export ou une sauvegarde en clair.
- **FR-005**: « Déconnecter » DOIT effacer immédiatement tout l'accès gardé ; aucune requête vers bexio ne part ensuite tant que la Direction n'a pas relié de nouveau un compte.
- **FR-006**: L'onglet « bexio » DOIT montrer : relié ou non, nom du compte bexio, qui l'a relié et quand, dernière relecture réussie, dernier problème (date et explication en français), article de main-d'œuvre choisi.
- **FR-007**: Les adresses de bexio (autorisation, jeton, API) DOIVENT être fixées dans le code ; aucune adresse de bexio ne vient d'une saisie, d'une réponse ou d'un réglage.
- **FR-008**: La Direction DOIT pouvoir choisir l'article de main-d'œuvre parmi les articles de bexio, cherchés comme un contact (FR-010) ; sans article choisi, préparer un brouillon qui a des heures DOIT être refusé avec un message qui dit quoi faire.
- **FR-009a** (D-865, retour du client) : « Facturer », sur « À facturer » (interventions et chantiers terminés) et sur les écrans d'un chantier (spec 020, FR-031, D-871), DOIT ouvrir la page « Nouvelle facture » de bexio dans un nouvel onglet, liaison activée ou non, sans aucune donnée dans l'adresse ; « Noter la facture », à côté, DOIT mener à la saisie de la référence. Bureau et Direction seulement. L'adresse exacte, une fois connecté, est à confirmer par le client.

**Contacts**

- **FR-010**: Le Bureau et la Direction DOIVENT pouvoir chercher un contact bexio par nom depuis la fiche d'un demandeur ou depuis la préparation d'un brouillon, voir au plus 20 résultats avec numéro, nom, adresse et e-mail, et relier la fiche à un contact après confirmation. La liste suit la frappe (dès deux lettres, une demi-seconde après la dernière : bexio compte les demandes) et un bouton « Chercher » reste ; sans résultat, elle le dit ; un refus ou une panne de bexio se lit à la place des résultats, jamais « aucun » (recette du 22.12.2026, R21-6 et R57-12).
- **FR-011**: Le système NE DOIT JAMAIS relier une fiche à un contact sans le choix explicite d'une personne ; plusieurs contacts de même nom DOIVENT être signalés comme tels.
- **FR-012**: Le Bureau et la Direction DOIVENT pouvoir créer dans bexio le contact d'un demandeur, après avoir vu ce qui sera envoyé ; la fiche est alors reliée à ce contact.
- **FR-013**: Le Bureau et la Direction DOIVENT pouvoir défaire ou changer le lien d'une fiche ; chaque changement est noté au journal (qui, quand, ancien et nouveau numéro de contact).

**Brouillons de factures**

- **FR-020**: Depuis « À facturer », le Bureau et la Direction DOIVENT pouvoir préparer un brouillon de facture dans bexio pour une intervention « Terminée » ou un chantier terminé non facturé.
- **FR-021**: Le brouillon d'une intervention DOIT viser le contact relié au destinataire de la facture de l'intervention et contenir : une seule ligne d'heures (total des heures facturables du lot F6, en heures décimales au centième, sur l'article de main-d'œuvre, sans nom d'employé), une ligne de texte par ligne de matériel présente (quantité, unité, libellé), une ligne de texte de rappel (numéro de l'intervention, lieu, dates des travaux) ; aucun prix ni montant gardé ou saisi dans Fildeau n'est envoyé : la ligne d'heures reprend le prix, la TVA et l'unité de l'article de main-d'œuvre tels que bexio les donne au moment de la préparation.
- **FR-022**: Le brouillon d'un chantier DOIT viser le contact relié au client du chantier et contenir : une ligne de rappel (numéro et nom du chantier, référence du devis), une ligne de texte par travail supplémentaire classé « À facturer », une ligne de texte par acompte enregistré (date, référence) ; aucun prix ni montant gardé ou saisi dans Fildeau n'est envoyé.
- **FR-023**: Le système NE DOIT JAMAIS créer deux brouillons pour la même intervention ou le même chantier, y compris lors de clics répétés, de demandes simultanées ou d'une reprise après une réponse perdue : chaque brouillon porte dans bexio une référence Fildeau unique, et le système la cherche avant toute création.
- **FR-024**: Après la préparation, la ligne d'« À facturer » DOIT montrer le numéro du brouillon bexio, qui l'a préparé et quand, et, pour une intervention, le lien « Rapport PDF » à télécharger pour l'envoi depuis bexio ; Fildeau ne dépose aucun fichier dans bexio (D-380).
- **FR-025**: Si les heures, le matériel, les travaux à facturer ou le destinataire changent après la préparation, la ligne DOIT le signaler en disant ce qui a changé ; le système NE DOIT PAS réécrire ni supprimer ce qui est dans bexio (D-381).
- **FR-026**: Le système NE DOIT JAMAIS envoyer, émettre, annuler ni supprimer une facture dans bexio : il crée seulement des brouillons, et des contacts sur demande.
- **FR-027**: La saisie à la main de la référence de facture (D-045) DOIT rester possible, que bexio soit relié ou non.

**Relecture de l'état des factures**

- **FR-030**: Chaque nuit, et à la demande du Bureau ou de la Direction (« Relire bexio maintenant »), le système DOIT relire dans bexio les brouillons qu'il a préparés et qui ne sont pas encore « Facturée ».
- **FR-031**: Une facture émise dans bexio (en attente de paiement, payée, payée en partie, impayée) DOIT faire passer l'intervention à « Facturée », ou le chantier à facturé, avec le numéro de la facture bexio, par les mêmes règles que la saisie à la main (journal, références en double signalées).
- **FR-032**: Un brouillon supprimé ou une facture annulée dans bexio DOIT être signalé sur la ligne d'« À facturer », sans changer l'état dans Fildeau, et un nouveau brouillon DOIT alors pouvoir être préparé.
- **FR-033**: Une référence déjà saisie à la main NE DOIT PAS être écrasée ; une différence avec bexio DOIT être signalée.
- **FR-034**: Une facture remise en brouillon dans bexio après le passage à « Facturée » NE DOIT PAS ramener l'intervention ou le chantier en arrière : Fildeau garde « Facturée » et signale l'écart au bureau (D-382).

**Devis et acomptes**

- **FR-040**: À la création d'un chantier, le système DOIT proposer au Bureau et à la Direction au plus 20 devis acceptés dans bexio non encore liés à un chantier (numéro, titre, contact, montant) ; en choisir un pré-remplit la référence du devis, le nom proposé, le montant du devis et le client si le contact est relié ; rien n'est enregistré sans confirmation.
- **FR-041**: Un devis déjà lié à un chantier NE DOIT plus être proposé.
- **FR-042**: Sur la carte « Suivi financier » d'un chantier, chaque acompte avec une référence bexio DOIT montrer l'état bexio de la facture de même numéro (payée et date, en attente, introuvable, montant différent), en lecture seule : rien n'est créé ni corrigé, ni dans Fildeau ni dans bexio (D-383).

**Pannes et limites de bexio**

- **FR-050**: Aucune page ni action de Fildeau sans rapport avec bexio NE DOIT attendre bexio ; une action bexio DOIT se terminer en 15 secondes au plus avec un message clair.
- **FR-051**: Quand bexio demande d'attendre (trop de requêtes), le système NE DOIT envoyer aucune nouvelle requête avant le délai indiqué, et DOIT le dire.
- **FR-052**: Un accès refusé par bexio DOIT mettre la connexion à l'état « Connexion à renouveler », visible par la Direction, et expliqué au Bureau.
- **FR-053**: Aucun message montré, journal ou erreur NE DOIT contenir de secret, de jeton, ni la réponse brute de bexio ; les messages sont en français simple et disent quoi faire.
- **FR-054**: Une panne pendant la relecture de nuit NE DOIT rien changer dans Fildeau ; la relecture suivante reprend tout. Une facture que bexio ne sait pas rendre, seule, NE DOIT PAS empêcher de relire les autres (D-887).

**Droits**

- **FR-060**: L'onglet « bexio », la connexion, la déconnexion et le choix de l'article DOIVENT être réservés à la Direction, contrôlés côté serveur.
- **FR-061**: La préparation des brouillons, les liens de contacts, la relecture à la demande, les devis proposés et le rapprochement des acomptes DOIVENT être réservés au Bureau et à la Direction, contrôlés côté serveur.
- **FR-062**: Un technicien et un sous-traitant NE DOIVENT accéder à rien de bexio (pages, adresses, boutons, numéros de brouillon, états de facture, rapprochements), avec des essais négatifs sur chaque adresse.

**Journal, documents et activation**

- **FR-070**: Chaque action bexio (relier, déconnecter, choisir l'article, relier ou créer un contact, préparer un brouillon, passage à « Facturée » d'après bexio) DOIT être notée au journal avec qui, quand et le numéro bexio concerné, sans montant ni secret.
- **FR-071**: Le runbook DOIT contenir une page d'activation pour JP : ce qu'il vérifie (offre bexio et accès à l'API, conditions d'utilisation), ce qu'il enregistre chez bexio (application, adresse de retour), ce qu'il pose sur le serveur (noms des secrets, jamais leur valeur), l'ordre des étapes, le contrôle à faire après, et comment tout retirer.
- **FR-072**: Les hypothèses sur l'API qui n'ont pas pu être lues dans la documentation publique DOIVENT être listées avec le contrôle à faire à l'activation.

### Key Entities *(include if feature involves data)*

- **Connexion bexio** : une au plus ; compte bexio relié (identifiant et nom de l'entreprise), relié par, relié le, accès chiffré, dernière relecture réussie, dernier problème (date, explication), état (non relié, relié, à renouveler), article de main-d'œuvre (identifiant, code, nom).
- **Lien de contact** : un demandeur du répertoire ↔ un contact bexio (identifiant, numéro, nom au moment du lien), relié par et le.
- **Brouillon bexio** : pour une intervention ou un chantier ; identifiant et numéro bexio, référence Fildeau unique, préparé par et le, empreinte de ce qui a été envoyé (pour signaler les modifications), dernier état lu dans bexio et sa date, problème signalé.
- **Devis lié** : un chantier dont la référence du devis (lot F5) est le numéro d'un devis bexio ; aucun enregistrement de plus (research.md R10).
- **Rapprochement d'acompte** : un acompte du lot F7 ↔ l'état lu dans bexio de la facture de même référence (état, date de paiement, montant lu, date de lecture).
- **Journal** : entrées existantes du journal de Fildeau, sans montant ni secret.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Depuis « À facturer », le bureau prépare le brouillon d'une intervention en moins de 30 secondes et sans retaper aucune heure ni aucune ligne de matériel.
- **SC-002**: Aucun doublon de brouillon dans les essais : clics répétés, deux personnes en même temps, reprise après une réponse perdue.
- **SC-003**: Une facture émise dans bexio apparaît « Facturée » dans Fildeau au plus tard le lendemain matin, ou moins d'une minute après « Relire bexio maintenant ».
- **SC-004**: bexio injoignable : toutes les autres pages de Fildeau s'affichent comme d'habitude, et chaque action bexio répond en 15 secondes au plus avec un message clair.
- **SC-005**: Après « Déconnecter », plus aucun accès n'est gardé et plus aucune requête ne part vers bexio (essais).
- **SC-006**: Un technicien et un sous-traitant ne peuvent ouvrir aucune adresse bexio ni voir aucun élément bexio (essais négatifs sur toutes les adresses du lot).
- **SC-007**: Sans activation, les pages de Fildeau ne montrent rien de la liaison (hors le lien de FR-009a) et aucune requête ne part vers bexio (essais).
- **SC-008**: Après une réponse « trop de requêtes », aucune requête ne part vers bexio avant le délai indiqué (essais).
- **SC-009**: En suivant la page d'activation du runbook, JP active bexio sans lire le code, et chaque étape dit comment vérifier qu'elle a réussi.

## Assumptions

- L'offre bexio du client donne accès à l'API ; JP le vérifie (coût éventuel) et lit les conditions d'utilisation de bexio avant l'activation.
- Un seul compte bexio (une entreprise) ; la personne qui relie le compte a, dans bexio, les droits sur les contacts, les factures, les devis et les articles (bexio applique aussi ses propres droits d'utilisateur).
- La numérotation des factures est automatique dans bexio ; la TVA, les prix, les comptes et les conditions de paiement sont réglés dans bexio par le bureau.
- Les montants restent en francs suisses ; Fildeau n'envoie aucun prix.
- La relecture de nuit tourne comme les autres travaux planifiés du serveur ; son heure est réglée dans le runbook.
- Pendant le développement, la recette et les essais, seul un faux serveur bexio local répond ; aucune requête ne part vers bexio.
- Le rapport PDF de l'intervention reste téléchargeable dans Fildeau et le bureau le joint à l'envoi dans bexio (D-380) : la documentation publique de bexio ne montre pas de moyen de joindre un fichier à une facture ; si le contrôle fait à l'activation en montre un, le dépôt automatique pourra être ajouté plus tard.
- Les points de l'API non trouvés dans la documentation publique sont des hypothèses, listées dans `research.md` avec leur contrôle à l'activation.
