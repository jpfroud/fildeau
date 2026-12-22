"""Course iPhone du lot F13 (branche jetable ios-safari/f13-bexio, jamais fusionnée).

Relie le faux bexio du dépôt comme le ferait la Direction (state et PKCE, échange du code), choisit
l'article de main-d'œuvre, puis prépare un brouillon pour une intervention d'« À facturer » : les
pages mesurées montrent les deux états d'une ligne. Données fictives et identifiants factices de la
CI seulement ; aucun appel à la vraie API de bexio.
"""

import html
import os
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
FAKE = os.environ.get("BEXIO_KIT_ORIGIN", "http://127.0.0.1:8810")
CALLBACK = "http://localhost:8080/reglages/bexio/retour/"


def _read(url: str) -> str:
    with urlopen(url, timeout=10) as answer:  # noqa: S310 (faux bexio local de la course)
        return answer.read().decode()


def main() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    sys.path.insert(0, str(ROOT))
    import django

    django.setup()
    from django.contrib.auth import get_user_model
    from django.db import transaction

    from apps.bexio import connection as bexio
    from apps.bexio import contacts, drafts
    from apps.interventions.models import Intervention, Status

    users = get_user_model().objects
    direction = users.get(username="direction.demo")
    office = users.get(username="bureau.demo")
    verifier, challenge = bexio.pkce_pair()
    page = _read(bexio.authorize_url(state="ios", challenge=challenge, redirect_uri=CALLBACK))
    accept = html.unescape(re.search(r"href='([^']+)'>Autoriser<", page).group(1))
    code = parse_qs(urlsplit(accept).query)["code"][0]
    linked = bexio.connect(direction, code=code, verifier=verifier, redirect_uri=CALLBACK)
    bexio.set_article(direction, linked, bexio.Api(linked).get("/2.0/article/501", expect=dict))
    print("faux bexio relié, article MO-01 choisi", flush=True)
    item = Intervention.objects.filter(status=Status.TERMINEE).order_by("number").first()
    if item is None:
        print("aucune intervention terminée : pas de brouillon", flush=True)
        return
    plan = drafts.intervention_plan(item)
    _read(f"{FAKE}/_kit/contact?name={quote(plan.recipient.name)}")
    found = contacts.search(linked, plan.recipient.name)
    with transaction.atomic():
        contacts.link(plan.recipient, found[0], connection=linked, actor=office)
    draft = drafts.prepare(plan, connection=bexio.load(), actor=office)
    print(f"brouillon {draft.document_nr} préparé pour l'intervention {item.number}", flush=True)


if __name__ == "__main__":
    main()
