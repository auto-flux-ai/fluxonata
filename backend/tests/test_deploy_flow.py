"""Publication vers un autre serveur, étapes 2 et 3 (ADR 0042) : réception avec approbation, envoi, réglages de la plate-forme."""

import ssl

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from bundles import deploy
from bundles import deploy_views as dv
from bundles.models import DeployTarget, PublicationRequest, TrustedKey
from core import netsec
from runs.artifacts import fetch
from tenancy.models import PlatformOption, Role
from tests.conftest import client_for, make_user
from tests.wf_helpers import node, publish
from vault import signing
from workflows.models import Workflow


@pytest.fixture(autouse=True)
def _store(settings, tmp_path):
    settings.ORCH_ARTIFACTS_DIR = str(tmp_path / "artifacts")


def open_flags(**flags):
    PlatformOption.objects.update_or_create(key=dv.OPTION_KEY, defaults={"value": flags})


@pytest.fixture
def src(ws, world):
    publish(ws, "rapport", [node("a", action="echo", inputs={"value": "x"})], [], user=world["designer"])
    return ws


@pytest.fixture
def dest(world):
    admin = make_user("amy", world["ws_b"], Role.ADMIN)
    TrustedKey.objects.create(workspace=world["ws_b"], name="dev", public_key=signing.public_b64(), key_id="k")
    return world["ws_b"], admin


def archive_of(src, world):
    pv, deps = deploy.build_package(src, world["designer"], "rapport")
    return fetch(pv.archive_key), deps


def post(client, ws, data, mode):
    f = SimpleUploadedFile("p.zip", data)
    return client.post(
        f"/api/v1/workspaces/{ws.slug}/deploy/incoming/", {"file": f, "mode": mode, "source": "dev"}, format="multipart"
    )


def test_reception_closed_by_default(src, dest, world):
    data, _ = archive_of(src, world)
    assert post(client_for(dest[1]), dest[0], data, "send").status_code == 404


def test_preview_keeps_nothing_and_untrusted_is_refused(src, dest, world):
    open_flags(receive=True)
    data, _ = archive_of(src, world)
    ok = post(client_for(dest[1]), dest[0], data, "preview")
    assert ok.status_code == 200 and not ok.data["stored"]
    assert not PublicationRequest.objects.exists()
    TrustedKey.objects.all().delete()
    refused = post(client_for(dest[1]), dest[0], data, "send")
    assert refused.status_code == 400 and "signature" in str(refused.data)
    assert not PublicationRequest.objects.exists()


def test_send_waits_then_approval_applies(src, dest, world):
    open_flags(receive=True)
    ws_b, admin = dest
    data, _ = archive_of(src, world)
    r = post(client_for(admin), ws_b, data, "send")
    assert r.status_code == 201 and r.data["workflow"] == "rapport"
    assert not Workflow.objects.filter(
        workspace=ws_b, slug="rapport"
    ).exists()  # rien n'est appliqué avant l'approbation
    designer = make_user("bea", ws_b, Role.DESIGNER)
    base = f"/api/v1/workspaces/{ws_b.slug}/deploy/requests/{r.data['id']}"
    assert client_for(designer).post(f"{base}/approve/").status_code == 403
    done = client_for(admin).post(f"{base}/approve/")
    assert done.status_code == 200 and done.data["status"] == "applied"
    assert Workflow.objects.filter(workspace=ws_b, slug="rapport").exists()
    assert client_for(admin).post(f"{base}/approve/").status_code == 400
    listing = client_for(admin).get(f"/api/v1/workspaces/{ws_b.slug}/deploy/requests/")
    assert listing.data["results"][0]["status"] == "applied"


def test_reject_applies_nothing(src, dest, world):
    open_flags(receive=True)
    ws_b, admin = dest
    data, _ = archive_of(src, world)
    rid = post(client_for(admin), ws_b, data, "send").data["id"]
    r = client_for(admin).post(f"/api/v1/workspaces/{ws_b.slug}/deploy/requests/{rid}/reject/", {"note": "non"})
    assert r.status_code == 200 and r.data["status"] == "rejected"
    assert not Workflow.objects.filter(workspace=ws_b, slug="rapport").exists()


def test_platform_settings_admin_only_and_token_never_returned(world):
    plain = make_user("pat", world["ws_a"])
    assert client_for(plain).get("/api/v1/platform/deploy/").status_code == 403
    root = make_user("root")
    root.is_superuser = True
    root.save()
    c = client_for(root)
    assert c.put("/api/v1/platform/deploy/", {"send": True, "receive": False}, format="json").data["send"] is True
    body = {"name": "prod", "base_url": "https://prod.example.org", "remote_workspace": "ops", "token": "orch_secret"}
    made = c.post("/api/v1/platform/deploy/targets/", body, format="json")
    assert made.status_code == 201 and made.data["token_set"] and "orch_secret" not in str(made.data)
    assert DeployTarget.objects.get().token() == "orch_secret"
    assert "orch_secret" not in str(c.get("/api/v1/platform/deploy/").data)
    assert (
        c.post(
            "/api/v1/platform/deploy/targets/",
            {**body, "name": "x", "base_url": "http://prod.example.org"},
            format="json",
        ).status_code
        == 400
    )


def test_send_uses_remote_and_plan_does_not_store(src, world, monkeypatch):
    open_flags(send=True)
    t = DeployTarget(name="prod", base_url="https://prod.example.org", remote_workspace="ops")
    t.set_token("orch_x")
    t.save()
    calls = []

    def fake(target, method, path, body=None, ctype=""):
        calls.append((method, path, b'name="mode"\r\n\r\nsend' in body))
        return (201 if b"\r\n\r\nsend\r\n" in body else 200), {
            "items": [],
            "requires": {"missing_connections": []},
            "stored": b"\r\n\r\nsend\r\n" in body,
        }

    monkeypatch.setattr(dv, "_remote", fake)
    c = client_for(world["designer"])
    url = f"/api/v1/workspaces/{src.slug}/workflows/rapport/publish-to/"
    plan = c.post(url, {"target": t.pk, "mode": "plan"}, format="json")
    assert plan.status_code == 200 and not plan.data["sent"] and plan.data["root"]["slug"] == "rapport"
    sent = c.post(url, {"target": t.pk, "mode": "send"}, format="json")
    assert sent.status_code == 200 and sent.data["sent"] and sent.data["remote"]["stored"]
    assert [x[1] for x in calls] == ["deploy/incoming/"] * 2
    viewer = client_for(world["viewer"])
    assert viewer.post(url, {"target": t.pk, "mode": "send"}, format="json").status_code == 403


def test_send_closed_is_404(src, world):
    t = DeployTarget(name="prod", base_url="https://prod.example.org", remote_workspace="ops")
    t.set_token("orch_x")
    t.save()
    url = f"/api/v1/workspaces/{src.slug}/workflows/rapport/publish-to/"
    assert client_for(world["designer"]).post(url, {"target": t.pk}, format="json").status_code == 404


def platform_admin(world):
    root = make_user("root-extra")
    root.is_superuser = True
    root.save()
    return client_for(root)


def target_body(**changes):
    body = {
        "name": "prod",
        "base_url": "https://prod.example.org",
        "remote_workspace": "ops",
        "token": "orch_test",
    }
    return {**body, **changes}


def test_status_and_workflow_targets_respect_platform_flags(dest, world):
    ws, admin = dest
    c = client_for(admin)
    status_url = f"/api/v1/workspaces/{ws.slug}/deploy/status/"
    assert c.get(status_url).status_code == 404
    open_flags(receive=True)
    trusted = c.get(status_url, {"key": signing.public_b64()})
    assert trusted.status_code == 200 and trusted.data["trusts_key"]
    assert not c.get(status_url, {"key": "unknown"}).data["trusts_key"]

    url = f"/api/v1/workspaces/{ws.slug}/deploy/targets/"
    assert c.get(url).data == {"enabled": False, "results": []}
    DeployTarget.objects.create(
        name="inactive", base_url="https://off.example.org", remote_workspace="ops", enabled=False
    )
    active = DeployTarget.objects.create(name="active", base_url="https://on.example.org", remote_workspace="ops")
    open_flags(receive=True, send=True)
    assert c.get(url).data == {"enabled": True, "results": [{"id": active.pk, "name": "active"}]}


def test_incoming_validates_file_mode_and_malformed_needs(src, dest, world):
    open_flags(receive=True)
    ws, admin = dest
    c = client_for(admin)
    url = f"/api/v1/workspaces/{ws.slug}/deploy/incoming/"
    assert c.post(url, {}, format="multipart").status_code == 400
    invalid_mode = c.post(
        url,
        {"file": SimpleUploadedFile("p.zip", b"x"), "mode": "invalid"},
        format="multipart",
    )
    assert invalid_mode.status_code == 400
    data, _ = archive_of(src, world)
    preview = c.post(
        url,
        {"file": SimpleUploadedFile("p.zip", data), "mode": "preview", "needs": "not-json"},
        format="multipart",
    )
    assert preview.status_code == 200
    assert preview.data["requires"] == {
        "connections": [],
        "missing_connections": [],
        "skills": [],
        "roles": [],
    }


def test_target_crud_rejects_duplicates_limits_and_missing_rows(world):
    c = platform_admin(world)
    created = c.post("/api/v1/platform/deploy/targets/", target_body(), format="json")
    assert created.status_code == 201
    pk = created.data["id"]
    assert c.post("/api/v1/platform/deploy/targets/", target_body(), format="json").status_code == 400
    no_token = c.post(
        "/api/v1/platform/deploy/targets/",
        target_body(name="no-token", token=""),
        format="json",
    )
    assert no_token.status_code == 400
    updated = c.put(
        f"/api/v1/platform/deploy/targets/{pk}/",
        target_body(name="renamed", token="", enabled=False),
        format="json",
    )
    assert updated.status_code == 200 and updated.data["name"] == "renamed" and not updated.data["enabled"]
    assert DeployTarget.objects.get(pk=pk).token() == "orch_test"
    missing = "/api/v1/platform/deploy/targets/999999/"
    assert c.put(missing, target_body(), format="json").status_code == 404
    assert c.delete(missing).status_code == 404
    assert c.delete(f"/api/v1/platform/deploy/targets/{pk}/").status_code == 204

    for i in range(dv.MAX_TARGETS):
        DeployTarget.objects.create(
            name=f"target-{i}",
            base_url=f"https://target-{i}.example.org",
            remote_workspace="ops",
        )
    too_many = c.post(
        "/api/v1/platform/deploy/targets/",
        target_body(name="one-too-many"),
        format="json",
    )
    assert too_many.status_code == 400


def test_remote_reports_network_tls_protocol_and_http_failures(monkeypatch):
    target = DeployTarget(name="prod", base_url="https://prod.example.org", remote_workspace="ops")
    target.set_token("orch_test")

    for exc, text in (
        (netsec.UnsafeURL("private"), "Adresse"),
        (ssl.SSLError(), "certificat"),
        (OSError(), "ne répond pas"),
    ):

        def fail(*args, _exc=exc, **kwargs):
            raise _exc

        monkeypatch.setattr(dv.netsec, "safe_request", fail)
        with pytest.raises(serializers.ValidationError, match=text):
            dv._remote(target, "GET", "deploy/status/")

    monkeypatch.setattr(dv.netsec, "safe_request", lambda *a, **k: (200, {}, b"not-json"))
    assert dv._remote(target, "GET", "deploy/status/") == (200, {})
    assert "refuse le jeton" in dv._remote_error(401, {})
    assert "n'accepte pas" in dv._remote_error(404, {})
    assert dv._remote_error(500, {"error": {"message": "cassé"}}) == "cassé"
    assert dv._remote_error(502, {}) == "Le serveur cible a répondu 502."


def test_publish_validates_target_mode_dependencies_and_remote_error(src, world, monkeypatch):
    open_flags(send=True)
    c = client_for(world["designer"])
    url = f"/api/v1/workspaces/{src.slug}/workflows/rapport/publish-to/"
    assert c.post(url, {"target": 999999}, format="json").status_code == 400
    target = DeployTarget.objects.create(name="prod", base_url="https://prod.example.org", remote_workspace="ops")
    target.set_token("orch_test")
    target.save()
    assert c.post(url, {"target": target.pk, "mode": "invalid"}, format="json").status_code == 400

    def missing_dependency(*args, **kwargs):
        raise deploy.DependencyError("dépendance absente")

    monkeypatch.setattr(deploy, "build_package", missing_dependency)
    assert c.post(url, {"target": target.pk}, format="json").status_code == 400
    monkeypatch.undo()
    monkeypatch.setattr(dv, "_remote", lambda *a, **k: (502, {"detail": "indisponible"}))
    failed = c.post(url, {"target": target.pk}, format="json")
    assert failed.status_code == 400 and "indisponible" in str(failed.data)


def test_target_connection_check_records_each_outcome(world, monkeypatch):
    c = platform_admin(world)
    made = c.post("/api/v1/platform/deploy/targets/", target_body(), format="json")
    url = f"/api/v1/platform/deploy/targets/{made.data['id']}/test/"

    monkeypatch.setattr(dv, "_remote", lambda *a, **k: (401, {}))
    assert "refuse le jeton" in c.post(url).data["last_test_message"]
    monkeypatch.setattr(dv, "_remote", lambda *a, **k: (200, {"trusts_key": False}))
    assert "ne connaît pas" in c.post(url).data["last_test_message"]
    monkeypatch.setattr(dv, "_remote", lambda *a, **k: (200, {"trusts_key": True}))
    assert c.post(url).data["last_test_ok"] is True

    def invalid(*args, **kwargs):
        raise serializers.ValidationError({"detail": "adresse refusée"})

    monkeypatch.setattr(dv, "_remote", invalid)
    assert c.post(url).data["last_test_message"] == "adresse refusée"

    def denied(*args, **kwargs):
        raise PermissionDenied()

    monkeypatch.setattr(dv, "_remote", denied)
    assert c.post(url).data["last_test_message"] == "Refusé."
