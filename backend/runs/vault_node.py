"""The « Coffre » step: search an entry in an external HashiCorp Vault and read what it holds, without ever putting a secret
value in the step's output.

`search` lists the entries of a folder whose name contains a text (names only). `read` returns, for one entry, the names and
kinds of its keys, a HANDLE per key and, for certificates only (public), the PEM and its description. A handle is replaced by
its value only inside a later outgoing request (an « HTTP » step: path, query, headers, body), by the worker, after the
workspace's right on that path is checked again (see `vault.lookup`). Several Vaults can coexist: the step names the one to
use. Read-only: nothing is ever written to Vault. Runs in a worker (network); `mode: test` contacts nothing."""

import time

from audit.models import record
from vault import external, lookup

OPERATIONS = ("search", "read")
MAX_SEARCH = 200


class VaultStepError(Exception):
    def __init__(self, code: str, message: str, next_step: str = "Corrigez la configuration de l'étape."):
        super().__init__(message)
        self.code, self.message, self.next_step = code, message, next_step


def _text(value, limit: int = 200) -> str:
    return str(value if value is not None else "").strip()[:limit]


def prepare(node: dict, resolve, ctx: dict, workspace_id, environment_id) -> dict:
    name = _text(resolve(node.get("vault", ""), ctx), 60)
    if not name:
        raise VaultStepError(
            "VAULT_CONFIG", "Choisissez le coffre.", "Indiquez le nom du coffre (Plate-forme → Coffre externe)."
        )
    cfg = external.config(name)
    if cfg is None:
        raise VaultStepError(
            "VAULT_UNKNOWN",
            f"Le coffre « {name} » n'existe pas sur cette plate-forme.",
            "Demandez son nom à un administrateur de la plate-forme.",
        )
    op = node.get("operation", "search")
    if op not in OPERATIONS:
        raise VaultStepError("VAULT_CONFIG", "Opération : search ou read.")
    spec = {
        "mode": "reel" if node.get("mode") == "reel" else "test",
        "vault": name,
        "operation": op,
        "mount": _text(resolve(node.get("mount") or cfg.kv_mount, ctx), 80),
        "allow_values": cfg.allow_values,
    }
    if op == "search":
        limit = node.get("max_entries")
        spec |= {
            "prefix": _text(resolve(node.get("prefix", ""), ctx)),
            "contains": _text(resolve(node.get("contains", ""), ctx), 100),
            "max_entries": limit if isinstance(limit, int) and 1 <= limit <= MAX_SEARCH else 100,
        }
    else:
        path = _text(resolve(node.get("path", ""), ctx))
        if not path:
            raise VaultStepError("VAULT_CONFIG", "Indiquez le chemin de l'entrée à lire.")
        version = resolve(node.get("version"), ctx) if node.get("version") not in (None, "") else None
        try:
            version = int(version) if version is not None else None
        except (TypeError, ValueError):
            raise VaultStepError("VAULT_CONFIG", "La version est un nombre entier.") from None
        keys = node.get("keys")
        keys = [str(k) for k in resolve(keys, ctx)] if isinstance(keys, list) else None
        spec |= {"path": path, "version": version, "keys": keys}
    return spec


def simulated_output(spec: dict) -> dict:
    if spec["operation"] == "search":
        return {
            "vault": spec["vault"],
            "mount": spec["mount"],
            "entries": [],
            "count": 0,
            "truncated": False,
            "simulated": True,
        }
    keys = spec.get("keys") or []
    if spec.get("allow_values") is False:  # the vault gives names only: the simulation does the same
        return {
            "vault": spec["vault"],
            "mount": spec["mount"],
            "path": spec["path"],
            "version": spec.get("version"),
            "keys": keys,
            "items": {},
            "refs": {},
            "simulated": True,
        }
    refs = {
        k: lookup.handle(spec["vault"], spec["mount"], spec["path"], k, spec.get("version"))
        for k in keys
        if lookup.KEY.match(k)
    }
    return {
        "vault": spec["vault"],
        "mount": spec["mount"],
        "path": spec["path"],
        "version": spec.get("version"),
        "keys": keys,
        "items": {k: {"kind": "secret", "length": 0, "handle": refs.get(k)} for k in keys},
        "refs": refs,
        "simulated": True,
    }


def execute(sr) -> tuple[dict | None, dict | None]:
    spec = sr.http_job["spec"]
    workspace = sr.run.workspace
    started = time.monotonic()
    try:
        cfg = external.require_enabled(spec["vault"])
        if spec["operation"] == "search":
            out = lookup.search(
                cfg, workspace, spec["mount"], spec.get("prefix", ""), spec.get("contains", ""), spec["max_entries"]
            )
        else:
            out = lookup.read(cfg, workspace, spec["mount"], spec["path"], spec.get("version"), spec.get("keys"))
    except external.ExternalVaultError as exc:
        return None, {
            "code": exc.code,
            "message": exc.message,
            "next_step": "Vérifiez le coffre (Plate-forme → Coffre externe), le chemin et les autorisations de l'espace.",
        }
    record(
        "vault.lookup",
        workspace=workspace,
        target=sr.run,
        vault=spec["vault"],
        operation=spec["operation"],
        path=spec.get("path") or spec.get("prefix", ""),
        keys=len(out.get("items", {})) if spec["operation"] == "read" else out.get("count", 0),
        ms=int((time.monotonic() - started) * 1000),
    )
    return {**out, "simulated": False}, None
