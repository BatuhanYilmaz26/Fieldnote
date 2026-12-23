# Configure Fieldnote

Fieldnote starts with a local, synthetic-provider profile. It does not contact a model or research vendor with the default settings. Synthetic sources and generated text are development fixtures, not real research.

Configuration is read by `fieldnote.settings.Settings`. Set environment variables before starting the API or worker. Environment values override an explicitly loaded dotenv file. Dotenv files are **not** discovered automatically; the launcher must request the file or you may pass `Settings(_env_file=".env")` in a Python integration. Keep `.env` and credentials out of Git.

## Local development

The defaults select `APP_ENV=development`, `DEVELOPMENT_MODE=true`, `AUTH_MODE=local`, `MODEL_PROVIDER=fixture`, `RESEARCH_PROVIDER=fixture`, and `BIND_HOST=127.0.0.1`. Local authentication is a single developer identity, not an account system. It is rejected on public bind addresses and in staging/production. Do not override the ASGI server's bind independently of the validated settings.

Use a PostgreSQL runtime URL supplied by your local database setup. `DATABASE_URL` has no embedded usable default. `MIGRATION_DATABASE_URL`, when used by the migration command, identifies a separate role with schema privileges. Both are treated as secrets; use a real secret store for hosted deployments.

PowerShell environment examples:

```powershell
$env:APP_ENV = "development"
$env:DEVELOPMENT_MODE = "true"
$env:BIND_HOST = "127.0.0.1"
$env:MODEL_PROVIDER = "fixture"
$env:RESEARCH_PROVIDER = "fixture"
$env:ENABLE_EXTERNAL_CALLS = "false"
```

Follow [setup and operations](setup-and-operations.md) for database creation and application startup. These commands only configure the current PowerShell session; they do not create a database or enable a provider.

## Live mode

`LIVE_MODE=true` is the one switch for everyday use. It sets
`MODEL_PROVIDER=openrouter`, `RESEARCH_PROVIDER=tinyfish`, `NEWS_RADAR=live`,
`ENABLE_EXTERNAL_CALLS=true`, both qualification flags and
`OPENROUTER_REASONING_MAX_TOKENS=1500`. Any of these you set yourself wins. Both API
keys are required, and startup fails without them. It changes no privacy or
spending setting. With `MODEL_PROVIDER=codex`, `claude` or `agent`, only the
TinyFish key is required.

### Writing with a subscription

| Setting | Default | Meaning |
|---|---|---|
| `MODEL_PROVIDER` | `openrouter` in live mode | `codex`, `claude` or `agent` write without a model API key |
| `WRITER_MODEL` | the program's own default | Model name passed to Codex or Claude Code |
| `WRITER_EFFORT` | `medium` | `low`, `medium` or `high` reasoning |
| `WRITER_PROGRAM` | found automatically | Full path of the program, if it is not on `PATH` |
| `WRITER_HANDOFF_FOLDER` | `.local/handoff` | Where `agent` steps are exchanged |
| `DATABASE_PORT` | `55433` | Port of the Docker database on this computer, used by `fieldnote start` |

These writers need local authentication. A step may take 300 seconds, or 1,500
with `agent`, and a draft 3,600 seconds, unless you set `MODEL_TIMEOUT_SECONDS` or
`MAX_RUN_SECONDS`.

### Choosing the model

| Setting | Default | Meaning |
|---|---|---|
| `OPENROUTER_MODEL` | `openrouter/free` | The model that plans, writes and reviews. It must support structured outputs |
| `OPENROUTER_FALLBACK_MODELS` | `[]` | Up to three other models, as a JSON array, used when the first is unavailable |
| `PROVIDER_DATA_COLLECTION` | `deny` | `allow` also permits hosts that may store or train on prompts. Most `:free` models need it; with `deny` they return "currently unavailable" |
| `OPENROUTER_REASONING_MAX_TOKENS` | unset, 1500 in live mode | Limit on hidden reasoning, which otherwise can use up all the time and output allowed for a draft. Set it empty for a model without this option |
| `OPENROUTER_REASONING_EFFORT` | unset | `none` to `high`, used instead of the limit. Current Claude models follow this and ignore the limit |
| `OPENROUTER_TEMPERATURE` | unset | Sent only when set. Some current models reject it |
| `PROVIDER_REQUIRE_PARAMETERS` | `true` | Use only hosts that support every option sent |

A paid model needs `MODEL_POLICY=budgeted`, its two prices per million tokens,
`OPENROUTER_PROVIDER_ALLOWLIST`, `RUN_BUDGET_USD` and `USER_DAILY_BUDGET_USD`. For
example, at the prices OpenRouter listed on 23 December 2026:

```
MODEL_POLICY=budgeted
OPENROUTER_MODEL=anthropic/claude-sonnet-5.6
OPENROUTER_PROVIDER_ALLOWLIST=["anthropic"]
OPENROUTER_INPUT_PRICE_PER_MILLION=2
OPENROUTER_OUTPUT_PRICE_PER_MILLION=10
OPENROUTER_REASONING_EFFORT=low
RUN_BUDGET_USD=1
USER_DAILY_BUDGET_USD=3
```

Check [the model's page](https://openrouter.ai/anthropic/claude-sonnet-5.6)
before you copy these. The prices are used to reserve cost before each call and
are sent as the maximum accepted price.

## Provider enablement

The names `OPENROUTER_API_KEY`, `TREG_TOKEN`, and `TAVILY_API_KEY` are canonical. The former `OPENROUTER_KEY` name is not an alias. A stored key alone does not enable a network call.

| Selection | Configuration requirements |
|---|---|
| `MODEL_PROVIDER=openrouter` | `ENABLE_EXTERNAL_CALLS=true`, `OPENROUTER_QUALIFIED=true`, nonblank `OPENROUTER_API_KEY` |
| `MODEL_PROVIDER=codex`, `claude` or `agent` | `ENABLE_EXTERNAL_CALLS=true` and `AUTH_MODE=local`; Codex or Claude Code signed in |
| `RESEARCH_PROVIDER=treg` | `ENABLE_EXTERNAL_CALLS=true`, `TREG_QUALIFIED=true`, `TREG_TOKEN`, and `TREG_ORG` where the qualified token requires it |
| `RESEARCH_PROVIDER=tinyfish` | `ENABLE_EXTERNAL_CALLS=true`, `TINYFISH_API_KEY` and `TINYFISH_FREE_QUALIFIED=true` after confirming that Search and Fetch are free for that key |
| `RESEARCH_PROVIDER=tavily` | The adapter remains available for qualification. The worker refuses to dispatch it until it has a qualified billing contract. |

Set qualification flags only after recording your account's successful checks
from the [provider guide](providers.md). The flags are not evidence themselves
and must not be flipped just to bypass validation. Recheck exact Treg schemas
and cost controls, and account-specific OpenRouter capabilities when changing
accounts or routing policy.

`OPENROUTER_BASE_URL` is fixed to `https://openrouter.ai/api/v1` and `TREG_BASE_URL` to `https://treg.to`. User requests cannot choose these origins. `OPENROUTER_MODEL` must occur in `MODEL_ALLOWLIST`. The default model policy is `free_only`; only `openrouter/free` or explicit `:free` model IDs are permitted under that policy. This string check does not qualify account availability or guarantee a zero total operating cost.

Budgeted model or Treg dispatch requires positive `RUN_BUDGET_USD` and `USER_DAILY_BUDGET_USD`. For Treg, set `TREG_ROUTING_POLICY=budgeted` and a qualified `TREG_MAX_COST_MICRO` in millionths of a US dollar. The worker reserves this per-request maximum against the same run and daily spend limits as model calls. Free-only Treg uses a zero cap.

## Hosted configuration

Staging and production reject local authentication, development mode, fixture providers, absent `DATABASE_URL`, and the test-only host `testserver` in `ALLOWED_HOSTS`. Select `AUTH_MODE=oidc`, supply `OIDC_ISSUER` as an HTTPS issuer, `OIDC_CLIENT_ID`, and a `SESSION_SECRET` of at least 32 characters generated and stored securely. The identity implementation must separately validate the real protocol/account configuration before hosted acceptance.

`ALLOWED_HOSTS` and `ALLOWED_ORIGINS` are JSON arrays in environment variables, for example:

```powershell
$env:ALLOWED_HOSTS = '["writer.example.org"]'
$env:ALLOWED_ORIGINS = '[]'
```

The example hostname is illustrative. Use your owned deployment host. Same-origin deployment needs no cross-origin allowances. Wildcard hosts/origins are rejected. If you choose cross-origin browser use, list exact trusted origins and qualify credentialed CORS separately.

## Bounds and operational controls

| Setting | Default | Meaning |
|---|---|---|
| `MAX_RUN_SECONDS` | 1800 | Deadline from acceptance, including queue/retry time |
| `MAX_MODEL_CALLS` | 32 | Total model attempts, not only successful calls |
| `MAX_REVIEW_ROUNDS` | 2 | Maximum correction batches after initial draft |
| `MODEL_MAX_CONCURRENCY` | 3 | Process execution bound; not a shared RPM/TPM quota |
| `PROVIDER_RPM` / `PROVIDER_TPM` | 15 / 400000 | Shared requests and tokens per minute. A full minute is waited out, not counted as a failure |
| `MODEL_TIMEOUT_SECONDS` | 100 | Longest wait for one model answer. On free models, a stalled one is then moved behind your fallbacks |
| `MODEL_MAX_INPUT_TOKENS` / `MODEL_MAX_OUTPUT_TOKENS` | 24000 / 8192 | Bounds for one model request |
| `MAX_EVIDENCE_TOKENS` | 12000 | Estimated total excerpt-text budget; oversized excerpts are omitted with a research limitation |
| `MAX_RESEARCH_CALLS` | 12 | Research requests per run, including retries |
| `RESEARCH_PROVIDER_RPM` | 12 | Shared rolling 60-second research request ceiling |
| `RESEARCH_PROVIDER_DAILY_REQUESTS` | 100 | Shared provider request ceiling per UTC day |
| `RESEARCH_PROVIDER_DAILY_URLS` | 100 | Shared extraction URL ceiling per UTC day |
| `RESEARCH_USER_DAILY_CALLS` | 100 | Per-user research requests per UTC day |
| `MAX_USER_NONTERMINAL_RUNS` / `MAX_GLOBAL_NONTERMINAL_RUNS` | 2 / 100 | Include retry waits and unacknowledged cancellations |
| `JOB_LEASE_SECONDS` / `JOB_HEARTBEAT_SECONDS` | 90 / 20 | Heartbeat must be less than half the lease |
| `DATABASE_POOL_MIN_SIZE` / `DATABASE_POOL_MAX_SIZE` | 1 / 5 | Per-process pool bounds; budget all replicas and dedicated lock sessions |
| `MAX_REQUEST_BYTES` | 32768 | Application body limit; enforce at ingress too |
| `RUN_RETENTION_DAYS` | 30 | Initial run/article/checkpoint policy |
| `EVENT_RETENTION_DAYS` / `SOURCE_RETENTION_DAYS` | 7 / 7 | Cannot exceed run retention |
| `LANGGRAPH_STRICT_MSGPACK` | true | Restricted checkpoint types; disabling is rejected |

Settings validation rejects incompatible bounds, blank inputs, unsupported provider origins and unbounded review loops. Database startup, schema checks, quota reservations, cleanup and checkpoint recovery must still be exercised through the application; successful settings parsing does not verify them.

## Brief and research validation

Briefs require 1–500 topic characters, at most 4,000 instruction characters,
1–240 audience characters, 1–120 tone characters and 200–3,000 target words. The API retains its 1,200-word default for existing clients; the browser starts at 550. Optional technical briefs accept a versioned `technical-v1` editorial profile, a 1,000-character angle, 4,000-character author observations, up to four public reference URLs and selected publishing destinations. All fields are saved with the brief.
`language` accepts `en` (English, the default), `tr` (Turkish), `es` (Spanish),
`pt` (Portuguese) or `de` (German). Region-specific tags and other languages are
not enabled; put a regional preference in `instructions`. The language is part
of the request's idempotency identity and remains fixed for that saved run.
Other-language generated drafts require review of fluency and translated evidence
before publication; language selection does not certify a model's quality.
Unknown fields, client owner IDs, provider URLs and checkpoint IDs are rejected.
Numeric fields require JSON numbers rather than numeric strings or booleans.

`research_mode="required"` always requests research. `auto` retains research for explicit sources, current/sensitive facts, numbers, named products and ambiguous factual briefs. Clear creative/general explanations can avoid research. `off` accepts only clear creative/general briefs without those factual indicators. The rules deliberately err toward research: a numeric title, product name, or even a source request phrased negatively may need rewriting or research enabled. They do not claim to recognize every real-world entity or establish factual accuracy.

Accepted examples without research: “How forests grow” and “Write a short story about a dragon.” A brief about current pricing, numerical statistics, named software or medical guidance requires research. Instructions are evaluated with the topic, so they cannot silently add researched facts to an unresearched brief.

## Diagnosing configuration errors

Startup errors identify the setting or incompatible policy without displaying credential values. `Settings.sanitized_summary()` returns an allowlisted diagnostic summary; do not dump process environments or raw connection URLs into logs. If configuration fails, correct the named setting rather than disabling persistence, qualification or restricted deserialization.

The implementation follows the [official Pydantic models](https://docs.pydantic.dev/latest/concepts/models/), [validators](https://docs.pydantic.dev/latest/concepts/validators/) and [settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/) interfaces. Keep your executed checks with your local operating records; configuration examples alone do not verify infrastructure or providers.

## News radar

| Setting | Default | Meaning |
|---|---|---|
| `NEWS_RADAR` | `fixture` | `off`, `fixture` (two synthetic stories) or `live` |
| `RADAR_DAILY_SEARCHES` | 240 | TinyFish searches per UTC day for X, LinkedIn, news and Anthropic. Feeds are not counted |

`NEWS_RADAR=live` needs `ENABLE_EXTERNAL_CALLS=true`. The feeds need no API key.
Searches also need `TINYFISH_API_KEY` and `TINYFISH_FREE_QUALIFIED=true`; without
them the radar runs on feeds alone and says so. `LIVE_MODE=true` sets all of this.

The worker checks each source on its own schedule, between 10 minutes and an
hour. Sources are fixed HTTPS addresses in `src/fieldnote/radar/sources.py`.
Requests use conditional headers, a 20-second timeout, a 6 MiB limit and no
redirects. A failing source backs off up to six hours without affecting the
others. Items are deleted 30 days after they were last seen, except saved ones.
See [providers](providers.md#news-radar-sources) for why these sources were chosen.

## Limits for publishing

Publication drafts have a separate 128 KiB JSON envelope so escaped Unicode and emoji threads fit without increasing the writing-brief limit. LinkedIn drafts are bounded to 3,000 conservative UTF-16 units; each of at most six X posts must pass the versioned weighted 280-character check. Saved article edits retain their separate 1.25 MiB envelope and 200,000-character content limit.
