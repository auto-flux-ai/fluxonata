"""Valeurs de sécurité livrées pour la production (audit du 2026-12-04, constats Z1-F1/F2/F12)."""

import os
import re
import subprocess
import sys
from pathlib import Path

from fluxonata import settings as app_settings

ROOT = Path(__file__).resolve().parents[2]


def active_lines(path):
    return [ln.strip() for ln in path.read_text().splitlines() if ln.strip() and not ln.lstrip().startswith("#")]


def test_the_prod_example_declares_the_proxy_count_and_no_insecure_cookies():
    lines = active_lines(ROOT / "infra" / ".env.prod.example")
    assert "ORCH_NUM_PROXIES=1" in lines
    assert not any(ln.startswith("ORCH_INSECURE_COOKIES") for ln in lines)


def test_the_kubernetes_base_declares_the_proxy_count():
    assert re.search(r'ORCH_NUM_PROXIES:\s*"1"', (ROOT / "infra/k8s/base/config.yaml").read_text())


def settings_in_subprocess(**env):
    code = "import django,os;os.environ.setdefault('DJANGO_SETTINGS_MODULE','fluxonata.settings');from django.conf import settings as s;print(s.SESSION_COOKIE_SECURE, s.SECURE_HSTS_SECONDS)"
    full = {**os.environ, "ORCH_DEBUG": "0", "ORCH_SECRET_KEY": "x" * 50, **env}
    out = subprocess.run(
        [sys.executable, "-I", "-c", f"import sys;sys.path.insert(0,'.');{code}"],
        cwd=ROOT / "backend",
        env=full,
        capture_output=True,
        text=True,
    )
    return out.stdout.split() if out.returncode == 0 else out.stderr


def test_hsts_and_secure_cookies_behind_tls():
    assert settings_in_subprocess(ORCH_BEHIND_TLS_PROXY="1") == ["True", "31536000"]


def test_hsts_can_be_disabled_and_is_absent_without_tls_proxy():
    assert settings_in_subprocess(ORCH_BEHIND_TLS_PROXY="1", ORCH_HSTS_SECONDS="0")[1] == "0"
    assert settings_in_subprocess()[1] == "0"


def test_dotenv_loader_reads_assignments_without_overwriting_environment(monkeypatch, tmp_path):
    dotenv = tmp_path / ".env"
    dotenv.write_text("# commentaire\n ORCH_TEST_DOTENV = depuis-fichier \nLIGNE_INVALIDE\n")
    monkeypatch.delenv("ORCH_TEST_DOTENV", raising=False)
    app_settings._load_dotenv(dotenv)
    assert os.environ["ORCH_TEST_DOTENV"] == "depuis-fichier"

    monkeypatch.setenv("ORCH_TEST_DOTENV", "déjà-présent")
    app_settings._load_dotenv(dotenv)
    assert os.environ["ORCH_TEST_DOTENV"] == "déjà-présent"
    app_settings._load_dotenv(tmp_path / "absent")
