"""The « Requête HTTP (sans authentification) » step: calls a public web address directly, with no connection.

Same engine as the « Requête HTTP » step (`http_node`: methods, query, headers, JSON / form / multipart / file bodies, pagination, retries, response file,
timeouts, masking, the worker), but the address is written in the step and NOTHING is added to the request: no token, no key, no signature. Because
there is no credential to protect, an `Authorization`, `Cookie` or `Proxy-Authorization` header is refused (the same list as the other HTTP step), an
address cannot carry a user name or a password (`https://user:pass@…`), and a secret has no place here: use a connection for a service that asks for
one. Every call still goes through `core.netsec` (no private or internal address unless the operator allowed it, redirects re-checked, pinned
address). Runs in a worker; `mode: test` sends nothing."""

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from . import http_node
from .http_node import HttpStepError

MAX_URL = 2000


def clean_url(raw) -> str:
    """The address as written: http(s), a host, no user name or password, no space or line break."""
    url = str(raw or "").strip()
    parts = urlsplit(url) if url else None
    if (
        parts is None
        or parts.scheme.lower() not in ("http", "https")
        or not parts.hostname
        or len(url) > MAX_URL
        or any(c in url for c in " \t\r\n\\")
    ):
        raise HttpStepError(
            "HTTP_CONFIG",
            "Indiquez l'adresse complète du service (http:// ou https://, sans espace, 2000 caractères au plus).",
        )
    if parts.username is not None or parts.password is not None:
        raise HttpStepError(
            "HTTP_CONFIG",
            "L'adresse ne peut pas contenir d'identifiant ni de mot de passe : pour un service qui demande une authentification, utilisez une connexion.",
        )
    return url


def with_query(url: str, query) -> str:
    """The address plus the `query` object (a list gives a repeated parameter); parameters already in the address are kept."""
    if not isinstance(query, dict):
        raise HttpStepError("HTTP_CONFIG", "Les paramètres de requête doivent former un objet.")
    pairs = [(str(k), str(item)) for k, v in query.items() for item in (v if isinstance(v, (list, tuple)) else [v])]
    if not pairs:
        return url
    parts = urlsplit(url)
    merged = [*parse_qsl(parts.query, keep_blank_values=True), *pairs]
    return urlunsplit(parts._replace(query=urlencode(merged)))


def prepare(node: dict, resolve, ctx: dict, workspace_id, environment_id) -> dict:
    """Template resolution + checks. Returns the job spec (no secret in it). Raises HttpStepError."""
    url = clean_url(resolve(node.get("url", ""), ctx))
    fields = http_node._fields(
        {k: v for k, v in node.items() if k not in ("integration", "operation", "params")}, resolve, ctx
    )
    method = str(fields["method"]).upper()
    if method not in http_node.METHODS:
        raise HttpStepError("HTTP_CONFIG", f"Méthode inconnue : {method}.")
    if node.get("cookie_jar") not in (None, "none"):
        raise HttpStepError(
            "HTTP_CONFIG", "Jar de cookies : réservé à l'étape « Requête HTTP » (il est lié à une connexion)."
        )
    url = with_query(url, fields["query"])
    clean = http_node._clean_headers(fields["headers"])
    raw, body_file, parts = http_node._request_body(fields, clean)
    if node.get("response_file") and (node.get("pagination") or fields.get("pagination")):
        raise HttpStepError("HTTP_CONFIG", "Une réponse enregistrée comme fichier ne peut pas être paginée.")
    timeout = node.get("timeout_seconds")
    return {
        "pagination": http_node._pagination(node.get("pagination") or fields.get("pagination")),
        "fail_if": fields.get("fail_if"),
        "sample": fields.get("sample"),
        "retry": http_node._retry(node.get("retry")),
        "mode": "reel" if node.get("mode") == "reel" else "test",
        "connection": None,  # no connection: nothing is added to the request
        "method": method,
        "url": url,
        "headers": clean,
        "body": raw,
        "body_file": body_file,
        "parts": parts,
        "save_file": http_node._save_file(node),
        "timeout": timeout if isinstance(timeout, int) and 1 <= timeout <= 60 else 15,
        "fail_on_status": node.get("fail_on_status") is not False,
    }


def simulated_output(spec: dict) -> dict:
    return http_node.simulated_output(spec)
