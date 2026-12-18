"""Pluggable sources for the opportunity radar.

A connector turns a saved search into research notes whose claims end with [S#] markers, plus the list of real
sources those markers point to (the same shape as Phase 2 research). Downstream code extracts signals from the
notes and drops any signal that does not cite one of these sources, so a connector can never introduce an
unsourced signal.

Built in:
- web_search: Claude's web search tool, restricted to RADAR_ALLOWED_DOMAINS (procurement portals, regulators,
  business news). Offline (LLM_PROVIDER=fake) it answers from seed/radar/signals.json.
- feeds: RSS/Atom feeds listed in RADAR_FEEDS (e.g. an LPSE or news feed), filtered by the search terms.

To add a source (e.g. a scraper for one procurement portal), write a class with `name` and `collect()` and add it
to CONNECTORS; then list it in RADAR_CONNECTORS.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from email.utils import parsedate_to_datetime
from typing import Protocol

import httpx
from defusedxml import ElementTree as ET

from app.config import get_settings
from app.models import RadarSearch
from app.services.llm.client import CallContext, get_llm

TYPE_LABELS = {
    "tender": "tenders / procurement", "regulation": "regulation", "expansion": "expansion",
    "digital_initiative": "digital initiatives", "news": "business news", "hiring": "hiring signals",
}


@dataclass
class ConnectorResult:
    name: str
    notes: str
    sources: list[dict]  # [{"sid": "S1", "url", "title", "page_age"}]
    warnings: list[str] = field(default_factory=list)


class Connector(Protocol):
    name: str

    def collect(self, search: RadarSearch, today: date, ctx: CallContext) -> ConnectorResult: ...


def target_text(search: RadarSearch) -> str:
    if search.mode == "client":
        return f"Client to watch: {search.client_name}" + (f" (industry: {search.industry})" if search.industry else "")
    parts = []
    if search.keywords:
        parts.append(f"Keywords: {search.keywords}")
    if search.industry:
        parts.append(f"Industry: {search.industry}")
    return "Discovery: find organisations in Indonesia with these signals. " + "; ".join(parts or ["(no filter)"])


def types_text(search: RadarSearch) -> str:
    types = search.signal_types or list(TYPE_LABELS)
    return ", ".join(TYPE_LABELS.get(t, t) for t in types)


class WebSearchConnector:
    name = "web_search"

    def collect(self, search: RadarSearch, today: date, ctx: CallContext) -> ConnectorResult:
        s = get_settings()
        notes = get_llm().web_research(
            "radar_search", ctx, max_uses=s.radar_max_searches, allowed_domains=s.radar_domains or None,
            today=today.isoformat(), mode=search.mode, target=target_text(search), signal_types=types_text(search),
            client_name=search.client_name or "", keywords=search.keywords or "", industry=search.industry or "",
        )
        return ConnectorResult(self.name, notes.text, notes.sources)


# ------------------------------------------------------------------ RSS / Atom
_ATOM = "{http://www.w3.org/2005/Atom}"


def _text(el, tag: str) -> str:
    found = el.find(tag)
    return (found.text or "").strip() if found is not None and found.text else ""


def _strip_html(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s)).strip()


def _feed_date(raw: str) -> str | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    if re.match(r"\d{4}-\d{2}-\d{2}", raw):
        return raw[:10]
    try:
        return parsedate_to_datetime(raw).date().isoformat()
    except (TypeError, ValueError):
        return None


def parse_feed(xml_text: str) -> list[dict]:
    """Items of an RSS 2.0 or Atom feed: [{"url", "title", "summary", "published"}]."""
    root = ET.fromstring(xml_text)
    items = []
    for it in root.iter("item"):
        items.append({"url": _text(it, "link"), "title": _text(it, "title"),
                      "summary": _strip_html(_text(it, "description"))[:800], "published": _feed_date(_text(it, "pubDate"))})
    for it in root.iter(f"{_ATOM}entry"):
        link = it.find(f"{_ATOM}link")
        items.append({"url": (link.get("href") if link is not None else "") or "", "title": _text(it, f"{_ATOM}title"),
                      "summary": _strip_html(_text(it, f"{_ATOM}summary") or _text(it, f"{_ATOM}content"))[:800],
                      "published": _feed_date(_text(it, f"{_ATOM}published") or _text(it, f"{_ATOM}updated"))})
    return [i for i in items if i["url"].startswith(("http://", "https://")) and i["title"]]


def _words(text: str) -> str:
    return " " + " ".join(re.findall(r"[a-z0-9]+", (text or "").lower())) + " "


def item_matches(search: RadarSearch, item: dict) -> bool:
    """Client mode: the client's name (without PT/Tbk) must appear as a phrase. Discovery: any search word."""
    text = _words(f"{item['title']} {item['summary']}")
    if search.mode == "client":
        from app.services.projects.workflow import normalize_client_name

        name = _words(normalize_client_name(search.client_name or ""))
        return name.strip() != "" and name in text
    stop = {"the", "and", "dan", "yang", "untuk"}
    terms = {t for t in _words(f"{search.keywords or ''} {search.industry or ''}").split() if len(t) > 2} - stop
    return not terms or any(f" {t} " in text for t in terms)


class FeedConnector:
    name = "feeds"
    MAX_ITEMS = 30

    def __init__(self, fetch=None):
        self._fetch = fetch or self._http_get

    @staticmethod
    def _http_get(url: str) -> str:
        r = httpx.get(url, timeout=get_settings().radar_feed_timeout_seconds, follow_redirects=True,
                      headers={"User-Agent": "am-pitch-assistant-radar/1.0"})
        r.raise_for_status()
        return r.text

    def collect(self, search: RadarSearch, today: date, ctx: CallContext) -> ConnectorResult:
        lines, sources, warnings, seen = [], [], [], set()
        for feed_url in get_settings().radar_feed_urls:
            try:
                items = parse_feed(self._fetch(feed_url))
            except Exception as e:  # one broken feed must not stop the run
                warnings.append(f"Feed {feed_url} could not be read ({type(e).__name__})")
                continue
            for item in items:
                if item["url"] in seen or not item_matches(search, item) or len(sources) >= self.MAX_ITEMS:
                    continue
                seen.add(item["url"])
                sid = f"S{len(sources) + 1}"
                sources.append({"sid": sid, "url": item["url"], "title": item["title"], "page_age": item["published"]})
                lines.append(f"ITEM: {item['title']}. {item['summary']} (published {item['published'] or 'unknown'}) [{sid}]")
        return ConnectorResult(self.name, "\n".join(lines), sources, warnings)


CONNECTORS: dict[str, type] = {"web_search": WebSearchConnector, "feeds": FeedConnector}


def active_connectors() -> list[Connector]:
    out = []
    for name in get_settings().radar_connector_names:
        cls = CONNECTORS.get(name)
        if cls is None:
            continue
        if name == "feeds" and not get_settings().radar_feed_urls:
            continue
        out.append(cls())
    return out
