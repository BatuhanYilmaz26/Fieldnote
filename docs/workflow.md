# Writing workflow

Fieldnote uses a fixed LangGraph workflow. It decides whether research is required, gathers bounded evidence, validates a plan, writes sections concurrently, assembles the article, checks citations, reviews the result, and rewrites affected sections within a fixed limit.

## Two formats

`format="article"` follows the full path. After the review, one more call writes
LinkedIn and X posts from the finished article. If that call fails, the article is
kept and its posts are extracted locally.

`format="social"` skips the plan and sections. One call writes all posts as a
single document with a section for each platform. Length limits, wording, sources
and claims are checked, then the reviewer reads it, and problems lead to a rewrite
of the whole document within the same limit of review rounds.

If only the review model fails, the draft is delivered as `needs_review` with a
`review_unavailable` finding. Permanent refusals and billing problems still stop
the run.

Both use the saved voice profile. Wording findings (`ai_phrasing`) are warnings:
they can trigger a rewrite, but never block a draft.

## Development output

The built-in fixture workflow uses deterministic synthetic responses and a small synthetic evidence page. It needs no model or search credentials and makes no network requests. Its article starts with a synthetic-development notice and ends in `needs_review`, even if internal formatting checks pass. This exercises the application journey; it does not assess a real model's writing quality or establish factual support.

The default fixture plan has two sections. It can produce initial drafts and at most two correction rounds. Source links are resolved from the supplied source ledger, not invented by a writer model. Opening an example.org fixture link is not a claim that the application fetched that page.

## Generation and review outcomes

| Outcome | Meaning |
|---|---|
| `succeeded` | The current generated draft passed its configured model review and independent deterministic gates; human publication review is still required |
| `needs_review` | A usable draft exists, but quality/evidence issues or synthetic data prevent acceptance |
| Failure | A required contract, provider, persistence or ownership step failed; the worker retains only explicitly recorded partial work |

Research-off drafts are labeled unresearched. Unsupported citations, incomplete task sets and invalid plan identities cannot silently become accepted articles. Human edits are new unassessed revisions; they never inherit generated approval.

## Reviewing a saved edit

A saved human edit can receive a separate review job. It shares the writing
queue's owner limits, leases, cancellation and billing controls, with its own
deadline and a maximum of two model dispatches including a schema repair.
The job assesses the immutable revision and hash; it cannot rewrite the text
or transfer its result to a later save. The original generation outcome and
revision bytes remain intact. The editorial panel shows the latest assessment
of the selected revision, while revision history retains the original saved state.

Reviews use stored evidence. Missing excerpts, unsupported claims, material
word-budget deviations and newly introduced source-dependent facts prevent
automatic acceptance. A review does not collect fresh sources. Fixtures remain
synthetic and other-language revisions require fluency review. An interrupted
review with an already authorized dispatch is not automatically sent again.

## Section ordering and revision limits

The model proposes two to eight sections with titles, goals and rough lengths. The application assigns IDs and order and scales the lengths to the requested target. Workers may finish in any order. Assembly waits for the real LangGraph fan-out barrier and then selects one latest accepted revision for every expected task, sorting by plan order.

Results use identities such as `section_1:0` and `section_1:1`. Repeating an identical value is idempotent; different contents under one committed identity raise a conflict. Review issues can name particular tasks, so a correction does not regenerate unaffected sections. Every correction batch consumes one round. Remaining issues at the limit produce `needs_review` instead of an unbounded loop.

Citation validation checks source identity and allowed markup. It does not prove that an excerpt supports a factual statement. Evaluate real articles against their sources before publishing. The current deterministic word-budget check warns when an assembled article is outside 75–130% of its target, and blocks acceptance outside 50–175%; a successfully parsed model response alone does not bypass it.

## Integration contract

The public Python integration is `fieldnote.graph`:

```python
from fieldnote.domain import CreateRunRequest
from fieldnote.graph import build_graph, initial_state, make_fixture_dependencies

request = CreateRunRequest(topic="How forests grow", target_words=500)
dependencies = make_fixture_dependencies(request)
builder = build_graph(dependencies)
# In the application, the worker supplies its attempt-scoped PostgreSQL saver.
graph = builder.compile()
result = await graph.ainvoke(initial_state(), {"recursion_limit": 50})
print(result["outcome"])
```

This asynchronous snippet illustrates the fixture integration. Compiling without a saver is suitable only for an explicitly ephemeral development invocation. Use the actual worker startup path for durable work; a browser request must not own the graph execution.

`GraphDependencies` accepts a `ModelGateway`, the validated brief, an optional research gateway, hooks, and bounded concurrency/call/review settings. The helper returns a fully registered fixture model and research corpus. Application hooks are asynchronous and may:

- Recheck active lease, cancellation and deadline before/after model calls.
- Reserve durable capacity before **each physical dispatch** and reconcile results/errors.
- Persist plans, sources and accepted sections with ownership fences.
- Notify on the final candidate; authoritative terminal state/artifact/event persistence remains the worker's atomic transaction.

Hook names are `check_active`, `before_model_call`, `on_model_result`, `on_model_error`, `on_plan`, `on_source`, `on_section`, and `on_final`. Exceptions stop the graph; they are not converted into synthetic success. The model gateway owns transport retry classification, while graph review rounds remain a separate budget.

## Recovery boundary

Checkpoints contain JSON primitives. A worker compiles once per claimed execution attempt with a saver on the same non-reconnecting session that holds the run's advisory lock. Resume uses the existing thread and `None` input for failed work, not a fresh request payload. A new request receives a new run/thread.

The graph's `model_calls` field counts completed node calls for diagnostics. Its process-local limiter bounds a single attempt; the worker's durable reservation ledger is authoritative across crashes and uncertain upstream outcomes. `initial_model_calls` must reflect previously consumed capacity when reconstructing dependencies for recovery. Without the durable hook, an isolated graph invocation does not prove cross-process quota or exactly-once billing behavior.

Research collection limits the total excerpt text with `MAX_EVIDENCE_TOKENS`.
Section writers receive at most three relevant excerpts within an estimated
4,000-token text budget, including when the planner explicitly chooses evidence.
An excerpt that exceeds the remaining budget is skipped; a smaller later excerpt
can still fit. Page limits also omit oversized excerpts. The application preserves
each selected excerpt's text, hash and locator, and reports collection omissions
as a research limitation.

These text budgets use a UTF-8 byte estimate, not an exact model tokenizer. The
worker separately checks the entire model input before dispatch. Lowering an
evidence limit can leave a draft with insufficient sources; it does not permit
invented evidence or establish factual accuracy. Fixture mode applies the same
bounds to synthetic pages.

## Executed checks

The unit suite executes real LangGraph rather than a graph mock: two/eight-way out-of-order dispatch, stable assembly, targeted revision, round exhaustion, invalid plans, reducer conflicts, local call caps, cancellation hooks, and failed-node checkpoint resume. `InMemorySaver` is used only in the explicitly labeled unit recovery check. PostgreSQL recovery, leases, stale-session exclusion, external contracts and deployment behavior require their own integration evidence.

The documented patterns follow the official [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api), [workflow patterns](https://docs.langchain.com/oss/python/langgraph/workflows-agents), and [checkpointer](https://docs.langchain.com/oss/python/langgraph/checkpointers) references. No provider or production guarantee follows from a fixture run.

## Reviewing technical claims

The concise technical profile carries your angle, observations and chosen source URLs through planning, writing and saved-revision assessment. Model inputs include publication, update and retrieval dates separately, plus conservative source-type labels. A publisher's claim is not an independent benchmark, and a preprint label does not establish peer review.

Current-development language without at least one recently dated source, missing selected sources, unlabeled code examples and certain first-person experiment/deployment claims absent from your observations produce blocking editorial findings. Mark illustrative code as unexecuted; supply your actual environment and results when describing an experiment. Retrieved examples are never executed automatically. These checks are review aids, not a complete semantic fact checker. Read the primary evidence and qualify unsupported claims before publishing.
