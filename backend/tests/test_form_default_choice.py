"""A drop-down list may be given a default choice (`default`: written in the form; `default_from`: another field of the form, or, in a
sub-field of a control, a slot that offers one value). Only the structure is checked here: the choice itself is made in the browser and
whatever comes back is validated as any other value."""

import pytest

from triggers import formcontrols, formengine


def form_of(*fields):
    return {"version": 1, "sections": [{"id": "s", "title": "S", "fields": list(fields)}]}


def lst(key="policy", **extra):
    return {"key": key, "label": key, "type": "select", "options": [{"value": "gold"}, {"value": "silver"}], **extra}


GLOBAL = {
    "key": "global",
    "label": "Policy globale",
    "type": "select",
    "options": [{"value": "gold"}, {"value": "silver"}],
}

CONTROL = {
    "version": 1,
    "mode": "group",
    "slots": {
        "policies": {"label": "Policies", "kind": "list"},
        "policy_default": {"label": "Policy par défaut", "kind": "value"},
    },
    "parts": [
        {
            "key": "storage",
            "label": "Policy storage",
            "type": "select",
            "options_from": "policies",
            "default_from": "policy_default",
        }
    ],
}


def test_a_list_may_have_a_written_default_or_take_it_from_another_field():
    assert formengine.check_definition(form_of(lst(default="gold"))) == {}
    assert formengine.check_definition(form_of(GLOBAL, lst(default_from="global"))) == {}


@pytest.mark.parametrize(
    "extra",
    [
        {"default": "gold", "default_from": "global"},  # both
        {"default": 3},
        {"default": "x" * 301},
        {"default_from": "inconnu"},  # not a field of the form
        {"default_from": "policy"},  # itself
        {"default_from": ""},
    ],
)
def test_a_bad_default_is_refused(extra):
    assert formengine.check_definition(form_of(GLOBAL, lst(**extra))) != {}


def test_only_a_list_has_a_default_choice():
    assert formengine.check_definition(form_of({"key": "t", "label": "T", "type": "text", "default": "x"})) != {}
    assert (
        formengine.check_definition(
            form_of({"key": "c", "label": "C", "type": "checkbox_list", "options": [{"value": "a"}], "default": "a"})
        )
        != {}
    )


def test_a_sub_field_takes_its_default_choice_from_a_slot_that_offers_a_value():
    assert formcontrols.check_spec(CONTROL) == {}
    spec = {**CONTROL, "parts": [{**CONTROL["parts"][0], "options_from": None}]}
    spec["parts"][0].pop("options_from")
    spec["parts"][0]["options"] = [{"value": "gold"}]
    assert formcontrols.check_spec(spec) == {}  # with fixed options too


@pytest.mark.parametrize(
    "part",
    [
        {
            "key": "x",
            "label": "X",
            "type": "select",
            "options": [{"value": "a"}],
            "default_from": "policies",
        },  # a list slot
        {"key": "x", "label": "X", "type": "select", "options": [{"value": "a"}], "default_from": "inconnu"},
        {"key": "x", "label": "X", "type": "text", "default_from": "policy_default"},  # not a drop-down list
    ],
)
def test_a_badly_plugged_default_is_refused(part):
    assert formcontrols.check_spec({**CONTROL, "parts": [part]}) != {}


def test_the_slot_of_a_default_counts_as_used_and_a_value_checks_as_usual():
    assert formcontrols.plugged_parts(CONTROL, "policy_default") == [CONTROL["parts"][0]]
    field = {
        "key": "fiche",
        "label": "Fiche",
        "type": "custom",
        "control": {"ref": "fiche", "version": "1.0.0", "name": "Fiche", "spec": CONTROL},
        "sources": {
            "policies": {"connection": "c", "path": "/p"},
            "policy_default": {"field": "global"},
        },
    }
    assert formengine.check_definition(form_of(GLOBAL, field)) == {}


# ------------------------------------------------- a nested control takes a value from the sub-field next to it (`@key`)
DISKS = {
    "version": 1,
    "mode": "group",
    "slots": {"policy": {"label": "Policy", "kind": "value"}},
    "parts": [
        {
            "key": "disk_policy",
            "label": "Policy du disque",
            "type": "select",
            "options": [{"value": "gold"}, {"value": "silver"}],
            "default_from": "policy",
        }
    ],
}


def vm(slot_map, *, parts=None):
    return {
        "version": 1,
        "mode": "group",
        "parts": parts
        or [
            {
                "key": "storage",
                "label": "Policy",
                "type": "select",
                "options": [{"value": "gold"}, {"value": "silver"}],
            },
            {
                "key": "disks",
                "label": "Disques",
                "type": "custom",
                "control": {"ref": "disks", "version": "1.0.0", "name": "Disques", "spec": DISKS},
                "slot_map": slot_map,
            },
        ],
    }


def test_a_nested_slot_that_offers_a_value_may_take_the_value_of_a_neighbour_sub_field():
    assert formcontrols.check_spec(DISKS) == {}
    assert formcontrols.check_spec(vm({"policy": "@storage"})) == {}


@pytest.mark.parametrize(
    "slot_map",
    [
        {"policy": "@inconnu"},  # no such sub-field
        {"policy": "@disks"},  # a control is no value
        {"policy": "@"},
        {"policy": "storage"},  # a name without « @ » is a slot of the parent: it declares none
    ],
)
def test_a_bad_link_to_a_neighbour_is_refused(slot_map):
    assert formcontrols.check_spec(vm(slot_map)) != {}


def test_only_a_slot_that_offers_a_value_can_take_a_neighbour():
    listed = {
        **DISKS,
        "slots": {"policy": {"label": "Policy", "kind": "list"}},
        "parts": [{"key": "p", "label": "P", "type": "select", "options_from": "policy"}],
    }
    nested = {
        "key": "disks",
        "label": "Disques",
        "type": "custom",
        "control": {"ref": "disks", "version": "1.0.0", "name": "Disques", "spec": listed},
        "slot_map": {"policy": "@storage"},
    }
    storage = {"key": "storage", "label": "Policy", "type": "select", "options": [{"value": "gold"}]}
    assert formcontrols.check_spec(vm({}, parts=[storage, nested])) != {}
