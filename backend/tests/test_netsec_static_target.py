"""Politique d'adresses sans résolution de nom, pour une connexion faite depuis un autre réseau (runner imposé)."""

import pytest

from core import netsec


@pytest.fixture(autouse=True)
def _no_managed_hosts():
    """Seule la liste de l'environnement compte ici : la liste gérée (mise en cache quelques secondes) peut venir d'un autre test."""
    previous = netsec._managed_source
    netsec.set_managed_source(None)
    yield
    netsec.set_managed_source(previous)


@pytest.mark.parametrize(
    "host",
    [
        "169.254.169.254",
        "169.254.1.1",
        "fe80::1",
        "0.0.0.0",
        "224.0.0.1",
        "[fe80::1]",
        "metadata.google.internal",
        "metadata",
        "",
    ],
)
def test_never_allowed_addresses_and_metadata_names_are_refused(host, settings):
    settings.ORCH_EGRESS_ALLOWLIST = host  # même listé : une adresse jamais autorisée le reste
    with pytest.raises(netsec.UnsafeURL):
        netsec.check_static_target(host)


@pytest.mark.parametrize("host", ["10.1.2.3", "192.168.0.10", "172.16.5.5", "127.0.0.1", "::1"])
def test_a_private_literal_address_needs_an_operator_allowance(host, settings):
    settings.ORCH_EGRESS_ALLOWLIST = ""
    with pytest.raises(netsec.UnsafeURL):
        netsec.check_static_target(host)
    settings.ORCH_EGRESS_ALLOWLIST = host
    netsec.reset_allowlist_cache()
    netsec.check_static_target(host)  # autorisée explicitement : acceptée


@pytest.mark.parametrize("host", ["8.8.8.8", "93.184.216.34", "serveur.interne", "db01.corp.example", "Bastion"])
def test_public_addresses_and_names_pass_the_static_check(host, settings):
    """Un nom n'est pas jugé ici : le garde du runner refuse les adresses interdites vers lesquelles il se résout."""
    settings.ORCH_EGRESS_ALLOWLIST = ""
    netsec.check_static_target(host)
