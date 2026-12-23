"""Find writing habits readers recognise as machine-made.

These are local editorial signals, not an "AI detector": a human can write any
of these phrases, and text without them can still be dull. Phrase checks are
English only. Structure checks apply to every supported language.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SlopFinding:
    code: str
    message: str
    examples: tuple[str, ...] = ()
    rewrite: bool = True  # Worth a correction pass, rather than only a note to the author.

    def as_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "examples": list(self.examples)}


def _any(*phrases: str) -> re.Pattern[str]:
    return re.compile(r"\b(?:" + "|".join(phrases) + r")\b", re.I)


_PHRASES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("canned_opening", "Open with the concrete fact or problem instead of scene-setting.", _any(
        r"in today['’]s (?:\w+[- ]){0,3}(?:world|landscape|era|age|environment)",
        r"in the (?:ever|rapidly|fast)[- ]\w+ (?:\w+ )?(?:world|landscape|field|realm)", r"in an era (?:of|where)",
        r"in this (?:article|post|thread),? (?:we|i)(?:['’]ll| will| shall)?", r"let['’]s (?:dive|delve|explore|unpack|break (?:it|this) down)",
        r"buckle up", r"imagine a world", r"have you ever wondered", r"(?:big|huge|exciting) news", r"stop scrolling",
        r"i['’]m (?:thrilled|excited|proud|humbled) to (?:share|announce)",
    )),
    ("hype", "Replace the hype word with the specific result it stands for.", _any(
        r"game[- ]chang(?:er|ing)", r"revolutioni[sz](?:e|es|ed|ing)", r"revolutionary", r"groundbreaking", r"cutting[- ]edge",
        r"state[- ]of[- ]the[- ]art experience", r"mind[- ]blowing", r"jaw[- ]dropping", r"changes everything", r"next level",
        r"supercharg(?:e|es|ed|ing)", r"unprecedented", r"paradigm shift", r"unlock(?:s|ing)? (?:the|new|its|your) (?:full )?(?:power|potential|possibilities)",
        r"the future of \w+ is here", r"insane(?:ly)?", r"you won['’]t believe",
    )),
    ("ai_vocabulary", "Use the plain word you would say aloud.", _any(
        r"delv(?:e|es|ing)", r"tapestry", r"testament to", r"seamless(?:ly)?", r"leverag(?:e|es|ing)", r"harness(?:es|ing)?",
        r"meticulous(?:ly)?", r"ever[- ]evolving", r"myriad", r"plethora", r"multifaceted", r"pivotal", r"underscor(?:e|es|ing)",
        r"showcas(?:e|es|ing)", r"elevat(?:e|es|ing) your", r"foster(?:s|ing)?", r"navigat(?:e|ing) the (?:complexities|landscape|world)",
        r"holistic", r"synergy", r"treasure trove", r"deep dive", r"at its core", r"in the realm of", r"robust and scalable",
    )),
    ("filler", "Delete the throat-clearing and state the point.", _any(
        r"it['’]s (?:worth|important) (?:noting|to note|mentioning)", r"it is (?:worth|important) (?:noting|to note|mentioning)",
        r"here['’]s the (?:thing|kicker|catch)", r"let that sink in", r"the (?:best part|result)\?", r"at the end of the day",
        r"in conclusion", r"to sum up", r"in summary", r"moreover", r"furthermore", r"needless to say", r"when it comes to",
    )),
    ("label_lead", "Write the point as a sentence instead of announcing it with a label.", re.compile(
        r"^(?:the |my |key |one )?(?:limit(?:ation)?|takeaway|bottom line|catch|caveat|open question|why (?:it|this) matters|tl;?dr)s?:",
        re.I | re.M)),
    ("engagement_bait", "End on the useful point, or ask one question you want answered.", re.compile(
        r"(?:\bwhat do you think\?|\bthoughts\?|\bagree\?|\bdrop (?:a|your) (?:comment|thoughts)\b|\b(?:like|repost|share) (?:and|if you)\b"
        r"|\bfollow (?:me )?for more\b|\bsave this (?:post|for later)\b|\bcomment [\"“”']\w+[\"“”']|\btag someone\b)", re.I)),
)
_CONTRAST = re.compile(
    r"\b(?:it|this|that|they)(?:['’]s|['’]re| is| are)? ?(?:not|isn['’]t|aren['’]t|wasn['’]t) (?:just |only |merely |simply |about )?[^.!?\n]{2,70}"
    r"(?:[.;,—–-]+ ?)(?:it|this|that|they)(?:['’]s|['’]re| is| are)\b"
    r"|\bnot (?:just|only|merely) [^.!?\n]{2,60}(?:,|—|–) ?but\b"
    r"|\bless about [^.!?\n]{2,60}(?:,| and) more about\b", re.I)
_EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")
_HASHTAG = re.compile(r"(?<![\w&/])#[^\W\d_]\w*")
_MARKER = re.compile(r"\s*\[@[A-Za-z][A-Za-z0-9_.:-]{0,79}\]")


def visible_prose(markdown: str) -> str:
    """Text the author is responsible for: no code, quotes, tables or markers."""
    text = re.sub(r"```[\s\S]*?(?:```|\Z)", "", markdown)
    text = re.sub(r"`[^`\n]+`", "", text)
    text = "\n".join(line for line in text.splitlines() if not re.match(r"^\s*[>|]", line))
    return _MARKER.sub("", text)


def find_slop(markdown: str, *, language: str = "en", banned: tuple[str, ...] | list[str] = ()) -> list[SlopFinding]:
    text = visible_prose(markdown)
    body = "\n".join(line for line in text.splitlines() if not re.match(r"^\s*#{1,6}\s", line))
    words = len(body.split())
    findings: list[SlopFinding] = []

    def add(code: str, message: str, examples: list[str] | tuple[str, ...] = (), *, rewrite: bool = True) -> None:
        clean = tuple(dict.fromkeys(re.sub(r"\s+", " ", item).strip()[:120] for item in examples))[:5]
        findings.append(SlopFinding(code, message, clean, rewrite))

    if language == "en":
        for code, message, pattern in _PHRASES:
            if hits := [match[0] for match in pattern.finditer(text)]:
                add(code, message, hits)
        if contrasts := [match[0] for match in _CONTRAST.finditer(body)]:
            # One deliberate contrast is ordinary writing in a long article.
            if len(contrasts) > max(1, words // 500) or words < 300:
                add("contrast_formula", "Say what it is directly instead of \"not X, it's Y\".", contrasts)
    own = [phrase for phrase in banned if phrase.strip() and re.search(rf"(?<!\w){re.escape(phrase.strip())}(?!\w)", text, re.I)]
    if own:
        add("author_banned", "You asked never to use these phrases.", own)
    dashes = len(re.findall(r"—|\s–\s|\s--\s", body))
    if dashes >= 2 and dashes * 150 > words:
        add("dash_overuse", f"{dashes} long dashes in {words} words. Use a full stop or a comma for most of them.")
    emoji_lines = [line.strip() for line in body.splitlines() if _EMOJI.match(re.sub(r"^\s*(?:[-*]\s+)?", "", line))]
    if len(emoji_lines) >= 2 or len(_EMOJI.findall(body)) > 3:
        add("emoji_formatting", "Drop the decorative emoji and emoji bullets.", emoji_lines)
    tags = _HASHTAG.findall(body)
    if len(tags) > 3:
        add("hashtag_pile", "Keep at most three specific hashtags.", tags)
    triads = re.findall(r"(?:^|(?<=[.!?]) )((?:No|Zero|Just|Pure|More|Less|Faster|Better|Cheaper|Smarter) [\w -]{2,24}[.!] ){2,}", body)
    if triads:
        add("staccato_triad", "The clipped \"No X. No Y. Just Z.\" run reads as a template. Write one real sentence.", triads)
    lengths = [len(part.split()) for part in re.split(r"(?<=[.!?])\s+", body) if len(part.split()) > 2]
    if len(lengths) >= 8 and statistics.mean(lengths) > 6 and statistics.pstdev(lengths) / statistics.mean(lengths) < 0.25:
        add("flat_rhythm", "Most sentences are about the same length. Mix short ones with longer ones.", rewrite=False)
    openers = [m[1].casefold() for m in re.finditer(r"(?:^|\n\s*\n)([^\W\d_]+(?:\s+[^\W\d_]+)?)", body)]
    repeated = [item for item in dict.fromkeys(openers) if openers.count(item) >= 4]
    if repeated:
        add("repeated_openings", "Several paragraphs start the same way.", repeated, rewrite=False)
    return findings
