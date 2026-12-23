"""Model-facing schemas: prose is required, bookkeeping is done in code."""

import pytest
from pydantic import ValidationError

from fieldnote.domain.outputs import PlanOutput, ReviewOutput, SocialOutput, share_words


def plan(*words, **changes):
    return PlanOutput.model_validate({
        "title": "A title", "tasks": [{"title": f"Part {i}", "goal": "Explain", "target_words": w, "evidence_ids": ["real", "invented"]}
                                      for i, w in enumerate(words, 1)], **changes})


@pytest.mark.parametrize("requested,total", [([1, 1], 200), ([900, 10, 0], 700), ([100] * 8, 401), ([5000, 5000], 3000), ([0, 0, 0], 550)])
def test_section_lengths_always_add_up(requested, total):
    shared = share_words(requested, total)
    assert sum(shared) == total and min(shared) >= 50 and len(shared) == len(requested)


def test_word_sharing_rejects_an_impossible_length():
    with pytest.raises(ValueError):
        share_words([10, 10, 10, 10, 10], 200)


def test_plan_ids_order_budget_and_evidence_are_assigned_in_code():
    result = plan(9999, 3, unexpected="ignored").to_plan(target_words=500, audience="Engineers", tone="clear", evidence={"real"})
    assert [task.id for task in result.tasks] == ["section_1", "section_2"]
    assert sum(task.target_words for task in result.tasks) == 500
    assert all(task.evidence_ids == ("real",) for task in result.tasks)


def test_overlong_titles_are_clipped_and_empty_ones_rejected():
    assert len(PlanOutput.model_validate({"title": "x" * 500, "tasks": [{"title": "a", "goal": "b"}] * 2}).title) == 240
    with pytest.raises(ValidationError):
        PlanOutput.model_validate({"title": "  ", "tasks": [{"title": "a", "goal": "b"}] * 2})


def test_review_identity_comes_from_the_workflow_and_errors_block_approval():
    output = ReviewOutput.model_validate({"approved": True, "issues": [
        {"code": "Unsupported Claim!", "severity": "error", "explanation": "No source.", "task_id": "not-a-task"}]})
    review = output.to_review(revision=2, content_hash="a" * 64, tasks={"section_1"}, reviewer="model")
    assert not review.approved and review.assessed_revision == 2 and review.assessed_hash == "a" * 64
    assert review.issues[0].code == "unsupported_claim" and review.issues[0].task_id is None


def test_social_output_needs_a_title_but_not_every_platform():
    assert SocialOutput.model_validate({"title": "One", "linkedin": "Text"}).x_thread == ()
    with pytest.raises(ValidationError):
        SocialOutput.model_validate({"linkedin": "Text"})


def test_loose_plan_values_are_read_instead_of_rejected():
    section = {"title": "A", "goal": "Explain A"}
    plan = PlanOutput.model_validate({"title": "T", "headline_options": None, "tasks": [
        {**section, "target_words": "about 1,150 words", "evidence_ids": None}, {**section, "target_words": 150.4},
        {**section, "target_words": None}, *[section] * 7,
    ]})
    assert [task.target_words for task in plan.tasks[:3]] == [1150, 150, 0] and len(plan.tasks) == 8
    assert not plan.tasks[0].evidence_ids and not plan.headline_options
    with pytest.raises(ValidationError):
        PlanOutput.model_validate({"title": "T", "tasks": [section]})
