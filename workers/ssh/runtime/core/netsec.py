"""Résolution DNS épinglée du runtime SSH distant.

Le réseau Docker ``targets`` et le pare-feu de l'hôte définissent les machines joignables. Ce garde local refuse en plus
les services de métadonnées, les adresses locales au conteneur, lien-local, multidiffusion et réservées.
"""

from __future__ import annotations

import ipaddress
import re
import socket
from dataclasses import dataclass
from urllib.parse import urlsplit

HOST_RE = re.compile(
    r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$"
)
ALWAYS_BLOCKED = [
    ipaddress.ip_network(value)
    for value in (
        "0.0.0.0/8",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "224.0.0.0/4",
        "240.0.0.0/4",
        "::/128",
        "::1/128",
        "fe80::/10",
        "ff00::/8",
        "fd00:ec2::/32",
    )
]


class UnsafeURL(ValueError):
    pass


@dataclass
class Target:
    host: str
    port: int
    ip: str
    ips: tuple[str, ...]


def never_allowed(raw: str) -> bool:
    try:
        address = ipaddress.ip_address(raw.split("%")[0])
    except ValueError:
        return True
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    return any(address in network for network in ALWAYS_BLOCKED)


def _order(raw: str) -> tuple[int, str]:
    try:
        return ipaddress.ip_address(raw.split("%")[0]).version, raw
    except ValueError:
        return 9, raw


def validate_url(url: str) -> Target:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.username or parts.password:
        raise UnsafeURL("Adresse SSH invalide.")
    host = (parts.hostname or "").lower()
    if not host or host in ("metadata", "metadata.google.internal"):
        raise UnsafeURL("Cette adresse est interdite.")
    try:
        port = parts.port
    except ValueError:
        raise UnsafeURL("Port invalide.") from None
    if port is None or not 1 <= port <= 65535:
        raise UnsafeURL("Port invalide.")
    try:
        ips = [str(ipaddress.ip_address(host))]
    except ValueError:
        if not HOST_RE.match(host):
            raise UnsafeURL("Nom d'hôte invalide.") from None
        try:
            ips = sorted(
                {
                    str(info[4][0])
                    for info in socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
                },
                key=_order,
            )
        except socket.gaierror:
            raise UnsafeURL("Nom d'hôte introuvable.") from None
    if not ips or any(never_allowed(ip) for ip in ips):
        raise UnsafeURL("Cette adresse est locale, réservée ou interdite.")
    return Target(host, port, ips[0], tuple(ips))


def open_connection(target: Target, timeout: float) -> socket.socket:
    last: OSError | None = None
    for ip in target.ips:
        try:
            return socket.create_connection((ip, target.port), timeout)
        except OSError as exc:
            last = exc
    raise last or OSError("Aucune adresse à joindre.")
