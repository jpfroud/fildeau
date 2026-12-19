# Entretiens périodiques (spécification 014, D-254) : deux types de notification de plus,
# « Entretien à planifier » et « Entretien non créé ». Choix et contrainte des types élargis dans
# la même transaction, aucune colonne : la version encore en service pendant la mise en ligne
# écrit ses lignes comme avant et affiche une ligne d'un type qu'elle ne connaît pas avec son
# texte, sans lien (lecture tolérante D-270). Numéro : le suivant libre de ``main`` au moment de
# la PR (plan de la spécification 014, « Rollout ») : après 0004 des chantiers (lot F5), dont le
# type reste admis.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("notifications", "0004_worksite_late"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="notification",
            name="notifications_notification_kind_valid",
        ),
        migrations.AlterField(
            model_name="notification",
            name="kind",
            field=models.CharField(
                choices=[
                    ("assigned", "Affectation"),
                    ("removed", "Retrait"),
                    ("moved", "Intervention déplacée"),
                    ("cancelled", "Intervention annulée"),
                    ("reopened", "Intervention rouverte"),
                    ("urgent", "Urgence"),
                    ("urgent_offer", "Urgence à prendre"),
                    ("urgent_ack", "Urgence prise en compte"),
                    ("urgent_taken", "Urgence prise"),
                    ("urgent_declined", "Urgence refusée"),
                    ("urgent_unanswered", "Urgence sans réponse"),
                    ("leave_request", "Demande de congé"),
                    ("leave_cancelled", "Congé annulé"),
                    ("leave_decision", "Congé"),
                    ("chat_message", "Nouveau message"),
                    ("chat_added", "Ajout à un groupe"),
                    ("order_received", "Bon reçu"),
                    ("worksite_late", "Chantier en retard"),
                    ("maintenance_due", "Entretien à planifier"),
                    ("maintenance_failed", "Entretien non créé"),
                ],
                max_length=24,
                verbose_name="type",
            ),
        ),
        migrations.AddConstraint(
            model_name="notification",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    (
                        "kind__in",
                        [
                            "assigned",
                            "removed",
                            "moved",
                            "cancelled",
                            "reopened",
                            "urgent",
                            "urgent_offer",
                            "urgent_ack",
                            "urgent_taken",
                            "urgent_declined",
                            "urgent_unanswered",
                            "leave_request",
                            "leave_cancelled",
                            "leave_decision",
                            "chat_message",
                            "chat_added",
                            "order_received",
                            "worksite_late",
                            "maintenance_due",
                            "maintenance_failed",
                        ],
                    )
                ),
                name="notifications_notification_kind_valid",
            ),
        ),
    ]
