"""MCP de CONCEPTION — API store, LECTURE SEULE.

Un assistant externe peut savoir que l'API store existe et ce que les produits de l'espace proposent : quels workflows ils exposent, sous quels plans
et quotas, avec quelles routes (lancer, suivre une exécution, lire le dernier résultat en cache) et quels paramètres (`list_api_products`, `get_api_product`).
Tout ce qui crée, modifie ou supprime reste à la main d'une personne, dans l'interface : produits, plans, souscriptions, clés. Aucun outil d'écriture,
et jamais de clé, de consommateur, de souscription ni d'identité d'exécution dans une réponse.

Ce module est chargé PAR NOM par le registre du MCP (`workflows.mcp_design`), seulement quand l'extension `apistore` est activée :
rien ne l'importe, le graphe d'imports reste sans cycle."""

from django.http import Http404

from tenancy.permissions import ADMINISTER, has_perm
from workflows.mcp_design_common import SLUG, _ok, _spec

from . import docs
from .models import Product

ENDPOINT_KEYS = ("id", "kind", "title", "workflow", "version", "method", "path", "environments", "outputs")
PARAM_KEYS = ("name", "type", "required", "default", "enum", "description")


def _products(request, ws):
    """Les produits que cette personne voit : les publiés pour tous les membres ; les brouillons et suspendus pour un administrateur en session d'interface seulement (un jeton de conception n'a jamais la portée « administer »)."""
    qs = Product.objects.filter(workspace=ws).prefetch_related("links__workflow", "plans").order_by("slug")
    return qs if has_perm(request.user, ws, ADMINISTER) else qs.filter(status=Product.Status.PUBLISHED)


def _cache_path(product: Product, workflow_slug: str) -> str:
    return f"{docs._base_path(product)}/workflows/{workflow_slug}/cache/"


def _workflow_row(wf) -> dict:
    row = {"slug": wf.slug, "name": wf.name, "publishes_cache": bool(wf.cache_key)}
    if wf.cache_key:
        row["cache_ttl_seconds"] = wf.cache_ttl_seconds
        row["cache_sensitive"] = wf.cache_sensitive  # sensible : la lecture par clé de souscription est refusée
    return row


def _plan_row(pl) -> dict:
    return {
        "slug": pl.slug,
        "name": pl.name,
        "per_minute": pl.per_minute,
        "per_day": pl.per_day,
        "approval": pl.approval,
        "environments": pl.environments,
    }


def _product_row(p: Product) -> dict:
    links = sorted(p.links.all(), key=lambda lk: lk.workflow.slug)
    return {
        "slug": p.slug,
        "name": p.name,
        "description": p.description,
        "status": p.status,
        "workflows": [_workflow_row(lk.workflow) for lk in links],
        "plans": [_plan_row(pl) for pl in p.plans.all()],
    }


def list_api_products(request, ws, args):
    """Les produits de l'API store de l'espace : workflows exposés (dont ceux qui publient un résultat en cache) et plans."""
    rows = [_product_row(p) for p in _products(request, ws)]
    return _ok({"total": len(rows), "products": rows, "extension": "apistore", "writes": "interface seulement"})


def _endpoint_row(ep: dict) -> dict:
    row = {k: ep.get(k) for k in ENDPOINT_KEYS if ep.get(k) not in (None, [])}
    params = [{k: pr.get(k) for k in PARAM_KEYS if pr.get(k) is not None} for pr in ep.get("parameters") or []]
    if params:
        row["parameters"] = params
    if ep.get("request_example") is not None:
        row["request_example"] = ep["request_example"]
    return row


def get_api_product(request, ws, args):
    """Un produit : ses routes, leurs paramètres, les plans et la façon de s'authentifier ; rien qui permette d'appeler à sa place."""
    slug = args.get("slug")
    if not isinstance(slug, str) or not slug:
        raise Http404()
    product = _products(request, ws).filter(slug=slug).first()
    if product is None:
        raise Http404()  # inexistant ou hors de vue : même réponse
    doc = docs.build(product)
    endpoints = [_endpoint_row(ep) for ep in doc["endpoints"]]
    for lk in sorted(product.links.all(), key=lambda x: x.workflow.slug):
        wf = lk.workflow
        if wf.cache_key and not wf.cache_sensitive:
            endpoints.append(
                {
                    "id": f"cache-{wf.slug}",
                    "kind": "cache",
                    "title": f"Dernier résultat de {wf.name}",
                    "workflow": wf.slug,
                    "method": "GET",
                    "path": _cache_path(product, wf.slug),
                    "environments": doc["environments"],
                    "parameters": [
                        {
                            "name": "environment",
                            "type": "texte (paramètre d'URL)",
                            "required": True,
                            "enum": doc["environments"],
                        },
                        {
                            "name": "q",
                            "type": "texte (paramètre d'URL)",
                            "required": False,
                            "description": "Recherche côté serveur : ne garde que les éléments des listes de la valeur qui contiennent ce texte (sans tenir compte de la casse). Compte comme une lecture.",
                        },
                        {
                            "name": "fields",
                            "type": "chemins pointés séparés par des virgules (paramètre d'URL)",
                            "required": False,
                            "description": "Avec q : ne chercher que dans ces champs des éléments (5 au plus, 4 niveaux : `name`, `config.vlan`, `interfaces.nom` à travers objets et tableaux).",
                        },
                        {
                            "name": "in",
                            "type": "chemins pointés séparés par des virgules (paramètre d'URL)",
                            "required": False,
                            "description": "Avec q : ne filtrer que ces listes (`reseaux`, `inventaire.reseaux`) ; les autres sont rendues telles quelles.",
                        },
                    ],
                    "description": "Lit sans rien lancer ce que le workflow a publié dans le cache nommé ; 404 `no_cache` s'il n'a jamais tourné ou si l'entrée est périmée. Réponse : `value` (la valeur publiée) ; avec `q`, `filter` {q, total, kept, fields?, in?}.",
                }
            )
    return _ok(
        {
            "product": _product_row(product),
            "base_path": doc["base_path"],
            "auth": {
                "scheme": "Bearer",
                "header": "Authorization: Bearer fxs_…",
                "who": "La clé d'une souscription : une personne la demande, la fait approuver et l'émet dans l'interface « API store ». Un assistant ne peut ni souscrire ni émettre de clé.",
            },
            "environments": doc["environments"],
            "endpoints": endpoints,
            "unavailable_workflows": doc["unavailable"],
            "errors": doc["errors"],
            "mcp_path": doc["mcp"]["path"],
        }
    )


def read_tools() -> dict:
    return {
        "list_api_products": (
            _spec(
                "list_api_products",
                "Lister les produits de l'API store",
                "L'API store expose des workflows à des consommateurs externes, par des clés de souscription, des plans et des quotas. Liste les produits de l'espace : "
                "workflows exposés (avec ceux qui publient leur dernier résultat dans le cache nommé, lisible par un simple GET) et plans (limites, environnements, approbation). "
                "Lecture seule : produits, plans, souscriptions et clés se gèrent dans l'interface, jamais ici. Les produits non publiés ne sont jamais visibles par un jeton de conception.",
            ),
            list_api_products,
        ),
        "get_api_product": (
            _spec(
                "get_api_product",
                "Lire un produit de l'API store",
                "Le détail d'un produit : routes (lancer un workflow, suivre une exécution, lire le dernier résultat en cache), paramètres, exemples de corps, plans, "
                "environnements et erreurs possibles. Utile pour écrire un formulaire ou un workflow qui consomme ce produit. Aucune clé, aucun consommateur.",
                {"slug": SLUG},
                ["slug"],
            ),
            get_api_product,
        ),
    }
