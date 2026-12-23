# Fieldnote

Fieldnote is a personal writing desk for people who publish about AI. It watches
about 40 sources for new releases and research, helps you turn a story into
LinkedIn posts, X posts or a longer article in your own voice, and checks the
draft against its sources before you publish it yourself.

It uses **LangGraph** to orchestrate LLM workflows, **FastAPI** for the
application API, and **PostgreSQL** for checkpoints, research records, news
items and versioned drafts.

[User guide](docs/user-guide.md) · [Setup](docs/setup-and-operations.md) · [Workflow](docs/workflow.md) · [CI](https://github.com/BatuhanYilmaz26/Fieldnote/actions/workflows/ci.yml)

![Fieldnote Writing Desk with an editable technical article, illustrative Python code and revision-specific review](assets/fieldnote-writing-desk.jpg)

*Running local application with an edited synthetic fixture. The example and source data do not demonstrate live model quality.*

## Write with a subscription you already have

On Windows, Fieldnote can write through the Codex or Claude Code program you
already use, on your ChatGPT or Claude plan, without an API key for a model.

```powershell
.\fieldnote start
```

```powershell
.\fieldnote posts --count 3
```

The first command starts everything and opens the workspace. The second picks
the day's top AI stories and writes posts about them. **Ready to post** then shows
each finished post with a copy button and the steps for that platform. See
[everyday use on Windows](docs/setup-and-operations.md#everyday-use-on-windows).

## Try it with Docker

You need Docker with Compose 2.24 or newer.

```powershell
Copy-Item .env.example .env
# Set POSTGRES_PASSWORD in .env to any long random value, then:
docker compose up -d --build
```

Open `http://127.0.0.1:8000`. This first start is a synthetic demonstration. For
real news and real drafts, add an [OpenRouter](https://openrouter.ai/) key and a
free [TinyFish](https://www.tinyfish.ai/) key to `.env`, choose a model there, set
`LIVE_MODE=true` and run the last command again. The
[setup guide](docs/setup-and-operations.md#real-news-and-real-drafts) explains
the model choice, which decides cost, quality and privacy.

## Architecture

The FastAPI service accepts writing requests, stores their execution state and
streams committed progress events to the browser. A separate worker executes a
[LangGraph](https://docs.langchain.com/oss/python/langgraph/overview) `StateGraph`
and persists checkpoints to PostgreSQL.

Research is selected according to the brief's policy. A validated plan allocates
section budgets and evidence, sections are drafted concurrently, and the assembled
article passes through citation checks and editorial review. Review findings can
route selected sections through a bounded rewrite loop.

```mermaid
flowchart LR
    plan["Brief and research<br/>Validated plan"] --> draft["Parallel section<br/>drafting"]
    draft --> review["Citation checks<br/>and review"]
    review -->|Bounded rewrite| draft
    review --> article["Saved article<br/>revision"]
    article --> author["Author review<br/>and export"]
```

The browser can reconnect to persisted progress while generation continues in the
worker. Saved edits create new article revisions, and each assessment belongs to
the exact revision it reviewed.

## Capabilities

- **Writing Desk:** a focused light/dark workspace with readable typography, inline field validation, keyboard-accessible mobile navigation and an article-first reading view.
- **News radar:** the worker checks publisher feeds, GitHub releases, Hacker News, Hugging Face and TinyFish searches of news, X and LinkedIn all day. It merges reports of the same event, ranks them with visible reasons, and starts a post or article from any story.
- **Your voice:** a saved profile with your opinions, writing samples and banned phrases is used in every draft. A local check points out wording that reads as AI-written and sends those parts back for one rewrite.
- **Ready to post:** every finished post with a copy button, a good time to post, and steps for LinkedIn, X or Medium that link to the data behind them. You publish it yourself.
- **Native posts:** LinkedIn and X posts are written for each feed, not cut out of an article.
- **Research and source inspection:** supply primary references, and inspect the saved excerpt behind a claim. Direct TinyFish Search and Fetch is available for accounts with a verified free allowance.
- **Multilingual drafting:** generate articles in English, Turkish, Spanish, Portuguese or German with a configurable audience, tone and target length.
- **Editorial workflow:** compare headline suggestions, edit Markdown, inspect claim-support findings and request assessments of saved revisions.
- **Publication preparation:** switch between Medium, LinkedIn and X views; edit independent social drafts; copy a separate title and formatted or plain-text body; copy ordered X posts with saved weighted counts; export revision-bound bundles.
- **Persistent workspace:** reopen drafts, inspect revision history and record published links against the corresponding article package.

![Fieldnote publication workspace with channel-specific previews, separate title and formatted-body copying, and review status](assets/fieldnote-publication-handoff.jpg)

*Publication preparation in the local fixture profile. Unsaved edits, stale assessments and revision mismatches disable copy/download controls. Fieldnote does not post to external platforms.*

## Design decisions

| Concern | Approach |
|---|---|
| **LLM output contracts** | Pydantic validates plans, section drafts and editorial reviews before downstream processing. Schema repair attempts have explicit limits. |
| **Source traceability** | Excerpt identities bind the source, content hash and locator, preserving provenance when different URLs contain identical text. Citation links resolve through the stored ledger; claim-support checks surface gaps for review. |
| **Execution ownership** | Leased jobs, idempotency and PostgreSQL checkpoints separate durable execution from individual HTTP requests and browser connections. |
| **Bounded generation** | Section concurrency, rewrite rounds and model quota/spend reservations constrain each run. Research requests check cancellation, deadline and lease ownership before dispatch; uncertain billing stops collection. Free-only routing does not fall back to paid models. |
| **Review integrity** | Immutable Markdown revisions and content hashes bind assessments and publication packages to specific article versions. Later edits start unassessed. |
| **Operational visibility** | Persisted events, worker heartbeats, readiness checks, metrics and redacted structured logs expose progress and failures without logging provider credentials. |

## Technology

| Layer | Tools |
|---|---|
| Workflow and validation | Python 3.13, LangGraph, Pydantic |
| API and progress | FastAPI, Uvicorn, asyncio, Server-Sent Events |
| Persistence | PostgreSQL, Psycopg, LangGraph PostgreSQL checkpointer |
| Providers | Codex, Claude Code, a coding agent or OpenRouter for writing, Treg or direct TinyFish for research, HTTPX for provider requests |
| Frontend | JavaScript modules, semantic HTML, themed CSS, locally served Manrope and safe Markdown rendering |
| Development and operations | pytest, Ruff, Mypy, Docker Compose, GitHub Actions |

## Evaluation and verification

The versioned evaluation corpus covers workflow contracts, citation identity,
research-policy enforcement, word budgets and adversarial inputs. Deterministic
fixtures make these checks reproducible without consuming model quota.

Unit and integration tests exercise the news radar, API, worker, PostgreSQL persistence,
cancellation, replayable progress, revision history and budget accounting. GitHub
Actions runs the fixture smoke test, corpus regression checks, automated tests,
type checking and linting.

These checks validate software behavior. Live article quality requires separate
provider and editorial evaluation; citation validity and model assessments alone
do not establish factual accuracy.

## Local deployment

Fieldnote runs as a browser workspace, API, worker and PostgreSQL database. The
default fixture profile supports local exploration without provider credentials
or external requests. `LIVE_MODE=true` turns on the live model, research and news
sources, which remain subject to provider availability.

Articles and platform variants are exported for manual publication. Review the
claims, source dates, technical examples and AI-assistance disclosure before
posting. Installation and operating instructions are in the
[setup guide](docs/setup-and-operations.md).

## Documentation and code

| Location | Contents |
|---|---|
| [User guide](docs/user-guide.md) | Drafting, editing, titles, evidence and publication bundles |
| [Setup and operations](docs/setup-and-operations.md) | Local services, verification and maintenance |
| [Configuration](docs/configuration.md) · [Providers](docs/providers.md) · [Budgets](docs/budgets.md) | Provider settings, limits and cost controls |
| `src/fieldnote/` | Domain models, workflow, providers, API, persistence, worker and browser workspace |
| `migrations/` | PostgreSQL schema migrations |
| `tests/` · `evaluation/` | Automated checks, versioned corpus and editorial rubric |
| `scripts/` · `ops/` | Verification tools, monitoring and maintenance definitions |
| `assets/` | Workspace screenshots |

Built by [@BatuhanYilmaz26](https://github.com/BatuhanYilmaz26).
For bugs and suggestions, [open an issue](https://github.com/BatuhanYilmaz26/Fieldnote/issues)
with reproduction steps and no credentials or private draft content.
