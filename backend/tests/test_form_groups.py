"""Groupes de champs d'un formulaire : un cadre dans la grille de la section, ses champs dans la même liste (`group: <clé>`), une grille
relative au cadre ; masquer le groupe masque ses champs, structure vérifiée."""

import copy

from triggers import formengine as fe


def form(**group):
    return {
        "version": 1,
        "sections": [
            {
                "id": "s",
                "title": "S",
                "fields": [
                    {"key": "a", "type": "text", "label": "A", "layout": {"row": 1, "col": 1, "span": 12}},
                    {
                        "key": "g1",
                        "type": "group",
                        "label": "Cadre",
                        "layout": {"row": 2, "col": 7, "span": 6, "height": 3},
                        **group,
                    },
                    {
                        "key": "b",
                        "type": "text",
                        "label": "B",
                        "group": "g1",
                        "layout": {"row": 1, "col": 1, "span": 12},
                    },
                    {
                        "key": "c",
                        "type": "text",
                        "label": "C",
                        "group": "g1",
                        "layout": {"row": 2, "col": 1, "span": 12},
                    },
                ],
            }
        ],
    }


def test_a_group_with_its_fields_is_a_valid_definition_and_reads_in_order():
    d = form(collapsible=True, collapsed=False)
    assert fe.check_definition(d) == {}
    assert [f["key"] for f in fe.iter_fields(d)] == ["a", "g1", "b", "c"]  # the fields of a group follow their frame
    assert [f["key"] for f in fe.data_fields(d)] == ["a", "b", "c"]  # the frame itself carries no value


def test_fields_of_a_group_have_a_grid_of_their_own():
    d = form()
    d["sections"][0]["fields"][2]["layout"] = {"row": 1, "col": 1, "span": 12}
    d["sections"][0]["fields"][3]["layout"] = {"row": 1, "col": 1, "span": 12}  # same cell as `b`, in the same frame
    assert "sections.0.fields.3.layout" in fe.check_definition(d)
    d["sections"][0]["fields"][0]["layout"] = {"row": 2, "col": 7, "span": 6}  # same cell as the frame, in the section
    d["sections"][0]["fields"][3]["layout"] = {"row": 2, "col": 1, "span": 12}
    assert "sections.0.fields.0.layout" in fe.check_definition(
        d
    ) or "sections.0.fields.1.layout" in fe.check_definition(d)


def test_a_group_can_be_neither_unknown_nor_nested_nor_collapsible_on_a_plain_field():
    d = form()
    d["sections"][0]["fields"][2]["group"] = "inconnu"
    assert "sections.0.fields.2.group" in fe.check_definition(d)
    d = form()
    d["sections"][0]["fields"].append(
        {"key": "g2", "type": "group", "group": "g1", "layout": {"row": 5, "col": 1, "span": 12}}
    )
    assert "sections.0.fields.4.group" in fe.check_definition(d)
    d = form()
    d["sections"][0]["fields"][2]["collapsible"] = True
    assert "sections.0.fields.2.collapsible" in fe.check_definition(d)
    assert "sections.0.fields.1.collapsed" in fe.check_definition(
        form(collapsed=True)
    )  # folded at the start but not collapsible
    assert "sections.0.fields.1.collapsible" in fe.check_definition(form(collapsible="oui"))


def test_a_hidden_group_hides_its_fields_and_drops_their_values():
    d = form(visible_if="values.a == 'x'")
    sent = {"a": "x", "b": "1", "c": "2"}
    assert fe.visible_values(d, sent)[0] == sent
    kept, shown = fe.visible_values(d, {**sent, "a": "y"})
    assert kept == {"a": "y"} and [f["key"] for f in shown] == ["a"]


def test_a_group_hidden_by_a_rule_works_like_a_condition():
    d = form(
        rules=[
            {
                "id": "r1",
                "when": {"op": "equals", "field": "a", "value": "x"},
                "then": [{"do": "show"}],
                "else": [{"do": "hide"}],
            }
        ]
    )
    assert fe.check_definition(d) == {}
    assert fe.visible_values(d, {"a": "x", "b": "1"})[0] == {"a": "x", "b": "1"}
    assert fe.visible_values(d, {"a": "z", "b": "1"})[0] == {"a": "z"}


def test_a_group_cannot_be_required_nor_locked_and_a_value_sent_for_it_is_ignored():
    d = form(rules=[{"id": "r", "when": {"op": "is_true", "field": "a"}, "then": [{"do": "require"}]}])
    assert fe.check_definition(d)
    assert "g1" not in fe.visible_values(form(), {"a": "x", "g1": "pirate"})[0]


def test_a_required_workflow_input_cannot_sit_in_a_group_that_may_hide():
    names = ("a", "b", "c")
    schema = {"type": "object", "required": ["b"], "properties": {k: {"type": "string"} for k in names}}
    assert fe.check_against_inputs(form(), schema) == {}
    hidden = form(visible_if="values.a == 'x'")
    assert "b" in fe.check_against_inputs(hidden, schema)


def test_the_definition_is_not_changed_by_the_checks():
    d = form(collapsible=True)
    before = copy.deepcopy(d)
    fe.check_definition(d)
    fe.visible_values(d, {"a": "x"})
    assert d == before


# ----------------------------------------------------------------------------------------------- sous-champs d'un contrôle
def test_a_control_may_group_its_sub_fields_and_a_hidden_group_drops_their_values():
    from triggers import formcontrols

    spec = {
        "version": 1,
        "mode": "group",
        "parts": [
            {"key": "gw", "type": "checkbox", "label": "Passerelle", "layout": {"row": 1, "col": 1, "span": 12}},
            {
                "key": "cadre",
                "type": "group",
                "label": "Réseau",
                "layout": {"row": 2, "col": 1, "span": 12, "height": 2},
                "visible_if": "values.gw == true",
            },
            {"key": "ip", "type": "text", "label": "IP", "group": "cadre", "layout": {"row": 1, "col": 1, "span": 12}},
        ],
    }
    assert formcontrols.check_spec(spec) == {}
    field = {"key": "vm", "type": "custom", "control": {"spec": spec}}
    value, problem = formcontrols.process(field, {"gw": False, "ip": "10.0.0.1"})
    assert not problem and "ip" not in value  # the group is hidden: its field's value is not kept
    value, problem = formcontrols.process(field, {"gw": True, "ip": "10.0.0.1"})
    assert not problem and value["ip"] == "10.0.0.1"
    assert formcontrols.produces(spec) == "object"


# ------------------------------------------------------------------------------------- {champ.label} : le libellé d'un choix
def labelled(**over):
    return {
        "version": 1,
        "sections": [
            {
                "id": "s",
                "title": "S",
                "fields": [
                    {
                        "key": "ds",
                        "type": "select",
                        "label": "Datastore",
                        "options": [
                            {"value": "ds-01", "label": "Stockage rapide"},
                            {"value": "ds-02", "label": "Archives"},
                        ],
                        "layout": {"row": 1, "col": 1, "span": 12},
                    },
                    {
                        "key": "note",
                        "type": "text",
                        "label": "Note",
                        "layout": {"row": 2, "col": 1, "span": 12},
                        "rules": [
                            {
                                "id": "r",
                                "when": {"op": "not_empty", "field": "ds"},
                                "then": [{"do": "fill", "value": over.get("fill", "{ds.label} ({ds})")}],
                            }
                        ],
                    },
                ],
            }
        ],
    }


def test_a_rule_can_use_the_label_or_the_value_of_the_chosen_option():
    d = labelled()
    assert fe.check_definition(d) == {}
    kept, errors = fe.validate_submission(d, {"ds": "ds-02"})
    assert not errors and kept["note"] == "Archives (ds-02)"
    assert fe.validate_submission(labelled(fill="{ds.value}"), {"ds": "ds-01"})[0]["note"] == "ds-01"


def test_label_of_a_dynamic_list_comes_from_the_recorded_answers_of_the_service():
    d = labelled()
    d["sections"][0]["fields"][0] = {
        "key": "ds",
        "type": "select",
        "label": "Datastore",
        "source": {"connection": "c", "path": "/ds"},
        "layout": {"row": 1, "col": 1, "span": 12},
    }
    labels = {"ds": {"ds-09": "Stockage froid"}}
    kept, _ = fe.validate_submission(d, {"ds": "ds-09"}, labels=labels)
    assert kept["note"] == "Stockage froid (ds-09)"
    assert fe.validate_submission(d, {"ds": "ds-09"})[0]["note"] == "ds-09 (ds-09)"  # unknown label: the value shows


def test_several_choices_give_their_labels_joined():
    d = labelled()
    d["sections"][0]["fields"][0] = {**d["sections"][0]["fields"][0], "type": "checkbox_list"}
    kept, _ = fe.validate_submission(d, {"ds": ["ds-01", "ds-02"]})
    assert kept["note"].startswith("Stockage rapide, Archives")


def test_label_is_refused_on_a_field_that_is_not_a_list_and_on_an_unknown_field():
    d = labelled(fill="{note.label}")
    assert fe.check_definition(d)
    assert fe.check_definition(labelled(fill="{inconnu.label}"))
    assert fe.formrules.render("{ds.autre}", {"ds": "x"}) == "{ds.autre}"  # not a token: plain text, left as written
    assert fe.dependencies(labelled()["sections"][0]["fields"][1]) == {"ds"}  # the suffix is no other field
