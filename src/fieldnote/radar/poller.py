"""Background collection owned by the worker, independent of drafting jobs."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import UTC, datetime
from typing import Any

import httpx

from fieldnote.providers.tinyfish import TinyFishResearchGateway
from fieldnote.radar.collect import RadarError, collect, fixture_items
from fieldnote.radar.sources import SOURCES, RadarSource
from fieldnote.radar.store import RadarStore
from fieldnote.settings import Settings

logger = logging.getLogger("fieldnote.radar")


def active_sources(settings: Settings) -> tuple[RadarSource, ...]:
    if settings.news_radar != "live":
        return ()
    return tuple(source for source in SOURCES if source.kind != "search" or settings.radar_search_enabled)


async def poll_once(store: RadarStore, settings: Settings, client: httpx.AsyncClient, *, limit: int = 8) -> dict[str, int]:
    """Check up to ``limit`` due sources. One failing source never affects another."""
    if settings.news_radar == "fixture":
        return {"checked": 1, "added": await store.save("fixture", fixture_items(datetime.now(UTC))), "failed": 0}
    sources = {source.id: source for source in active_sources(settings)}
    due = await store.claim_due(sources, limit=limit)
    gateway = (
        TinyFishResearchGateway(client, settings.tinyfish_api_key.get_secret_value(), timeout=settings.research_timeout_seconds)
        if settings.radar_search_enabled and settings.tinyfish_api_key else None
    )

    async def check(row: dict[str, Any]) -> tuple[int, int]:
        source = sources[row["source_id"]]
        try:
            if source.kind == "search" and not await store.take_search(settings.radar_daily_searches):
                raise RadarError("daily_search_limit")
            found = await collect(source, client, gateway=gateway, etag=row["etag"], last_modified=row["last_modified"])
            return await store.save(source.id, found.items, etag=found.etag, last_modified=found.last_modified), 0
        except RadarError as exc:
            await store.fail(source.id, exc.code)
            logger.info("radar_source_failed source=%s code=%s", source.id, exc.code)
        except Exception as exc:
            with contextlib.suppress(Exception):
                await store.fail(source.id, "unexpected_error")
            logger.warning("radar_source_failed source=%s exception_type=%s", source.id, type(exc).__name__)
        return 0, 1

    results = await asyncio.gather(*(check(row) for row in due))
    return {"checked": len(due), "added": sum(added for added, _ in results), "failed": sum(failed for _, failed in results)}


async def run_radar(pool: Any, settings: Settings, stop: asyncio.Event) -> None:
    """Keep the radar current until the worker drains."""
    if settings.news_radar != "live":
        return
    store = RadarStore(pool)
    last_prune = 0.0
    loop = asyncio.get_running_loop()
    async with httpx.AsyncClient(trust_env=False, limits=httpx.Limits(max_connections=8)) as client:
        while not stop.is_set():
            wait = 5.0
            try:
                await store.register(active_sources(settings))
                result = await poll_once(store, settings, client)
                if result["checked"]:
                    logger.info("radar_checked checked=%s added=%s failed=%s", result["checked"], result["added"], result["failed"])
                    wait = 0.5
                if not last_prune or loop.time() - last_prune > 86_400:
                    await store.prune()
                    last_prune = loop.time()
            except Exception as exc:  # A database restart must not end the radar.
                logger.warning("radar_cycle_failed exception_type=%s", type(exc).__name__)
                wait = 30.0
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=wait)
