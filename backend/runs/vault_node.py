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

OPERATIONS = lookup.OPERATIONS
MAX_SEARCH = 200


class VaultStepError(Exception):
    def __init__(self, code: str, message: str, next_step: str = "Corrigez la configuration de l'étape."):
        super().__init__(message)
        self.code, self.message, self.next_step = code, message, next_step


def _text(value, limit: int = 200) -> str:
    return str(value if value is not None else "").strip()[:limit]


def _search_like(op: str, node: dict, resolve, ctx: dict) -> dict:
    """The settings of `search`, `metadata` and `check` (everything but a read)."""
    if op == "search":
        limit = node.get("max_entries")
        spec = {
            "prefix": _text(resolve(node.get("prefix", ""), ctx)),
            "contains": _text(resolve(node.get("contains", ""), ctx), 100),
            "max_entries": limit if isinstance(limit, int) and 1 <= limit <= MAX_SEARCH else 100,
        }
        for key in lookup.NEW_SEARCH_PARAMS:
            if node.get(key) not in (None, "", [], {}):
                spec[key] = resolve(node[key], ctx)
        return spec
    if op == "set_metadata":
        put = resolve(node.get("metadata_set", {}), ctx)
        drop = resolve(node.get("metadata_remove", []), ctx)
        return {
            "path": _text(resolve(node.get("path", ""), ctx)),
            "metadata_set": {str(k): str(v) for k, v in put.items()} if isinstance(put, dict) else {},
            "metadata_remove": [str(k) for k in drop] if isinstance(drop, list) else [],
        }
    if op == "check":
        return {
            "path": _text(resolve(node.get("path", ""), ctx)),
            "prefix": _text(resolve(node.get("prefix", ""), ctx)),
        }
    return {"path": _text(resolve(node.get("path", ""), ctx))}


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
    resolved = {k: resolve(node[k], ctx) for k in (*lookup.NEW_SEARCH_PARAMS, *lookup.WRITE_PARAMS) if k in node}
    if isinstance(resolved.get("metadata_set"), dict):  # a number or a flag from an expression is written as its text
        resolved["metadata_set"] = {k: v if isinstance(v, str) else str(v) for k, v in resolved["metadata_set"].items()}
    problems = lookup.node_problems({**node, **resolved})
    if problems:
        raise VaultStepError("VAULT_CONFIG", problems[0])
    spec = {
        "mode": "reel" if node.get("mode") == "reel" else "test",
        "vault": name,
        "operation": op,
        "mount": _text(resolve(node.get("mount") or cfg.kv_mount, ctx), 80),
        "allow_values": cfg.allow_values,
        "allow_metadata": cfg.allow_metadata,
    }
    if op != "read":
        spec |= _search_like(op, node, resolve, ctx)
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
            "names": [],
            "paths": [],
            "simulated": True,
        }
    if spec["operation"] == "set_metadata":  # nothing is written: what would be
        return {
            "vault": spec["vault"],
            "mount": spec["mount"],
            "path": spec["path"],
            "set": sorted(spec.get("metadata_set") or {}),
            "removed": sorted(spec.get("metadata_remove") or []),
            "simulated": True,
        }
    if spec["operation"] == "metadata":
        out = {
            "vault": spec["vault"],
            "mount": spec["mount"],
            "path": spec["path"],
            "created_time": "2026-01-01T00:00:00Z",
            "updated_time": "2026-01-01T00:00:00Z",
            "current_version": 1,
            "max_versions": 10,
            "oldest_version": 1,
            "versions": [
                {
                    "version": 1,
                    "created_time": "2026-01-01T00:00:00Z",
                    "deletion_time": None,
                    "destroyed": False,
                    "state": "active",
                }
            ],
            "simulated": True,
        }
        if spec.get("allow_metadata", True):
            out["custom_metadata"] = {}
        return out
    if (
        spec["operation"] == "check"
    ):  # nothing is asked of Vault: a plausible answer, the value path closed like a names-only vault's
        return {
            "vault": spec["vault"],
            "mount": spec["mount"],
            "path": spec.get("path") or spec.get("prefix") or "",
            "can_list": True,
            "can_read_metadata": True,
            "can_read_data": spec.get("allow_values") is not False,
            "reason": "Simulation : Vault n'a pas été interrogé.",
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


SEARCH_KEYS = (
    "metadata",
    "metadata_has",
    "include_metadata",
    "recursive",
    "max_depth",
    "updated_before",
    "updated_after",
)


def _run_operation(cfg, spec: dict, workspace) -> dict:
    op = spec["operation"]
    if op == "search":
        extra = {k: spec[k] for k in SEARCH_KEYS if k in spec}
        return lookup.search(
            cfg,
            workspace,
            spec["mount"],
            spec.get("prefix", ""),
            spec.get("contains", ""),
            spec["max_entries"],
            **extra,
        )
    if op == "set_metadata":
        return lookup.set_metadata(
            cfg, workspace, spec["mount"], spec["path"], spec.get("metadata_set"), spec.get("metadata_remove")
        )
    if op == "metadata":
        return lookup.metadata(cfg, workspace, spec["mount"], spec["path"])
    if op == "check":
        return lookup.check(cfg, workspace, spec["mount"], spec.get("path", ""), spec.get("prefix", ""))
    return lookup.read(cfg, workspace, spec["mount"], spec["path"], spec.get("version"), spec.get("keys"))


def _audit(sr, spec: dict, started: float, count: int | None, code: str | None) -> None:
    """One line per call: where, what, how many, how long, which error. Never a value, a token, a secret_id nor any custom metadata."""
    record(
        "vault.lookup",
        workspace=sr.run.workspace,
        target=sr.run,
        vault=spec["vault"],
        operation=spec["operation"],
        path=spec.get("path") or spec.get("prefix", ""),
        workflow=str(getattr(getattr(sr.run, "workflow_version", None), "workflow_id", "") or ""),
        step=str(sr.node_id),
        keys=count,
        ms=int((time.monotonic() - started) * 1000),
        error=code,
    )


def execute(sr) -> tuple[dict | None, dict | None]:
    spec = sr.http_job["spec"]
    started = time.monotonic()
    try:
        cfg = external.require_enabled(spec["vault"])
        out = _run_operation(cfg, spec, sr.run.workspace)
    except external.ExternalVaultError as exc:
        _audit(sr, spec, started, None, exc.code)
        return None, {
            "code": exc.code,
            "message": exc.message,
            "next_step": "Vérifiez le coffre (Plate-forme → Coffre externe), le chemin et les autorisations de l'espace.",
        }
    if spec["operation"] == "set_metadata":
        count = len(out["set"]) + len(out["removed"])
    else:
        count = len(out.get("items", {})) if spec["operation"] == "read" else out.get("count", 1)
    _audit(sr, spec, started, count, None)
    return {**out, "simulated": False}, None
