# Guide de validation : rendez-vous simples (spécification 025)

Sur l'instance locale fictive du kit (jamais le dev partagé), comptes de démonstration du kit.

1. **Noter** : au bureau, semaine du planning, « Nouveau rendez-vous » ; « Séance sécurité »,
   sorte « Séance », mardi de 10:00 à 11:30, un technicien et la Direction. Attendu : la fiche ;
   la semaine montre une barre sur les deux lignes (la Direction a une ligne cette semaine-là
   seulement) ; le mois compte les deux personnes ; le jour liste la séance à 10:00 et « En
   rendez-vous 10:00–11:30 » pour chacune.
2. **Avertir** : le technicien reçoit « Rendez-vous : mardi …, 10:00–11:30 » et voit le titre en
   ouvrant la cloche ; son accueil le montre dans « À venir », puis « Aujourd'hui » le jour même,
   sans « Démarrer ». La Direction le voit dans « Mes rendez-vous » de son accueil.
3. **Disponibilité** : « Envoyer » une urgence ce mardi à 10:30 : le technicien n'est pas proposé
   comme disponible ; sa journée dit « En rendez-vous 10:00–11:30 ».
4. **Offre** : « Offre à rendre – rénovation de l'immeuble Exemple » pour vendredi : ligne dans
   « Échéances chantiers », « Offre » sur la case du mois ; « Rendue » : elle sort ; « Pas encore
   rendue » : elle revient.
5. **Droits** : un autre technicien ouvre l'adresse de la fiche : 403 ; un sous-traitant : 403 ;
   aucun prix, aucune facturation sur aucune page ni notification.
6. **Modifier et retirer** : changer l'heure : « Rendez-vous déplacé » ; deux onglets du bureau :
   le second enregistrement est refusé ; « Retirer le rendez-vous » : il quitte toutes les vues et
   reste au journal.

Essais automatiques (sur le poste, seulement ceux des écrans touchés) :

```bash
pytest -m "not e2e" tests/interventions/test_meetings_*.py tests/notifications tests/worksites
pytest -m e2e tests/e2e/test_meetings.py tests/e2e/test_planning_l4b.py tests/e2e/test_home_phone.py
```
