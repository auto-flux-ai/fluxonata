"""Cookie jar of a run (ADR 0046): what an HTTP step needs to call an API that keeps its session in a cookie.

This module is pure (no database, no network): it reads `Set-Cookie` lines, keeps the cookies as plain dicts and builds the
`Cookie` header of a request. Storage (encrypted, per run and per connection) is in `runs.models.RunCookieJar` /
`runs.cookie_store`. The rules are stricter than RFC 6265 on purpose:

- a cookie is sent back ONLY to the origin that issued it (scheme + host + port), never to a sibling host or another port;
- `Domain` must cover the issuing host (otherwise the cookie is refused), `Path` is a prefix match, `Secure` cookies are never
  sent over plain HTTP, `Max-Age` wins over `Expires`, an expired or `Max-Age<=0` cookie deletes the stored one;
- bounded sizes: 20 cookies per jar, 4096 characters per cookie, 8192 characters of `Cookie` header.

Nothing here logs: a cookie value must never reach a log line, an event or an error message."""

import ipaddress
import re
import time
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

MAX_COOKIES = 20
MAX_COOKIE_CHARS = 4096
MAX_HEADER_CHARS = 8192
Cookie = dict  # {name, value, origin, domain, host_only, path, secure, expires (epoch seconds or None), created}


JAR_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")


def parse_jar_setting(value) -> tuple[str, str] | None:
    """The `cookie_jar` field of a step as (mode, jar name): « none » -> ("none", ""), « run » -> ("run", ""),
    « run:<name> » -> ("run", name) (a jar of its own, to keep two sessions of the same connection apart; the name is
    1-32 characters among a-z, 0-9, « _ » and « - »). None when the value is not one of these."""
    if value in (None, "none"):
        return "none", ""
    if value == "run":
        return "run", ""
    if isinstance(value, str) and value.startswith("run:") and JAR_NAME.fullmatch(value[4:]):
        return "run", value[4:]
    return None


def origin_of(url: str) -> str | None:
    """`scheme://host:port` (lower case, default port made explicit), or None for an address that is not http(s)."""
    try:
        parts = urlsplit(url)
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    return f"{parts.scheme}://{parts.hostname.lower()}:{port}"


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def _default_path(url_path: str) -> str:
    if not url_path.startswith("/") or url_path.count("/") == 1:
        return "/"
    return url_path[: url_path.rindex("/")]


def _expiry(attrs: dict, now: float) -> float | None:
    """Epoch expiry from `Max-Age` (priority) or `Expires`; None = session cookie (lives as long as the run)."""
    if "max-age" in attrs:
        try:
            return now + int(attrs["max-age"])
        except ValueError:
            pass  # an unreadable Max-Age is ignored, as browsers do
    if attrs.get("expires"):
        try:
            return parsedate_to_datetime(attrs["expires"]).timestamp()
        except (TypeError, ValueError):
            return None
    return None


def parse_set_cookie(line: str, url: str, now: float | None = None) -> Cookie | None:
    """One `Set-Cookie` line received from `url` as a cookie dict; None when it must be ignored (malformed, too big,
    a `Domain` that does not cover the issuing host, an origin that is not http(s)). An expired cookie IS returned: the
    caller uses it to delete the stored one."""
    now = time.time() if now is None else now
    origin = origin_of(url)
    if origin is None or not isinstance(line, str) or len(line) > MAX_COOKIE_CHARS or "\n" in line or "\r" in line:
        return None
    first, *rest = [part.strip() for part in line.split(";")]
    name, sep, value = first.partition("=")
    name, value = name.strip(), value.strip()
    if not sep or not name or any(c in name for c in ' \t()<>@,:\\"/[]?={}') or "\x00" in value:
        return None
    attrs: dict[str, str] = {}
    for item in rest:
        key, _, val = item.partition("=")
        attrs[key.strip().lower()] = val.strip()
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    domain, host_only = host, True
    if attrs.get("domain"):
        wanted = attrs["domain"].lstrip(".").lower()
        if _is_ip(host) and wanted != host:
            return None
        if wanted != host and not host.endswith("." + wanted):
            return None
        domain, host_only = wanted, False
    path = attrs.get("path", "")
    return {
        "name": name,
        "value": value,
        "origin": origin,
        "domain": domain,
        "host_only": host_only,
        "path": path if path.startswith("/") else _default_path(parts.path or "/"),
        "secure": "secure" in attrs,
        "expires": _expiry(attrs, now),
        "created": now,
    }


def _key(cookie: Cookie) -> tuple:
    return cookie["name"], cookie["origin"], cookie["domain"], cookie["path"]


def _live(cookie: Cookie, now: float) -> bool:
    return cookie["expires"] is None or cookie["expires"] > now


def merge(jar: list[Cookie], received: list[Cookie], now: float | None = None) -> list[Cookie]:
    """The jar after `received` cookies: same (name, origin, domain, path) replaces, an expired one deletes, expired
    cookies are dropped, and the oldest go first when the jar is full. Pure: returns a new list."""
    now = time.time() if now is None else now
    kept = {_key(c): c for c in jar if _live(c, now)}
    for cookie in received:
        if _live(cookie, now):
            kept[_key(cookie)] = cookie
        else:
            kept.pop(_key(cookie), None)
    ordered = sorted(kept.values(), key=lambda c: c["created"])
    return ordered[-MAX_COOKIES:]


def _path_matches(cookie_path: str, request_path: str) -> bool:
    if request_path == cookie_path:
        return True
    prefix = cookie_path if cookie_path.endswith("/") else cookie_path + "/"
    return request_path.startswith(prefix)


def header_for(jar: list[Cookie], url: str, now: float | None = None) -> str | None:
    """The `Cookie` header value for a request to `url`, or None when no cookie applies."""
    now = time.time() if now is None else now
    origin = origin_of(url)
    if origin is None:
        return None
    parts = urlsplit(url)
    path = parts.path or "/"
    chosen = [
        c
        for c in jar
        if c["origin"] == origin
        and _live(c, now)
        and _path_matches(c["path"], path)
        and (parts.scheme == "https" or not c["secure"])
    ]
    chosen.sort(key=lambda c: (-len(c["path"]), c["created"]))
    pairs: list[str] = []
    size = 0
    for c in chosen:  # whole cookies only: a cut cookie would be sent as a wrong value
        pair = f"{c['name']}={c['value']}"
        if size + len(pair) + 2 > MAX_HEADER_CHARS:
            break
        pairs.append(pair)
        size += len(pair) + 2
    return "; ".join(pairs) or None


def values(jar: list[Cookie]) -> list[str]:
    """The cookie values, to be masked wherever the response of a step is kept."""
    return [c["value"] for c in jar if c.get("value")]
