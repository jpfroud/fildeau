"""Disponibilité honnête d'un intervenant pour un jour (US4, FR-017 à FR-020, D-077).

Fonctions pures, en minutes depuis minuit, sans base de données. « Disponible » n'apparaît que
si les horaires de ce jour sont saisis, que la Direction a confirmé que les absences sont tenues
dans Fildeau et que l'intervenant n'a ce jour-là aucune intervention sans heure précise :
jamais par simple absence de rendez-vous (consigne de JP). Étapes, dans l'ordre :

1. lignes d'absence (moment, motif), puis « Sur chantier » (lot F5 : une étape de son équipe
   occupe ce jour, D-271) et d'intervention (horaire, numéro), dans l'ordre de la journée
   (spec 024) ; un intervenant désactivé ou qui n'intervient plus sur le terrain s'arrête là
   (R2) ; sur chantier toute la journée, il n'est jamais « Disponible » ce jour-là (FR-021) ;
   une étape du matin, de l'après-midi ou à heures précises ne retire que sa fenêtre (étape 5) ;
2. jour férié observé ou fermeture de l'entreprise (lot F4, ``closures``) : « Fermé · nom »
   s'il n'a aucune ligne (une urgence ce jour-là reste montrée), jamais « Disponible » ;
   horaires non saisis : « Disponibilité inconnue » s'il n'a aucune ligne (N-G2) ;
3. jour fermé : « Hors horaires » s'il n'a aucune ligne ; l'entreprise travaille mais pas lui
   (lot F6, jours de travail des temps partiels, D-268) : « Ne travaille pas » s'il n'a aucune
   ligne ; ``hours`` ne garde que les plages de ses demi-journées travaillées
   (``DayHours.limited``) ;
4. absences non confirmées, jours fériés pas encore connus (canton non choisi, lot F4), ou
   intervention sans heure précise : « Disponibilité inconnue » s'il n'a aucune ligne (N-G2 :
   la journée ne peut pas être calculée ; « Rien de planifié » faisait croire à une journée libre) ;
Un rendez-vous simple (spécification 025, R6) compte comme une intervention : « En rendez-vous »
suivi de l'heure ou du moment ; son moment est connu même sans heure (il retire sa demi-journée
comme une absence) : il n'empêche pas « Disponible » ailleurs ce jour-là.

5. plages libres = plages du jour − interventions − rendez-vous − étapes (fenêtre de leur
   moment, spec 024) − absences, avec la règle prudente (R1) :
   une absence du matin retire [0 h, 12 h) et toute la plage du matin, une absence de
   l'après-midi [12 h, 24 h) et toute la plage de l'après-midi, la journée retire tout.
   « Disponible » et les plages s'il en reste ; sinon « Aucune plage libre » s'il a une
   intervention ou une étape (rien de plus s'il est absent toute la journée).
"""

from dataclasses import dataclass

from .appointments import END_OF_DAY, IN_A_SENTENCE, NOON, SHORT, AppointmentSlot, StepMoment

ABSENT = "absent"
INTERVENTION = "intervention"
MEETING = "meeting-busy"  # classe de la ligne (classes de la spécification 025 préfixées meeting-)
SITE = "ws-site"  # classe de la ligne (classes du lot F5 préfixées ws-)
AVAILABLE = "available"
FULL = "full"
NOTHING = "nothing"
CLOSED = "closed"
NOT_WORKING_KIND = "ts-off"  # classe de la ligne (classes du lot F6 préfixées ts-)

UNSPECIFIED = "heure non précisée"
NOTHING_PLANNED = "Rien de planifié"
# Journée qui ne peut pas être calculée (horaires non saisis, absences non confirmées) : N-G2.
UNKNOWN = "Disponibilité inconnue"
OUT_OF_HOURS = "Hors horaires"
CLOSED_DAY = "Fermé"
ON_SITE = "Sur chantier"
NOT_WORKING = "Ne travaille pas"
NO_FREE_RANGE = "Aucune plage libre"
ABSENT_WHEN = {
    AppointmentSlot.JOURNEE: "Absent",
    AppointmentSlot.MATIN: "Absent le matin",
    AppointmentSlot.APRES_MIDI: "Absent l'après-midi",
}
# Ordre des lignes d'absence d'un même jour.
PERIOD_ORDER = (AppointmentSlot.JOURNEE, AppointmentSlot.MATIN, AppointmentSlot.APRES_MIDI)


def minutes(moment) -> int:
    return moment.hour * 60 + moment.minute


def clock(value: int) -> str:
    """« 07:30 » ; minuit en fin de journée s'écrit « 24:00 »."""
    return f"{value // 60:02d}:{value % 60:02d}"


def span_label(start: int, end: int) -> str:
    return f"{clock(start)}–{clock(end)}"


@dataclass(frozen=True)
class DayHours:
    """Horaires d'un jour de la semaine, en minutes ; aucune plage : jour fermé."""

    morning: tuple[int, int] | None = None
    afternoon: tuple[int, int] | None = None

    @classmethod
    def of(cls, working_day) -> DayHours:
        """Depuis une ligne ``core.WorkingDay`` (lue par l'appelant)."""

        def pair(start, end):
            return (minutes(start), minutes(end)) if start and end else None

        return cls(
            pair(working_day.morning_start, working_day.morning_end),
            pair(working_day.afternoon_start, working_day.afternoon_end),
        )

    @property
    def closed(self) -> bool:
        return not self.morning and not self.afternoon

    def ranges(self) -> list[tuple[int, int]]:
        return [part for part in (self.morning, self.afternoon) if part]

    def limited(self, morning: bool, afternoon: bool) -> DayHours:
        """Les plages des seules demi-journées travaillées (lot F6, D-268 ; revue technique,
        R3) : la plage du matin pour le matin, celle de l'après-midi pour l'après-midi. Lue par
        le planning du jour et par les heures, pour qu'ils disent la même chose."""
        return DayHours(self.morning if morning else None, self.afternoon if afternoon else None)


@dataclass(frozen=True)
class DayAbsence:
    period: str
    reason: str  # libellé du motif, en minuscules : « congé »


@dataclass(frozen=True)
class DayWork:
    """Une intervention de l'intervenant ce jour-là, ou un rendez-vous simple (``meeting`` : sa
    sorte, lien de la ligne ; spécification 025, R6)."""

    number: str
    slot: str
    start: int
    end: int  # minutes couvertes ; tout le créneau quand l'heure n'est pas précisée
    meeting: str = ""
    url: str = ""
    running: bool = False  # intervention « En cours » : la personne y est, quelle que soit l'heure

    @property
    def precise(self) -> bool:
        return self.slot == AppointmentSlot.HEURE

    @property
    def when(self) -> str:
        if self.precise:
            return span_label(self.start, self.end)
        if self.meeting:
            return SHORT[self.slot]
        return f"{SHORT[self.slot]} · {UNSPECIFIED}"

    @property
    def brief(self) -> str:
        """En mots courts, pour la liste des intervenants (spéc. 023, D-468) : « le matin »,
        « 08:00–10:00 », sans « heure non précisée »."""
        if self.precise:
            return span_label(self.start, self.end)
        return IN_A_SENTENCE[self.slot]


@dataclass(frozen=True)
class DaySite:
    """Une étape de chantier qui occupe ce jour (lot F5, D-271) : « Chantier X – Étape ».

    Son moment (spec 024, R6) et sa fenêtre du jour en minutes, lue avec les horaires de
    l'entreprise (jamais ceux d'une personne à temps partiel : ses demi-journées comptent
    dans sa disponibilité, pas dans l'occupation de l'étape). « Toute la journée » : le jour
    entier, comme avant."""

    title: str
    number: str
    url: str
    moment: StepMoment = StepMoment()
    start: int = 0
    end: int = END_OF_DAY
    # Tous les jours de l'étape sont fermés (recette R28-2, D-629) : « Fermé », à déplacer.
    closed: bool = False

    @classmethod
    def of(cls, title, number, url, moment: StepMoment, day_hours=None, *, closed=False) -> DaySite:
        start, end = moment.window(day_hours)
        return cls(title, number, url, moment, start, end, closed)

    @property
    def all_day(self) -> bool:
        return self.moment.all_day

    @property
    def words(self) -> str:
        """« le matin », « l'après-midi », « 10:00–15:30 » ; rien pour toute la journée."""
        return self.moment.when if self.moment.precise else self.moment.in_a_sentence


@dataclass(frozen=True)
class Line:
    kind: str
    text: str
    number: str = ""  # demande ou chantier concerné
    url: str = ""  # fiche du chantier (ligne « Sur chantier »)
    # Plages libres de la ligne « Disponible », en minutes : chacune règle « Nouvelle
    # intervention » ouverte depuis son « + » au planning du jour (D-481, recette R24-4).
    free: tuple[tuple[int, int], ...] = ()

    @property
    def is_away(self) -> bool:
        """Absent, ou jour non travaillé : en orange avec son signe au choix des personnes, et
        l'encadré au-dessus du bouton quand elle est choisie (recette R28-5, D-830)."""
        return self.kind in (ABSENT, NOT_WORKING_KIND)

    @property
    def plannable(self) -> bool:
        """La personne a du temps ce jour : « Disponible … » ou « Rien de planifié »."""
        return self.kind in (AVAILABLE, NOTHING)

    @property
    def spans(self) -> list[tuple[str, str]]:
        """Chaque plage libre en heures (« 13:00 », « 16:30 ») : un « + » par plage, qui ouvre
        « Nouvelle intervention » sur celle-ci (recette R24-4, D-630)."""
        return [(clock(start), clock(end)) for start, end in self.free]


def _absence_line(absence: DayAbsence) -> Line:
    """« Absent le matin (congé) » ; sans motif quand il est tu (spéc. 023, D-462)."""
    when = ABSENT_WHEN[absence.period]
    return Line(ABSENT, f"{when} ({absence.reason})" if absence.reason else when)


def _work_line(work: DayWork) -> Line:
    if work.meeting:
        return Line(MEETING, f"En rendez-vous {work.when}", work.meeting, work.url)
    return Line(INTERVENTION, f"En intervention {work.when}", work.number)


def _works_line(works: list[DayWork]) -> Line:
    """Les rendez-vous du jour en une ligne courte (liste des intervenants, D-468) : « En
    intervention le matin, l'après-midi », chaque moment une seule fois ; les rendez-vous simples
    sur la leur, « En rendez-vous … » (FR-009 de la spécification 025 ; relecture de f4)."""
    moments: list[str] = []
    for work in works:
        if work.brief not in moments:
            moments.append(work.brief)
    first = works[0]
    if first.meeting:
        return Line(MEETING, "En rendez-vous " + ", ".join(moments), first.meeting, first.url)
    return Line(INTERVENTION, "En intervention " + ", ".join(moments), first.number)


def _once(lines: list[Line]) -> list[Line]:
    """Deux lignes de même texte n'en font qu'une (liste des intervenants, D-468)."""
    kept: list[Line] = []
    for line in lines:
        if all(line.text != other.text for other in kept):
            kept.append(line)
    return kept


def _site_line(site: DaySite) -> Line:
    if site.closed:
        text = f"{CLOSED_DAY} : chantier {site.title}, à déplacer"
        return Line(SITE, text, site.number, site.url)
    head = f"{ON_SITE} {site.words}" if site.words else ON_SITE
    return Line(SITE, f"{head} : {site.title}", site.number, site.url)


def _site_key(site: DaySite) -> tuple[int, int, int]:
    """Début, l'étape avant l'intervention à début égal, puis fin ; « Toute la journée » en
    tête, même devant une étape du matin (revue GStack, passe 3)."""
    if site.moment.all_day:
        return (-1, 0, -1)
    return (site.start, 0, site.end)


def lines_for(
    *,
    absences: list[DayAbsence],
    works: list[DayWork],
    hours: DayHours | None,
    tracked: bool,
    note: str = "",
    closed_label: str = "",
    sites: tuple[DaySite, ...] | list[DaySite] = (),
    off: bool = False,
    brief: bool = False,
) -> list[Line]:
    """État d'un intervenant pour un jour ; ``hours`` vaut None tant qu'ils ne sont pas saisis.

    ``tracked`` : absences confirmées et jours fériés connus ; ``closed_label`` : nom du jour
    férié observé ou de la fermeture de ce jour (vide : jour ordinaire) ; ``sites`` : étapes de
    ses équipes qui occupent ce jour (jamais un jour fermé, D-271) ; ``off`` : l'entreprise
    travaille ce jour mais lui ne travaille aucune de ses demi-journées (lot F6, D-268) ;
    ``brief`` : mots courts, rendez-vous du jour sur une ligne et lignes identiques réunies
    (liste des intervenants, D-468).
    """
    lines = _day_lines(
        absences=absences,
        works=works,
        hours=hours,
        tracked=tracked,
        note=note,
        closed_label=closed_label,
        sites=sites,
        off=off,
        brief=brief,
    )
    return _once(lines) if brief else lines


def _day_lines(*, absences, works, hours, tracked, note, closed_label, sites, off, brief):
    """Les lignes de ``lines_for``, dans l'ordre : absences, puis étapes et interventions dans
    l'ordre de la journée (spec 024), puis l'état."""
    absences = sorted(absences, key=lambda absence: PERIOD_ORDER.index(absence.period))
    works = sorted(works, key=lambda work: (work.start, work.end, work.number))
    lines = [_absence_line(absence) for absence in absences]
    # Ordre de la journée (spec 024, FR-011) : étapes et interventions mêlées par leur début ;
    # à début égal, l'étape d'abord. Une étape « Toute la journée » en tête, comme à l'accueil du
    # terrain et sur la carte du jour (revue GStack, passe 3). En mots courts (D-468), les
    # interventions du jour font une seule ligne, à la place de la première ; les rendez-vous
    # simples une autre (FR-009 de la spécification 025).
    if brief and works:
        jobs = [work for work in works if not work.meeting]
        met = [work for work in works if work.meeting]
        work_lines = [(group[0], _works_line(group)) for group in (jobs, met) if group]
    else:
        work_lines = [(work, _work_line(work)) for work in works]
    day = [((*_site_key(site), site.number, site.title), _site_line(site)) for site in sites]
    day += [((work.start, 1, work.end, work.number, ""), line) for work, line in work_lines]
    lines += [line for _key, line in sorted(day, key=lambda item: item[0])]
    # Un travail un jour qu'il ne travaille pas (recette R28-21, D-831) : dit d'abord.
    if off and lines and not absences and not note:
        lines.insert(0, Line(NOT_WORKING_KIND, NOT_WORKING))
    # Retour anticipé (FR-021) : seule une étape « Toute la journée » occupe tout le jour ; une
    # étape du matin, de l'après-midi ou à heures précises laisse le reste du jour libre (R6).
    if note or any(site.all_day for site in sites):
        return lines
    if closed_label:
        return lines or [Line(CLOSED, f"{CLOSED_DAY} · {closed_label}")]
    if hours is None:
        return lines or [Line(NOTHING, UNKNOWN)]
    if off:
        return lines or [Line(NOT_WORKING_KIND, NOT_WORKING)]
    if hours.closed:
        return lines or [Line(CLOSED, OUT_OF_HOURS)]
    # Une intervention sans heure précise prend son moment entier : « Matin » laisse l'après-midi
    # libre, et le dit (recette R24-1, D-630).
    if not tracked:
        return lines or [Line(NOTHING, UNKNOWN)]
    free = free_ranges(hours, absences, works, sites)
    if free:
        text = "Disponible " + ", ".join(span_label(*span) for span in free)
        return [*lines, Line(AVAILABLE, text, free=tuple(free))]
    if works or sites:
        return [*lines, Line(FULL, NO_FREE_RANGE)]
    return lines


def _whole(work: DayWork) -> bool:
    """Le rendez-vous prend tout son créneau : une heure précise, la journée entière, ou un
    rendez-vous simple, dont le moment compte entier même sans heure (R6 de 025)."""
    return work.precise or work.slot == AppointmentSlot.JOURNEE or bool(work.meeting)


def clash(one: DayWork, other: DayWork) -> bool:
    """Deux rendez-vous d'une personne en même temps (N-G2) : leurs heures se croisent, ou l'un
    prend tout le moment où l'autre est prévu. Deux interventions du matin (ou de l'après-midi)
    sans heure, ou l'une d'elles et une heure précise de ce moment, ne se gênent pas : elles se
    font l'une après l'autre."""
    if one.end <= other.start or other.end <= one.start:
        return False
    # « Journée » prend aussi le matin et l'après-midi sans heure, même réduite aux heures de
    # l'entreprise (recette R28-20).
    if AppointmentSlot.JOURNEE in (one.slot, other.slot) or (_whole(one) and _whole(other)):
        return True
    return (_whole(one) and one.start <= other.start and other.end <= one.end) or (
        _whole(other) and other.start <= one.start and one.end <= other.end
    )


def free_ranges(
    hours: DayHours,
    absences: list[DayAbsence],
    works: list[DayWork],
    sites: tuple[DaySite, ...] | list[DaySite] = (),
) -> list[tuple[int, int]]:
    """Plages du jour moins les interventions, les rendez-vous, les étapes de chantier
    (fenêtre de leur moment, spec 024, R6) et les absences (règle prudente, R1) ; un
    rendez-vous ou une intervention sans heure retire sa demi-journée comme une absence
    (spécification 025, R6 ; recette R24-1, D-630)."""
    blocked = [(work.start, work.end) for work in works]
    blocked += [(site.start, site.end) for site in sites]
    for work in works:
        if work.precise:
            continue
        if work.slot == AppointmentSlot.MATIN and hours.morning:
            blocked.append(hours.morning)
        elif work.slot == AppointmentSlot.APRES_MIDI and hours.afternoon:
            blocked.append(hours.afternoon)
    for absence in absences:
        if absence.period == AppointmentSlot.JOURNEE:
            return []
        if absence.period == AppointmentSlot.MATIN:
            blocked.append((0, NOON))
            if hours.morning:
                blocked.append(hours.morning)
        elif absence.period == AppointmentSlot.APRES_MIDI:
            blocked.append((NOON, END_OF_DAY))
            if hours.afternoon:
                blocked.append(hours.afternoon)
    free = []
    for start, end in hours.ranges():
        pieces = [(start, end)]
        for block_start, block_end in blocked:
            pieces = [
                part
                for piece_start, piece_end in pieces
                for part in (
                    (piece_start, min(piece_end, block_start)),
                    (max(piece_start, block_end), piece_end),
                )
                if part[0] < part[1]
            ]
        free.extend(pieces)
    return _merged(sorted(free))


def _merged(ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Plages qui se touchent réunies : 07:30–12:00 et 12:00–17:00 donnent 07:30–17:00."""
    merged: list[tuple[int, int]] = []
    for start, end in ranges:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged
