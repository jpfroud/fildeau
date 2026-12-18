"""Planning fictif chargé pour les tests E2E : 8 intervenants de plus, 300 rendez-vous (SC-002),
et les parcours du bon de travail signé (F1, FR-034).

Mesure du mois et du jour en « 4G lente » avec 10 intervenants et 300 interventions dans le
mois (spécification 002). Refusé sur un environnement qui contient des données réelles, comme
``seed_demo``, qu'il suit. Noms, adresse et descriptions inventés. Relancé, il complète le mois
en cours sans rien dupliquer.

Bon de travail signé : cinq phrases types actives et une retirée ; trois interventions du jour
avec un objet, des heures, du matériel, des photos (étiquetées ou non) et un compte rendu,
finies par un passage : signé au doigt, client absent, refus de signer (« À poursuivre »).
Créées une seule fois, par les services du terrain, comme au téléphone.
"""

import io
import json
import math
import uuid
from calendar import monthrange
from datetime import time, timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw

from apps.accounts.models import Role, User
from apps.core.guards import refuse_if_protected
from apps.directory.models import Building, Location, Requester

from ... import fieldwork, photos, phrases, planning, services, visits
from ...appointments import Appointment
from ...models import ContinueReason, Intervention, StockPhrase, VisitOutcome, VisitProof

# Intervenants fictifs : prénoms et noms inventés, sans mot de passe utilisable.
VOLUME_WORKERS = [
    ("volume1.demo", "Alix", "Arve"),
    ("volume2.demo", "Basile", "Bise"),
    ("volume3.demo", "Céleste", "Clos"),
    ("volume4.demo", "Dorian", "Dranse"),
    ("volume5.demo", "Elsa", "Etang"),
    ("volume6.demo", "Félix", "Fontaine"),
    ("volume7.demo", "Gaëlle", "Gour"),
    ("volume8.demo", "Hugo", "Hêtre"),
]
INTERVENTIONS = 300
DESCRIPTION = "Rendez-vous fictif du planning de démonstration."
SLOTS = [
    ("matin", None, None),
    ("apres_midi", None, None),
    ("heure", time(8), time(10)),
    ("journee", None, None),
]

# Bon de travail signé (F1, FR-034) : textes, noms et signature inventés.
PHRASES = (
    "Joint remplacé, plus de fuite.",
    "Essai d'étanchéité concluant.",
    "Siphon démonté et nettoyé.",
    "Pression contrôlée : conforme.",
    "Pièce commandée, retour à prévoir.",
)
RETIRED_PHRASE = "Ancienne formule, retirée des choix."
SIGNED_DESCRIPTION = "Intervention fictive du bon de travail signé."
SIGNED_VISITS = (
    {
        "subject": "Fuite sous l'évier",
        "worker": "volume8.demo",
        "hours": (time(7, 30), time(9, 0)),
        "material": ("2", "pce", "Joint fibre 1/2 pouce"),
        "photos": (("avant.jpg", "#5b6b7a", "avant"), ("apres.jpg", "#3f7d5a", "apres")),
        "report": "Raccord desserré sous l'évier.\nJoint remplacé, plus de fuite.",
        "end": {
            "outcome": VisitOutcome.TERMINEE,
            "proof": VisitProof.SIGNATURE,
            "signer_name": "Camille Exemple",
        },
    },
    {
        "subject": "Radiateur froid au salon",
        "worker": "volume7.demo",
        "hours": (time(9, 30), time(10, 15)),
        "material": ("1", "pce", "Purgeur de radiateur"),
        "photos": (("radiateur.jpg", "#8a5a44", ""),),
        "report": "Radiateur purgé, circuit remis en pression.\nPression contrôlée : conforme.",
        "end": {
            "outcome": VisitOutcome.TERMINEE,
            "proof": VisitProof.ABSENT,
            "remark": "Clé laissée à la conciergerie.",
        },
    },
    {
        "subject": "Vanne d'arrêt grippée",
        "worker": "volume6.demo",
        "hours": (time(10, 30), time(11, 0)),
        "material": ("1", "m", "Tube cuivre 15 mm"),
        "photos": (("vanne.jpg", "#6a5d8c", "pendant"),),
        "report": "Vanne d'arrêt grippée, à remplacer.\nPièce commandée, retour à prévoir.",
        "end": {
            "outcome": VisitOutcome.A_POURSUIVRE,
            "kind": ContinueReason.PIECE_MANQUANTE,
            "reason": "Vanne d'arrêt 1/2 pouce à commander.",
            "proof": VisitProof.REFUS,
            "remark": "Le client signera au prochain passage.",
        },
    },
)


def _photo(name, color) -> photos.ReducedPhoto:
    """Photo inventée : un aplat et un cadre, réduite comme une photo du téléphone."""
    image = Image.new("RGB", (640, 480), color)
    ImageDraw.Draw(image).rectangle((200, 140, 440, 340), outline="white", width=12)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=80)
    return photos.reduce(SimpleUploadedFile(name, buffer.getvalue(), content_type="image/jpeg"))


def _signature() -> str:
    """Traits d'une signature inventée, dans le cadre de 1000 × 400 points (D-192)."""
    wave = [[x, round(200 + 70 * math.sin(x / 45))] for x in range(120, 760, 16)]
    underline = [[x, 330] for x in range(160, 820, 40)]
    return json.dumps([wave, underline])


class Command(BaseCommand):
    help = (
        "Ajoute 8 intervenants fictifs et 300 rendez-vous fictifs dans le mois en cours "
        "(tests E2E du planning). Refusé sur un environnement qui contient des données réelles."
    )

    def handle(self, *args, **options):
        refuse_if_protected("le chargement d'un planning de démonstration (seed_demo_planning)")
        office = User.objects.filter(username="bureau.demo", is_active=True).first()
        if office is None:
            raise CommandError("Lancez d'abord seed_demo : le compte bureau.demo manque.")
        direction = User.objects.filter(username="direction.demo", is_active=True).first()
        if direction is None:
            raise CommandError("Lancez d'abord seed_demo : le compte direction.demo manque.")
        with transaction.atomic():
            workers = [self._worker(*names) for names in VOLUME_WORKERS]
            requester, _ = Requester.objects.get_or_create(
                name="Régie Planning Fictive", kind="regie"
            )
            building, _ = Building.objects.get_or_create(
                street="Rue du Planning Fictif", number="1", postal_code="1000", city="Exempleville"
            )
            location, _ = Location.objects.get_or_create(
                building=building, kind="logement", floor="1", designation="A"
            )
        first = planning.today().replace(day=1)
        days = monthrange(first.year, first.month)[1]
        done = Intervention.objects.filter(
            description=DESCRIPTION,
            appointment_start_date__gte=first,
            appointment_start_date__lte=first + timedelta(days=days - 1),
        ).count()
        for index in range(done, INTERVENTIONS):
            day = first + timedelta(days=index % days)
            slot, start, end = SLOTS[index % len(SLOTS)]
            item = services.create_intervention(
                actor=office, requester=requester, location=location, description=DESCRIPTION
            )
            services.plan_intervention(
                item,
                appointment=Appointment(day, day, slot, start, end),
                workers=[workers[index % len(workers)]],
                version=item.version,
                actor=office,
            )
        self.stdout.write(
            f"Planning fictif prêt : {len(workers)} intervenants fictifs, "
            f"{INTERVENTIONS} rendez-vous en {first:%m.%Y}."
        )
        with transaction.atomic():
            self._phrases(direction)
            self._signed_visits(office, requester, location)
        self.stdout.write(
            f"Bon de travail signé fictif prêt : {len(SIGNED_VISITS)} passages (signé, client "
            f"absent, refus de signer), {len(PHRASES)} phrases types et une retirée."
        )

    @staticmethod
    def _phrases(direction):
        """Phrases types fictives : celles qui manquent seulement, par le service (journal)."""
        existing = set(StockPhrase.objects.values_list("text", flat=True))
        for text in PHRASES:
            if text not in existing:
                phrases.create(text, actor=direction)
        if RETIRED_PHRASE not in existing:
            retired = phrases.create(RETIRED_PHRASE, actor=direction)
            phrases.set_active(retired.pk, False, actor=direction)

    @staticmethod
    def _signed_visits(office, requester, location):
        """Trois interventions finies par un passage, une seule fois. Le jour réel, comme les
        heures saisies au téléphone (jamais un jour à venir, ni avant la demande)."""
        if Intervention.objects.filter(description=SIGNED_DESCRIPTION).exists():
            return
        day = timezone.localdate()
        for scenario in SIGNED_VISITS:
            worker = User.objects.get(username=scenario["worker"])
            item = services.create_intervention(
                actor=office,
                requester=requester,
                location=location,
                description=SIGNED_DESCRIPTION,
                subject=scenario["subject"],
            )
            services.plan_intervention(
                item,
                appointment=Appointment(day, day, "matin", None, None),
                workers=[worker],
                version=item.version,
                actor=office,
            )
            start, end = scenario["hours"]
            fieldwork.record_hours(
                item,
                actor=worker,
                token=uuid.uuid4(),
                day=day,
                workers=[worker],
                start_time=start,
                end_time=end,
            )
            quantity, unit, label = scenario["material"]
            fieldwork.add_material(
                item,
                actor=worker,
                token=uuid.uuid4(),
                quantity=Decimal(quantity),
                unit=unit,
                label=label,
            )
            for name, color, tag in scenario["photos"]:
                fieldwork.add_photos(
                    item, [_photo(name, color)], actor=worker, token=uuid.uuid4(), label=tag
                )
            fieldwork.save_report(
                item,
                actor=worker,
                token=uuid.uuid4(),
                text=scenario["report"],
                base=fieldwork.fingerprint(""),
            )
            ending = dict(scenario["end"])
            if ending["proof"] == VisitProof.SIGNATURE:
                ending["strokes"] = _signature()
            fresh = Intervention.objects.get(pk=item.pk)
            fieldwork.record_visit(
                item,
                lambda: None,
                actor=worker,
                token=uuid.uuid4(),
                shown=visits.build_summary(fresh)[0].fingerprint(),
                **ending,
            )

    @staticmethod
    def _worker(username, first_name, last_name):
        worker, created = User.objects.get_or_create(
            username=username,
            defaults={
                "role": Role.TECHNICIEN,
                "first_name": first_name,
                "last_name": last_name,
                "is_field_worker": True,
            },
        )
        if created:
            worker.set_unusable_password()
            worker.save(update_fields=["password"])
        return worker
