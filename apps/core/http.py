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


def client_network(request) -> str:
    """Origine comptée par les limites de connexion (django-axes et apps.accounts.limits).

    Une adresse IPv4 telle quelle ; pour IPv6, le bloc /64 : un abonné en reçoit au moins
    un entier et peut changer d'adresse à volonté à l'intérieur.
    """
    value = client_ip(request)
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return value
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ipaddress.IPv6Network((address, 64), strict=False).network_address)
    return str(address)
