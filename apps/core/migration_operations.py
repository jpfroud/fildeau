"""Opération de migration propre au projet (lot F4, spec 010, research.md R3).

``CreateRowsForEach`` remplit une table neuve d'une ligne par ligne d'une table existante :
une fiche d'employé par compte, par exemple. C'est la seule écriture de données qu'admet le
contrôle des migrations (``migration_safety``), et seulement dans une table créée par la même
migration : elle lit la table source sans la modifier et n'écrit que dans la nouvelle table, ce
que l'ancienne version, encore en service pendant le déploiement, ignore (D-071, ADR-0004).
"""

from django.db.migrations.operations.base import Operation

# Lignes écrites par requête : une base de plusieurs milliers de comptes reste rapide.
BATCH = 500


class CreateRowsForEach(Operation):
    """Une ligne de ``model_name`` (valeurs par défaut du modèle) pour chaque ligne de
    ``source`` (« app.Modèle ») qui n'en a pas encore ; ``link`` est le champ de
    ``model_name`` qui désigne la ligne source. À rebours, rien : la table disparaît avec le
    ``CreateModel`` inversé de la même migration."""

    reversible = True
    reduces_to_sql = False

    def __init__(self, model_name: str, source: str, link: str):
        self.model_name = model_name
        self.source = source
        self.link = link

    @property
    def model_name_lower(self) -> str:
        return self.model_name.lower()

    def deconstruct(self):
        return (
            self.__class__.__qualname__,
            [],
            {"model_name": self.model_name, "source": self.source, "link": self.link},
        )

    def state_forwards(self, app_label, state):
        """Aucun changement de schéma."""

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        alias = schema_editor.connection.alias
        model = to_state.apps.get_model(app_label, self.model_name)
        if not self.allow_migrate_model(alias, model):
            return
        source = to_state.apps.get_model(self.source)
        column = model._meta.get_field(self.link).attname
        done = model._default_manager.using(alias).values_list(column, flat=True)
        missing = (
            source._default_manager.using(alias)
            .exclude(pk__in=done)
            .order_by("pk")
            .values_list("pk", flat=True)
        )
        rows = []
        for pk in missing.iterator(chunk_size=BATCH):
            rows.append(model(**{column: pk}))
            if len(rows) == BATCH:
                model._default_manager.using(alias).bulk_create(rows)
                rows = []
        if rows:
            model._default_manager.using(alias).bulk_create(rows)

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        """Rien : les lignes partent avec la table."""

    def describe(self):
        return f"Crée une ligne de {self.model_name} pour chaque ligne de {self.source}"

    @property
    def migration_name_fragment(self):
        return f"rows_{self.model_name_lower}"
