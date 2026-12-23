"""Fetch one radar source and return normalised, unverified news metadata."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from html import unescape
from typing import Any
from urllib.parse import quote, urlsplit
from xml.etree import ElementTree

import httpx

from fieldnote.providers.base import ProviderError
from fieldnote.providers.tinyfish import TinyFishResearchGateway
from fieldnote.radar.sources import OFFICIAL_HANDLES, RadarSource
from fieldnote.services.urls import canonicalize_url

MAX_FEED_BYTES = 6_291_456
KEEP_DAYS = 14
AI_TOPIC = re.compile(
    r"\b(ai|a\.i\.|artificial intelligence|machine learning|deep learning|llms?|language models?|foundation models?|gpt[-\w.]*|chatgpt|codex"
    r"|claude|anthropic|openai|gemini|gemma|deepmind|llama[-\w.]*|mistral|qwen[-\w.]*|deepseek[-\w.]*|glm[-\w.]*|kimi|grok|nemotron|phi-\d"
    r"|rag|retrieval[- ]augmented|agents?|agentic|mcp|fine[- ]?tun\w+|inference|transformers?|diffusion|neural|embeddings?|tokenizer|open[- ]weights?"
    r"|vllm|ollama|langchain|langgraph|hugging ?face|copilot|cursor|prompt(?:ing| injection)|reinforcement learning|rlhf|gpus?|tpus?|cuda)\b", re.I)
_NOISE = re.compile(
    r"\b(we(?:['’]re| are) hiring|now hiring|is hiring|job (?:opening|alert)|jobs? in|apply now|webinar|register now|sponsored|coupon|discount|giveaway"
    r"|airdrop|presale|\$[A-Z]{3,6} token|crypto|stock(?:s)? to buy|price target|shares (?:rise|fall|jump|slip)|horoscope)\b", re.I)


_SKIPPED_HOSTS = frozenset({"instagram.com", "facebook.com", "tiktok.com", "youtube.com", "pinterest.com", "threads.com", "x.com", "linkedin.com"})
_ARTICLE_PATH = re.compile(r"/(?:news|research|engineering|blog)/[\w-]{4,}")


class RadarError(Exception):
    """A public-safe source failure. The upstream body is never kept."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(slots=True)
class Collected:
    items: list[dict[str, Any]] = field(default_factory=list)
    etag: str | None = None
    last_modified: str | None = None
    not_modified: bool = False


def clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]*>", " ", unescape(str(value or ""))))).strip()


def parse_when(value: Any, now: datetime) -> datetime | None:
    """Read feed dates and the relative forms search results use."""
    text = str(value or "").strip()
    if not text:
        return None
    if match := re.fullmatch(r"(?:about |over )?(an?|\d+) (minute|min|hour|hr|day|week)s? ago", text, re.I):
        count = 1 if match[1].lower() in {"a", "an"} else int(match[1])
        unit = {"minute": 1, "min": 1, "hour": 60, "hr": 60, "day": 1440, "week": 10_080}[match[2].lower()]
        return now - timedelta(minutes=count * unit) if count * unit < 5_000_000 else None
    if text.casefold() == "yesterday":
        return now - timedelta(days=1)
    parsed: datetime | None = None
    for read in (
        lambda: datetime.fromisoformat(text.replace("Z", "+00:00")), lambda: parsedate_to_datetime(text),
        lambda: datetime.strptime(text, "%b %d, %Y"), lambda: datetime.strptime(text, "%B %d, %Y"),
    ):
        try:
            parsed = read()
            break
        except (ValueError, TypeError, OverflowError, IndexError):
            continue
    if parsed is None:
        return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def make_item(
    source: RadarSource, url: str, title: Any, now: datetime, *, summary: Any = "", published: datetime | None = None,
    engagement: Any = 0, discussion_url: str | None = None, publisher: str | None = None, authority: int | None = None,
) -> dict[str, Any] | None:
    """Return a bounded item, or None when it is stale, unsafe or off-topic."""
    name, text = clean_text(title)[:300], clean_text(summary)[:800]
    if not name:
        return None
    try:
        link = canonicalize_url(url)
    except ValueError:
        return None
    if published and not now - timedelta(days=KEEP_DAYS) <= published <= now + timedelta(hours=1):
        return None
    if _NOISE.search(f"{name} {text}") or (source.needs_ai_topic and not AI_TOPIC.search(f"{name} {text}")):
        return None
    return {
        "id": hashlib.sha256(f"{source.id}|{link}".encode()).hexdigest()[:32], "source_id": source.id, "channel": source.channel,
        "url": link, "title": name, "summary": text, "publisher": (publisher or source.publisher)[:120],
        "authority": source.authority if authority is None else authority,
        "engagement": max(0, min(int(engagement), 10_000_000)) if isinstance(engagement, (int, float)) else 0,
        "discussion_url": discussion_url, "published_at": min(published, now) if published else None,
    }


def parse_feed(raw: bytes, source: RadarSource, now: datetime) -> list[dict[str, Any]]:
    # Bound before parsing; refuse DTD/entities, including UTF-16 encodings.
    if len(raw) > MAX_FEED_BYTES or b"\x00" in raw or re.search(rb"<!\s*(?:DOCTYPE|ENTITY)", raw[:4096] + raw[-4096:], re.I) or b"<!ENTITY" in raw:
        raise RadarError("invalid_feed")
    try:
        root = ElementTree.fromstring(raw)
    except ElementTree.ParseError:
        raise RadarError("invalid_feed") from None
    nodes = [node for node in root.iter() if node.tag.rsplit("}", 1)[-1] in {"item", "entry"}]
    results = []
    for entry in nodes[:120]:
        fields: dict[str, str] = {}
        for node in entry:
            key = node.tag.rsplit("}", 1)[-1]
            if key == "link" and node.attrib.get("rel", "alternate") != "alternate":
                continue
            fields.setdefault(key, node.attrib.get("href", "") or "".join(node.itertext()))
        published = parse_when(fields.get("pubDate") or fields.get("published") or fields.get("date"), now)
        if published is None and source.channel == "code":
            published = parse_when(fields.get("updated"), now)  # GitHub releases carry only this date.
        title = fields.get("title", "")
        if source.channel == "code":
            if re.search(r"(?:alpha|beta|rc|nightly|preview|dev)[.\d-]*$", title.strip(), re.I):
                continue
            title = f"{source.publisher.removesuffix(' releases')} {title}" if source.publisher.split()[0].casefold() not in title.casefold() else title
        item = make_item(source, fields.get("link", ""), title, now, published=published,
                         summary=fields.get("description") or fields.get("summary") or fields.get("content") or "")
        if item and published:
            results.append(item)
    if source.channel == "code":
        return results[:3]  # Projects that tag every commit must not flood the list.
    return results


async def _get(client: httpx.AsyncClient, url: str, headers: dict[str, str] | None = None) -> tuple[int, bytes, httpx.Headers]:
    # Fixed endpoints only: no credentials, redirects or environment proxies.
    try:
        async with client.stream("GET", url, follow_redirects=False, timeout=20, headers={
            "Accept": "application/rss+xml, application/atom+xml, application/json, application/xml;q=0.9, */*;q=0.1",
            "User-Agent": "Mozilla/5.0 (compatible; feed-reader)", **(headers or {}),
        }) as response:
            if response.status_code == 304:
                return 304, b"", response.headers
            if response.status_code != 200:
                raise RadarError(f"http_{response.status_code}")
            body = bytearray()
            async for chunk in response.aiter_bytes(chunk_size=65_536):
                body.extend(chunk)
                if len(body) > MAX_FEED_BYTES:
                    raise RadarError("response_too_large")
            return 200, bytes(body), response.headers
    except httpx.HTTPError:
        raise RadarError("source_unreachable") from None


async def _json(client: httpx.AsyncClient, url: str) -> Any:
    _, body, _ = await _get(client, url)
    try:
        return json.loads(body)
    except ValueError:
        raise RadarError("invalid_response") from None


async def _hacker_news(client: httpx.AsyncClient, source: RadarSource, now: datetime) -> list[dict[str, Any]]:
    since = int((now - timedelta(days=2)).timestamp())
    items = []
    for url in (
        "https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage=60",
        "https://hn.algolia.com/api/v1/search_by_date?tags=story&hitsPerPage=200&numericFilters=" + quote(f"points>20,created_at_i>{since}"),
    ):
        payload = await _json(client, url)
        for hit in payload.get("hits", []) if isinstance(payload, dict) else []:
            thread = f"https://news.ycombinator.com/item?id={hit.get('objectID')}"
            items.append(make_item(source, hit.get("url") or thread, hit.get("title"), now, engagement=hit.get("points") or 0,
                                   published=parse_when(hit.get("created_at"), now), discussion_url=thread))
    return [item for item in items if item]


async def _hf_papers(client: httpx.AsyncClient, source: RadarSource, now: datetime) -> list[dict[str, Any]]:
    items = []
    for row in await _json(client, source.url) or []:
        paper = row.get("paper") if isinstance(row, dict) else None
        if isinstance(paper, dict) and paper.get("id"):
            identity = quote(str(paper["id"]), safe=".")
            items.append(make_item(
                source, f"https://arxiv.org/abs/{identity}", paper.get("title"), now, summary=paper.get("ai_summary") or paper.get("summary"),
                published=parse_when(paper.get("submittedOnDailyAt") or row.get("publishedAt"), now), engagement=paper.get("upvotes") or 0,
                discussion_url=f"https://huggingface.co/papers/{identity}"))
    return [item for item in items if item]


async def _hf_models(client: httpx.AsyncClient, source: RadarSource, now: datetime) -> list[dict[str, Any]]:
    items = []
    for row in await _json(client, source.url) or []:
        name = str(row.get("id") or row.get("modelId") or "") if isinstance(row, dict) else ""
        created = parse_when(row.get("createdAt"), now) if name else None
        if created and re.fullmatch(r"[\w.-]+/[\w.-]+", name) and not re.search(r"gguf|awq|gptq|mlx|[-_]\dbit|fp8|uncensored|abliterated", name, re.I):
            organisation, model = name.split("/")
            items.append(make_item(
                source, f"https://huggingface.co/{name}", f"{organisation} released {model} on Hugging Face", now,
                summary=f"Trending {row.get('pipeline_tag') or 'model'} with {row.get('likes', 0)} likes and {row.get('downloads', 0)} downloads.",
                published=created, engagement=row.get("likes") or 0))
    return [item for item in items if item]


def _social_identity(url: str, title: str) -> tuple[str | None, str, int]:
    """Return handle, cleaned title and authority for an X or LinkedIn result."""
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    if host.endswith("linkedin.com"):
        match = re.match(r"(.{2,60}?)(?:['’]s Post\b|\s+on LinkedIn\b)", title)
        return None, f"{match[1]} on LinkedIn" if match else "LinkedIn", 1
    match = re.search(r"\(@(\w{1,15})\)", title) or re.search(r"x\.com/(\w{1,15})/status/", url)
    handle = match[1] if match else None
    return handle, f"@{handle} on X" if handle else "X", 5 if handle and handle.casefold() in OFFICIAL_HANDLES else 1


async def _search(gateway: TinyFishResearchGateway, source: RadarSource, now: datetime) -> list[dict[str, Any]]:
    try:
        rows = await gateway.search_recent(
            source.query, news=not source.domains, include_domains=source.domains, recency_minutes=source.recency_minutes)
    except ProviderError as exc:
        raise RadarError(exc.code) from None
    items = []
    for row in rows:
        url, title, snippet = str(row.get("url") or ""), clean_text(row.get("title")), clean_text(row.get("snippet"))
        published = parse_when(row.get("date"), now)
        if source.channel == "social":
            path = urlsplit(url).path
            if not re.search(r"/status/\d+|/posts/|/pulse/|/feed/update/", path) and "pic.x.com" not in url:
                continue  # Profiles, job boards and search pages.
            _, publisher, authority = _social_identity(url, title)
            headline = re.split(r"(?<=[.!?])\s", snippet, maxsplit=1)[0] if snippet else title
            items.append(make_item(source, url, headline[:200], now, summary=snippet, published=published, publisher=publisher, authority=authority))
            continue
        host = (urlsplit(url).hostname or "").removeprefix("www.")
        if host in _SKIPPED_HOSTS or (source.channel == "official" and published is None and not _ARTICLE_PATH.search(urlsplit(url).path)):
            continue
        publisher = source.publisher if source.channel == "official" else clean_text(row.get("publisher") or row.get("site_name")) or (urlsplit(url).hostname or "News")
        items.append(make_item(source, url, title, now, summary=snippet, published=published, publisher=publisher))
    return [item for item in items if item]


async def collect(
    source: RadarSource, client: httpx.AsyncClient, *, gateway: TinyFishResearchGateway | None = None,
    etag: str | None = None, last_modified: str | None = None, now: datetime | None = None,
) -> Collected:
    now = now or datetime.now(UTC)
    try:
        if source.kind == "search":
            if gateway is None:
                raise RadarError("search_not_configured")
            return Collected(await _search(gateway, source, now))
        if source.kind == "hacker_news":
            return Collected(await _hacker_news(client, source, now))
        if source.kind == "hf_papers":
            return Collected(await _hf_papers(client, source, now))
        if source.kind == "hf_models":
            return Collected(await _hf_models(client, source, now))
    except (AttributeError, TypeError, KeyError):
        raise RadarError("invalid_response") from None
    conditional = {**({"If-None-Match": etag} if etag else {}), **({"If-Modified-Since": last_modified} if last_modified else {})}
    status, body, headers = await _get(client, source.url, conditional)
    if status == 304:
        return Collected(etag=etag, last_modified=last_modified, not_modified=True)
    return Collected(parse_feed(body, source, now), (headers.get("etag") or "")[:300] or None, (headers.get("last-modified") or "")[:100] or None)


def fixture_items(now: datetime) -> list[dict[str, Any]]:
    """Clearly synthetic stories for development without any network."""
    source = RadarSource("fixture", "Synthetic fixture", "fixture", 3, 60)
    rows = (
        ("https://example.org/fixture/retrieval", "[Synthetic] Evaluating a retrieval system", 2),
        ("https://example.org/fixture/agents", "[Synthetic] A demonstration agent framework release", 9),
    )
    items = [make_item(source, url, title, now, summary="A demonstration story, not a real announcement or source.",
                       published=now - timedelta(hours=age)) for url, title, age in rows]
    return [item for item in items if item]
