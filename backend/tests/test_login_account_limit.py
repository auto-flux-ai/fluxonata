"""Limite des échecs de connexion par compte (`core/login_guard.py`, audit du 2026-12-04, constat Z1-F4) : un attaquant qui change d'adresse
(ou forge `X-Forwarded-For`) ne dispose pas d'essais illimités sur un même compte."""

import threading

import pytest
from django.core.cache import caches
from django.db import close_old_connections
from rest_framework.test import APIClient

from audit.models import AuditEvent
from tests.conftest import make_user

URL = "/api/v1/auth/login/"


@pytest.fixture(autouse=True)
def _fresh_counters(db, settings):
    settings.ORCH_LOGIN_MAX_FAILURES, settings.ORCH_LOGIN_FAILURE_WINDOW = 3, 900
    caches["default"].clear()
    # la limite par adresse est large ici : seule la limite par compte est mise à l'épreuve
    from rest_framework.settings import api_settings

    api_settings.DEFAULT_THROTTLE_RATES["login"] = "1000/min"
    yield
    caches["default"].clear()


def attempt(username, password, forwarded):
    return APIClient().post(
        URL, {"username": username, "password": password}, format="json", HTTP_X_FORWARDED_FOR=forwarded
    )


def test_failures_from_changing_addresses_lock_the_account_even_for_the_right_password():
    make_user("lea")
    for i in range(3):
        assert attempt("lea", "mauvais", f"10.0.0.{i}").status_code == 401
    refused = attempt(
        "lea", "pw-test-123", "10.0.0.99"
    )  # le bon mot de passe, une autre adresse : refusé comme les autres
    assert refused.status_code == 429
    assert AuditEvent.objects.filter(action="auth.login_blocked").exists()


def test_a_correct_login_under_the_limit_works_and_clears_the_failures():
    make_user("max")
    assert attempt("max", "mauvais", "10.0.0.1").status_code == 401
    assert attempt("max", "mauvais", "10.0.0.2").status_code == 401
    assert attempt("max", "pw-test-123", "10.0.0.3").status_code == 200
    for i in range(2):  # le compteur est reparti de zéro : deux nouveaux échecs ne bloquent pas
        assert attempt("max", "mauvais", f"10.0.1.{i}").status_code == 401
    assert attempt("max", "pw-test-123", "10.0.1.9").status_code == 200


def test_the_limit_is_per_account_and_ignores_case_of_the_name():
    make_user("nina")
    make_user("omar")
    for i in range(3):
        attempt("NINA", "mauvais", f"10.0.2.{i}")
    assert attempt("nina", "pw-test-123", "10.0.2.9").status_code == 429  # même compte, casse différente
    assert attempt("omar", "pw-test-123", "10.0.2.9").status_code == 200  # un autre compte n'est pas touché


def test_the_counter_never_stores_the_name_in_clear():
    attempt("paul-secret-name", "mauvais", "10.0.3.1")
    cache = caches["default"]
    keys = getattr(cache, "_cache", {})  # le cache local de test
    assert keys and not any("paul-secret-name" in str(k) for k in keys)


def test_zero_disables_the_per_account_limit(settings):
    settings.ORCH_LOGIN_MAX_FAILURES = 0
    make_user("quentin")
    for i in range(5):
        attempt("quentin", "mauvais", f"10.0.4.{i}")
    assert attempt("quentin", "pw-test-123", "10.0.4.9").status_code == 200


@pytest.mark.django_db(transaction=True)
def test_concurrent_attempts_cannot_cross_the_account_limit(settings, monkeypatch):
    settings.ORCH_LOGIN_MAX_FAILURES = 1
    first_entered = threading.Event()
    release_first = threading.Event()
    calls_lock = threading.Lock()
    calls = 0

    def failed_authentication(*args, **kwargs):
        nonlocal calls
        with calls_lock:
            calls += 1
            first = calls == 1
        if first:
            first_entered.set()
            assert release_first.wait(5)
        return None

    monkeypatch.setattr("tenancy.views.authenticate", failed_authentication)
    statuses = []

    def login():
        close_old_connections()
        try:
            statuses.append(attempt("ruth", "mauvais", "10.0.5.1").status_code)
        finally:
            close_old_connections()

    first = threading.Thread(target=login, name="first-login")
    second = threading.Thread(target=login, name="second-login")
    first.start()
    assert first_entered.wait(5)
    second.start()
    threading.Event().wait(1)
    release_first.set()
    first.join(5)
    second.join(5)

    assert not first.is_alive() and not second.is_alive()
    assert sorted(statuses) == [401, 429]
    assert calls == 1


@pytest.mark.django_db(transaction=True)
def test_a_second_attempt_waits_briefly_for_a_short_first_one_instead_of_being_refused(settings, monkeypatch):
    settings.ORCH_LOGIN_MAX_FAILURES = 5
    first_entered = threading.Event()
    calls_lock = threading.Lock()
    calls = 0

    def slow_failed_authentication(*args, **kwargs):
        nonlocal calls
        with calls_lock:
            calls += 1
            first = calls == 1
        if first:
            first_entered.set()
            threading.Event().wait(0.35)  # plus court que l'attente bornée du verrou
        return None

    monkeypatch.setattr("tenancy.views.authenticate", slow_failed_authentication)
    statuses = []

    def login():
        close_old_connections()
        try:
            statuses.append(attempt("sam", "mauvais", "10.0.6.1").status_code)
        finally:
            close_old_connections()

    first, second = threading.Thread(target=login), threading.Thread(target=login)
    first.start()
    assert first_entered.wait(5)
    second.start()
    first.join(5)
    second.join(5)

    assert not first.is_alive() and not second.is_alive()
    assert statuses == [401, 401] and calls == 2  # la seconde a attendu, puis a été traitée normalement


def test_the_wait_for_the_account_lock_is_bounded(monkeypatch):
    """Verrou jamais libéré : l'attente s'arrête, sans boucle infinie ni file d'attente."""
    from core import login_guard

    sleeps = []
    monkeypatch.setattr(login_guard, "_try_lock", lambda lock_id: False)
    monkeypatch.setattr(login_guard.time, "sleep", sleeps.append)
    assert login_guard._acquire(42) is False
    assert len(sleeps) == login_guard.LOCK_TRIES - 1 and sum(sleeps) <= 1.0
