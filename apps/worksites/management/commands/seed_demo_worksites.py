"""Chantiers fictifs pour le poste local et la recette visuelle (lot F5, T040 ; research.md R9).

Six chantiers inventés, par les services du bureau et du terrain, comme à l'écran : un en
préparation, trois en cours (dont un avec une étape en retard), un terminé, à facturer, et un
facturé. Étapes datées autour d'aujourd'hui (jours de semaine), équipes prises dans les comptes
de ``seed_demo``, photos et plans dessinés ici (dégradés), devis et montants inventés.
Suivi financier (lot F7, T029) : travaux supplémentaires dans les trois états, dont un noté
après la facture, deux acomptes, un budget d'heures et le coût horaire moyen (réglé par
``direction.demo``) ; ajoutés aussi aux chantiers chargés avant ce lot.
Refusé sur un environnement qui contient des données réelles, comme ``seed_demo``, qu'il suit.
Relancé, il ne duplique rien.
"""

import io
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw

from apps.accounts.models import User
from apps.core.guards import refuse_if_protected
from apps.directory.models import Building, Requester

from ... import extras, files, finance, services
from ...models import ExtraWorkState, Worksite

CITY = ("1000", "Exempleville")
OBSERVATION = "Vanne d'arrêt à remplacer au 2e étage (observation fictive)."
RATE = Decimal("68.00")


@dataclass(frozen=True)
class DemoStep:
    label: str
    start: int  # jours de semaine depuis aujourd'hui (négatif : passé)
    end: int
    done: bool = False
    photos: int = 0


@dataclass(frozen=True)
class DemoExtra:
    text: str
    state: str = ExtraWorkState.TO_CLASSIFY
    step: int | None = None  # rang de l'étape (1 : la première) ; aucune étape sinon
    author: str = "technicien.demo"
    photo: bool = False
    after_invoice: bool = False  # noté une fois la référence de facture saisie


@dataclass(frozen=True)
class DemoDeposit:
    amount: str
    reference: str
    day: int  # jours de semaine depuis aujourd'hui (négatif : passé)


@dataclass(frozen=True)
class DemoSite:
    name: str
    client: str
    kind: str
    street: str
    number: str
    quote: str
    amount: str
    colors: tuple[str, str]
    team: tuple[str, ...]
    steps: tuple[DemoStep, ...] = field(default_factory=tuple)
    invoice: str = ""
    hours_budget: int | None = None
    extras: tuple[DemoExtra, ...] = ()
    deposit: DemoDeposit | None = None


SITES = (
    DemoSite(
        "Villa des Tilleuls",
        "Famille Exemple",
        "particulier",
        "Chemin des Démos",
        "12",
        "DEV-DEMO-101",
        "38400.00",
        ("#6b8f71", "#22302a"),
        ("technicien.demo", "technicien2.demo"),
        (
            DemoStep("Dépose des anciens appareils", -8, -6, done=True, photos=2),
            DemoStep("Colonnes et attentes", -1, 2, photos=1),
            DemoStep("Pose des appareils et finitions", 5, 7),
        ),
        hours_budget=120,
        extras=(
            DemoExtra(
                "Vanne d'arrêt grippée remplacée dans la cave (travail fictif).",
                ExtraWorkState.BILLABLE,
                step=1,
                photo=True,
            ),
            DemoExtra(
                "Raccord de la machine à laver resserré, sans frais (travail fictif).",
                ExtraWorkState.NOT_BILLABLE,
                step=2,
            ),
            DemoExtra(
                "Siphon de la cuisine changé à la demande du client (travail fictif).", step=2
            ),
        ),
        deposit=DemoDeposit("10000.00", "AC-DEMO-1", -7),
    ),
    DemoSite(
        "Immeuble Les Glycines",
        "Régie Démo SA",
        "regie",
        "Rue de l'Exemple",
        "4",
        "DEV-DEMO-102",
        "126900.00",
        ("#8a7a5c", "#2b261d"),
        ("technicien2.demo",),
        (
            DemoStep("Démontage des colonnes", -10, -7, done=True, photos=1),
            DemoStep("Raccordements des étages", -5, -2, photos=1),
            DemoStep("Mise en service", 3, 4),
        ),
    ),
    DemoSite(
        # Un nom long, comme il en existe : un écran trop étroit se voit dès la démonstration.
        "Résidence du Préau – rénovation des salles de bains, des cuisines et des colonnes d'eau",
        "Gérance Fictive Sàrl",
        "regie",
        "Avenue Fictive",
        "21",
        "DEV-DEMO-103",
        "64250.00",
        ("#5f7c8c", "#1f2a30"),
        ("technicien.demo",),
        (
            DemoStep("Chaufferie : dépose", -12, -11, done=True),
            DemoStep("Chaufferie : nouvelle chaudière", -9, -6, done=True, photos=1),
            DemoStep("Distribution des étages", 0, 4),
            DemoStep("Réglages et essais", 6, 6),
        ),
    ),
    DemoSite(
        "Maison du Verger",
        "Famille Démo",
        "particulier",
        "Sentier des Exemples",
        "3",
        "DEV-DEMO-104",
        "12800.00",
        ("#9a8f6a", "#2e2b20"),
        ("technicien2.demo",),
        (
            DemoStep("Salle de bains : dépose", 10, 11),
            DemoStep("Salle de bains : pose", 12, 15),
        ),
    ),
    DemoSite(
        "Chalet des Essences",
        "Famille Fictive",
        "particulier",
        "Route du Modèle",
        "8",
        "DEV-DEMO-105",
        "21500.00",
        ("#7d6b8a", "#272030"),
        ("technicien.demo",),
        (
            DemoStep("Chauffe-eau : dépose", -15, -15, done=True),
            DemoStep("Chauffe-eau : pose et essais", -14, -13, done=True, photos=1),
        ),
        extras=(
            DemoExtra(
                "Groupe de sécurité du chauffe-eau ajouté (travail fictif).",
                ExtraWorkState.BILLABLE,
                step=2,
            ),
        ),
        deposit=DemoDeposit("8000.00", "AC-DEMO-2", -16),
    ),
    DemoSite(
        "Appartement des Cèdres",
        "Régie Démo SA",
        "regie",
        "Place des Exemples",
        "6",
        "DEV-DEMO-106",
        "9600.00",
        ("#8c6b5f", "#2e211d"),
        ("technicien2.demo",),
        (
            DemoStep("Cuisine : dépose", -20, -20, done=True),
            DemoStep("Cuisine : raccordements et essais", -19, -18, done=True, photos=1),
        ),
        invoice="FA-DEMO-106",
        extras=(
            DemoExtra(
                "Robinet du lave-mains remplacé après la facture (travail fictif).",
                step=2,
                author="technicien2.demo",
                after_invoice=True,
            ),
        ),
    ),
)


def workday(today: date, offset: int) -> date:
    """Le ``offset``-ième jour de semaine après (ou avant) aujourd'hui ; 0 : aujourd'hui ou le
    jour de semaine suivant."""
    day = today
    while day.weekday() >= 5:
        day += timedelta(days=1)
    step = 1 if offset >= 0 else -1
    for _ in range(abs(offset)):
        day += timedelta(days=step)
        while day.weekday() >= 5:
            day += timedelta(days=step)
    return day


def picture(name: str, colors: tuple[str, str], shade: int) -> SimpleUploadedFile:
    """Illustration inventée : un dégradé vertical et la silhouette d'une maison."""
    top, bottom = (Image.new("RGB", (1, 1), color).getpixel((0, 0)) for color in colors)
    image = Image.new("RGB", (800, 600))
    draw = ImageDraw.Draw(image)
    for y in range(600):
        mix = y / 599
        draw.line(
            [(0, y), (800, y)],
            fill=tuple(round(a + (b - a) * mix) + shade for a, b in zip(top, bottom, strict=True)),
        )
    draw.polygon([(250, 300), (400, 170), (550, 300)], outline="#f2efe8", width=10)
    draw.rectangle((280, 300, 520, 470), outline="#f2efe8", width=10)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=82)
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/jpeg")


def plan(name: str) -> SimpleUploadedFile:
    """Plan inventé : quelques traits, en PDF d'une page."""
    image = Image.new("RGB", (842, 595), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((60, 60, 782, 535), outline="black", width=4)
    for x in (300, 520):
        draw.line([(x, 60), (x, 535)], fill="black", width=3)
    draw.line([(60, 300), (782, 300)], fill="black", width=3)
    buffer = io.BytesIO()
    image.save(buffer, format="PDF")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="application/pdf")


class Command(BaseCommand):
    help = (
        "Six chantiers fictifs (en préparation, en cours, en retard, terminé à facturer, "
        "facturé), avec étapes, photos et plans dessinés, travaux supplémentaires, acomptes, "
        "budget d'heures et coût horaire. Refusé sur un environnement qui contient des données "
        "réelles."
    )

    def handle(self, *args, **options):
        refuse_if_protected("le chargement de chantiers de démonstration (seed_demo_worksites)")
        people = {
            user.username: user
            for user in User.objects.filter(
                username__in=("bureau.demo", "technicien.demo", "technicien2.demo"),
                is_active=True,
            )
        }
        office = people.get("bureau.demo")
        if office is None:
            raise CommandError("Lancez d'abord seed_demo : le compte bureau.demo manque.")
        today = timezone.localdate()
        made = []
        for demo in SITES:
            site = Worksite.objects.filter(quote_reference=demo.quote).first()
            with transaction.atomic():
                if site is None:
                    site = self._site(demo, people, office, today)
                    made.append(site.number)
                self._finance(site, demo, people, office, today)
        direction = User.objects.filter(username="direction.demo", is_active=True).first()
        if direction is not None and finance.current_rate() is None:
            finance.set_rate(RATE, actor=direction)
        self.stdout.write(
            "Chantiers fictifs prêts : " + (", ".join(made) if made else "déjà chargés")
        )

    def _site(self, demo: DemoSite, people, office, today: date) -> Worksite:
        team = [people[name] for name in demo.team if name in people]
        requester, _ = Requester.objects.get_or_create(name=demo.client, kind=demo.kind)
        building, _ = Building.objects.get_or_create(
            street=demo.street, number=demo.number, postal_code=CITY[0], city=CITY[1]
        )
        site = services.create_worksite(
            actor=office,
            name=demo.name,
            requester=requester,
            building=building,
            team=team,
            quote_reference=demo.quote,
            quote_amount=Decimal(demo.amount),
        )
        cover = None
        for rank, item in enumerate(demo.steps, start=1):
            step = services.add_step(
                site,
                actor=office,
                label=item.label,
                start_date=workday(today, item.start),
                end_date=workday(today, item.end),
                team=team,
            )
            worker = team[0] if team else office
            for shot in range(item.photos):
                image = picture(f"etape-{rank}-{shot + 1}.jpg", demo.colors, 12 * shot)
                [photo] = files.add_photos(site, files.reduce_all([image]), actor=worker, step=step)
                cover = cover or photo
            if rank == 2 and item.photos and not item.done:
                files.add_observation(
                    site,
                    actor=worker,
                    text=OBSERVATION,
                    step=step,
                    reduced=files.reduce_all([picture("observation.jpg", demo.colors, 24)]),
                )
            if item.done:
                services.finish_step(step, actor=worker, without_photo=not item.photos)
        if cover is None:
            [cover] = files.add_photos(
                site,
                files.reduce_all([picture("chantier.jpg", demo.colors, 0)]),
                actor=office,
            )
        services.set_cover(site, cover, actor=office)
        files.add_document(
            site,
            plan("plan-des-etages.pdf"),
            actor=office,
            kind="plan",
            label="Plan des étages",
            has_prices=False,
            team_visible=True,
        )
        files.add_document(
            site,
            plan("devis-signe.pdf"),
            actor=office,
            kind="document",
            label="Devis signé",
            has_prices=True,
            team_visible=False,
        )
        return site

    def _finance(self, site: Worksite, demo: DemoSite, people, office, today: date) -> None:
        """Suivi financier du lot F7, une seule fois par chantier, aussi sur un chantier chargé
        avant ce lot : travaux supplémentaires, acompte, budget d'heures, puis la facture et le
        travail noté après elle."""
        if not (demo.extras or demo.deposit or demo.hours_budget or demo.invoice):
            return
        if site.extra_works.exists() or site.deposits.exists() or site.is_invoiced:
            return
        steps = list(site.steps.filter(removed_at=None))
        for rank, extra in enumerate(demo.extras, start=1):
            if not extra.after_invoice:
                self._extra(site, extra, steps, people, office, demo.colors, rank)
        if demo.deposit:
            finance.add_deposit(
                site,
                actor=office,
                amount=Decimal(demo.deposit.amount),
                day=workday(today, demo.deposit.day),
                reference=demo.deposit.reference,
            )
        if demo.hours_budget and site.hours_budget is None:
            services.update_worksite(site, actor=office, hours_budget=demo.hours_budget)
        if demo.invoice:
            services.set_invoice(site, demo.invoice, actor=office, today=today)
        for rank, extra in enumerate(demo.extras, start=1):
            if extra.after_invoice:
                self._extra(site, extra, steps, people, office, demo.colors, rank)

    def _extra(self, site, extra: DemoExtra, steps, people, office, colors, rank: int) -> None:
        author = people.get(extra.author, office)
        step = steps[extra.step - 1] if extra.step and extra.step <= len(steps) else None
        reduced = (
            files.reduce_all([picture(f"travail-{rank}.jpg", colors, 36)]) if extra.photo else ()
        )
        work = extras.add(site, actor=author, text=extra.text, step=step, reduced=reduced)
        if extra.state != ExtraWorkState.TO_CLASSIFY:
            extras.classify(work, extra.state, actor=office)
