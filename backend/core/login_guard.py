"""Limite des échecs de connexion PAR COMPTE, en plus de la limite par adresse (`ScopedRateThrottle` « login »).

La limite par adresse ne suffit pas : un attaquant qui change d'adresse (ou forge `X-Forwarded-For`) essaie autant de mots de passe qu'il veut sur
un même compte. Ici, la clé est le nom d'utilisateur (empreinte, jamais en clair dans le cache) : après `max_failures` échecs dans la fenêtre,
toute tentative est refusée avant même de vérifier le mot de passe (aucun oracle : le bon mot de passe est refusé comme les autres), jusqu'à la fin
de la fenêtre. Compromis assumé : un tiers peut gêner la connexion d'un compte pendant la fenêtre ; elle est courte et c'est la contrepartie du
refus de la force brute. Le cache est `default` : partagé entre les processus de l'API avec `ORCH_CACHE=db` ou `redis://…`.

Limite connue : lecture puis écriture sans verrou, comme les compteurs de DRF ; sous forte concurrence quelques tentatives dépassent le plafond.
"""

import hashlib

from django.conf import settings
from django.core.cache import caches


def _key(username: str) -> str:
    return "login-fail:" + hashlib.sha256(username.strip().lower().encode()).hexdigest()


def _limits() -> tuple[int, int]:
    return int(getattr(settings, "ORCH_LOGIN_MAX_FAILURES", 10)), int(
        getattr(settings, "ORCH_LOGIN_FAILURE_WINDOW", 900)
    )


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
