from django.apps import AppConfig


class StaffConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.staff"
    label = "staff"
    verbose_name = "Employés"

    def ready(self):
        # Le planning (002) lit les jours fermés et protège l'absence d'un congé accepté sans
        # importer cette app (tests/test_boundaries.py) : elle s'y inscrit au démarrage.
        from apps.accounts import open_work, roles
        from apps.core import follow_up, search
        from apps.interventions import absences, closures, extensions, schedules

        from . import (
            getting_started,
            readiness,
            signals,  # noqa: F401  (une fiche pour chaque compte créé)
        )
        from .holidays import closed_days
        from .leave import absence_labels, joined_field, office_leaves, removal_guard
        from .open_work import leaves_after, waiting_leaves
        from .presence import presences
        from .schedules import half_days
        from .search import EmployeeSearch

        closures.register(closed_days)
        absences.register_removal_guard(removal_guard)
        # « Vacances » ou « Congé spécial » dans la liste des absences (E-B1, D-394).
        absences.register_leave_labels(absence_labels)
        # Congés du bureau et de la Direction : leur ligne de la semaine et les alertes d'un
        # rendez-vous (relecture de f4 n° 7).
        extensions.register_office_leaves(office_leaves)
        # Jours de travail des temps partiels (lot F6, D-268) : lus par le planning du jour.
        schedules.register(half_days)
        # État du jour (D-181) : le point vert des employés au tableau de bord (s1-13, lot L8).
        extensions.register_presences(presences)
        # Groupe « Employés » de la recherche globale (lot F8, R6).
        search.register("employes", EmployeeSearch())
        # « À faire pour démarrer » en haut du tableau de bord de la Direction (V16, D-532), et sa
        # suite sous le message d'un réglage enregistré (D-721).
        extensions.register_home_box(getting_started.home_box)
        follow_up.register(getting_started.follow_up)
        # Qui n'a pas activé ses alertes, à la fin de « À faire pour démarrer » (constat P50-2).
        getting_started.register(
            getting_started.Step("alertes", "staff:list", readiness.alerts_step)
        )
        # Demandes en attente d'une personne qui part (lot L6, D-540).
        open_work.register(open_work.LEAVES, waiting_leaves)
        open_work.register(open_work.LEAVES_AFTER, leaves_after)
        # Congés déjà acceptés d'une personne qui intervient maintenant sur le terrain (D-886).
        roles.register_field(joined_field)

    def purge_expired(self) -> str:
        """Conservation (D-075, D-186) : appelée chaque nuit par la commande purge_expired.
        Rend la ligne du compte rendu (vide : rien à dire)."""
        from .purge import purge

        return purge()
