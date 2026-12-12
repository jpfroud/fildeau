CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self'",
        "img-src 'self' data:",
        "font-src 'self'",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)
PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"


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
