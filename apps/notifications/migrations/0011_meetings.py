# Rendez-vous simples (spécification 025, R7) : trois types de notification de plus,
# « Rendez-vous », « Rendez-vous déplacé » et « Rendez-vous retiré », et la colonne facultative
# ``meeting`` (le rendez-vous, jamais effacé, seulement retiré). Choix et contrainte des types
# élargis dans la même transaction ; la version encore en service pendant la mise en ligne écrit
# ses lignes sans la colonne et affiche une ligne d'un type qu'elle ne connaît pas avec son
# texte, sans lien (lecture tolérante D-270). Numéro : à la suite de 0010_hours_changed (lot L6),
# elle-même après 0009_crew_kinds (spécification 024) : les choix gardent les types des deux, dans
# l'ordre de ``Kind`` (réunion des lots, 22.12.2026). Dépendances : la
# précédente des notifications et la table des rendez-vous ; celles vers les autres apps
# (ajoutées par makemigrations pour les clés du modèle, que cette migration ne touche pas) sont
# retirées, comme dans 0005 à 0008.

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("interventions", "0011_meetings"),
        ("notifications", "0010_hours_changed"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="notification",
            name="notifications_notification_kind_valid",
        ),
        migrations.AddField(
            model_name="notification",
            name="meeting",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="+",
                to="interventions.meeting",
                verbose_name="rendez-vous",
            ),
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
                    ("hours_request", "Demande de correction des heures"),
                    ("hours_answer", "Réponse sur les heures"),
                    ("stock_taken", "Prise au dépôt"),
                    ("stock_low", "Stock à racheter"),
                    ("vehicle_soon", "Échéance proche"),
                    ("vehicle_overdue", "Échéance dépassée"),
                    ("crew_added", "Ajout à une étape"),
                    ("crew_removed", "Retrait d'une étape"),
                    ("crew_moved", "Étape déplacée"),
                    ("site_cancelled", "Chantier annulé"),
                    ("site_restored", "Chantier réactivé"),
                    ("hours_changed", "Heures changées par le bureau"),
                    ("meeting_added", "Rendez-vous"),
                    ("meeting_moved", "Rendez-vous déplacé"),
                    ("meeting_removed", "Rendez-vous retiré"),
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
                            "hours_request",
                            "hours_answer",
                            "stock_taken",
                            "stock_low",
                            "vehicle_soon",
                            "vehicle_overdue",
                            "crew_added",
                            "crew_removed",
                            "crew_moved",
                            "site_cancelled",
                            "site_restored",
                            "hours_changed",
                            "meeting_added",
                            "meeting_moved",
                            "meeting_removed",
                        ],
                    )
                ),
                name="notifications_notification_kind_valid",
            ),
        ),
    ]
