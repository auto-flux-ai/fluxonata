"""The « Requête HTTP » step: calls a service through a CONNECTION (base address + secret token set up by someone allowed
to manage connections). Nothing is called from the web process and nothing from the orchestrator: the orchestrator only
turns the step's templates into a checked request (`prepare`), a worker thread sends it (`execute`).

Safety rules, all server-side:
- the address is the connection's base address plus a path that must start with « / » (the host cannot be changed by the
  workflow author), every call goes through `core.netsec.safe_request` (public addresses only unless allowlisted by the
  platform administrator, no redirect followed, validated IP pinned);
- the token is read from the vault by the worker at send time, sent as `Authorization: Bearer …`, never stored on the
  step and masked in what comes back; headers that carry identity or framing cannot be set by the workflow;
- `mode: test` sends nothing: the output is marked `simulated`."""

import importlib
import json
import logging
import time
import uuid
from datetime import datetime, timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from audit.models import record
from core import netsec
from vault import lookup
from vault.external import ExternalVaultError
from vault.injection import mask_text

from . import cookie_jar, cookie_store, files
from .models import StepRun

log = logging.getLogger("fluxonata.http")
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
FORBIDDEN_HEADERS = {
    "authorization",
    "host",
    "cookie",
    "set-cookie",
    "content-length",
    "transfer-encoding",
    "connection",
    "proxy-authorization",
    "x-forwarded-for",
}
MAX_BODY = 256 * 1024
MAX_RESPONSE = 256 * 1024
MAX_FILE = files.MAX_FILE
MAX_HEADERS = 20
MAX_ITEMS = 5000
MAX_PAGES = 50
LEASE = timedelta(seconds=150)
SIMULATED = {"status": 200, "ok": True, "headers": {}, "body": {}, "simulated": True}


class HttpStepError(Exception):
    def __init__(self, code: str, message: str, next_step: str = "Corrigez la configuration de l'étape."):
        super().__init__(message)
        self.code, self.message, self.next_step = code, message, next_step


def find_connection(workspace_id, environment_id, name):
    from vault.auth import HTTP_KINDS
    from vault.models import Connection

    return (
        Connection.objects.select_related("secret")
        .filter(workspace_id=workspace_id, name=name, kind__in=HTTP_KINDS)
        .filter(Q(environment_id=environment_id) | Q(environment__isnull=True))
        .order_by(F("environment_id").desc(nulls_last=True))
        .first()
    )


def _target_url(base: str, path: str, query) -> str:
    """Connection address + path + query; the path cannot change the host."""
    if not path.startswith("/") or any(c in path for c in "\\\r\n \t") or "@" in path.split("?")[0].split("/")[0]:
        raise HttpStepError(
            "HTTP_CONFIG", "Le chemin doit commencer par « / » et ne contenir ni espace ni retour ligne."
        )
    if not isinstance(query, dict):
        raise HttpStepError("HTTP_CONFIG", "Les paramètres de requête doivent former un objet.")
    url = (
        base if path == "/" and urlsplit(base).path not in ("", "/") else base + path
    )  # « / » = the connection address itself
    if query:
        pairs = [
            (str(k), str(item))
            for k, v in query.items()
            for item in (v if isinstance(v, (list, tuple)) else [v])  # une liste : un paramètre répété (?nom=a&nom=b)
        ]
        if pairs:
            url += ("&" if "?" in path else "?") + urlencode(pairs)
    if urlsplit(url).hostname != urlsplit(base).hostname:
        raise HttpStepError("HTTP_CONFIG", "Le chemin ne peut pas changer l'hôte de la connexion.")
    return url


def _clean_headers(headers) -> dict:
    if not isinstance(headers, dict) or len(headers) > MAX_HEADERS:
        raise HttpStepError("HTTP_CONFIG", f"Les en-têtes doivent former un objet de {MAX_HEADERS} entrées au plus.")
    clean = {}
    for k, v in headers.items():
        name, value = str(k).strip(), str(v)
        if not name.replace("-", "").isalnum() or name.lower() in FORBIDDEN_HEADERS or "\n" in value or "\r" in value:
            raise HttpStepError("HTTP_CONFIG", f"En-tête interdit ou invalide : « {name} ».")
        clean[name] = value[:1000]
    return clean


def _encoded_body(body, body_format: str, clean: dict) -> str:
    if body_format == "form" and isinstance(body, dict):
        clean.setdefault("Content-Type", "application/x-www-form-urlencoded")
        return urlencode({k: str(v) for k, v in body.items()})
    if isinstance(body, (dict, list)):
        clean.setdefault("Content-Type", "application/json")
        return json.dumps(body, ensure_ascii=False)
    return str(body)


def _request_body(fields: dict, clean: dict) -> tuple[str | None, str | None, dict | None]:
    """(raw body, body file id, parts built by the worker); sets the Content-Type in `clean` when it is implied."""
    body, body_format = fields["body"], fields["body_format"]
    if body_format == "file":
        body_file = files.file_id_of(fields.get("file"))
        if body_file is None:
            raise HttpStepError("HTTP_CONFIG", "Corps « fichier » : indiquez le fichier (sortie « file » d'une étape).")
        return None, body_file, None
    if body_format == "multipart":
        if any(isinstance(f, dict) and f.get("file") for f in (fields.get("files") or [])):
            # built by the worker: it reads the files
            return None, None, {"fields": body, "files": _check_parts(fields.get("files"))}
        boundary, raw = multipart(body, fields.get("files"))
        clean["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        return raw, None, None
    if body is None:
        return None, None, None
    raw = _encoded_body(body, body_format, clean)
    if len(raw.encode()) > MAX_BODY:
        raise HttpStepError("HTTP_CONFIG", "Corps de requête trop volumineux (256 Ko au plus).")
    return raw, None, None


MAX_RESPONSE_CAP = 8 * 1024 * 1024  # plafond de « max_response_kb » : la réponse est gardée dans la sortie de l'étape


def _max_response(node: dict) -> int:
    """Taille maximale lue de la réponse : celle de l'étape (en Ko, plafonnée) ou la valeur par défaut."""
    kb = node.get("max_response_kb")
    if isinstance(kb, int) and not isinstance(kb, bool) and kb >= 1:
        return min(kb * 1024, MAX_RESPONSE_CAP)
    return MAX_RESPONSE


def _connection_name(node: dict, resolve, ctx: dict) -> str:
    """Le nom de la connexion, éventuellement une expression (« {{ inputs.connexion }} ») résolue à l'exécution."""
    raw = node.get("connection", "")
    if isinstance(raw, str) and "{{" in raw:
        raw = resolve(raw, ctx)
    name = str(raw if raw is not None else "").strip()
    if len(name) > 120:
        raise HttpStepError("HTTP_CONFIG", "Nom de connexion trop long.")
    return name


def prepare(node: dict, resolve, ctx: dict, workspace_id, environment_id) -> dict:
    """Template resolution + checks. Returns the job spec (no secret in it). Raises HttpStepError."""
    cname = _connection_name(node, resolve, ctx)
    conn = find_connection(workspace_id, environment_id, cname)
    base = str((conn.config or {}).get("base_url", "")).rstrip("/") if conn else ""
    if conn is None or not base:
        raise HttpStepError(
            "CONNECTION_MISSING",
            f"Connexion « {cname} » introuvable pour cet environnement (type « Service HTTP »).",
            "Créez la connexion dans Connexions, avec son adresse de base.",
        )
    fields = _fields(node, resolve, ctx)
    method = str(fields["method"]).upper()
    if method not in METHODS:
        raise HttpStepError("HTTP_CONFIG", f"Méthode inconnue : {method}.")
    url = _target_url(base, str(fields["path"]), fields["query"])
    clean = _clean_headers(fields["headers"])
    raw, body_file, parts = _request_body(fields, clean)
    if node.get("response_file") and (node.get("pagination") or fields.get("pagination")):
        raise HttpStepError("HTTP_CONFIG", "Une réponse enregistrée comme fichier ne peut pas être paginée.")
    timeout = node.get("timeout_seconds")
    mode, jar_name = _cookie_jar_setting(node)
    jar = ({"cookie_jar": "run"} | ({"cookie_jar_name": jar_name} if jar_name else {})) if mode == "run" else {}
    return {
        **jar,
        "pagination": _pagination(node.get("pagination") or fields.get("pagination")),
        "fail_if": fields.get("fail_if"),
        "sample": fields.get("sample"),
        "retry": _retry(node.get("retry")),
        "mode": "reel" if node.get("mode") == "reel" else "test",
        "max_bytes": _max_response(node),
        "connection": conn.name,
        "method": method,
        "url": url,
        "headers": clean,
        "body": raw,
        "body_file": body_file,
        "parts": parts,
        "save_file": _save_file(node),
        "timeout": timeout if isinstance(timeout, int) and 1 <= timeout <= 60 else 15,
        "fail_on_status": node.get("fail_on_status") is not False,
    }


def _cookie_jar_setting(node: dict) -> tuple[str, str]:
    """`cookie_jar`: « none » (default, nothing changes), « run » (the cookies received are sent back to the same
    connection and origin by the next steps of the same run) or « run:<name> » (a jar of its own, to keep two sessions
    of one connection apart). Their values are never readable by the workflow. Returns (mode, jar name)."""
    parsed = cookie_jar.parse_jar_setting(node.get("cookie_jar", "none"))
    if parsed is None:
        raise HttpStepError("HTTP_CONFIG", "Jar de cookies : « none » (défaut), « run » ou « run:<nom> ».")
    return parsed


def _fields(node: dict, resolve, ctx: dict) -> dict:
    """The request parts: written by hand in the step, or produced by an integration's operation from the filled-in
    parameters (the description lives in `catalog.integrations`, so a fix to it reaches every workflow)."""
    if node.get("integration"):
        from catalog import integrations

        _, op = integrations.find(str(node["integration"]), str(node.get("operation", "")))
        if op is None:
            raise HttpStepError("HTTP_CONFIG", "Intégration ou opération inconnue : mettez le workflow à jour.")
        try:
            return integrations.render(op, resolve(node.get("params") or {}, ctx))
        except ValueError as exc:
            raise HttpStepError("HTTP_CONFIG", str(exc)) from None
    body = resolve(node["body"], ctx) if node.get("body") not in (None, "") else None
    return {
        "method": node.get("method") or "GET",
        "path": resolve(node.get("path", "/"), ctx),
        "query": resolve(node.get("query") or {}, ctx),
        "headers": resolve(node.get("headers") or {}, ctx),
        "body": body,
        "body_format": node.get("body_format")
        if node.get("body_format") in ("json", "form", "multipart", "file")
        else "json",
        "file": resolve(node.get("file"), ctx) if node.get("file") else None,
        "files": resolve(node.get("files") or [], ctx),
        "pagination": None,
        "fail_if": None,
        "sample": None,
    }


def multipart(fields, files) -> tuple[str, str]:
    """A multipart/form-data body made of text fields and TEXT files (no binary content): `files` is a list of
    {field, filename, content, content_type}. Header-breaking characters are refused."""
    import uuid

    if fields is not None and not isinstance(fields, dict):
        raise HttpStepError("HTTP_CONFIG", "Les champs d'un envoi multipart doivent former un objet.")
    if not isinstance(files, list) or len(files) > 10 or not all(isinstance(f, dict) for f in files):
        raise HttpStepError("HTTP_CONFIG", "Fichiers : une liste de 10 objets au plus {field, filename, content}.")

    def ok(v: str) -> str:
        if any(c in v for c in '\r\n"'):
            raise HttpStepError("HTTP_CONFIG", "Nom de champ ou de fichier invalide (guillemet ou retour ligne).")
        return v

    boundary = "fluxonata-" + uuid.uuid4().hex
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{ok(str(k))}"\r\n\r\n{v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}\r\n'
        for k, v in (fields or {}).items()
    ]
    for f in files:
        ctype = str(f.get("content_type") or "text/plain; charset=utf-8")
        if "\r" in ctype or "\n" in ctype:
            raise HttpStepError("HTTP_CONFIG", "Type de contenu invalide.")
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{ok(str(f.get("field", "file")))}"; filename="{ok(str(f.get("filename", "fichier.txt")))}"\r\n'
            f"Content-Type: {ctype}\r\n\r\n{f.get('content', '')}\r\n"
        )
    return boundary, "".join(parts) + f"--{boundary}--\r\n"


def _check_parts(raw) -> list:
    if not isinstance(raw, list) or len(raw) > 10 or not all(isinstance(f, dict) for f in raw):
        raise HttpStepError(
            "HTTP_CONFIG", "Fichiers : une liste de 10 objets au plus {field, filename, content ou file}."
        )
    out = []
    for f in raw:
        item: dict[str, str | None] = {k: str(f[k])[:200] for k in ("field", "filename", "content_type") if f.get(k)}
        if f.get("file"):
            item["file_id"] = files.file_id_of(f["file"])
            if item["file_id"] is None:
                raise HttpStepError("HTTP_CONFIG", "Fichier joint : référence invalide (sortie « file » d'une étape).")
        else:
            item["content"] = str(f.get("content", ""))
        out.append(item)
    return out


def _save_file(node: dict) -> dict | None:
    """`response_file`: keep the answer's bytes as a file of the run (output `file`) instead of reading it as text."""
    raw = node.get("response_file")
    if not raw:
        return None
    return {"name": files.safe_name(raw.get("name") if isinstance(raw, dict) else None, "reponse")}


def multipart_bytes(fields, parts: list, load) -> tuple[str, bytes]:
    """A multipart/form-data body with text fields and files: a part has `content` (text) or `file_id` (read with `load`)."""
    import uuid

    if fields is not None and not isinstance(fields, dict):
        raise HttpStepError("HTTP_CONFIG", "Les champs d'un envoi multipart doivent former un objet.")

    def ok(v: str) -> str:
        if any(c in v for c in '\r\n"'):
            raise HttpStepError("HTTP_CONFIG", "Nom de champ ou de fichier invalide (guillemet ou retour ligne).")
        return v

    boundary = "fluxonata-" + uuid.uuid4().hex
    out = b""
    for k, v in (fields or {}).items():
        text = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
        out += f'--{boundary}\r\nContent-Disposition: form-data; name="{ok(str(k))}"\r\n\r\n{text}\r\n'.encode()
    for p in parts:
        ctype, data, name = str(p.get("content_type") or ""), None, p.get("filename")
        if p.get("file_id"):
            f = load(p["file_id"])
            data, ctype, name = bytes(f.data), ctype or f.content_type, name or f.name
        else:
            data, ctype, name = (
                str(p.get("content", "")).encode(),
                ctype or "text/plain; charset=utf-8",
                name or "fichier.txt",
            )
        if "\r" in ctype or "\n" in ctype:
            raise HttpStepError("HTTP_CONFIG", "Type de contenu invalide.")
        out += (
            f'--{boundary}\r\nContent-Disposition: form-data; name="{ok(str(p.get("field", "file")))}"; '
            f'filename="{ok(str(name))}"\r\nContent-Type: {ctype}\r\n\r\n'.encode()
            + data
            + b"\r\n"
        )
    return boundary, out + f"--{boundary}--\r\n".encode()


def _pagination(raw) -> dict | None:
    if not raw:
        return None
    if not isinstance(raw, dict) or raw.get("type") not in ("page", "offset", "cursor", "link"):
        raise HttpStepError("HTTP_CONFIG", "Pagination : type « page », « offset », « cursor » ou « link ».")
    out = {"type": raw["type"]}
    pages = raw.get("max_pages", 10)
    out["max_pages"] = pages if isinstance(pages, int) and 1 <= pages <= MAX_PAGES else 10
    for key in ("items_path", "page_param", "offset_param", "cursor_param", "size_param", "next_path"):
        if isinstance(raw.get(key), str) and raw[key].strip():
            out[key] = raw[key].strip()[:80]
    for key in ("page_size", "page_start"):
        if isinstance(raw.get(key), int) and 0 <= raw[key] <= 10000:
            out[key] = raw[key]
    if out["type"] == "cursor" and "next_path" not in out:
        raise HttpStepError("HTTP_CONFIG", "Pagination par curseur : indiquez où lire le curseur suivant (next_path).")
    return out


def _retry(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    attempts, backoff = raw.get("max_attempts"), raw.get("backoff_seconds", 2)
    if not isinstance(attempts, int) or not 2 <= attempts <= 6:
        return None
    return {
        "max_attempts": attempts,
        "backoff_seconds": backoff if isinstance(backoff, int) and 1 <= backoff <= 300 else 2,
    }


RETRY_STATUS = {429, 503}
IDEMPOTENT = {"GET", "PUT", "DELETE"}


def retry_delay(spec: dict, attempt: int, error: dict | None, result: dict | None) -> float | None:
    """Seconds to wait before the next try, or None when this outcome is not retried. Network errors are retried only for
    idempotent methods (a POST may have been received); 429/503 are retried for every method (the service did not process)."""
    cfg = spec.get("retry")
    if not cfg or attempt >= cfg["max_attempts"]:
        return None
    if error is not None:
        ok = error.get("code") == "HTTP_ERROR" and spec["method"] in IDEMPOTENT
    else:
        ok = result is not None and (
            result["status"] in RETRY_STATUS or (result["status"] >= 500 and spec["method"] in IDEMPOTENT)
        )
    if not ok:
        return None
    wait = cfg["backoff_seconds"] * (2 ** (attempt - 1))
    return float(min(300, max(wait, (result or {}).get("retry_after", 0))))


def simulated_output(spec: dict) -> dict:
    sample = spec.get("sample")
    if spec.get("save_file"):
        stub = {"file_id": None, "name": spec["save_file"]["name"], "size": 0, "content_type": "", "sha256": ""}
        return {**SIMULATED, "body": None, "file": stub, "request": {"method": spec["method"], "url": spec["url"]}}
    return {
        **SIMULATED,
        "body": sample if sample is not None else {},
        "request": {"method": spec["method"], "url": spec["url"]},
    }


def queue(sr: StepRun, spec: dict) -> None:
    sr.status = StepRun.Status.WAITING
    sr.http_job = {"state": "queued", "spec": spec, "claimed_at": None, "result": None, "error": None}
    sr.save()


# ------------------------------------------------------------------------------------------------ worker side
def claim_next() -> StepRun | None:
    with transaction.atomic():
        sr = (
            StepRun.objects.select_for_update(skip_locked=True)
            .select_related("run__workspace")
            .filter(
                node_type__in=("http", "http_public", "sql", "ldap", "sftp", "smtp", "ssh", "vault", "feed"),
                status=StepRun.Status.WAITING,
                http_job__state="queued",
            )
            .filter(Q(http_job__not_before__isnull=True) | Q(http_job__not_before__lte=time.time()))
            .order_by("id")
            .first()
        )
        if sr is None:
            return None
        # `claim` identifies THIS attempt for good (`claimed_at` is renewed while a long session runs, so it cannot)
        sr.http_job = {
            **(sr.http_job or {}),
            "state": "running",
            "claimed_at": timezone.now().isoformat(),
            "claim": uuid.uuid4().hex,
        }
        sr.save(update_fields=["http_job"])
        return sr


def _mask(value, secrets: list):
    if isinstance(value, str):
        return mask_text(value, [secret for secret in secrets if secret and len(secret) >= 4])
    if isinstance(value, dict):
        return {k: _mask(v, secrets) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask(v, secrets) for v in value]
    return value


def _with_query(url: str, extra: dict) -> str:
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k not in extra]
    query += [(k, str(v)) for k, v in extra.items()]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def _dig(value, path: str):
    for key in [k for k in (path or "").split(".") if k]:
        if isinstance(value, dict):
            value = value.get(key)
        elif isinstance(value, list) and key.isdigit() and int(key) < len(value):
            value = value[int(key)]
        else:
            return None
    return value


def _decode_body(raw: bytes, ctype: str, limit: int):
    """The response body as data: JSON, last event of a stream, XML as data, otherwise the text."""
    text = raw[:limit].decode("utf-8", "replace").replace("\x00", "\ufffd")  # PostgreSQL JSON refuses NUL
    kind = ctype.lower()
    if "json" in kind:
        try:
            return json.loads(text)
        except ValueError:
            return text
    if "event-stream" in kind:
        last = sse_last_json(text)
        return text if last is None else last
    if "xml" in kind and len(raw) <= limit:
        data = xml_to_data(text)
        return text if data is None else data
    return text


GIST = 300  # characters kept of an HTML error page


def _html_gist(text: str) -> str:
    """What a person needs of an HTML error page: its title and the beginning of its text, not the whole markup."""
    import html
    import re

    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", text)
    title = re.search(r"(?is)<title[^>]*>(.*?)</title>", text)
    text = re.sub(r"(?is)<title[^>]*>.*?</title>", " ", text)
    plain = " ".join(html.unescape(re.sub(r"(?s)<[^>]+>", " ", text)).split())
    head = " ".join(html.unescape(title.group(1)).split()) if title else ""
    gist = plain if not head or plain.startswith(head) else f"{head} — {plain}"
    return gist[:GIST] + ("…" if len(gist) > GIST else "")


def _read_body(raw: bytes, status: int, ctype: str, lower: dict, limit: int, secrets: list):
    """(body, headers kept, whether the body is only the gist of an HTML error page)."""
    body = _decode_body(raw, ctype, limit)
    out_headers = {"content-type": ctype[:200]}
    html_error = not 200 <= status < 300 and "html" in ctype.lower() and isinstance(body, str)
    if html_error:  # an error page is markup nobody reads: its title and first words say what happened
        body = _html_gist(body)
    if lower.get("location"):  # a redirection shows where it leads (a login page, another address)
        out_headers["location"] = _mask(lower["location"][:300], secrets)
    if lower.get("etag"):  # the version of what was read: a later write can ask « only if still this one » (If-Match)
        out_headers["etag"] = lower["etag"][:200]
    return body, out_headers, html_error


class _JarSession:
    """The cookie jar of one run for one connection during one step: gives the `Cookie` header of a request, keeps what
    the answer sets, and knows every value to mask. Lives only in the worker's memory, never in a stored spec."""

    def __init__(self, run, connection: str, name: str = ""):
        self.run, self.connection, self.name = run, connection, name
        self.jar = cookie_store.load(run, connection, name)

    def header(self, url: str) -> str | None:
        return cookie_jar.header_for(self.jar, url)

    def absorb(self, lines: list, url: str) -> None:
        received = [c for c in (cookie_jar.parse_set_cookie(line, url) for line in lines) if c]
        if received:
            self.jar = cookie_store.absorb(self.run, self.connection, received, self.name)

    def values(self) -> list:
        return cookie_jar.values(self.jar)


def _mask_cookies(value, values: list):
    """Hides every cookie value in a response. Values of 4+ characters like any secret; a shorter one only as a whole
    word (a 3-letter value is no real secret, and hiding it inside other words would damage the answer)."""
    import re

    if isinstance(value, str):
        long_ones = [v for v in values if len(v) >= 4]
        text = mask_text(value, long_ones) if long_ones else value
        for v in (v for v in values if len(v) < 4):
            text = re.sub(rf"(?<!\w){re.escape(v)}(?!\w)", "***", text)
        return text
    if isinstance(value, dict):
        return {k: _mask_cookies(v, values) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask_cookies(v, values) for v in value]
    return value


def _send(spec: dict, url: str, headers: dict, secrets: list, signer=None) -> tuple[dict | None, dict | None, dict]:
    """One call. Returns (result, error, response headers). `signer` signs this very request (SigV4).
    With a cookie jar (`spec["_jar"]`, never stored) the cookies of the jar are sent and the answer's are kept."""
    session = spec.get("_jar")
    cookie_lines: list = []
    if session is not None and (sent := session.header(url)):
        headers = {**headers, "Cookie": sent}
    result, error, lower = _send_once(spec, url, headers, secrets, signer, cookie_lines if session else None)
    if session is None:
        return result, error, lower
    if cookie_lines:
        session.absorb(cookie_lines, url)
    if result is not None and "_raw" not in result:
        result = _mask_cookies(result, session.values())
    return result, error, lower


def _send_once(
    spec: dict, url: str, headers: dict, secrets: list, signer=None, set_cookies: list | None = None
) -> tuple[dict | None, dict | None, dict]:
    body_bytes = spec.get("_body_bytes") or (spec["body"].encode() if spec["body"] else None)
    limit = int(spec.get("max_bytes") or MAX_RESPONSE)  # a reading of a service for a form may allow a bigger reply
    if signer is not None:
        headers = signer(spec["method"], url, headers, body_bytes)
    try:
        status, resp_headers, raw = netsec.safe_request(
            spec["method"],
            url,
            headers=headers,
            body=body_bytes,
            timeout=spec["timeout"],
            max_bytes=(MAX_FILE if spec.get("save_file") else limit) + 1,
            ssl_context=netsec.unverified_context() if spec.get("_skip_tls") else None,
            **({"set_cookies": set_cookies} if set_cookies is not None else {}),
        )
    except netsec.UnsafeURL as exc:
        err = {"code": "HTTP_BLOCKED", "message": f"Adresse refusée : {exc}", "next_step": "Vérifiez la connexion."}
        return None, err, {}
    except OSError as exc:  # timeouts, refused connections, TLS errors, DNS
        err = {
            "code": "HTTP_ERROR",
            "message": f"Le service n'a pas répondu ({type(exc).__name__}).",
            "next_step": "Vérifiez que le service est joignable puis relancez.",
        }
        return None, err, {}
    lower = {k.lower(): v for k, v in resp_headers.items()}
    ctype = lower.get("content-type", "")
    if spec.get("save_file") and 200 <= status < 300:  # the bytes are stored by `execute_spec`, never put in the output
        if len(raw) > MAX_FILE:
            err = {
                "code": "FILE_TOO_BIG",
                "message": f"Réponse trop volumineuse ({MAX_FILE // 1024 // 1024} Mo au plus).",
                "next_step": "Demandez un fichier plus petit.",
            }
            return None, err, {}
        result = {
            "status": status,
            "ok": True,
            "headers": {"content-type": ctype[:200]},
            "body": None,
            "simulated": False,
        }
        return {**result, "_raw": raw}, None, lower
    body, out_headers, html_error = _read_body(raw, status, ctype, lower, limit, secrets)
    result = {
        "status": status,
        "ok": 200 <= status < 300,
        "headers": out_headers,
        "body": _mask(body, secrets),
        "simulated": False,
    }
    if html_error:
        result["body_summary"] = True  # the body is an extract of an HTML error page, not the page
    if len(raw) > limit:
        result["truncated"] = True
    if lower.get("retry-after", "").isdigit():
        result["retry_after"] = int(lower["retry-after"])
    return result, None, lower


def sse_last_json(text: str):
    """The JSON of the last `data:` line of a server-sent-events answer (MCP servers may answer that way), or None."""
    for line in reversed(text.splitlines()):
        if line.startswith("data:"):
            try:
                return json.loads(line[5:].strip())
            except ValueError:
                return None
    return None


def xml_to_data(text: str):
    """A small XML document as plain data (tags -> keys, repeated tags -> lists, attributes ignored); None when it is not
    safe or not valid XML. Documents with a DOCTYPE / entities are never parsed (entity-expansion attacks)."""
    from xml.etree import ElementTree  # noqa: S405  (DOCTYPE/ENTITY refused below)

    head = text[:2000].upper()
    if "<!DOCTYPE" in head or "<!ENTITY" in text.upper():
        return None
    try:
        root = ElementTree.fromstring(text)  # noqa: S314 - DOCTYPE et ENTITY refusés ci-dessus ; réponse bornée par max_bytes
    except ElementTree.ParseError:
        return None

    def conv(el):
        kids = list(el)
        if not kids:
            return (el.text or "").strip()
        out: dict = {}
        for k in kids:
            tag = k.tag.split("}")[-1]
            val = conv(k)
            if tag in out:
                out[tag] = out[tag] if isinstance(out[tag], list) else [out[tag]]
                out[tag].append(val)
            else:
                out[tag] = val
        return out

    return {root.tag.split("}")[-1]: conv(root)}


def _next_link(link_header: str) -> str | None:
    for part in link_header.split(","):
        bits = part.split(";")
        if len(bits) > 1 and any(b.strip().replace(" ", "") in ('rel="next"', "rel=next") for b in bits[1:]):
            return bits[0].strip().strip("<>")
    return None


def _origin(url: str) -> tuple[str, str, int] | None:
    """Return a normalized HTTP origin, or None for an unsafe/malformed URL."""
    try:
        parts = urlsplit(url)
        if (
            parts.scheme not in ("http", "https")
            or not parts.hostname
            or parts.username is not None
            or parts.password is not None
        ):
            return None
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        return None
    return parts.scheme, parts.hostname.lower(), port


def _same_origin(left: str, right: str) -> bool:
    origin = _origin(left)
    return origin is not None and origin == _origin(right)


class _Pager:
    """Where the next page is: the request parameters of the current page and how the reading moves on."""

    def __init__(self, pg: dict, url: str):
        self.pg, self.kind, self.url = pg, pg["type"], url
        self.page_no = int(pg.get("page_start", 1))
        self.offset = 0
        self.cursor: object = None
        self.link: str | None = None

    def target(self) -> str:
        pg = self.pg
        extra: dict = {}
        if self.kind == "page":
            extra[pg.get("page_param", "page")] = self.page_no
        elif self.kind == "offset":
            extra[pg.get("offset_param", "offset")] = self.offset
        elif self.kind == "cursor" and self.cursor is not None:
            extra[pg.get("cursor_param", "cursor")] = self.cursor
        if self.kind != "link" and pg.get("page_size"):
            extra[pg.get("size_param", "limit")] = pg["page_size"]
        return self.link if self.kind == "link" and self.link else _with_query(self.url, extra)

    def items(self, body) -> list:
        got = _dig(body, self.pg["items_path"]) if self.pg.get("items_path") else body
        return got if isinstance(got, list) else []

    def advance(self, body, got: list, lower: dict) -> bool:
        """Moves to the next page; False when there is none."""
        if self.kind == "page":
            self.page_no += 1
        elif self.kind == "offset":
            self.offset += len(got)
            return not (self.pg.get("page_size") and len(got) < self.pg["page_size"])
        elif self.kind == "cursor":
            self.cursor = _dig(body, self.pg["next_path"])
            return self.cursor not in (None, "", False)
        elif self.kind == "link":
            self.link = _next_link(lower.get("link", ""))
            return self.link is not None and _same_origin(self.url, self.link)
        return True


def _paginate(spec: dict, url: str, headers: dict, secrets: list, signer=None) -> tuple[dict | None, dict | None]:
    """Reads successive pages and concatenates their items: body = list of items, `pages` = pages read, `truncated` when
    the page limit stopped the reading."""
    pg = spec["pagination"]
    max_pages = pg.get("max_pages", 10)
    pager = _Pager(pg, url)
    items: list = []
    last: dict | None = None
    for n in range(1, max_pages + 1):
        result, error, lower = _send(spec, pager.target(), headers, secrets, signer)
        if error:
            return None, error
        if result is None:
            return None, {"code": "HTTP_ERROR", "message": "Aucune réponse reçue.", "next_step": "Réessayez."}
        last = result
        if not result["ok"]:
            return result, None  # the failing page is returned as it is (status, body)
        got = pager.items(result["body"])
        items += got
        if len(items) > MAX_ITEMS:
            items, last["truncated"] = items[:MAX_ITEMS], True
            break
        if not got or not pager.advance(result["body"], got, lower):
            break
        if n == max_pages:
            last["truncated"] = True
    if last is None:  # inatteignable : max_pages est validé entre 1 et MAX_PAGES ; garde explicite plutôt qu'assertion
        return None, {
            "code": "PAGINATION_EMPTY",
            "message": "Aucune page n'a été lue.",
            "next_step": "Vérifiez la pagination de l'étape.",
        }
    return {**last, "body": items, "pages": n}, None


def _fail_if(rule: dict, result: dict) -> dict | None:
    """Some services answer 200 and put the failure in the body (e.g. Slack `ok: false`): turn it into a failed step."""
    value = _dig(result["body"], rule["path"])
    if rule.get("present"):
        hit = value is not None
    elif "is_not" in rule:  # iTop : `code` vaut 0 quand tout va bien, tout autre code est une erreur
        hit = value is not None and value != rule["is_not"]
    else:
        hit = value == rule.get("is") and value is not None
    if not hit:
        return None
    why = _dig(result["body"], rule.get("message_path", ""))
    return {
        "code": "API_ERROR",
        "message": f"Le service signale une erreur : {str(why)[:200] if why else 'refus sans détail'}.",
        "next_step": "Consultez la réponse du service.",
    }


def execute(sr: StepRun) -> tuple[dict | None, dict | None]:
    """Sends the request of a step. Returns (result, error)."""
    if sr.http_job is None:
        raise ValueError("L'étape n'a pas de requête à envoyer.")
    return execute_spec(sr.http_job["spec"], sr.run.workspace, sr.run.environment_id, sr.run, step_id=sr.node_id)


def _file_error(exc: files.FileError) -> dict:
    return {"code": exc.code, "message": exc.message, "next_step": exc.next_step}


def _attach_files(spec: dict, headers: dict, run) -> dict:
    """Loads the body file / multipart parts of a step (only possible inside a run); returns the spec with the bytes."""
    if spec.get("body_file") or spec.get("parts"):
        if run is None:
            raise files.FileError("FILE_MISSING", "Les fichiers ne sont utilisables que dans une exécution.")
        if spec.get("body_file"):
            f = files.load(run, spec["body_file"])
            spec = {**spec, "_body_bytes": bytes(f.data)}
            if not any(k.lower() == "content-type" for k in headers):
                headers["Content-Type"] = f.content_type
        else:
            boundary, data = multipart_bytes(
                spec["parts"]["fields"], spec["parts"]["files"], lambda fid: files.load(run, fid)
            )
            spec = {**spec, "_body_bytes": data}
            headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        if len(spec["_body_bytes"]) > files.MAX_FILE + 4096:
            raise files.FileError("FILE_TOO_BIG", "Corps de requête trop volumineux (10 Mo au plus).")
    if spec.get("save_file") and run is None:
        raise files.FileError("FILE_MISSING", "Les fichiers ne sont utilisables que dans une exécution.")
    return spec


def _credentials(conn):
    """(credentials, None) or (None, error) when the vault refuses."""
    from vault import auth

    try:
        return auth.credentials(conn), None
    except auth.AuthError as exc:
        return None, {"code": exc.code, "message": exc.message, "next_step": "Vérifiez la connexion dans Connexions."}


def _store_response_file(spec: dict, result: dict, run, step_id: str) -> dict | None:
    """Saves the response bytes as a run file (adds `file` to the result); the error when it cannot be stored."""
    raw = result.pop("_raw")
    try:
        result["file"] = files.save(
            run, step_id, spec["save_file"]["name"], result["headers"].get("content-type", ""), raw
        )
    except files.FileError as exc:
        return _file_error(exc)
    return None


def _audit_request(spec: dict, result: dict, workspace, audit_target, started: float) -> None:
    record(
        "http.request",
        workspace=workspace,
        target=audit_target,
        method=spec["method"],
        host=urlsplit(spec["url"]).hostname,
        status=result["status"],
        pages=result.get("pages", 1),
        ms=int((time.monotonic() - started) * 1000),
    )


def execute_spec(
    spec: dict, workspace, environment_id, audit_target, step_id: str = ""
) -> tuple[dict | None, dict | None]:
    """Sends a prepared request. The secret is read here and never leaves this function."""
    conn, creds, error = _connection_credentials(spec, workspace, environment_id)
    if error:
        return None, error
    headers = {**spec["headers"], **creds.headers}
    url = spec["url"]
    if creds.query:
        url = _with_query(url, creds.query)
    from .models import WorkflowRun

    run = audit_target if isinstance(audit_target, WorkflowRun) else None  # files exist only inside a run
    try:
        spec = _attach_files(spec, headers, run)
    except files.FileError as exc:
        return None, _file_error(exc)
    except HttpStepError as exc:
        return None, {"code": exc.code, "message": exc.message, "next_step": exc.next_step}
    if conn is not None and netsec.skip_tls(conn.config):
        spec = {**spec, "_skip_tls": True}  # the owner of the connection turned certificate verification off
    started = time.monotonic()
    sent_spec, url, headers, secrets, error = _reveal_handles(spec, url, headers, workspace, creds.secrets)
    if error:
        return None, error
    if spec.get("cookie_jar") == "run" and run is not None and spec.get("connection"):
        sent_spec = {
            **sent_spec,
            "_jar": _JarSession(run, spec["connection"], spec.get("cookie_jar_name", "")),
        }  # in memory only: `spec` stays storable
    if spec.get("pagination"):
        result, error = _paginate(sent_spec, url, headers, secrets, creds.signer)
    else:
        result, error, _ = _send(sent_spec, url, headers, secrets, creds.signer)
    if result is None:
        return result, error
    return _finish(spec, result, error, run, step_id, (workspace, audit_target, started))


def _connection_credentials(spec: dict, workspace, environment_id) -> tuple:
    """(connection, credentials, error). A step without connection (« sans authentification ») adds nothing to its request."""
    if spec.get("connection") is None:
        from vault.auth import Credentials

        return None, Credentials(), None
    conn = find_connection(workspace.pk, environment_id, spec["connection"])
    if conn is None:
        return (
            None,
            None,
            {
                "code": "CONNECTION_MISSING",
                "message": "Connexion introuvable.",
                "next_step": "Vérifiez la connexion.",
            },
        )
    creds, error = _credentials(conn)
    return conn, creds, error


def _reveal_handles(spec: dict, url: str, headers: dict, workspace, secrets: list) -> tuple:
    """A « Coffre » step hands over handles, not values: they become values here, for this request only (never stored).
    Returns (spec to send, url, headers, values to mask, error)."""
    url = lookup.decode_in_url(url)
    if not lookup.find_handles([url, headers, spec.get("body")]):
        return spec, url, headers, secrets, None
    try:
        url, from_url = lookup.reveal_in(url, workspace, quote=True)
        (headers, body), revealed = lookup.reveal_in([headers, spec.get("body")], workspace)
    except ExternalVaultError as exc:
        error = {
            "code": exc.code,
            "message": exc.message,
            "next_step": "Vérifiez le coffre, le chemin et les autorisations de l'espace.",
        }
        return spec, url, headers, secrets, error
    return {**spec, "body": body}, url, headers, [*secrets, *revealed, *from_url], None


def _finish(spec: dict, result: dict, error, run, step_id: str, audit: tuple) -> tuple[dict | None, dict | None]:
    """After the send: store the response file, apply `fail_if`, audit the request."""
    if "_raw" in result:
        file_error = _store_response_file(spec, result, run, step_id)
        if file_error:
            return None, file_error
    if error is None and spec.get("fail_if") and result["ok"]:
        error = _fail_if(spec["fail_if"], result)
    _audit_request(spec, result, *audit)
    return result, error


def keep_partial_results(sr: StepRun, result: dict) -> int:
    """Late write of an SSH session's partial results after a CONTROLLED cancellation: the engine already ended the step as CANCELLED while the
    worker was still alive and noticed it. What the session collected (already redacted: sensitive items hidden, known secrets masked) is kept
    on the step. Bound to: this step only, only if it ended CANCELLED, only the claim that produced these results, only if nothing was written
    yet — so another attempt, a terminal status or an existing output is never altered, and the status itself is never touched. A process killed
    outright never gets here: its results are lost and the lease expiry reports the step as interrupted (uncertain). Returns the rows written."""
    claim = (sr.http_job or {}).get("claim")
    if not claim:
        return 0
    return (
        StepRun.objects.filter(pk=sr.pk, status=StepRun.Status.CANCELLED, http_job__claim=claim)
        .filter(Q(output__isnull=True) | Q(output={}))
        .update(output=result)
    )


# the steps that have their own module: its `execute(sr)` does the work (`http` is handled in this module)
_WORKER_MODULES = {
    "sql": "sql_node",
    "smtp": "smtp_node",
    "sftp": "sftp_node",
    "ssh": "ssh_node",
    "vault": "vault_node",
    "feed": "feed_node",
    "ldap": "ldap_node",
}


def process_one() -> bool:
    sr = claim_next()
    if sr is None:
        return False
    try:
        if sr.node_type in _WORKER_MODULES:
            module = importlib.import_module(f"{__package__}.{_WORKER_MODULES[sr.node_type]}")
            result, error = module.execute(sr)
        else:
            result, error = execute(sr)
    except Exception:  # noqa: BLE001
        log.exception("http step %s crashed", sr.pk)
        result, error = None, {"code": "HTTP_ERROR", "message": "Erreur interne pendant l'appel.", "next_step": ""}
    # only a step still waiting for this very call takes the outcome (a cancelled run keeps its own state)
    job = {**(sr.http_job or {}), "state": "done", "result": result, "error": error}
    if sr.node_type == "ssh" and job.get("spec"):
        from . import ssh_node

        job["spec"] = ssh_node.scrub_spec(
            job["spec"]
        )  # whatever happened above: sensitive texts do not stay in the database
    taken = StepRun.objects.filter(pk=sr.pk, status=StepRun.Status.WAITING, http_job__state="running").update(
        http_job=job
    )
    if not taken and sr.node_type == "ssh" and result:
        keep_partial_results(sr, result)
    return True


def lease_expired(job: dict) -> bool:
    at = job.get("claimed_at")
    if not at:
        return False
    return timezone.now() - datetime.fromisoformat(at) > LEASE


def run_loop(worker_id: str, stop=None, poll_seconds: float = 1.0) -> None:
    import threading

    from django.db import close_old_connections

    stop = stop or threading.Event()
    while not stop.is_set():
        close_old_connections()
        try:
            if process_one():
                continue
        except Exception:  # noqa: BLE001
            log.exception("http loop iteration failed")
        stop.wait(poll_seconds)
