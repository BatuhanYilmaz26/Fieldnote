"""Turn native social drafts into one editable Markdown document and back.

The saved article revision stays the only source of truth: an author edits one
document, and the publication package is always read from that exact revision.
"""

from __future__ import annotations

import re

from fieldnote._vendor.twitter_text import parse_tweet
from fieldnote.domain.models import ReviewIssue
from fieldnote.domain.outputs import SocialOutput

LINKEDIN, X_POST, X_THREAD = "LinkedIn", "X post", "X thread"
PARTS = {"linkedin": LINKEDIN, "x_post": X_POST, "x_thread": X_THREAD}
NOTES = "Posting notes"  # Help for the author; never part of a post.
NOTE_LABELS = {"image": "Image", "first_comment": "First comment", "topics": "Topics"}
MAX_THREAD = 6
LINKEDIN_LIMIT = 3000
_MARKER = re.compile(r"[ \t]*\[@[A-Za-z][A-Za-z0-9_.:-]{0,79}\]")
_NUMBERING = re.compile(r"^\s*(?:\(?\d{1,2}\s*/\s*\d{0,2}\)?|post \d{1,2}:)\s*", re.I)


def x_length(text: str) -> int:
    return parse_tweet(text).weightedLength


def linkedin_length(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def plain_social(text: str) -> str:
    """Remove workspace markup that LinkedIn and X would show literally."""
    text = _MARKER.sub("", text)
    text = re.sub(r"\*\*([^*\n]+)\*\*|__([^_\n]+)__", lambda m: m[1] or m[2], text)
    text = re.sub(r"(?m)^[ \t]{0,3}#{1,6}[ \t]+", "", text)
    text = re.sub(r"`([^`\n]+)`", r"\1", text)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line.rstrip() for line in text.splitlines())).strip()


def _body(text: str) -> str:
    """Keep model text from opening a section, and drop its long dashes.

    Models use them in nearly every post in spite of the instructions, and
    readers take them as a sign of generated text.
    """
    text = re.sub(r"(?m)^[ \t]{0,3}#{1,6}[ \t]+", "", text)
    return re.sub(r"(?<=[^\s,;:.!?])[ \t]*—[ \t]*(?=\S)|(?<=[^\s,;:.!?])[ \t]+–[ \t]+(?=\S)", ", ", text).strip()


def compose_social(output: SocialOutput, destinations: tuple[str, ...] | list[str]) -> str:
    parts = [f"# {output.title}"]
    if "linkedin" in destinations and output.linkedin:
        parts.append(f"## {LINKEDIN}\n\n{_body(output.linkedin)}")
    if "x" in destinations:
        if output.x_post:
            parts.append(f"## {X_POST}\n\n{_body(output.x_post)}")
        posts = output.x_thread
        if len(posts) == 1:
            # Some models put the whole thread into one item.
            posts = tuple(re.split(r"\n\s*\n", posts[0]))
        thread = [_body(_NUMBERING.sub("", post)) for post in posts if post.strip()][:MAX_THREAD]
        if thread:
            parts.append(f"## {X_THREAD}\n\n" + "\n\n".join(
                f"### Post {index}\n\n{post}" for index, post in enumerate(thread, 1)))
    notes = {"image": output.image_idea, "first_comment": output.first_comment, "topics": output.topics}
    if any(notes.values()):
        parts.append(f"## {NOTES}\n\n" + "\n\n".join(
            f"{NOTE_LABELS[key]}: {_body(value)}" for key, value in notes.items() if value))
    return "\n\n".join(parts) + "\n"


def without_notes(markdown: str) -> str:
    """The text readers will see. Notes make no factual claims to check."""
    return re.split(rf"(?m)^##[ \t]+{NOTES}[ \t]*$", markdown, maxsplit=1)[0].rstrip() + "\n"


def posting_notes(markdown: str) -> dict[str, str]:
    body = re.split(rf"(?m)^##[ \t]+{NOTES}[ \t]*$", markdown, maxsplit=1)
    found = {key: re.search(rf"(?ms)^{label}:[ \t]*(.+?)(?=\n\s*\n|\Z)", body[1]) if len(body) > 1 else None
             for key, label in NOTE_LABELS.items()}
    return {key: plain_social(match[1]) if match else "" for key, match in found.items()}


def parse_social(markdown: str) -> dict:
    """Read platform texts from an edited document; absent parts are empty."""
    found: dict[str, str] = {}
    markdown = without_notes(markdown)
    pieces = re.split(r"(?m)^##[ \t]+(.+?)[ \t]*$", markdown)
    for heading, body in zip(pieces[1::2], pieces[2::2], strict=False):
        for key, label in PARTS.items():
            if heading.strip().casefold() == label.casefold():
                found[key] = body
    thread = re.split(r"(?m)^###[ \t]+.*$", found.get("x_thread", ""))
    return {
        "linkedin": plain_social(found.get("linkedin", "")),
        "x_post": plain_social(found.get("x_post", "")),
        "x_thread": [text for part in thread if (text := plain_social(part))][:MAX_THREAD],
    }


def split_for_x(text: str) -> list[str]:
    """Break an overlong post at sentence ends; never cut inside a sentence."""
    if x_length(text) <= 280:
        return [text]
    posts: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
        if not sentence.strip():
            continue
        if posts and x_length(f"{posts[-1]} {sentence}") <= 280:
            posts[-1] = f"{posts[-1]} {sentence}"
        else:
            posts.append(sentence.strip())
    return posts


def social_issues(markdown: str, destinations: tuple[str, ...] | list[str]) -> list[ReviewIssue]:
    parsed = parse_social(markdown)
    issues: list[ReviewIssue] = []

    def issue(task: str, code: str, text: str) -> None:
        issues.append(ReviewIssue(code=code, severity="error", explanation=text, task_id=task))

    if "linkedin" in destinations:
        if not parsed["linkedin"]:
            issue("linkedin", "post_missing", "The LinkedIn post is empty.")
        elif linkedin_length(parsed["linkedin"]) > LINKEDIN_LIMIT:
            issue("linkedin", "post_too_long", f"The LinkedIn post is over {LINKEDIN_LIMIT} characters.")
    if "x" in destinations:
        if not parsed["x_post"]:
            issue("x_post", "post_missing", "The single X post is empty.")
        elif (size := x_length(parsed["x_post"])) > 280:
            issue("x_post", "post_too_long", f"The single X post is {size} characters without source markers; the limit is 280.")
        for index, post in enumerate(parsed["x_thread"], 1):
            if (size := x_length(post)) > 280:
                issue("x_thread", "post_too_long", f"Thread post {index} is {size} characters without source markers; the limit is 280.")
    return issues
