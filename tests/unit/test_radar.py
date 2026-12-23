"""Radar collection, grouping and ranking without any network."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from fieldnote.providers.tinyfish import TinyFishResearchGateway
from fieldnote.radar.collect import RadarError, collect, make_item, parse_feed, parse_when
from fieldnote.radar.poller import active_sources
from fieldnote.radar.sources import SOURCES, RadarSource
from fieldnote.radar.stories import build_stories, cluster
from fieldnote.settings import Settings

NOW = datetime(2026, 12, 23, 12, tzinfo=UTC)
FEED = RadarSource("lab", "Lab", "official", 5, 10, "https://example.org/feed.xml")
NEWS = RadarSource("paper", "Paper", "news", 3, 15, "https://example.com/feed.xml", needs_ai_topic=True)


def rss(*items):
    return ("<rss><channel>" + "".join(
        f"<item><title>{title}</title><link>{link}</link><pubDate>{date}</pubDate><description>{text}</description></item>"
        for title, link, date, text in items) + "</channel></rss>").encode()


def item(id, title, *, source="a", publisher="Lab", channel="official", authority=5, hours=2, engagement=0, url=None, summary=""):
    seen = NOW - timedelta(hours=hours)
    return {"id": id, "source_id": source, "channel": channel, "url": url or f"https://example.com/{id}", "title": title, "summary": summary,
            "publisher": publisher, "authority": authority, "engagement": engagement, "discussion_url": None, "published_at": seen, "first_seen_at": seen}


def client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_source_catalogue_is_unique_https_and_bounded():
    assert len({source.id for source in SOURCES}) == len(SOURCES)
    assert all(source.url.startswith("https://") for source in SOURCES if source.kind == "feed")
    assert all(source.minutes >= 10 and 1 <= source.authority <= 5 for source in SOURCES)
    searches = [source for source in SOURCES if source.kind == "search"]
    assert sum(1440 / source.minutes for source in searches) <= Settings(_env_file=None).radar_daily_searches


@pytest.mark.parametrize("value,expected", [
    ("Tue, 22 Dec 2026 12:00:00 GMT", 24), ("2026-12-23T10:00:00Z", 2), ("3 hours ago", 3), ("yesterday", 24), ("Dec 22, 2026", 36),
])
def test_dates_from_feeds_and_search_results(value, expected):
    assert parse_when(value, NOW) == NOW - timedelta(hours=expected)


@pytest.mark.parametrize("value", ["", None, "soon", "99999999999 days ago"])
def test_unreadable_dates_stay_unknown(value):
    assert parse_when(value, NOW) is None


def test_feed_keeps_recent_relevant_plain_text_items():
    raw = rss(
        ("New &lt;b&gt;LLM&lt;/b&gt; cache", "https://example.com/a?utm_source=x", "Wed, 23 Dec 2026 09:00:00 GMT", "&lt;script&gt;x&lt;/script&gt; text"),
        ("Gardening tips", "https://example.com/b", "Wed, 23 Dec 2026 09:00:00 GMT", "Roses"),
        ("Old LLM news", "https://example.com/c", "Wed, 02 Dec 2026 09:00:00 GMT", ""),
        ("LLM webinar: register now", "https://example.com/d", "Wed, 23 Dec 2026 09:00:00 GMT", ""),
        ("LLM from a script link", "javascript:alert(1)", "Wed, 23 Dec 2026 09:00:00 GMT", ""),
    )
    found = parse_feed(raw, NEWS, NOW)
    assert [entry["title"] for entry in found] == ["New LLM cache"]
    assert "<" not in found[0]["summary"] and found[0]["url"] == "https://example.com/a"


@pytest.mark.parametrize("raw", [b"<!DOCTYPE x [<!ENTITY a 'b'>]><rss/>", b"not xml", b"<rss>\x00</rss>"])
def test_unsafe_or_broken_feeds_are_refused(raw):
    with pytest.raises(RadarError, match="invalid_feed"):
        parse_feed(raw, FEED, NOW)


def test_prereleases_are_skipped_for_code_releases():
    source = RadarSource("gh", "vLLM releases", "code", 4, 30, "https://github.com/v/v/releases.atom")
    entry = "<entry><title>{}</title><link href='https://github.com/v/v/{}'/><updated>2026-12-23T09:00:00Z</updated></entry>"
    raw = f"<feed>{entry.format('v0.9.1', '1')}{entry.format('v0.9.2rc1', '2')}</feed>".encode()
    assert [found["title"] for found in parse_feed(raw, source, NOW)] == ["vLLM v0.9.1"]


@pytest.mark.asyncio
async def test_conditional_request_redirect_and_error_handling():
    seen = []

    def respond(request):
        seen.append(request)
        return httpx.Response(304) if request.headers.get("if-none-match") == '"v1"' else httpx.Response(302, headers={"location": "http://127.0.0.1/"})

    async with client(respond) as http:
        assert (await collect(FEED, http, etag='"v1"', now=NOW)).not_modified
        with pytest.raises(RadarError, match="http_302"):
            await collect(FEED, http, now=NOW)
    assert len(seen) == 2 and "authorization" not in seen[0].headers


@pytest.mark.asyncio
async def test_social_search_keeps_posts_and_rejects_profiles():
    rows = [
        {"url": "https://x.com/OpenAI/status/123", "title": "OpenAI (@OpenAI) on X", "snippet": "Our new LLM is available. More soon.", "date": "2 hours ago"},
        {"url": "https://x.com/somebody", "title": "Somebody (@somebody)", "snippet": "LLM fan"},
        {"url": "https://www.linkedin.com/posts/jo_llm-1", "title": "Jo Doe's Post", "snippet": "I tested an LLM cache.", "date": "3 hours ago"},
    ]
    source = RadarSource("s", "X and LinkedIn", "social", 1, 60, kind="search", query="llm", domains="x.com,linkedin.com")
    async with client(lambda request: httpx.Response(200, json={"query": "llm", "results": rows, "total_results": 3})) as http:
        found = (await collect(source, http, gateway=TinyFishResearchGateway(http, "test"), now=NOW)).items
    assert [(entry["publisher"], entry["authority"]) for entry in found] == [("@OpenAI on X", 5), ("Jo Doe on LinkedIn", 1)]


def test_same_event_is_one_story_and_similar_products_stay_apart():
    groups = cluster([
        item("1", "Introducing Kimi K3.2 Flash"), item("2", "Moonshot releases Kimi K3.2 Flash with open weights", publisher="News", authority=3),
        item("3", "Claude Opus gains a longer context window"), item("4", "Claude Opus pricing in three regions explained", publisher="Blog", authority=2),
    ])
    assert sorted(sorted(entry["id"] for entry in group) for group in groups) == [["1", "2"], ["3"], ["4"]]


def test_ranking_explains_itself_and_prefers_fresh_official_covered_news():
    stories = build_stories([
        item("1", "Introducing Model Z 4.1", hours=2), item("2", "Lab ships Model Z 4.1", publisher="News", authority=3, channel="news"),
        item("3", "Someone says a model is good", publisher="@x on X", channel="social", authority=1, url="https://x.com/a/status/1"),
        item("4", "Lab weekly newsletter", hours=70, publisher="Other"),
    ], now=NOW, interests=("Model Z",))
    assert stories[0]["id"] == "1" and stories[0]["score"] > stories[1]["score"]
    assert "Announced by Lab" in stories[0]["reasons"] and "Covered by 2 sources" in stories[0]["reasons"]
    assert any("interests" in reason for reason in stories[0]["reasons"])
    social = next(story for story in stories if story["id"] == "3")
    assert social["draft_urls"] == [] and any("primary source" in reason for reason in social["reasons"])


def test_choices_visits_and_existing_drafts_are_reflected():
    items = [item("1", "Alpha model released", hours=1), item("2", "Beta framework released", hours=5), item("3", "Gamma dataset released", hours=5)]
    stories = build_stories(items, now=NOW, choices={"1": "dismissed", "2": "saved"}, seen_at=NOW - timedelta(hours=3),
                            drafted_urls={"https://example.com/3"})
    assert {story["id"]: (story["saved"], story["is_new"], story["already_drafted"]) for story in stories} == {
        "2": (True, False, False), "3": (False, False, True)}


def test_a_choice_can_be_undone_after_a_better_source_takes_the_lead():
    items = [item("late", "Introducing Kimi K3.2 Flash", authority=5), item("first", "Kimi K3.2 Flash released", authority=2, publisher="Blog")]
    assert build_stories(items, now=NOW, choices={"first": "saved"})[0]["id"] == "first"


def test_radar_is_off_the_network_unless_live_and_search_needs_a_key():
    assert active_sources(Settings(_env_file=None)) == ()
    without = Settings(_env_file=None, news_radar="live", enable_external_calls=True)
    assert without.radar_search_enabled is False and all(source.kind != "search" for source in active_sources(without))


def test_items_carry_no_unbounded_text():
    found = make_item(FEED, "https://example.org/x", "LLM " * 400, NOW, summary="y" * 5000, engagement=10**12)
    assert found and len(found["title"]) <= 300 and len(found["summary"]) <= 800 and found["engagement"] == 10_000_000
    json.dumps({key: value for key, value in found.items() if key != "published_at"})
