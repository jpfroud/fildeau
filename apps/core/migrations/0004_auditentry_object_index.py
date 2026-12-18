# T1 (D-155) : journal d'un objet lu par un index. Création d'index seulement : rien n'est
# effacé, la version encore en service n'en dépend pas (D-071). La table est petite : le verrou
# de la création ne dure que quelques millisecondes.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0003_working_hours"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="auditentry",
            index=models.Index(
                fields=["object_type", "object_id", "at"], name="core_audit_object_idx"
            ),
        ),
    ]
