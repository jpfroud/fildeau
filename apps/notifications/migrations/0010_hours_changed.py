# Heures changées par le bureau (lot L6, spécification 015, D-543, FR-041) : un type de notification
# de plus, « Heures changées par le bureau », et la colonne facultative ``hours_day`` (le jour dont
# « Mes heures » ouvre la semaine). Choix et contrainte des types élargis dans la même transaction ;
# la version encore en service pendant la mise en ligne écrit ses lignes sans la colonne et affiche
# une ligne d'un type qu'elle ne connaît pas avec son texte, sans lien (lecture tolérante D-270).
#
# Numéro 0010 : elle suit 0009_crew_kinds (spécification 024) et reprend ses cinq types, avant
# hours_changed comme dans ``Kind`` : sans eux, cette contrainte refuserait les notifications des
# équipes. ``makemigrations --check`` le dit si un type manque ou si l'ordre diffère.
#
# Dépendance : la précédente des notifications seulement ; celles vers les autres apps (ajoutées par
# makemigrations pour les clés du modèle, que cette migration ne touche pas) sont retirées, comme
# dans 0005 à 0008.

from django.db import migrations, models

KINDS = [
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
]


class Migration(migrations.Migration):
    dependencies = [
        ("notifications", "0009_crew_kinds"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="notification",
            name="notifications_notification_kind_valid",
        ),
        migrations.AddField(
            model_name="notification",
            name="hours_day",
            field=models.DateField(blank=True, null=True, verbose_name="jour des heures"),
        ),
        migrations.AlterField(
            model_name="notification",
            name="kind",
            field=models.CharField(choices=KINDS, max_length=24, verbose_name="type"),
        ),
        migrations.AddConstraint(
            model_name="notification",
            constraint=models.CheckConstraint(
                condition=models.Q(("kind__in", [value for value, _label in KINDS])),
                name="notifications_notification_kind_valid",
            ),
        ),
    ]
