"""Conservative technical-publication review signals, not semantic proof."""

import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from fieldnote.domain import CreateRunRequest, ReviewIssue
from fieldnote.services.urls import canonicalize_url

CURRENT = re.compile(r"\b(latest|current|recent|today|newly|güncel|en son|reciente|atual|neueste|aktuell)\b", re.I)
EXECUTION_LABEL = re.compile(r"illustrative|unexecuted|not (?:run|executed)|example only|örnek|çalıştırılma|ilustrativ|no ejecut|não execut|nicht ausgeführt", re.I)
EXPERIENCE = re.compile(r"[^.!?\n]*\b(?:I|we) (?:tested|deployed|measured|benchmarked|ran|built in production)\b[^.!?\n]*[.!?]?", re.I)

EXPERIENCE_VERB = re.compile(r"tested|deployed|measured|benchmarked|ran|built", re.I)


def source_kind(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    if host in {"arxiv.org", "export.arxiv.org", "biorxiv.org", "www.biorxiv.org"}:
        return "preprint; peer review not established"
    if host in {"huggingface.co", "github.com"}:
        return "maintainer or community material; check the author"
    if host in {"x.com", "twitter.com", "www.linkedin.com", "linkedin.com", "news.ycombinator.com", "www.reddit.com"}:
        return "social post; confirm with a primary source"
    if host in {"openai.com", "ai.google.dev", "research.google", "deepmind.google", "openrouter.ai", "anthropic.com", "developers.cloudflare.com"} or host.endswith(".microsoft.com"):
        return "publisher/vendor material; claims need attribution"
    return "unclassified; independence not established"


def source_metadata(sources: dict) -> dict:
    return {key: {**{field: value.get(field) for field in ("title", "url", "published_at", "updated_at", "retrieved_at")},
                  "source_kind": source_kind(value.get("url", "")), "event_at": None}
            for key, value in sources.items()}


def _told_by_author(claim: str, notes: str) -> bool:
    """The notes mention the same activity and most of the claim's content."""
    verb = EXPERIENCE_VERB.search(claim)
    words = {word for word in re.findall(r"[^\W_]{4,}", claim)}
    return bool(verb and verb[0] in notes and words and sum(word in notes for word in words) >= 0.5 * len(words))


def technical_issues(raw: str, request: CreateRunRequest, sources: dict) -> list[ReviewIssue]:
    if request.editorial_profile != "technical-v1":
        return []
    issues = []

    def issue(code: str, text: str) -> None:
        issues.append(ReviewIssue(code=code, severity="error", explanation=text))

    known_urls = {canonicalize_url(s[field]) for s in sources.values()
                  for field in ("url", "original_url", "final_url") if s.get(field)}
    if any(url not in known_urls for url in request.reference_urls):
        issue("selected_source_unavailable", "A selected source was not extracted. Check the source ledger before publishing its claims.")
    if CURRENT.search(request.topic + " " + request.research_context() + " " + raw):
        dates = []
        for source in sources.values():
            try:
                date = datetime.fromisoformat(str(source.get("published_at", "")).replace("Z", "+00:00"))
                if date.tzinfo is not None:
                    dates.append(date.astimezone(UTC))
            except ValueError:
                pass
        now = datetime.now(UTC)
        # Background sources are allowed to be old. One recent, dated source is
        # needed before the draft may call something current.
        if not any(now - timedelta(days=90) <= date <= now + timedelta(minutes=5) for date in dates):
            issue("freshness_unverified", "Current-development wording lacks a recent publication date. Retrieval/update dates alone do not establish a new event; qualify the claim or research it further.")
    for index, block in enumerate(re.finditer(r"(?m)^```[^\n]*\n", raw)):
        # The label may stand before the block or in the comment on its first line.
        first_line = raw[block.end():].split("\n", 1)[0].lstrip()
        comment = first_line if first_line.startswith(("#", "//", "--")) else ""
        if index % 2 == 0 and not EXECUTION_LABEL.search(raw[max(0, block.start() - 260):block.end()] + comment):
            issue("code_execution_unverified", "Label code as illustrative/unexecuted unless you supply its executed result and environment. Fieldnote does not run retrieved examples.")
            break
    notes = re.sub(r"\s+", " ", request.author_notes).casefold()
    for match in EXPERIENCE.finditer(raw):
        claim = re.sub(r"\s+", " ", match[0]).strip().casefold()
        if claim and claim not in notes and not _told_by_author(claim, notes):
            issue("author_experience_unverified", "A first-person experiment/deployment claim is absent from your observations. Supply your actual experience or remove the claim.")
            break
    return issues


_FIGURE = re.compile(
    r"(?<![\w.-])([$€£]?)((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(?:\s?(%|percent\b|[x×](?!\w)|k\b|m\b|bn?\b|thousand\b|million\b|billion\b))?(?![\w]|\.\d)", re.I)
_SCALE = {"k": 1e3, "t": 1e3, "m": 1e6, "b": 1e9}


def _value(number: str, unit: str) -> float:
    return float(number.replace(",", "")) * _SCALE.get(unit[:1].lower(), 1)


def unsourced_figures(raw: str, request: CreateRunRequest, excerpts: dict) -> ReviewIssue | None:
    """Name figures found in neither the sources nor the author's own words.

    Small counts, years and version-like numbers are ignored, and rounding is
    allowed. A listed figure may still be right: it can be a calculation.
    """
    known: set[float] = set()
    given = " ".join((request.topic, request.research_context(), *(str(item.get("text", "")) for item in excerpts.values())))
    for match in re.finditer(r"((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s?([a-z%]*)", given, re.I):
        scaled = match[2].lower() in {"k", "m", "b", "bn", "thousand", "million", "billion"}
        known |= {_value(match[1], ""), _value(match[1], match[2] if scaled else "")}
    text = re.sub(r"(?s)```.*?```|`[^`\n]*`|\[@[^\]\n]*\]", " ", raw)
    missing = []
    for match in _FIGURE.finditer(text):
        currency, number, unit = match[1], match[2], match[3] or ""
        value = _value(number, unit)
        plain = not currency and not unit
        if plain and (value <= 12 or (1900 <= value <= 2100 and "," not in number)):
            continue
        if not any(abs(have - value) <= 0.02 * value for have in known) and match[0].strip() not in missing:
            missing.append(match[0].strip())
    if not missing:
        return None
    return ReviewIssue(
        code="figure_not_in_sources", severity="error",
        explanation=f"These figures are in neither the sources nor your notes: {', '.join(missing[:8])}. Check each one.",
        action="Use the figure the source gives, state from which sourced figures it is calculated, or remove it.",
    )


def word_budget_issue(raw: str, target: int) -> ReviewIssue | None:
    """Length is guidance: only a draft far outside the request is an error."""
    words = len(re.findall(r"\b[\w'-]+\b", re.sub(r"\[@[^\]\n]+\]", "", raw)))
    if target * 0.75 <= words <= target * 1.3:
        return None
    far = not target * 0.5 <= words <= target * 1.75
    return ReviewIssue(
        code="word_budget_deviation", severity="error" if far else "warning",
        explanation=f"The draft has about {words} words; the requested length is {target}.",
    )
