"""`core.schema_errors.explain_validation_error` : message lisible d'une erreur de contrat, qui ne reprend jamais la valeur fautive."""

import jsonschema
import pytest

from core.schema_errors import explain_validation_error


def error_of(schema, value):
    with pytest.raises(jsonschema.ValidationError) as caught:
        jsonschema.validate(value, schema)
    return caught.value


def test_the_message_names_the_field_and_the_rule():
    err = error_of({"type": "object", "properties": {"n": {"type": "integer", "maximum": 5}}}, {"n": 9})
    assert explain_validation_error(err) == "champ « n » : trop grand (maximum 5)"


def test_the_offending_value_is_never_echoed():
    err = error_of({"type": "object", "properties": {"k": {"enum": ["a", "b"]}}}, {"k": "secret-value-123"})
    text = explain_validation_error(err)
    assert "secret-value-123" not in text and text.endswith("valeur non autorisée")


def test_an_unknown_rule_gets_a_generic_message_and_a_root_error_has_no_field():
    err = error_of({"not": {"type": "string"}}, "x")
    assert explain_validation_error(err) == "valeur non conforme au contrat"
