"""Publication d'un workflow vers un autre serveur (ADR 0042) : ce dont un workflow a besoin, et le paquet qui le transporte.

Le calcul part du graphe **figé** de la version publiée. Transportés : workflows (sous-workflows, boucles, workflow producteur d'une étape
Cache), actions (et leur compensation) et formulaires de la bibliothèque. Seulement **listés** : connexions (par nom), compétences IA et
rôles Ansible, qui doivent exister sur l'autre serveur (aucun secret ne voyage)."""

from collections import deque

from django.db import transaction

from formbuilder import service as formservice
from workflows.models import WorkflowVersion
from workflows.validation import LATEST, resolve_action_version, resolve_workflow_version

from . import service
from .models import Package, PackageVersion

MAX_ITEMS = 200
CALLERS = ("subworkflow", "foreach", "while")
CONNECTION_STEPS = ("http", "smtp", "sftp", "ssh", "ldap", "sql", "imap")


class DependencyError(ValueError):
    """Le workflow (ou l'une de ses dépendances) ne peut pas être publié tel quel : le message dit quoi corriger."""


def _form_ref(holder) -> dict | None:
    ref = holder.get("ref") if isinstance(holder, dict) else None
    if isinstance(ref, dict) and ref.get("form") and ref.get("version"):
        return {"slug": str(ref["form"]), "version": str(ref["version"])}
    return None


def _connection_names(n: dict) -> set[str]:
    names: set[str] = set()
    if n.get("type") in CONNECTION_STEPS and isinstance(n.get("connection"), str) and "{{" not in n["connection"]:
        names.add(n["connection"])
    for jump in n.get("jumps") or []:
        name = jump.get("connection") if isinstance(jump, dict) else jump
        if isinstance(name, str) and name:
            names.add(name)
    slots = n.get("connections")
    if isinstance(slots, dict):
        names.update(v for v in slots.values() if isinstance(v, str) and v)
    return names


def closure(workspace, slug: str, version: str | None = None) -> dict:
    """Tout ce qu'il faut publier avec `slug@version`.

    Rend `{workflows, actions, forms, needs: {connections, skills, roles}, warnings}` ; chaque élément transporté est `{slug, version}`
    à version exacte. Lève DependencyError si une dépendance n'existe pas (rien d'approximatif n'est publié)."""
    wf, root = resolve_workflow_version(workspace, slug, version)
    if wf is None or root is None:
        raise DependencyError(f"Le workflow « {slug} » n'a aucune version publiée à envoyer.")
    out: dict = {
        "workflows": [],
        "actions": [],
        "forms": [],
        "needs": {"connections": set(), "skills": set(), "roles": set()},
        "warnings": [],
    }
    seen: set[tuple[str, str]] = set()
    seen_actions: set[tuple[str, str]] = set()
    seen_forms: set[tuple[str, str]] = set()
    todo: deque[WorkflowVersion] = deque([root])

    def add_workflow(w_slug, wanted, why):
        w, v = resolve_workflow_version(workspace, w_slug, wanted)
        if w is None or v is None:
            raise DependencyError(f"{why} : le workflow « {w_slug} » n'existe pas ou n'a aucune version publiée.")
        if wanted in (None, "", LATEST):
            out["warnings"].append(
                f"{why} suit la dernière version de « {w_slug} » : la version {v.version} est envoyée, la production suivra la sienne ensuite."
            )
        todo.append(v)

    def add_action(a_slug, wanted, why):
        a, v = resolve_action_version(workspace, a_slug, wanted)
        if a is None or v is None:
            raise DependencyError(f"{why} : l'action « {a_slug} » (version {wanted or 'dernière'}) est introuvable.")
        if (a.slug, v.version) not in seen_actions:
            seen_actions.add((a.slug, v.version))
            out["actions"].append({"slug": a.slug, "version": v.version})

    def add_form(ref, why):
        try:
            form, v = formservice.resolve(workspace, {"form": ref["slug"], "version": ref["version"]})
        except formservice.FormRefError as exc:
            raise DependencyError(f"{why} : {exc}") from None
        if (form.slug, v.version) not in seen_forms:
            seen_forms.add((form.slug, v.version))
            out["forms"].append({"slug": form.slug, "version": v.version})

    while todo:
        wv = todo.popleft()
        key = (wv.workflow.slug, wv.version)
        if key in seen:
            continue
        seen.add(key)
        if len(seen) > MAX_ITEMS:
            raise DependencyError(f"Plus de {MAX_ITEMS} workflows dépendent de celui-ci : publication refusée.")
        out["workflows"].append({"slug": key[0], "version": key[1]})
        graph = wv.graph or {}
        where = f"« {key[0]} {key[1]} »"
        if ref := _form_ref(graph.get("input_form")):
            add_form(ref, f"Formulaire d'entrée de {where}")
        for n in graph.get("nodes") or []:
            t, step = n.get("type"), f"étape « {n.get('id')} » de {where}"
            if t == "action":
                add_action(n.get("action"), n.get("version"), step.capitalize())
                comp = n.get("compensation")
                if isinstance(comp, dict) and comp.get("action"):
                    add_action(comp["action"], comp.get("version"), f"Compensation de l'{step}")
            elif t in CALLERS and n.get("workflow"):
                add_workflow(n["workflow"], n.get("version"), step.capitalize())
            elif t == "cache" and n.get("workflow") and "{{" not in str(n["workflow"]):
                add_workflow(n["workflow"], None, f"Cache de l'{step}")
            elif t == "ask" and (ref := _form_ref(n.get("form"))):
                add_form(ref, step.capitalize())
            elif t == "ai" and n.get("skill"):
                out["needs"]["skills"].add(str(n["skill"]))
            elif t == "ansible":
                out["needs"]["roles"].update(
                    str(r.get("role")) for r in n.get("roles") or [] if isinstance(r, dict) and r.get("role")
                )
            out["needs"]["connections"].update(_connection_names(n))
        if len(out["actions"]) + len(out["forms"]) > MAX_ITEMS:
            raise DependencyError(f"Plus de {MAX_ITEMS} éléments à publier : publication refusée.")
    out["needs"] = {k: sorted(v) for k, v in out["needs"].items()}
    # la racine d'abord, puis ses dépendances : l'ordre d'affichage est celui que la personne attend
    out["root"] = {"slug": wf.slug, "version": root.version, "name": wf.name}
    return out


@transaction.atomic
def build_package(workspace, user, slug: str, version: str | None = None) -> tuple[PackageVersion, dict]:
    """Le paquet signé d'un workflow publié et de ses dépendances (une nouvelle version de paquet à chaque envoi)."""
    deps = closure(workspace, slug, version)
    root = deps["root"]
    pkg_slug = f"deploy-{root['slug']}"[:50]
    rank = (
        PackageVersion.objects.filter(package__workspace=workspace, package__slug=pkg_slug).count()
        if Package.objects.filter(workspace=workspace, slug=pkg_slug).exists()
        else 0
    )
    meta = {
        "name": f"Publication de {root['name']}"[:160],
        "slug": pkg_slug,
        "version": f"1.0.{rank + 1}",
        "description": f"{root['slug']} {root['version']} et ses dépendances ({len(deps['workflows'])} workflow(s), {len(deps['actions'])} action(s), {len(deps['forms'])} formulaire(s)).",
        "license": "Apache-2.0",
    }
    pv = service.export_package(
        workspace,
        user,
        meta=meta,
        actions=[dict(a) for a in deps["actions"]],
        workflows=[dict(w) for w in deps["workflows"]],
        forms=[dict(f) for f in deps["forms"]],
        sign=True,
    )
    return pv, deps
