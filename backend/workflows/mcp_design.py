"""MCP de CONCEPTION (ADR 0025) : un assistant externe LIT ce que l'espace contient, pour construire dedans.

Même protocole que `mcp.py` (JSON-RPC sur HTTP, jeton Bearer), adresse distincte : `/api/v1/workspaces/<espace>/mcp/design/`.
Cette première série d'outils est en LECTURE SEULE : chercher des actions, skills, formulaires, workflows et connexions, pour que l'assistant
vérifie ce qui existe avant d'en proposer. Aucun outil ne lance, ne publie ni ne modifie.

Règles tenues ici, jamais déléguées au client :
- les droits sont ceux de la personne (rôle, portées du jeton, dossiers privés) : mêmes contrôles que l'API ;
- jamais de secret : une connexion ne sort que par son nom, son libellé et son type (ni paramètres, ni identifiants) ;
- chaque appel est audité avec le nom du client annoncé, pour distinguer un assistant externe de l'interface."""

import importlib
import inspect
import json

from django.conf import settings
from django.http import Http404
from rest_framework.exceptions import APIException, PermissionDenied

from audit.models import record
from runs import ssh_node
from tenancy.permissions import has_perm

from . import access
from . import mcp_design_view as view
from .mcp import McpServerView
from .mcp_design_common import (
    FIELDS,
    LIMIT,
    LISTING,
    QUERY,
    SLUG,
    _clip,
    _err,
    _match,
    _ok,
    _project,
    _spec,
    _text,
    listing,
)
from .mcp_design_common import MAX_LIMIT as MAX_LIMIT  # noqa: PLC0414 - réexporté : les tests et mcp_design_write le lisent ici
from .mcp_design_guide import TOPICS
from .models import Workflow

DESIGN_SCOPES = {"view", "edit"}  # jamais « run » ni « publish » (ADR 0025)
MAX_SOURCE = 20_000  # caractères de code renvoyés pour une action


# --- actions ---------------------------------------------------------------------------------------------------------------
def _action_row(a, with_schemas=True, usage=None) -> dict:
    v = a.latest_version()
    row = {
        "slug": a.slug,
        "name": a.name,
        "description": a.description,
        "domain": a.domain,
        "folder": a.folder,
        "tags": a.tags,
        "status": a.status,  # « proposed » : une proposition d'assistant, pas encore utilisable
        "version": v.version if v else None,
    }
    if usage is not None:
        # l'action est-elle réellement réutilisée ? (brouillons et dernières versions publiées des workflows visibles)
        row["used_by"] = usage.get(a.slug, {"workflows": 0, "steps": 0})
    if v and with_schemas:
        row |= {
            "runtime": v.runtime,
            "side_effects": v.side_effects,
            "idempotent": v.idempotent,
            "input_schema": v.input_schema,
            "output_schema": v.output_schema,
        }
    return row


def _visible_actions(ws, user):
    from catalog.models import Action

    qs = Action.objects.filter(workspace=ws).exclude(slug__startswith="__").prefetch_related("versions")
    if not has_perm(user, ws, "edit"):  # comme l'API : les propositions ne sont vues que par qui peut modifier
        qs = qs.exclude(status="proposed")
    return qs


def search_actions(request, ws, args):
    q, domain = _text(args), _text(args, "domain")
    usage = _usage(request, ws)
    rows = [
        _action_row(a, usage=usage)
        for a in _visible_actions(ws, request.user)
        if _match(q, a.name, a.slug, a.description, a.domain, " ".join(a.tags or []))
        and (not domain or a.domain.lower() == domain)
    ]
    return _ok(listing(rows, args))


def get_action(request, ws, args):
    a = _visible_actions(ws, request.user).filter(slug=str(args.get("slug", ""))).first()
    if a is None:
        raise Http404()
    v = a.latest_version()
    out = _action_row(a, usage=_usage(request, ws))
    if v:
        source, cut = _clip(v.source, MAX_SOURCE)
        out |= {
            "entrypoint": v.entrypoint,
            "source": source,
            "source_truncated": cut,
            "network_policy": v.network_policy,
            "limits": v.limits,
            "examples": v.examples,
            "connection_slots": [
                s.get("slot") for s in (v.secrets_required or []) if isinstance(s, dict)
            ],  # noms des emplacements, jamais de valeur
        }
    return _ok(out)


def _usage(request, ws) -> dict:
    from .mcp_design_hints import action_usage

    return action_usage(_workflows(request, ws))


# --- skills IA -------------------------------------------------------------------------------------------------------------
def _visible_skills(ws, user):
    from ai.models import AiSkill

    qs = AiSkill.objects.filter(workspace=ws).prefetch_related("versions")
    if not has_perm(user, ws, "edit"):
        qs = qs.exclude(status="proposed")
    return qs


def _skill_row(s) -> dict:
    v = s.latest_version()
    return {
        "slug": s.slug,
        "name": s.name,
        "description": s.description,
        "folder": s.folder,
        "tags": s.tags,
        "status": s.status,
        "version": v.version if v else None,
        "input_schema": v.input_schema if v else None,
        "output_schema": v.output_schema if v else None,
    }


def list_skills(request, ws, args):
    q = _text(args)
    rows = [
        _skill_row(s)
        for s in _visible_skills(ws, request.user)
        if _match(q, s.name, s.slug, s.description, " ".join(s.tags or []))
    ]
    return _ok(listing(rows, args))


def get_skill(request, ws, args):
    s = _visible_skills(ws, request.user).filter(slug=str(args.get("slug", ""))).first()
    if s is None:
        raise Http404()
    out, v = _skill_row(s), s.latest_version()
    if v:
        out |= {"instructions": v.instructions, "default_provider": v.default_provider}
    return _ok(out)


# --- formulaires (dossiers privés respectés) -------------------------------------------------------------------------------
def _forms(request, ws):
    from formbuilder.models import Form

    return access.visible(Form.objects.filter(workspace=ws).prefetch_related("versions"), request.user, ws)


def _form_row(f) -> dict:
    v = f.latest_version()
    return {
        "slug": f.slug,
        "name": f.name,
        "description": f.description,
        "folder": f.folder,
        "tags": f.tags,
        "is_template": f.is_template,
        "version": v.version if v else None,
        "fields": sum(len(s.get("fields", [])) for s in (f.draft_definition or {}).get("sections", [])),
    }


def list_forms(request, ws, args):
    q = _text(args)
    rows = [
        _form_row(f) for f in _forms(request, ws) if _match(q, f.name, f.slug, f.description, " ".join(f.tags or []))
    ]
    return _ok(listing(rows, args))


def get_form(request, ws, args):
    f = _forms(request, ws).filter(slug=str(args.get("slug", ""))).first()
    if f is None:
        raise Http404()
    return _ok(_form_row(f) | {"draft_revision": f.draft_revision, "definition": f.draft_definition})


# --- workflows (dossiers privés respectés) ---------------------------------------------------------------------------------
def _workflows(request, ws):
    return access.visible(
        Workflow.objects.filter(workspace=ws, deprecated=False).prefetch_related("versions"), request.user, ws
    )


def _workflow_row(w) -> dict:
    v = w.latest_version()
    return {
        # publication automatique du résultat dans le cache : un réglage HUMAIN (Résumé du workflow), lisible ici, jamais modifiable par un assistant
        "cache": {"key": w.cache_key, "ttl_seconds": w.cache_ttl_seconds, "sensitive": w.cache_sensitive}
        if w.cache_key
        else None,
        "slug": w.slug,
        "name": w.name,
        "description": w.description,
        "folder": w.folder,
        "tags": w.tags,
        "version": v.version if v else None,  # None : jamais publié
        "in_catalog": w.in_catalog,
        "mcp_exposed": w.mcp_exposed,
    }


def list_workflows(request, ws, args):
    q = _text(args)
    rows = [
        _workflow_row(w)
        for w in _workflows(request, ws)
        if _match(q, w.name, w.slug, w.description, " ".join(w.tags or []))
    ]
    return _ok(listing(rows, args))


def _slice(graph, ids: list):
    """Seulement certaines étapes d'un graphe (et les arêtes qui les touchent) : lire un maillon d'un grand workflow sans le recevoir en entier."""
    if not isinstance(graph, dict):
        return graph
    keep = set(ids)
    nodes = [n for n in graph.get("nodes", []) if isinstance(n, dict) and n.get("id") in keep]
    found = {n["id"] for n in nodes}
    edges = [
        e for e in graph.get("edges", []) if isinstance(e, dict) and (e.get("from") in found or e.get("to") in found)
    ]
    return {"nodes": nodes, "edges": edges, **({"unknown_nodes": sorted(keep - found)} if keep - found else {})}


PIN_TYPES = ("subworkflow", "foreach", "while")


def _pins(graph) -> dict:
    """étape -> « workflow@version » pour les étapes qui en appellent un autre."""
    return {
        n["id"]: f"{n.get('workflow')}@{n.get('version') or 'latest'}"
        for n in (graph or {}).get("nodes", [])
        if isinstance(n, dict) and n.get("type") in PIN_TYPES and n.get("workflow") and n.get("id")
    }


def get_pins(request, ws, args):
    """Les versions de workflows appelées par un orchestrateur, brouillon et dernière version publiée, en quelques lignes : vérifier un repinnage sans lire le graphe."""
    w = _workflows(request, ws).filter(slug=str(args.get("slug", ""))).first()
    if w is None:
        raise Http404()
    v = w.latest_version()
    draft, published = _pins(w.draft_graph), _pins(v.graph) if v else {}
    return _ok(
        {
            "slug": w.slug,
            "draft_revision": w.draft_revision,
            "published_version": v.version if v else None,
            "draft": draft,
            "published": published,
            "differs": sorted(k for k in set(draft) | set(published) if draft.get(k) != published.get(k)),
        }
    )


def _version_graph(w, ws, ref: str):
    """Le graphe d'une version publiée (« 1.2.0 »), ou le brouillon (« draft », ses références figées comme à la publication)."""
    from rest_framework import serializers

    from .validation import pin_graph

    if ref == "draft":
        try:
            return ssh_node.redact_graph(pin_graph(w.draft_graph or {}, ws))
        except Exception:  # noqa: BLE001  (une référence introuvable : le brouillon tel quel)
            return ssh_node.redact_graph(w.draft_graph or {})
    v = w.versions.filter(version=ref).first()
    if v is None:
        known = ", ".join(w.versions.order_by("-created_at").values_list("version", flat=True)[:10]) or "aucune"
        raise serializers.ValidationError(
            {
                "version": f"« {ref} » n'existe pas pour {w.slug} (dernières versions : {known}) ; `draft` désigne le brouillon."
            }
        )
    return ssh_node.redact_graph(v.graph)


def diff_workflow(request, ws, args):
    """Ce qui change entre deux versions publiées, ou entre une version et le brouillon : étapes ajoutées, retirées, modifiées (champs, ancienne et nouvelle
    valeur), arêtes, entrées, sorties, variables et références figées. Rien de ce qui est identique n'est répété."""
    from rest_framework import serializers

    from .diffing import compact, diff_graphs

    w = _workflows(request, ws).filter(slug=str(args.get("slug", ""))).first()
    if w is None:
        raise Http404()
    latest = w.latest_version()
    de, vers = args.get("de"), args.get("vers") or "draft"
    if not isinstance(vers, str) or len(vers) > 40 or (de is not None and (not isinstance(de, str) or len(de) > 40)):
        raise serializers.ValidationError({"de": "Une version publiée (« 1.2.0 ») ou « draft »."})
    if de is None:
        if latest is None:
            raise serializers.ValidationError({"de": "Aucune version publiée : indiquez `de` (« draft »)."})
        de = latest.version
    result = diff_graphs(_version_graph(w, ws, de), _version_graph(w, ws, vers))
    if args.get("compact") is True:
        result = compact(result)
    return _ok({"slug": w.slug, "de": de, "vers": vers, "draft_revision": w.draft_revision} | result)


def get_workflow(request, ws, args):
    w = _workflows(request, ws).filter(slug=str(args.get("slug", ""))).first()
    if w is None:
        raise Http404()
    v = w.latest_version()
    parts_allowed = ("draft", "published", "schema", "diff", "meta", "outline", "all")
    part = (
        args.get("part") if args.get("part") in parts_allowed else "draft"
    )  # le brouillon seul : la version publiée se demande
    keep = ("slug", "draft_revision")
    if (
        part == "diff"
    ):  # ce que le brouillon change par rapport à la dernière version publiée : de quoi relire sans recevoir les deux graphes
        from .diffing import diff_graphs
        from .validation import pin_graph

        try:  # la version publiée a ses références figées : on fige celles du brouillon de la même façon, sinon tout paraît changé
            draft = pin_graph(w.draft_graph or {}, ws)
        except Exception:  # noqa: BLE001  (une référence introuvable : on compare le brouillon tel quel)
            draft = w.draft_graph or {}
        base = ssh_node.redact_graph(v.graph) if v else {}
        return _ok(
            _project(
                _workflow_row(w)
                | {"draft_revision": w.draft_revision, "compared_to": v.version if v else None}
                | {"diff": diff_graphs(base, ssh_node.redact_graph(draft))},
                args.get("fields"),
                keep,
            )
        )
    ids = [i for i in args.get("nodes", []) if isinstance(i, str)][:50] if isinstance(args.get("nodes"), list) else []
    node_fields = (
        args.get("fields") if ids and isinstance(args.get("fields"), list) else None
    )  # avec `nodes`, `fields` désigne des champs d'étape
    as_lines = args.get("script_format") == "lines"

    def graph(read):
        value = read()
        if ids:
            value = view.slice_nodes(value, ids, node_fields, args.get("lines"))
        return view.scripts_as_lines(value) if as_lines else value

    parts = {
        "draft_graph": (
            "draft",
            lambda: graph(lambda: ssh_node.redact_graph(w.draft_graph)),
        ),  # sensitive SSH texts are never shown to an assistant
        "published_graph": ("published", lambda: graph(lambda: ssh_node.redact_graph(v.graph) if v else None)),
        "input_schema": ("schema", lambda: v.input_schema if v else (w.draft_graph or {}).get("inputs")),
    }
    body = _workflow_row(w) | {"draft_revision": w.draft_revision}
    if part == "meta":  # ni graphe ni schéma : l'identité, la révision, la version et le nombre d'étapes
        body["nodes_count"] = len((w.draft_graph or {}).get("nodes", []))
    elif (
        part == "outline"
    ):  # le plan : étapes (type, nom, version appelée, taille du script, entrées liées) et arêtes, sans aucun corps
        body = {"slug": w.slug, "version": v.version if v else None, "draft_revision": w.draft_revision}
        body["outline"] = view.outline(ssh_node.redact_graph(w.draft_graph))
    else:
        body |= {key: read() for key, (name, read) in parts.items() if part in ("all", name)}
    return _ok(_project(body, None if node_fields is not None else args.get("fields"), keep))


# --- guide de conception ---------------------------------------------------------------------------------------------------
def get_authoring_guide(request, ws, args):
    from .mcp_design_guide import guide

    return _ok(guide(str(args.get("topic", "index")), ws))


# --- connexions : noms et types seulement ----------------------------------------------------------------------------------
def _base_path(url) -> str:
    """Le chemin de l'adresse de base d'une connexion HTTP (« /api », « / ») : de quoi composer un `path` correct. Jamais l'hôte, le port,
    un identifiant ni un paramètre : une adresse interne ne sort pas vers l'assistant."""
    from urllib.parse import urlsplit

    try:
        return urlsplit(str(url or "")).path.rstrip("/") or "/"
    except ValueError:
        return "/"


def _http_hint(c) -> dict:
    cfg = c.config or {}
    if c.kind not in ("http_none", "http_bearer", "api_key", "basic", "oauth2_client", "oauth2_code", "aws_sigv4"):
        return {}
    hint: dict = {"base_path": _base_path(cfg.get("base_url"))}
    if c.kind == "http_none":
        hint["sends"] = "rien (service public : aucun jeton ni clé)"
    elif c.kind == "http_bearer":
        hint["sends"] = "Authorization: Bearer <secret>"
    elif c.kind == "api_key":  # le nom de l'en-tête et le préfixe ne sont pas le secret
        where = cfg.get("in", "header")
        name = str(cfg.get("name") or "X-API-Key")
        hint["sends"] = (
            f"paramètre de requête {name}=<secret>" if where == "query" else f"{name}: {cfg.get('prefix', '')}<secret>"
        )
    return hint


def list_connections(request, ws, args):
    from vault.models import Connection

    q = _text(args)
    rows = [
        {
            "name": c.name,
            "label": c.label,
            "kind": c.kind,
            # ni `config`, ni secret, ni identifiant ; seul fait ajouté (SSH) : une connexion sans hôte est une identité dont l'étape doit nommer l'hôte
            **({"host_required": not (c.config or {}).get("host")} if c.kind == "ssh" else {}),
            **_http_hint(
                c
            ),  # services HTTP : chemin de l'adresse de base (jamais l'hôte) et façon dont le secret est envoyé
        }
        for c in Connection.objects.filter(workspace=ws).order_by("name", "id")
        if _match(q, c.name, c.label, c.kind)
    ]
    return _ok(listing(rows, args))


def list_approval_groups(request, ws, args):
    """Les groupes qu'une étape d'approbation peut désigner : nom, description et NOMBRE de personnes qui peuvent approuver (jamais leurs noms)."""
    from tenancy import approval_groups
    from tenancy.models import UserGroup

    q = _text(args)
    rows = [
        {"name": g.name, "description": g.description, "approvers": len(approval_groups.eligible_usernames(g))}
        for g in UserGroup.objects.filter(workspace=ws).order_by("name")
        if _match(q, g.name, g.description)
    ]
    return _ok(listing(rows, args))


# --- cache nommé : ce qui existe, jamais les valeurs ---------------------------------------------------------------------
def list_caches(request, ws, args):
    from runs.models import CacheEntry
    from tenancy.permissions import EDIT, get_workspace

    get_workspace(request.user, ws.slug, EDIT)  # comme l'API : réservé aux personnes qui conçoivent
    q = _text(args)
    producers = {w.cache_key: w.slug for w in Workflow.objects.filter(workspace=ws).exclude(cache_key="")}
    rows = [
        {
            "key": e.key,
            "environment": e.environment.kind,
            "version": e.version,
            "size_bytes": e.size_bytes,
            "updated_at": e.updated_at.isoformat(),
            "expires_at": e.expires_at.isoformat() if e.expires_at else None,
            "sensitive": e.sensitive,  # la valeur elle-même n'est JAMAIS renvoyée à un assistant
            "producer": producers.get(e.key),
        }
        for e in access.only_token_environments(
            CacheEntry.objects.filter(workspace=ws).select_related("environment").order_by("key", "id"), request.user
        )
        if _match(q, e.key, producers.get(e.key) or "")
    ]
    return _ok(listing(rows, args))


# --- déclencheurs : ce qui existe, sans adresse, jeton ni valeur --------------------------------------------------------
def _trigger_rows(request, ws) -> list[dict]:
    from triggers.models import PollTrigger, PublicForm, Schedule, StreamTrigger, Webhook

    def rows(model, kind, extra):
        qs = model.objects.filter(workspace=ws).select_related("workflow", "environment").order_by("name", "id")
        for t in access.only_token_environments(access.visible(qs, request.user, ws, "workflow__folder"), request.user):
            yield {
                "kind": kind,
                "name": t.name,
                "workflow": t.workflow.slug,
                "environment": t.environment.kind,
                "enabled": t.enabled,
                "published": t.workflow.latest_version() is not None,
                **extra(t),
            }

    # Jamais l'identifiant d'un webhook ni le jeton d'un formulaire (ce sont des adresses secrètes), ni les entrées fixes, ni la requête.
    return [
        *rows(
            Schedule,
            "schedule",
            lambda t: {
                "cron": t.cron,
                "timezone": t.timezone,
                "overlap": t.overlap_policy,
                "missed": t.missed_policy,
                "fixed_inputs": sorted(t.inputs or {}),
                "last_note": t.last_note,
            },
        ),
        *rows(Webhook, "webhook", lambda t: {"provider": t.provider, "events": list(t.events or [])}),
        *rows(
            PollTrigger,
            "poll",
            lambda t: {
                "source": t.source,
                "interval_seconds": t.interval_seconds,
                "mode": t.mode,
                "filtered": bool(t.item_filter),
                "last_ok": t.last_ok,
                "last_note": t.last_note,
            },
        ),
        # flux continu : jamais l'adresse (elle peut porter un jeton), ni les en-têtes, ni le message d'abonnement, ni le filtre lui-même
        *rows(
            StreamTrigger,
            "stream",
            lambda t: {
                "protocol": t.protocol,
                "connected": t.connected,
                "filtered": bool(t.item_filter),
                "max_runs_per_hour": t.max_runs_per_hour,
                "last_ok": t.last_ok,
                "last_note": t.last_note,
            },
        ),
        *rows(
            PublicForm,
            "public_form",
            lambda t: {
                "title": t.title,
                "max_per_hour": t.max_per_hour,
                "uses": t.uses,
                "closed_reason": t.closed_reason,
            },
        ),
    ]


def list_triggers(request, ws, args):
    q = _text(args)
    kind = _text(args, "kind")
    out = [
        r
        for r in _trigger_rows(request, ws)
        if (not kind or r["kind"] == kind) and _match(q, r["name"], r["workflow"], r["kind"])
    ]
    return _ok(listing(out, args, line=lambda r: f"{r['kind']} {r['name']} → {r['workflow']}"))


# --- intégrations : description statique des services (aucune donnée de l'espace, aucun secret) ---------------------------
def list_integrations(request, ws, args):
    from catalog import integrations

    slug = _text(args, "slug")
    q = _text(args)
    if slug:
        integ = integrations.INDEX.get(slug)
        if integ is None:
            raise Http404()
        return _ok(
            {
                "slug": integ["slug"],
                "name": integ["name"],
                "connection_kind": integ["connection"]["kind"],
                "setup": integ["connection"].get("setup", ""),
                "operations": [
                    {
                        "id": o["id"],
                        "name": o["name"],
                        "description": o["description"],
                        "params": [
                            {k: prm[k] for k in ("name", "label", "type", "required", "example", "help") if k in prm}
                            for prm in o["params"]
                        ],
                    }
                    for o in integ["operations"]
                ],
            }
        )
    rows = [
        {
            "slug": i["slug"],
            "name": i["name"],
            "category": i["category"],
            "description": i["description"],
            "connection_kind": i["connection"]["kind"],
            "operations": [o["id"] for o in i["operations"]],
        }
        for i in integrations.INDEX.values()
        if _match(q, i["slug"], i["name"], i["category"], i["description"])
    ]
    return _ok(listing(rows, args))


TOOLS = {
    "search_actions": (
        _spec(
            "search_actions",
            "Chercher des actions",
            "Cherche dans le catalogue d'actions (briques exécutables). Renvoie pour chacune son contrat d'entrées et de sorties. À faire AVANT d'en proposer une nouvelle.",
            LISTING | {"domain": {"type": "string", "description": "Filtrer par domaine."}},
        ),
        search_actions,
    ),
    "get_action": (
        _spec(
            "get_action",
            "Lire une action",
            "Détail d'une action : contrat, code de la dernière version, limites, emplacements de connexion.",
            {"slug": SLUG},
            ["slug"],
        ),
        get_action,
    ),
    "list_skills": (
        _spec(
            "list_skills",
            "Chercher des skills IA",
            "Skills IA réutilisables (instructions, entrées, format de réponse).",
            LISTING,
        ),
        list_skills,
    ),
    "get_skill": (
        _spec(
            "get_skill",
            "Lire un skill IA",
            "Détail d'un skill : instructions, entrées et réponse attendue.",
            {"slug": SLUG},
            ["slug"],
        ),
        get_skill,
    ),
    "list_forms": (
        _spec(
            "list_forms",
            "Chercher des formulaires",
            "Formulaires de la bibliothèque, modèles compris (dossiers privés respectés).",
            LISTING,
        ),
        list_forms,
    ),
    "get_form": (
        _spec(
            "get_form",
            "Lire un formulaire",
            "Définition complète d'un formulaire (sections, champs, règles).",
            {"slug": SLUG},
            ["slug"],
        ),
        get_form,
    ),
    "list_workflows": (
        _spec(
            "list_workflows",
            "Chercher des workflows",
            "Workflows de l'espace (dossiers privés respectés).",
            LISTING,
        ),
        list_workflows,
    ),
    "get_workflow": (
        _spec(
            "get_workflow",
            "Lire un workflow",
            "Par défaut le BROUILLON seul (graphe, révision) : la version publiée ne s'envoie que sur demande. "
            "`part` : draft (défaut), outline (le PLAN, une ligne par étape : type, nom, version appelée, lignes de script, entrées liées ; aucun corps : à lire d'abord sur un grand workflow), "
            "published, schema (entrées), meta (identité, révision, nombre d'étapes), diff (brouillon contre dernière version publiée) ou all. "
            '`nodes: ["plan"]` ne rend que ces étapes et leurs arêtes ; avec `fields: ["script"]` seulement ce champ, et `lines: "40-80"` seulement ces lignes ; '
            "sans `nodes`, `fields` ne garde que des chemins de la réponse. `script_format: lines` : scripts en tableaux de lignes. "
            "Pour vérifier les versions appelées par un orchestrateur : get_pins.",
            {
                "slug": SLUG,
                "part": {
                    "type": "string",
                    "enum": ["draft", "published", "schema", "meta", "outline", "diff", "all"],
                    "description": "Partie à lire (défaut : draft).",
                },
                "nodes": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 50,
                    "description": "Identifiants d'étapes : seulement elles et leurs arêtes.",
                },
                "fields": {
                    **FIELDS,
                    "description": "Sans `nodes` : ne rendre que ces chemins de la réponse (ex. `draft_revision`). Avec `nodes` : ne rendre que ces champs de chaque étape (ex. `script`).",
                },
                "lines": {
                    "type": "string",
                    "description": "Avec `nodes` + `fields` : seulement ces lignes d'un champ texte, « 40-80 » (numérotées dès 1).",
                },
                "script_format": {
                    "type": "string",
                    "enum": ["text", "lines"],
                    "description": "lines : les scripts et playbooks en tableaux de lignes.",
                },
            },
            ["slug"],
        ),
        get_workflow,
    ),
    "diff_workflow": (
        _spec(
            "diff_workflow",
            "Comparer deux versions d'un workflow",
            "Ce qui change entre `de` et `vers`, chacun étant une version publiée (« 1.2.0 ») ou « draft » (le brouillon) : étapes ajoutées, retirées, modifiées (champs, ancienne et "
            "nouvelle valeur), arêtes, entrées, sorties, variables et versions figées. Défaut : `de` = dernière version publiée, `vers` = draft. Rien d'identique n'est répété : "
            "de quoi vérifier une nouvelle version sans lire deux graphes.",
            {
                "slug": SLUG,
                "de": {"type": "string", "description": "Version de départ (« 1.2.0 » ou « draft »)."},
                "vers": {"type": "string", "description": "Version d'arrivée (« 1.3.0 » ou « draft », défaut)."},
                "compact": {
                    "type": "boolean",
                    "description": "true : seulement les noms (étapes ajoutées, retirées, modifiées avec leurs champs ; arêtes), sans les valeurs.",
                },
            },
            ["slug"],
        ),
        diff_workflow,
    ),
    "get_pins": (
        _spec(
            "get_pins",
            "Lire les versions appelées par un workflow",
            "Pour un workflow qui en appelle d'autres (sous-workflow, boucle) : étape -> « workflow@version » dans le brouillon et dans la dernière version publiée, et la liste des "
            "étapes qui diffèrent. Quelques lignes : de quoi vérifier un repinnage sans lire le graphe.",
            {"slug": SLUG},
            ["slug"],
        ),
        get_pins,
    ),
    "get_authoring_guide": (
        _spec(
            "get_authoring_guide",
            "Lire le guide de conception",
            "COMMENCEZ ICI. Format exact d'un graphe de workflow, d'un formulaire, d'une action et d'un skill, avec des exemples validés par le serveur, et la méthode à suivre. Évite de deviner d'après les erreurs.",
            {
                "topic": {
                    "type": "string",
                    "enum": ["index", "all", *TOPICS],
                    "description": "Rubrique. Sans argument : l'index court des rubriques et la méthode ; une rubrique rend son texte et ses seuls exemples ; `all` rend tout (très long).",
                }
            },
        ),
        get_authoring_guide,
    ),
    "list_triggers": (
        _spec(
            "list_triggers",
            "Lister les déclencheurs",
            "Planifications, webhooks, interrogations et formulaires publics de l'espace : type, workflow, état et réglages publics. Jamais d'adresse, de jeton ni de valeur d'entrée. "
            "Vous ne pouvez pas en créer : concevez le workflow pour eux (get_authoring_guide topic=declencheurs) et listez ce qu'une personne doit créer.",
            QUERY
            | LIMIT
            | {
                "kind": {
                    "type": "string",
                    "enum": ["schedule", "webhook", "poll", "stream", "public_form"],
                    "description": "Filtrer par type.",
                }
            },
        ),
        list_triggers,
    ),
    "list_integrations": (
        _spec(
            "list_integrations",
            "Lister les intégrations",
            "Services décrits par la plateforme (Slack, Jira, GitHub, Microsoft 365…) : sans `slug`, la liste avec le type de connexion attendu ; avec `slug`, les opérations et leurs paramètres. "
            "S'utilise dans une étape `http` {integration, operation, params, connection} (voir get_authoring_guide topic=integrations). Données statiques : aucun secret ni contenu d'espace.",
            QUERY
            | LIMIT
            | {"slug": {"type": "string", "description": "Détail d'une intégration (opérations et paramètres)."}},
        ),
        list_integrations,
    ),
    "list_caches": (
        _spec(
            "list_caches",
            "Lister le cache",
            "Clés du cache nommé de l'espace (par environnement) : version, taille, dates, workflow producteur (celui qui publie la clé). Jamais les valeurs. À consulter avant d'écrire une étape `cache`.",
            LISTING,
        ),
        list_caches,
    ),
    "list_connections": (
        _spec(
            "list_connections",
            "Lister les connexions",
            "Noms, libellés et types des connexions disponibles. Aucun paramètre ni secret n'est jamais renvoyé : un nœud désigne une connexion par son nom.",
            LISTING,
        ),
        list_connections,
    ),
    "list_approval_groups": (
        _spec(
            "list_approval_groups",
            "Lister les groupes d'approbation",
            "Groupes de l'espace qu'une étape d'approbation peut désigner (champ `group`) : nom, description et nombre de personnes qui peuvent approuver, jamais leurs noms. Un assistant ne crée ni ne modifie un groupe.",
            LISTING,
        ),
        list_approval_groups,
    ),
}


def all_tools() -> dict:
    """Lecture + écriture ; les outils d'écriture sont dans `mcp_design_write.py`."""
    from .mcp_design_write import WRITE_TOOLS

    tools = {**TOOLS, **WRITE_TOOLS}
    if "get_autonomy" in tools:
        tools["get_autonomy"] = _with_exposed_tools(tools["get_autonomy"])
    return tools


def _with_exposed_tools(entry):
    """`get_autonomy` dit à l'assistant quels outils il a : la liste vient d'ici, pas d'un import circulaire depuis `mcp_design_runs`."""
    spec, handler = entry
    return spec, lambda request, ws, args: handler(
        request, ws, args, tool_specs=lambda: McpDesignView().list_tools(request, ws)
    )


class McpDesignView(McpServerView):
    """Profil de conception : lire l'espace, préparer des brouillons et proposer des actions / skills. Jamais lancer, publier ni activer."""

    capabilities = {"tools": {"listChanged": False}, "prompts": {"listChanged": False}}
    instructions = (
        "AVANT TOUTE CRÉATION, appelez get_authoring_guide (formats exacts, méthode, décision « action ou script »), puis cherchez ce qui existe. "
        "Serveur de conception : consultez les actions, skills, formulaires, workflows et connexions existants avant d'en créer. "
        "Vous préparez des BROUILLONS et des PROPOSITIONS : rien n'est publié ni activé par vous, une personne le fait après relecture. "
        "Vous pouvez SUIVRE les exécutions (list_runs, get_run) et DEMANDER le lancement d'un workflow en dev ou recette (request_run) : vous ne lancez pas vous-même : une personne confirme dans l'application (sinon la demande expire), sauf si l'espace a activé la validation automatique. Appelez get_autonomy en début de session : il dit si vous êtes en mode contrôlé, en validation automatique ou en débridage total (lu à chaque appel). Si les outils publish_workflow, publish_form, publish_control, activate_action, new_action_version et activate_skill figurent dans votre liste, l'administrateur a activé le « débridage total » de l'espace : vous publiez et activez vous-même, en dev et recette ; sinon ils n'existent pas, ne les demandez pas. "
        "Cherchez toujours ce qui existe avant de créer, lisez la révision d'un brouillon avant de le modifier, et corrigez les erreurs renvoyées."
    )

    def _failed(self, request, ws, tool, message) -> None:
        """Trace un appel en erreur (pour relire où l'assistant a tâtonné) : le message est tronqué, il décrit des champs, pas des valeurs."""
        record(
            "mcp.design.error",
            actor=request.user,
            workspace=ws,
            tool=tool,
            message=str(message)[:200],
            external_assistant=True,
        )

    def _fail(self, request, ws, tool, result) -> dict:
        self._failed(request, ws, tool, result["content"][0]["text"])
        return result

    @staticmethod
    def _client(request) -> str:
        return str(request.META.get("HTTP_USER_AGENT", ""))[:120]

    def on_initialize(self, request, ws, params):
        info = params.get("clientInfo") if isinstance(params.get("clientInfo"), dict) else {}
        record(
            "mcp.design.initialize",
            actor=request.user,
            workspace=ws,
            client=str(info.get("name", ""))[:80],
            client_version=str(info.get("version", ""))[:40],
            user_agent=self._client(request),
            external_assistant=True,
        )

    def post(self, request, workspace):
        # ADR 0025 : le profil de conception exige le moindre privilège. Un jeton qui porte aussi « run » ou « publish » est refusé ici.
        token = getattr(request.user, "_token", None)
        if token is not None and set(token.scopes) - DESIGN_SCOPES:
            record(
                "mcp.design.refused",
                actor=request.user,
                workspace=token.workspace,
                reason="token_too_powerful",
                scopes=sorted(token.scopes),
                user_agent=self._client(request),
                external_assistant=True,
            )
            raise PermissionDenied("Ce profil exige un jeton de conception : portées « view » et « edit » seulement.")
        return super().post(request, workspace)

    def extra_method(self, request, ws, method, params):
        from . import mcp_prompts
        from .mcp import McpParamsError

        if method == "prompts/list":
            return {"prompts": mcp_prompts.list_prompts()}
        if method == "prompts/get":
            name = params.get("name")
            if name not in mcp_prompts.PROMPTS:
                raise McpParamsError(f"Invite inconnue : {name}")
            try:
                result = mcp_prompts.get_prompt(name, params.get("arguments") or {})
            except ValueError as exc:
                raise McpParamsError(str(exc)) from None
            record(
                "mcp.design.prompt",
                actor=request.user,
                workspace=ws,
                prompt=name,
                user_agent=self._client(request),
                external_assistant=True,
            )
            return result
        return None

    def list_tools(self, request, ws) -> list:
        from . import mcp_design_unrestricted as unrestricted

        specs = [spec for spec, _ in all_tools().values()]
        if unrestricted.enabled(ws):  # sans débridage, ces outils n'existent pas pour l'assistant
            specs += [spec for spec, _ in unrestricted.tools().values()]
        return specs

    @staticmethod
    def _entry(ws, name):
        """L'outil demandé : ceux de la table, ou ceux du débridage total quand l'espace l'a activé (sinon ils n'existent pas)."""
        from . import mcp_design_unrestricted as unrestricted

        if not isinstance(name, str):
            return None
        entry = all_tools().get(name)
        if entry is None and name in unrestricted.NAMES and unrestricted.enabled(ws):
            return unrestricted.tools()[name]
        return entry

    streaming_tools = ("wait_run",)

    def call_tool(self, request, ws, params) -> dict:
        gen = self.call_tool_iter(request, ws, params)
        try:
            while True:
                next(
                    gen
                )  # une attente se fait dans l'outil ; hors flux, les points d'avancement n'intéressent personne
        except StopIteration as done:
            return self.finish_call(request, ws, params, done.value)

    def finish_call(self, request, ws, params, result):
        from .mcp_design_usage import finish

        return finish(ws, str(params.get("name")), result) if isinstance(result, dict) else result

    def call_tool_iter(self, request, ws, params):
        """Comme `call_tool`, en générateur : un outil d'attente (wait_run) rend ses points d'avancement, la réponse est la valeur retournée."""
        from . import mcp_design_unrestricted as unrestricted

        name, args = params.get("name"), params.get("arguments") or {}
        entry = self._entry(ws, name)
        if entry is None:
            # un assistant qui demande « publish_workflow » ou « run_workflow » est un signal à garder : l'outil n'existe pas, la tentative est tracée
            record(
                "mcp.design.refused",
                actor=request.user,
                workspace=ws,
                reason="unknown_tool",
                tool=str(name)[:60],
                user_agent=self._client(request),
                external_assistant=True,
            )
            return _err(f"Outil inconnu : {name}")
        if not isinstance(args, dict):
            return _err("arguments doit être un objet.")
        if unknown := _unknown_params(entry[0], args):
            # un paramètre ignoré en silence donne un résultat différent de celui qu'on croit avoir demandé : on le refuse, en nommant les paramètres valides
            valid = sorted(entry[0].get("inputSchema", {}).get("properties", {}))
            return self._fail(
                request,
                ws,
                name,
                _err(
                    f"Paramètre inconnu : {', '.join(unknown)}. Paramètres de {name} : {', '.join(valid) or 'aucun'}."
                ),
            )
        record(
            "mcp.design.call",
            actor=request.user,
            workspace=ws,
            tool=name,
            user_agent=self._client(request),
            external_assistant=True,
        )
        from rest_framework import serializers

        from . import mcp_design_write as w

        try:
            if name in w.WRITE_NAMES or name in unrestricted.NAMES:
                w.check_budget(request, ws)
            result = entry[1](request, ws, args)
            if inspect.isgenerator(result):
                result = yield from result
            if result.get("isError"):
                self._failed(request, ws, name, result["content"][0]["text"])
            return result
        except (Http404, PermissionDenied, w.Throttled, serializers.ValidationError, APIException) as exc:
            return self._failure(request, ws, name, exc)

    def _failure(self, request, ws, name, exc):
        """La réponse d'erreur d'un outil, sans fuite d'existence ni de détail interne (l'assistant se corrige seul avec ces messages)."""
        from rest_framework import serializers

        from . import mcp_design_unrestricted as unrestricted
        from . import mcp_design_write as w

        if isinstance(exc, Http404):  # inexistant ou caché : même réponse
            return self._fail(request, ws, name, _err("Introuvable."))
        if isinstance(exc, PermissionDenied):
            writes = name in w.WRITE_TOOLS or name in unrestricted.NAMES
            return self._fail(request, ws, name, _err(str(exc.detail) if writes else "Introuvable."))
        if isinstance(exc, w.Throttled):
            return self._fail(request, ws, name, _err(str(exc)))
        if isinstance(exc, serializers.ValidationError):  # erreurs structurées
            detail = json.dumps(exc.detail, ensure_ascii=False, default=str)[:1400]
            return self._fail(request, ws, name, _err(f"Refusé : {detail} — format exact : get_authoring_guide."))
        detail = json.dumps(exc.detail, ensure_ascii=False, default=str)[:600]  # conflit de révision, etc.
        return self._fail(request, ws, name, _err(f"Refusé : {detail}"))


def _unknown_params(spec: dict, args: dict) -> list[str]:
    """Les paramètres reçus qui ne figurent pas dans le schéma de l'outil (triés, et sans en citer plus de dix)."""
    props = (spec.get("inputSchema") or {}).get("properties")
    if not isinstance(props, dict):
        return []
    return sorted(str(k) for k in args if k not in props)[:10]


def _register_controls() -> None:
    """Les outils de lecture des contrôles personnalisés rejoignent la table (le module les décrit avec les aides ci-dessus)."""
    from . import mcp_design_ansible, mcp_design_controls, mcp_design_organize, mcp_design_runs, mcp_design_usage

    TOOLS.update(mcp_design_ansible.read_tools())
    TOOLS.update(mcp_design_controls.read_tools())
    TOOLS.update(mcp_design_organize.read_tools())
    TOOLS.update(mcp_design_runs.read_tools())
    TOOLS.update(mcp_design_usage.read_tools())
    # les tableaux de bord sont un module facultatif que rien n'importe : chargé par son nom, comme les routes et les fils du worker
    TOOLS.update(importlib.import_module("dashboards.mcp").read_tools())
    # l'API store est une extension : ses outils de lecture n'existent que si l'administrateur l'a activée (ORCH_EXTENSIONS)
    if "apistore" in settings.INSTALLED_APPS:
        TOOLS.update(importlib.import_module("apistore.mcp_tools").read_tools())


_register_controls()
