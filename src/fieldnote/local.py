"""Everyday use on one computer: ``start``, ``login`` and ``posts``.

The database runs in Docker. The app and its worker run directly on the
computer, because the programs behind a subscription are installed and signed in
there and not in a container.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import socket
import subprocess
import webbrowser
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote
from uuid import uuid4

from fieldnote.domain import CreateRunRequest
from fieldnote.providers.subscription import child_environment, find_program
from fieldnote.settings import Settings
from fieldnote.storage.pool import database_pool
from fieldnote.storage.repository import Repository, StorageError

AUDIENCE = "AI engineers and technical practitioners"
FINISHED = {"succeeded", "needs_review", "failed", "cancelled"}


def load_settings(env_file: Path, **changes: Any) -> Settings:
    """Read .env and connect to the Compose database unless DATABASE_URL is set."""
    from dotenv import dotenv_values

    if not env_file.is_file():
        raise RuntimeError(f"{env_file} is missing. Copy .env.example to .env and set POSTGRES_PASSWORD first.")
    values = {key.upper(): value for key, value in dotenv_values(env_file).items()}
    if not values.get("DATABASE_URL"):
        password = values.get("POSTGRES_PASSWORD")
        if not password:
            raise RuntimeError("Set POSTGRES_PASSWORD in .env first.")
        user = values.get("POSTGRES_USER") or "fieldnote"
        name = values.get("POSTGRES_DB") or "fieldnote"
        port = values.get("DATABASE_PORT") or "55433"
        changes["database_url"] = f"postgresql://{quote(user, safe='')}:{quote(password, safe='')}@127.0.0.1:{port}/{quote(name, safe='')}"
    return Settings(_env_file=env_file, **{key: value for key, value in changes.items() if value is not None})  # type: ignore[call-arg]


def signed_in(writer: str, program: str) -> bool:
    command = [program, "login", "status"] if writer == "codex" else [program, "auth", "status"]
    result = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False, env=child_environment())
    if writer == "codex":
        return result.returncode == 0
    with contextlib.suppress(ValueError):
        return bool(json.loads(result.stdout).get("loggedIn"))
    return False


def login(writer: str, settings: Settings) -> int:
    """Open the vendor's own sign-in. Fieldnote sees neither password nor token."""
    program = find_program(writer, settings.writer_program if settings.model_provider == writer else None)  # type: ignore[arg-type]
    if program is None:
        raise RuntimeError(f"The {writer} program was not found on this computer.")
    return subprocess.run([program, "login"] if writer == "codex" else [program, "auth", "login"], check=False, env=child_environment()).returncode


def check_writer(settings: Settings) -> str:
    writer = settings.model_provider
    if writer == "agent":
        return f"your coding agent, through {settings.writer_handoff_folder}"
    if writer in ("codex", "claude"):
        program = find_program(writer, settings.writer_program)
        if program is None:
            raise RuntimeError(f"The {writer} program was not found on this computer.")
        if not signed_in(writer, program):
            raise RuntimeError(f"{writer.capitalize()} is not signed in. Run: .\\fieldnote login {writer}")
        return f"{writer.capitalize()}, with your subscription"
    return "synthetic demonstration text" if writer == "fixture" else f"OpenRouter ({settings.openrouter_model})"


def _compose(*arguments: str) -> None:
    try:
        result = subprocess.run(["docker", "compose", *arguments], check=False, capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise RuntimeError("Docker was not found. Install Docker Desktop first.") from exc
    if result.returncode:
        raise RuntimeError(f"Docker could not do this. Is Docker Desktop running?\n{result.stderr.strip()[-600:]}")


def start_database() -> None:
    _compose("up", "-d", "--wait", "db")
    # The same app in containers would take the port and half of the drafts.
    _compose("stop", "proxy", "api", "worker")


async def serve(settings: Settings, *, browser: bool = True) -> None:
    import uvicorn

    from fieldnote.main import create_app
    from fieldnote.worker.runner import serve_worker

    server = uvicorn.Server(uvicorn.Config(
        create_app(settings), host=settings.bind_host, port=settings.port, proxy_headers=False, access_log=False, log_level="warning"))
    stop = asyncio.Event()

    async def web() -> None:
        try:
            await server.serve()
        finally:
            stop.set()

    async def worker() -> None:
        try:
            await serve_worker(settings, stop=stop)
        finally:
            server.should_exit = True

    async def announce() -> None:
        while not server.started and not stop.is_set():
            await asyncio.sleep(0.1)
        if server.started:
            address = f"http://{settings.bind_host}:{settings.port}"
            print(f"Fieldnote is running: {address}\nLeave this window open. Press Ctrl+C to stop.", flush=True)
            if browser:
                webbrowser.open(address)

    await asyncio.gather(web(), worker(), announce())


def start(settings: Settings, *, browser: bool = True, database: bool = True) -> None:
    from fieldnote.runtime import run_async
    from fieldnote.storage.migrate import migrate

    print(f"Writer: {check_writer(settings)}", flush=True)
    with socket.socket() as probe:
        if probe.connect_ex((settings.bind_host, settings.port)) == 0 and not database:
            raise RuntimeError(f"Port {settings.port} is in use. Is Fieldnote already running?")
    if database:
        print("Starting the database.", flush=True)
        start_database()
        with socket.socket() as probe:
            if probe.connect_ex((settings.bind_host, settings.port)) == 0:
                raise RuntimeError(f"Port {settings.port} is in use. Is Fieldnote already running?")
    assert settings.database_url is not None
    if applied := run_async(migrate(settings.database_url.get_secret_value(), Path("migrations"))):
        print(f"Database updated: {', '.join(applied)}", flush=True)
    with contextlib.suppress(KeyboardInterrupt):
        run_async(serve(settings, browser=browser))


def pick_stories(stories: list[dict[str, Any]], count: int, *, now: datetime | None = None) -> list[dict[str, Any]]:
    """Saved stories first, then the best recent ones, one per publisher while possible."""
    now = now or datetime.now(UTC)
    usable = [story for story in stories if story["draft_urls"] and not story["already_drafted"]]
    usable.sort(key=lambda story: (not story["saved"], (story["published_at"] or story["first_seen_at"]) < now - timedelta(hours=48), -story["score"]))
    picked: list[dict[str, Any]] = []
    for repeat in (False, True):
        for story in usable:
            if len(picked) < count and story not in picked and (repeat or story["publisher"] not in {item["publisher"] for item in picked}):
                picked.append(story)
    return picked


def brief_for(story: dict[str, Any], *, article: bool, angle: str = "", take: str = "") -> dict[str, Any]:
    return CreateRunRequest(
        topic=story["title"][:500], audience=AUDIENCE, format="article" if article else "social", target_words=600, angle=angle, author_notes=take,
        editorial_profile="technical-v1", reference_urls=tuple(story["draft_urls"]), destinations=("medium", "linkedin", "x") if article else ("linkedin", "x"),
    ).persistence_payload()


async def next_steps(settings: Settings, *, patience: float = 60.0, poll: float = 1.0) -> list[Path]:
    """Tell a coding agent which writing steps wait for it, or that it is done."""
    if settings.database_url is None:
        raise RuntimeError("Set DATABASE_URL first.")
    folder, dsn = Path(settings.writer_handoff_folder).resolve(), settings.database_url.get_secret_value()
    async with database_pool(dsn, min_size=1, max_size=2) as pool:
        repository = Repository(pool, dsn)
        if not any(worker["alive"] for worker in await repository.workers(stale_seconds=settings.worker_stale_seconds)):
            raise RuntimeError("Fieldnote is not running. Run: .\\fieldnote start --writer agent")
        end = asyncio.get_running_loop().time() + patience
        while True:
            waiting = [path for path in sorted(folder.glob("*.request.md"))
                       if not path.with_name(path.name.replace(".request.md", ".answer.json")).exists()
                       or path.with_name(path.name.replace(".request.md", ".problem.txt")).exists()]
            if waiting:
                print("Answer these steps, then run this command again:", *waiting, sep="\n", flush=True)
                return waiting
            active = [run for run in await repository.list_runs(settings.local_owner_id) if run["state"] not in FINISHED]
            if not active:
                print(f"No steps left. The posts are at http://{settings.bind_host}:{settings.port}/#ready", flush=True)
                return []
            if asyncio.get_running_loop().time() >= end:
                print(f"{len(active)} drafts are being researched or checked. Run this command again.", flush=True)
                return []
            await asyncio.sleep(poll)


async def write_posts(
    settings: Settings, *, count: int = 3, article: bool = False, urls: list[str] | tuple[str, ...] = (), topic: str | None = None,
    angle: str = "", take: str = "", wait: bool = True, poll: float = 3.0,
) -> list[dict[str, Any]]:
    from fieldnote.radar.store import RadarStore
    from fieldnote.radar.stories import build_stories, drafted_urls

    if settings.database_url is None:
        raise RuntimeError("Set DATABASE_URL first.")
    dsn, owner = settings.database_url.get_secret_value(), settings.local_owner_id
    async with database_pool(dsn, min_size=1, max_size=2) as pool:
        repository = Repository(pool, dsn, max_user_runs=settings.max_user_nonterminal_runs, max_global_runs=settings.max_global_nonterminal_runs,
                                max_run_seconds=settings.max_run_seconds, graph_version=settings.graph_version)
        if not any(worker["alive"] for worker in await repository.workers(stale_seconds=settings.worker_stale_seconds)):
            raise RuntimeError("Fieldnote is not running. Run: .\\fieldnote start")
        if urls:
            stories = [{"title": topic or urls[0], "draft_urls": list(urls)}]
        else:
            store = RadarStore(pool)
            profile = await store.profile(owner) or {}
            choices, _ = await store.choices(owner)
            items = [item for item in await store.recent(3, owner=owner) if (item["channel"] == "fixture") == (settings.news_radar == "fixture")]
            stories = pick_stories(build_stories(
                items, interests=tuple(profile.get("interests") or ()), choices=choices,
                drafted_urls=drafted_urls(await repository.previous_briefs(owner))), count)
        if not stories:
            raise RuntimeError("The news radar has no new stories yet. Wait a minute after the first start, then try again.")
        runs: list[dict[str, Any]] = []
        for story in stories:
            while True:
                run: dict[str, Any] | None = None
                try:
                    run = await repository.create_run(owner, brief_for(story, article=article, angle=angle, take=take), f"posts-{uuid4()}")
                    break
                except StorageError as exc:
                    if exc.code != "queue_full":
                        raise
                    if not wait:
                        run = None
                        break
                await asyncio.sleep(poll)
            if run is None:
                print(f"{len(stories) - len(runs)} not started: {len(runs) or 'other'} drafts are in progress. Run this again when they are finished.", flush=True)
                break
            print(f"Writing: {story['title']}", flush=True)
            runs.append(run)
        waiting = {run["id"] for run in runs} if wait else set()
        while waiting:
            await asyncio.sleep(poll)
            for run_id in list(waiting):
                run = await repository.get_run(owner, run_id)
                if run["state"] in FINISHED:
                    waiting.discard(run_id)
                    problem = f": {run['error_message']}" if run["state"] in {"failed", "cancelled"} else ""
                    print(f"{'Ready' if not problem else 'Not finished'}: {run['request']['topic']}{problem}", flush=True)
        finished = [await repository.get_run(owner, run["id"]) for run in runs]
    print(f"Read and post them: http://{settings.bind_host}:{settings.port}/#ready", flush=True)
    return finished
