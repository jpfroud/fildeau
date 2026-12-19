# Recherche : Suivi financier des chantiers (lot F7)

**Date** : 2026-12-19 · **Spécification** : [spec.md](spec.md) · **Plan** : [plan.md](plan.md)

Chaque point : décision, raison, solutions écartées. Les décisions D-335 à D-339 du registre (`docs/project/decisions.md`) reprennent R1 à R5 ; R6 à R9 sont des choix d'exécution sans décision propre.

## R1 — Place du code : tout dans `apps/worksites` (D-335)

**Décision** : le lot vit entièrement dans `apps/worksites`. Trois modules nouveaux :

- `extras.py` : écritures des travaux supplémentaires (noter avec ses photos, classer, retirer) ;
- `finance.py` : écritures des acomptes et du coût horaire, et calculs purs (reste à facturer, budget consommé, rentabilité) ;
- `views_finance.py` : pages et gestes du lot.

Deux fichiers d'adresses : les gestes d'un chantier dans `urls.py` (sous `/chantiers/<numéro>/`), l'onglet de Paramètres dans `urls_cost.py` (`/reglages/cout-horaire/`, espace de noms `hourly_cost`), parce que les réglages vivent sous `/reglages/` et qu'un même `app_name` ne peut pas être inclus deux fois.

**Raison** :

- le backlog le dit (« Touche : `apps/worksites` (migrations ; le coût horaire y vit aussi) ») ;
- travaux supplémentaires, acomptes et budget sont des attributs du chantier : mêmes règles d'état (annulé, terminé, facturé), même verrou, même historique, même fiche ;
- les heures du chantier arrivent déjà par le registre `worksites.hours` du lot F6.

**Écarté** :

- une app `finance` au-dessus de `worksites` : il faudrait des registres pour la tuile, la liste de l'onglet « Étapes », la carte du panneau, le récapitulatif, les nombres de « À facturer » et la règle « une étape qui a un travail supplémentaire ne se retire pas » : beaucoup d'indirection pour aucun gain ;
- le coût horaire dans `core.SiteSettings` (« Entreprise ») : `site_settings` est placé dans le contexte de chaque page connectée, terrain compris (`apps/core/context_processors.py:14`), et n'importe quel gabarit pourrait l'écrire ; le coût horaire reste à part, réservé à la Direction, avec son propre journal (R5 ; revue technique, constat 1.5).

## R2 — Données : trois tables, deux champs, une migration additive (D-336)

**Décision** : migration `worksites/0002`, seulement des ajouts (`apps/core/migration_safety.py`) :

- `ExtraWork` (travail supplémentaire) : chantier, étape facultative, description, auteur, moment ; état `to_classify` / `billable` / `not_billable` avec auteur et moment du dernier classement ; `after_invoice` (noté sur un chantier facturé) ; retrait doux ;
- `Deposit` (acompte) : chantier, montant `Decimal(12, 2)` positif, date, référence facultative (50), auteur, moment ; retrait doux ;
- `LabourCost` (coût horaire) : une seule ligne (`pk = 1`, comme `core.SiteSettings`), montant `Decimal(5, 2)` de 0.01 à 999.99, auteur et moment du dernier réglage ; créée par `get_or_create(pk=1, defaults=…)` au premier réglage, relue ensuite sous verrou (`select_for_update`) avant de lire l'ancien montant, journal seulement d'un changement, comme `set_alert_delay` (`apps/notifications/urgent.py:506` ; revue technique, constat 1.3) ;
- `Worksite.hours_budget` : entier facultatif, de 1 à 99 999 ;
- `Photo.extra_work` : lien facultatif ; une photo appartient au plus à une observation ou à un travail supplémentaire (contrainte).

Contraintes de la base en plus des formulaires : montants et budget dans leurs bornes, état parmi les trois valeurs, classement complet (auteur et moment ensemble), retrait complet, description non vide.

**Raison** :

- la version en service ignore les tables et colonnes nouvelles ; aucune donnée existante n'est réécrite ;
- chaque valeur interrogée ou contrainte seule a sa colonne (état pour les nombres de « À facturer », montant pour les totaux) ;
- la photo d'un travail supplémentaire reste une photo du chantier : même réduction, même vignette, même retrait, même onglet « Photos », même droit d'accès au fichier (D-227).

**Écarté** :

- une table de photos propre aux travaux supplémentaires : double code de réduction, de service et de retrait ;
- un coût horaire daté (D-334) ;
- un récapitulatif stocké : il se calcule (rien en double, FR-008).

## R3 — Heures du chantier en minutes (D-337)

**Décision** : `WorksiteHours` (registre du lot F6, `apps/worksites/hours.py`) reçoit `minutes: int | None = None`, le total arrondi que `apps/timesheets/sites.py` calcule déjà avant de le mettre en texte ; sans fournisseur, tout le relevé vaut `None` et la carte écrit « Heures pas disponibles », sans budget comparé ni rentabilité (revue technique, constat 1.4). Le budget et la rentabilité partent de ces minutes ; le texte « 96 h 30 » reste celui du lot F6 ; les écarts (« Dépassé de 16 h 30 ») s'écrivent avec `duration_label` (`apps/interventions/models.py`), la même écriture que les heures du lot F6.

**Raison** : une seule source pour les heures d'un chantier ; la valeur par défaut garde intacts les appels et les tests qui ne la donnent pas, et une absence ne se lit jamais comme 0 h (une rentabilité égale au devis serait fausse) ; aucune requête de plus, le panneau calcule déjà ces heures.

**Écarté** : relire le texte « 96 h 30 » (fragile) ; recalculer les heures dans `worksites` (frontière `worksites ← timesheets`, `tests/test_boundaries.py`).

## R4 — Calculs en `Decimal`, arrondis écrits (D-338)

**Décision** : fonctions pures de `finance.py`, en `Decimal`, arrondi `ROUND_HALF_UP` :

- reste à facturer sur le devis = devis − acomptes, jamais négatif ; au-delà : `CHF 0,00` et l'excédent écrit à part ; sans devis : « montant du devis manquant » ;
- main-d'œuvre = minutes × coût ÷ 60, arrondie au centime ; rentabilité = devis − main-d'œuvre ; part du devis = rentabilité ÷ devis × 100, au dixième (aucune part si le devis vaut 0) ; sans devis ou sans coût : ce qui manque, sans chiffre ;
- budget consommé = minutes ÷ (budget × 60), en pour cent entier ; dépassement = minutes − budget × 60 quand il est positif.

Cas de la spécification (SC-001) : 5 790 min × CHF 65,00 ÷ 60 = CHF 6 272,50 ; 12 000.00 − 6 272.50 = CHF 5 727,50 ; 5 727.50 ÷ 12 000.00 = 47,7 %.

**Saisie suisse** : un champ de montant commun (`AmountField`) accepte « 12'500.50 », « 12 500,50 », « 12’500 » (apostrophes droite et typographique, espaces, espaces insécables), refuse un texte qui mêle point et virgule, plus de deux décimales, et les bornes de chaque champ. Il sert aux acomptes, au coût horaire et au montant du devis du lot F5 (même carte, même saisie ; aujourd'hui `DecimalField`, qui refuse « 12'500 »). `AmountField` vit dans `apps/worksites/forms.py` (revue, D2) et rend un champ texte `inputmode="decimal"`, `autocomplete="off"` : un `type="number"` bloquerait ces formes dans le navigateur (revue, constat 2.2). Le montant du devis garde son contrat : vide, « 0 », « 48763.20 » et « 48763 » admis comme avant, mêmes bornes, « -1 » refusé avec le même message (revue, R2).

**Écriture** : « CHF » suivi de `floatformat:"2g"`, comme le devis du lot F5 : « CHF 12 000,00 » (virgule décimale, espace insécable entre les milliers), dans les gabarits et, par la même fonction de Django, dans les lignes du journal (revue, R3).

**Raison** : aucun flottant pour de l'argent ; des arrondis écrits et testés ; une seule règle de saisie pour les montants d'une même carte.

**Écarté** : `float` ; arrondi bancaire (`ROUND_HALF_EVEN`, surprenant sur un écran) ; la localisation de Django (`USE_THOUSAND_SEPARATOR`), qui changerait l'affichage et la saisie de tout le site.

## R5 — Droits, contextes et journal (D-338)

**Décision** :

- chaque vue déclare sa politique : `authenticated` puis le chantier visible (noter, retirer son travail), `office` (classer, retirer pour le bureau, acomptes, récapitulatif, budget par la fiche), `direction` (onglet « Coût horaire ») ;
- le contexte d'une page du terrain ne reçoit jamais l'état d'un travail, `after_invoice`, un montant ni un acompte : la vue de la liste construit pour le terrain une forme réduite (description, auteur, date, étape, photos, retrait permis) ;
- la rentabilité n'est calculée que si la personne a le rôle Direction : pour le Bureau, la carte reçoit `None` à la place (contrôlé par un test sur le contexte) ;
- journal : travaux et acomptes au type `worksite` du chantier, comme ses photos et observations (`field` = `extra:<id>` ou `deposit:<id>`), lus par l'historique du chantier, au bureau, avec leurs phrases dans `history_text` (revue technique, constat 1.1) ; `labour_cost` à part (lu seulement par l'onglet « Coût horaire » de la Direction). Aucun autre lecteur du journal ne lit ces entrées (lecteurs actuels : historiques d'un chantier, d'une intervention et d'un entretien, activité des interventions, double authentification : tous filtrés par type).

**Raison** : les fuites se préviennent à la construction du contexte, puis se vérifient sur le texte servi (tests de fuite, comme D-221 et le lot F6).

**Écarté** : cacher dans le gabarit seulement (une erreur de gabarit fuirait) ; journaliser le coût horaire sous `worksite` (l'historique de chaque chantier, lu par le Bureau, le montrerait).

## R6 — « À facturer » et récapitulatif (D-339)

**Décision** :

- le fournisseur des chantiers (`provider.Provider.office`) lit en une requête groupée, pour les chantiers terminés, le nombre de travaux non retirés par état ; la ligne du chantier dans « Chantiers terminés (n) » montre « 1 travail supplémentaire à facturer » et, s'il y en a, « 2 à classer » ; elle mène toujours à la fiche (lot F5) et le lien « Récapitulatif » la suit, jamais dedans (revue, constat 2.3) ; les nombres se calculent au rendu de la boîte, que le tableau de bord n'affiche pas (revue, constat 4.1) ;
- récapitulatif : `/chantiers/<numéro>/recapitulatif/`, bureau seulement, servi pour un chantier « Terminé » ou « Facturé » (sinon retour à la fiche avec un message) ; même page au téléphone et au bureau ; l'impression passe par la feuille d'impression déjà commune (`@media print` de `site.css` : fond blanc, texte noir) et un bouton « Imprimer » (`data-print`, gestionnaire nouveau de trois lignes dans `core/shell.js`, aucun script en ligne ; aucun n'existe encore).

**Raison** : un nombre fixe de requêtes quel que soit le nombre de chantiers ; une seule page à imprimer, sans PDF (le bureau facture dans bexio).

**Écarté** : un PDF (bibliothèque et gabarit de plus pour une page que le navigateur imprime) ; un compteur de travaux supplémentaires au tableau de bord (la maquette s1-13 n'en montre pas).

## R7 — Écrans

- **Tuile « Travaux supplémentaires »** : quatrième action de la rangée de la fiche, bleue, icône « plus dans un carré » (nouvelle, `i-plus-square`), comme la maquette s1-10 ; libellé « Travaux supplé\u00admentaires » (trait d'union conditionnel, comme les tuiles d'accès rapide) pour tenir dans une colonne à 320 px (revue, constat 2.5) ; au téléphone d'un technicien, trois tuiles (photos, observation, travaux supplémentaires), au bureau quatre (D-221 : « Ajouter un document » reste au bureau).
- **Formulaire** : celui d'une observation (description dictée ou écrite, étape facultative, « Prendre une photo », « Choisir des photos ») ; retour à l'onglet « Étapes ».
- **Liste de l'onglet « Étapes »** : bloc « Travaux supplémentaires (n) » après les observations du chantier ; chaque travail : description, auteur, date, étape, vignettes ; au bureau en plus : pastille d'état écrite (« À classer », « À facturer », « Non facturable »), « Noté après la facture », boutons « À facturer » et « Non facturable » (ou le refus écrit d'un chantier facturé).
- **Carte « Suivi financier »** (panneau du bureau, après « Heures jusqu'à maintenant ») : devis, acomptes (liste, total, « Ajouter un acompte », « Retirer »), reste à facturer, budget d'heures (si fixé), nombres de travaux par état, lien « Récapitulatif » (chantier terminé ou facturé) ; pour la Direction en plus : rentabilité avec son détail, ou ce qui manque, avec un lien vers « Coût horaire ».
- **Onglet « Coût horaire »** de Paramètres : montant actuel, dernier réglage (qui, quand), changements passés.
- **Look** : « Noir Premium » des écrans déjà faits ; classes nouvelles préfixées `fin-` ; états toujours écrits (jamais la couleur seule) ; aucune graisse au-delà de 700.

## R8 — Concurrence et idempotence

Chaque geste verrouille le chantier (`select_for_update`, comme `services._locked`) avant de lire son état : un classement ou un acompte ne passe pas pendant la saisie de la référence de facture ; deux classements simultanés passent l'un après l'autre, le dernier compte, les deux au journal. Un classement identique à l'état actuel n'écrit rien ; un retrait déjà fait répond sans rien changer ; un double envoi du formulaire d'acompte crée deux acomptes (comme deux saisies volontaires), chacun retirable.

## R9 — Données fictives et tests

- `seed_demo_worksites` (préproduction et instance locale seulement, jamais le dev partagé) ajoute des travaux supplémentaires dans les trois états, deux acomptes, un budget et un coût horaire fictifs.
- Les tests de fuite cherchent dans chaque page servie au terrain les mots du lot (« À facturer », « Non facturable », « À classer », « Noté après la facture », « Acompte », « Budget », « Rentabilité », « Coût horaire », « Suivi financier », « Récapitulatif », « CHF ») et des montants distinctifs écrits de toutes les manières suisses (comme `QUOTE_AMOUNT_TEXTS`).
- Pire cas à 320 px : un mot de 30 lettres (« W » puis 29 « m ») dans une description, une référence d'acompte et un nom, en polices de la CI (image `fildeau-dev-cifonts`).
