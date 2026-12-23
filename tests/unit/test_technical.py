from datetime import UTC, datetime, timedelta

from fieldnote.domain import CreateRunRequest
from fieldnote.services.technical import source_metadata, technical_issues, unsourced_figures


def codes(raw, **changes):
    request = CreateRunRequest(topic="A technical explanation", editorial_profile="technical-v1", **changes)
    return {issue.code for issue in technical_issues(raw, request, {})}


def test_code_and_personal_experience_require_context_without_executing_anything():
    assert "code_execution_unverified" in codes('```python\nraise RuntimeError("must not run")\n```\n')
    assert "code_execution_unverified" not in codes('Illustrative, unexecuted code:\n\n```python\n' + 'print("example")\n' * 100 + '```\n')
    assert "author_experience_unverified" in codes("I deployed this in production.")
    assert "author_experience_unverified" not in codes("I deployed this in production.", author_notes="I deployed this in production.")
    assert "author_experience_unverified" in codes("I deployed this in production.", author_notes="An unrelated observation.")


def test_recent_retrieval_and_update_never_establish_a_new_event():
    request = CreateRunRequest(topic="The latest development", editorial_profile="technical-v1")
    now = datetime.now(UTC)
    source = {"url": "https://arxiv.org/abs/2601.00001", "retrieved_at": now.isoformat(), "updated_at": now.isoformat(),
              "published_at": (now - timedelta(days=200)).isoformat()}
    assert "freshness_unverified" in {i.code for i in technical_issues("A current claim.", request, {"source": source})}
    source["published_at"] = (now - timedelta(days=1)).isoformat()
    assert not technical_issues("A current claim.", request, {"source": source})
    metadata = source_metadata({"source": source})["source"]
    assert metadata["event_at"] is None
    assert "preprint" in metadata["source_kind"]
    assert metadata["retrieved_at"] != metadata["published_at"]


def test_selected_source_failure_is_visible_and_legacy_profile_unchanged():
    assert "selected_source_unavailable" in codes("An explanation.", reference_urls=["https://example.org/source"])
    legacy = CreateRunRequest(topic="An explanation")
    assert technical_issues("I deployed this.\n```python\npass\n```", legacy, {}) == []


def test_figures_missing_from_sources_and_notes_are_named():
    request = CreateRunRequest(topic="Model cost", author_notes="We pay $40 a day.")
    sources = {"e": {"text": "It averages 277,000 output tokens per task at $1.20 per million, 3.4x more. K3.2 scores 43% on v5.1."}}
    fine = "It uses 277K tokens [@src_99], 3.4 times more, at $1.2 per million, about 278,000. We pay $40. Try 3 prompts in 2026 with K9.9 and `n=512`."
    assert unsourced_figures(fine, request, sources) is None
    finding = unsourced_figures("A task costs $332, or 59% less for 5 million users.", request, sources)
    assert finding.code == "figure_not_in_sources" and "$332, 59%, 5 million" in finding.explanation


def test_the_unexecuted_label_may_be_the_first_comment_of_the_code() -> None:
    labelled = "Text.\n\n```python\n# Illustrative, not executed.\ncost = 1\n```\n"
    assert "code_execution_unverified" not in codes(labelled)
    late = "```python\ncost = 1\n```\n\nIllustrative, not executed.\n"
    assert "code_execution_unverified" in codes(late)
