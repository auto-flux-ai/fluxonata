"""Exemple des emplacements de source d'un contrôle personnalisé (ADR 0047), dans l'espace « vitrine » (données fictives).

Un contrôle « Interfaces réseau » (lignes répétées) déclare deux emplacements : « reseau » (liste avec recherche, lue à la frappe) et
« vlan » (liste déroulante, lue une fois selon le site). Un formulaire le relie à DEUX connexions distinctes (`vcenter-demo`,
`netbox-demo`), toutes deux dirigées vers scripts/demo-api.py (lancé par scripts/dev-up.sh) ; un workflow l'utilise comme formulaire d'entrée.

Idempotent : ce qui existe n'est pas modifié (un contrôle ou un formulaire déjà publié reste tel quel). Les jetons sont tirés au hasard, gardés
dans le coffre, jamais écrits ici."""

import copy
import secrets

from django.core.management.base import BaseCommand, CommandError

from catalog.seed_helpers import layout, publish_workflow
from formbuilder import service as formservice
from formbuilder.models import Control, ControlVersion, Form
from tenancy.models import Workspace
from triggers import formcontrols, formengine
from vault.models import Connection, Secret
from workflows.validation import validate

SLUG = "vitrine"
CONTROL = "interfaces-reseau"
FORM = "machine-virtuelle"
WORKFLOW = "creer-machine-virtuelle"
FOLDER = "Exploitation/Emplacements"
CONNECTIONS = {
    "vcenter-demo": "Hyperviseur fictif (réseaux, recherche à la frappe)",
    "netbox-demo": "Référentiel réseau fictif (VLAN par site)",
    "crm-demo": "Annuaire de clients fictif (un identifiant retrouvé d'après un nom)",
}

SPEC = {
    "version": 1,
    "mode": "repeat",
    "row_label": "Interface",
    "add_label": "Ajouter une interface",
    "min": 1,
    "max": 10,
    "slots": {"reseau": {"label": "Réseau (hyperviseur)"}, "vlan": {"label": "VLAN (référentiel réseau)"}},
    "parts": [
        {
            "key": "nom",
            "label": "Nom de l'interface",
            "type": "text",
            "required": True,
            "layout": {"row": 1, "col": 1, "span": 4},
        },
        {
            "key": "reseau",
            "label": "Réseau",
            "type": "combobox",
            "required": True,
            "options_from": "reseau",
            "placeholder": "Tapez pour chercher (ex. prod, dmz)…",
            "layout": {"row": 1, "col": 5, "span": 4},
        },
        {
            "key": "vlan",
            "label": "VLAN",
            "type": "select",
            "options_from": "vlan",
            "layout": {"row": 1, "col": 9, "span": 4},
        },
    ],
}


# contrôle imbriqué : une « carte réseau » a ses deux emplacements (r, v), branchés sur ceux de la machine qui la contient (reseau, vlan)
CARD = {
    "version": 1,
    "mode": "group",
    "slots": {"r": {"label": "Réseau"}, "v": {"label": "VLAN"}},
    "parts": [
        {
            "key": "reseau",
            "label": "Réseau",
            "type": "combobox",
            "options_from": "r",
            "placeholder": "Tapez pour chercher…",
            "layout": {"row": 1, "col": 1, "span": 6},
        },
        {
            "key": "vlan",
            "label": "VLAN",
            "type": "select",
            "options_from": "v",
            "layout": {"row": 1, "col": 7, "span": 6},
        },
    ],
}
MACHINES = {
    "version": 1,
    "mode": "repeat",
    "row_label": "Machine",
    "add_label": "Ajouter une machine",
    "slots": {"reseau": {"label": "Réseau (hyperviseur)"}, "vlan": {"label": "VLAN (référentiel réseau)"}},
    "parts": [
        {
            "key": "nom",
            "label": "Nom de la machine",
            "type": "text",
            "required": True,
            "layout": {"row": 1, "col": 1, "span": 12},
        },
        {
            "key": "carte",
            "label": "Carte réseau",
            "type": "custom",
            "layout": {"row": 2, "col": 1, "span": 12},
            "slot_map": {"r": "reseau", "v": "vlan"},
            "control": {
                "ref": "carte-reseau",
                "version": "1.0.0",
                "name": "Carte réseau",
                "icon": "link",
                "spec": CARD,
            },
        },
    ],
}
NESTED_FORM = "parc-de-machines"
VALUE_FORM = "fiche-client"
FICHE = {
    "version": 1,
    "mode": "group",
    "slots": {
        "nom_client": {"label": "Nom du client", "kind": "value"},
        "id_client": {"label": "Identifiant du client", "kind": "value"},
    },
    "parts": [
        {
            "key": "nom",
            "label": "Nom (repris du formulaire)",
            "type": "text",
            "value_from": "nom_client",
            "layout": {"row": 1, "col": 1, "span": 6},
        },
        {
            "key": "ident",
            "label": "Identifiant (retrouvé par un appel)",
            "type": "text",
            "value_from": "id_client",
            "layout": {"row": 1, "col": 7, "span": 6},
        },
        {"key": "note", "label": "Remarque", "type": "textarea", "layout": {"row": 2, "col": 1, "span": 12}},
    ],
}


def value_definition() -> dict:
    """Le champ « client » alimente la fiche : son nom est repris tel quel, son identifiant est retrouvé par un appel (un seul résultat attendu)."""
    return {
        "version": 1,
        "sections": [
            {
                "id": "s1",
                "title": "Fiche client",
                "description": "Tapez « acme » : l'identifiant est retrouvé et verrouillé. Tapez « g » : plusieurs résultats, rien n'est rempli et le formulaire est bloqué.",
                "fields": [
                    {
                        "key": "client",
                        "type": "text",
                        "label": "Client",
                        "required": True,
                        "layout": {"row": 1, "col": 1, "span": 6},
                    },
                    {
                        "key": "fiche",
                        "type": "custom",
                        "label": "Fiche",
                        "layout": {"row": 2, "col": 1, "span": 12},
                        "control": {
                            "ref": "fiche-client",
                            "version": "1.0.0",
                            "name": "Fiche client",
                            "icon": "custom",
                            "spec": copy.deepcopy(FICHE),
                        },
                        "sources": {
                            "nom_client": {"field": "client"},
                            "id_client": {
                                "connection": "crm-demo",
                                "path": "/clients/{client}",
                                "params": ["client"],
                                "items_path": "results",
                                "value_path": "id",
                                "label_path": "name",
                                "locked": True,
                            },
                        },
                    },
                ],
            }
        ],
    }


def nested_definition() -> dict:
    """Le formulaire ne relie que les emplacements du contrôle de premier niveau : l'imbriqué passe par eux."""
    return {
        "version": 1,
        "sections": [
            {
                "id": "s1",
                "title": "Parc de machines",
                "description": "Chaque machine contient une « carte réseau » : un contrôle imbriqué dont les listes sont alimentées par le contrôle parent.",
                "fields": [
                    {
                        "key": "site",
                        "type": "select",
                        "label": "Site",
                        "required": True,
                        "options": [{"value": "paris", "label": "Paris"}, {"value": "lyon", "label": "Lyon"}],
                        "layout": {"row": 1, "col": 1, "span": 4},
                    },
                    {
                        "key": "machines",
                        "type": "custom",
                        "label": "Machines",
                        "layout": {"row": 2, "col": 1, "span": 12},
                        "control": {
                            "ref": "machines-reseau",
                            "version": "1.0.0",
                            "name": "Machines et cartes réseau",
                            "icon": "custom",
                            "spec": copy.deepcopy(MACHINES),
                        },
                        "sources": {
                            "reseau": {
                                "connection": "vcenter-demo",
                                "path": "/reseaux?q={q}",
                                "params": ["q"],
                                "items_path": "data.rows",
                                "value_path": "id",
                                "label_path": "name",
                            },
                            "vlan": {
                                "connection": "netbox-demo",
                                "path": "/vlans?site={site}",
                                "params": ["site"],
                                "items_path": "results",
                                "value_path": "id",
                                "label_path": "name",
                            },
                        },
                    },
                ],
            }
        ],
    }


def definition() -> dict:
    return {
        "version": 1,
        "sections": [
            {
                "id": "s1",
                "title": "Machine virtuelle",
                "description": "Choisissez le site (il filtre les VLAN), puis ajoutez les interfaces : tapez dans « Réseau » pour chercher parmi 150 réseaux.",
                "fields": [
                    {
                        "key": "site",
                        "type": "select",
                        "label": "Site",
                        "required": True,
                        "options": [{"value": "paris", "label": "Paris"}, {"value": "lyon", "label": "Lyon"}],
                        "layout": {"row": 1, "col": 1, "span": 4},
                    },
                    {
                        "key": "interfaces",
                        "type": "custom",
                        "label": "Interfaces réseau",
                        "required": True,
                        "layout": {"row": 2, "col": 1, "span": 12},
                        "control": {
                            "ref": CONTROL,
                            "version": "1.0.0",
                            "name": "Interfaces réseau",
                            "icon": "custom",
                            "spec": copy.deepcopy(SPEC),
                        },
                        "sources": {
                            "reseau": {
                                "connection": "vcenter-demo",
                                "path": "/reseaux?q={q}",
                                "params": ["q"],
                                "items_path": "data.rows",
                                "value_path": "id",
                                "label_path": "name",
                            },
                            "vlan": {
                                "connection": "netbox-demo",
                                "path": "/vlans?site={site}",
                                "params": ["site"],
                                "items_path": "results",
                                "value_path": "id",
                                "label_path": "name",
                            },
                        },
                    },
                ],
            }
        ],
    }


def graph() -> dict:
    node = {
        "id": "resume",
        "type": "script",
        "name": "Résumer la demande",
        "language": "python",
        "script": 'lignes = [f"{i["nom"]} : {i["reseau"]} / {i.get("vlan", "sans VLAN")}" for i in interfaces]\n'
        'resume = f"Machine à créer sur {site} (simulation) : " + " ; ".join(lignes)',
        "bindings": {"site": "{{ inputs.site }}", "interfaces": "{{ inputs.interfaces }}"},
        "outputs": [{"name": "resume", "type": "string"}],
        "timeout_seconds": 30,
    }
    nodes = [node]
    layout(nodes, [])
    return {
        "inputs": {
            "type": "object",
            "required": ["site", "interfaces"],
            "properties": {
                "site": {"type": "string", "title": "Site"},
                "interfaces": {"type": "array", "title": "Interfaces réseau"},
            },
        },
        "input_form": {"ref": {"form": FORM, "version": None}},
        "nodes": nodes,
        "edges": [],
        "outputs": {"resume": "{{ steps.resume.output.resume }}"},
    }


NESTED_CONTROLS = (
    (
        "carte-reseau",
        "Carte réseau",
        CARD,
        "Contrôle réutilisable à deux emplacements (réseau, VLAN) : placé dans un autre contrôle, il les branche sur ceux de son parent.",
    ),
    (
        "machines-reseau",
        "Machines et cartes réseau",
        MACHINES,
        "Lignes de machines, chacune avec une carte réseau (contrôle imbriqué) : les listes de la carte viennent des emplacements de ce contrôle.",
    ),
    (
        "fiche-client",
        "Fiche client",
        FICHE,
        "Deux emplacements qui donnent une valeur : le nom repris d'un champ du formulaire, l'identifiant retrouvé par un appel (verrouillé).",
    ),
)


def ensure_control(ws, owner, slug: str, name: str, spec: dict, description: str) -> None:
    """Crée le contrôle et sa version 1.0.0 s'ils n'existent pas (idempotent)."""
    control, _ = Control.objects.get_or_create(
        workspace=ws,
        slug=slug,
        defaults={
            "name": name,
            "description": description,
            "folder": FOLDER,
            "owner": owner,
            "draft_spec": copy.deepcopy(spec),
            "tags": ["emplacements", "démo"],
        },
    )
    if not control.versions.exists():
        ControlVersion.objects.create(
            control=control,
            version="1.0.0",
            name=control.name,
            icon=control.icon,
            spec=copy.deepcopy(control.draft_spec),
            digest=formservice.digest(control.draft_spec),
            changelog="Exemple des emplacements d'un contrôle imbriqué",
            created_by=owner,
        )


class Command(BaseCommand):
    help = "Crée, dans l'espace « vitrine », l'exemple des emplacements de source (données fictives, idempotent)."

    def add_arguments(self, parser):
        parser.add_argument("--url", default="http://127.0.0.1:8765", help="adresse de scripts/demo-api.py")

    def handle(self, *args, url, **opts):
        ws = Workspace.objects.filter(slug=SLUG, archived_at__isnull=True).first()
        if ws is None:
            raise CommandError("L'espace « vitrine » n'existe pas : lancez d'abord manage.py seed_showcase.")
        owner = ws.memberships.filter(user__username="alice").first()
        owner = owner.user if owner else None
        if owner is None:
            raise CommandError("Le compte « alice » (concepteur) est absent de l'espace « vitrine ».")
        for name, label in CONNECTIONS.items():
            secret = Secret.objects.filter(workspace=ws, name=f"{name}-jeton").first()
            if secret is None:
                secret = Secret(workspace=ws, name=f"{name}-jeton")
                secret.set_value(secrets.token_urlsafe(24))
                secret.save()
            Connection.objects.update_or_create(
                workspace=ws,
                name=name,
                defaults={
                    "label": label,
                    "kind": Connection.Kind.HTTP_BEARER,
                    "config": {"base_url": url.rstrip("/")},
                    "secret": secret,
                },
            )
        problems = (
            formcontrols.check_spec(SPEC)
            or formcontrols.check_spec(MACHINES)
            or formengine.check_definition(definition())
            or formcontrols.check_spec(FICHE)
            or formengine.check_definition(nested_definition())
            or formengine.check_definition(value_definition())
        )
        if problems:
            raise CommandError(f"Exemple invalide : {problems}")
        control, _ = Control.objects.get_or_create(
            workspace=ws,
            slug=CONTROL,
            defaults={
                "name": "Interfaces réseau",
                "description": "Lignes répétées : nom, réseau (liste avec recherche lue à la frappe) et VLAN (lu selon le site). Les deux listes viennent d'emplacements que le formulaire relie à ses propres connexions.",
                "folder": FOLDER,
                "owner": owner,
                "draft_spec": copy.deepcopy(SPEC),
                "tags": ["emplacements", "démo"],
            },
        )
        if not control.versions.exists():
            ControlVersion.objects.create(
                control=control,
                version="1.0.0",
                name=control.name,
                icon=control.icon,
                spec=copy.deepcopy(control.draft_spec),
                digest=formservice.digest(control.draft_spec),
                changelog="Exemple des emplacements de source",
                created_by=owner,
            )
        for slug, name, spec, desc in NESTED_CONTROLS:
            ensure_control(ws, owner, slug, name, spec, desc)
        Form.objects.get_or_create(
            workspace=ws,
            slug=NESTED_FORM,
            defaults={
                "name": "Parc de machines (contrôle imbriqué)",
                "description": "Un contrôle dans un contrôle : la carte réseau de chaque machine reçoit ses listes de la machine.",
                "folder": FOLDER,
                "owner": owner,
                "draft_definition": nested_definition(),
                "tags": ["emplacements", "démo"],
            },
        )
        Form.objects.get_or_create(
            workspace=ws,
            slug=VALUE_FORM,
            defaults={
                "name": "Fiche client (valeurs d'emplacement)",
                "description": "Un champ du formulaire et un appel à un service remplissent deux champs du contrôle, l'un modifiable, l'autre verrouillé.",
                "folder": FOLDER,
                "owner": owner,
                "draft_definition": value_definition(),
                "tags": ["emplacements", "démo"],
            },
        )
        form, _ = Form.objects.get_or_create(
            workspace=ws,
            slug=FORM,
            defaults={
                "name": "Machine virtuelle (interfaces réseau)",
                "description": "Un site, puis des interfaces : le réseau se cherche à la frappe, le VLAN dépend du site. Deux connexions différentes.",
                "folder": FOLDER,
                "owner": owner,
                "draft_definition": definition(),
                "tags": ["emplacements", "listes dynamiques", "démo"],
            },
        )
        if not form.versions.exists():
            formservice.publish(form, owner, changelog="Exemple des emplacements de source")
        g = graph()
        errors = [i for i in validate(g, ws, WORKFLOW) if i["level"] == "error"]
        if errors:
            raise CommandError("Workflow invalide : " + " | ".join(i["message"] for i in errors))
        publish_workflow(
            ws,
            owner,
            WORKFLOW,
            "Créer une machine virtuelle",
            FOLDER,
            "Exemple : le formulaire d'entrée lit deux services (réseaux à la frappe, VLAN selon le site) par deux connexions.",
            g,
            "Exemple des emplacements de source",
            in_catalog=True,
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"Exemple prêt dans « {SLUG} » : contrôle « {CONTROL} », formulaire « {FORM} », workflow « {WORKFLOW} ». "
                "Connexions fictives : vcenter-demo et netbox-demo (scripts/demo-api.py, lancé par dev-up.sh)."
            )
        )
