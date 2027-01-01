from django.apps import AppConfig


class InterventionsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.interventions"
    label = "interventions"
    verbose_name = "Interventions"

    def ready(self):
        # Le répertoire affiche l'historique des demandes sans dépendre de cette app. L'état du
        # jour de la page « Employés » est calculé par l'app des employés (lot F4, revue R1).
        from apps.accounts import open_work
        from apps.core import search
        from apps.directory import history

        from .history import new_link, person_history, place_history, requester_history
        from .open_work import assigned, meetings
        from .search import InterventionSearch

        # Après les entretiens, les documents et les chantiers (A-G3) : jusqu'à vingt cartes.
        history.register(place_history, last=True)
        # Ses interventions sur la fiche d'un demandeur (lot L5, D-490).
        history.register_requester(requester_history)
        # Et sur celle d'une personne : le contact, ou qui habite le logement (R09-6).
        history.register_person(person_history)
        # « Nouvelle intervention » préremplie depuis une fiche du répertoire (C-G7, D-597).
        history.register_new_link(new_link)
        # Ce qui est encore au nom d'une personne qui part (lot L6, D-540).
        open_work.register(open_work.INTERVENTIONS, assigned)
        open_work.register(open_work.MEETINGS, meetings)  # recette R48-3
        # Groupe « Interventions » de la recherche globale (lot F8, R6).
        search.register("interventions", InterventionSearch())

    def purge_expired(self) -> str:
        """Crochet de la purge de nuit : jetons d'envoi de plus de 90 jours (D-908)."""
        from apps.core.submissions import forget_old

        from .models import FieldSubmission

        count = forget_old(FieldSubmission)
        return f"Jetons d'envoi du terrain anciens effacés : {count}." if count else ""
