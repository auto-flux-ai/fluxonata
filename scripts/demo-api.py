#!/usr/bin/env python3
"""Petite API de démonstration pour les contrôles lus depuis un service (données fictives, aucun secret, lecture seule).

    GET /marques?q=<texte>   les marques (groupe « US Brands », options désactivées), filtrées par `q`
    GET /selection           une présélection : {"selection": ["saab", "ford"]}
    GET /serveurs            un parc fictif de serveurs : {"data": {"rows": [{nom, etat (OK|WARN|BAD), detail}]}} (mosaïque d'état)
    GET /politique           une politique d'accès fictive : les groupes sont les CLÉS d'un objet (un groupe est vide),
                             la forme que prennent certaines API réelles (voir docs/DECISIONS/0026)

    GET /reseaux?q=<texte>   150 réseaux fictifs (zone-numéro), filtrés par `q` : {"data": {"rows": [{id, name}]}} (emplacement à recherche)
    GET /vlans?site=<site>   les VLAN fictifs d'un site (paris, lyon) : {"results": [{id, name}]} (emplacement lu une fois)
    GET /clients/<nom>       les clients fictifs dont le nom contient <nom> : {"results": [{id, name}]} (emplacement qui donne une valeur :
                             « acme » n'en renvoie qu'un, « g » en renvoie plusieurs)

Lancée par scripts/dev-up.sh sur 127.0.0.1:8765. Le serveur de la plateforme ne l'appelle que si cette adresse figure dans
ORCH_EGRESS_ALLOWLIST (environnement de développement : à décider par l'opérateur)."""
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

BRANDS = [
    {"id": "saab", "name": "Saab"},
    {"id": "opel", "name": "Opel"},
    {"id": "volvo", "name": "Volvo"},
    {"id": "mercedes", "name": "Mercedes", "off": True},
    {"id": "chrysler", "name": "Chrysler", "region": "US Brands"},
    {"id": "general-motors", "name": "General Motors", "region": "US Brands"},
    {"id": "ford", "name": "Ford", "region": "US Brands"},
    {"id": "tesla", "name": "Tesla", "region": "US Brands"},
    {"id": "plymouth", "name": "Plymouth", "region": "US Brands", "off": True},
]


SERVERS = [
    {"nom": f"{role}-{n:02d}", "etat": etat, "detail": detail}
    for role, n, etat, detail in [
        ("web", 1, "OK", "charge 12 %"),
        ("web", 2, "OK", "charge 18 %"),
        ("web", 3, "WARN", "charge 87 %"),
        ("web", 4, "OK", "charge 9 %"),
        ("db", 1, "OK", "réplication à jour"),
        ("db", 2, "WARN", "retard de réplication 42 s"),
        ("db", 3, "OK", "réplication à jour"),
        ("cache", 1, "OK", "mémoire 41 %"),
        ("cache", 2, "BAD", "injoignable depuis 6 min"),
        ("queue", 1, "OK", "0 message en attente"),
        ("queue", 2, "OK", "3 messages en attente"),
        ("batch", 1, "WARN", "disque à 91 %"),
        ("batch", 2, "OK", "disque à 34 %"),
        ("proxy", 1, "OK", "latence 12 ms"),
        ("proxy", 2, "BAD", "certificat expiré"),
        ("backup", 1, "OK", "dernière sauvegarde il y a 2 h"),
        ("monitor", 1, "OK", "agent à jour"),
        ("monitor", 2, "OK", "agent à jour"),
    ]
]

POLICY = {
    "groups": {
        "group:exploitation": ["alice@exemple.fr", "bob@exemple.fr", "claire@exemple.fr"],
        "group:developpement": ["dave@exemple.fr", "emma@exemple.fr"],
        "group:support": ["farid@exemple.fr"],
        "group:archives": [],
    },
    "hosts": {"serveur-prod": "100.64.0.10"},
    "acls": [{"action": "accept", "src": ["group:exploitation"], "dst": ["serveur-prod:*"]}],
}


NETWORKS = [
    {"id": f"net-{zone.lower()}-{n:03d}", "name": f"{zone}-{n:03d}"}
    for zone in ("DMZ", "PROD", "TEST", "ADMIN", "BACKUP")
    for n in range(1, 31)
]
VLANS = {
    "paris": [{"id": "pa-10", "name": "VLAN 10 serveurs (Paris)"}, {"id": "pa-20", "name": "VLAN 20 postes (Paris)"}, {"id": "pa-30", "name": "VLAN 30 invités (Paris)"}],
    "lyon": [{"id": "ly-10", "name": "VLAN 10 serveurs (Lyon)"}, {"id": "ly-40", "name": "VLAN 40 sauvegarde (Lyon)"}],
}
CLIENTS = [
    {"id": "cli-1001", "name": "ACME Industries"},
    {"id": "cli-1002", "name": "Globex"},
    {"id": "cli-1003", "name": "Initech"},
    {"id": "cli-1004", "name": "Gringotts"},
]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        url = urlsplit(self.path)
        if url.path == "/marques":
            q = (parse_qs(url.query).get("q") or [""])[0].strip().lower()
            body = {"data": {"rows": [b for b in BRANDS if q in b["name"].lower() or q in b.get("region", "").lower()]}}
        elif url.path == "/reseaux":
            q = (parse_qs(url.query).get("q") or [""])[0].strip().lower()
            body = {"data": {"rows": [n for n in NETWORKS if q in n["name"].lower()]}}
        elif url.path == "/vlans":
            site = (parse_qs(url.query).get("site") or [""])[0].strip().lower()
            body = {"results": VLANS.get(site, [])}
        elif url.path.startswith("/clients/"):
            name = unquote(url.path[len("/clients/") :]).strip().lower()
            body = {"results": [c for c in CLIENTS if name and name in c["name"].lower()]}
        elif url.path == "/serveurs":
            body = {"data": {"rows": SERVERS}}
        elif url.path == "/selection":
            body = {"selection": ["saab", "ford"]}
        elif url.path == "/politique":
            body = POLICY
        else:
            self.send_response(404)
            self.end_headers()
            return
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
