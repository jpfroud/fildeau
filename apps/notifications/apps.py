from django.apps import AppConfig


class NotificationsConfig(AppConfig):
    """Cloche, notifications des appareils et urgences (spec 004) : dernière couche.

    Les apps du dessous ignorent celle-ci : elle s'inscrit au démarrage dans leurs registres
    (planning, états et encadrés des urgences, congés ; D-214 ; groupes de discussion, D-231 ;
    bons reçus, D-239 ; entretiens périodiques, D-254 ; heures, lot F6 ; dépôt, D-293), comme
    ``staff`` pour les absences.
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.notifications"
    verbose_name = "Notifications"

    def ready(self):
        from apps.accounts import devices, roles
        from apps.intake import notify as received
        from apps.interventions import absences, extensions
        from apps.staff import notify

        from . import (  # noqa: F401
            boxes,
            chat,
            crews,
            hours,
            intake,
            leave,
            maintenance,
            meetings,
            planning,
            services,
            signals,
            stock,
            urgent,
            worksites,
        )

        # Téléphone perdu (lot L6, D-541) : un compte dont on ferme les sessions perd ses appareils.
        devices.register(services.forget_devices)
        devices.register_reader(services.with_devices)
        # Compte qui quitte le Bureau ou la Direction (D-549) : les lignes réservées à son rôle.
        roles.register(services.forget_reserved)
        extensions.register_planning_listener(planning.on_planning_changed)
        # Rendez-vous simples (spécification 025, R7) : ajoutée, déplacé ou retiré.
        extensions.register_meeting_listener(meetings.on_meeting_changed)
        extensions.register_urgent_states(urgent.states)
        extensions.register_field_listener(urgent.on_field_work)
        extensions.register_detail_box(boxes.detail_boxes)
        extensions.register_home_box(boxes.reminder_boxes)
        notify.register(leave.on_leave_event)
        # Absence notée ou retirée au planning (constat R28-11, D-642) : la personne est prévenue.
        absences.register_absence_listener(leave.on_absence_event)
        # Groupes de discussion (spec 012) : messages, ajouts et lectures.
        chat.register()
        # Bons reçus (spec 009, D-239) : le bureau est prévenu de chaque réception.
        received.register(intake.on_orders_received)
        # Entretiens périodiques (spec 014, D-254) : une notification par passage et par type.
        maintenance.register()
        # Heures (lot F6, research.md R8 ; lot L6, D-543) : demandes de correction, réponses et
        # heures changées par le bureau.
        hours.register()
        # Dépôt (spec 017, D-293) : prises regroupées et articles à racheter, pour la Direction.
        stock.register()
        # Équipes des étapes de chantier (spec 024, D-499) : un message par personne et par
        # enregistrement.
        crews.register()
        # Fin annoncée par un sous-traitant après la fin prévue (V7, D-534) : la Direction.
        worksites.register()

    def purge_expired(self) -> str:
        """Crochet de la purge de nuit (D-177) : notifications de plus de 90 jours (FR-008) et
        appareils des comptes désactivés (FR-007)."""
        from . import services

        return services.purge()
