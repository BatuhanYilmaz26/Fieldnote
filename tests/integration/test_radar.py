"""Radar storage, polling and API against real PostgreSQL. No network."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from fieldnote.radar import poller
from fieldnote.radar.sources import RadarSource
from fieldnote.radar.store import RadarStore
from fieldnote.settings import Settings
from fieldnote.storage.pool import database_pool

pytestmark = pytest.mark.asyncio
GOOD = RadarSource("good", "Lab", "official", 5, 10, "https://example.com/feed.xml")
BAD = RadarSource("bad", "Broken", "news", 3, 10, "https://example.org/feed.xml")
LIVE = Settings(_env_file=None, news_radar="live", enable_external_calls=True)


def item(id, **changes):
    return {"id": id * 32, "source_id": "good", "channel": "official", "url": f"https://example.com/{id}", "title": f"Model {id} released",
            "summary": "", "publisher": "Lab", "authority": 5, "engagement": 0, "discussion_url": None, "published_at": datetime.now(UTC), **changes}


async def test_polling_stores_once_isolates_failures_and_respects_the_interval(acceptance_database, monkeypatch):
    monkeypatch.setattr(poller, "SOURCES", (GOOD, BAD))
    calls = []

    def respond(request):
        calls.append(request.url.host)
        if request.url.host == "example.org":
            return httpx.Response(500)
        when = datetime.now(UTC).strftime("%a, %d %b %Y %H:%M:%S GMT")
        return httpx.Response(200, headers={"etag": '"v1"'}, text=(
            f"<rss><item><title>New model</title><link>https://example.com/new</link><pubDate>{when}</pubDate></item></rss>"))

    async with database_pool(acceptance_database) as pool, httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        store = RadarStore(pool)
        await store.register((GOOD, BAD))
        assert await poller.poll_once(store, LIVE, client) == {"checked": 2, "added": 1, "failed": 1}
        # Nothing is due again until the interval passes, even for another worker.
        assert (await poller.poll_once(store, LIVE, client))["checked"] == 0
        assert sorted(calls) == ["example.com", "example.org"]
        health = {row["source_id"]: row for row in await store.health()}
        assert health["bad"]["last_error"] == "http_500" and health["bad"]["failures"] == 1
        assert health["good"]["failures"] == 0 and len(await store.recent(3)) == 1
        # A refresh straight after a check does not hit the publisher again.
        assert await store.request_refresh((GOOD, BAD)) == 0


async def test_daily_search_allowance_is_shared_and_hard(acceptance_database):
    async with database_pool(acceptance_database) as pool:
        store = RadarStore(pool)
        assert [await store.take_search(2) for _ in range(3)] == [True, True, False]


async def test_saved_stories_outlive_the_period_and_pruning(acceptance_database):
    async with database_pool(acceptance_database) as pool:
        store = RadarStore(pool)
        await store.save("good", [item("a", published_at=datetime.now(UTC) - timedelta(days=9)), item("b")])
        assert await store.save("good", [item("b")]) == 0
        await store.choose("owner", "a" * 32, "saved")
        assert {row["id"][0] for row in await store.recent(3, owner="owner")} == {"a", "b"}
        assert {row["id"][0] for row in await store.recent(3, owner="someone-else")} == {"b"}
        async with pool.connection() as connection:
            await connection.execute("UPDATE radar_items SET last_seen_at=clock_timestamp()-interval '60 days'")
        assert await store.prune() == 1


async def test_radar_api_from_collection_to_choice(api_client):
    client, _ = api_client
    assert (await client.post("/api/v1/radar/refresh")).status_code == 202
    first = (await client.get("/api/v1/radar?days=3")).json()
    assert first["mode"] == "fixture" and len(first["stories"]) == 2 and all(story["is_new"] for story in first["stories"])
    assert (await client.post("/api/v1/radar/seen")).status_code == 204
    saved, hidden = (story["id"] for story in first["stories"])
    for story, choice in ((saved, "saved"), (hidden, "dismissed")):
        assert (await client.post(f"/api/v1/radar/stories/{story}/choice", json={"choice": choice})).status_code == 204
    after = (await client.get("/api/v1/radar?days=3")).json()
    assert [(story["id"], story["saved"], story["is_new"]) for story in after["stories"]] == [(saved, True, False)]
    assert (await client.post(f"/api/v1/radar/stories/{saved}/choice", json={"choice": None})).status_code == 204
    assert (await client.post(f"/api/v1/radar/stories/{'0' * 32}/choice", json={"choice": "saved"})).status_code == 404
    assert (await client.get("/api/v1/radar?days=99")).status_code == 422
    client.headers.pop("X-CSRF-Token")
    assert (await client.post("/api/v1/radar/refresh")).status_code == 403


async def test_voice_is_validated_saved_and_returned(api_client):
    client, _ = api_client
    assert (await client.get("/api/v1/profile")).json()["saved"] is False
    voice = {"about": "I build agents.", "opinions": "", "samples": ["Short sample."], "avoid": ["synergy"], "interests": ["agents"]}
    assert (await client.put("/api/v1/profile", json=voice)).status_code == 200
    assert (await client.get("/api/v1/profile")).json() == {"saved": True, "profile": voice}
    assert (await client.put("/api/v1/profile", json={**voice, "samples": ["x"] * 6})).status_code == 422
    assert (await client.put("/api/v1/profile", json={**voice, "owner": "other"})).status_code == 422
