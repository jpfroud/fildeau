# Un chantier accepte les mêmes fichiers que la rubrique « Documents » (R52-1, D-694) : vidéos MP4
# et MOV (50 Mo), tableurs .xlsx et CSV. La colonne du type et ses contraintes s'élargissent : la
# version encore en service pendant la mise en ligne n'écrit que des PDF et des images de 20 Mo au
# plus, que ces contraintes acceptent, comme toutes les lignes déjà enregistrées (D-071). Les deux
# contraintes nouvelles (jamais un plan, tableur au bureau) ne portent que sur les types nouveaux.

from django.db import migrations, models

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CSV = "text/csv"
MP4 = "video/mp4"
MOV = "video/quicktime"


class Migration(migrations.Migration):
    dependencies = [
        ("worksites", "0008_extra_state_words"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="document",
            name="worksites_document_content_type_valid",
        ),
        migrations.RemoveConstraint(
            model_name="document",
            name="worksites_document_size_valid",
        ),
        migrations.AlterField(
            model_name="document",
            name="content_type",
            field=models.CharField(max_length=100, verbose_name="type"),
        ),
        migrations.AddConstraint(
            model_name="document",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    (
                        "content_type__in",
                        [
                            "application/pdf",
                            XLSX,
                            "image/jpeg",
                            "image/png",
                            "image/webp",
                            CSV,
                            MP4,
                            MOV,
                        ],
                    )
                ),
                name="worksites_document_content_type_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="document",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("size__gt", 0),
                    models.Q(
                        models.Q(("content_type", "application/pdf"), ("size__lte", 20971520)),
                        models.Q(("content_type", "image/jpeg"), ("size__lte", 20971520)),
                        models.Q(("content_type", "image/png"), ("size__lte", 20971520)),
                        models.Q(("content_type", "image/webp"), ("size__lte", 20971520)),
                        models.Q(("content_type", MP4), ("size__lte", 52428800)),
                        models.Q(("content_type", MOV), ("size__lte", 52428800)),
                        models.Q(("content_type", XLSX), ("size__lte", 20971520)),
                        models.Q(("content_type", CSV), ("size__lte", 20971520)),
                        _connector="OR",
                    ),
                ),
                name="worksites_document_size_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="document",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("content_type__in", [XLSX, CSV, MP4, MOV]),
                    ("kind", "plan"),
                    _negated=True,
                ),
                name="worksites_document_plan_is_drawn",
            ),
        ),
        migrations.AddConstraint(
            model_name="document",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("content_type__in", [XLSX, CSV]),
                    ("team_visible", True),
                    _negated=True,
                ),
                name="worksites_document_spreadsheet_office_only",
            ),
        ),
    ]
