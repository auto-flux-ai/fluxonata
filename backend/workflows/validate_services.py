"""Validation des étapes qui parlent à un service désigné par une connexion : SMTP, SFTP, SSH, annuaire, coffre, flux, agent, SQL."""

from catalog.models import Action
from vault.models import Connection

from .issues import issue


def _validate_smtp(n: dict, workspace, issues: list) -> None:
    nid = n["id"]
    fields = (
        ("to", "un destinataire"),
        ("subject", "l'objet"),
        ("body", "le corps du message (ou un modèle de document)"),
    )
    for field, label in fields:
        if field == "body" and str(n.get("body_model") or "").strip():
            continue  # le corps vient d'un modèle de document
        if not str(n.get(field) or "").strip():
            issues.append(issue(nid, "bad_smtp", f"Indiquez {label}."))
    if n.get("body_model") is not None and "{{" not in str(n.get("body_model")):
        issues.append(issue(nid, "bad_smtp", "Modèle de document : une expression, ex. {{ steps.modele.output }}."))
    cname = n.get("connection")
    if not isinstance(cname, str) or not cname:
        issues.append(issue(nid, "missing_connection", "Choisissez la connexion (type « Serveur SMTP »)."))
    elif not Connection.objects.filter(workspace=workspace, name=cname, kind="smtp").exists():
        issues.append(issue(nid, "unknown_connection", f"Connexion « Serveur SMTP » introuvable : {cname}."))
    if n.get("mode", "test") not in ("test", "reel"):
        issues.append(issue(nid, "bad_smtp", "Mode : « test » (simulation) ou « reel »."))
    if n.get("mode", "test") == "test":
        issues.append(
            issue(
                nid,
                "smtp_test_mode",
                "Mode test : aucun e-mail n'est envoyé (la sortie est simulée).",
                level="warning",
            )
        )


def _validate_sftp(n: dict, workspace, issues: list) -> None:
    nid = n["id"]
    if n.get("operation", "list") not in ("list", "read", "write", "delete"):
        issues.append(issue(nid, "bad_sftp", "Opération : list, read, write ou delete."))
    if not str(n.get("path") or "").strip():
        issues.append(issue(nid, "bad_sftp", "Indiquez le chemin du fichier ou du dossier."))
    if n.get("operation") == "write" and n.get("content") is None and not n.get("file"):
        issues.append(issue(nid, "bad_sftp", "Indiquez le contenu à écrire."))
    cname = n.get("connection")
    if not isinstance(cname, str) or not cname:
        issues.append(issue(nid, "missing_connection", "Choisissez la connexion (type « Serveur SFTP »)."))
    elif not Connection.objects.filter(workspace=workspace, name=cname, kind="sftp").exists():
        issues.append(issue(nid, "unknown_connection", f"Connexion « Serveur SFTP » introuvable : {cname}."))
    if n.get("mode", "test") not in ("test", "reel"):
        issues.append(issue(nid, "bad_sftp", "Mode : « test » (simulation) ou « reel »."))
    if n.get("mode", "test") == "test":
        issues.append(
            issue(
                nid,
                "sftp_test_mode",
                "Mode test : rien n'est envoyé au serveur (la sortie est simulée).",
                level="warning",
            )
        )


def _validate_ssh(n: dict, workspace, issues: list) -> None:
    """Static check of an SSH step. The same rules run again, on the evaluated values, when the step starts (`ssh_node.prepare`)."""
    from runs import ssh_node

    nid = n["id"]
    session = n.get("session", "exec")
    if session not in ssh_node.SESSIONS:
        issues.append(issue(nid, "bad_ssh", "Session : « exec » ou « shell »."))
    for code, message in ssh_node.chain_problems(n, workspace):
        issues.append(issue(nid, code, message))
    if n.get("mode", "test") not in ("test", "reel"):
        issues.append(issue(nid, "bad_ssh", "Mode : « test » (simulation) ou « reel »."))
    for problem in ssh_node.static_problems(n):
        issues.append(issue(nid, "bad_ssh", problem))
    if n.get("mode", "test") == "test":
        issues.append(
            issue(
                nid,
                "ssh_test_mode",
                "Mode test : aucune connexion n'est ouverte (la sortie est simulée).",
                level="warning",
            )
        )


def _validate_ldap(n: dict, workspace, issues: list) -> None:
    nid = n["id"]
    f = str(n.get("filter") or "").strip()
    if not (f.startswith("(") and f.endswith(")")) or f.count("(") != f.count(")"):
        issues.append(
            issue(nid, "bad_ldap", "Filtre LDAP entre parenthèses requis, ex. (&(objectClass=person)(mail={mail})).")
        )
    cname = n.get("connection")
    if not isinstance(cname, str) or not cname:
        issues.append(issue(nid, "missing_connection", "Choisissez la connexion (type « Annuaire LDAP »)."))
    elif not Connection.objects.filter(workspace=workspace, name=cname, kind="ldap").exists():
        issues.append(issue(nid, "unknown_connection", f"Connexion « Annuaire LDAP » introuvable : {cname}."))
    if n.get("scope", "sub") not in ("sub", "one", "base"):
        issues.append(issue(nid, "bad_ldap", "Portée : sub, one ou base."))
    if n.get("mode", "test") not in ("test", "reel"):
        issues.append(issue(nid, "bad_ldap", "Mode : « test » (simulation) ou « reel »."))
    if n.get("mode", "test") == "test":
        issues.append(
            issue(
                nid,
                "ldap_test_mode",
                "Mode test : aucune recherche n'est envoyée (la sortie est vide).",
                level="warning",
            )
        )


def _validate_vault(n: dict, workspace, issues: list) -> None:
    nid = n["id"]
    from vault.external import SEGMENT
    from vault.models import VaultConfig

    name = n.get("vault")
    if not isinstance(name, str) or not name.strip():
        issues.append(issue(nid, "missing_vault", "Choisissez le coffre."))
    elif "{{" not in name and (not SEGMENT.match(name) or not VaultConfig.objects.filter(name=name).exists()):
        issues.append(issue(nid, "unknown_vault", f"Coffre introuvable : {name}."))
    op = n.get("operation", "search")
    if op not in ("search", "read"):
        issues.append(issue(nid, "bad_vault", "Opération : search ou read."))
    if op == "read" and not str(n.get("path") or "").strip():
        issues.append(issue(nid, "bad_vault", "Indiquez le chemin de l'entrée à lire."))
    if n.get("keys") is not None and (not isinstance(n["keys"], list) or len(n["keys"]) > 20):
        issues.append(issue(nid, "bad_vault", "Clés : une liste de 20 noms au plus."))
    if n.get("mode", "test") not in ("test", "reel"):
        issues.append(issue(nid, "bad_vault", "Mode : « test » (simulation) ou « reel »."))
    if n.get("mode", "test") == "test":
        issues.append(
            issue(
                nid,
                "vault_test_mode",
                "Mode test : le coffre n'est pas contacté (la sortie est simulée).",
                level="warning",
            )
        )


def _validate_feed(n: dict, workspace, issues: list) -> None:
    from triggers import itemfilter

    nid = n["id"]
    url = str(n.get("url") or "").strip()
    if not url:
        issues.append(issue(nid, "missing_url", "Indiquez l'adresse du flux RSS / Atom."))
    elif "{{" not in url and not url.lower().startswith(("http://", "https://")):
        issues.append(issue(nid, "bad_feed", "L'adresse du flux commence par http:// ou https://."))
    for p in itemfilter.validate(n.get("item_filter")):
        issues.append(issue(nid, "bad_feed_filter", f"Filtre ({p['path'] or 'filtre'}) : {p['message']}"))
    limit = n.get("max_items")
    if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200):
        issues.append(issue(nid, "bad_feed", "Nombre d'éléments : un entier de 1 à 200."))
    if n.get("mode", "test") not in ("test", "reel"):
        issues.append(issue(nid, "bad_feed", "Mode : « test » (simulation) ou « reel »."))
    if n.get("mode", "test") == "test":
        issues.append(
            issue(nid, "feed_test_mode", "Mode test : le flux n'est pas lu (la sortie est vide).", level="warning")
        )


def _validate_agent(n: dict, workspace, issues: list) -> None:
    nid = n["id"]
    if not str(n.get("goal") or "").strip():
        issues.append(issue(nid, "bad_agent", "Décrivez l'objectif de l'agent."))
    tools = n.get("tools")
    if not isinstance(tools, list) or not tools or len(tools) > 10:
        issues.append(issue(nid, "bad_agent", "Choisissez de 1 à 10 actions que l'agent peut utiliser."))
    else:
        known = set(
            Action.objects.filter(workspace=workspace, slug__in=[t for t in tools if isinstance(t, str)]).values_list(
                "slug", flat=True
            )
        )
        for t in tools:
            if t not in known:
                issues.append(issue(nid, "unknown_action", f"Outil de l'agent introuvable dans le catalogue : {t}."))
        for t in Action.objects.filter(workspace=workspace, slug__in=list(known), status="proposed").values_list(
            "name", flat=True
        ):
            issues.append(issue(nid, "proposed_action", f"L'outil « {t} » est une proposition d'assistant non relue."))
    steps = n.get("max_steps")
    if steps is not None and (not isinstance(steps, int) or not 1 <= steps <= 10):
        issues.append(issue(nid, "bad_agent", "Nombre de tours : de 1 à 10."))
    if n.get("approval", "effectful") not in ("never", "effectful", "always"):
        issues.append(issue(nid, "bad_agent", "Approbation : never, effectful ou always."))
    if n.get("mode", "test") not in ("test", "reel"):
        issues.append(issue(nid, "bad_agent", "Mode : « test » (outils simulés) ou « reel »."))
    if n.get("mode", "test") == "test":
        issues.append(
            issue(
                nid,
                "agent_test_mode",
                "Mode test : l'agent interroge le modèle mais ses outils sont simulés (rien n'est exécuté).",
                level="warning",
            )
        )
    elif n.get("approval") == "never":
        issues.append(
            issue(
                nid,
                "agent_no_approval",
                "Mode réel sans approbation : l'agent peut exécuter des outils à effet externe sans validation humaine.",
                level="warning",
            )
        )


def _validate_sql(n: dict, workspace, issues: list) -> None:
    nid = n["id"]
    q = str(n.get("statement") or "").strip().rstrip(";").strip()
    if not q:
        issues.append(issue(nid, "bad_sql", "Saisissez la requête SQL (SELECT)."))
    elif ";" in q:
        issues.append(issue(nid, "bad_sql", "Une seule instruction par étape (pas de « ; » au milieu)."))
    elif len(q) > 8000:
        issues.append(issue(nid, "bad_sql", "Requête trop longue (8000 caractères au plus)."))
    cname = n.get("connection")
    if not isinstance(cname, str) or not cname:
        issues.append(
            issue(
                nid, "missing_connection", "Choisissez la connexion (type « Base PostgreSQL » ou « MySQL / MariaDB »)."
            )
        )
    elif not Connection.objects.filter(workspace=workspace, name=cname, kind__in=("postgres", "mysql")).exists():
        issues.append(issue(nid, "unknown_connection", f"Connexion « Base PostgreSQL » introuvable : {cname}."))
    if n.get("mode", "test") not in ("test", "reel"):
        issues.append(issue(nid, "bad_sql", "Mode : « test » (simulation) ou « reel »."))
    if n.get("mode", "test") == "test":
        issues.append(
            issue(
                nid, "sql_test_mode", "Mode test : aucune requête n'est envoyée (la sortie est vide).", level="warning"
            )
        )
