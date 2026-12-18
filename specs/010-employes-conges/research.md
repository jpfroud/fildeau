# Research: Employés, congés et jours fériés

Recherches et choix techniques du lot F4 (décisions D-180 à D-189). Provenance indiquée pour chaque source ; « connaissance de l'agent » signale ce qui n'a pas été relu dans une source pendant le lot.

## R1 — Jours fériés officiels des cantons

**Décision** : un catalogue de jours fériés (code, nom, règle de date) et, pour chaque canton, la liste de ses jours fériés officiels (assimilés au dimanche par le droit cantonal), dans `apps/staff/holidays.py`. Les jours usuels mais non officiels (2 janvier, 26 décembre dans certains cantons, après-midi de fête) ne sont pas dans la liste : l'entreprise les ajoute comme fermetures.

**Sources** :

- Wikipédia (FR), « Jours fériés en Suisse », tableau par canton (colonne « F » = férié officiel), consulté le 18.12.2026 par un agent de recherche du lot. C'est la source des listes ci-dessous.
- Genève : vérifiée le 18.12.2026 aux sources officielles, relues par un agent du lot. Loi genevoise sur les jours fériés (rsGE J 1 45, art. 1 al. 1) : 1er janvier, Vendredi saint, lundi de Pâques, Ascension, lundi de Pentecôte, 1er août, Jeûne genevois (jeudi qui suit le premier dimanche de septembre), Noël, 31 décembre (Restauration de la République). Page « Jours fériés officiels » du canton : dates 2026 (1.1, 3.4, 6.4, 14.5, 25.5, 1.8, 10.9, 25.12, 31.12) et 2027 (1.1, 26.3, 29.3, 6.5, 17.5, 1.8, 9.9, 25.12, 31.12), identiques au calcul ; elles servent de test. Le report au lendemain d'un jour férié tombant un dimanche (art. 1 al. 2) vaut seulement pour les entreprises non soumises à la loi fédérale sur le travail : non appliqué (une fermeture l'ajoute au besoin). Sources : https://silgeneve.ch/legis/data/rsg_j1_45.htm et https://www.ge.ch/vacances-scolaires-jours-feries/jours-feries-officiels-2022-2027 (revue : R13). Les listes des autres cantons restent de seconde main (Wikipédia).
- Näfelser Fahrt (Glaris) : premier jeudi d'avril, reporté au jeudi après Pâques s'il tombe pendant la Semaine sainte (connaissance de l'agent, non confirmée par une source pendant le lot ; à vérifier si l'entreprise choisit Glaris).

**Règles de date** :

| Code | Nom | Règle |
|---|---|---|
| `new_year` | Nouvel An | 1er janvier |
| `berchtold` | Saint-Berthold | 2 janvier |
| `epiphany` | Épiphanie | 6 janvier |
| `republic_ne` | Instauration de la République | 1er mars |
| `st_joseph` | Saint-Joseph | 19 mars |
| `naefelser_fahrt` | Näfelser Fahrt | premier jeudi d'avril, sauf Semaine sainte (voir ci-dessus) |
| `good_friday` | Vendredi saint | Pâques − 2 |
| `easter_monday` | Lundi de Pâques | Pâques + 1 |
| `labour_day` | Fête du travail | 1er mai |
| `ascension` | Ascension | Pâques + 39 |
| `whit_monday` | Lundi de Pentecôte | Pâques + 50 |
| `corpus_christi` | Fête-Dieu | Pâques + 60 |
| `jura_independence` | Commémoration du plébiscite jurassien | 23 juin |
| `national_day` | Fête nationale | 1er août |
| `assumption` | Assomption | 15 août |
| `jeune_genevois` | Jeûne genevois | jeudi qui suit le premier dimanche de septembre |
| `lundi_jeune` | Lundi du Jeûne | lundi qui suit le troisième dimanche de septembre |
| `bruder_klaus` | Saint-Nicolas de Flüe | 25 septembre |
| `all_saints` | Toussaint | 1er novembre |
| `immaculate_conception` | Immaculée Conception | 8 décembre |
| `christmas` | Noël | 25 décembre |
| `st_stephen` | Saint-Étienne | 26 décembre |
| `restoration_ge` | Restauration de la République | 31 décembre |
| `ne_jan_2` | 2 janvier (Nouvel An un dimanche) | Neuchâtel : 2 janvier si le 1er janvier est un dimanche |
| `ne_dec_26` | 26 décembre (Noël un dimanche) | Neuchâtel : 26 décembre si le 25 décembre est un dimanche |

**Listes par canton** (codes ci-dessus) :

| Canton | Jours fériés officiels |
|---|---|
| AG | new_year, berchtold, good_friday, easter_monday, ascension, whit_monday, corpus_christi, national_day, assumption, christmas, st_stephen |
| AI | new_year, good_friday, easter_monday, ascension, whit_monday, corpus_christi, national_day, assumption, all_saints, christmas, st_stephen |
| AR | new_year, good_friday, easter_monday, ascension, whit_monday, national_day, christmas, st_stephen |
| BE | new_year, berchtold, good_friday, easter_monday, ascension, whit_monday, national_day, christmas, st_stephen |
| BL, BS | new_year, good_friday, easter_monday, labour_day, ascension, whit_monday, national_day, christmas, st_stephen |
| FR | new_year, good_friday, ascension, corpus_christi, national_day, assumption, all_saints, immaculate_conception, christmas |
| GE | new_year, good_friday, easter_monday, ascension, whit_monday, national_day, jeune_genevois, christmas, restoration_ge |
| GL | new_year, naefelser_fahrt, good_friday, easter_monday, ascension, whit_monday, national_day, all_saints, christmas, st_stephen |
| GR | new_year, good_friday, easter_monday, ascension, whit_monday, national_day, assumption, christmas, st_stephen |
| JU | new_year, berchtold, good_friday, easter_monday, labour_day, ascension, whit_monday, corpus_christi, jura_independence, national_day, assumption, all_saints, christmas |
| LU | new_year, good_friday, ascension, corpus_christi, national_day, assumption, all_saints, immaculate_conception, christmas, st_stephen |
| NE | new_year, ne_jan_2, republic_ne, good_friday, labour_day, ascension, national_day, christmas, ne_dec_26 |
| NW | new_year, st_joseph, good_friday, ascension, corpus_christi, national_day, assumption, all_saints, immaculate_conception, christmas |
| OW | new_year, good_friday, ascension, corpus_christi, national_day, assumption, bruder_klaus, all_saints, immaculate_conception, christmas |
| SG | new_year, good_friday, easter_monday, ascension, whit_monday, national_day, all_saints, christmas, st_stephen |
| SH | new_year, good_friday, easter_monday, labour_day, ascension, whit_monday, national_day, christmas, st_stephen |
| SO | new_year, good_friday, ascension, corpus_christi, national_day, assumption, all_saints, christmas |
| SZ | new_year, epiphany, st_joseph, good_friday, easter_monday, ascension, whit_monday, corpus_christi, national_day, assumption, christmas, st_stephen |
| TG | new_year, good_friday, easter_monday, ascension, whit_monday, national_day, christmas, st_stephen |
| TI | new_year, epiphany, easter_monday, ascension, national_day, assumption, all_saints, christmas, st_stephen |
| UR | new_year, epiphany, st_joseph, good_friday, easter_monday, labour_day, ascension, whit_monday, corpus_christi, national_day, assumption, all_saints, immaculate_conception, christmas, st_stephen |
| VD | new_year, berchtold, good_friday, easter_monday, ascension, whit_monday, lundi_jeune, national_day, christmas |
| VS | new_year, st_joseph, ascension, corpus_christi, national_day, assumption, all_saints, immaculate_conception, christmas |
| ZG | new_year, berchtold, good_friday, ascension, corpus_christi, national_day, assumption, all_saints, immaculate_conception, christmas |
| ZH | new_year, good_friday, easter_monday, labour_day, ascension, whit_monday, national_day, christmas, st_stephen |

**Alternatives écartées** : une bibliothèque de jours fériés (`holidays`, `workalendar`) : une dépendance de plus pour une table courte et stable, et leurs listes mêlent souvent jours officiels et usuels ; une saisie entièrement manuelle par la Direction : contraire à D-100 (« Fildeau calcule »).

## R2 — Date de Pâques

**Décision** : algorithme grégorien anonyme (Meeus/Jones/Butcher), en entiers, pour 1583 et après ; testé contre une table de référence 2026–2035 : 5 avril 2026, 28 mars 2027, 16 avril 2028, 1er avril 2029, 21 avril 2030, 13 avril 2031, 28 mars 2032, 17 avril 2033, 9 avril 2034, 25 mars 2035 (connaissance de l'agent, recoupée par le calcul indépendant de `dateutil.easter` quand la bibliothèque est présente dans l'environnement de test, sans en faire une dépendance).

## R3 — Créer une fiche pour chaque compte existant

**Problème** : la migration doit créer une fiche par compte sans rien modifier ni supprimer, mais le contrôle des migrations (`apps/core/migration_safety.py`) refuse tout `RunPython` (il peut tout faire).

**Décision** : une opération de migration déclarative dans core, `CreateRowsForEach(model_name, source, link)` (`apps/core/migration_operations.py`) : elle insère, dans une table créée par la même migration, une ligne par ligne de la table source qui n'en a pas encore, avec les valeurs par défaut du modèle (ORM historique, par lots) ; à rebours, rien (la table disparaît avec le `CreateModel` inversé). Le contrôle l'admet seulement si la table cible est créée dans la même migration ; ailleurs, il la refuse comme une réécriture. La comparaison d'empreintes du déploiement admet déjà une table nouvelle ; les autres tables gardent leurs nombres de lignes.

**Pendant le déploiement** (D-071) : l'ancienne version, qui tourne encore, peut créer un compte sans fiche ; la lecture tolère la fiche manquante (fiche vide) et la première modification la crée. Les nouveaux comptes reçoivent leur fiche par un signal `post_save` de `staff`.

**Alternatives écartées** : un `RunPython` inscrit dans la liste des migrations destructives approuvées (ce n'est pas destructif, et l'approbation est pour JP) ; aucune migration de données et des fiches créées à la volée (la consigne du lot demande la migration ; et une lecture qui écrit n'est pas souhaitable).

## R4 — Le planning connaît les jours fermés sans importer `staff`

**Décision** : un registre dans interventions (`apps/interventions/closures.py`), sur le modèle de `apps.accounts.presence` : `staff` y inscrit sa fonction au démarrage (`StaffConfig.ready()`). Le planning demande `closed_days(premier, dernier)` : les jours fermés (nom du jour férié ou libellé de la fermeture) et si les jours fériés sont connus (canton choisi). Sans lecteur inscrit (tests isolés), aucun jour n'est fermé et les jours fériés sont réputés connus (comportement de 002).

**Effets** : mois (case « Fermé · Ascension », phrase du lecteur d'écran), jour (avis et lignes « Fermé · … » à la place de « Disponible »), semaine (en-tête de colonne), alertes après « Planifier » (`absences.planning_alerts`). « Disponible » exige en plus que les jours fériés soient connus (D-077, D-185).

## R5 — Photo de la fiche

**Décision** : contrôle et réduction des photos d'intervention (`apps.interventions.photos.reduce`, un paramètre de taille ajouté : 512 pixels), un seul décodage à la fois, JPEG sans métadonnées ; fichier sous `staff-photos/<année>/<nom aléatoire>.jpg` (`apps.core.uploads.generated_name`, `save_upload`) ; servi par une vue qui vérifie le droit (bureau ou la personne), `Cache-Control: private`, `X-Content-Type-Options: nosniff`. L'ancien fichier est effacé après la validation de la transaction.

## R6 — Purge de la nuit

**Décision** : `StaffConfig.purge_expired()`, appelée par le crochet générique de `purge_expired` (les applications qui ont une méthode `purge_expired()` dans leur configuration) : mêmes lignes que celles du lot F3 (bons classés sans suite), pour que la fusion des deux lots soit sans conflit. Durée choisie absente : rien n'est effacé. Sinon, sous une transaction : demandes de congé terminées avant la limite, puis absences du planning (fonction de `apps.interventions.absences`, qui garde la règle « jamais effacée » hors conservation), puis droits annuels des années terminées avant la limite, et photos des comptes désactivés ; une entrée de journal avec les nombres.

## R7 — Solde

**Décision** : calcul à la lecture, jamais stocké (`apps/staff/balance.py`) : pour une année, les jours du lundi au vendredi des « Vacances » acceptées dans cette année, moins les jours fériés observés et les fermetures, chacun 1 ou 0,5 selon le moment ; `Decimal` à une décimale. Une seule lecture des demandes, des fermetures et des réglages par page (pas de requête par employé).
