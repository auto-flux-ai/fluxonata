"""MCP de conception — API store, LECTURE SEULE : l'assistant connaît les produits, leurs routes et leurs plans ; jamais une clé, jamais d'écriture."""

import json

import pytest

from apistore.models import ApiKey, Product
from tenancy.models import Role
from tests.apistore_helpers import active_key
from tests.conftest import make_user
from tests.test_mcp_design_runs import token_client
from tests.test_mcp_design_write import error_text
from workflows.mcp_design import all_tools
from workflows.mcp_design_guide import guide


@pytest.fixture
def mws(store):
    """L'espace du produit, avec un administrateur et un lecteur (jetons MCP)."""
    ws = store["ws"]
    admin = make_user("adm-store", ws, Role.ADMIN)
    viewer = make_user("lect-store", ws, Role.VIEWER)
    wf = ws.workflows.get(slug="hello")
    wf.cache_key = "inventaire/datastores"
    wf.cache_ttl_seconds = 3600
    wf.save()
    return {"ws": ws, "admin": admin, "viewer": viewer, **store}


def url(ws):
    return f"/api/v1/workspaces/{ws.slug}/mcp/design/"


def ask(user, ws, tool, args=None, session=False):
    """Appel de l'outil par un jeton de conception (view + edit) ; `session=True` : la même personne en session d'interface, sans jeton."""
    from tests.conftest import client_for
    from tests.test_mcp_design import rpc

    c = client_for(type(user).objects.get(pk=user.pk)) if session else token_client(user, ws)
    try:
        r = rpc(c, "tools/call", {"name": tool, "arguments": args or {}}, url=url(ws))
        res = r.json()["result"]
        return res, (res.get("structuredContent") if not res["isError"] else None)
    finally:
        if not session:
            del user._token


def test_the_assistant_lists_the_products_with_their_workflows_and_plans(mws):
    res, out = ask(mws["viewer"], mws["ws"], "list_api_products")
    assert out["total"] == 1
    p = out["products"][0]
    assert p["slug"] == "p1" and {pl["slug"] for pl in p["plans"]} == {"libre", "pro"}
    hello = p["workflows"][0]
    assert hello["slug"] == "hello" and hello["publishes_cache"] is True and hello["cache_ttl_seconds"] == 3600


def test_a_product_in_draft_is_seen_by_administrators_only(mws):
    Product.objects.filter(pk=mws["product"].pk).update(status=Product.Status.DRAFT)
    assert ask(mws["viewer"], mws["ws"], "list_api_products")[1]["total"] == 0
    res, _ = ask(mws["viewer"], mws["ws"], "get_api_product", {"slug": "p1"})
    assert error_text(res) == "Introuvable."  # même réponse qu'un produit inexistant
    # un jeton de conception (view + edit, jamais « administer ») ne les voit pas, même d'un administrateur ; seule sa session d'interface les voit
    assert ask(mws["admin"], mws["ws"], "list_api_products")[1]["total"] == 0
    assert ask(mws["admin"], mws["ws"], "list_api_products", session=True)[1]["total"] == 1


def test_get_api_product_describes_every_route_including_the_cache_read(mws):
    _, out = ask(mws["viewer"], mws["ws"], "get_api_product", {"slug": "p1"})
    kinds = {e["kind"] for e in out["endpoints"]}
    assert kinds == {"invoke", "status", "cache"}
    cache = next(e for e in out["endpoints"] if e["kind"] == "cache")
    assert cache["method"] == "GET" and cache["path"].endswith("/p1/workflows/hello/cache/")
    assert out["auth"]["header"] == "Authorization: Bearer fxs_…" and "environments" in out
    assert ask(mws["viewer"], mws["ws"], "get_api_product", {"slug": "absent"})[0]["isError"]


def test_a_sensitive_cache_is_not_advertised_as_readable(mws):
    ws = mws["ws"].workflows.get(slug="hello")
    ws.cache_sensitive = True
    ws.save()
    _, out = ask(mws["viewer"], mws["ws"], "get_api_product", {"slug": "p1"})
    assert "cache" not in {e["kind"] for e in out["endpoints"]}


def test_no_key_consumer_or_run_identity_ever_leaves(mws):
    _, key, raw = active_key(mws)
    calls = (("list_api_products", {}), ("get_api_product", {"slug": "p1"}))
    out = json.dumps([ask(mws["admin"], mws["ws"], t, a)[0] for t, a in calls])
    assert raw not in out and ApiKey.objects.get(pk=key.pk).key_hash not in out
    assert "équipe x" not in out and "svc.store.bot" not in out and "run_as" not in out


def test_there_is_no_write_tool_and_the_two_tools_are_read_only(mws):
    names = {n for n in all_tools() if "api_" in n or "product" in n or "subscri" in n}
    assert names == {"list_api_products", "get_api_product"}
    for n in names:
        ann = all_tools()[n][0]["annotations"]
        assert ann["readOnlyHint"] is True and ann["destructiveHint"] is False


def test_the_authoring_guide_has_an_api_store_topic_when_the_extension_is_on(mws):
    out = guide("api_store", mws["ws"])
    assert out["topic"] == "api_store" and "VOUS NE POUVEZ PAS" in out["guide"]
    idx = guide("index", mws["ws"])
    assert "api_store" in {t["topic"] for t in idx["topics"]}


def test_the_cache_route_announces_its_search_parameters(mws):
    _, out = ask(mws["viewer"], mws["ws"], "get_api_product", {"slug": "p1"})
    cache = next(e for e in out["endpoints"] if e["kind"] == "cache")
    params = {p["name"]: p for p in cache["parameters"]}
    assert set(params) == {"environment", "q", "fields", "in"}
    assert params["environment"]["required"] is True and not any(params[n]["required"] for n in ("q", "fields", "in"))
    assert "filter" in cache["description"]
    from workflows.mcp_design_guide import guide

    assert "&q=texte" in guide("api_store")["guide"] and "chemins pointés" in guide("api_store")["guide"]
