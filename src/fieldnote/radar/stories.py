"""Group items about the same event and rank them for a person who writes posts.

The score is a transparent editorial heuristic, not a prediction of reach. Every
story carries the reasons for its position, and none of it is verified news.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from fieldnote.services.urls import canonicalize_url

_WORD = re.compile(r"[a-z0-9]+(?:[.\-][a-z0-9]+)*")
_VERSION = re.compile(r"(?=.*[a-z])[a-z]*[a-z-]*\d+(?:\.\d+)*[a-z]*|\d+\.\d+(?:\.\d+)*")
_STOP = frozenset(
    "a an and are as at be by for from has have how in into is it its more new now of on or our out over says that the their this to up us via vs was we what "
    "when why will with you your introducing announcing announces launches launch released release releases available today first using use build building ai".split())
_RELEASE = re.compile(r"\b(introducing|announc\w+|launch\w*|releas\w+|unveil\w*|open[- ]?(?:source[sd]?|weights?)|now available|general availability|ships?)\b", re.I)
_ROUTINE = re.compile(r"\b(customer story|case study|how [\w ]{3,40} uses|round-?up|weekly|newsletter|podcast|partners? with|appoints|joins as)\b", re.I)
_SOCIAL_HOSTS = ("x.com", "twitter.com", "linkedin.com", "news.ycombinator.com", "reddit.com")
WINDOW = timedelta(days=4)
# A story counts as "big" for the badge and notifications from this score up.
NOTABLE = 60


def tokens(title: str) -> frozenset[str]:
    return frozenset(word for word in _WORD.findall(title.casefold()) if word not in _STOP and len(word) > 1)


def when(item: dict[str, Any]) -> datetime:
    return item.get("published_at") or item["first_seen_at"]


def cluster(items: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Merge the same URL, or titles that share most of their unusual words."""
    ordered = sorted(items, key=lambda item: (-item["authority"], when(item), item["id"]))
    words = {item["id"]: tokens(item["title"]) for item in ordered}
    frequency = Counter(word for value in words.values() for word in value)
    weight = {word: math.log(1 + len(ordered) / count) for word, count in frequency.items()}
    groups: list[list[dict[str, Any]]] = []
    by_url: dict[str, int] = {}
    by_word: dict[str, set[int]] = defaultdict(set)
    for item in ordered:
        own = words[item["id"]]
        target = by_url.get(item["url"])
        if target is None and len(own) >= 2:
            best = 0.0
            for index in {group for word in own if frequency[word] <= 60 for group in by_word[word]}:
                lead = groups[index][0]
                # Compare with the leading item only, so groups cannot drift.
                other = words[lead["id"]]
                shared = own & other
                if len(shared) < 2 or abs(when(lead) - when(item)) > WINDOW:
                    continue
                overlap = sum(weight[word] for word in shared)
                sizes = sorted((sum(weight[word] for word in own), sum(weight[word] for word in other)))
                # Most of the shorter title and a fair part of the longer one,
                # or the same versioned product named with its maker.
                close = overlap >= 0.6 * sizes[0] and overlap >= 0.35 * sizes[1]
                same_version = len(shared) >= 3 and any(_VERSION.fullmatch(word) for word in shared)
                if (close or same_version) and overlap > best:
                    best, target = overlap, index
        if target is None:
            target = len(groups)
            groups.append([])
            for word in own:
                by_word[word].add(target)
        groups[target].append(item)
        by_url.setdefault(item["url"], target)
    return groups


def _ago(hours: float) -> str:
    if hours < 1:
        return "less than an hour ago"
    if hours < 36:
        return f"{round(hours)} hour{'s' if round(hours) != 1 else ''} ago"
    return f"{round(hours / 24)} days ago"


def _shorten(text: str, limit: int = 360) -> str:
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"


def _is_social(url: str) -> bool:
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    return any(host == name or host.endswith("." + name) for name in _SOCIAL_HOSTS)


def score_story(group: list[dict[str, Any]], *, now: datetime, interests: tuple[str, ...] = ()) -> tuple[int, list[str]]:
    lead = group[0]
    text = " ".join(f"{item['title']} {item['summary']}" for item in group)
    publishers = {item["publisher"].casefold() for item in group}
    channels = {item["channel"] for item in group}
    age = max(0.0, (now - min(when(item) for item in group)).total_seconds() / 3600)
    engagement = max(item["engagement"] for item in group)
    reasons = []
    points = 6.0 * max(item["authority"] for item in group)
    # Only an organisation writing about its own work announces something. Others
    # on the official list, such as cloud hosts, may be covering a partner.
    if announcer := next((item["publisher"] for item in group if item["authority"] == 5), None):
        reasons.append(f"Announced by {announcer}")
    points += 32 * 0.5 ** (age / 30)
    reasons.append(f"Appeared {_ago(age)}" if any(item.get("published_at") for item in group) else f"First seen {_ago(age)}; original date unknown")
    if len(publishers) > 1:
        points += min(20, 7 * (len(publishers) - 1))
        reasons.append(f"Covered by {len(publishers)} sources")
    if engagement >= 20:
        points += min(16, 5.5 * math.log10(engagement / 5))
        reasons.append(f"{engagement:,} points, likes or votes")
    if "social" in channels and len(channels) > 1:
        points += 4
        reasons.append("Being discussed on X or LinkedIn")
    if _RELEASE.search(lead["title"]) or re.search(r"\b[a-z]+[- ]?\d+(?:\.\d+)+\b", lead["title"], re.I):
        points += 6
        reasons.append("Looks like a release")
    matched = [topic for topic in interests if topic and re.search(rf"(?<!\w){re.escape(topic)}(?!\w)", text, re.I)]
    if matched:
        points += 12
        reasons.append("Matches your interests: " + ", ".join(matched[:3]))
    if _ROUTINE.search(lead["title"]):
        points -= 14
    if channels == {"social"} and max(item["authority"] for item in group) < 5:
        points -= 8
        reasons.append("Only seen on social media so far. Find a primary source before posting")
    if channels == {"code"} or re.fullmatch(r"[\w.-]+ v?\d[\w.]*", lead["title"]):
        points -= 12  # A routine package version, unless other sources pick it up.
    return max(0, min(100, round(points))), reasons


def build_stories(
    items: list[dict[str, Any]], *, now: datetime | None = None, interests: tuple[str, ...] = (), choices: dict[str, str] | None = None,
    drafted_urls: set[str] | frozenset[str] = frozenset(), seen_at: datetime | None = None, limit: int = 60,
) -> list[dict[str, Any]]:
    now, choices = now or datetime.now(UTC), choices or {}
    stories = []
    for group in cluster(items):
        picked = {choices[item["id"]] for item in group if item["id"] in choices}
        if "dismissed" in picked:
            continue
        lead = group[0]
        score, reasons = score_story(group, now=now, interests=interests)
        links = list(dict.fromkeys(item["url"] for item in group))
        first_seen = min(item["first_seen_at"] for item in group)
        stories.append({
            # Undoing a choice has to reach the item it was recorded on, even when
            # a more authoritative source has become the leading one since.
            "id": next((item["id"] for item in group if item["id"] in choices), lead["id"]), "title": lead["title"], "url": lead["url"], "publisher": lead["publisher"], "channel": lead["channel"],
            "summary": _shorten(next((item["summary"] for item in group if len(item["summary"]) > 60), lead["summary"])),
            "score": score, "reasons": reasons, "notable": score >= NOTABLE,
            "published_at": min((i["published_at"] for i in group if i.get("published_at")), default=None), "first_seen_at": first_seen,
            "is_new": seen_at is None or first_seen > seen_at, "saved": "saved" in picked,
            "already_drafted": any(link in drafted_urls for link in links),
            # Social pages rarely extract cleanly, so they are discussion links rather than evidence.
            "draft_urls": [link for link in links if not _is_social(link)][:3],
            "mentions": len(group),
            "coverage": [{"publisher": i["publisher"], "url": i["url"], "title": i["title"], "channel": i["channel"],
                          "engagement": i["engagement"], "discussion_url": i["discussion_url"]} for i in group[:8]],
        })
    stories.sort(key=lambda story: (-story["score"], story["first_seen_at"], story["id"]))
    # Keep one prolific publisher from filling the first screen.
    counts: Counter[str] = Counter()
    ranked = []
    for story in stories:
        ranked.append((story["score"] - 4 * max(0, counts[story["publisher"]] - 1), story))
        counts[story["publisher"]] += 1
    ranked.sort(key=lambda pair: -pair[0])
    return [story for _, story in ranked[:limit]]


def drafted_urls(briefs: list[dict[str, Any]]) -> set[str]:
    found = set()
    for brief in briefs:
        for url in brief.get("reference_urls", []):
            try:
                found.add(canonicalize_url(url))
            except ValueError:
                continue
    return found
