# Backlog : programme complet de Fildeau

État au 18.12.2026. **Consigne de JP du 18.12.2026** : développer toute l'application, la tester et la recetter sans attendre de réponses, puis livrer un bloc prêt à l'emploi, d'un aspect quasi identique aux maquettes « Noir Premium » du client. Ce fichier est le programme : ce qui est fait, tout ce qui reste, découpé en lots autonomes dans l'ordre recommandé, avec leurs critères d'acceptation, et ce qui attend JP. Les choix faits sans attendre sont les décisions **D-090 à D-119** (`docs/project/decisions.md`), **à valider au premier usage**. B-xx : besoins de la discovery (Drive privé) ; [Fn] et [E] : messages du client et entretien enregistré (sources hors Git, voir l'en-tête des décisions D-090 et suivantes).

Sources consultées pour ce programme : sur le Drive privé, la discovery, le brief complet, l'inventaire des sources et le guide du client (version 1) ; en local (hors Git), les messages du client, la transcription de l'entretien (l'enregistrement lui-même n'a pas été écouté), les quatre maquettes de référence, trois maquettes secondaires (accueil et chantier au téléphone, fiche détaillée d'un employé) et les cinq propositions de couleurs, les neuf autres d'après leur index (premiers jets remplacés) ; dans le dépôt, le brief, le cadrage, les décisions, l'ancien backlog, la spécification 002, `docs/plans/current.md` et le code (la spécification 001 de la V1 n'a pas été relue : elle est connue par le cadrage, les décisions et `current.md`). **Non consultées** : la conversation de conception de JP (connue par ses extraits cités dans la discovery), les versions complètes du cadrage et des décisions sur le Drive, la fiche « Exploitation ».

## Historique court

| Date | Étape |
|---|---|
| 11.12.2026 | Cadrage de la V1, discovery (B-01 à B-81), socle durable (L0) |
| 12 et 13.12.2026 | **V1 livrée** sur le dev partagé : L1 demande et répertoire, L2 planification, L3 téléphone du technicien, L4 contrôle et facturation, L5 exports et rapport PDF, L6 clôture (CA-1 à CA-12) ; copie des sauvegardes hors du serveur, alertes, restauration testée |
| 13 et 14.12.2026 | Apparence sombre (PR 15) ; déploiements sans interruption (D-071, PR 17) ; planning par mois et par jour, absences et horaires de l'entreprise (spécification 002, PR 18 et 19) ; fusion et mise en ligne automatiques (D-078, PR 20) |
| 18.12.2026 | Nouvelle consigne de JP : application complète, recettée par l'agent. Lot « look identique aux maquettes » en cours (décisions D-079 à D-089) ; ce programme (D-090 à D-119) ; spécifications des deux premiers lots de fonctionnalités : 003 (bon de travail signé) et 004 (notifications et urgences) |

L'ancien ordre « après V1 » (D-064 : signature, urgences, import des e-mails, chronométrage, bexio, chantiers, congés, récurrences, sous-traitants, stocks, géolocalisation) est repris et complété ci-dessous ; ses changements sont justifiés dans D-090.

## Règles communes à tous les lots

1. **Un lot = un parcours complet**, livrable seul, mené dans sa propre session et sur sa propre branche : cycle Spec Kit (specify, clarify, plan, checklist, tasks, analyze), revue du plan, mise en œuvre par tranches, revue GStack, puis fusion et mise en ligne automatiques (D-078, branche à jour avec `main`).
2. **Pas de question bloquante** : chaque clarification prend le choix recommandé, consigné comme décision numérotée à la suite de la dernière du registre et « à valider au premier usage ».
3. **Parallélisme** : deux lots en même temps seulement s'ils ne touchent ni les mêmes écrans ni les migrations d'une même application Django (deux migrations « feuilles » dans une même application cassent la CI de `main` et la mise en ligne). Chaque nouvelle fonction vit de préférence dans sa propre application Django. Le second lot qui fusionne met sa branche à jour avec `main` et résout les conflits (menu, `current.md`).
4. **Rubriques, onglets, tableau de bord, recherche, notifications** : chaque lot ajoute sa rubrique (une ligne du menu), son bloc du tableau de bord, ses objets dans la recherche (à partir de F8) et ses cas de notification (à partir de F2), seulement quand sa fonction existe : jamais d'écran factice (D-091).
5. **Droits côté serveur**, tests négatifs pour chaque rôle et chaque nouvelle adresse : un technicien ne voit jamais de prix, de facturation ni « À facturer » ; un sous-traitant ne verra que ses chantiers. Rien n'est supprimé physiquement (B-77) ; chaque changement important passe au journal.
6. **Mise en ligne sans interruption** (D-071) : migrations compatibles avec la version en service (sinon code 10). Le dev partagé ne reçoit jamais de données inventées : les essais se font en local, avec les données fictives de `seed_demo` et `seed_demo_planning`, que chaque lot complète pour ses parcours.
7. **Écrans** au style du lot look, utilisables au téléphone (aucun défilement horizontal, cibles de 44 px), accessibles (contraste, lecteurs d'écran, jamais la couleur seule), rapides en « 4G lente » (D-042) ; politique de sécurité du contenu inchangée sauf décision écrite du lot qui l'élargit (F12 le prévoit pour le fond de carte).
8. **Données personnelles** : le minimum utile ; une durée de conservation écrite pour chaque nouvelle donnée, avec effacement automatique par une tâche planifiée du lot (`purge_expired` reste réservé aux tables techniques) ; aucune donnée réelle dans Git, les tests, les captures ou les prompts.
9. **Pour le guide** : chaque lot note ses effets visibles dans `docs/plans/current.md` ; le lot R écrit la version 2 du guide du client.
10. **Ce qui dépend de JP** est construit d'avance ; seule l'activation l'attend (section « Ce qui attend JP »).

## Inventaire des besoins

État au 18.12.2026. « Fait » renvoie à la livraison qui l'a fait ; « En partie » dit ce qui reste et où.

| Besoin | Provenance | État | Lot |
|---|---|---|---|
| B-01 Demande reçue par téléphone ou e-mail, bon joint | [JP] [E] [F217] | Fait (L1) ; import automatique : B-57 | F3 |
| B-02 Demandeur, lieu, contact sur place, destinataire de la facture | [JP] [E] | Fait (L1) | — |
| B-03 Champs de création, type dépannage, plusieurs ouvriers | [F20] [E] | Fait (L1, L2) ; objet court de l'intervention à ajouter (maquettes) | F1 |
| B-04 Répertoire alimenté par la saisie, suggestions | [F44] [F46] | Fait (L1) | — |
| B-05 Parties communes | [F48] [E] | Fait (L1) | — |
| B-06 Statuts du suivi, référence de facture, historique | [E] [F36] | Fait (L4) | — |
| B-07 Jamais de facturation ni de prix pour les ouvriers | [F38] [F116] [JP] [E] | Fait (V1) ; règle de chaque lot | tous |
| B-08 « À poursuivre » avec motif, liste « À reprogrammer », motifs précis | [F156]–[F162] | En partie (L3, L4) : motifs précis à faire | T1 |
| B-09 Dépannage sur plusieurs jours, un rapport final | [F154] | Fait (L3) | — |
| B-10 Interventions récurrentes, répétition personnalisable | [F50] | Fait (F14, spécification 014) ; tous les N jours, semaines, mois ou années, sans glissement | F14 |
| B-11 Historique par immeuble et logement | [JP] [F40] | Fait (L1) | — |
| B-20 Heure précise, journée ou demi-journée | [F14] | Fait (L2) | — |
| B-21 Un ou plusieurs ouvriers | [JP] [F20] [F84] [E] | Fait (L2) | — |
| B-22 Accueil du bureau : résumé en haut, planning en dessous | [F13] | En partie (L2) : look en cours, puis un bloc par lot | look, F2, F5, F8 |
| B-23 Notification des changements importants | [F56] | Fait (F2) | F2 |
| B-30 L'ouvrier retrouve ses interventions (adresse, appel, documents) | [JP] [E] | Fait (L3) | — |
| B-31 Heures simples, rapport commun, heures de chacun | [JP] [F22] [F84] [E] | Fait (L3) | — |
| B-32 Chronomètre en plus de la durée prévue, dépassement, chronomètre commun | [F18] [F78]–[F88] [E] | Fait (F6 : durée comptée fixée par le bureau, dépassement, chronomètre commun ; L3 : Démarrer / Terminer) | F6 |
| B-33 Matériel saisi à la main | [F28] [F30] [E] | Fait (L3) ; lien au stock : fait (F9, « J'ai pris au dépôt » ajoute la ligne de matériel) | F9 |
| B-34 Photos et compte rendu, dictée du téléphone | [JP] [E] [F144] | Fait (L3) ; phrases types, étiquette avant / pendant / après | F1 |
| B-35 Signature du client, client absent ou refus | [F32] [E] | À faire (D-022 : en tête après la V1) | F1 |
| B-36 Un seul rapport PDF avec photos | [F34] [E] | Fait (L5) ; signature et objet à y ajouter | F1 |
| B-37 Rapport terminé mais modifiable par les patrons | [F26] [E] | Fait (L4) | — |
| B-38 Très simple, peu de clics | [F164] [F214] [E] | Exigence de chaque lot | tous |
| B-40 8 h par jour, pause fixe, heures supplémentaires, validation hebdomadaire | [F62]–[F92] [E] | Fait (F6 : journée de base depuis les horaires moins la pause, heures supplémentaires notées, validation et verrou de la semaine ; horaires de l'entreprise : 002) | F6 |
| B-41 Une urgence remplace les heures de chantier | [F58] [F74] | Fait (F6 : sans double compte pendant les plages, en plus hors des heures jusqu'à 16 h) | F6 |
| B-42 Circuit d'urgence, « J'ai pris connaissance » | [F52] [F54] [E] | Fait (F2) ; indicateur d'urgence fait (B-80) | F2 |
| B-43 Absences, demandes des ouvriers, jours fériés et fermetures | [F94] [F96] [F209] [E] | Fait (F4) ; notification des demandes et des décisions : fait (F2) | F4 |
| B-50 Chantiers en étapes, photos, documents sans prix, travaux supplémentaires, acomptes, rentabilité, retards | [F98]–[F152] [E] | En partie (F5 : étapes, photos, plans et documents sans prix, retards, « À facturer ») ; travaux supplémentaires, acomptes, budget d'heures et rentabilité écrits et testés sur la branche du lot F7, pas encore livrés | F5, F7 |
| B-51 Répertoire régie, immeuble, logement ; anciens locataires | [F40] [F42] | Fait (L1) | — |
| B-52 Employés : fiches, congés, vacances | [F204] [F209] | Fait (F4) ; heures faites (F6) ; e-mail professionnel, date de fin d'un congé et documents faits (L6, 22.12.2026) | F4, L6 |
| B-53 Géolocalisation (véhicules) | [F218] [E] | À faire ; position en temps réel à activer par JP | F12 |
| B-54 Groupes de discussion avec notifications | [F220] [F227] [E] | Fait (F10) | F10 |
| B-55 Tableaux, fichiers Excel | [F222] [F227] [E] | En partie (L5 : suivi et export) ; F15 codé (spécification 021), livré par sa PR | F15 |
| B-56 Dépôt, gestion des stocks | [F240] [E] | Fait (F9, spécification 017) ; sans prix ni commande (D-106) | F9 |
| B-57 Import des e-mails et PDF des régies | [JP] [E] | Fait (F3) ; relève des e-mails à activer par JP | F3 |
| B-58 Intégration de bexio | [JP] [E] | Codée (F13, spécification 022), désactivée d'office ; à activer par JP (runbook, « bexio : activation ») ; sans activation, référence saisie à la main (L4) | F13 |
| B-59 Accès limités des sous-traitants | [JP] [E] | À faire | F11 |
| B-60 Rapport rédigé par IA | [E] | Hors programme (le client y renonce s'il faut payer) ; phrases types à la place (D-094) | F1 |
| B-70 Droits par rôle, contrôlés côté serveur | [F11] [JP] [E] | Fait (V1) ; double authentification ; rôle sous-traitant | T2, F11 |
| B-71 Français, application web sur téléphone | [JP] [E] | Fait (V1) | — |
| B-72 Logo en haut, « Noir Premium » | [F170] [F182] [F231] | En cours (lot look) ; choix de thème hors programme | look |
| B-73 Revente, stores, abonnement | [F2]–[F6] | Hors programme (D-118) | — |
| B-74 Rapport exportable | [JP] | Fait (L5) | — |
| B-75 Itinéraire depuis le planning | [E] | Fait (L3) | — |
| B-76 Le bureau choisit ce que l'ouvrier reçoit | [E] | Fait (L1 : pièces montrées ou masquées) | — |
| B-77 Rien n'est supprimé | [E] | Fait (V1) ; règle de chaque lot | tous |
| B-78 Intervention sans bon, bon rattaché plus tard | [E] | Fait (L1) ; rattachement depuis la boîte des bons ; tableau de suivi | F3, F15 |
| B-79 Vue de suivi globale du bureau | [E] | Fait (L5) ; suivi des chantiers fait (F5 : liste, avancement, échéances) | F5, F15 |
| B-80 Priorité normale ou urgente | [E] | Fait (L1) ; circuit d'urgence : B-42, fait (F2) | F2 |
| B-81 Documents rangés par lieu ou chantier, recherche | [E] | En partie (pièces jointes d'une intervention) | F8 |

Compléments relevés hors de la liste B-xx :

| Point | Provenance | Lot |
|---|---|---|
| Objet court de chaque intervention, titre des cartes et des fiches | Maquettes du téléphone | F1 |
| Cloche des notifications, avec pastille | Maquettes de référence | F2 |
| Recherche globale (« intervention, chantier, document ») | Maquette du tableau de bord | F8 |
| Blocs du tableau de bord : interventions du jour, chantiers en cours, documents récents, à facturer, interventions urgentes, échéances des chantiers | Maquette du tableau de bord | look, F2, F5, F8 |
| Solde de vacances (droit, pris, restant), demandes en attente | Maquette secondaire de la fiche d'un employé | F4 |
| Accueil du technicien : chiffres du jour (interventions, chantier, heures du jour, à reprogrammer) | Maquette secondaire de l'accueil | look, F5 (compteur « Chantier » et carte du chantier : fait), F6 (« Heures du jour » : fait) |
| Chantier au téléphone : avancement, étapes, photos, plans, documents, observation, travaux supplémentaires | Maquette secondaire du chantier | F5 (fait) ; travaux supplémentaires : F7, sur sa branche, pas encore livré |
| Véhicules ; Statistiques | Maquette du tableau de bord, [E] | F12 ; F15 |
| Rubriques ajoutées en fin de conception : employés [F204], bons régie [F217], géolocalisation [F218], groupes [F220], tableaux [F222], dépôt [F240] | Messages du client | F4, F3, F12, F10, F15, F9 |
| Pas de devis, de facturation ni de dossier client dans l'application (bexio les garde) | [F200] | règle (F13 ne crée que des brouillons dans bexio) |
| Suites du planning 002 : effacement des absences anciennes (D-075), couleurs choisies par la Direction (D-073), horaires par intervenant (D-076) | Spécification 002 | F4, F4, F6 |

## Écrans des maquettes

Les maquettes restent hors Git (documents du client). Les quatre de référence l'emportent en cas d'écart (règle de JP du 18.12.2026).

| Écran | Ce qu'il montre | État au 18.12.2026 | Lot |
|---|---|---|---|
| Tableau de bord du bureau (référence) | Résumé du jour, planning des équipes (semaine, mois, aujourd'hui), interventions urgentes, échéances des chantiers, interventions du jour, chantiers en cours avec avancement, documents récents ; recherche, cloche, profil | En cours (look, avec les données qui existent) ; chantiers en cours, échéances et barres des chantiers faits (F5) ; documents récents avec F8 | look, F2, F5, F8 |
| Employés, avec le menu final (référence) | Liste (photo, nom, fonction, en poste ou en congé), recherche, ajout, tuiles Planning, Heures, Congés / Vacances, Absences | Fait (F4) ; tuile « Heures » avec F6 | F4, F6 |
| Fiche de dépannage au téléphone (référence) | Objet, statut, heure, adresse et itinéraire, contact et appel, description, documents et photos, « Démarrer l'intervention » | Fait (L3), restylé par le look ; objet : F1 | look, F1 |
| Rapport d'intervention au téléphone (référence) | Durée, travaux effectués (dictée), photos, matériel, signature du client, « Terminer et envoyer le rapport » | En partie (L3 : heures, matériel, photos, compte rendu, fin) | F1 |
| Accueil du technicien (secondaire) | Chiffres du jour, Aujourd'hui / À venir, cartes des interventions et du chantier du jour | En partie (L3 « Mon planning ») ; compteur « Chantier » et carte du chantier faits (F5) ; « Heures du jour » fait (F6) | look, F5, F6 |
| Chantier au téléphone (secondaire) | Avancement, étapes datées avec photos, onglets Photos, Plans, Documents, actions | Fait (F5, dessiné comme la fiche de référence) ; quatrième tuile « Travaux supplémentaires » : F7, sur sa branche, pas encore livrée | F5, F7 |
| Fiche détaillée d'un employé (secondaire, jugée trop chargée par le client) | Planning, heures du mois, congés et solde, demandes en attente, absences, documents | Fait en plus simple (F4, D-187 : en-tête, tuiles, solde et demandes en attente) ; carte « Heures – <mois> » faite (F6), documents plus tard | F4, F6 |
| Propositions de couleurs au téléphone (cinq, aucune choisie) | Accueils du technicien et du bureau : compteurs du jour, « Accès rapide », interventions et chantiers du jour, « Dernières activités », « Nouvelle intervention », « Ajouter des photos » ; tableau de bord du patron au téléphone | Couleurs non retenues (thème possible plus tard, D-118), onglets écartés ; contenu repris sur l'accueil du téléphone (D-119) | T1, puis F2, F3, F5, F6, F10 |

## Menu final et onglets du téléphone (cible, D-091)

La place des écrans actuels (Demandes, À planifier, À reprogrammer, À facturer, Suivi, Répertoire, Comptes, Réglages) est celle du lot look, qui n'affiche que les rubriques existantes. Chaque lot ajoute la sienne.

| Rubrique | Contenu | Existe au 18.12.2026 | Lot |
|---|---|---|---|
| Tableau de bord | Résumé, planning des équipes, blocs de chaque lot | Oui (look) | blocs : F2, F5, F8 |
| Bons régie / Demandes d'intervention | Bons reçus à traiter, avec leur nombre | Non | F3 |
| Interventions | Écrans de la V1 : demandes, à planifier, à reprogrammer, à facturer, suivi | Oui | — |
| Chantiers | Liste, fiche, étapes ; onglet du téléphone | Non | F5, F7 |
| Planning | Mois, semaine, jour, absences ; puis urgences, fériés, congés, chantiers | Oui (002) | F2, F4, F5 |
| Employés | Liste, fiche ; tuiles Planning, Heures, Congés / Vacances, Absences ; remplace « Comptes » | Non | F4, F6 |
| Documents | Tous les fichiers, filtres | Non | F8 |
| Dépôt / Stocks | Articles par famille, prises | Non | F9 |
| Géolocalisation | Carte du jour ; onglet Véhicules | Non | F12 |
| Groupes de discussion | Groupes et messages, nombre de non lus | Oui (012) | F10 |
| Tableaux | Vues de suivi et export ; onglet Statistiques | Non (« Suivi » de la V1 en tient lieu) | F15 |
| Paramètres | Entreprise, horaires ; puis fériés, phrases types, coût horaire, dépôt, bexio, adresse des bons | Oui (« Réglages ») | chaque lot |
| En-tête | Recherche ; cloche ; profil | Profil (look) | F8 ; F2 |
| Téléphone : onglets | Accueil, Planning, Chantiers, Profil ; le reste dans le menu ☰ selon le rôle | Accueil, Planning, Profil | Chantiers : F5 |
| Profil | Informations, mot de passe, double authentification, notifications, mes congés, mes heures | Oui (look) | T2, F2, F4, F6 |

## Programme : ordre recommandé

| Rang | Lot | But | Dépend de | Peut avancer en parallèle avec | Attend de JP |
|---|---|---|---|---|---|
| 0 | Look « Noir Premium » (en cours, autre session) | Écrans actuels quasi identiques aux maquettes | — | T3 | — |
| 1 | T3 Surveillance et maintenance (livré par sa PR le 18.12.2026, spécification 006) | Être prévenu avant la panne ; bilan mensuel | — | look, puis tout lot fonctionnel (pas T4) | Tâche planifiée mensuelle non créée : facultative selon JP le 18.12.2026 (D-126) |
| 2 | T1 Stabilisation de la V1 | Retirer les limites connues de la V1 ; accueil au téléphone (D-119) | look | T2 | Rien |
| 3 | T2 Double authentification | Un mot de passe volé ne suffit plus | look | T1, F1 | Activer la sienne (2 minutes) |
| 4 | F1 Bon de travail signé (spécification 003) | Rapport complet et signé sur le téléphone | T1 | T2, F3, F4 | Rien |
| 5 | F2 Notifications et urgences (spécification 004) | Prévenir chacun ; urgence prise en quelques minutes | F1 | F3, F4, T4 | Rien (vrais téléphones au premier usage) |
| 6 | F3 Bons régie | Plus de ressaisie des bons | look | F1, F2, F4 | Boîte e-mail dédiée et son mot de passe (activation) |
| 7 | F4 Employés, congés et jours fériés | Rubrique Employés ; congés demandés au téléphone ; fériés | look | F1, F2, F3 | Rien |
| 8 | F5 Chantiers | Suivre un chantier étape par étape | F2, F4 | F3 (si encore en cours), T4 | Rien |
| 9 | F6 Heures (livré par sa PR le 19.12.2026, spécification 015) | Heures comptées seules, validées chaque semaine | F2, F5 | F8, T4 | Rien |
| 10 | F7 Suivi financier des chantiers | Travaux supplémentaires, acomptes, rentabilité | F5 | F8 | Rien |
| 11 | F8 Documents et recherche | Tout retrouver | F5 | F6, F7 | Rien |
| 12 | F9 Dépôt / stocks (livré par sa PR le 19.12.2026, spécification 017) | Savoir ce qui sort du dépôt | F5 | F10 | Rien |
| 13 | F10 Groupes de discussion | Remplacer les groupes de messagerie | F2 | F9 | Rien |
| 14 | F11 Sous-traitants | Accès limité aux seuls chantiers | T2, F5, F8, F10 | F12 | Rien (confidentialité : le client) |
| 15 | F12 Géolocalisation et véhicules | Carte du jour, véhicules | F5 | F11 | Traceurs : coût, juridique, secret (activation) |
| 16 | F13 bexio | Plus de double saisie des factures | F5, F6, F7 | F14 | Accès à l'API bexio, secrets (activation) |
| 17 | F14 Entretiens périodiques (livré par sa PR le 19.12.2026, spécification 014) | Demandes créées d'avance | F2 | F13 | Rien (étape serveur du minuteur : note de relais) |
| 18 | F15 Tableaux, statistiques, reprise Excel (codé le 21.12.2026 sur sa branche, spécification 021 ; livré par sa PR) | Remplacer les fichiers Excel | F5, F6, F7 | T4 | Rien |
| 19 | T4 Préproduction et mise en production | Essayer avant de mettre en ligne ; passer en production | T3 | tout lot fonctionnel à partir de F2 | Domaine, approbations, coûts éventuels |
| 20 | R Recette complète et guide | Tout vérifier de bout en bout ; guide version 2 | tous | — | Comptes du client, partage du guide, vrais téléphones, validation des décisions |

Rangs 4 et 5 de la relecture des demandes du client (constats C3 et C6) : spécification 024, moment d'une étape de chantier (matin, après-midi, heures précises) et ouvriers prévenus des changements de leurs chantiers ; codée le 22.12.2026 sur la branche `024-horaires-chantiers`, livrée par sa PR.

Chemin le plus court vers l'essai du client : look, T1, F1, F2 (le dépannage complet, signé, avec urgences). Les lots T3 et T4 tournent à côté sans bloquer.

## Détail des lots

### Look « Noir Premium » (en cours, autre session)

- But : interface quasi identique aux quatre maquettes de référence, sur les écrans existants (décisions D-079 à D-089).
- Ce programme en dépend : les lots qui touchent les gabarits partent après sa fusion ; seul T3 tourne pendant.

### T3 — Surveillance et maintenance

- But : être prévenu avant une panne ; un bilan mensuel lisible (D-115).
- Contenu : le contrôle de disponibilité existant signale aussi un disque rempli à 85 %, un certificat qui expire dans moins de 14 jours, des erreurs du serveur répétées sur 5 minutes (motif dans le signal, sans nouveau contrôle ni coût) ; CodeQL (Python et workflows), non bloquant puis dans `CI Success`, comportement vérifié sur une PR Dependabot (D17) ; retard du scan quotidien de la version en service surveillé, alerte s'il manque un jour ; empreinte des fichiers limitée au chemin et à la taille pendant un déploiement si elle dépasse 20 s (D19) ; anciennes images du registre nettoyées si GitHub annonce une facturation (D18) ; bilan mensuel en français simple dans la fiche « Exploitation » du Drive privé, par une routine planifiée sur le poste de JP (jamais dans le dépôt public : ni ticket, ni résumé de run).
- Critères d'acceptation : chaque nouveau motif d'alerte, provoqué sans risque, part et est accepté par le service d'alerte ; CodeQL tourne sur une PR ; un bilan d'essai est écrit sur le Drive ; aucun détail d'infrastructure dans Git ; runbook à jour.
- Touche : `deploy/`, `scripts/`, `.github/workflows/`, `docs/operations/` ; aucune application Django.
- En parallèle : le look maintenant, puis tout lot fonctionnel ; jamais avec T4 (mêmes fichiers).
- Suite venue de F4 (R21) : signaler l'échec de la purge de la nuit (`purge_expired`, lancée avant la sauvegarde avec `ExecStartPre=-` : un échec ne se voit aujourd'hui que dans le journal du service).
- Suite venue de F2 (R21 de la spécification 004) : signaler une relève des bons qui échoue à chaque passage (`fildeau intake-fetch`), comme le motif « notifications » de F2 (heure du dernier passage réussi notée, alerte après 10 minutes).
- JP : accord pour créer la tâche planifiée mensuelle, dans le cloud de Claude (D-126 ; même consigne sur son poste en secours).
- État (18.12.2026) : livré par la PR du lot (spécification 006, D-120 à D-126) ; motifs essayés sur le serveur et acceptés ; bilan d'essai écrit sur le Drive. Reste : étape `files` après la fusion, tâche mensuelle avec l'accord de JP (« Suites » de la spécification). CodeQL dans `CI Success` : fait le 19.12.2026 (lot T4, après la PR 27 de Dependabot).

### T1 — Stabilisation de la V1

- But : retirer les limites connues de la V1 et prendre les retours du premier usage (D-113) ; poser l'accueil au téléphone (D-119).
- Contenu : photo réduite dans le téléphone avant l'envoi (même taille de stockage qu'aujourd'hui, D-038), ce qui règle aussi les photos HEIC de l'iPhone ; motifs « À poursuivre » : « Pièce manquante » avec description obligatoire et photo facultative [F160], « Accès impossible » avec motif précis et commentaire facultatif [F162] ; `HEAD` accepté (405 aujourd'hui) ; logo absent du disque remplacé par le nom ; icône d'onglet si le look ne l'a pas faite ; index du journal par objet ; plafond de plages d'heures par personne et par jour (B1) ; logo décodé hors du tour des photos (D-065) ; limite de mémoire du service `db` (B4) ; retours du premier usage (T092) ; accueil au téléphone (D-119) : compteurs du jour, « Accès rapide » selon le rôle, « Mes interventions du jour », « Nouvelle intervention » (bureau), « Ajouter des photos » (intervention en cours), « Dernières activités » du bureau ; sur grand écran, le tableau de bord reste celui de la maquette de référence.
- Critères d'acceptation : une photo de 12 Mpx part en moins de 15 s en « 4G lente » (95 s aujourd'hui, D-061) ; une photo HEIC d'iPhone est acceptée ; les motifs sont exigés par le serveur (tests) ; `HEAD` répond 200 sur les pages publiques ; l'accueil d'un technicien ne montre aucune rubrique ni activité du bureau (tests négatifs) ; aucune régression de la V1.
- Touche : `apps/interventions` (photos, fin de passage, motifs : migration ; accueil), `apps/core` (middleware, logo, journal : migration), `apps/core/static/core/field.js`, `deploy/`.
- En parallèle : T2.
- JP : rien.
- État (18.12.2026) : livré par la PR du lot sauf l'accueil au téléphone (spécification 007, D-150 à D-158) ; photo de 12 Mpx en « 4G lente » : 7,0 s au lieu de 95 s. Limite de mémoire de la base en service depuis le 18.12.2026 (19 h 21). Accueil au téléphone (D-119) : fait par le lot F1 (T027, PR suivant la PR 32). Reste : HEIC sur un vrai iPhone à la recette (« Suites » de la spécification).

### T2 — Double authentification

- But : un mot de passe volé ou deviné ne suffit plus (D-063, D-114).
- Contenu : code d'une application d'authentification (TOTP), obligatoire pour la Direction et le Bureau (7 jours pour s'équiper), proposé aux techniciens ; code QR affiché par le serveur ; dix codes de secours à usage unique ; appareil reconnu 30 jours ; réinitialisation par la Direction, au journal ; limites d'essais comme pour le mot de passe ; choix vide « --------- » du rôle retiré.
- Critères d'acceptation : passé le délai, un compte du bureau sans code est refusé ; un code de secours ne sert qu'une fois ; une réinitialisation est journalisée ; aucun secret dans les journaux ; tests négatifs et parcours accessibles.
- Touche : `apps/accounts` (migration), gabarits de connexion ; une bibliothèque éprouvée, épinglée, choisie au plan.
- En parallèle : T1, F1.
- JP : activer sa propre double authentification à sa connexion suivante.
- État (18.12.2026) : livré par la PR du lot (spécification 008, D-160 à D-169), fusion et mise en ligne automatiques ; section ajoutée au guide du client. Reste : JP active la sienne dans les 7 jours qui suivent sa première connexion, relevé de la mise en ligne au lot suivant (« Suites » de la spécification).

### F1 — Bon de travail signé (spécification 003)

- But : le passage chez le client se termine sur le téléphone par un rapport complet et signé, comme la maquette du rapport (D-092 à D-094).
- Spécification complète : `specs/003-bon-de-travail-signe/spec.md` (clarifications tranchées).
- Contenu : objet de l'intervention ; écran « Rapport d'intervention » (durée, travaux effectués avec phrases types, photos avec étiquette facultative, matériel) ; récapitulatif sans prix montré au client ; signature au doigt et nom, ou « Client absent », ou « Refus de signer » ; signatures dans le rapport PDF ; phrases types dans Paramètres.
- Critères d'acceptation : ceux de la spécification (SC-001 à SC-007), dont : un passage ne se termine pas sans signature ou mention ; le PDF montre chaque signature ; aucune signature ne se modifie ; un technicien ne voit aucun prix.
- Touche : `apps/interventions` (migration : objet, signatures, étiquettes ; phrases types), gabarits du terrain et de la fiche, `apps/exports` (rapport), `apps/core/static/core/` (zone de signature, sans bibliothèque externe).
- En parallèle : T2, F3, F4.
- JP : rien.
- État (18.12.2026) : livré par la PR 32 (spécification 003, D-190 à D-199), fusion et mise en ligne automatiques : objet, passages signés, écran « Rapport d'intervention » avec l'habillage de la partie C2 du look, signatures au bureau et dans le PDF, phrases types, étiquettes et données fictives. Réglage fin des écrans du téléphone à la maquette (T026, écran de signature sans menu compris) et accueil au téléphone (D-119, T027) : PR suivant la PR 32. Reste : questions au client sur la conservation et la valeur de preuve (D-199).

### F2 — Notifications et urgences (spécification 004)

- But : chacun est prévenu de ce qui le concerne ; une urgence trouve un intervenant en quelques minutes (D-095, D-096).
- Spécification complète : `specs/004-notifications-urgences/spec.md` (clarifications tranchées).
- Contenu : cloche et liste des notifications ; notifications web sur le téléphone et l'ordinateur (activées par appareil ; sur iPhone, après l'ajout à l'écran d'accueil) ; changements importants du planning ; urgences en deux façons (à un intervenant, ou proposée à l'équipe), réponses, alerte au bureau sans réponse ni preneur, état au planning et au tableau de bord ; effacement après 90 jours.
- Critères d'acceptation : ceux de la spécification (SC-001 à SC-008), dont : une urgence proposée à l'équipe n'est prise qu'une fois, même à deux en même temps ; le bureau est alerté après le délai ; aucun nom, adresse ni prix dans le texte qui part vers le téléphone.
- Touche : nouvelle application `notifications` (migrations ; l'envoi d'urgence y vit aussi, pour ne pas migrer `interventions` en même temps que F1), crochets dans la planification et l'annulation (`apps/interventions`), en-tête (`base.html` : cloche), fichier de service des notifications à la racine du site, tâche périodique du serveur (alerte et effacement).
- En parallèle : F3, F4, T4.
- JP : rien (les clés des notifications sont créées sur le serveur) ; vrais téléphones au premier usage.
- État (19.12.2026) : livré par la PR du lot (spécification 004, D-210 à D-219) : cloche avec pastille et liste des notifications, notifications web par appareil (page « Appareils » du profil, notification d'essai), changements importants du planning, demandes et décisions de congé (point d'appel de F4, D-188), urgences à un intervenant ou proposées à l'équipe (« Je la prends » : une seule prise, même à vingt en même temps), alerte au bureau après le délai réglé par la Direction, état au tableau de bord, au planning et sur la fiche, effacement après 90 jours. Planches côte à côte avec les maquettes hors du dépôt. Reste : l'étape `files` puis `fildeau push-setup` sur le serveur (runbook, « Notifications et urgences ») ; essais sur de vrais téléphones au premier usage ; suite R20 : changement d'abonnement par le navigateur (`pushsubscriptionchange`), si des appareils deviennent muets ; la notification au bureau à l'arrivée d'un bon (suite de F3) n'est pas dans la spécification 004 : un type de notification et un appel, quand F3 la reprendra.

### F3 — Bons régie et demandes reçues

- But : plus de bon imprimé, photographié puis ressaisi (D-097).
- Rubrique : « Bons régie / Demandes d'intervention », avec le nombre à traiter ; Paramètres (adresse de relève).
- Contenu : dépôt d'un PDF ou d'une photo (bureau et téléphone de la Direction) ; relève d'une boîte e-mail dédiée toutes les 5 minutes (pièces jointes, expéditeur, objet et date ; corps du message non gardé) ; texte des PDF lu pour proposer la régie, la référence du bon et l'adresse ; « Créer la demande » (formulaire de la V1 prérempli), « Rattacher à une demande » (bon arrivé après l'appel, B-78), « Classer sans suite » avec motif ; expéditeur retenu pour une régie ; même fichier reçu deux fois signalé ; notification au bureau (F2) ; effacement des bons sans suite après 90 jours.
- Critères d'acceptation : un bon PDF fictif devient une demande préremplie en moins d'une minute ; une photo de bon arrive sans extraction ; un même e-mail relevé deux fois ne crée qu'un bon ; un technicien reçoit 403 ; boîte non activée : la page dit comment l'activer ; le dépôt manuel marche sans elle.
- Touche : nouvelle application `intake` (migrations), préremplissage de la création de demande (`apps/interventions`, sans migration), tâche périodique du serveur (relève), bibliothèque de lecture des PDF éprouvée et épinglée.
- En parallèle : F1, F2, F4 (une ligne chacun dans le menu).
- JP : créer la boîte dédiée (chez l'hébergeur de messagerie du client, ou une boîte gratuite), poser son mot de passe sur le serveur par le script prévu (jamais dans une conversation) et, avec le client, faire suivre les bons des régies vers elle. Si la messagerie du client est Microsoft 365, la relève passe par une autorisation OAuth (prévue au plan).
- État (18.12.2026) : livré par la PR du lot (spécification 009, D-170 à D-179, ADR-0006) : dépôt d'un PDF ou d'une photo au bureau et au téléphone, lecture isolée du texte des PDF (pypdf), propositions, « Créer la demande », « Rattacher », « Classer sans suite » et « Remettre à traiter », doublons signalés, purge à 90 jours, relève IMAP en lecture seule toutes les 5 minutes (`fildeau intake-setup`, `intake-fetch`, `intake-off`), page « Bons régie » dans Paramètres. Bon PDF fictif devenu demande préremplie en 2,8 s au passage dans le navigateur. Reste : JP active la boîte (runbook, « Relève des bons » ; étape `files` d'abord) ; suites : relève Microsoft 365 par OAuth (construite seulement si la boîte du client l'exige), expéditeur non authentifié signalé (en-tête `Authentication-Results`, une fois le fournisseur de la boîte connu), lecture des photos à revoir sur de vrais bons (D-097).
- État (19.12.2026) : notification au bureau à l'arrivée d'un bon livrée à part (D-239, FR-031 de la spécification 009) : « Bon reçu » dans la cloche du bureau et de la Direction à chaque dépôt et à chaque relève de la boîte qui apporte des bons (une notification par passage), sauf pour qui a déposé ; « Bon reçu » seulement vers l'appareil.

### F4 — Employés, congés et jours fériés

- But : la rubrique Employés de la maquette ; les congés demandés au téléphone ; un planning qui connaît fériés et fermetures (D-098 à D-100).
- Rubriques : Employés (liste, fiche, tuiles) ; Profil, « Mes congés » ; Paramètres, « Jours fériés et fermetures » ; planning.
- Contenu : fiche (fonction, téléphone professionnel, date d'entrée, taux d'activité, photo facultative) ; état du jour ; « Employés » remplace « Comptes » (mêmes actions de la Direction) ; couleur de planning choisie par la Direction (suite de 002) ; demandes de congé, acceptation ou refus, notification (F2), conversion en absence (002) ; solde annuel ; jours fériés du canton choisi et fermetures ; effacement des absences anciennes, durée réglée par la Direction (rien n'est effacé tant qu'elle n'est pas fixée, D-075).
- Critères d'acceptation : demande, acceptation, absence au planning et notification, en moins d'une minute pour chacun ; un technicien ne voit que ses demandes (403 ailleurs) ; un férié est « Fermé » et jamais « Disponible » ; solde exact avec demi-journées et fériés (tests) ; fériés liés à Pâques justes de 2026 à 2035 (tests).
- Touche : nouvelle application `staff` (migrations) ; `apps/interventions` (planning, disponibilité et absences, sans migration) ; `apps/accounts` (Comptes devient Employés).
- En parallèle : F1, F2, F3.
- JP : rien ; la Direction choisit le canton et saisit les droits annuels.
- État (18.12.2026) : livré par la PR du lot (spécification 010, D-180 à D-189), « Mes congés » dans « Profil » compris (R19, la partie C2 du look étant fusionnée). Reste : durée du journal pour les absences et les congés effacés, à décider avec le client (R20) ; notifications des décisions avec F2 (point d'appel `notify_leave_decision`, D-188) ; tuile « Heures » avec F6 ; documents de l'employé (onglet de s1-14), plus tard.

### F5 — Chantiers

- But : suivre un chantier de son devis accepté à sa fin, étape par étape, la même vue au bureau et au téléphone (D-101).
- Rubriques : Chantiers (liste avec filtres et recherche ; fiche avec onglets Étapes, Photos, Plans, Documents) ; onglet Chantiers du téléphone ; planning (barres des chantiers) ; tableau de bord (chantiers en cours, échéances) ; « À facturer » (chantiers terminés).
- Contenu : fiche, étapes numérotées et datées, équipes par défaut, responsable facultatif ; étape terminée par l'intervenant, rouverte par lui ou le bureau avec historique ; photos par étape et rappel ; observations ; retards en rouge et notification à la Direction (contrôle quotidien) ; avancement ; plans et documents montrés au choix du bureau, jamais ceux qui portent des prix ; chantier terminé dans « À facturer » jusqu'à sa référence de facture.
- Critères d'acceptation : un chantier de trois étapes avec équipes apparaît au planning et dans l'onglet de chaque intervenant ; une étape terminée sans photo donne un rappel, sans blocage ; une étape en retard passe en rouge et notifie une seule fois ; un technicien ne voit ni le montant du devis ni un document à prix (tests) ; un chantier terminé entre dans « À facturer ».
- Touche : nouvelle application `worksites` (migrations), planning et tableau de bord (`apps/interventions`, `apps/core`, sans migration), tâche quotidienne du serveur.
- En parallèle : F3 s'il est encore en cours, T4 ; pas avec F4 (planning).
- JP : rien.
- État (19.12.2026) : livré par la PR du lot (spécification 011, D-220 à D-229 et D-270 à D-276, menaces TM-025 à TM-034). Tableau de bord : « Chantiers en cours » en 2e compteur, blocs « Chantiers en cours (n) » et « Échéances chantiers », « À planifier » à la place de « Documents récents » jusqu'à F8, « À reprogrammer » en pastille rouge (D-220). Reste : étape serveur (« Fichiers du serveur » de la fusion : motif « chantiers » de la surveillance, runbook), validation des décisions D-22x et D-27x au premier usage ; total des heures avec F6 ; travaux supplémentaires, acomptes et rentabilité avec F7 ; documents récents et recherche avec F8.

### F6 — Heures

- But : les heures se comptent seules, le patron valide chaque semaine (D-102).
- Rubriques : Employés, tuile « Heures » ; Profil, « Mes heures » ; fiche de dépannage (durée comptée) ; « À facturer » (heures facturables).
- Contenu : journée de base depuis les horaires de l'entreprise moins la pause fixe ; jours de travail par employé (temps partiels, suite de 002) ; durée comptée fixée par le bureau, chronomètre gardé, dépassement indiqué ; chronomètre commun tenu par un responsable ; urgence qui remplace les heures du chantier sans double compte, ou s'ajoute hors des heures jusqu'à 16 h par jour ; heures supplémentaires ; validation et verrou de la semaine ; demandes de correction ; export mensuel par personne.
- Critères d'acceptation : une semaine fictive (chantier, une urgence de jour, une urgence de nuit, un congé, un férié) donne exactement les totaux attendus (tests) ; une semaine validée ne change plus sans la Direction, au journal ; l'export ouvre dans Excel avec de vraies dates ; un technicien ne voit jamais les heures facturables.
- Touche : nouvelle application `timesheets` (migrations) ; `apps/interventions` (durée comptée, chronomètre commun : migration) ; `apps/worksites` (total des heures) ; `apps/exports`.
- En parallèle : F8, T4.
- JP : rien.
- État (19.12.2026) : livré par la PR du lot (spécification 015, décisions D-260 à D-269, menaces TM-055 à TM-059) ; aucune étape du serveur. Tuile « Heures » de « Employés » (semaine de tous, validation), fiche des heures d'une personne (semaine, mois, export, demandes), carte « Heures – <mois> » de la fiche d'un employé, « Mes heures » dans « Profil », compteur « Heures du jour » de l'accueil du téléphone, durée comptée, heures facturables et dépassement au bureau, heures d'un chantier au panneau du bureau. Reste : au premier usage, la Direction règle les jours de travail des temps partiels et valide les semaines passées (runbook) ; décisions à valider.

### F7 — Suivi financier des chantiers

- But : savoir ce que rapporte un chantier et ce qu'il reste à facturer (D-103).
- Contenu : travaux supplémentaires (description et photos par l'intervenant ; « À facturer » ou « Non facturable » par le bureau ; récapitulatif automatique en fin de chantier) ; acomptes (montant, date, référence bexio) ; budget d'heures facultatif ; rentabilité (Direction) avec le coût horaire moyen réglé dans Paramètres.
- Critères d'acceptation : un travail supplémentaire classé « À facturer » apparaît dans le récapitulatif et dans « À facturer » ; rentabilité exacte sur un cas fictif (tests) ; un technicien et le Bureau ne voient jamais la rentabilité ni le coût horaire (tests).
- Touche : `apps/worksites` (migrations ; le coût horaire y vit aussi), « À facturer ».
- En parallèle : F8.
- JP : rien.

### F8 — Documents et recherche globale

- But : tout retrouver en quelques secondes (D-104, D-105).
- Rubriques : Documents ; champ de recherche de l'en-tête ; bloc « Documents récents ».
- Contenu : documents rattachés à un immeuble, un logement, un chantier, une intervention ou à l'entreprise ; pièces jointes de la V1 et documents des chantiers réunis ; vidéos courtes ; visibilité (bureau seulement par défaut, « contient des prix » jamais montré) ; recherche du Bureau et de la Direction, groupée par type, alimentée par chaque application.
- Critères d'acceptation : une recherche sur un numéro, une adresse, un nom de chantier ou de document trouve l'objet en moins d'une seconde sur des données fictives de taille réelle ; une vidéo MP4 se lit au téléphone ; un document « contient des prix » n'est jamais servi à un technicien (tests).
- Touche : nouvelle application `documents` (migrations), en-tête (`base.html`), `apps/interventions/attachments.py` (sans migration), taille des envois (proxy) ; espace disque et sauvegardes suivis avec T3.
- En parallèle : F6, F7.
- JP : rien.

### F9 — Dépôt / stocks

- État : livré par sa PR le 19.12.2026 (spécification 017, décisions D-290 à D-299, menaces TM-065 à TM-069) ; aucune étape du serveur.
- But : savoir ce qui sort du dépôt, sans commandes ni prix (D-106).
- Contenu : familles et articles (unité, quantité, seuil, emplacement) ; « J'ai pris » sur le téléphone, avec la ligne de matériel ajoutée à l'intervention ou au chantier ; notification à la Direction à chaque prise (désactivable) et sous le seuil ; entrées et inventaires avec journal ; stock négatif signalé.
- Critères d'acceptation : une prise depuis une intervention baisse le stock et ajoute la ligne de matériel ; la Direction est notifiée ; deux prises simultanées comptent toutes les deux (tests de concurrence).
- Touche : nouvelle application `stock` (migrations) ; écrans du terrain (sans migration dans `interventions`).
- En parallèle : F10.
- JP : rien ; le client saisit ses articles, ou les importe avec F15.

### F10 — Groupes de discussion (spécification 012)

- But : remplacer les groupes de messagerie, dans l'application (D-107).
- Contenu : groupes et membres ; messages texte, photos, documents ; notification à chaque message (coupée par groupe au choix) ; non lus au menu ; message retiré par son auteur ; groupe archivé par la Direction ; conversation ouverte rafraîchie toutes les 15 s environ.
- Critères d'acceptation : un message arrive chez chaque membre (notification) ; un non-membre reçoit 403 ; la page reste fluide avec 1 000 messages.
- Touche : nouvelle application `chat` (migrations).
- En parallèle : F9.
- JP : rien. Si le client préfère un simple lien vers ses groupes WhatsApp, le lot se réduit à ce lien.
- État (19.12.2026) : livré par la PR du lot (spécification 012, D-230 à D-238) : groupes créés et gérés par le bureau, « Tous les groupes » pour la Direction (sans les messages), messages, photos réduites dans le téléphone et documents PDF (contrôles de la V1), notifications à chaque message (coupées par groupe, pas pendant la lecture), non-lus au menu et sur la tuile du téléphone, message retiré par son auteur, groupe archivé par la Direction (lecture seule), rafraîchissement d'environ 15 s sans prolonger la session. Reste : décisions « proposé (agent) » à valider au premier usage ; durée de conservation des messages à trancher par le client (gardés tant que le groupe existe, D-238).

### F11 — Sous-traitants

- But : donner aux sous-traitants l'accès à leurs seuls chantiers (D-108).
- Contenu : rôle « Sous-traitant » (double authentification obligatoire, date de fin d'accès), rattaché à une entreprise du répertoire ; ses chantiers, étapes, plans et documents montrés ; photos, observations, date de fin annoncée ; groupe du chantier ; ses étapes au planning du bureau.
- Critères d'acceptation : un sous-traitant reçoit 403 sur toute adresse hors de ses chantiers, sur chaque dépannage et sur toute donnée de facturation (tests négatifs complets) ; son accès s'arrête à la date de fin.
- Touche : `apps/accounts` (nouveau rôle : migration de la contrainte des rôles), `apps/worksites`, `apps/documents`, `apps/chat`.
- En parallèle : F12.
- JP : rien ; le client règle avec ses sous-traitants la confidentialité des données (adresses, occupants).

### F12 — Géolocalisation et véhicules

- But : voir sur une carte où l'équipe travaille aujourd'hui ; gérer les véhicules ; position des véhicules seulement si le client équipe ses véhicules (D-109).
- Rubrique : Géolocalisation, onglet Véhicules.
- Contenu : carte des lieux du jour (bibliothèque de carte libre servie par Fildeau ; fond de carte public, ajouté à la politique de sécurité du contenu) ; adresses converties par le serveur et gardées en cache ; véhicules et échéances (notification à la Direction) ; réception des positions des traceurs, construite mais désactivée (format ouvert choisi au plan selon le traceur), visible par la Direction seulement, pendant les heures de travail, gardée 30 jours ; jamais de localisation des téléphones.
- Critères d'acceptation : la carte du jour montre chaque lieu prévu ; sans traceur, aucune position n'est affichée ni stockée ; positions de test reçues, affichées puis effacées après 30 jours (tests) ; un technicien reçoit 403.
- Touche : nouvelle application `fleet` (migrations), `apps/core/middleware.py` (une source d'images en plus), bibliothèque de carte épinglée.
- En parallèle : F11.
- JP : décider des traceurs avec le client (achat et abonnement), information écrite des employés et règlement (juridique : nLPD, OLT 3), poser le secret du fournisseur sur le serveur. Sans cela : carte et véhicules, sans position.

### F13 — bexio

- But : préparer les factures dans bexio sans ressaisie, et y lire leur état (D-110).
- Contenu : connexion du compte bexio par la Direction (autorisation révocable, jetons chiffrés) ; liens entre répertoire et contacts bexio ; « Préparer la facture dans bexio » depuis « À facturer » (brouillon avec heures facturables, matériel en texte, rapport PDF) ; état des factures relu chaque nuit et à la demande (« Facturée » avec son numéro) ; devis acceptés proposés pour créer un chantier ; acomptes rapprochés.
- Critères d'acceptation : contre un faux serveur bexio local (tests de contrat), un brouillon est créé avec les bonnes lignes et le bon contact ; une facture envoyée passe « Facturée » ; une panne de bexio n'empêche rien d'autre et se signale ; déconnecter efface les jetons.
- Touche : nouvelle application `bexio` (migrations), « À facturer » (`apps/interventions`, sans migration), `apps/worksites`.
- En parallèle : F14.
- JP : vérifier que l'offre bexio du client donne accès à l'API (coût éventuel), enregistrer l'application chez bexio, poser les secrets sur le serveur ; la Direction du client autorise la connexion. Sans cela : référence de facture saisie à la main, comme aujourd'hui.
- État (22.12.2026) : codé sur la branche `f13-bexio` (spécification 022, D-380 à D-389, TM-090 à TM-094), recetté contre le faux bexio du dépôt (contrat vérifié après chaque essai, parcours E2E) : connexion par la Direction, contacts, brouillons des interventions et des chantiers sans doublon, relecture de nuit et au bouton, devis acceptés à la création d'un chantier, acomptes rapprochés (lecture seule), pannes ; désactivé d'office. Restent la revue, la QA et la livraison par la PR du lot ; puis l'étape `files` (minuteur `fildeau-bexio.timer`) et l'activation par JP (runbook, « bexio : activation » ; hypothèses H-01 à H-12 à contrôler).

### F14 — Entretiens périodiques

- État : livré par sa PR le 19.12.2026 (spécification 014, décisions D-250 à D-259, menaces TM-050 à TM-054) ; minuteur du serveur installé par l'étape `files` de JP.
- But : ne plus oublier les entretiens réguliers (D-111).
- Contenu : règles par lieu, fréquence entièrement réglable, demande créée 30 jours avant l'échéance dans « À planifier », marquée « Entretien » ; suspension, arrêt, historique.
- Critères d'acceptation : une règle « tous les 6 mois » crée chaque demande une seule fois, au bon jour, même si la tâche tourne deux fois (tests) ; les échéances ne glissent pas.
- Touche : nouvelle application `maintenance` (migrations), tâche quotidienne du serveur ; création de demande par le service de la V1.
- En parallèle : F13.
- JP : rien.

### F15 — Tableaux, statistiques et reprise des fichiers Excel

- But : remplacer les fichiers Excel de suivi et donner des chiffres simples à la Direction (D-112).
- Contenu : vues prêtes à l'emploi (suivi des chantiers, interventions sans bon reçu, heures par mois, à facturer, entretiens à venir) avec filtres, tri et export ; statistiques (Direction) en graphiques simples rendus par le serveur ; page d'import des fichiers actuels (répertoire, chantiers, articles du dépôt), utilisée par le client lui-même : aperçu, erreurs ligne par ligne, puis import.
- Critères d'acceptation : chaque vue remplace une colonne de fichier Excel actuel ; un import fictif avec erreurs n'importe rien tant qu'elles restent ; les graphiques se lisent sans couleur et au lecteur d'écran.
- Touche : nouvelle application `tables` ; `apps/exports`.
- En parallèle : T4.
- JP : rien ; le client importe ses fichiers lui-même (aucun agent ne voit ces données).
- État (21.12.2026) : codé sur la branche `f15-tableaux` (spécification 021, D-340 à D-349, TM-085 à TM-089) : cinq tableaux avec filtres, tri, pages et exports, statistiques de la Direction, import des trois sortes avec modèles, aperçu et import tout ou rien ; restent le look, les contrôles complets, la revue, la QA et la livraison par la PR du lot ; la correspondance avec les colonnes des fichiers Excel (SC-001) se valide avec le client au premier usage.

### T4 — Préproduction et mise en production

- But : essayer chaque version avant le client, puis passer en production (D-116).
- Contenu : préproduction sur le même serveur (base, fichiers et sauvegardes à part, données fictives, accès par tunnel SSH) ; chaque fusion part d'abord en préproduction, puis la même image en production si les contrôles passent ; rôle de base en deux temps (D-070, EXC-01) ; exercice du retour arrière par le bouton ; verrouillage des copies de sauvegarde ; domaine du client ; restauration sur un serveur temporaire si JP en accepte le coût.
- Critères d'acceptation : une fusion passe par la préproduction puis la production sans coupure (preuves comme D-071) ; une préproduction en échec arrête la mise en production ; retour arrière exercé ; aucune donnée réelle en préproduction.
- Touche : `deploy/`, `scripts/`, `.github/workflows/`, `docs/operations/`, un ADR.
- En parallèle : tout lot fonctionnel à partir de F2 ; pas avec T3.
- JP : faire pointer le domaine du client ; approuver EXC-01 et les risques de D-063 ; accord pour changer le rôle de la base réelle en deux temps ; coûts éventuels : serveur temporaire de restauration, verrouillage des copies, serveur plus grand si la préproduction ne tient pas.
- État (19.12.2026) : **fait** par la PR du lot (spécification 013, D-240 à D-249, ADR-0007) : préproduction outillée et testée en local, mise en ligne en deux étapes prête (inactive sans la variable `PREPROD_ENABLED`), rôles de la base en deux temps (`db-mode`), parcours essentiels, procédures de JP chiffrées au runbook, liste de l'effacement de la nuit relue. **En attente de la session principale** : installation sur le serveur, seconde clé, activation et retour arrière exercé, hors des heures de travail (runbook, « Préproduction : installation et bascule »). **En attente de JP** : les points ci-dessus (runbook, « Ce qui attend JP »).

### R — Recette complète et guide

- But : tout vérifier de bout en bout et remettre un bloc prêt à l'emploi (D-117).
- Contenu : scénarios de bout en bout de chaque rôle en préproduction (données fictives), au bureau et au téléphone ; QA et revue de sécurité GStack ; refus de chaque rôle ; accessibilité ; temps de réponse en « 4G lente » ; sauvegarde et restauration ; guide du client, version 2, sur le Drive privé (une page par rubrique) ; « mode client » (comment demander une évolution) ; liste finale de ce qui attend JP.
- Critères d'acceptation : chaque critère des lots F1 à F15 revérifié ensemble ; aucune violation d'accessibilité ; aucun écran factice ; guide relu.
- JP : comptes du client, partage du guide (personnes nommées), essai sur de vrais téléphones, validation des décisions D-090 et suivantes.

## Ce qui attend JP

Tout le reste se construit sans lui. Rien ici ne bloque un lot : chaque lot livre sa fonction, et seule l'activation attend.

| Lot | Ce que JP fait | Pourquoi lui | Sans cela |
|---|---|---|---|
| T2 | Activer sa propre double authentification | Son compte | — |
| T3 | Accord pour la tâche planifiée mensuelle (cloud de Claude ; secours sur son poste) | Tâche durable de son compte | Pas de bilan mensuel ; les alertes restent |
| F3 | Créer la boîte e-mail des bons, poser son mot de passe sur le serveur, faire suivre les bons avec le client | Comptes, secret | Dépôt manuel des bons |
| F12 | Traceurs : choix, achat et abonnement ; information écrite des employés et règlement ; secret du fournisseur | Coût, juridique, secret | Carte et véhicules, sans position |
| F13 | Accès à l'API selon l'offre bexio du client, enregistrement de l'application, secrets sur le serveur | Comptes, secrets, coût éventuel | Référence de facture saisie à la main |
| T4 | Domaine du client ; EXC-01 et D-063 ; accord pour la base réelle en deux temps ; coûts éventuels (restauration, verrouillage, serveur) | DNS, approbations, coûts | Reste sur le nom actuel du serveur |
| R | Comptes du client, partage du guide, vrais téléphones, validation des décisions | Comptes, partage | — |

Déjà demandé et toujours valable : « Attendu de JP » dans `docs/plans/current.md` (guide version 1, comptes, EXC-01, premiers essais, secret `DEPLOY_DOMAIN` si besoin).

À trancher par le client, sans bloquer (valeurs prudentes appliquées en attendant) : accord des employés pour leur photo (F4) ; durée de conservation des absences, des messages des groupes et des positions (F4, F10, F12) ; confidentialité avec les sous-traitants (F11) ; nombre de sous-traitants (contradiction 6 de la discovery).

## Hors programme (vision, D-118)

À rouvrir seulement sur demande : marque blanche et plusieurs entreprises (B-73) ; applications des stores (comptes d'éditeur : environ 99 USD par an chez Apple, 25 USD une fois chez Google) ; abonnement et tarif, contrat de maintenance avec le client (question commerciale de JP, [F229]) ; rapport rédigé par IA (abonnement, données envoyées à un tiers) ; mode hors ligne complet ; autres langues ; choix d'un thème de couleurs (les couleurs restent des variables du look).

Divers techniques reportés : contribution générique au starter (test du lanceur dépendant de l'encodage Windows, sans données du client) ; paquet du registre d'images rendu public (décision et accord de JP : publication, D16).
