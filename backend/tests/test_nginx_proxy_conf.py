"""Réglages du proxy nginx livrés avec la pile : connexions persistantes vers l'API et en-têtes de sécurité envoyés une seule fois.

Mesures d'origine (test de charge et pen test du 2026-12-13) : sans `keepalive`, nginx épuisait ses ports locaux vers 700 requêtes/s (502
« Address not available ») ; nginx et l'API envoyaient chacun X-Frame-Options, X-Content-Type-Options et Referrer-Policy (valeurs en double).
"""

import re
from pathlib import Path

import pytest

INFRA = Path(__file__).resolve().parents[2] / "infra"
CONFS = ["nginx.conf", "nginx.roles.conf"]
GUNICORN_KEEP_ALIVE_S = 2  # défaut de gunicorn : l'image ne le change pas (voir CMD de infra/Dockerfile.backend)


def _blocks(text: str) -> list[str]:
    """Le corps de chaque bloc `location` qui contient un `proxy_pass`."""
    return [b for b in re.findall(r"location [^{]+\{(.*?)\n    \}", text, flags=re.S) if "proxy_pass" in b]


def test_the_image_does_not_override_gunicorn_keep_alive():
    assert (
        "--keep-alive" not in (INFRA / "Dockerfile.backend").read_text()
    )  # sinon la valeur de référence ci-dessous est fausse


def test_nginx_reuses_connections_to_the_api_and_closes_them_before_gunicorn_does():
    text = (INFRA / "nginx.conf").read_text()
    upstream = re.search(r"upstream fluxonata_api \{(.*?)\}", text, flags=re.S)
    assert upstream, "groupe amont absent"
    body = upstream.group(1)
    assert "server api:8000;" in body and re.search(r"keepalive \d+;", body)
    timeout = re.search(r"keepalive_timeout (\d+)s;", body)
    assert (
        timeout and int(timeout.group(1)) < GUNICORN_KEEP_ALIVE_S
    )  # nginx ferme le premier : pas de 502 sur connexion déjà fermée
    assert "proxy_pass http://api:8000" not in text  # un proxy_pass direct ignorerait le groupe
    blocks = _blocks(text)
    assert len(blocks) == 2
    for block in blocks:
        assert "proxy_pass http://fluxonata_api;" in block
        assert (
            "proxy_http_version 1.1;" in block and 'proxy_set_header Connection "";' in block
        )  # requis pour les connexions persistantes


@pytest.mark.parametrize("conf", CONFS)
def test_every_api_route_hides_the_security_headers_the_api_also_sends(conf):
    blocks = _blocks((INFRA / conf).read_text())
    assert len(blocks) >= 2
    for block in blocks:
        for header in ("X-Frame-Options", "X-Content-Type-Options", "Referrer-Policy"):
            assert f"proxy_hide_header {header};" in block, (conf, header)


@pytest.mark.parametrize("conf", CONFS)
def test_nginx_still_sets_those_headers_itself(conf):
    """Non-déclenchement : retirer ceux de l'API ne doit pas laisser la réponse sans en-tête."""
    head = (INFRA / conf).read_text().split("location")[0]
    for header in ("X-Frame-Options DENY", "X-Content-Type-Options nosniff", "Referrer-Policy origin"):
        assert f"add_header {header} always;" in head
