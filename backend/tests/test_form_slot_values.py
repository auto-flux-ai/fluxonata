"""Slots that offer ONE VALUE (`kind: "value"`) rather than a list: a sub-field of any simple type takes its value from a slot
(`value_from`). The form field fills the slot with another field of the form (`{"field": key}`) or with a reading of a service, and may
lock the sub-field (`locked`): the server then checks what comes in, nothing is trusted from the browser."""

import copy

import pytest

from tests.test_form_slots import (  # noqa: F401 - `server` is a fixture
    SLOTTED,
    SOURCES,
    ask,
    build,
    field,
    nested_part,
    problems,
    reading,
    server,
    submit,
)
from triggers import formcontrols, formengine, lookups

CLIENT = {
    "version": 1,
    "mode": "group",
    "slots": {"client_id": {"label": "Identifiant du client", "kind": "value"}},
    "parts": [
        {"key": "nom", "label": "Nom", "type": "text"},
        {"key": "ident", "label": "Identifiant", "type": "text", "value_from": "client_id"},
    ],
}


def form_of(*fields):
    return {"version": 1, "sections": [{"id": "s", "title": "S", "fields": list(fields)}]}


def control(spec=None, **extra):
    return {
        "key": "fiche",
        "label": "Fiche",
        "type": "custom",
        "control": {"ref": "fiche", "version": "1.0.0", "name": "Fiche", "spec": spec or CLIENT},
        **extra,
    }


CLIENT_FIELD = {"key": "client", "label": "Client", "type": "text"}


def linked(**binding):
    return control(sources={"client_id": {"field": "client", **binding}})


# --- the control and the form field --------------------------------------------------------------------------------------


def test_a_slot_that_offers_a_value_feeds_a_text_field_from_another_field_of_the_form():
    assert formcontrols.check_spec(CLIENT) == {}
    assert formengine.check_definition(form_of(CLIENT_FIELD, linked())) == {}
    assert formengine.check_definition(form_of(CLIENT_FIELD, linked(locked=True))) == {}


def test_it_may_also_be_filled_by_a_reading_of_a_service():
    service = control(sources={"client_id": reading("vcenter", "/networks?q={client}", params=["client"], locked=True)})
    assert formengine.check_definition(form_of(CLIENT_FIELD, service)) == {}


@pytest.mark.parametrize(
    "part",
    [
        {"key": "x", "label": "X", "type": "select", "value_from": "client_id"},  # a list takes options, not a value
        {"key": "x", "label": "X", "type": "checkbox", "value_from": "client_id"},
        {"key": "x", "label": "X", "type": "text", "value_from": "inconnu"},
        {"key": "x", "label": "X", "type": "text", "value_from": "client_id", "compute": "1+1"},
        {"key": "x", "label": "X", "type": "text", "value_from": "client_id", "options_from": "client_id"},
    ],
)
def test_a_badly_plugged_value_sub_field_is_refused(part):
    assert formcontrols.check_spec({**CLIENT, "parts": [part]}) != {}


def test_a_slot_kind_must_be_known_and_each_plug_matches_the_kind_of_its_slot():
    assert formcontrols.check_spec({**CLIENT, "slots": {"client_id": {"kind": "objet"}}}) != {}
    on_value = {"key": "x", "label": "X", "type": "select", "options_from": "client_id"}
    assert formcontrols.check_spec({**CLIENT, "parts": [on_value]}) != {}  # a list plug on a slot that gives a value
    on_list = {"key": "x", "label": "X", "type": "text", "value_from": "reseau"}
    assert formcontrols.check_spec({**SLOTTED, "parts": [on_list]}) != {}  # a value plug on a slot that gives a list


@pytest.mark.parametrize(
    "binding",
    [
        {"field": "client", "locked": "oui"},  # a yes/no
        {"field": "client", "path": "/x"},  # a field link carries nothing else
        {"field": ""},
        {"field": "fiche"},  # a field cannot read itself
        {"field": "absent"},  # not a field of the form
        {"field": "case"},  # a check box is no text to repeat
    ],
)
def test_a_link_to_a_field_must_name_a_scalar_field_of_the_form(binding):
    case = {"key": "case", "label": "Case", "type": "checkbox"}
    assert formengine.check_definition(form_of(CLIENT_FIELD, case, control(sources={"client_id": binding}))) != {}


def test_a_field_link_and_the_lock_only_concern_a_slot_that_offers_a_value():
    spec = {**CLIENT, "slots": {"client_id": {"kind": "list"}}, "parts": [{"key": "n", "label": "N", "type": "text"}]}
    assert problems(control(spec, sources={"client_id": {"field": "client"}})) != {}
    spec_list = {**SLOTTED}
    locked = {**SOURCES, "reseau": {**SOURCES["reseau"], "locked": True}}
    assert problems(field(spec_list, sources=locked)) != {}


def test_the_field_link_is_not_a_service_for_the_connection_checks():
    sections = form_of(CLIENT_FIELD, linked())
    assert list(formengine.iter_sources(sections)) == []
    assert lookups.source_in(sections, "fiche", "options", "client_id") is None


def test_a_slot_of_a_nested_control_is_plugged_into_a_slot_of_the_same_kind():
    child = {**CLIENT, "parts": [CLIENT["parts"][1]]}
    ok = {
        "version": 1,
        "mode": "group",
        "slots": {"cid": {"kind": "value"}},
        "parts": [nested_part(child, {"client_id": "cid"})],
    }
    assert formcontrols.check_spec(ok) == {}
    wrong = {**ok, "slots": {"cid": {}}}  # the parent slot gives a list: the kinds differ
    assert formcontrols.check_spec(wrong) != {}


# --- the server checks a locked sub-field ----------------------------------------------------------------------------


def submitted(definition, values):
    return formengine.validate_submission(definition, values)


def test_a_sub_field_locked_on_a_field_keeps_the_value_of_that_field():
    d = form_of(CLIENT_FIELD, linked(locked=True))
    kept, errors = submitted(d, {"client": "ACME", "fiche": {"nom": "x", "ident": "ACME"}})
    assert errors == {} and kept["fiche"]["ident"] == "ACME"
    _, errors = submitted(d, {"client": "ACME", "fiche": {"nom": "x", "ident": "AUTRE"}})
    assert "fiche" in errors and "client" in errors["fiche"]


def test_a_sub_field_that_is_not_locked_may_be_edited():
    d = form_of(CLIENT_FIELD, linked())
    assert submitted(d, {"client": "ACME", "fiche": {"nom": "x", "ident": "AUTRE"}})[1] == {}


def test_a_locked_sub_field_follows_a_number_too():
    number = {"key": "client", "label": "Client", "type": "number"}
    d = form_of(number, linked(locked=True))
    assert submitted(d, {"client": 42, "fiche": {"nom": "x", "ident": "42"}})[1] == {}
    assert submitted(d, {"client": 42, "fiche": {"nom": "x", "ident": "43"}})[1] != {}


def test_the_lock_reaches_through_a_nested_control():
    child = {**CLIENT, "parts": [CLIENT["parts"][1]]}
    top = {
        "version": 1,
        "mode": "group",
        "slots": {"cid": {"kind": "value"}},
        "parts": [nested_part(child, {"client_id": "cid"})],
    }
    f = control(top, sources={"cid": {"field": "client", "locked": True}})
    d = form_of(CLIENT_FIELD, f)
    assert formengine.check_definition(d) == {}
    assert submitted(d, {"client": "ACME", "fiche": {"net": {"ident": "ACME"}}})[1] == {}
    assert submitted(d, {"client": "ACME", "fiche": {"net": {"ident": "X"}}})[1] != {}


def test_picks_of_a_value_slot_are_checked_against_the_service_only_when_it_is_locked():
    free = control(sources={"client_id": reading("vcenter", "/networks")})
    locked = control(sources={"client_id": reading("vcenter", "/networks", locked=True)})
    value = {"nom": "x", "ident": "net-1"}
    assert formcontrols.slot_picks(free, value) == []
    assert formcontrols.slot_picks(locked, value) == [("client_id", "net-1")]


LINES = {**CLIENT, "mode": "repeat"}


@pytest.fixture
def locked_form(world, server):  # noqa: F811 - the fixture `server` is imported
    return build(world, server, field(LINES, sources={"client_id": reading("vcenter", "/networks", locked=True)}))


def test_a_locked_value_must_be_one_the_service_really_answered(locked_form):
    row = {"nom": "x", "ident": "net-1"}
    assert submit(locked_form, [row]).status_code == 400  # nothing was asked of the service
    ask(locked_form, "client_id")
    assert lookups.process_one("w1")
    assert submit(locked_form, [row]).status_code == 201
    refused = submit(locked_form, [{"nom": "x", "ident": "autre"}])
    assert refused.status_code == 400 and "Choix non proposé" in refused.content.decode()


def test_the_spec_of_a_control_is_not_changed_by_the_checks():
    before = copy.deepcopy(CLIENT)
    formcontrols.check_spec(CLIENT)
    assert CLIENT == before
