"""Encrypted storage of the run cookie jars (ADR 0046)."""

import threading
from datetime import timedelta

import pytest
from django.db import close_old_connections
from django.utils import timezone

from runs import cookie_jar as cj
from runs import cookie_store as store
from runs.models import RunCookieJar, WorkflowRun
from tests.wf_helpers import launch, make_action, node, publish, schema

URL = "https://vc.example.org/sdk"


def cookie(line):
    return cj.parse_set_cookie(line, URL)


@pytest.fixture
def run(world):
    ws, user = world["ws_a"], world["designer"]
    make_action(ws, "echo")
    v = publish(ws, "jar", [node("a", action="echo", inputs={"value": "x"})], [], inputs=schema(), user=user)
    return launch(ws, v, user, inputs={})


def test_cookies_are_stored_encrypted_and_read_back(run):
    store.absorb(run, "opvcsa", [cookie("sid=SECRET-VALUE-1; Path=/")])
    row = RunCookieJar.objects.get(run=run)
    assert "SECRET-VALUE-1" not in row.ciphertext and row.key_id
    assert cj.header_for(store.load(run, "opvcsa"), URL) == "sid=SECRET-VALUE-1"


def test_jars_are_separate_per_connection_and_per_run(run, world):
    store.absorb(run, "opvcsa", [cookie("sid=one")])
    assert store.load(run, "autre") == []
    ws, user = world["ws_a"], world["designer"]
    other = launch(
        ws,
        publish(ws, "jar2", [node("a", action="echo", inputs={"value": "x"})], [], inputs=schema(), user=user),
        user,
        inputs={},
    )
    assert store.load(other, "opvcsa") == []


def test_a_ciphertext_cannot_be_moved_to_another_jar(run):
    store.absorb(run, "opvcsa", [cookie("sid=one")])
    store.absorb(run, "autre", [cookie("sid=two")])
    a, b = RunCookieJar.objects.get(connection="opvcsa"), RunCookieJar.objects.get(connection="autre")
    b.ciphertext = a.ciphertext
    b.save()
    assert store.load(run, "autre") == []  # purpose mismatch: an empty jar, never the other's cookies


def test_a_new_login_merges_instead_of_erasing(run):
    store.absorb(run, "c", [cookie("sid=old"), cookie("csrf=keep")])
    store.absorb(run, "c", [cookie("sid=new")])
    assert sorted(cj.values(store.load(run, "c"))) == ["keep", "new"]


def test_concurrent_writers_do_not_lose_each_other(run, transactional_db):
    errors = []

    def writer(i):
        try:
            store.absorb(run, "c", [cookie(f"k{i}=v{i}")])
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            close_old_connections()

    threads = [threading.Thread(target=writer, args=(i,)) for i in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors and sorted(c["name"] for c in store.load(run, "c")) == [f"k{i}" for i in range(6)]


def test_an_old_jar_is_ignored_and_replaced(run):
    store.absorb(run, "c", [cookie("sid=old")])
    RunCookieJar.objects.update(updated_at=timezone.now() - store.MAX_AGE - timedelta(minutes=1))
    assert store.load(run, "c") == []
    store.absorb(run, "c", [cookie("sid=fresh")])
    assert cj.values(store.load(run, "c")) == ["fresh"]


def test_release_and_purge(run, world):
    store.absorb(run, "c", [cookie("sid=1")])
    assert store.purge() == 0 and RunCookieJar.objects.count() == 1  # a running run keeps its jar
    assert store.release(run) >= 1 and RunCookieJar.objects.count() == 0
    store.absorb(run, "c", [cookie("sid=1")])
    WorkflowRun.objects.filter(pk=run.pk).update(status=WorkflowRun.Status.FAILED)
    assert store.purge() >= 1 and RunCookieJar.objects.count() == 0  # safety net: the run has ended


def test_jars_of_one_connection_are_separate_per_name(run):
    store.absorb(run, "c", [cookie("sid=default")])
    store.absorb(run, "c", [cookie("sid=named")], "a")
    assert cj.values(store.load(run, "c")) == ["default"] and cj.values(store.load(run, "c", "a")) == ["named"]
    assert store.load(run, "c", "b") == [] and RunCookieJar.objects.filter(run=run).count() == 2
    assert store.release(run) >= 2 and RunCookieJar.objects.count() == 0
