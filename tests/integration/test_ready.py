"""Finished drafts, posting steps and the posts command against real PostgreSQL."""

import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from fieldnote.local import next_steps, write_posts
from fieldnote.radar.store import RadarStore
from fieldnote.storage.pool import database_pool
from fieldnote.worker.runner import serve_worker

pytestmark = pytest.mark.asyncio


async def test_finished_posts_are_listed_guided_edited_and_recorded(api_client):
    client, app = api_client
    assert (await client.get("/api/v1/ready")).json()["drafts"] == []
    brief = {"topic": "RAG evaluation", "format": "social", "destinations": ["linkedin", "x"]}
    run = (await client.post("/api/v1/runs", json=brief, headers={"Idempotency-Key": str(uuid4())})).json()["id"]
    assert (await client.get("/api/v1/ready")).json()["drafts"] == []
    await serve_worker(app.state.settings, once=True)
    drafts = (await client.get("/api/v1/ready")).json()["drafts"]
    assert [(draft["run_id"], draft["format"], draft["posted"]) for draft in drafts] == [(run, "social", [])]
    assert drafts[0]["synthetic"] is True
    ready = (await client.get(f"/api/v1/runs/{run}/ready")).json()
    assert set(ready["platforms"]) == {"linkedin", "x"} and ready["synthetic"]
    base = f"/api/v1/runs/{run}"
    package = (await client.post(f"{base}/revisions/{ready['revision_id']}/packages", json={
        "content_hash": ready["content_hash"], "linkedin_text": "My own words.", "x_posts": ["Mine."]})).json()
    record = {"platform": "linkedin", "url": "https://www.linkedin.com/posts/example", "published_at": datetime.now(UTC).isoformat()}
    assert (await client.post(f"{base}/packages/{package['id']}/publications", json=record)).status_code == 201
    assert (await client.get("/api/v1/ready")).json()["drafts"][0]["posted"] == ["linkedin"]
    edited = (await client.get(f"{base}/ready")).json()["platforms"]
    assert edited["linkedin"]["variants"][0]["posts"] == ["My own words."] and edited["x"]["variants"][0]["posts"] == ["Mine."]
    assert (await client.get(f"/api/v1/runs/{uuid4()}/ready")).status_code == 404


async def test_posts_command_writes_from_the_radar_and_needs_a_running_worker(api_client, acceptance_database):
    client, app = api_client
    settings = app.state.settings
    with pytest.raises(RuntimeError, match="fieldnote start"):
        await write_posts(settings, count=1)
    stop = asyncio.Event()
    worker = asyncio.create_task(serve_worker(settings, stop=stop))
    try:
        async with database_pool(acceptance_database) as pool, asyncio.timeout(60):
            while not (await client.get("/api/v1/radar")).json()["worker_online"] or not await pool_has_worker(pool):
                await asyncio.sleep(0.1)
            with pytest.raises(RuntimeError, match="no new stories"):
                await write_posts(settings, count=1)
            await client.post("/api/v1/radar/refresh")
            assert await RadarStore(pool).recent(3)
            runs = await write_posts(settings, count=2, poll=0.1)
    finally:
        stop.set()
        await worker
    assert len(runs) == 2 and all(run["state"] in {"succeeded", "needs_review"} for run in runs)
    assert len({run["request"]["reference_urls"][0] for run in runs}) == 2


async def test_an_agent_is_shown_waiting_steps_and_told_when_it_is_done(api_client, acceptance_database, tmp_path, capsys):
    _, app = api_client
    settings = app.state.settings.model_copy(update={"writer_handoff_folder": str(tmp_path)})
    with pytest.raises(RuntimeError, match="fieldnote start"):
        await next_steps(settings)
    stop = asyncio.Event()
    worker = asyncio.create_task(serve_worker(settings, stop=stop))
    try:
        async with database_pool(acceptance_database) as pool, asyncio.timeout(60):
            while not await pool_has_worker(pool):
                await asyncio.sleep(0.1)
        step = tmp_path / "1-plan.request.md"
        step.write_text("Write.", encoding="utf-8")
        assert await next_steps(settings) == [step] and str(step) in capsys.readouterr().out
        (tmp_path / "1-plan.answer.json").write_text("{}", encoding="utf-8")
        assert await next_steps(settings) == [] and "No steps left" in capsys.readouterr().out
        (tmp_path / "1-plan.problem.txt").write_text("title: missing", encoding="utf-8")
        assert await next_steps(settings) == [step]
    finally:
        stop.set()
        await worker


async def pool_has_worker(pool):
    async with pool.connection() as connection:
        return bool(await (await connection.execute("SELECT 1 FROM worker_heartbeats")).fetchone())
