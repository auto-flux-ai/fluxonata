"""Harnais du runtime SSH natif exécuté dans le conteneur réseau d'un runner imposé."""

from __future__ import annotations

import base64
import importlib
import json
import os
import sys
import time
from pathlib import Path

# ``-I`` retire volontairement le dossier du script de ``sys.path``. Le répertoire /work est pourtant notre paquet
# immuable préparé par l'agent : on l'ajoute explicitement, sans dépendre du répertoire courant ni d'une variable d'environnement.
sys.path.insert(0, str(Path(__file__).resolve().parent))
core = importlib.import_module("runs.ssh_core")
ssh_shell = importlib.import_module("runs.ssh_shell")

real_stdout = sys.stdout
sys.stdout = sys.stderr


def emit(ok: bool, *, result=None, error=None) -> None:
    real_stdout.write(
        json.dumps({"protocol": 1, "ok": ok, "result": result, "error": error}) + "\n"
    )
    real_stdout.flush()


def sensitive_texts(spec: dict) -> list[str]:
    texts = [c["run"] for c in spec.get("commands", []) if c.get("sensitive")]
    for step in spec.get("steps", []):
        if step.get("sensitive") and step.get("send"):
            texts.append(step["send"])
        texts.extend(
            response["send"]
            for response in step.get("responses", [])
            if (step.get("sensitive") or response.get("sensitive"))
            and response.get("send")
        )
    return texts


def mask_text(value: str, secrets: list[str]) -> str:
    for secret in sorted(
        {s for s in secrets if s and len(s) >= 4}, key=len, reverse=True
    ):
        value = value.replace(secret, "***")
    return value


def material(raw: object) -> tuple[dict, core.Hops, list[str]]:
    if not isinstance(raw, dict) or set(raw) != {"spec", "hops", "aliases"}:
        raise core.SshStepError("SSH_CONFIG", "Mission SSH invalide.")
    spec, rows, aliases = raw["spec"], raw["hops"], raw["aliases"]
    if (
        not isinstance(spec, dict)
        or not isinstance(rows, list)
        or not 1 <= len(rows) <= 6
        or not isinstance(aliases, dict)
    ):
        raise core.SshStepError("SSH_CONFIG", "Mission SSH invalide.")
    allowed = {
        "name",
        "host",
        "port",
        "user",
        "secret_env",
        "passphrase_env",
        "fingerprints",
        "connect_timeout",
        "auth_timeout",
        "from_step",
    }
    hops = core.Hops()
    for row in rows:
        if not isinstance(row, dict) or set(row) != allowed:
            raise core.SshStepError("SSH_CONFIG", "Chaîne SSH invalide.")
        secret = decode_secret(row["secret_env"])
        passphrase = (
            decode_secret(row["passphrase_env"]) if row["passphrase_env"] else ""
        )
        hops.append(
            core.Hop(
                **{
                    k: v
                    for k, v in row.items()
                    if k not in ("secret_env", "passphrase_env")
                },
                secret=secret,
                passphrase=passphrase,
            )
        )
    if not all(isinstance(k, str) and isinstance(v, str) for k, v in aliases.items()):
        raise core.SshStepError("SSH_CONFIG", "Secrets de session SSH invalides.")
    hops.alias_values = {
        alias: decode_secret(env_name) for alias, env_name in aliases.items()
    }
    secrets = [value for hop in hops for value in hop.secret_values]
    secrets += list(hops.alias_values.values()) + sensitive_texts(spec)
    return spec, hops, secrets


def decode_secret(env_name: object) -> str:
    if not isinstance(env_name, str) or not env_name.startswith("FLX_SSH_"):
        raise core.SshStepError("SSH_CONFIG", "Référence de secret SSH invalide.")
    raw = os.environ.get(env_name)
    if not raw:
        raise core.SshStepError("SSH_CONFIG", "Secret SSH absent de la mission.")
    try:
        return base64.b64decode(raw, validate=True).decode()
    except (ValueError, UnicodeDecodeError):
        raise core.SshStepError(
            "SSH_CONFIG", "Secret SSH invalide dans la mission."
        ) from None


def execute(raw: object) -> tuple[dict | None, dict | None]:
    started = time.monotonic()
    try:
        spec, hops, secrets = material(raw)
    except core.SshStepError as exc:
        return None, {"code": exc.code, "message": exc.message}
    deadline = started + int(spec.get("timeout") or 60)
    session = None
    error = None
    try:
        try:
            session = core.open_chain(hops, spec, deadline, lambda: False)
        except core.SshStepError as exc:
            error = exc
            out = core.build_output(
                spec,
                [],
                connected=False,
                simulated=False,
                duration_ms=int((time.monotonic() - started) * 1000),
                failed=None,
                error=exc,
            )
        else:
            if spec["session"] == "exec":
                out = core.run_exec(session, spec, deadline, lambda: False, started)
            else:
                out = ssh_shell.run_shell(
                    session, spec, hops.alias_values, deadline, lambda: False, started
                )
    except Exception:  # noqa: BLE001 - les détails pourraient contenir une donnée sensible
        error = core.SshStepError(
            "SSH_INTERNAL", "Erreur interne pendant la session SSH."
        )
        out = core.build_output(
            spec,
            [],
            connected=session is not None,
            simulated=False,
            duration_ms=int((time.monotonic() - started) * 1000),
            failed=None,
            error=error,
        )
        out["uncertain"] = session is not None
    finally:
        if session is not None:
            session.close()
    out = core.mask_output(out, secrets, mask_text)
    return (
        (out, None) if out["status"] == "succeeded" else (out, core.engine_error(out))
    )


def main() -> None:
    try:
        with open("/work/input.json", encoding="utf-8") as handle:
            document = json.load(handle)
        result, error = execute(document.get("inputs"))
        emit(error is None, result=result, error=error)
    except Exception:  # noqa: BLE001 - erreur générique, aucune donnée de la mission dans le journal
        emit(
            False,
            error={
                "code": "SSH_INTERNAL",
                "message": "Le runtime SSH n'a pas pu traiter la mission.",
            },
        )


if __name__ == "__main__":
    main()
