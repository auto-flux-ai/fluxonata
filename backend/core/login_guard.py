"""Limite des échecs de connexion PAR COMPTE, en plus de la limite par adresse (`ScopedRateThrottle` « login »).

La limite par adresse ne suffit pas : un attaquant qui change d'adresse (ou forge `X-Forwarded-For`) essaie autant de mots de passe qu'il veut sur
un même compte. Ici, la clé est le nom d'utilisateur (empreinte, jamais en clair dans le cache) : après `max_failures` échecs dans la fenêtre,
toute tentative est refusée avant même de vérifier le mot de passe (aucun oracle : le bon mot de passe est refusé comme les autres), jusqu'à la fin
de la fenêtre. Compromis assumé : un tiers peut gêner la connexion d'un compte pendant la fenêtre ; elle est courte et c'est la contrepartie du
refus de la force brute. Le cache est `default` : partagé entre les processus de l'API avec `ORCH_CACHE=db` ou `redis://…`.

Une tentative détient un verrou transactionnel PostgreSQL propre au compte ; une tentative simultanée attend brièvement (0,8 s au plus) puis est refusée. Plusieurs
processus API ne peuvent donc pas lire le même compteur avant d'enregistrer leurs échecs respectifs, ni saturer leurs threads en file d'attente.
"""

import hashlib
import time
from contextlib import contextmanager

from django.conf import settings
from django.core.cache import caches
from django.db import connection, transaction


def _key(username: str) -> str:
    return "login-fail:" + hashlib.sha256(username.strip().lower().encode()).hexdigest()


def _limits() -> tuple[int, int]:
    return int(getattr(settings, "ORCH_LOGIN_MAX_FAILURES", 10)), int(
        getattr(settings, "ORCH_LOGIN_FAILURE_WINDOW", 900)
    )


LOCK_TRIES = (
    5  # attente bornée : au plus (LOCK_TRIES - 1) * LOCK_STEP secondes (0,8 s), jamais une file d'attente illimitée
)
LOCK_STEP = 0.2


def _try_lock(lock_id: int) -> bool:
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_xact_lock(%s)", [lock_id])
        return bool(cursor.fetchone()[0])


def _acquire(lock_id: int) -> bool:
    """Le verrou du compte, avec une courte attente : une double requête légitime (double clic, nouvel essai immédiat) passe, alors qu'un
    flot de requêtes sur un même compte ne peut ni saturer les threads ni empiler une file d'attente."""
    for attempt in range(LOCK_TRIES):
        if _try_lock(lock_id):
            return True
        if attempt < LOCK_TRIES - 1:
            time.sleep(LOCK_STEP)
    return False


@contextmanager
def account_lock(username: str):
    """Yield whether this process exclusively owns the normalized account attempt (after a short, bounded wait)."""
    maximum, _ = _limits()
    if maximum <= 0:
        yield True
        return
    digest = hashlib.sha256(username.strip().lower().encode()).digest()
    lock_id = int.from_bytes(digest[:8], "big", signed=True)
    with transaction.atomic():
        yield _acquire(lock_id)


def is_blocked(username: str) -> bool:
    """Ce compte a atteint le plafond d'échecs dans la fenêtre en cours."""
    maximum, _ = _limits()
    return maximum > 0 and caches["default"].get(_key(username), 0) >= maximum


def note_failure(username: str) -> None:
    """Compte un échec ; la fenêtre démarre au premier échec et ne se prolonge pas."""
    cache, key = caches["default"], _key(username)
    _, window = _limits()
    if not cache.add(key, 1, timeout=window):
        try:
            cache.incr(key)
        except ValueError:  # la clé a expiré entre-temps : nouvelle fenêtre
            cache.add(key, 1, timeout=window)


def reset(username: str) -> None:
    """Connexion réussie : les échecs précédents sont oubliés."""
    caches["default"].delete(_key(username))
