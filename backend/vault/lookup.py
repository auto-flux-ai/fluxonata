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
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from urllib.parse import quote_plus, unquote

from .external import (
    ExternalVaultError,
    allowed,
    clean_path,
    kv_capabilities,
    kv_list,
    kv_metadata,
    kv_metadata_patch,
    kv_read,
    require_allowed,
    require_enabled,
)

OPERATIONS = ("search", "read", "metadata", "check", "set_metadata")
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
MAX_READS = 500  # metadata reads per call: past it the result is cut (`truncated`), not refused
PARALLEL = 10
DEFAULT_DEPTH = 5
MAX_PAIRS = 10
NEW_SEARCH_PARAMS = (
    "metadata",
    "metadata_has",
    "include_metadata",
    "recursive",
    "max_depth",
    "updated_before",
    "updated_after",
)


WRITE_PARAMS = ("metadata_set", "metadata_remove")
MAX_WRITE_PAIRS = 20
MAX_KEY_LEN = 128  # Vault's own limits on custom metadata
MAX_VALUE_LEN = 512


def parse_when(value) -> datetime | None:
    """An ISO date or date-time (also Vault's nanosecond RFC 3339), as a UTC instant; None when it is not one."""
    text = str(value or "").strip()
    if not text:
        return None
    text = re.sub(r"(\.\d{6})\d+", r"\1", text.replace("Z", "+00:00"))
    try:
        when = datetime.fromisoformat(text)
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def _param_problems(node: dict, tpl) -> list[str]:
    """The shape of the optional `search` settings (templates `{{ }}` are not judged)."""
    out: list[str] = []
    meta = node.get("metadata")
    if meta not in (None, {}) and not tpl(meta):
        if not isinstance(meta, dict) or len(meta) > MAX_PAIRS:
            out.append(f"metadata : un objet de {MAX_PAIRS} paires au plus.")
        elif not all(isinstance(k, str) and k and (isinstance(v, str)) for k, v in meta.items()):
            out.append("metadata : des clés et des valeurs en texte uniquement.")
    has = node.get("metadata_has")
    if (
        has not in (None, [])
        and not tpl(has)
        and not (isinstance(has, list) and len(has) <= MAX_PAIRS and all(isinstance(k, str) and k for k in has))
    ):
        out.append(f"metadata_has : une liste de {MAX_PAIRS} noms de clés au plus.")
    depth = node.get("max_depth")
    if (
        depth is not None
        and not tpl(depth)
        and not (isinstance(depth, int) and not isinstance(depth, bool) and 1 <= depth <= 10)
    ):
        out.append("max_depth : un entier de 1 à 10.")
    for key in ("updated_before", "updated_after"):
        v = node.get(key)
        if v not in (None, "") and not tpl(v) and parse_when(v) is None:
            out.append(f"{key} : une date ISO (2026-12-01 ou 2026-12-01T08:00:00Z).")
    return out


def _write_problems(node: dict, tpl) -> list[str]:
    """The shape of what `set_metadata` writes (templates `{{ }}` are not judged)."""
    out: list[str] = []
    put, drop = node.get("metadata_set"), node.get("metadata_remove")
    if tpl(put) or tpl(drop):
        return out
    if put not in (None, {}):
        if not isinstance(put, dict) or len(put) > MAX_WRITE_PAIRS:
            out.append(f"metadata_set : un objet de {MAX_WRITE_PAIRS} paires au plus.")
        elif not all(isinstance(k, str) and 0 < len(k) <= MAX_KEY_LEN for k in put) or not all(
            isinstance(v, str) and len(v) <= MAX_VALUE_LEN for v in put.values()
        ):
            out.append(
                f"metadata_set : des clés (1 à {MAX_KEY_LEN} caractères) et des valeurs en texte ({MAX_VALUE_LEN} au plus)."
            )
    if drop not in (None, []) and not (
        isinstance(drop, list)
        and len(drop) <= MAX_WRITE_PAIRS
        and all(isinstance(k, str) and 0 < len(k) <= MAX_KEY_LEN for k in drop)
    ):
        out.append(f"metadata_remove : une liste de {MAX_WRITE_PAIRS} noms de clés au plus.")
    if not out:
        if not put and not drop:
            out.append("metadata_set ou metadata_remove : indiquez ce qu'il faut ajouter ou retirer.")
        elif isinstance(put, dict) and isinstance(drop, list) and set(put) & set(drop):
            out.append("Une même clé ne peut être à la fois posée et retirée.")
    return out


def node_problems(node: dict) -> list[str]:
    """What is wrong with the settings of a « Coffre » step (the same rules at publication and at run time). Templates `{{ }}` are not judged."""

    def tpl(v) -> bool:
        return isinstance(v, str) and "{{" in v

    op = node.get("operation", "search")
    out: list[str] = []
    if op not in OPERATIONS:
        out.append("Opération : search, read, metadata, check ou set_metadata.")
    if op != "search":
        used = [k for k in NEW_SEARCH_PARAMS if node.get(k) not in (None, "", [], {}, False)]
        if used:
            out.append(f"{', '.join(used)} : ces paramètres ne vont qu'avec l'opération search.")
    written = [k for k in WRITE_PARAMS if node.get(k) not in (None, "", [], {})]
    if op != "set_metadata" and written:
        out.append(f"{', '.join(written)} : ces paramètres ne vont qu'avec l'opération set_metadata.")
    if op == "set_metadata":
        out += _write_problems(node, tpl)
    if op in ("read", "metadata", "set_metadata") and not str(node.get("path") or "").strip():
        out.append("Indiquez le chemin de l'entrée.")
    out += _param_problems(node, tpl)
    return out


def _walk(
    cfg, mount: str, root: str, workspace, needle: str, depth_limit: int, limit: int
) -> tuple[list[tuple[str, int]], bool]:
    """The entries (path, depth) under `root` whose name contains `needle` and that the workspace may see, folders walked to `depth_limit`
    levels; at most `limit` of them (`truncated` when more exist)."""
    found: list[tuple[str, int]] = []
    stack = [(root, 0)]
    while stack:
        folder, depth = stack.pop()
        for name in sorted(kv_list(cfg, mount, folder)):
            full = f"{folder}/{name}".strip("/")
            if name.endswith("/"):
                if depth + 1 < depth_limit:
                    stack.append((full.rstrip("/"), depth + 1))
                continue
            if needle and needle not in name.lower():
                continue
            if not allowed(cfg, workspace, mount, full):
                continue
            if len(found) >= limit:
                return found, True
            found.append((full, depth))
    return found, False


def _metadata_of(cfg, mount: str, paths: list[str]) -> dict[str, dict | None]:
    """The metadata of many entries, a few reads at a time (an entry that vanished meanwhile gives None). No value is ever read."""

    def one(path: str):
        try:
            return kv_metadata(cfg, mount, path)
        except ExternalVaultError as exc:
            if exc.code == "VAULT_NOT_FOUND":
                return None
            raise

    with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
        return dict(zip(paths, pool.map(one, paths), strict=True))


def _wanted(meta: dict | None, want: dict, has: list, after, before) -> bool:
    if meta is None:
        return False
    custom = meta.get("custom_metadata") or {}
    if any(custom.get(k) != v for k, v in want.items()) or any(k not in custom for k in has):
        return False
    if after is None and before is None:
        return True
    updated = parse_when(meta.get("updated_time"))
    return updated is not None and (after is None or updated > after) and (before is None or updated < before)


def search(
    cfg,
    workspace,
    mount: str,
    prefix: str,
    contains: str = "",
    max_entries: int = MAX_ENTRIES,
    *,
    metadata: dict | None = None,
    metadata_has: list | None = None,
    include_metadata: bool = False,
    recursive: bool | None = None,
    max_depth: int | None = None,
    updated_before=None,
    updated_after=None,
) -> dict:
    """Entries (secrets) under a folder of a KV v2 engine whose NAME contains `contains`. Names only, never a value. The folder
    must be within what the workspace may read. Without the optional settings: folders walked to MAX_DEPTH levels and `max_entries`
    entries, exactly as before. With them: `recursive`/`max_depth` set the depth, `metadata`/`metadata_has`/`updated_*` keep the entries whose
    KV v2 metadata (read from `/metadata/`, never `/data/`) matches, `include_metadata` shows their custom metadata."""
    mount = clean_path(mount, "point de montage")
    root = (prefix or "").strip().strip("/")
    if root:
        root = clean_path(root, "préfixe")
    require_allowed(cfg, workspace, mount, (root + "/") if root else "")
    want, has = dict(metadata or {}), list(metadata_has or [])
    if (want or has or include_metadata) and not cfg.allow_metadata:
        raise ExternalVaultError(
            "VAULT_METADATA_REFUSED", f"Le coffre « {cfg.name} » ne livre ni ne filtre les métadonnées personnalisées."
        )
    after, before = parse_when(updated_after), parse_when(updated_before)
    by_time = after is not None or before is not None
    shaped = recursive is not None or max_depth is not None
    depth_limit = MAX_DEPTH if not shaped else (1 if recursive is False else (max_depth or DEFAULT_DEPTH))
    needs_meta = bool(want or has or include_metadata or by_time)
    needle = (contains or "").strip().lower()
    found, truncated = _walk(cfg, mount, root, workspace, needle, depth_limit, MAX_READS if needs_meta else max_entries)
    metas: dict[str, dict | None] = {}
    if needs_meta:
        metas = _metadata_of(cfg, mount, [p for p, _ in found])
        found = [(p, d) for p, d in found if _wanted(metas.get(p), want, has, after, before)]
        if len(found) > max_entries:
            found, truncated = found[:max_entries], True
    entries = []
    for path, depth in sorted(found):
        entry: dict = {"mount": mount, "path": path, "name": path.rsplit("/", 1)[-1]}
        if shaped:
            entry["depth"] = depth
        if include_metadata:
            entry["custom_metadata"] = {
                str(k): str(v) for k, v in ((metas.get(path) or {}).get("custom_metadata") or {}).items()
            }
        entries.append(entry)
    return {
        "entries": entries,
        "count": len(entries),
        "truncated": truncated,
        "names": [e["name"] for e in entries],
        "paths": [e["path"] for e in entries],
    }


# --------------------------------------------------------------------------------------------------------- metadata
MAX_VERSIONS_SHOWN = 100


def metadata(cfg, workspace, mount: str, path: str) -> dict:
    """The metadata of one entry: times, versions and the state of each (active, deleted, destroyed), the custom metadata when the vault
    allows it. Nothing of any value: only `/metadata/` is read."""
    mount = clean_path(mount, "point de montage")
    path = clean_path(path)
    require_allowed(cfg, workspace, mount, path)
    meta = kv_metadata(cfg, mount, path)
    versions = []
    for number, info in sorted((meta.get("versions") or {}).items(), key=lambda kv: -int(kv[0]))[:MAX_VERSIONS_SHOWN]:
        info = info if isinstance(info, dict) else {}
        destroyed = info.get("destroyed") is True
        deleted = bool(info.get("deletion_time"))
        versions.append(
            {
                "version": int(number),
                "created_time": info.get("created_time"),
                "deletion_time": info.get("deletion_time") or None,
                "destroyed": destroyed,
                "state": "destroyed" if destroyed else "deleted" if deleted else "active",
            }
        )
    out = {
        "vault": cfg.name,
        "mount": mount,
        "path": path,
        "created_time": meta.get("created_time"),
        "updated_time": meta.get("updated_time"),
        "current_version": meta.get("current_version"),
        "max_versions": meta.get("max_versions"),
        "oldest_version": meta.get("oldest_version"),
        "versions": versions,
    }
    if cfg.allow_metadata:
        out["custom_metadata"] = {str(k): str(v) for k, v in (meta.get("custom_metadata") or {}).items()}
    return out


def set_metadata(cfg, workspace, mount: str, path: str, put: dict | None, drop: list | None) -> dict:
    """Adds, changes or removes custom metadata keys of one existing entry (the others stay). Writes need the right to write on the path
    (the workspace's area or a writable grant) and a vault that is not read-only and shows custom metadata. Only `/metadata/` is touched:
    no value is read or written. The answer names the keys, never what they hold."""
    mount = clean_path(mount, "point de montage")
    path = clean_path(path)
    require_allowed(cfg, workspace, mount, path, write=True)
    if not cfg.allow_metadata:
        raise ExternalVaultError(
            "VAULT_METADATA_REFUSED", f"Le coffre « {cfg.name} » ne livre ni ne modifie les métadonnées personnalisées."
        )
    put, drop = dict(put or {}), list(drop or [])
    problems = _write_problems({"metadata_set": put, "metadata_remove": drop}, lambda v: False)
    if problems:
        raise ExternalVaultError("VAULT_CONFIG", problems[0])
    kv_metadata_patch(cfg, mount, path, {**{k: None for k in drop}, **put})
    out = {"vault": cfg.name, "mount": mount, "path": path, "set": sorted(put), "removed": sorted(drop)}
    try:  # the resulting state, when the AppRole may read it back (the write is done either way)
        now = kv_metadata(cfg, mount, path)
        out["custom_metadata"] = {str(k): str(v) for k, v in (now.get("custom_metadata") or {}).items()}
        out["updated_time"] = now.get("updated_time")
    except ExternalVaultError:
        pass
    return out


# ------------------------------------------------------------------------------------------------------------- check
def check(cfg, workspace, mount: str, path: str = "", prefix: str = "") -> dict:
    """What the AppRole may do on a path or a folder, by Vault's own answer (`sys/capabilities-self`): nothing is read. A right Fluxonata
    refuses (the workspace's area and grants) is an error, as in every other operation."""
    mount = clean_path(mount, "point de montage")
    target = (path or prefix or "").strip().strip("/")
    if target:
        target = clean_path(target)
    require_allowed(cfg, workspace, mount, target if path else ((target + "/") if target else ""))
    folder = target if prefix or not path else target.rpartition("/")[0]
    meta_path, list_path, data_path = (
        f"{mount}/metadata/{target}",
        f"{mount}/metadata/{folder}",
        f"{mount}/data/{target}",
    )
    can_data: bool | None
    can_meta: bool | None
    try:
        caps = kv_capabilities(cfg, [list_path, meta_path, data_path])
        every = lambda c, p: "root" in c[p] or "read" in c[p]  # noqa: E731
        can_list = "root" in caps[list_path] or "list" in caps[list_path]
        can_meta, can_data = every(caps, meta_path), every(caps, data_path)
        reason = (
            f"liste : {'oui' if can_list else 'non'} ({list_path}) ; métadonnées : {'oui' if can_meta else 'non'} ({meta_path}) ; "
            f"valeurs : {'oui' if can_data else 'non'} ({data_path})."
        )
    except ExternalVaultError as exc:
        if exc.code != "VAULT_FORBIDDEN":
            raise
        can_data = None  # Vault will not say, and the value path must not be called to find out
        can_list = _probe(lambda: kv_list(cfg, mount, folder))
        can_meta = _probe(lambda: kv_metadata(cfg, mount, target)) if path else None
        reason = "Vault ne dit pas les capacités de l'AppRole : listage et métadonnées essayés, la lecture des valeurs n'est pas vérifiable."
    if can_data and not cfg.allow_values:
        reason += f" Fluxonata ne livre pas de valeurs du coffre « {cfg.name} » de toute façon."
    return {
        "vault": cfg.name,
        "mount": mount,
        "path": path or prefix or "",
        "can_list": can_list,
        "can_read_metadata": can_meta,
        "can_read_data": can_data,
        "reason": reason,
    }


def _probe(call) -> bool:
    try:
        call()
        return True
    except ExternalVaultError as exc:
        if exc.code in ("VAULT_FORBIDDEN",):
            return False
        raise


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
