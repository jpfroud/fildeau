# Dépôt (spécification 017, D-293) : deux types de notification de plus, « Prise au dépôt » et
# « Stock à racheter », la colonne facultative ``stock_article`` (l'article d'une alerte, vidée
# si l'article disparaissait) et l'index unique partiel des prises (une ligne non lue par
# personne). Choix et contrainte des types élargis dans la même transaction ; la version encore
# en service pendant la mise en ligne écrit ses lignes sans la colonne et affiche une ligne d'un
# type qu'elle ne connaît pas avec son texte, sans lien (lecture tolérante D-270). Numéro : le
# dernier arrivé renumérote ; régénérée par makemigrations après 0006_hours_kinds du lot F6,
# fusionné avant (PR 53) : ses types restent admis. Dépendances : la précédente des
# notifications et la table des articles ; celles vers les autres apps (ajoutées par
# makemigrations pour les clés du modèle, que cette migration ne touche pas) sont retirées,
# comme dans 0005 et 0006.

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("notifications", "0006_hours_kinds"),
        ("stock", "0001_initial"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="notification",
            name="notifications_notification_kind_valid",
        ),
        migrations.AddField(
            model_name="notification",
            name="stock_article",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to="stock.article",
                verbose_name="article du dépôt",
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
                        ],
                    )
                ),
                name="notifications_notification_kind_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="notification",
            constraint=models.UniqueConstraint(
                condition=models.Q(("kind", "stock_taken"), ("read_at__isnull", True)),
                fields=("recipient",),
                name="notifications_stock_one_unread",
            ),
        ),
    ]
