"""MCP de CONCEPTION — tableaux de bord (ADR 0045).

Un assistant externe peut lire les tableaux de bord de l'espace (`list_dashboards`, `get_dashboard`), vérifier une définition sans rien écrire
(`validate_dashboard`), créer le BROUILLON d'un tableau (`create_dashboard`) et remplacer la définition d'un brouillon (`update_dashboard`).
Ce qui reste interdit, par construction : PUBLIER un tableau, le choisir pour l'accueil, modifier ou supprimer un tableau publié. Un brouillon n'est vu
que de ceux qui peuvent modifier ; une personne le relit, vérifie ce que ses sources exposent à tout l'espace, puis le publie dans l'interface.

Ce module est chargé PAR NOM par le registre du MCP (`workflows.mcp_design`) : rien ne l'importe, le graphe d'imports reste sans cycle."""

from django.db import IntegrityError, transaction
from django.http import Http404
from rest_framework import serializers

from audit.models import record
from workflows.mcp_design_common import LISTING, SLUG, _need_edit, _ok, _spec, _touched, listing

from . import schema
from .models import Dashboard
from .views import _save, _unique_slug

OBJ = {"type": "object"}
TXT = {"type": "string"}
WRITE = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False}

EXAMPLE = {
    "name": "Exploitation",
    "description": "Santé des automatisations de la production.",
    "widgets": [
        {
            "key": "echecs",
            "kind": "kpi",
            "title": "Exécutions en échec (7 jours)",
            "source": {"type": "metric", "name": "runs_failed", "days": 7},
            "display": {
                "unit": "",
                "thresholds": [{"when": "gte", "value": 5, "tone": "bad"}, {"when": "gte", "value": 1, "tone": "warn"}],
            },
            "refresh_seconds": 300,
            "environment": "prod",
            "layout": {"x": 0, "y": 0, "w": 3, "h": 3},
        },
        {
            "key": "par-jour",
            "kind": "chart",
            "title": "Exécutions par jour",
            "source": {"type": "metric", "name": "runs_per_day", "days": 14},
            "display": {"kind": "bar", "x": "day", "y": ["succeeded", "failed"], "stacked": True},
            "refresh_seconds": 900,
            "environment": "prod",
            "layout": {"x": 3, "y": 0, "w": 6, "h": 4},
        },
        {
            "key": "reussite",
            "kind": "gauge",
            "title": "Taux de réussite",
            "source": {"type": "metric", "name": "success_rate", "days": 7},
            "display": {
                "style": "ring",
                "max": 100,
                "unit": "%",
                "thresholds": [{"when": "lt", "value": 90, "tone": "bad"}],
            },
            "refresh_seconds": 900,
            "environment": "prod",
            "layout": {"x": 9, "y": 0, "w": 3, "h": 4},
        },
        {
            "key": "consigne",
            "kind": "text",
            "title": "Consigne",
            "source": {"type": "static"},
            "display": {"text": "En cas d'échec répété, prévenir l'astreinte.", "tone": "warn"},
        },
        {
            "key": "tickets",
            "kind": "table",
            "title": "Tickets ouverts (API)",
            "source": {
                "type": "http",
                "connection": "<nom d'une connexion HTTP de list_connections>",
                "path": "/api/tickets?state=open",
                "value_path": "data.items",
            },
            "display": {"columns": ["id", "titre", "priorite"], "max_rows": 10},
            "refresh_seconds": 300,
            "environment": "prod",
            "layout": {"x": 0, "y": 4, "w": 12, "h": 4},
        },
    ],
}

GUIDE = (
    "TABLEAUX DE BORD (widgets). Un tableau de bord est PARTAGÉ par l'espace : tout membre qui peut voir l'espace le lit ; une personne qui peut publier le modifie. "
    "Un des tableaux publiés peut être celui de la page d'accueil (c'est une personne qui le choisit). Vous créez des BROUILLONS (create_dashboard, update_dashboard) : "
    "invisibles des simples lecteurs ; une personne les relit et les publie dans l'interface (Tableaux de bord → Personnaliser → « Publié »). Vous ne publiez ni ne supprimez rien. "
    "Forme : {name (120), description? (500), widgets: [widget] (24 au plus)}. Widget : {key (minuscules, chiffres, - et _ ; unique dans le tableau), kind, title (120), source, display, "
    "refresh_seconds? (60 à 86400, 300 par défaut), environment? (dev|test|prod, prod par défaut : l'environnement dont on prend les connexions et les exécutions), layout? ({x, y, w, h} : colonne 0-11, rangée, largeur 1-12 colonnes, hauteur en rangées de 64 px (3 à 6 pour un indicateur) ; sans x ni y, le widget prend la première place libre ; deux widgets ne se recouvrent pas ; l'ancienne forme {span, height} est encore acceptée)}. "
    "GENRES : `kpi` (un chiffre ; display {label?, unit? (12), decimals? (0-4), thresholds? (3 au plus, dans l'ordre d'évaluation : {when: gte|gt|lte|lt, value: nombre, tone: ok|warn|bad}, le premier qui est vrai donne la couleur : mettez le plus sévère en premier)}) ; "
    "`chart` (display = la configuration d'un graphique de formulaire : {kind: bar|line|scatter|pie|radar, x?, y? (colonnes), unit?, donut? (pie), stacked? (bar)} ; sans `rows` : elles viennent de la source ; voir le topic `graphiques`) ; "
    "`table` (display {columns? (8 au plus ; par défaut les premières colonnes), max_rows? (1-100)}) ; "
    "`gauge` (une valeur en anneau ou en barre : display = champs de `kpi` + {style: ring|bar, max: valeur qui remplit la jauge, 100 par défaut}) ; "
    "`list` (lignes d'une liste, comme « Top 5 » ou « Tâches en cours » : display {title: colonne (obligatoire), subtitle?, value?, badge?, progress? (colonne 0-100), max_rows? (1-20), badge_tones? ({texte: ok|warn|bad}, 10 au plus)}) ; "
    "`status` (mosaïque d'état : une case par ligne, colorée selon l'état, pour suivre un parc de serveurs ou de services d'un coup d'œil : display {label: colonne du nom (obligatoire), status: colonne de l'état (obligatoire ; OK/UP/healthy sont verts, WARN/degraded orange, BAD/down/failed rouges), detail? (colonne montrée au survol), max_rows? (1-60, 40 par défaut), tones? ({texte: ok|warn|bad}, 10 au plus, pour les autres états)}) ; "
    "`text` (une consigne ou une note : source {type: static}, display {text (1000), tone?}) ; `clock` (heure/date d'un fuseau : source {type: static}, display {timezone: IANA, format: time|date|datetime, label?}). "
    "Un `kpi` peut afficher son évolution et une mini-courbe (display.trend, display.sparkline : booléens ; good: up|down = le sens qui est une bonne nouvelle), tirées des dernières lectures (24 gardées). "
    "SOURCES (le SERVEUR lit, jamais le navigateur ; aucun secret ni adresse dans le tableau : des NOMS de connexions de list_connections) : "
    "0) `{type: static}` : réservée à `text` et `clock` (rien à lire). 1) `{type: http, connection, path, value_path?}` : GET d'un chemin qui commence par « / » (aucun paramètre {champ} ici), JSON ; `value_path` désigne la valeur dans la réponse (point pour descendre : data.items). "
    "2) `{type: sql, connection, statement, max_rows? (1-200), timeout_seconds? (1-60)}` : UN SEUL SELECT, en lecture seule (une écriture est refusée par la base) ; un indicateur `kpi` lit la première cellule de la première ligne (ou la colonne nommée par `value_path`). "
    "3) `{type: workflow, workflow: <slug>, value_path?}` : le DERNIER résultat réussi (sorties) de ce workflow dans l'environnement du widget ; le workflow est lancé par ailleurs (déclencheur planifié, personne…), le tableau ne lance rien. "
    "4) `{type: metric, name, days? (1-90)}` : indicateurs internes de l'espace : `runs_total`, `runs_failed`, `runs_running`, `success_rate` (en %) pour un `kpi` ; `runs_per_day` (lignes day, succeeded, failed) et `runs_by_workflow` (workflow, runs, failed) pour un `chart` ou un `table`. "
    "FORME DES DONNÉES : un `kpi` ou une `gauge` lit une valeur (nombre ; un `kpi` accepte aussi un texte court) ; un `chart`, un `table`, une `list` ou un `status` lit une LISTE d'objets (200 lignes, 20 colonnes au plus ; un nombre écrit en texte par une base devient un nombre ; une valeur imbriquée n'est lue que par un CHEMIN à points dans le nom de la colonne, par exemple `cve.id` ou `cve.metrics.score` pour `table`, `list` et `status` ; un service public sans authentification se lit par une connexion de type `http_none` ; une réponse qui n'a pas cette forme est refusée en entier (le widget affiche un message neutre, jamais ce que la source a répondu). "
    "ACTUALISATION : un worker lit chaque widget une fois par intervalle, quel que soit le nombre de personnes qui regardent ; ne descendez pas sous 5 minutes (300 s) sauf besoin réel : chaque lecture appelle la source. Après des échecs la cadence ralentit ; un tableau que personne n'ouvre plus n'est plus actualisé. "
    "SÉCURITÉ À DIRE À LA PERSONNE : tout lecteur du tableau voit ce que la connexion lit (une requête SQL ou une API ouvre ses données à tout l'espace) : dans votre récapitulatif, listez chaque source (connexion, chemin ou requête) pour relecture avant publication. Pas de paramètre venant du lecteur dans cette version. "
    "VÉRIFIER SANS ÉCRIRE : validate_dashboard {definition} (formes ET existence des connexions et workflows dans l'espace). Puis create_dashboard {name, description?, widgets?} ; update_dashboard {slug, definition} remplace la définition d'un BROUILLON (un tableau publié se modifie dans l'interface). "
    "Exemple validé : examples.dashboard (adaptez les connexions : list_connections)."
)


def _rows(request, ws):
    from .views import visible

    return visible(Dashboard.objects.filter(workspace=ws).prefetch_related("widgets"), request.user, ws)


def _row(d: Dashboard) -> dict:
    return {
        "slug": d.slug,
        "name": d.name,
        "description": d.description,
        "is_home": d.is_home,
        "published": d.published,
        "widgets": len(d.widgets.all()),
    }


def list_dashboards(request, ws, args):
    from workflows.mcp_design_common import _match, _text

    q = _text(args)
    rows = [_row(d) for d in _rows(request, ws) if _match(q, d.name, d.slug, d.description)]
    return _ok(listing(rows, args))


def _definition(d: Dashboard) -> dict:
    widgets = []
    for w in d.widgets.select_related("snapshot").order_by("position", "id"):
        snap = w.snapshot
        widgets.append(
            {
                "key": w.key,
                "kind": w.kind,
                "title": w.title,
                "source": w.source,
                "display": w.display,
                "refresh_seconds": w.refresh_seconds,
                "environment": w.environment,
                "layout": w.layout,
                "reading": {
                    "status": snap.status,
                    "error": snap.error,
                    "fetched_at": snap.fetched_at.isoformat() if snap.fetched_at else None,
                },  # l'état, pas les données
            }
        )
    return {**_row(d), "widgets": widgets}


def get_dashboard(request, ws, args):
    d = _rows(request, ws).filter(slug=str(args.get("slug", ""))).first()
    if d is None:
        raise Http404()
    return _ok(_definition(d))


def _check(request, ws, raw: dict) -> tuple[dict, dict]:
    clean, problems = schema.check_dashboard({**raw, "is_home": False, "published": False, "for_catalog": False})
    if not problems:
        problems = schema.check_references(ws, request.user, clean["widgets"])
    return clean, problems


def validate_dashboard(request, ws, args):
    definition = args.get("definition")
    if not isinstance(definition, dict):
        raise serializers.ValidationError({"definition": "Un objet est attendu : {name, description?, widgets}."})
    _, problems = _check(request, ws, definition)
    return _ok({"valid": not problems, "problems": problems})


def create_dashboard(request, ws, args):
    _need_edit(request, ws)
    raw = {"name": args.get("name"), "description": args.get("description", ""), "widgets": args.get("widgets", [])}
    clean, problems = _check(request, ws, raw)
    if problems:
        raise serializers.ValidationError(problems)
    if Dashboard.objects.filter(workspace=ws).count() >= schema.MAX_DASHBOARDS:
        raise serializers.ValidationError({"name": f"{schema.MAX_DASHBOARDS} tableaux de bord au plus par espace."})
    try:
        with transaction.atomic():
            d = Dashboard.objects.create(
                workspace=ws,
                slug=_unique_slug(ws, clean["name"]),
                name=clean["name"].strip(),
                description=clean["description"],
                published=False,
                created_by=request.user,
                updated_by=request.user,
            )
            _save(d, clean, request.user)
    except IntegrityError:
        raise serializers.ValidationError({"name": "Création simultanée : réessayez."}) from None
    record("dashboard.created", actor=request.user, workspace=ws, target=d, slug=d.slug, draft=True)
    _touched(request, ws, "create_dashboard", d, slug=d.slug)
    return _ok(
        {"slug": d.slug, "status": "brouillon (non publié) : une personne le relit et le publie dans l'interface"}
    )


def update_dashboard(request, ws, args):
    _need_edit(request, ws)
    d = _rows(request, ws).filter(slug=str(args.get("slug", ""))).first()
    if d is None:
        raise Http404()
    if d.published:
        raise serializers.ValidationError(
            {"slug": "Ce tableau est publié : il se modifie dans l'interface (vous ne modifiez que des brouillons)."}
        )
    definition = args.get("definition")
    if not isinstance(definition, dict):
        raise serializers.ValidationError({"definition": "Un objet est attendu : {name?, description?, widgets}."})
    raw = {"name": d.name, "description": d.description, **definition}
    clean, problems = _check(request, ws, raw)
    if problems:
        raise serializers.ValidationError(problems)
    with transaction.atomic():
        d = Dashboard.objects.select_for_update().get(pk=d.pk)
        _save(d, clean, request.user)
    record("dashboard.updated", actor=request.user, workspace=ws, target=d, slug=d.slug, draft=True)
    _touched(request, ws, "update_dashboard", d, slug=d.slug)
    return _ok({"slug": d.slug, "status": "brouillon (non publié)", "widgets": len(clean["widgets"])})


def read_tools() -> dict:
    return {
        "list_dashboards": (
            _spec(
                "list_dashboards",
                "Chercher des tableaux de bord",
                "Tableaux de bord (widgets) de l'espace ; les brouillons ne sont vus que de ceux qui peuvent modifier. Format : get_authoring_guide topic=tableaux_de_bord.",
                LISTING,
            ),
            list_dashboards,
        ),
        "get_dashboard": (
            _spec(
                "get_dashboard",
                "Lire un tableau de bord",
                "Définition d'un tableau de bord (widgets, sources, affichage) et l'état de lecture de chaque widget (sans ses données).",
                {"slug": SLUG},
                ["slug"],
            ),
            get_dashboard,
        ),
        "validate_dashboard": (
            _spec(
                "validate_dashboard",
                "Vérifier un tableau de bord",
                "Sans rien écrire : problèmes d'une définition {name, description?, widgets} (formes, connexions et workflows existants dans l'espace).",
                {"definition": OBJ},
                ["definition"],
            ),
            validate_dashboard,
        ),
    }


def write_tools() -> dict:
    def w(name, title, description, props, required):
        spec = _spec(name, title, description, props, required)
        spec["annotations"] = dict(WRITE)
        return spec

    return {
        "create_dashboard": (
            w(
                "create_dashboard",
                "Créer un tableau de bord (brouillon)",
                "Format exact : lisez d'abord get_authoring_guide (topic=tableaux_de_bord). Crée le BROUILLON d'un tableau de bord partagé ; non publié : une personne le relit et le publie.",
                {"name": TXT, "description": TXT, "widgets": {"type": "array", "items": OBJ}},
                ["name"],
            ),
            create_dashboard,
        ),
        "update_dashboard": (
            w(
                "update_dashboard",
                "Modifier le brouillon d'un tableau de bord",
                "Remplace la définition ({name?, description?, widgets}) d'un BROUILLON ; un tableau publié se modifie dans l'interface.",
                {"slug": SLUG, "definition": OBJ},
                ["slug", "definition"],
            ),
            update_dashboard,
        ),
    }
