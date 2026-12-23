"""Native posts survive the trip through one editable document."""

import pytest

from fieldnote.domain.models import CreateRunRequest
from fieldnote.domain.outputs import SocialOutput
from fieldnote.graph import build_graph, initial_state, make_fixture_dependencies
from fieldnote.graph.workflow import _fields_to_fill
from fieldnote.providers.base import ProviderError
from fieldnote.services.citations import normalize_markers
from fieldnote.services.research import evidence_for_posts, pack_preferred, preferred_evidence
from fieldnote.services.social import (
    compose_social,
    parse_social,
    social_issues,
    split_for_x,
    x_length,
)

OUTPUT = SocialOutput(
    title="Cost per task", linkedin="First line.\n\n## A stray heading\n\nThe **model** used more tokens. [@source]",
    x_post="Compare cost per finished task. [@source]", x_thread=("1/ First point.", "2/3 Second point.", "Third point."))


def test_document_round_trip_removes_workspace_markup():
    parsed = parse_social(compose_social(OUTPUT, ("linkedin", "x")))
    assert parsed["linkedin"] == "First line.\n\nA stray heading\n\nThe model used more tokens."
    assert parsed["x_post"] == "Compare cost per finished task."
    assert parsed["x_thread"] == ["First point.", "Second point.", "Third point."]


def test_only_requested_places_are_written_and_missing_ones_reported():
    document = compose_social(OUTPUT, ("linkedin",))
    assert "X post" not in document and not social_issues(document, ("linkedin",))
    assert {(issue.task_id, issue.code) for issue in social_issues(document, ("linkedin", "x"))} == {("x_post", "post_missing")}


def test_x_limit_counts_weighted_characters_without_markers():
    fits = "a" * 280 + " [@source]"
    document = compose_social(SocialOutput(title="T", x_post=fits, x_thread=("界" * 141,)), ("x",))
    assert [(issue.task_id, issue.code) for issue in social_issues(document, ("x",))] == [("x_thread", "post_too_long")]


def test_long_post_splits_only_between_sentences():
    sentences = [f"Sentence number {index} says one complete thing about the cache." for index in range(12)]
    posts = split_for_x(" ".join(sentences))
    assert len(posts) > 1 and all(x_length(post) <= 280 for post in posts)
    assert " ".join(posts) == " ".join(sentences)


async def run(request, **changes):
    deps = make_fixture_dependencies(request, max_review_rounds=0)
    for name, value in changes.items():
        deps.model._responses[name] = value
    return deps, await build_graph(deps).compile().ainvoke(initial_state())


@pytest.mark.asyncio
async def test_social_brief_writes_posts_without_planning_an_article():
    deps, result = await run(CreateRunRequest(topic="RAG evaluation", format="social", destinations=("linkedin", "x")))
    assert deps.model.calls[0] == "social:0" and not any(call.startswith(("plan", "section")) for call in deps.model.calls)
    parsed = parse_social(result["assembled_markdown"])
    assert parsed["linkedin"] and parsed["x_post"]


@pytest.mark.asyncio
async def test_failed_companion_posts_never_lose_the_article():
    request = CreateRunRequest(topic="RAG evaluation", target_words=350)
    deps = make_fixture_dependencies(request, max_review_rounds=0)
    original = deps.model.generate

    async def generate(schema, messages, identity, *args, **options):
        if identity == "social:article":
            raise ProviderError("provider_unavailable", retryable=True)
        return await original(schema, messages, identity, *args, **options)

    deps.model.generate = generate
    result = await build_graph(deps).compile().ainvoke(initial_state())
    assert result["assembled_markdown"] and result["outcome"] in {"succeeded", "needs_review"}


def test_social_brief_needs_a_social_place():
    with pytest.raises(ValueError):
        CreateRunRequest(topic="RAG", format="social", destinations=("medium",))


def test_posts_get_the_authors_sources_first_and_each_text_once():
    def excerpt(source: str, words: str, repeat: int) -> dict:
        return {"source_id": source, "text": (words + " ") * repeat}

    sources = {name: {"url": f"https://example.org/{name}"} for name in ("mine", "a", "b", "copy", "long")}
    excerpts = {
        "e_a": excerpt("a", "rag evaluation", 100), "e_copy": excerpt("copy", "rag evaluation", 100),
        "e_long": excerpt("long", "rag evaluation retrieval", 2000), "e_mine": excerpt("mine", "unrelated words", 100),
        "e_b": excerpt("b", "rag", 10),
    }
    packed = evidence_for_posts(excerpts, sources, preferred=("https://example.org/mine",), goal="rag evaluation retrieval")
    assert list(packed) == ["e_mine", "e_a", "e_b"]
    section = pack_preferred(excerpts, preferred_evidence(excerpts, sources, ("https://example.org/mine",)), "rag evaluation retrieval", max_tokens=4000, limit=3)
    assert list(section)[0] == "e_mine" and "e_copy" not in section
    only_long = {"e_long": excerpts["e_long"]}
    assert evidence_for_posts(only_long, sources, preferred=(), goal="rag") == only_long
    assert evidence_for_posts({}, {}, preferred=(), goal="rag") == {}


def test_known_source_ids_are_repaired_and_other_brackets_are_left_alone():
    known = {"excerpt_1": "src_a", "excerpt_2": "src_b"}
    assert normalize_markers("Fact. [src_a] Two. [excerpt_2, src_a]", known) == "Fact. [@src_a] Two. [@src_b][@src_a]"
    untouched = "A [note], [src_unknown], [src_a](https://example.org) and `x[0]`."
    assert normalize_markers(untouched, known) == untouched


def test_the_prompt_names_every_field_a_destination_needs():
    assert _fields_to_fill(("x",)) == "Fill all of these fields: x_post, x_thread. Leave these empty: linkedin."
    assert _fields_to_fill(("medium", "linkedin", "x")) == "Fill all of these fields: linkedin, x_post, x_thread."


@pytest.mark.asyncio
@pytest.mark.parametrize("code,retryable", [("provider_timeout", True), ("provider_rate_limited", True), ("provider_schema_invalid", False)])
async def test_a_finished_draft_is_delivered_when_only_the_review_fails(code, retryable):
    deps = make_fixture_dependencies(CreateRunRequest(topic="RAG evaluation", format="social", destinations=("linkedin", "x")))
    generate = deps.model.generate

    async def silent_review(schema, messages, identity, *args, **kwargs):
        if identity.startswith("review:"):
            raise ProviderError(code, retryable=retryable)
        return await generate(schema, messages, identity, *args, **kwargs)

    deps.model.generate = silent_review
    result = await build_graph(deps).compile().ainvoke(initial_state())
    assert result["outcome"] == "needs_review" and parse_social(result["assembled_markdown"])
    assert "review_unavailable" in {issue["code"] for issue in result["article"]["issues"]}


@pytest.mark.asyncio
async def test_a_refused_review_still_stops_the_run():
    deps = make_fixture_dependencies(CreateRunRequest(topic="RAG evaluation", format="social", destinations=("linkedin",)))
    generate = deps.model.generate

    async def refused(schema, messages, identity, *args, **kwargs):
        if identity.startswith("review:"):
            raise ProviderError("provider_policy_denied")
        return await generate(schema, messages, identity, *args, **kwargs)

    deps.model.generate = refused
    with pytest.raises(ProviderError):
        await build_graph(deps).compile().ainvoke(initial_state())


def test_a_thread_returned_as_one_block_is_split_into_posts():
    document = compose_social(SocialOutput(title="T", x_post="Post.", x_thread=("First.\n\nSecond.\n\nThird.",)), ("x",))
    assert parse_social(document)["x_thread"] == ["First.", "Second.", "Third."]


def test_long_dashes_are_removed_from_generated_posts_but_ranges_stay():
    document = compose_social(SocialOutput(title="T", linkedin="It uses 277,000 tokens—3.4x more – per task, 2024–2026."), ("linkedin",))
    assert parse_social(document)["linkedin"] == "It uses 277,000 tokens, 3.4x more, per task, 2024–2026."
