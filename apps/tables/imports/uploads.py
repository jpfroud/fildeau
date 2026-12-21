"""Réception d'un fichier d'import en mémoire seulement (US6, D-346, revue R1, TM-089).

Le fichier n'est jamais écrit sur le disque : le gestionnaire d'envoi le garde en mémoire et
arrête la réception dès qu'il dépasse 5 Mo, sans garder la suite. Django lit le corps de la
requête dès que le contrôle CSRF regarde ``request.POST`` : pour poser ce gestionnaire avant,
la vue extérieure est exemptée du contrôle et appelle aussitôt la vue intérieure, protégée par
``csrf_protect`` (motif de la documentation de Django, « Modifying upload handlers on the
fly ») ; le jeton CSRF reste donc exigé.
"""

import io
from functools import wraps

from django.core.files.uploadedfile import InMemoryUploadedFile
from django.core.files.uploadhandler import FileUploadHandler, StopFutureHandlers, StopUpload
from django.views.decorators.csrf import csrf_exempt, csrf_protect

MAX_BYTES = 5 * 1024 * 1024
TOO_BIG = "Le fichier dépasse 5 Mo : gardez moins de lignes, ou enregistrez-le en CSV."


class MemoryOnly(FileUploadHandler):
    """Garde le fichier envoyé en mémoire ; au-delà de ``MAX_BYTES``, arrête la réception."""

    def __init__(self, request=None):
        super().__init__(request)
        self.received = 0
        self.too_big = False
        self.buffer = io.BytesIO()

    def new_file(self, *args, **kwargs):
        super().new_file(*args, **kwargs)
        self.buffer = io.BytesIO()
        raise StopFutureHandlers()

    def receive_data_chunk(self, raw_data, start):
        self.received += len(raw_data)
        if self.received > MAX_BYTES:
            self.too_big = True
            self.buffer = io.BytesIO()
            raise StopUpload(connection_reset=False)  # la suite est lue sans être gardée
        self.buffer.write(raw_data)

    def file_complete(self, file_size):
        self.buffer.seek(0)
        return InMemoryUploadedFile(
            file=self.buffer,
            field_name=self.field_name,
            name=self.file_name,
            content_type=self.content_type,
            size=file_size,
            charset=self.charset,
            content_type_extra=self.content_type_extra,
        )


def too_big(request) -> bool:
    """Vrai si la réception a été arrêtée parce que le fichier dépassait 5 Mo."""
    return any(getattr(handler, "too_big", False) for handler in request.upload_handlers)


def memory_upload(view):
    """Vue d'envoi d'un fichier d'import : gardé en mémoire (5 Mo au plus), jeton CSRF exigé."""
    protected = csrf_protect(view)

    @wraps(view)
    def outer(request, *args, **kwargs):
        request.upload_handlers = [MemoryOnly(request)]
        return protected(request, *args, **kwargs)

    return csrf_exempt(outer)
