def content_security_policy(
    img_sources: tuple[str, ...] = (), frame_ancestors: str = "'none'"
) -> str:
    """Politique de contenu de Fildeau. ``img_sources`` : origines d'images ajoutées pour une
    seule page, posées par sa vue (fond de carte de la carte du jour, lot F12, D-319).
    ``frame_ancestors`` : « 'self' » pour le seul fichier d'un bon reçu, montré par Fildeau à
    droite des champs dès 1280 px (liste t1 n° 7, D-594). Rien d'autre ne s'élargit."""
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
            "form-action 'self'",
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
