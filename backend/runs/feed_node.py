"""The « Flux RSS / Atom » step: reads a feed (RSS 0.9x / 1.0 / 2.0, Atom 1.0) and returns its items, optionally filtered.

Same engine as the feed triggers (`triggers.feeds`, `triggers.itemfilter`): the address is checked like every outgoing call
(`core.netsec`: no internal address unless the operator allowed it, redirects re-checked), the answer is capped (2 MiB, 200 items),
XML entities are never resolved. The step has no memory: it returns what the feed holds NOW (use a feed trigger to react to NEW
items, or the « Cache » step to remember). Read-only; runs in a worker; `mode: test` contacts nothing."""

from audit.models import record
from triggers import feeds, itemfilter

MAX_ITEMS = feeds.MAX_ITEMS


class FeedStepError(Exception):
    def __init__(self, code: str, message: str, next_step: str = "Corrigez la configuration de l'étape."):
        super().__init__(message)
        self.code, self.message, self.next_step = code, message, next_step


def prepare(node: dict, resolve, ctx: dict, workspace_id, environment_id) -> dict:
    url = str(resolve(node.get("url", ""), ctx) or "").strip()
    if not url.lower().startswith(("http://", "https://")) or len(url) > 1000:
        raise FeedStepError("FEED_CONFIG", "Indiquez l'adresse du flux (http:// ou https://, 1000 caractères au plus).")
    flt = node.get("item_filter") or {}
    problems = itemfilter.validate(flt)
    if problems:
        first = problems[0]
        raise FeedStepError("FEED_FILTER", f"Filtre invalide ({first['path'] or 'filtre'} : {first['message']}).")
    limit = node.get("max_items")
    return {
        "mode": "reel" if node.get("mode") == "reel" else "test",
        "url": url,
        "item_filter": flt,
        "max_items": limit if isinstance(limit, int) and 1 <= limit <= MAX_ITEMS else 50,
        "keep": "passed" if node.get("only_matching", True) is not False else "all",
    }


def simulated_output(spec: dict) -> dict:
    return {"title": "", "format": "", "link": "", "items": [], "count": 0, "read": 0, "filtered": 0, "simulated": True}


def execute(sr) -> tuple[dict | None, dict | None]:
    spec = sr.http_job["spec"]
    try:
        data, _ = feeds.fetch(spec["url"])
        parsed = feeds.parse(data or b"")
    except feeds.FeedError as exc:
        return None, {
            "code": "FEED_ERROR",
            "message": str(exc),
            "next_step": "Vérifiez l'adresse du flux et qu'elle est joignable depuis la plate-forme.",
        }
    kept, filtered = [], 0
    for item in parsed["items"]:
        verdict = itemfilter.evaluate(spec["item_filter"], item)
        row = {**item, "passed": verdict.passed, "score": verdict.score, "why": verdict.why[:8]}
        if verdict.passed or spec["keep"] == "all":
            kept.append(row)
        if not verdict.passed:
            filtered += 1
    items = kept[: spec["max_items"]]
    record(
        "feed.read",
        workspace=sr.run.workspace,
        target=sr.run,
        host=spec["url"].split("/")[2][:100],
        read=len(parsed["items"]),
        kept=len(items),
    )
    return {
        "title": parsed.get("title", ""),
        "format": parsed.get("format", ""),
        "link": parsed.get("link", ""),
        "items": items,
        "count": len(items),
        "read": len(parsed["items"]),
        "filtered": filtered,
        "simulated": False,
    }, None
