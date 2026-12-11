import ipaddress


def client_ip(request) -> str:
    """Adresse d'origine d'une requête.

    Caddy est le seul proxy de confiance : la dernière valeur de X-Forwarded-For est
    celle qu'il a posée. Les valeurs précédentes viennent du client et sont ignorées.
    """
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        candidate = forwarded.split(",")[-1].strip()
        try:
            return str(ipaddress.ip_address(candidate))
        except ValueError:
            pass
    return request.META.get("REMOTE_ADDR", "")
