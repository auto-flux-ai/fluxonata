"""Lecture d'un flux RSS (0.9x, 1.0 / RDF, 2.0) ou Atom 1.0 : des éléments normalisés, de façon sûre.

Sûreté (le contenu d'un flux est une donnée NON FIABLE) : l'adresse passe par `core.netsec` (aucune adresse interne, redirections revérifiées une à une, trois au plus),
la taille est bornée (2 Mio), le XML est lu sans entités ni accès réseau ni DTD (pas de « milliard de rires », pas de XXE), le HTML des résumés est réduit à du texte, jamais
affiché ni exécuté, et chaque champ est borné. Un flux illisible est une erreur claire, pas une exception."""

import hashlib
import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

from lxml import etree
from lxml import html as lxml_html

from core import netsec

MAX_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 3
MAX_ITEMS = 200  # éléments lus par relevé (les plus récents du flux)
TEXT_MAX = {"title": 300, "summary": 2000, "content": 8000, "link": 1000, "author": 200, "category": 80}
ATOM = "{http://www.w3.org/2005/Atom}"
CONTENT = "{http://purl.org/rss/1.0/modules/content/}"
DC = "{http://purl.org/dc/elements/1.1/}"
RSS1 = "{http://purl.org/rss/1.0/}"
RDF = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}"
MEDIA = "{http://search.yahoo.com/mrss/}"

PARSER = etree.XMLParser(
    resolve_entities=False,
    no_network=True,
    load_dtd=False,
    dtd_validation=False,
    huge_tree=False,
    remove_comments=True,
    remove_pis=True,
)


class FeedError(Exception):
    """Un flux qu'on ne peut pas lire (message en français, dit quoi faire)."""


def plain(text, limit: int) -> str:
    """Un texte (peut-être du HTML) réduit à du texte brut, espaces normalisés, borné. Jamais de balise, de script ni de style conservés."""
    if not text:
        return ""
    raw = str(text)
    if "<" in raw and ">" in raw:
        try:
            tree = lxml_html.fromstring(f"<div>{raw}</div>")
            for bad in list(tree.iter("script", "style", "noscript")):
                if (parent := bad.getparent()) is not None:
                    parent.remove(bad)
            raw = " ".join(str(x) for x in tree.itertext())
        except (etree.ParserError, etree.XMLSyntaxError, ValueError):
            raw = re.sub(r"<[^>]*>", " ", raw)
    return re.sub(r"\s+", " ", raw).strip()[:limit]


def _iso(value) -> str | None:
    """Une date de flux (RFC 822 ou ISO 8601) en ISO 8601 UTC ; None si elle n'est pas lisible."""
    if not value or not str(value).strip():
        return None
    text = str(value).strip()
    when = None
    try:
        when = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        try:
            when = parsedate_to_datetime(text)
        except (TypeError, ValueError, IndexError):
            return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return when.astimezone(UTC).isoformat(timespec="seconds")


def _text(el, *names) -> str:
    for name in names:
        found = el.find(name)
        if found is not None:
            if found.text and found.text.strip():
                return found.text.strip()
            if len(found):  # contenu XHTML (Atom type="xhtml") : le texte de ses descendants
                return " ".join(found.itertext()).strip()
    return ""


def _stable_id(item: dict) -> str:
    base = item["guid"] or item["link"] or (item["title"] + (item["published"] or ""))
    return base if base and len(base) <= 190 else hashlib.sha256(base.encode()).hexdigest()


def _rss_item(el) -> dict:
    link = _text(el, "link", f"{RSS1}link")
    item = {
        "guid": _text(el, "guid"),
        "title": plain(_text(el, "title", f"{RSS1}title"), TEXT_MAX["title"]),
        "link": link[: TEXT_MAX["link"]],
        "summary": plain(_text(el, "description", f"{RSS1}description"), TEXT_MAX["summary"]),
        "content": plain(_text(el, f"{CONTENT}encoded"), TEXT_MAX["content"]),
        "published": _iso(_text(el, "pubDate", f"{DC}date")),
        "updated": None,
        "author": plain(_text(el, "author", f"{DC}creator"), TEXT_MAX["author"]),
        "categories": [
            plain(c.text, TEXT_MAX["category"])
            for c in [*el.findall("category"), *el.findall(f"{DC}subject")]
            if c.text and c.text.strip()
        ][:20],
        "enclosures": [
            {"url": e.get("url", "")[:1000], "type": e.get("type", ""), "length": e.get("length", "")}
            for e in el.findall("enclosure")
            if e.get("url")
        ][:5],
    }
    if not item["guid"] and el.get(f"{RDF}about"):
        item["guid"] = el.get(f"{RDF}about")  # RSS 1.0 : l'identifiant est l'attribut rdf:about
    return item


def _atom_link(el) -> str:
    chosen = ""
    for link in el.findall(f"{ATOM}link"):
        rel = link.get("rel", "alternate")
        if rel == "alternate" and link.get("href"):
            return link.get("href")
        chosen = chosen or (link.get("href") or "")
    return chosen


def _atom_item(el) -> dict:
    return {
        "guid": _text(el, f"{ATOM}id"),
        "title": plain(_text(el, f"{ATOM}title"), TEXT_MAX["title"]),
        "link": _atom_link(el)[: TEXT_MAX["link"]],
        "summary": plain(_text(el, f"{ATOM}summary"), TEXT_MAX["summary"]),
        "content": plain(_text(el, f"{ATOM}content"), TEXT_MAX["content"]),
        "published": _iso(_text(el, f"{ATOM}published", f"{ATOM}updated")),
        "updated": _iso(_text(el, f"{ATOM}updated")),
        "author": plain(
            _text(el.find(f"{ATOM}author") if el.find(f"{ATOM}author") is not None else el, f"{ATOM}name"),
            TEXT_MAX["author"],
        ),
        "categories": [
            plain(c.get("term") or c.get("label"), TEXT_MAX["category"])
            for c in el.findall(f"{ATOM}category")
            if c.get("term") or c.get("label")
        ][:20],
        "enclosures": [
            {"url": (link.get("href") or "")[:1000], "type": link.get("type", ""), "length": link.get("length", "")}
            for link in el.findall(f"{ATOM}link")
            if link.get("rel") == "enclosure" and link.get("href")
        ][:5],
    }


def parse(data: bytes) -> dict:
    """Le flux : `{"format", "title", "link", "items": [...]}`. Chaque élément : id (stable), title, link, summary, content, published, updated, author, categories, enclosures."""
    if not data or not data.strip():
        raise FeedError("Le flux est vide.")
    if len(data) >= MAX_BYTES:
        raise FeedError(f"Le flux dépasse {MAX_BYTES // (1024 * 1024)} Mio : il est refusé.")
    try:
        root = etree.fromstring(data, PARSER)
    except etree.XMLSyntaxError as exc:
        raise FeedError(f"Le contenu n'est pas du XML lisible ({str(exc)[:80]}).") from None
    tag = etree.QName(root).localname
    ns = etree.QName(root).namespace or ""
    if tag == "feed" and ns == ATOM[1:-1]:
        fmt, nodes, make = "atom", root.findall(f"{ATOM}entry"), _atom_item
        meta = {"title": plain(_text(root, f"{ATOM}title"), 200), "link": _atom_link(root)}
    elif tag == "rss":
        channel = root.find("channel")
        if channel is None:
            raise FeedError("Flux RSS sans élément « channel ».")
        fmt, nodes, make = "rss", channel.findall("item"), _rss_item
        meta = {"title": plain(_text(channel, "title"), 200), "link": _text(channel, "link")}
    elif tag == "RDF":
        fmt, nodes, make = "rss1", [*root.findall(f"{RSS1}item"), *root.findall("item")], _rss_item
        channel = root.find(f"{RSS1}channel")
        meta = {
            "title": plain(_text(channel, f"{RSS1}title") if channel is not None else "", 200),
            "link": _text(channel, f"{RSS1}link") if channel is not None else "",
        }
    else:
        raise FeedError("Ce n'est ni un flux RSS ni un flux Atom (élément racine : « " + tag[:30] + " »).")
    items = []
    for node in nodes[:MAX_ITEMS]:
        item = make(node)
        item["id"] = _stable_id(item)
        item.pop("guid", None)
        item["feed"] = {"title": meta["title"], "link": meta["link"][:500], "format": fmt}
        items.append(item)
    return {"format": fmt, **meta, "items": items}


def fetch(url: str, etag: str = "", modified: str = "", timeout: float = 15):
    """Télécharge le flux : (octets | None, état). `None` avec `not_modified` si le serveur dit que rien n'a changé (304). Redirections suivies (3 au plus), chacune revérifiée.
    Retourne `(data, validators)` où `validators` = {"etag", "last_modified", "not_modified"}."""
    headers = {"Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.5"}
    if etag:
        headers["If-None-Match"] = etag
    if modified:
        headers["If-Modified-Since"] = modified
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        try:
            status, resp, body = netsec.safe_request(
                "GET", current, headers=headers, timeout=timeout, max_bytes=MAX_BYTES + 1
            )
        except netsec.UnsafeURL as exc:
            raise FeedError(f"Adresse refusée : {exc}") from None
        except OSError as exc:
            raise FeedError(f"Le serveur du flux n'a pas répondu ({type(exc).__name__}).") from None
        low = {k.lower(): v for k, v in resp.items()}
        if status == 304:
            return None, {"etag": etag, "last_modified": modified, "not_modified": True}
        if status in (301, 302, 303, 307, 308) and low.get("location"):
            from urllib.parse import urljoin

            current = urljoin(current, low["location"])
            continue
        if status != 200:
            raise FeedError(f"Le serveur du flux a répondu {status}.")
        return body, {
            "etag": low.get("etag", "")[:200],
            "last_modified": low.get("last-modified", "")[:100],
            "not_modified": False,
        }
    raise FeedError(f"Trop de redirections ({MAX_REDIRECTS} au plus).")
