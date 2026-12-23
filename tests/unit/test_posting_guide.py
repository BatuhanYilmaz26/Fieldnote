"""Posting steps follow what the draft contains and never invent a source."""

from datetime import UTC, datetime, timedelta

from fieldnote.domain.models import markdown_hash
from fieldnote.domain.outputs import SocialOutput
from fieldnote.local import brief_for, pick_stories
from fieldnote.services.publishing import finished_posts
from fieldnote.services.social import compose_social, parse_social, posting_notes, without_notes

NOW = datetime.now(UTC)
OUTPUT = SocialOutput(
    title="Cheaper cache reads", linkedin="Cache reads cost less. [@lab]\n\n#llmops", x_post="Cache reads cost less. [@lab]", x_thread=("First.", "Second.", "Third."),
    image_idea="The price table from the release post.", first_comment="Writes still cost more.", topics="AI, LLM")


def article(destinations=("linkedin", "x"), published=NOW, **changes):
    markdown = compose_social(OUTPUT, destinations)
    return {"id": "r1", "markdown": markdown, "content_hash": markdown_hash(markdown), "review_status": "approved", "issues": [], "citation_map": {
        "editable_markdown": markdown, "sources": {"lab": {"id": "lab", "title": "Release", "url": "https://example.com/release", "published_at": published.isoformat()}}}, **changes}


BRIEF = {"topic": "Caches", "format": "social", "destinations": ["linkedin", "x"]}


def test_notes_stay_out_of_every_post():
    text = compose_social(OUTPUT, ("linkedin", "x"))
    parsed = parse_social(text)
    assert parsed["x_thread"] == ["First.", "Second.", "Third."] and "price table" not in without_notes(text)
    assert posting_notes(text) == {"image": "The price table from the release post.", "first_comment": "Writes still cost more.", "topics": "AI, LLM"}
    assert posting_notes("# No notes") == {"image": "", "first_comment": "", "topics": ""}


def test_guide_uses_the_drafts_own_picture_comment_and_source():
    result = finished_posts(article(), BRIEF, None)
    linkedin, x = result["platforms"]["linkedin"]["variants"][0], result["platforms"]["x"]["variants"]
    assert linkedin["posts"] == ["Cache reads cost less.\n\n#llmops"] and any("price table" in step["text"] for step in linkedin["steps"])
    assert any(step["copy"] == "Writes still cost more.\n\nSource: https://example.com/release" for step in linkedin["steps"])
    assert any("1 hashtag." in step["text"] for step in linkedin["steps"])
    assert [variant["id"] for variant in x] == ["single", "thread"] and x[1]["counts"] == [6, 7, 6]
    assert any("plus button" in step["text"] for step in x[1]["steps"]) and not any("plus button" in step["text"] for step in x[0]["steps"])
    assert "medium" not in result["platforms"]
    assert x[0]["steps"][0]["open_url"].startswith("https://x.com/intent/post?text=Cache%20reads")


def test_fresh_news_is_posted_today_and_older_topics_wait():
    fresh = finished_posts(article(), BRIEF, None)["platforms"]["x"]["timing"]
    old = finished_posts(article(published=NOW - timedelta(days=9)), BRIEF, None)["platforms"]["x"]["timing"]
    assert fresh["fresh"] and "as soon as" in fresh["advice"] and not old["fresh"]
    linkedin = finished_posts(article(), BRIEF, None)["platforms"]["linkedin"]["timing"]
    assert [slot["day"] for slot in linkedin["slots"]] == [1, 2, 3, 4, 5]


def test_recording_one_platform_keeps_both_x_choices_but_author_edits_win():
    first = finished_posts(article(), BRIEF, None)
    from fieldnote.domain.publishing import PublicationRequest
    from fieldnote.services.publishing import build_publication
    current = article()
    saved = build_publication(current, PublicationRequest(content_hash=current["content_hash"]), BRIEF)
    assert len(finished_posts(current, BRIEF, saved)["platforms"]["x"]["variants"]) == len(first["platforms"]["x"]["variants"]) == 2
    edited = finished_posts(current, BRIEF, {**saved, "x_posts": ["My words."], "linkedin_text": "My post."})["platforms"]
    assert [variant["posts"] for variant in edited["x"]["variants"]] == [["My words."]] and edited["linkedin"]["variants"][0]["posts"] == ["My post."]


def test_article_guide_covers_medium_with_disclosure_and_topics():
    social = compose_social(OUTPUT, ("linkedin", "x"))
    markdown = "# Cheaper cache reads\n\nThe body says one thing."
    draft = article(markdown=markdown, content_hash=markdown_hash(markdown))
    draft["citation_map"] = {**draft["citation_map"], "editable_markdown": markdown, "social_drafts": social}
    result = finished_posts(draft, {"topic": "Caches", "destinations": ["medium", "linkedin", "x"]}, None)
    steps = result["platforms"]["medium"]["variants"][0]["steps"]
    assert any(step["copy"] == "AI, LLM" for step in steps) and any("Boost" in step["text"] for step in steps)
    assert set(result["platforms"]) == {"linkedin", "x", "medium"}


def test_medium_copy_has_lists_instead_of_tables_and_plain_dates():
    from fieldnote.services.publishing import medium_story
    text = medium_story(
        "| Model | Price | Tokens |\n| --- | --- | ---: |\n| Flash \\| beta | $1.20 | 277K |\n\n"
        "| Cached | Cost |\n| --- | --- |\n| 90% | $1.94 |\n\n"
        "```text\n| a | b |\n| --- | --- |\n```\n\n1. Post (retrieved 2026-12-23T10:20:08.393774+00:00)\n"
    )
    assert "- **Flash | beta**. Price: $1.20; Tokens: 277K" in text
    assert "*Cached: Cost*\n\n- **90%**: $1.94" in text
    assert "| a | b |\n| --- | --- |" in text and "(retrieved 2026-12-23)" in text


def test_the_most_cited_sources_are_credited():
    from fieldnote.services.publishing import _most_cited
    sources = [{"id": name, "url": f"https://example.com/{name}"} for name in ("src_a", "src_b", "src_c")]
    assert [item["id"] for item in _most_cited("One [@src_b]. Two [@src_c] [@src_b].", sources)] == ["src_b", "src_c"]
    assert [item["id"] for item in _most_cited("No markers.", sources)] == ["src_a"]


def story(name, publisher, score, **changes):
    return {"id": name, "title": name, "publisher": publisher, "score": score, "saved": False, "already_drafted": False,
            "draft_urls": [f"https://example.com/{name}"], "published_at": NOW, "first_seen_at": NOW, **changes}


def test_stories_are_picked_by_choice_then_freshness_then_variety():
    stories = [story("a", "Lab", 90), story("b", "Lab", 80), story("c", "Paper", 70), story("old", "News", 99, published_at=NOW - timedelta(days=3)),
               story("mine", "Blog", 10, saved=True), story("done", "X", 95, already_drafted=True), story("social", "Y", 95, draft_urls=[])]
    assert [item["id"] for item in pick_stories(stories, 4)] == ["mine", "a", "c", "old"]
    assert [item["id"] for item in pick_stories(stories, 9)] == ["mine", "a", "c", "old", "b"]
    assert brief_for(stories[0], article=False)["destinations"] == ["linkedin", "x"]
