"""Étape « Playbook Ansible » : préparation de l'exécution, côté contrat avec le moteur.

Le playbook est dans l'étape (``catalog.ansible_inline``) : ses champs deviennent une version d'action
cachée (même contenu, même version). Ce module transforme l'étape et le contexte du run en ce que le
moteur met en file : la version d'action et les paramètres validés. Il ne touche ni à l'état des
exécutions d'étape, ni à la file, ni aux tentatives : ce sont les affaires de ``runs.engine``, qui
appelle :func:`prepare` puis suit le chemin d'une action (runner imposé, tentative, mise en file).

Contrat avec le moteur : :func:`prepare` ne dépend que de ses arguments et lève :class:`AnsibleStepRefused`
(code, message, suite à donner) quand l'étape ne peut pas partir ; le moteur la convertit en échec d'étape.
"""

from __future__ import annotations

from dataclasses import dataclass

import jsonschema
from rest_framework import serializers

from catalog import ansible_inline
from catalog.models import ActionVersion
from core.schema_errors import explain_validation_error
from workflows.expressions import coerce_inputs, resolve

_DEFAULT_NEXT_STEP = "Corrigez la configuration puis relancez."


class AnsibleStepRefused(Exception):
    """L'étape ne peut pas partir (playbook invalide, paramètres invalides) : code, message et suite visibles du workflow."""

    def __init__(self, code: str, message: str, next_step: str = _DEFAULT_NEXT_STEP):
        super().__init__(message)
        self.code, self.message, self.next_step = code, message, next_step


@dataclass(frozen=True)
class AnsiblePreparation:
    """Ce que le moteur met en file : la version d'action cachée et les paramètres déjà validés."""

    action_version: ActionVersion
    inputs: dict


def drop_empty(inputs: dict) -> dict:
    """Un paramètre laissé vide (chaîne vide ou null) n'est pas transmis au playbook."""
    return {k: v for k, v in inputs.items() if v not in ("", None)}


def prepare(workspace, user, node: dict, ctx: dict) -> AnsiblePreparation:
    """Version d'action et paramètres validés de l'étape ``node`` pour le contexte ``ctx`` du run."""
    try:
        version = ansible_inline.inline_version(workspace, user, node)
    except serializers.ValidationError as exc:
        raise AnsibleStepRefused(
            "ANSIBLE_CONFIG",
            f"Playbook invalide : {str(exc.detail)[:250]}",
            "Corrigez le playbook, ses rôles ou les étiquettes de runner de l'étape.",
        ) from None
    inputs = drop_empty(resolve(coerce_inputs(node.get("inputs", {}), version.input_schema), ctx))
    try:
        jsonschema.validate(inputs, version.input_schema)
    except jsonschema.ValidationError as exc:
        raise AnsibleStepRefused(
            "INPUT_INVALID", f"Paramètres du playbook invalides — {explain_validation_error(exc)}"
        ) from None
    return AnsiblePreparation(version, inputs)
