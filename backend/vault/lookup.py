"""Looking things up in an external vault from a workflow: search entries by name, read one, and hand over what it holds.

A value read from Vault never goes into a step's output (outputs are stored in clear in the run database). What a step
outputs instead:
- the NAMES of the keys, their kind (certificate, private key, other secret), their length, and, for a CERTIFICATE only
  (public by nature), the PEM and its description (subject, issuer, validity, fingerprint);
- for every key, a HANDLE: `vault-ref:<vault>:<mount>:<path>:<key>:<version>`. A handle is not a secret: it designates a
  value. It is replaced by the value only at the last moment, by the worker, inside an outgoing request (`reveal_in`), after
  the workspace's right on that path was checked again; the revealed text is never stored and is masked in the answer.
Only HashiCorp Vault (KV v2) is supported; several vaults can coexist, each with its own name."""

import json
import re
from datetime import UTC, datetime
from urllib.parse import quote_plus, unquote

from .external import (
    ExternalVaultError,
    allowed,
    clean_path,
    kv_list,
    kv_read,
    require_allowed,
    require_enabled,
)

PREFIX = "vault-ref:"
KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
HANDLE = re.compile(
    r"vault-ref:([A-Za-z0-9._-]+):([A-Za-z0-9._-]+):([A-Za-z0-9._/-]+):([A-Za-z0-9][A-Za-z0-9._-]{0,99}):(\d+)"
)
PEM_BLOCK = re.compile(r"-----BEGIN ([A-Z0-9 ]+)-----.*?-----END \1-----", re.S)
MAX_ENTRIES = 200
MAX_DEPTH = 4
MAX_KEYS = 20
MAX_HANDLES = 20  # per request: a handle costs a call to Vault


def handle(vault: str, mount: str, path: str, key: str, version: int | None) -> str:
    return f"{PREFIX}{vault}:{mount}:{path}:{key}:{int(version or 0)}"


# ----------------------------------------------------------------------------------------------------------- search
def search(cfg, workspace, mount: str, prefix: str, contains: str = "", max_entries: int = MAX_ENTRIES) -> dict:
    """Entries (secrets) under a folder of a KV v2 engine whose NAME contains `contains`. Names only, never a value. The folder
    must be within what the workspace may read; a deeper listing stops at MAX_DEPTH levels and `max_entries` entries."""
    mount = clean_path(mount, "point de montage")
    root = (prefix or "").strip().strip("/")
    if root:
        root = clean_path(root, "préfixe")
    require_allowed(cfg, workspace, mount, (root + "/") if root else "")
    needle = (contains or "").strip().lower()
    found: list[str] = []
    stack = [(root, 0)]
    truncated = False
    while stack and not truncated:
        folder, depth = stack.pop()
        for name in sorted(kv_list(cfg, mount, folder)):
            full = f"{folder}/{name}".strip("/")
            if name.endswith("/"):
                if depth + 1 < MAX_DEPTH:
                    stack.append((full.rstrip("/"), depth + 1))
                continue
            if needle and needle not in name.lower():
                continue
            if not allowed(cfg, workspace, mount, full):
                continue
            if len(found) >= max_entries:
                truncated = True
                break
            found.append(full)
    return {
        "entries": [{"mount": mount, "path": p, "name": p.rsplit("/", 1)[-1]} for p in sorted(found)],
        "count": len(found),
        "truncated": truncated,
    }


# ------------------------------------------------------------------------------------------------------------- read
def _certificate_info(pem: str) -> list[dict]:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes

    out = []
    for m in PEM_BLOCK.finditer(pem):
        if m.group(1) != "CERTIFICATE":
            continue
        try:
            cert = x509.load_pem_x509_certificate(m.group(0).encode())
        except ValueError:
            continue
        not_after = cert.not_valid_after_utc
        try:
            san = [str(n.value) for n in cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value][
                :20
            ]
        except x509.ExtensionNotFound:
            san = []
        out.append(
            {
                "subject": cert.subject.rfc4514_string()[:300],
                "issuer": cert.issuer.rfc4514_string()[:300],
                "serial": format(cert.serial_number, "x")[:80],
                "not_before": cert.not_valid_before_utc.isoformat(),
                "not_after": not_after.isoformat(),
                "days_left": (not_after - datetime.now(UTC)).days,
                "sha256": cert.fingerprint(hashes.SHA256()).hex(),
                "san": san,
            }
        )
    return out


def kind_of(value: str) -> str:
    """`certificate` (only public certificate blocks), `private_key` (any private key block), else `secret`."""
    blocks = [m.group(1) for m in PEM_BLOCK.finditer(value)]
    if not blocks:
        return "secret"
    if any("PRIVATE KEY" in b for b in blocks):
        return "private_key"
    return "certificate" if all(b == "CERTIFICATE" for b in blocks) else "secret"


def describe(value, hnd: str | None) -> dict:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    kind = kind_of(text)
    item: dict = {"kind": kind, "length": len(text), "handle": hnd}
    if kind == "certificate":  # public by nature: readable, with its description
        item["pem"] = text
        item["certificates"] = _certificate_info(text)
    return item


def read(cfg, workspace, mount: str, path: str, version: int | None = None, keys: list | None = None) -> dict:
    """One entry: the names and kinds of its keys, a handle per key, and the public part of certificates. No other value."""
    mount = clean_path(mount, "point de montage")
    path = clean_path(path)
    require_allowed(cfg, workspace, mount, path)
    data = kv_read(cfg, mount, path, version)
    wanted = [str(k) for k in keys] if keys else sorted(data)
    if len(wanted) > MAX_KEYS:
        raise ExternalVaultError("VAULT_TOO_MANY_KEYS", f"{MAX_KEYS} clés au plus par lecture : précisez `keys`.")
    missing = [k for k in wanted if k not in data]
    if missing:
        raise ExternalVaultError(
            "VAULT_KEY_MISSING", f"Clé absente de « {mount}/{path} » : {', '.join(missing)[:120]}."
        )
    if not cfg.allow_values:  # names only: no handle, no length, no certificate: nothing here can be used or told apart
        return {
            "vault": cfg.name,
            "mount": mount,
            "path": path,
            "version": version,
            "keys": sorted(data),
            "items": {},
            "refs": {},
        }
    items = {}
    for k in wanted:
        items[k] = describe(data[k], handle(cfg.name, mount, path, k, version) if KEY.match(k) else None)
    return {
        "vault": cfg.name,
        "mount": mount,
        "path": path,
        "version": version,
        "keys": sorted(data),
        "items": items,
        "refs": {k: v["handle"] for k, v in items.items() if v["handle"]},
    }


# ------------------------------------------------------------------------------------------------------- handles
def find_handles(value) -> list[str]:
    """Every handle written in a string, a dict or a list (to count them or to know whether a request needs Vault)."""
    if isinstance(value, str):
        return [m.group(0) for m in HANDLE.finditer(value)]
    if isinstance(value, dict):
        return [h for v in value.values() for h in find_handles(v)]
    if isinstance(value, list):
        return [h for v in value for h in find_handles(v)]
    return []


_ENCODED = re.compile(r"vault-ref(?:%3A|:)(?:[A-Za-z0-9._/-]|%3A|%2F)+", re.I)


def decode_in_url(url: str) -> str:
    """A handle placed in a query string was percent-encoded when the address was built: restore it so it can be found."""
    return _ENCODED.sub(lambda m: unquote(m.group(0)), url)


def reveal_in(value, workspace, quote: bool = False):
    """Replaces every handle by the value it designates; returns (new value, [revealed values to mask]). The right of the
    workspace on each path is checked here, again. Raises ExternalVaultError. The result must never be stored."""
    handles = set(find_handles(value))
    if not handles:
        return value, []
    if len(handles) > MAX_HANDLES:
        raise ExternalVaultError("VAULT_TOO_MANY_KEYS", f"{MAX_HANDLES} références de coffre au plus par requête.")
    values: dict[str, str] = {}
    for h in handles:
        vault, mount, path, key, version = HANDLE.fullmatch(h).groups()  # type: ignore[union-attr]
        cfg = require_enabled(vault)
        if not cfg.allow_values:
            raise ExternalVaultError(
                "VAULT_VALUES_REFUSED",
                f"Le coffre « {vault} » ne livre pas de valeurs : seuls les noms des clés se lisent.",
            )
        require_allowed(cfg, workspace, mount, path)
        data = kv_read(cfg, mount, path, int(version) or None)
        if key not in data:
            raise ExternalVaultError("VAULT_KEY_MISSING", f"Clé « {key} » absente de « {mount}/{path} ».")
        raw = data[key]
        values[h] = raw if isinstance(raw, str) else json.dumps(raw)

    def swap(v):
        if isinstance(v, str):
            return HANDLE.sub(lambda m: quote_plus(values[m.group(0)]) if quote else values[m.group(0)], v)
        if isinstance(v, dict):
            return {k: swap(x) for k, x in v.items()}
        if isinstance(v, list):
            return [swap(x) for x in v]
        return v

    return swap(value), [x for x in values.values() if len(x) >= 4]
