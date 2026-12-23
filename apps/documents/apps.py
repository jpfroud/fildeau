from django.apps import AppConfig


class DocumentsConfig(AppConfig):
    """Rubrique « Documents » (lot F8, spec 016) : au-dessus des interventions et des
    chantiers ; aucune autre app ne l'importe (tests/test_boundaries.py). Elle montre ce
    qu'elle fournit par les registres des apps du dessous (recherche, fiches, tableau de bord)."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.documents"
    verbose_name = "Documents"

    def ready(self):
        from apps.core import search
        from apps.directory import history
        from apps.interventions import extensions, library
        from apps.worksites import boxes as worksite_boxes

        from . import boxes
        from .search import DocumentSearch

        # Groupe « Documents » de la recherche globale (R6, D-283).
        search.register("documents", DocumentSearch())
        # Bloc « Documents » des fiches d'un immeuble et d'un lieu (FR-005).
        history.register(boxes.place_documents)
        # Documents rangés sur la fiche d'une intervention, au bureau et au téléphone (R4).
        extensions.register_file_tiles(boxes.intervention_tiles)
        # Documents de l'immeuble parmi les plans et documents d'un chantier (D-289, R52-4), et
        # « Ajouter à l'immeuble » dessous, au bureau.
        worksite_boxes.register_papers(boxes.building_papers)
        worksite_boxes.register(boxes.building_add)
        # Tuile et bloc « Documents récents » du tableau de bord (s1-13, D-282).
        library.register(boxes.LIBRARY)
