# Recherche : Tableaux, statistiques et reprise des fichiers Excel (lot F15)

Décisions techniques du lot, prises par l'agent le 21.12.2026 et consignées comme D-345 à D-349 (« à valider au premier usage »). Chaque point : décision, raison, solutions écartées.

## R1 : Une app `tables` sans modèle (D-345)

**Décision** : nouvelle app `apps/tables`, sans modèle ni migration.

- Les tableaux et les statistiques se calculent à chaque page, sur les données des apps existantes, lues par leurs fonctions publiques (frontières : `tests/test_boundaries.py`).
- L'import crée ses fiches par les fonctions de création des apps concernées (répertoire, chantiers, dépôt), jamais par un accès direct à leurs tables quand une fonction existe.
- Rien n'est stocké en plus, sauf les lignes du journal (export, import).

**Raison** : aucun total stocké ne peut diverger de la fiche ; aucune migration, donc rien à vérifier contre la version en service (D-071) ; retrait du lot possible sans reste dans la base.

**Écartées** :

- vues matérialisées ou tables de totaux : plus rapides, mais à tenir à jour, pour quelques centaines de chantiers et quelques milliers d'interventions par an ;
- un modèle « envoi d'import » gardé entre l'aperçu et l'import : contenu des fichiers du client gardé dans la base, effacement à organiser (voir R4).

## R2 : Sources des tableaux et lectures groupées (D-345)

**Décision** : chaque tableau lit ses données en un nombre fixe de requêtes, quel que soit le nombre de lignes.

- **Chantiers** : `Worksite.objects.with_progress(today)` (étapes, retard, prochaine fin en une requête), états et retard par `apps/worksites/states.py` (`worksite_state`, `summary`), comme la liste des chantiers (`sheets.rows`) ; acomptes : une somme groupée par chantier passée à `finance.balance` ; travaux « À facturer » : un comptage groupé ; rentabilité : `finance.profitability` avec `finance.current_rate()`, lu une fois.
- **Heures des chantiers** : le registre (`apps/worksites/hours.py`) calcule aujourd'hui un chantier à la fois, en plusieurs requêtes chacun (`apps/timesheets/sites.py`, `worksite_hours`). Le lot ajoute au registre une lecture groupée, `many(worksites, now)`, fournie par l'app des heures avec les mêmes règles (journées de l'équipe, partage entre chantiers du même jour, heures notées à part, chantier annulé), en un nombre fixe de requêtes. Un test vérifie, sur des données fictives variées, que `many` rend pour chaque chantier exactement ce que rend `of`. Sans app des heures, `many` rend un dictionnaire vide et le tableau écrit « Heures pas disponibles ».
- **Sans bon reçu** : interventions visibles du bureau, non annulées, sans pièce jointe « Bon de travail » gardée (`AttachmentKind.BON`) ; intervenants par une seule lecture des affectations.
- **Heures par mois** : `apps/timesheets/days.read` pour toutes les personnes suivies d'un coup, totaux par `rules.totals` (mêmes chiffres que la carte du mois de la personne), semaines validées par `Sheet.validation`.
- **À facturer** : la même requête que la page (`interventions_visible_to`, état « Terminée », `tracking.INTERVENTION_DATE`) et le fournisseur des chantiers (`sites.provider().office(today)`).
- **Entretiens à venir** : `apps/maintenance/display.rows(rules, today=…)` (prochaine échéance et jour de création de la demande).

**Raison** : la page et l'export doivent tenir sous 2 secondes avec 500 chantiers (SC-007) ; la boucle actuelle coûterait plusieurs milliers de requêtes ; une seule règle de calcul des heures, partagée par la fiche, le tableau et les statistiques.

**Écartées** : n'afficher les heures que pour la page visible (le tri et l'export ont besoin de toutes les lignes) ; mettre les heures en cache (à invalider à chaque saisie d'heures, d'étape ou d'équipe).

## R3 : Rubrique, onglets et droits (D-345)

**Décision** :

- La rubrique « Tableaux » existe déjà dans le menu, en page « bientôt » (`soon:tableaux`, `/tableaux/`). Le lot prend sa place, comme le lot F12 l'a fait pour sa rubrique : le nombre de liens du menu ne change pas (11 au Bureau, 12 à la Direction), ni la traînée sous le dernier lien.
- Onglets de la rubrique (`apps/core/sections.py`) : Chantiers, Sans bon reçu, Heures par mois, À facturer, Entretiens à venir ; pour la Direction aussi Statistiques et Import.
- Politiques : `office` pour les tableaux et leurs exports, `direction` pour les statistiques et l'import (`apps.core.policies.access_policy`) ; un refus donne 403 sans donnée. Les parties réservées à la Direction dans une page du bureau se décident par `user.allows("direction")`, comme le suivi financier (lot F7).

**Raison** : la rubrique et sa place dans le menu sont déjà validées ; aucune régression du menu ni des pages du terrain.

**Écartées** : une entrée « Statistiques » à part dans le menu, comme sur la maquette 03 (un treizième lien, que le Bureau ne verrait pas) ; une politique nouvelle.

## R4 : Import sans rien garder (D-346)

**Décision** : l'aperçu et l'import lisent tous deux le fichier envoyé ; rien n'est gardé entre les deux.

1. La page d'import est un formulaire : sorte, fichier, bouton « Vérifier ».
2. « Vérifier » envoie le fichier par HTMX ; la réponse remplace la zone d'aperçu dans le formulaire, qui garde le fichier choisi.
3. L'aperçu porte un jeton signé (sorte, compte, empreinte SHA-256 du fichier, validité 2 heures). Le bouton « Importer » n'existe que sans erreur.
4. « Importer » renvoie le même formulaire (fichier et jeton) en envoi ordinaire. Le serveur vérifie le jeton (signature, durée, compte, sorte, empreinte du fichier reçu), relit et revérifie tout, puis importe dans une seule transaction, sous un verrou de base propre à l'import (`pg_advisory_xact_lock`). La page de résultat suit le schéma envoi, redirection, lecture.
5. Si une erreur apparaît entre l'aperçu et l'import (une fiche créée entre-temps devient « déjà présente », une famille d'articles retirée), rien n'est importé et l'aperçu revient avec les erreurs.

La vérification contrôle d'abord la forme de chaque ligne (colonnes obligatoires, longueurs, montants, dates), puis l'existence des fiches (D-344). Elle fait enfin l'import **à blanc** : les créations passent par les fonctions des apps, chaque ligne dans son point de reprise, annulé aussitôt après l'essai, réussite ou erreur (revue technique R2 : aucun verrou gardé d'une ligne à l'autre, rien à annuler à la fin). Les règles propres aux apps (pas de montant dans le nom d'un article, homonymes d'un client, montant du devis) donnent ainsi les mêmes erreurs à la vérification et à l'import, sans être recopiées. Une fiche déjà présente n'est jamais passée à ces fonctions, qui pourraient la compléter (`find_or_create_requester`) : rien n'est modifié (D-343).
6. Sans JavaScript, l'aperçu revient en page entière ; le navigateur vide le champ du fichier, et la page demande de choisir de nouveau le même fichier (l'empreinte le vérifie).

**Raison** :

- le fichier et son contenu ne sont jamais enregistrés : rien à effacer, ni la nuit ni après un jour (FR-024) ;
- un double clic ou un second onglet n'importe rien de plus : le verrou fait passer les imports l'un après l'autre, et le second trouve tout « déjà présent » (D-343) ;
- l'empreinte empêche d'importer un autre fichier que celui de l'aperçu.

**Écartées** :

- garder le contenu lu dans la base entre l'aperçu et l'import : il faudrait l'effacer ; l'effacement de la nuit (`purge_expired`) passe une fois par jour, donc un envoi pourrait rester jusqu'à 26 heures ;
- garder le fichier dans `media/` : même problème, plus un fichier dans les sauvegardes ;
- un jeton qui porterait les lignes lues : jusqu'à 5 000 lignes dans la page.

## R5 : Lecture des fichiers (D-349)

**Décision** :

- **Taille** : au plus 5 Mo, refusé avant toute lecture (le serveur web accepte des envois bien plus gros) ; le fichier est reçu en mémoire seulement, par un gestionnaire d'envoi qui s'arrête au-delà de 5 Mo pendant la réception : Django n'écrit aucun fichier temporaire, dont `/tmp` est sur le disque (revue technique R1) ; au plus 5 000 lignes de données, sans compter les titres (D-341).
- **Nature** : `apps/core/uploads.py` ne connaît que les PDF et les images ; le lot contrôle lui-même : un .xlsx doit commencer comme une archive ZIP, un CSV doit se décoder en texte sans caractère nul.
- **Excel (.xlsx)** : openpyxl, déjà utilisé pour les exports, avec defusedxml (revue technique R3), en lecture seule, valeurs seulement (aucune formule calculée), première feuille seulement ; lecture arrêtée après 1 000 lignes vides de suite, dit dans l'aperçu (revue technique R7). Avant de l'ouvrir, le fichier est contrôlé comme archive : au plus 200 éléments et 50 Mo une fois décompressé, sinon refusé (« fichier Excel abîmé ou trop gros »). Les fichiers .xls (ancien format), .xlsm et .ods sont refusés avec un message qui dit d'enregistrer en .xlsx ou en CSV.
- **CSV** : UTF-8 (avec ou sans marque d'ordre), sinon Windows-1252, comme Excel en Suisse l'écrit ; séparateur « ; » ou « , », choisi d'après la ligne des titres ; guillemets à la manière d'Excel.
- **Titres** : la première ligne non vide. Chaque titre est comparé au modèle sans tenir compte des majuscules, des accents ni des espaces en trop. Une colonne obligatoire absente ou une colonne inconnue est une erreur du fichier, nommée ; aucune colonne n'est ignorée sans le dire.
- **Valeurs** : textes nettoyés (espaces en trop, retours à la ligne dans un nom) ; montants et quantités à la manière suisse avec les fonctions de saisie existantes (« 1'250.50 », « 1 250,50 », « 1250.5 ») ; dates « 05.12.2026 », « 5.12.2026 », ISO, ou date d'une cellule Excel.
- **Erreurs** : numéro de ligne tel qu'Excel l'affiche (titres en ligne 1), colonne, raison en français simple ; au plus 200 erreurs montrées, avec leur nombre total.

**Raison** : les deux formats que le bureau sait produire ; le contrôle d'archive borne la taille ; defusedxml, déjà verrouillé et jusqu'ici outil de dev seulement, devient une dépendance de l'application : les essais et l'image lisent le XML de la même façon et refusent DTD et entités (revue technique R3).

**Écartées** : expat seul sans defusedxml (les essais, où defusedxml est présent, et l'image, où il manquait, ne liraient pas le XML de la même façon ; revue technique R3) ; pandas (lourd, conversions implicites de types) ; détection automatique de l'encodage par une bibliothèque (dépendance, erreurs silencieuses).

## R6 : Graphiques rendus par le serveur (D-347)

**Décision** : SVG en ligne, géométrie calculée en Python (`apps/tables/charts.py`), dessiné par un gabarit ; aucun JavaScript, aucune bibliothèque.

- Barres verticales pour les séries par mois, barres horizontales pour les heures par personne et la rentabilité par chantier.
- Lisible sans couleur : chaque valeur écrite au bout de sa barre ; seconde série en hachures (motif SVG), avec une légende qui montre le motif ; axe zéro marqué ; valeurs négatives (rentabilité) de l'autre côté de l'axe, signe écrit.
- Lecteur d'écran : le SVG porte `role="img"`, un titre et une description courte ; le tableau de ses chiffres suit, visible, avec ses en-têtes.
- CSP stricte : seulement des attributs de présentation SVG et des classes ; aucun attribut `style`, aucun `<style>` dans le SVG.
- Couleurs et polices du style « Noir Premium », comme la maquette 03 du tableau de bord.

**Raison** : la CSP interdit les scripts et styles en ligne ; une bibliothèque de graphiques côté navigateur serait une dépendance de plus, servie au bureau, pour quatre graphiques simples.

**Écartées** : image PNG produite par le serveur (illisible au lecteur d'écran, floue au zoom) ; bibliothèque JavaScript (CSP, poids, dépendance).

## R7 : Calcul des statistiques (D-342, D-347)

**Décision** :

- Aucun champ ne garde le premier « Démarrer » ni le passage à « Terminée » : `Assignment.started_at` ne tient que le chronomètre en cours et s'efface à l'arrêt. Les deux dates se lisent au journal, qui les garde toutes : première entrée `assignment.start` d'une intervention, et première entrée `intervention.status` dont la nouvelle valeur est le libellé de « Terminée » (visite du terrain ou geste du bureau). Le journal note l'identifiant de l'objet en texte : les entrées sont lues par action et par date, puis rattachées en Python.
- Interventions par mois : demandes comptées par mois de création ; terminées comptées par mois de leur première entrée « Terminée » ; douze derniers mois civils ou une année civile, en heure suisse ; les mois sans donnée valent 0.
- Délais : interventions créées dans la période, et leurs premières entrées lues en une requête par action ; médiane en Python (`statistics.median`), au dixième de jour, par mois de création, avec le nombre compté (D-342).
- Heures par personne et rentabilité des chantiers terminés : les mêmes fonctions que les tableaux (R2), donc les mêmes chiffres que la fiche.

**Raison** : quelques milliers d'interventions par an tiennent en mémoire ; PostgreSQL saurait calculer la médiane, mais l'ORM de Django ne l'offre pas, et une requête écrite à la main serait plus difficile à tester.

**Écartées** : moyenne (une intervention restée ouverte des mois fausse tout) ; totaux stockés chaque nuit (R1).

## R8 : Exports (D-348)

**Décision** : chaque tableau s'exporte en .xlsx ou en CSV par les fonctions de `apps/exports` déjà en service.

- Mêmes colonnes et mêmes droits qu'à l'écran : la liste des colonnes est filtrée selon le rôle avant l'affichage, le tri et l'export.
- Lignes filtrées, dans l'ordre affiché, toutes les pages ; au plus 10 000 lignes, au-delà un message demande de filtrer et rien n'est produit (D-341).
- Montants, heures et dates en vraies valeurs de tableur dans le .xlsx : `xlsx_bytes` accepte du texte, des dates et des `Decimal` ; les heures partent en heures décimales (96 h 30 → 96,50), les nombres en `Decimal` entiers. Le CSV suit `csv_bytes` (UTF-8 avec marque, « ; », guillemets partout), que l'Excel suisse relit.
- Textes neutralisés s'ils commencent par « = », « + », « - », « @ », une tabulation ou un retour : un tableur ne les prend jamais pour une formule.
- Journal : `export.table`, avec le tableau, le format, les filtres et le nombre de lignes, jamais le contenu (FR-012).

**Écartées** : export en arrière-plan avec un lien envoyé plus tard (inutile à ce volume) ; PDF (hors du lot).

## R9 : Rien à faire sur le serveur

Aucune migration, aucun minuteur, aucun réglage, aucune variable d'environnement : rien n'est gardé, donc rien à effacer la nuit, et `purge_expired` n'a pas de crochet nouveau. La mise en ligne est un `deploy` ordinaire, sans coupure (D-071, D-078).
