"""Posting steps for one finished draft, fitted to what that draft contains.

Reach advice is mostly folklore, so every step with a reason names where the
reason comes from and how strong it is. Text without a source is plain
instruction or labelled as judgement. Nothing here promises views.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote

CHECKED = "2026-12-23"
X_CODE = {"title": "X's published ranking code", "url": "https://github.com/xai-org/x-algorithm"}
X_LINKS = {"title": "Buffer: links on X, 18.8 million posts", "url": "https://buffer.com/resources/links-on-x/"}
X_TIMES = {"title": "Buffer: best time on X, 8.7 million posts", "url": "https://buffer.com/resources/best-time-to-post-on-twitter-x/"}
LINKEDIN_TIMES = {"title": "Buffer: best time on LinkedIn, 4.8 million posts", "url": "https://buffer.com/resources/best-time-to-post-on-linkedin/"}
LINKEDIN_FEED = {"title": "LinkedIn engineering: how the feed ranks", "url": "https://www.linkedin.com/blog/engineering/feed/engineering-the-next-generation-of-linkedins-feed"}
LINKEDIN_FORMATS = {"title": "Buffer: LinkedIn formats and replies", "url": "https://buffer.com/resources/linkedin-algorithm/"}
LINKEDIN_PACE = {"title": "Buffer: posting frequency on LinkedIn, 2 million posts", "url": "https://buffer.com/resources/how-often-to-post-on-linkedin/"}
LINKEDIN_TAGS = {"title": "Ordinal: hashtags in 270,000 LinkedIn posts", "url": "https://www.tryordinal.com/blog/linkedin-hashtags"}
X_TAGS = {"title": "PlayerSells: hashtags in 1.4 million X posts", "url": "https://playersells.com/insights/hashtags"}
MEDIUM_AI = {"title": "Medium's AI writing policy", "url": "https://help.medium.com/hc/en-us/articles/22576852947223-Artificial-Intelligence-AI-content-policy"}
MEDIUM_TOPICS = {"title": "Medium: topics", "url": "https://help.medium.com/hc/en-us/articles/214741038-Tags"}

# Weekday as in JavaScript (0 is Sunday) and the hour in the readers' own time.
X_SLOTS = [{"day": 2, "hour": 9}, {"day": 3, "hour": 9}, {"day": 3, "hour": 10}]
WEEKDAY_SLOTS = [{"day": day, "hour": 16} for day in range(1, 6)]
LINKEDIN_SLOTS = [{"day": 3, "hour": 16}, {"day": 5, "hour": 15}, {"day": 5, "hour": 16}]


def _step(title: str, text: str, *, copy: str = "", open_url: str = "", open_label: str = "", why: dict[str, str] | None = None) -> dict[str, Any]:
    return {"title": title, "text": text, "copy": copy, "open_url": open_url, "open_label": open_label, "why": why}


def _published(references: list[dict[str, Any]], now: datetime) -> datetime | None:
    """The newest dated source; it decides whether this still counts as news."""
    dates = []
    for reference in references:
        try:
            value = datetime.fromisoformat(str(reference.get("published_at") or ""))
        except ValueError:
            continue
        value = value if value.tzinfo else value.replace(tzinfo=UTC)
        if value <= now + timedelta(days=1):
            dates.append(value)
    return max(dates, default=None)


def _timing(platform: str, newest: datetime | None, now: datetime) -> dict[str, Any]:
    slots, source, words = (
        (X_SLOTS, X_TIMES, "Tuesday at 9:00 and Wednesday at 9:00 to 10:00 did best; 18:00 to 23:00 did worst.") if platform == "x"
        else (LINKEDIN_SLOTS, LINKEDIN_TIMES, "Weekdays from 15:00 to 20:00 did best, with Wednesday at 16:00 on top; mornings did worse.")
    )
    fresh = newest is not None and now - newest < timedelta(hours=48)
    label = "Next good slot on this computer's clock"
    if not fresh:
        advice = "This is not breaking news, so you can wait for a good slot."
    elif platform == "x":
        advice, label = "This is fresh news. Post it as soon as you have checked it, also in the evening: on X, being early matters more than the hour. This is judgement.", "If you miss today, the next good slot"
    else:
        advice, slots = "This is fresh news, and LinkedIn keeps showing posts for days. Use the next weekday slot instead of posting at night.", WEEKDAY_SLOTS
    return {"fresh": fresh, "advice": advice, "label": label, "slots": slots, "text": f"{words} Use your readers' time zone.", "why": source}


def _source_line(references: list[dict[str, Any]]) -> str:
    urls = [item["url"] for item in references if item.get("url")]
    return "\n".join([f"Source: {urls[0]}"] if len(urls) == 1 else ["Sources:", *urls]) if urls else ""


def _x(variant: str, posts: list[str], notes: dict[str, str], references: list[dict[str, Any]]) -> list[dict[str, Any]]:
    reply = "\n\n".join(part for part in (notes["first_comment"], _source_line(references)) if part)
    steps = [
        _step("Open X with the first post filled in", "Read it once more in the X window before you press Post.",
              open_url="https://x.com/intent/post?text=" + quote(posts[0]), open_label="Open in X"),
        _step("Add a picture", (notes["image"] or "A screenshot of the table, chart or code the post is about.")
              + " Use your own screenshot or chart, and add alt text."),
    ]
    if variant == "thread":
        steps.append(_step("Add the other posts", "Press the plus button under the first post for each one and paste them in order. Then post them all at once."))
    steps += [
        _step("Reply to yourself with the source", "Keep the link out of the post itself. Link posts from accounts without Premium had a median engagement of zero in this data.",
              copy=reply, why=X_LINKS),
        _step("Leave hashtags out", "Posts without hashtags did 7.5% better than the same accounts' other posts, and posts with one or more did 4 to 5% worse. "
              "The accounts measured mostly had over 1,000 followers. The product name in the text is what people search for.", why=X_TAGS),
        _step("Answer replies while you are online", "In X's published code a predicted reply counts about seven times as much as a like, a follow about six times. "
              "Reports and \"not interested\" count heavily against a post, so skip bait.", why=X_CODE),
        _step("Reply to others on the same story", "Find two or three people discussing this news and add one useful detail from your post. "
              "A new account has few followers to show a post to. This is judgement, not measured."),
    ]
    return steps


def _linkedin(text: str, notes: dict[str, str], references: list[dict[str, Any]]) -> list[dict[str, Any]]:
    comment = "\n\n".join(part for part in (notes["first_comment"], _source_line(references)) if part)
    tags = sum(word.startswith("#") for word in text.split())
    return [
        _step("Start a post and paste the text", "Check that the first two lines make sense alone: readers see only those until they press \"more\".",
              copy=text, open_url="https://www.linkedin.com/feed/", open_label="Open LinkedIn"),
        _step("Add a picture or a short PDF", (notes["image"] or "A screenshot of the table, chart or code the post is about.")
              + " If you have ten more minutes, make three to five slides and upload them as a PDF: documents got about three times the engagement of images in this data.",
              why=LINKEDIN_FORMATS),
        _step("Post it, then add the source as the first comment", "Studies disagree on whether a link in the post costs reach. A comment avoids the question and still credits the source.", copy=comment),
        _step("Answer every real comment", "Posts whose authors replied got about 30% more engagement. LinkedIn also says it looks at how long people read.", why=LINKEDIN_FORMATS),
        _step("Check the hashtags", f"This post has {tags or 'no'} hashtag{'' if tags == 1 else 's'}. Use three to five: one or two broad ones, then specific ones. "
              "They tell LinkedIn what the post is about. Posts with three to five had a higher engagement rate but fewer views, and that data does not account for audience size.", why=LINKEDIN_TAGS),
        _step("Keep a steady pace", "Aim for one post each weekday and at least two a week. The same accounts got more views per post in weeks when they posted more often.", why=LINKEDIN_PACE),
    ]


def _medium(title: str, notes: dict[str, str], canonical: str | None) -> list[dict[str, Any]]:
    topics = notes["topics"] or "Artificial Intelligence, Machine Learning, Software Engineering, Programming, Technology"
    steps = [
        _step("Rewrite the opening and one section in your own words", "Medium does not give its widest distribution, Boost, to AI-generated stories. "
              "Your own experience and judgement are what make a story eligible, and what readers follow you for.", why=MEDIUM_AI),
        _step("Create the story", "Copy the title into the title field, then the body. Check headings, lists and code after pasting. Medium has no tables, so rows appear as lists here.",
              copy=title, open_url="https://medium.com/new-story", open_label="Open Medium"),
        _step("Keep the AI note near the top", "Medium asks for it within the first two paragraphs. Without it the story reaches only your own followers. "
              "AI-generated stories cannot go behind the paywall.", why=MEDIUM_AI),
        _step("Add a cover picture", (notes["image"] or "A chart or diagram that shows the main finding.") + " Give it a caption and alt text."),
        _step("Add up to five topics", "Topics decide which readers can find the story. Use two broad ones for reach and three specific ones for the right readers.", copy=topics, why=MEDIUM_TOPICS),
        _step("Offer it to a publication", "In the publish window you can add the story to a publication that covers AI engineering. "
              "It brings readers a new account does not have. This is judgement, not measured."),
        _step("Share it on LinkedIn and X", "Use the posts from this draft and put the Medium link in the first comment or reply. "
              "Do it the same day while the story is news. Otherwise a day or two later is fine."),
    ]
    if canonical:
        steps.insert(2, _step("Set the original address", "Under the story's advanced settings, set this canonical link so search engines credit your own site.", copy=canonical))
    return steps


def build_guide(package: dict[str, Any], variants: dict[str, Any], notes: dict[str, str], *,
                credits: list[dict[str, Any]] | None = None, now: datetime | None = None) -> dict[str, Any]:
    """Return the platforms this draft was written for, each with text, timing and steps."""
    now = now or datetime.now(UTC)
    references = package["references"]
    newest = _published(references, now)
    credits = references[:1] if credits is None else credits
    platforms: dict[str, Any] = {}
    if "linkedin" in package["destinations"] and variants["linkedin"]:
        text = variants["linkedin"]
        platforms["linkedin"] = {"timing": _timing("linkedin", newest, now), "variants": [
            {"id": "post", "label": "Post", "posts": [text], "steps": _linkedin(text, notes, credits)}]}
    choices = [("single", "Single post", [variants["x_post"]] if variants["x_post"] else []), ("thread", "Thread", variants["x_thread"])]
    listed = [{"id": name, "label": label, "posts": posts, "steps": _x(name, posts, notes, credits)}
              for name, label, posts in choices if posts]
    if "x" in package["destinations"] and listed:
        platforms["x"] = {"timing": _timing("x", newest, now), "variants": listed,
                          "choice": "Post one of these, not both. The single post is quicker to read; choose the thread when the details are the story." if len(listed) > 1 else ""}
    if "medium" in package["destinations"]:
        platforms["medium"] = {"timing": None, "variants": [{"id": "story", "label": "Story", "posts": [], "steps": _medium(package["title"], notes, package["canonical_url"])}]}
    return {"platforms": platforms, "checked": CHECKED}
