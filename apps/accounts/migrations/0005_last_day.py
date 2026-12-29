"""Dernier jour d'un employé dans l'entreprise (D-868), jamais pour un sous-traitant.

Migration d'ajout, compatible avec la version en service (D-071) : la colonne est facultative et la
version d'avant, qui ne la connaît pas, la laisse vide.
"""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0004_password_limits"),
        ("auth", "0012_alter_user_first_name_max_length"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="last_day",
            field=models.DateField(
                blank=True,
                help_text="Dernier jour d'accès, inclus (jour de Genève).",
                null=True,
                verbose_name="dernier jour dans l'entreprise",
            ),
        ),
        migrations.AddConstraint(
            model_name="user",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("last_day__isnull", True),
                    models.Q(("role", "sous_traitant"), _negated=True),
                    _connector="OR",
                ),
                name="accounts_user_last_day_staff",
            ),
        ),
    ]
