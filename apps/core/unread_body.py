"""Réponse prête avant que l'envoi soit lu : elle arrive quand même au navigateur (D-550).

Une demande refusée d'après son adresse et sa session seules (session terminée, page inconnue)
l'est pendant que le téléphone envoie encore ses photos. Si l'application fermait la connexion à
ce moment-là, Caddy la croirait tombée et montrerait la page de maintenance. Le reste de l'envoi
est donc reçu et jeté, sans être gardé ni analysé, puis la réponse part.

Attendre un envoi refusé ne doit rien coûter aux autres. Dans chaque processus, ``TURNS`` borne
les fils qui attendent en même temps et ``RECEIVING`` la durée de chacun. Au-delà, la réponse
part tout de suite, comme HTTP l'admet, et le reste est jeté pendant que Caddy la transmet.

La connexion vient de ``gunicorn.socket``, que gunicorn donne à l'application ; sans elle (essais,
serveur de développement), il n'y a rien à faire.
"""

import contextlib
import selectors
import socket
import threading
import time

from django.http import UnreadablePostError

# Plus grand envoi sans compte que l'application lit, en octets : un formulaire de connexion en
# fait moins de 5 000. Caddy l'a déjà reçu en entier : même taille que ``request_buffers`` du
# Caddyfile (tests/ops/test_compose_contract.py).
ANONYMOUS_FORM = 64_000
# Au plus deux fils de chaque processus, sur les huit de gunicorn (Dockerfile, D-028).
TURNS = threading.BoundedSemaphore(2)
# En secondes. Dix photos réduites (7 Mo) passent en 75 s sur une « 4G lente » (750 kbit/s) ; pas
# plus que l'arrêt propre d'une version pendant un déploiement (120 s, D-071).
RECEIVING = 120.0
# Réponse partie avant la fin de l'envoi : Caddy la transmet puis ferme, d'ordinaire en moins
# d'un dixième de seconde.
LINGERING = 5.0
PIECE = 64 * 1024

# Méthodes sans envoi, les mêmes que pour CsrfViewMiddleware.
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})


def announced(request) -> int:
    """Taille annoncée de l'envoi, en octets ; 0 si elle manque : Django ne lit alors rien."""
    try:
        return int(request.META.get("CONTENT_LENGTH") or 0)
    except ValueError:
        return 0


def drop(request, connection: socket.socket, seconds: float) -> bool:
    """Reçoit et jette le reste de l'envoi ; vrai s'il est arrivé en entier.

    ``seconds`` : attente au plus, en tout, quel que soit le rythme de l'expéditeur. Avec 0,
    seulement ce qui est déjà là. gunicorn garde ce qu'une lecture interrompue avait déjà reçu :
    le compte des octets reste juste (tests/core/test_unread_body.py)."""
    deadline = time.monotonic() + seconds
    connection.setblocking(False)
    try:
        while True:
            try:
                if not request.read(PIECE):
                    return True
            except UnreadablePostError as error:
                if not isinstance(error.__cause__, BlockingIOError):
                    return False  # connexion coupée par l'expéditeur
                left = deadline - time.monotonic()
                if left <= 0:
                    return False
                with selectors.DefaultSelector() as arrival:
                    arrival.register(connection, selectors.EVENT_READ)
                    arrival.select(left)
    finally:
        connection.setblocking(True)


def linger(connection: socket.socket) -> None:
    """La réponse est partie : jette ce qui arrive encore, le temps que Caddy la transmette."""
    deadline = time.monotonic() + LINGERING
    with contextlib.suppress(OSError):  # délai passé, ou connexion déjà fermée
        connection.shutdown(socket.SHUT_WR)
        while (left := deadline - time.monotonic()) > 0:
            connection.settimeout(left)
            if not connection.recv(PIECE):
                return


def finish(request, response):
    """La réponse, une fois l'envoi reçu en entier ; sinon elle part, et le reste est jeté."""
    connection = request.META.get("gunicorn.socket")
    if connection is None or request.method in SAFE_METHODS:
        return response
    if drop(request, connection, 0):  # envoi lu par la vue, ou déjà arrivé : le cas courant
        return response
    if TURNS.acquire(blocking=False):
        try:
            if drop(request, connection, RECEIVING):
                return response
        finally:
            TURNS.release()
    close = response.close

    def close_then_linger():
        close()
        linger(connection)

    response.close = close_then_linger
    return response
