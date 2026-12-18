"""Fins de la V1 dans les essais, par le passage signé (F1, R9 : contrat de non-régression).

``fieldwork.finish``, ``to_continue`` et ``to_continue_from`` n'existent plus : la seule fin sur
le terrain est ``record_visit`` (SC-002). Ces aides gardent les essais de la V1 tels quels
(statuts, motifs de T1, photo du motif, démarrages effacés, jeton, verrou, 404), avec la
preuve « Client absent » (rien à tracer) et l'empreinte du récapitulatif du moment.
"""

from apps.interventions import fieldwork, visits
from apps.interventions.models import Intervention, VisitOutcome, VisitProof


def shown(intervention) -> str:
    """Empreinte du récapitulatif tel que l'écran le montrerait maintenant."""
    fresh = Intervention.objects.get(pk=intervention.pk)
    return visits.build_summary(fresh)[0].fingerprint()


def finish(intervention, *, actor, token, proof=VisitProof.ABSENT, **extra):
    return fieldwork.record_visit(
        intervention,
        lambda: None,
        actor=actor,
        token=token,
        shown=shown(intervention),
        outcome=VisitOutcome.TERMINEE,
        proof=proof,
        **extra,
    )


def to_continue_from(intervention, reduce, *, actor, token, kind, access="", reason="", **extra):
    extra.setdefault("proof", VisitProof.ABSENT)
    return fieldwork.record_visit(
        intervention,
        reduce,
        actor=actor,
        token=token,
        shown=shown(intervention),
        outcome=VisitOutcome.A_POURSUIVRE,
        kind=kind,
        access=access,
        reason=reason,
        **extra,
    )


def to_continue(intervention, *, actor, token, kind, access="", reason="", photo=None, **extra):
    return to_continue_from(
        intervention,
        lambda: photo,
        actor=actor,
        token=token,
        kind=kind,
        access=access,
        reason=reason,
        **extra,
    )
