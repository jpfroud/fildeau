# Contrat des écrans : moment des étapes et messages d'équipe

Aucune adresse (route) nouvelle. Pages et fragments touchés, avec ce qu'ils doivent montrer ; droits inchangés (politiques existantes), essais négatifs ajoutés. Toutes les pages : téléphone, tablette et bureau (320, 390, 820, 1180, 1280, 1440 px), aide et erreurs sous les champs, aucun script en ligne, mise en page sans réglage au pixel, classes nouvelles `stp-`.

## Formulaires (Direction et Bureau seulement ; 403 au technicien et au sous-traitant, rien ne change)

| Écran | Champs ajoutés | Règles |
|---|---|---|
| Ajouter une étape, modifier une étape (fiche du chantier) | « Moment » : boutons radio « Matin », « Après-midi », « Toute la journée » (coché par défaut), « Heures précises » ; « Heure de début », « Heure de fin » | aide sous « Moment » : « Il vaut pour chaque jour de l'étape. » ; aide sous les heures : « Seulement avec « Heures précises ». » ; étape commencée (début ≤ aujourd'hui) : aide « Ce changement vaut aussi pour les jours déjà passés. Pour ne changer que la suite, terminez l'étape hier, puis ajoutez la suite avec le nouveau moment. » ; erreurs de `slot_errors` sous le champ concerné, saisie gardée |
| « Nouveau chantier », étapes proposées (lot L5) | par ligne : « Moment » (liste déroulante, « Toute la journée » par défaut), « Heure de début », « Heure de fin » montrées seulement avec « Heures précises » ou une erreur, comme dans le formulaire d'une étape (revue GStack, passe 3) | mêmes règles et erreurs, sous le champ de la ligne ; une ligne refusée et rien n'est créé (règle de L5) ; un envoi sans ces champs (page ouverte avant la mise en ligne) crée des étapes « Toute la journée » |

Aide sous « Libellé » du formulaire d'étape, et une seule fois dans l'aide de « Étapes » pour les lignes proposées de « Nouveau chantier » (sous chaque ligne, elle serait répétée jusqu'à dix fois) : « L'équipe lit le nom de l'étape, aussi dans ses messages : n'y mettez ni nom de personne ni adresse. » (revue GStack, passe 3). Le libellé est repris tel quel dans la cloche, jamais dans la notification de l'appareil (SC-005, TM-104).

## Pages qui montrent le moment

| Page | Ce qui change | « Toute la journée » |
|---|---|---|
| Fiche du chantier, frise des étapes (tous ceux qui voient la fiche) | « Du 14.12.2026 au 18.12.2026 · Matin » (dates de D-393), « · 10:00–15:30 », le moment d'un seul bloc (jamais coupé au téléphone) | rien de plus qu'aujourd'hui |
| Historique de la fiche (bureau) | « Moment de l'étape « Gros œuvre » modifié : toute la journée → le matin » | — |
| Planning de la semaine (bureau) | étape partielle : une barre par jour occupé, sur la ou les moitiés couvertes, le moment en tête de son libellé : des heures précises toujours écrites, avant le nom du chantier, qui seul se coupe par des points de suspension (une barre plus étroite que les heures elles-mêmes les finit par « … », D-530) ; « Matin » ou « Après-midi » dit par la place d'une demi-barre côte à côte (tablette, ordinateur), comme pour un rendez-vous, écrit au téléphone et lu par les lecteurs d'écran (revue GStack, passe 3), son jour écrit au téléphone et lu par les lecteurs d'écran, texte entier avec le jour dans l'infobulle | barre continue comme aujourd'hui |
| Planning du jour (bureau) | ligne « Sur chantier le matin : Chantier … – Étape » ou « Sur chantier 10:00–15:30 : … », rangée avec les dépannages dans l'ordre de la journée ; « Disponible … » avec les plages qui restent | « Sur chantier : … », jamais « Disponible », comme aujourd'hui |
| Planning du mois (bureau) | détail du jour : « sur chantier : Noé Rivière (matin) » | comme aujourd'hui |
| Accueil et planning du technicien | carte d'étape avec « Matin » ou « 10:00–15:30 », dans l'ordre de la journée avec les dépannages | carte en tête, comme aujourd'hui |
| Accueil du sous-traitant | idem, ses étapes seulement | comme aujourd'hui |
| « Planifier » un dépannage (bureau) | avertissement de D-275 seulement les jours où le moment de l'étape chevauche le rendez-vous ; il dit le moment : « … (étape « Gros œuvre », le matin) le mardi 15.12.2026. » | comme aujourd'hui |

Pages du terrain : aucun prix, aucune facturation, aucun nom de régie (essais existants étendus à une étape partielle).

## Liste des notifications et cloche

- Sortes nouvelles : dans la cloche, le nom du chantier en titre et sa rue, tels que la personne les connaissait à l'envoi (D-625, qui y remplace D-495) ; vers l'appareil, la sorte et le numéro seulement (D-095).
- Lien : la fiche du chantier si la personne la voit encore ; sinon la page de l'alerte, qui garde ce titre et cette rue.
- Textes : voir [crew-notify.md](crew-notify.md).
