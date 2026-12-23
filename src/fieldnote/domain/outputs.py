"""What a language model is asked to return, kept separate from what is stored.

A model writes and judges text. It is never asked to do bookkeeping: copying
identifiers and hashes, numbering sections, or making word budgets add up. The
workflow fills those in, so an otherwise good response is not thrown away over
an arithmetic slip. Unknown keys are ignored and overlong labels are clipped;
missing or empty prose is still rejected.
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from fieldnote.domain.models import ContentPlan, EditorialReview, ReviewIssue, SectionTask

MIN_SECTION_WORDS = 50
MAX_SECTION_WORDS = 2500


def _clip(limit: int):
    def clip(value: Any) -> Any:
        if not isinstance(value, str):
            return value
        value = re.sub(r"\s+", " ", value).strip()
        return value if len(value) <= limit else value[: limit - 1].rstrip() + "…"

    return BeforeValidator(clip)


Label = Annotated[str, _clip(240), StringConstraints(min_length=1)]
Note = Annotated[str, _clip(1000)]
Prose = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100_000)]


def _or_empty(value: Any) -> Any:
    return () if value is None else value


def _first_eight(value: Any) -> Any:
    return value[:8] if isinstance(value, (list, tuple)) else value


def _words(value: Any) -> Any:
    """A length is guidance: "about 150", 150.0 and null all have a sensible reading."""
    if isinstance(value, str):
        match = re.search(r"\d+", value.replace(",", ""))
        return min(int(match[0]), 100_000) if match else 0
    if value is None or isinstance(value, float):
        return max(0, min(round(value or 0), 100_000))
    return value


class ModelOutput(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True, hide_input_in_errors=True)


class PlannedSection(ModelOutput):
    title: Label
    goal: Annotated[str, _clip(1000), StringConstraints(min_length=1)]
    target_words: Annotated[int, BeforeValidator(_words), Field(ge=0, le=100_000)] = 0
    evidence_ids: Annotated[tuple[str, ...], BeforeValidator(_or_empty)] = ()


class PlanOutput(ModelOutput):
    title: Label
    headline_options: Annotated[tuple[Label, ...], BeforeValidator(_or_empty)] = ()
    tasks: Annotated[tuple[PlannedSection, ...], BeforeValidator(_first_eight), Field(min_length=2, max_length=8)]

    def to_plan(self, *, target_words: int, audience: str, tone: str, evidence: set[str]) -> ContentPlan:
        budgets = share_words([task.target_words for task in self.tasks], target_words)
        return ContentPlan(
            title=self.title, headline_options=self.headline_options[:5], audience=audience,
            tone=tone, target_words=target_words,
            tasks=tuple(
                SectionTask(
                    id=f"section_{index}", order=index, title=task.title, goal=task.goal,
                    target_words=words,
                    # An evidence ID the model made up is dropped, never looked up.
                    evidence_ids=tuple(dict.fromkeys(i for i in task.evidence_ids if i in evidence))[:24],
                )
                for index, (task, words) in enumerate(zip(self.tasks, budgets, strict=True), start=1)
            ),
        )


def share_words(requested: list[int], total: int) -> list[int]:
    """Scale proposed section lengths to an exact total, each at least the minimum."""
    count = len(requested)
    if total < count * MIN_SECTION_WORDS:
        raise ValueError("The target length cannot hold this many sections")
    weights = [max(value, 1) for value in requested]
    spare = total - count * MIN_SECTION_WORDS
    budgets = [MIN_SECTION_WORDS + spare * weight // sum(weights) for weight in weights]
    budgets = [min(value, MAX_SECTION_WORDS) for value in budgets]
    index = 0
    while (missing := total - sum(budgets)) > 0:
        added = min(missing, MAX_SECTION_WORDS - budgets[index % count])
        budgets[index % count] += added
        index += 1
    return budgets


class SectionOutput(ModelOutput):
    content_markdown: Prose


class Finding(ModelOutput):
    code: str = "editorial_note"
    severity: Literal["info", "warning", "error", "critical"]
    explanation: Annotated[str, _clip(2000), StringConstraints(min_length=1)]
    task_id: str | None = None
    claim_locator: Annotated[str, _clip(500)] | None = None
    action: Note = ""

    def to_issue(self, tasks: set[str]) -> ReviewIssue:
        code = re.sub(r"[^a-z0-9_]+", "_", self.code.lower()).strip("_")[:80]
        return ReviewIssue(
            code=code if re.match(r"[a-z]", code) else "editorial_note", severity=self.severity,
            explanation=self.explanation, task_id=self.task_id if self.task_id in tasks else None,
            claim_locator=self.claim_locator or None, action=self.action,
        )


class ReviewOutput(ModelOutput):
    approved: bool
    issues: Annotated[tuple[Finding, ...], BeforeValidator(_or_empty)] = ()

    def to_review(self, *, revision: int, content_hash: str, tasks: set[str], reviewer: str) -> EditorialReview:
        issues = tuple(finding.to_issue(tasks) for finding in self.issues[:40])
        # A reviewer that reports an unresolved error has not approved the text,
        # whatever its flag says.
        blocking = any(issue.severity in {"error", "critical"} for issue in issues)
        return EditorialReview(
            approved=self.approved and not blocking, issues=issues, assessed_revision=revision,
            assessed_hash=content_hash, reviewer=reviewer,
        )


class SocialOutput(ModelOutput):
    """Platform posts written for the feed, not cut out of an article."""

    title: Label
    linkedin: Annotated[str, StringConstraints(strip_whitespace=True, max_length=12_000)] = ""
    x_post: Annotated[str, StringConstraints(strip_whitespace=True, max_length=4_000)] = ""
    x_thread: tuple[Annotated[str, StringConstraints(strip_whitespace=True, max_length=4_000)], ...] = ()
    image_idea: Annotated[str, _clip(400)] = ""
    first_comment: Annotated[str, _clip(600)] = ""
    topics: Annotated[str, _clip(200)] = ""
