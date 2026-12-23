"""Versioned editorial guidance shared by drafting and saved-revision review."""

from __future__ import annotations

from typing import Any

TECHNICAL_V1 = (
    " Write concise, natural, professional technical prose for practitioners."
    " Focus on one angle and explain why it matters, with a concrete example,"
    " practical implication and honest limitation. Explain unfamiliar acronyms."
    " Use short paragraphs and only useful headings; avoid hype, canned openings,"
    " engagement bait, repetitive summaries and unsupported superlatives."
    " Treat author_notes as attributed author input, not verified research."
    " Never invent first-person experience, deployments, experiments, benchmarks"
    " or code execution. Label illustrative/unexecuted code as such."
    " Preserve exact model/library versions and dates from the evidence."
    " Distinguish vendor claims, preprints and independent results."
    " State evidence gaps and conflicting/stale claims instead of guessing."
    " Make the title specific to the named technology and the article's actual useful insight."
    " Promise only what the evidence and body deliver; no invented numbers, novelty or clickbait."
    " Answer the reader's main question early, naturally, with enough context to stand alone."
    " Use lists, a compact comparison table or a fenced code example only when they clarify the idea."
    " Put citations close to factual claims and retain limitations beside the claims they qualify."
    " Add original analysis from supplied observations, never fabricated experience."
    " There is no required SEO word count or special AEO/GEO writing formula."
)

# Applies to all generated prose. services/slop.py checks the same habits.
HOUSE_STYLE = (
    " Style rules: Write like one knowledgeable engineer talking to another."
    " Prefer a specific number, name, version, command or failure mode over an adjective."
    " Say what the thing is. Do not set up a contrast such as \"it's not X, it's Y\"."
    " Vary sentence length. Use contractions where they sound natural."
    " Use full stops and commas, not long dashes. No emoji, no hashtags inside sentences,"
    " no bold lead-ins on every bullet, no rhetorical question answered in the next sentence,"
    " no lists of three for rhythm and no closing paragraph that repeats the piece."
    " Never use: delve, leverage, seamless, robust, tapestry, testament, pivotal, underscore, landscape,"
    " realm, unlock, supercharge, game-changer, revolutionary, cutting-edge, moreover, furthermore,"
    " \"in today's world\", \"let's dive in\", \"it's worth noting\", \"here's the thing\"."
    " Use figures as the evidence gives them. Calculate a new one only if the reader needs it, show from which figures"
    " it comes, and check the units and the size of the result."
    " Take a position where author_notes or the angle give you one, and say what would change your mind."
    " If you do not know something the reader will ask, say so plainly."
)

REVISION_RULE = (
    " If previous_draft is present, return it with each issue fixed in the sentence it is about, and leave the other sentences alone."
    " Prefer deleting or correcting a claim over adding a caveat to it. The reader never sees the review: do not answer it, "
    "mention evidence, attribution or verification, or add sentences that only defend the text."
)

SOCIAL_V1 = (
    " Write posts that stand on their own in a feed. The first line must carry the actual news or finding"
    " with a concrete detail, because it is all most people see. No teaser that hides the point."
    " Then give what changed, why a practitioner should care and one limit, trade-off or open question."
    " Use author_notes as the author's opinion and build the post around it. If there is no author opinion,"
    " stay factual instead of inventing one. Never write as if the author tested or built something unless author_notes say so."
    " Attribute vendor claims to the vendor in a few words. Work the limit into a sentence instead of a label such as \"Limit:\" or \"Why it matters:\". End when the point is made, without asking for likes, follows or comments."
    " LinkedIn: 90 to 220 words, short paragraphs separated by blank lines, then three to five hashtags on the last line:"
    " one or two broad ones such as #AI or #MachineLearning, then specific ones for the subject."
    " X post: one post of at most 260 characters that works without a thread. No hashtags on X: write the full product name, which people search for."
    " X thread: three to six posts, each at most 260 characters and each making one complete point. Every post is its own list item."
    " Do not number the posts. Put source markers such as [@source_id] after factual sentences;"
    " they are removed before publishing and do not count towards length. Do not write URLs."
    " Also help the author post it. image_idea: one sentence naming the exact table, chart, screenshot or small diagram that would show the main point,"
    " and where to get it. first_comment: one or two sentences with a useful detail that did not fit, to go above the source link."
    " topics: five Medium topics separated by commas, two broad ones such as Artificial Intelligence and three specific ones. These three need no source markers."
)

VOICE_FIELDS = ("about", "opinions", "avoid", "samples")


def editorial_instruction(profile: str) -> str:
    return TECHNICAL_V1 if profile == "technical-v1" else ""


def voice_context(voice: dict[str, Any] | None) -> dict[str, Any]:
    """Prompt section for a saved author voice; empty when nothing was saved."""
    kept = {key: voice[key] for key in VOICE_FIELDS if voice.get(key)} if voice else {}
    return {"author_voice": kept} if kept else {}


VOICE_INSTRUCTION = (
    " author_voice describes the person this is published under. Match the sentence length, vocabulary,"
    " directness and humour of its samples. Hold its opinions where they are relevant. Never use a phrase listed in avoid."
    " Do not copy sentences or facts out of the samples, and do not mention the author's background unless it helps the reader."
)
