"""Code QR de l'activation, dessiné par le serveur en SVG intégré à la page (D-169).

Encodeur QR de ReportLab, déjà utilisé pour le rapport PDF : aucune bibliothèque ni aucun
service externe. Le dessin n'a que des attributs de présentation (aucun ``style``), ce qui
respecte la politique de sécurité du contenu ; fond blanc et marge de 4 modules pour que
les applications le lisent aussi sur le thème sombre.
"""

from django.utils.html import format_html
from reportlab.graphics.barcode import qrencoder

QUIET_ZONE = 4


def matrix(data: str) -> list[list[bool]]:
    """Modules du code QR (vrai = noir), correction d'erreur M."""
    code = qrencoder.QRCode(None, qrencoder.QRErrorCorrectLevel.M)
    code.addData(data)
    code.make()
    size = code.getModuleCount()
    return [[bool(code.isDark(row, col)) for col in range(size)] for row in range(size)]


def _path(modules: list[list[bool]]) -> str:
    """Un rectangle d'une ligne par suite de modules noirs."""
    parts = []
    for row, line in enumerate(modules):
        col = 0
        while col < len(line):
            if not line[col]:
                col += 1
                continue
            start = col
            while col < len(line) and line[col]:
                col += 1
            parts.append(
                f"M{start + QUIET_ZONE} {row + QUIET_ZONE}h{col - start}v1h-{col - start}z"
            )
    return "".join(parts)


def svg(data: str, title: str, element_id: str = "qr-title"):
    """SVG accessible (``role="img"``, titre) du code QR de ``data``."""
    modules = matrix(data)
    side = len(modules) + 2 * QUIET_ZONE
    return format_html(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {side} {side}" '
        'role="img" aria-labelledby="{id}" shape-rendering="crispEdges">'
        '<title id="{id}">{title}</title>'
        '<rect width="{side}" height="{side}" fill="#fff"/>'
        '<path fill="#000" d="{path}"/></svg>',
        side=side,
        id=element_id,
        title=title,
        path=_path(modules),
    )
