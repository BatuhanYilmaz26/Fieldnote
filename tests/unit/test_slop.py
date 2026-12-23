"""Wording checks: catch template writing without flagging ordinary prose."""

import pytest

from fieldnote.services.slop import find_slop


def codes(text, **options):
    return {finding.code for finding in find_slop(text, **options)}


@pytest.mark.parametrize("text,code", [
    ("In today's rapidly evolving landscape, retrieval matters.", "canned_opening"),
    ("This release is a game-changer for agents.", "hype"),
    ("We delve into how the cache works.", "ai_vocabulary"),
    ("It's worth noting that latency rose.", "filler"),
    ("The benchmark uses 40 tasks. Thoughts?", "engagement_bait"),
    ("It's not a faster model. It's a cheaper habit.", "contrast_formula"),
    ("🚀 Faster\n\n💡 Smarter\n\n✅ Cheaper", "emoji_formatting"),
    ("Notes on caching. #AI #LLM #MachineLearning #Tech #Data #Code", "hashtag_pile"),
])
def test_common_template_habits_are_found(text, code):
    assert code in codes(text)


def test_plain_specific_writing_is_left_alone():
    text = (
        "I ran the same 40 support tickets through both models last week. The cheaper one wrote three times as many tokens.\n\n"
        "So the bill came out almost equal. If you only compare the price per million tokens, you will miss this.\n\n"
        "Count what one finished ticket costs instead. That number changed which model we kept."
    )
    assert codes(text) == set()


def test_code_quotes_and_source_markers_are_not_judged():
    assert codes("```text\nThis is a game-changer\n```\n\n> We delve deeper.\n\nThe cache stores keys. [@leverage]") == set()


def test_author_phrases_match_whole_words_in_any_language():
    assert "author_banned" in codes("Bu gerçekten harika bir araç.", language="tr", banned=["harika"])
    assert codes("The artist painted.", banned=["art"]) == set()


def test_english_phrase_rules_do_not_run_on_other_languages():
    assert codes("Das ist revolutionary, sagt das Team.", language="de") == set()


def test_dashes_are_counted_against_length():
    assert "dash_overuse" in codes("One thing — two things — three things.")
    assert "dash_overuse" not in codes("One thing — two things. " + "The cache keeps the key for an hour. " * 60)


def test_label_leads_are_named_but_ordinary_colons_are_not():
    assert "label_lead" in {item.code for item in find_slop("Fact one.\n\nLimit: this is a single benchmark.")}
    assert "label_lead" not in {item.code for item in find_slop("Set the limit: 512 tokens. The price is simple: free.")}
