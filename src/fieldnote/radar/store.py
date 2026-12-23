"""PostgreSQL storage for radar items, source health and the author's choices."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from psycopg.types.json import Jsonb

from fieldnote.radar.sources import RadarSource
from fieldnote.storage.repository import StorageError


class RadarStore:
    def __init__(self, pool: Any) -> None:
        self.pool = pool

    async def register(self, sources: tuple[RadarSource, ...]) -> None:
        async with self.pool.connection() as connection:
            await connection.execute(
                "INSERT INTO radar_sources(source_id) SELECT unnest(%s::text[]) ON CONFLICT DO NOTHING", ([source.id for source in sources],))

    async def claim_due(self, sources: dict[str, RadarSource], *, limit: int = 8) -> list[dict[str, Any]]:
        """Take due sources and push their next check forward in one statement,
        so several workers never fetch the same source together."""
        async with self.pool.connection() as connection, connection.transaction():
            rows = await (await connection.execute(
                "SELECT source_id,etag,last_modified,failures FROM radar_sources WHERE source_id=ANY(%s) AND next_due_at<=clock_timestamp() "
                "ORDER BY next_due_at,source_id FOR UPDATE SKIP LOCKED LIMIT %s", (list(sources), limit))).fetchall()
            for row in rows:
                await connection.execute(
                    "UPDATE radar_sources SET last_checked_at=clock_timestamp(),next_due_at=clock_timestamp()+make_interval(mins=>%s) WHERE source_id=%s",
                    (sources[row["source_id"]].minutes, row["source_id"]))
            return [dict(row) for row in rows]

    async def take_search(self, daily_limit: int) -> bool:
        async with self.pool.connection() as connection:
            row = await (await connection.execute(
                "INSERT INTO radar_usage(day,searches) VALUES ((clock_timestamp() AT TIME ZONE 'UTC')::date,1) ON CONFLICT(day) "
                "DO UPDATE SET searches=radar_usage.searches+1 WHERE radar_usage.searches<%s RETURNING searches", (daily_limit,))).fetchone()
            return row is not None

    async def save(self, source_id: str, items: list[dict[str, Any]], *, etag: str | None = None, last_modified: str | None = None) -> int:
        """Store items and mark the source healthy. Returns how many are new."""
        added = 0
        async with self.pool.connection() as connection, connection.transaction():
            for item in sorted({item["id"]: item for item in items}.values(), key=lambda value: value["id"]):
                row = await (await connection.execute(
                    "INSERT INTO radar_items(id,source_id,channel,url,title,summary,publisher,authority,engagement,discussion_url,published_at) "
                    "VALUES (%(id)s,%(source_id)s,%(channel)s,%(url)s,%(title)s,%(summary)s,%(publisher)s,%(authority)s,%(engagement)s,%(discussion_url)s,%(published_at)s) "
                    "ON CONFLICT(id) DO UPDATE SET last_seen_at=clock_timestamp(),title=EXCLUDED.title,summary=EXCLUDED.summary,"
                    "engagement=GREATEST(radar_items.engagement,EXCLUDED.engagement),published_at=COALESCE(radar_items.published_at,EXCLUDED.published_at) "
                    "RETURNING (xmax=0) AS added", item)).fetchone()
                added += bool(row and row["added"])
            await connection.execute(
                "INSERT INTO radar_sources(source_id,etag,last_modified,last_checked_at,last_ok_at) VALUES (%s,%s,%s,clock_timestamp(),clock_timestamp()) "
                "ON CONFLICT(source_id) DO UPDATE SET etag=EXCLUDED.etag,last_modified=EXCLUDED.last_modified,last_ok_at=clock_timestamp(),failures=0,last_error=NULL",
                (source_id, etag, last_modified))
        return added

    async def fail(self, source_id: str, code: str) -> None:
        """Back off a failing source, up to six hours."""
        async with self.pool.connection() as connection:
            await connection.execute(
                "UPDATE radar_sources SET failures=failures+1,last_error=%s,"
                "next_due_at=GREATEST(next_due_at,clock_timestamp()+LEAST(interval '6 hours',interval '10 minutes'*power(2,LEAST(failures,6)))) WHERE source_id=%s",
                (code[:80], source_id))

    async def request_refresh(self, sources: tuple[RadarSource, ...]) -> int:
        """Bring checks forward, but never ask a source again within minutes."""
        async with self.pool.connection() as connection:
            total = 0
            for ids, minutes in (([s.id for s in sources if s.kind != "search"], 3), ([s.id for s in sources if s.kind == "search"], 15)):
                total += (await connection.execute(
                    "UPDATE radar_sources SET next_due_at=clock_timestamp() WHERE source_id=ANY(%s) AND next_due_at>clock_timestamp() "
                    "AND (last_checked_at IS NULL OR last_checked_at<clock_timestamp()-make_interval(mins=>%s))", (ids, minutes))).rowcount
            return total

    async def recent(self, days: int, *, owner: str = "", limit: int = 3000) -> list[dict[str, Any]]:
        """Items from the period, plus everything this author saved."""
        async with self.pool.connection() as connection:
            return [dict(row) for row in await (await connection.execute(
                "SELECT id,source_id,channel,url,title,summary,publisher,authority,engagement,discussion_url,published_at,first_seen_at FROM radar_items "
                "WHERE COALESCE(published_at,first_seen_at)>clock_timestamp()-make_interval(days=>%s) "
                "OR id IN (SELECT item_id FROM radar_choices WHERE owner_id=%s AND choice='saved') "
                "ORDER BY COALESCE(published_at,first_seen_at) DESC,id LIMIT %s", (days, owner, limit))).fetchall()]

    async def health(self) -> list[dict[str, Any]]:
        async with self.pool.connection() as connection:
            return [dict(row) for row in await (await connection.execute(
                "SELECT source_id,last_checked_at,last_ok_at,failures,last_error,next_due_at<=clock_timestamp() AS due FROM radar_sources")).fetchall()]

    async def choices(self, owner: str) -> tuple[dict[str, str], datetime | None]:
        async with self.pool.connection() as connection:
            rows = await (await connection.execute("SELECT item_id,choice FROM radar_choices WHERE owner_id=%s", (owner,))).fetchall()
            visit = await (await connection.execute("SELECT seen_at FROM radar_visits WHERE owner_id=%s", (owner,))).fetchone()
            return {row["item_id"]: row["choice"] for row in rows}, visit["seen_at"] if visit else None

    async def choose(self, owner: str, item_id: str, choice: str | None) -> None:
        async with self.pool.connection() as connection, connection.transaction():
            if await (await connection.execute("SELECT 1 FROM radar_items WHERE id=%s", (item_id,))).fetchone() is None:
                raise StorageError("not_found", "This story is no longer available.", 404)
            if choice is None:
                await connection.execute("DELETE FROM radar_choices WHERE owner_id=%s AND item_id=%s", (owner, item_id))
            else:
                await connection.execute(
                    "INSERT INTO radar_choices(owner_id,item_id,choice) VALUES (%s,%s,%s) "
                    "ON CONFLICT(owner_id,item_id) DO UPDATE SET choice=EXCLUDED.choice,created_at=clock_timestamp()", (owner, item_id, choice))

    async def mark_seen(self, owner: str) -> None:
        async with self.pool.connection() as connection:
            await connection.execute(
                "INSERT INTO radar_visits(owner_id) VALUES (%s) ON CONFLICT(owner_id) DO UPDATE SET seen_at=clock_timestamp()", (owner,))

    async def prune(self, keep_days: int = 30) -> int:
        """Remove old public metadata. Stories the author saved are kept."""
        async with self.pool.connection() as connection:
            return (await connection.execute(
                "DELETE FROM radar_items i WHERE i.last_seen_at<clock_timestamp()-make_interval(days=>%s) "
                "AND NOT EXISTS (SELECT 1 FROM radar_choices c WHERE c.item_id=i.id AND c.choice='saved')", (keep_days,))).rowcount

    async def profile(self, owner: str) -> dict[str, Any] | None:
        async with self.pool.connection() as connection:
            row = await (await connection.execute("SELECT profile FROM author_profiles WHERE owner_id=%s", (owner,))).fetchone()
            return dict(row["profile"]) if row else None

    async def save_profile(self, owner: str, profile: dict[str, Any]) -> None:
        async with self.pool.connection() as connection:
            await connection.execute(
                "INSERT INTO author_profiles(owner_id,profile) VALUES (%s,%s) ON CONFLICT(owner_id) DO UPDATE SET profile=EXCLUDED.profile,updated_at=clock_timestamp()",
                (owner, Jsonb(profile)))
