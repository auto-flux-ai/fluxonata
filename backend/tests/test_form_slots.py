"""Control slots: a custom control declares named places (`slots`) where its sub-fields take their options (`options_from`); the FORM
field plugs a reading of a service into each (`sources`, one connection per slot). The control carries no connection or path."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest
from rest_framework.test import APIClient

from tests.conftest import client_for
from tests.form_helpers import make_form
from tests.wf_helpers import ACTIONS, make_action, node, publish, schema
from triggers import formcontrols, formengine, lookups
from triggers.models import FormLookup, PublicForm
from vault.models import Connection, Secret

BASE = "/api/v1/workspaces/team-a"
SEEN: list[dict] = []


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        SEEN.append({"path": self.path, "auth": self.headers.get("Authorization")})
        if self.path.startswith("/networks"):
            rows = [{"id": "net-1", "name": "Réseau 1"}, {"id": "net-2", "name": "Réseau 2"}]
            wanted = parse_qs(urlsplit(self.path).query).get("q", [""])[0].lower()
            out = {"data": {"rows": [r for r in rows if wanted in r["name"].lower()]}}
        elif self.path.startswith("/vlans"):
            out = {"data": {"rows": [{"id": "v10", "name": "VLAN 10"}, {"id": "v20", "name": "VLAN 20"}]}}
        else:
            out = {}
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


@pytest.fixture
def server(settings):
    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    settings.ORCH_EGRESS_ALLOWLIST = "127.0.0.1"
    SEEN.clear()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def reading(connection, path, **extra):
    return {
        "connection": connection,
        "path": path,
        "items_path": "data.rows",
        "value_path": "id",
        "label_path": "name",
        **extra,
    }


SLOTTED = {
    "version": 1,
    "mode": "repeat",
    "slots": {"reseau": {"label": "Réseau"}, "vlan": {"label": "VLAN"}},
    "parts": [
        {"key": "nom", "label": "Nom", "type": "text"},
        {"key": "reseau", "label": "Réseau", "type": "select", "options_from": "reseau"},
        {"key": "vlan", "label": "VLAN", "type": "select", "options_from": "vlan"},
    ],
}
SOURCES = {"reseau": reading("vcenter", "/networks"), "vlan": reading("netbox", "/vlans")}


def field(spec=None, **extra):
    return {
        "key": "lignes",
        "label": "Lignes",
        "type": "custom",
        "control": {"ref": "ctl", "version": "1.0.0", "name": "C", "spec": spec or SLOTTED},
        **extra,
    }


def problems(f):
    return formengine.check_definition({"version": 1, "sections": [{"id": "s", "title": "S", "fields": [f]}]})


def spec_with(**changes):
    return {**SLOTTED, **changes}


# --- validation of the control and of the form field -------------------------------------------------------------------


def test_a_control_with_slots_and_a_form_field_plugging_them_are_valid():
    assert formcontrols.check_spec(SLOTTED) == {}
    assert problems(field(sources=SOURCES)) == {}


@pytest.mark.parametrize(
    "spec",
    [
        spec_with(slots={"Reseau": {}}),  # name not in lower case
        spec_with(slots={"r": {"url": "x"}}),  # a slot carries a label only: never a connection or a path
        spec_with(slots={f"s{i}": {} for i in range(formcontrols.MAX_SLOTS + 1)}),
        spec_with(slots=["reseau"]),
        spec_with(parts=[{"key": "x", "label": "X", "type": "select", "options_from": "inconnu"}]),
        spec_with(parts=[{"key": "x", "label": "X", "type": "text", "options_from": "reseau"}]),
        spec_with(
            parts=[
                {
                    "key": "x",
                    "label": "X",
                    "type": "select",
                    "options_from": "reseau",
                    "options": [{"value": "a", "label": "A"}],
                }
            ]
        ),
    ],
)
def test_a_badly_declared_slot_or_sub_field_is_refused(spec):
    assert formcontrols.check_spec(spec) != {}


def test_a_sub_field_never_reads_a_service_and_a_nested_control_must_plug_its_slots():
    part = {"key": "x", "label": "X", "type": "select", "sources": SOURCES}
    assert formcontrols.check_spec(spec_with(parts=[part])) != {}
    nested = {
        "key": "n",
        "label": "N",
        "type": "custom",
        "control": {"ref": "in", "version": "1.0.0", "name": "N", "spec": SLOTTED},
    }
    assert (
        formcontrols.check_spec({"version": 1, "mode": "group", "parts": [nested]}) != {}
    )  # slots not plugged into the parent's


def test_the_form_must_plug_every_slot_and_only_the_declared_ones():
    assert any("non relié" in m for m in problems(field(sources={"reseau": SOURCES["reseau"]})).values())
    assert any("non relié" in m for m in problems(field()).values())
    assert any("inconnu" in m.lower() for m in problems(field(sources={**SOURCES, "autre": SOURCES["vlan"]})).values())
    assert problems(field(spec_with(slots={}, parts=[]), sources={"reseau": SOURCES["reseau"]})) != {}


def test_a_slot_source_is_checked_like_any_reading_of_a_service():
    for bad in (
        {**SOURCES["reseau"], "path": "networks"},  # does not start with a slash
        {**SOURCES["reseau"], "inconnue": "x"},  # key that is not one of a reading
        {**SOURCES["reseau"], "params": list("abcdef")},  # six parameters
        {"connection": "", "path": "/x"},
    ):
        assert problems(field(sources={**SOURCES, "reseau": bad})) != {}


def test_only_a_custom_control_has_sources():
    f = {"key": "t", "label": "T", "type": "text", "sources": SOURCES}
    assert problems(f) != {}


def test_the_previous_way_to_give_options_to_a_control_still_works():
    spec = {"version": 1, "mode": "items", "dynamic": True}
    assert problems(field(spec, source=reading("vcenter", "/networks"))) == {}


def test_the_connections_of_every_slot_are_listed_for_the_checks():
    names = [
        src["connection"] for _, src in formengine.iter_sources({"sections": [{"fields": [field(sources=SOURCES)]}]})
    ]
    assert sorted(names) == ["netbox", "vcenter"]


# --- the readings: one connection per slot, worker only ----------------------------------------------------------------


def build(world, server, definition_field):
    ws = world["ws_a"]
    for slug in ACTIONS:
        make_action(ws, slug)
    for name, token in (("vcenter", "tok-vc"), ("netbox", "tok-nb")):
        s = Secret(workspace=ws, name=name)
        s.set_value(token)
        s.save()
        Connection.objects.create(
            workspace=ws, name=name, label=name, kind="http_bearer", config={"base_url": server}, secret=s
        )
    publish(
        ws,
        "reseaux",
        [node("e", action="echo", inputs={"value": "x"})],
        [],
        inputs=schema([], lignes={"type": "array"}),
        user=world["designer"],
    )
    c = client_for(world["designer"])
    r = c.post(
        f"{BASE}/forms/", {"name": "R", "title": "R", "workflow": "reseaux", "environment": "test"}, format="json"
    )
    d = {"sections": [{"title": "S", "fields": [definition_field]}]}
    make_form(world["designer"], "reseaux", d)
    attach = c.post(f"{BASE}/forms/{r.data['id']}/attach/", {"form": "reseaux"}, format="json")
    assert attach.status_code == 200, attach.data
    return PublicForm.objects.get(pk=r.data["id"])


@pytest.fixture
def form(world, server):
    return build(world, server, field(sources=SOURCES))


# a slot whose reading takes the typed text (`q`) feeds a « liste avec recherche » sub-field
SEARCHABLE = {
    **SLOTTED,
    "parts": [
        {"key": "nom", "label": "Nom", "type": "text"},
        {"key": "reseau", "label": "Réseau", "type": "combobox", "options_from": "reseau"},
        {"key": "vlan", "label": "VLAN", "type": "select", "options_from": "vlan"},
    ],
}
SEARCH_SOURCES = {**SOURCES, "reseau": reading("vcenter", "/networks?q={q}", params=["q"])}


@pytest.fixture
def search_form(world, server):
    return build(world, server, field(SEARCHABLE, sources=SEARCH_SOURCES))


def ask(form, slot, params=None, field_key="lignes"):
    body = {"params": params or {}, **({"slot": slot} if slot is not None else {})}
    return APIClient().post(f"/api/v1/forms/{form.token}/lookup/{field_key}/", body, format="json")


def outcome(form, job):
    return APIClient().get(f"/api/v1/forms/{form.token}/lookup/lignes/{job}/").data


def test_each_slot_is_read_by_the_worker_with_its_own_connection(form):
    a, b = ask(form, "reseau"), ask(form, "vlan")
    assert a.status_code == b.status_code == 202 and SEEN == []  # nothing is called from the web process
    assert a.data["id"] != b.data["id"]
    assert lookups.process_one("w1") and lookups.process_one("w1")
    assert outcome(form, a.data["id"]) == {
        "state": "done",
        "options": [{"value": "net-1", "label": "Réseau 1"}, {"value": "net-2", "label": "Réseau 2"}],
    }
    assert outcome(form, b.data["id"])["options"][0] == {"value": "v10", "label": "VLAN 10"}
    assert sorted((s["path"], s["auth"]) for s in SEEN) == [
        ("/networks", "Bearer tok-vc"),
        ("/vlans", "Bearer tok-nb"),
    ]  # a slot never uses the connection of another


def test_an_identical_recent_lookup_of_a_slot_is_shared_by_every_row(form):
    first = ask(form, "reseau").data["id"]
    assert all(ask(form, "reseau").data["id"] == first for _ in range(5))
    lookups.process_one("w1")
    assert len(SEEN) == 1 and FormLookup.objects.count() == 1


def test_an_unknown_slot_a_bad_name_or_a_slot_of_a_field_without_slots_is_a_404(form):
    for slot in ("inconnu", "Reseau", "../x", "x" * 40, 3, ["reseau"]):
        assert ask(form, slot).status_code == 404
    assert ask(form, None).status_code == 404  # the field has no source of its own
    assert SEEN == [] and FormLookup.objects.count() == 0


def test_the_queue_limit_of_a_form_covers_its_slots(form):
    for i in range(lookups.MAX_QUEUED_PER_FORM):
        slot = ("reseau", "vlan")[i % 2]
        form.published_definition["sections"][0]["fields"][0]["sources"][slot]["path"] = f"/{slot}s?n={i}"
        form.save()
        assert ask(form, slot).status_code == 202
    assert ask(form, "reseau").status_code in (202, 429)
    assert FormLookup.objects.filter(status="queued").count() <= lookups.MAX_QUEUED_PER_FORM


def test_attaching_refuses_a_slot_whose_connection_is_unknown(form, world):
    d = {"sections": [{"title": "S", "fields": [field(sources={**SOURCES, "vlan": reading("nope", "/vlans")})]}]}
    make_form(world["designer"], "autre", d)
    r = client_for(world["designer"]).post(f"{BASE}/forms/{form.pk}/attach/", {"form": "autre"}, format="json")
    assert r.status_code == 400 and "nope" in str(r.data)


def test_a_slot_reading_cannot_leave_its_connection_host_and_encodes_the_values(form):
    conn = Connection.objects.get(name="vcenter")
    src = reading("vcenter", "/networks?site={site}", params=["site"])
    url = lookups.build_url(conn, src, {"site": "../x?y=1#z"})
    assert url.endswith("/networks?site=..%2Fx%3Fy%3D1%23z")
    for path in ("http://evil.example/", "/ok @evil", "/x\r\nHost: evil", "/networks?site={absent}"):
        with pytest.raises(ValueError):
            lookups.build_url(conn, {**src, "path": path}, {"site": "x"})


def test_a_slot_that_fails_gives_a_neutral_message(form):
    form.published_definition["sections"][0]["fields"][0]["sources"]["vlan"]["path"] = "/boom"
    form.save()
    job = ask(form, "vlan").data["id"]
    assert lookups.process_one("w1")
    row = FormLookup.objects.get(pk=job)
    assert row.status == "failed"
    assert outcome(form, job)["state"] == "failed"


# --- what a visitor sends is checked against what each slot really offered -----------------------------------------------


def submit(form, rows):
    return APIClient().post(f"/api/v1/forms/{form.token}/", {"values": {"lignes": rows}}, format="json")


def load_both(form):
    ask(form, "reseau")
    ask(form, "vlan")
    assert lookups.process_one("w1") and lookups.process_one("w1")


def test_a_value_no_slot_offered_is_refused_and_an_offered_one_accepted(form):
    row = {"nom": "a", "reseau": "net-1", "vlan": "v10"}
    assert submit(form, [row]).status_code == 400  # nothing was loaded: nothing is accepted
    load_both(form)
    assert submit(form, [row, {"nom": "b", "reseau": "net-2", "vlan": "v20"}]).status_code == 201
    refused = submit(form, [{**row, "reseau": "net-99"}])
    assert refused.status_code == 400 and "Choix non proposé" in refused.content.decode()


def test_a_value_of_one_slot_is_not_accepted_in_another(form):
    load_both(form)
    assert submit(form, [{"nom": "a", "reseau": "v10", "vlan": "net-1"}]).status_code == 400


def test_a_slot_that_was_not_loaded_accepts_nothing(form):
    ask(form, "reseau")
    lookups.process_one("w1")
    assert submit(form, [{"nom": "a", "reseau": "net-1"}]).status_code == 201
    assert submit(form, [{"nom": "a", "reseau": "net-1", "vlan": "v10"}]).status_code == 400


def test_an_empty_choice_is_not_a_value_to_check(form):
    assert submit(form, [{"nom": "a"}]).status_code == 201


def test_the_options_of_the_field_own_source_are_checked_too(world, form):
    """Before slots, the values of a control fed by the field's own source were not compared with what the service offered."""
    spec = {"version": 1, "mode": "items", "dynamic": True, "items": [{"value": "fixe", "label": "Fixe"}]}
    f = {**field(spec, source=reading("vcenter", "/networks")), "key": "choix"}
    values = {"choix": ["net-1"]}
    definition = {"version": 1, "sections": [{"id": "s", "title": "S", "fields": [f]}]}
    assert (
        formengine.validate_submission(definition, values)[1] == {}
    )  # signed-in launch: no offered list to compare with
    assert "choix" in formengine.validate_submission(definition, values, offered={})[1]
    assert formengine.validate_submission(definition, values, offered={"choix": {"net-1"}})[1] == {}
    assert (
        formengine.validate_submission(definition, {"choix": ["fixe"]}, offered={})[1] == {}
    )  # a fixed choice is always known


# --- recherche à la frappe dans un emplacement -------------------------------------------------------------------------------


def test_a_slot_that_takes_the_typed_text_feeds_a_search_box_only():
    assert formcontrols.check_spec(SEARCHABLE) == {}
    assert problems(field(SEARCHABLE, sources=SEARCH_SOURCES)) == {}
    # plugged into a drop-down or radio buttons, « q » would be sent empty: refused
    assert problems(field(SLOTTED, sources=SEARCH_SOURCES)) != {}
    # a slot nobody plugs a search box into cannot take « q » either
    unplugged = spec_with(parts=[{"key": "nom", "label": "Nom", "type": "text"}])
    assert problems(field(unplugged, sources=SEARCH_SOURCES)) != {}
    # a search box is a sub-field only when it takes its options from a slot
    lone = spec_with(parts=[{"key": "x", "label": "X", "type": "combobox", "options": [{"value": "a", "label": "A"}]}])
    assert formcontrols.check_spec(lone) != {}
    # without « q », a search box over a slot filters what was read (no new call)
    assert problems(field(SEARCHABLE, sources=SOURCES)) == {}


def test_what_is_typed_reaches_the_service_encoded_and_only_declared_params_do(search_form):
    job = ask(search_form, "reseau", {"q": "réseau 2 & host=evil", "evil": "x", "q2": "y"}).data["id"]
    assert SEEN == [] and lookups.process_one("w1")
    assert SEEN[0]["path"] == "/networks?q=r%C3%A9seau%202%20%26%20host%3Devil" and SEEN[0]["auth"] == "Bearer tok-vc"
    assert outcome(search_form, job) == {"state": "done", "options": []}  # nothing matches that text
    job = ask(search_form, "reseau", {"q": "x" * 500}).data["id"]
    lookups.process_one("w1")
    assert len(SEEN[1]["path"]) < 260  # a long text is cut before it leaves


def test_each_search_is_its_own_lookup_and_an_identical_one_is_shared(search_form):
    a, b = ask(search_form, "reseau", {"q": "1"}), ask(search_form, "reseau", {"q": "2"})
    assert a.data["id"] != b.data["id"] and ask(search_form, "reseau", {"q": "1"}).data["id"] == a.data["id"]
    assert lookups.process_one("w1") and lookups.process_one("w1")
    assert outcome(search_form, a.data["id"])["options"] == [{"value": "net-1", "label": "Réseau 1"}]
    assert outcome(search_form, b.data["id"])["options"] == [{"value": "net-2", "label": "Réseau 2"}]


def test_a_search_queue_stays_bounded_for_a_visitor_typing_fast(search_form):
    codes = [ask(search_form, "reseau", {"q": f"t{i}"}).status_code for i in range(lookups.MAX_QUEUED_PER_FORM + 5)]
    assert codes.count(202) == lookups.MAX_QUEUED_PER_FORM and codes[-1] == 429


def test_only_what_a_search_really_returned_is_accepted(search_form):
    def send(reseau):
        return APIClient().post(
            f"/api/v1/forms/{search_form.token}/",
            {"values": {"lignes": [{"nom": "a", "reseau": reseau}]}},
            format="json",
        )

    assert send("net-2").status_code == 400  # nothing searched yet
    ask(search_form, "reseau", {"q": "2"})
    assert lookups.process_one("w1")
    assert send("net-2").status_code == 201
    assert send("net-1").status_code == 400  # the search for « 2 » never offered it
    ask(search_form, "reseau", {"q": "1"})
    assert lookups.process_one("w1")
    assert send("net-1").status_code == 201


# --- un contrôle imbriqué reçoit les emplacements de son parent (slot_map) ------------------------------------------------------


CHILD = {
    "version": 1,
    "mode": "group",
    "slots": {"r": {"label": "Réseau"}},
    "parts": [{"key": "reseau", "label": "Réseau", "type": "select", "options_from": "r"}],
}


def nested_part(spec=None, slot_map=None, key="net"):
    return {
        "key": key,
        "label": "Réseau",
        "type": "custom",
        "control": {"ref": "enfant", "version": "1.0.0", "name": "Enfant", "spec": spec or CHILD},
        "slot_map": {"r": "reseau"} if slot_map is None else slot_map,
    }


def parent(*parts, slots=None, mode="repeat"):
    return {
        "version": 1,
        "mode": mode,
        "slots": slots or {"reseau": {"label": "Réseau"}, "vlan": {}},
        "parts": [
            {"key": "nom", "label": "Nom", "type": "text"},
            *parts,
            {"key": "vlan", "label": "VLAN", "type": "select", "options_from": "vlan"},
        ],
    }


NESTED = parent(nested_part())


def test_a_nested_control_plugs_its_slots_into_those_of_its_parent_and_the_form_reads_the_parent_ones_only():
    assert formcontrols.check_spec(NESTED) == {}
    assert (
        problems(field(NESTED, sources=SOURCES)) == {}
    )  # one reading per slot of the parent (the nested ones come through it)
    unplugged = {k: v for k, v in SOURCES.items() if k != "reseau"}
    assert problems(field(NESTED, sources=unplugged)) != {}  # the parent slot it feeds must be read by the form


@pytest.mark.parametrize(
    "part",
    [
        {k: v for k, v in nested_part().items() if k != "slot_map"},  # slots left unplugged
        nested_part(slot_map={}),  # nothing plugged
        nested_part(slot_map={"r": "inconnu"}),  # a slot the parent does not declare
        nested_part(slot_map={"r": "reseau", "autre": "vlan"}),  # a slot the nested control does not have
        nested_part(slot_map={"r": 3}),
        nested_part(slot_map=["r"]),
        nested_part(
            spec={**CHILD, "slots": {}, "parts": [{"key": "x", "label": "X", "type": "text"}]}
        ),  # nothing to plug
    ],
)
def test_a_badly_plugged_nested_control_is_refused(part):
    assert formcontrols.check_spec(parent(part)) != {}


def test_the_plugging_belongs_to_a_nested_control_never_to_a_form_field():
    assert problems({**field(NESTED, sources=SOURCES), "slot_map": {"r": "reseau"}}) != {}
    assert problems({**field(CHILD, sources={"r": SOURCES["reseau"]}), "slot_map": {"r": "r"}}) != {}


def test_a_search_through_a_nested_control_needs_a_search_box_there_too():
    typed = {**SOURCES, "reseau": reading("vcenter", "/networks?q={q}", params=["q"])}
    assert problems(field(NESTED, sources=typed)) != {}  # the nested drop-down would never send the typed text
    box = {**CHILD, "parts": [{"key": "reseau", "label": "Réseau", "type": "combobox", "options_from": "r"}]}
    assert problems(field(parent(nested_part(box)), sources=typed)) == {}


def test_two_levels_of_nesting_keep_routing_to_the_slot_of_the_form_field():
    inner = {
        **CHILD,
        "slots": {"z": {}},
        "parts": [{"key": "reseau", "label": "R", "type": "select", "options_from": "z"}],
    }
    middle = {"version": 1, "mode": "group", "slots": {"r": {}}, "parts": [nested_part(inner, {"z": "r"}, key="bas")]}
    top = parent(nested_part(middle, {"r": "reseau"}, key="milieu"))
    assert formcontrols.check_spec(top) == {}
    assert problems(field(top, sources=SOURCES)) == {}
    picks = formcontrols.slot_picks(field(top), [{"nom": "a", "milieu": {"bas": {"reseau": "net-1"}}, "vlan": "v10"}])
    assert sorted(picks) == [("reseau", "net-1"), ("vlan", "v10")]


def test_the_values_of_a_nested_control_are_collected_per_slot_of_the_form_field():
    rows = [
        {"nom": "a", "net": {"reseau": "net-1"}, "vlan": "v10"},
        {"nom": "b", "net": {"reseau": "net-2"}},
        {"nom": "c", "net": {"reseau": ""}},  # empty: nothing to check
        {"nom": "d", "net": "pas un objet"},
    ]
    picks = formcontrols.slot_picks(field(NESTED, sources=SOURCES), rows)
    assert sorted(picks) == [("reseau", "net-1"), ("reseau", "net-2"), ("vlan", "v10")]


@pytest.fixture
def nested_form(world, server):
    return build(world, server, field(NESTED, sources=SOURCES))


def test_a_value_picked_in_a_nested_control_must_have_been_offered_by_the_parent_slot(nested_form):
    row = {"nom": "a", "net": {"reseau": "net-1"}, "vlan": "v10"}
    assert submit(nested_form, [row]).status_code == 400  # nothing loaded: nothing accepted
    load_both(nested_form)
    assert submit(nested_form, [row]).status_code == 201
    refused = submit(nested_form, [{**row, "net": {"reseau": "net-99"}}])
    assert refused.status_code == 400 and "Choix non proposé" in refused.content.decode()
    # a value of the other slot is no network
    assert submit(nested_form, [{**row, "net": {"reseau": "v10"}}]).status_code == 400
