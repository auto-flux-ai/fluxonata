"""Workflow de démonstration d'un parcours guidé : « Aide à la résolution réseau » (étapes Formulaire, ADR 0041).

Un utilisateur du catalogue décrit son problème (formulaire 1) ; le workflow mesure la liaison (étape technique, SIMULÉE : aucune machine n'est jointe),
puis pose une question différente selon le symptôme (formulaire 2a pour une lenteur, 2b pour une coupure ou un VPN), préremplie avec la mesure ; une
dernière étape formule la recommandation. Le retour en arrière et la reprise fonctionnent à chaque question.

Idempotent : relancé, il ne change ni les formulaires ni le workflow déjà publiés. `--workspace` et `--owner` (défaut : demo, alice)."""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from catalog.seed_helpers import layout, publish_workflow
from formbuilder import service as formservice
from formbuilder.models import Form
from tenancy.models import Workspace

FOLDER = "Démonstrations"
SLUG = "aide-resolution-reseau"


def _section(title: str, fields: list[dict]) -> dict:
    return {"version": 1, "sections": [{"id": "s1", "title": title, "fields": fields}]}


def _options(*pairs) -> list[dict]:
    return [{"value": v, "label": label} for v, label in pairs]


FORMS = {
    "diag-symptome": (
        "Diagnostic réseau : le problème",
        _section(
            "Décrivez le problème",
            [
                {
                    "key": "symptome",
                    "type": "radio",
                    "label": "Que constatez-vous ?",
                    "required": True,
                    "options": _options(
                        ("lenteur", "Le réseau est lent"),
                        ("coupure", "Je n'ai plus de connexion"),
                        ("vpn", "Le VPN ne se connecte pas"),
                    ),
                },
                {
                    "key": "hote",
                    "type": "text",
                    "label": "Nom ou adresse de la machine",
                    "required": True,
                    "placeholder": "srv-app-01",
                },
                {
                    "key": "site",
                    "type": "select",
                    "label": "Site",
                    "required": True,
                    "options": _options(("Paris", "Paris"), ("Lyon", "Lyon"), ("Nantes", "Nantes")),
                },
            ],
        ),
    ),
    "diag-lenteur": (
        "Diagnostic réseau : lenteur",
        _section(
            "Précisions sur la lenteur",
            [
                {
                    "key": "moment",
                    "type": "radio",
                    "label": "Quand la lenteur se produit-elle ?",
                    "required": True,
                    "options": _options(("journee", "Toute la journée"), ("pointe", "Aux heures de pointe")),
                },
                {
                    "key": "applications",
                    "type": "checkbox_list",
                    "label": "Applications touchées",
                    "options": _options(("messagerie", "Messagerie"), ("erp", "ERP"), ("visio", "Visioconférence")),
                },
                {"key": "note", "type": "textarea", "label": "Commentaire"},
            ],
        ),
    ),
    "diag-coupure": (
        "Diagnostic réseau : coupure ou VPN",
        _section(
            "Précisions sur la coupure",
            [
                {
                    "key": "equipement",
                    "type": "radio",
                    "label": "Qui est touché ?",
                    "required": True,
                    "options": _options(("poste", "Mon poste seulement"), ("site", "Plusieurs postes de mon site")),
                },
                {"key": "redemarre", "type": "checkbox", "label": "J'ai déjà redémarré mon poste"},
                {"key": "note", "type": "textarea", "label": "Commentaire"},
            ],
        ),
    ),
}

MESURE = """total = 0
for c in hote:
    total = total + ord(c)
if symptome == "coupure":
    perte_pct = 100
    latence_ms = 0
    verdict = "coupure"
elif symptome == "vpn":
    perte_pct = total % 12
    latence_ms = 80 + total % 90
    verdict = "degrade"
else:
    perte_pct = total % 6
    latence_ms = 120 + total % 400
    verdict = "degrade" if latence_ms > 200 else "ok"
details = f"{hote} ({site}) : latence {latence_ms} ms, perte {perte_pct} % (mesure simulée)"
"""

CONCLUSION = """if verdict == "ok":
    recommandation = "La liaison est correcte : le problème vient probablement de l'application. Ouvrez un ticket applicatif."
elif equipement == "site":
    recommandation = "Incident probable sur le site : un ticket réseau de priorité haute est conseillé."
elif equipement == "poste":
    recommandation = "Problème limité à votre poste : redémarrez-le, vérifiez le câble ou le Wi-Fi, puis contactez le support si cela persiste."
elif moment == "pointe":
    recommandation = "Saturation aux heures de pointe : signalez-le à l'équipe réseau pour un suivi de la charge."
else:
    recommandation = "Lenteur permanente : un contrôle de la liaison par l'équipe réseau est nécessaire."
"""


def _graph() -> dict:
    def ask(nid, name, title, form, intro, prefill):
        return {
            "id": nid,
            "type": "ask",
            "name": name,
            "title": title,
            "form": {"ref": {"form": form}},
            "intro": intro,
            "prefill": prefill,
        }

    nodes = [
        ask(
            "q1",
            "Décrire le problème",
            "Décrivez votre problème",
            "diag-symptome",
            "Quelques questions pour comprendre ce qui se passe.",
            {},
        ),
        {
            "id": "mesure",
            "type": "script",
            "name": "Mesurer la liaison",
            "language": "python",
            "timeout_seconds": 30,
            "description": "Mesure simulée de la latence et de la perte de paquets.",
            "bindings": {
                "symptome": "{{ steps.q1.output.answers.symptome }}",
                "hote": "{{ steps.q1.output.answers.hote }}",
                "site": "{{ steps.q1.output.answers.site }}",
            },
            "outputs": [
                {"name": "latence_ms", "type": "integer"},
                {"name": "perte_pct", "type": "integer"},
                {"name": "verdict", "type": "string"},
                {"name": "details", "type": "string"},
            ],
            "script": MESURE,
        },
        {
            "id": "lent",
            "type": "condition",
            "name": "Une lenteur ?",
            "expr": 'steps.q1.output.answers.symptome == "lenteur"',
        },
        ask(
            "q2a",
            "Précisions sur la lenteur",
            "Précisons la lenteur",
            "diag-lenteur",
            "Mesure effectuée : **{{ steps.mesure.output.details }}**.",
            {"note": "Mesure : {{ steps.mesure.output.details }}"},
        ),
        ask(
            "q2b",
            "Précisions sur la coupure",
            "Précisons la coupure",
            "diag-coupure",
            "Mesure effectuée : **{{ steps.mesure.output.details }}**.",
            {"note": "Mesure : {{ steps.mesure.output.details }}"},
        ),
        {
            "id": "conclusion",
            "type": "script",
            "name": "Formuler la recommandation",
            "language": "python",
            "timeout_seconds": 30,
            "bindings": {
                "verdict": "{{ steps.mesure.output.verdict }}",
                "moment": "{{ default(steps.q2a.output.answers.moment, '') }}",
                "equipement": "{{ default(steps.q2b.output.answers.equipement, '') }}",
            },
            "outputs": [{"name": "recommandation", "type": "string"}],
            "script": CONCLUSION,
        },
    ]
    edges = [
        {"from": "q1", "to": "mesure"},
        {"from": "mesure", "to": "lent"},
        {"from": "lent", "to": "q2a", "label": "true"},
        {"from": "lent", "to": "q2b", "label": "false"},
        {"from": "q2a", "to": "conclusion"},
        {"from": "q2b", "to": "conclusion"},
    ]
    layout(nodes, edges)
    return {
        "inputs": {"type": "object", "required": [], "properties": {}},
        "nodes": nodes,
        "edges": edges,
        "outputs": {
            "diagnostic": "{{ steps.mesure.output.details }}",
            "recommandation": "{{ steps.conclusion.output.recommandation }}",
        },
    }


class Command(BaseCommand):
    help = "Crée (sans rien écraser) le workflow de démonstration « Aide à la résolution réseau » : un parcours guidé avec étapes Formulaire."

    def add_arguments(self, parser):
        parser.add_argument("--workspace", default="demo")
        parser.add_argument("--owner", default="alice")

    def handle(self, *args, workspace, owner, **opts):
        ws = Workspace.objects.filter(slug=workspace).first()
        user = get_user_model().objects.filter(username=owner).first()
        if ws is None or user is None:
            raise CommandError(
                f"Espace « {workspace} » ou utilisateur « {owner} » introuvable (lancez d'abord seed_demo)."
            )
        for slug, (name, definition) in FORMS.items():
            form, _ = Form.objects.get_or_create(
                workspace=ws,
                slug=slug,
                defaults={"name": name, "owner": user, "draft_definition": definition, "folder": FOLDER},
            )
            if not form.versions.exists():
                formservice.publish(form, user, changelog="Version de démonstration")
        wf = publish_workflow(
            ws,
            user,
            SLUG,
            "Aide à la résolution réseau",
            FOLDER,
            "Parcours guidé : des questions, une mesure technique, puis une question adaptée au symptôme et une recommandation.",
            _graph(),
            in_catalog=True,
        )
        self.stdout.write(
            f"Workflow « {wf.name} » prêt dans l'espace « {ws.slug} » (catalogue : {'oui' if wf.in_catalog else 'non'})."
        )
