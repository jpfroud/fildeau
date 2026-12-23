from django.http import Http404
from django.template.loader import render_to_string

from . import unread_body


def content_security_policy(
    img_sources: tuple[str, ...] = (),
    form_targets: tuple[str, ...] = (),
    frame_ancestors: str = "'none'",
) -> str:
    """Politique de contenu de Fildeau, élargie pour une seule page par sa vue :

    - ``img_sources`` : origines d'images (fond de carte de la carte du jour, lot F12, D-319) ;
    - ``form_targets`` : origines où un formulaire de la page peut mener, redirection comprise
      (départ de l'autorisation bexio, lot F13, revue RV1 : Chrome applique ``form-action`` à
      la redirection qui suit l'envoi) ;
    - ``frame_ancestors`` : « 'self' » pour le seul fichier d'un bon reçu, montré par Fildeau à
      droite des champs dès 1280 px (liste t1 n° 7, D-594).

    Rien d'autre ne s'élargit."""
    return "; ".join(
        [
            "default-src 'self'",
            "script-src 'self'",
            "style-src 'self'",
            " ".join(["img-src 'self' data:", *img_sources]),
            "font-src 'self'",
            "connect-src 'self'",
            "object-src 'none'",
            "base-uri 'none'",
            " ".join(["form-action 'self'", *form_targets]),
            f"frame-ancestors {frame_ancestors}",
        ]
    )


CONTENT_SECURITY_POLICY = content_security_policy()
PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"


class HeadAsGetMiddleware:
    """``HEAD`` répond comme ``GET``, sans contenu (T1, D-152).

    Premier de ``MIDDLEWARE`` : pour la vue et les autres intergiciels, la requête est un
    ``GET`` (``request.method``) ; mêmes droits, même réponse, mêmes en-têtes,
    ``Content-Length`` compris. ``REQUEST_METHOD`` reste ``HEAD`` : une vue qui ne doit pas
    répondre à ``HEAD`` le lit (``policies.refuse_head``, exports). Le contenu est retiré ici,
    car gunicorn l'enverrait ; une réponse en flux (fichier) n'est pas lue, et ``close()``
    ferme toujours son fichier.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method != "HEAD":
            return self.get_response(request)
        request.method = "GET"
        try:
            response = self.get_response(request)
        finally:
            request.method = "HEAD"
        if response.streaming:
            response.streaming_content = ()
        else:
            response.content = b""
        return response


class UnreadBodyMiddleware:
    """Réponse donnée sans avoir lu l'envoi (session terminée, page inconnue) : l'envoi est reçu
    et jeté, dans des limites fixes, pour que la réponse arrive au navigateur (``unread_body``,
    D-550). Au-dessus de tout ce qui peut répondre."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return unread_body.finish(request, self.get_response(request))


class PlainAddressMiddleware:
    """Une adresse qui contient un caractère nul n'existe pas (404), quelle que soit la page :
    aucun texte de l'application n'en contient et la base les refuse (D-558). Ce qui vient d'un
    formulaire est contrôlé par ses champs."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if "\0" in request.path_info or "%00" in request.META.get("QUERY_STRING", ""):
            raise Http404("Caractère nul dans l'adresse.")


class WrongGestureMiddleware:
    """Une adresse d'envoi ouverte dans la barre du navigateur (constat R28-3) : la page d'erreur de
    l'application, avec son retour, au lieu d'une page blanche ; l'état 405 et « Allow » restent."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if (
            response.status_code == 405
            and request.method == "GET"
            and not response.streaming
            and not response.content
            and "text/html" in request.headers.get("Accept", "")
        ):
            response.content = render_to_string("405.html", request=request)
        return response


class ExportMarkMiddleware:
    """« Préparation du fichier… » (recette R22-10, D-822) : la page pose un témoin au toucher
    d'un export (``core/shell.js``) ; la réponse qui apporte le fichier le retire, et la page
    rend son bouton. Un témoin sans valeur ni secret : il ne donne et ne change aucun droit."""

    COOKIE = "fildeau-export"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if self.COOKIE in request.COOKIES and response.get("Content-Disposition", "").startswith(
            "attachment"
        ):
            response.delete_cookie(self.COOKIE, samesite="Lax")
        return response


class SecurityHeadersMiddleware:
    """En-têtes non couverts par SecurityMiddleware : CSP stricte, Permissions-Policy et cache.

    Pages produites par Django : ni le navigateur ni un intermédiaire ne les conservent
    (``no-store``), pour qu'une page connectée ne se relise pas sur un poste partagé. Une vue
    qui fixe son propre ``Cache-Control`` le garde (logo : privé, 24 heures). Les fichiers
    statiques sont servis plus haut par WhiteNoise et gardent leur cache.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        response.headers.setdefault("Permissions-Policy", PERMISSIONS_POLICY)
        response.headers.setdefault("Cache-Control", "no-store")
        return response
