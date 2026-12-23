"""Where the radar looks, how often, and how much each source is trusted.

Feeds are fixed HTTPS endpoints checked by hand on 2026-12-23. Authority runs
from 5 (the organisation announcing its own work) to 1 (anyone can post).
Search sources use TinyFish Search and count against its free allowance.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Channel = Literal["official", "research", "news", "community", "social", "code", "fixture"]
Kind = Literal["feed", "hacker_news", "hf_papers", "hf_models", "search"]


@dataclass(frozen=True, slots=True)
class RadarSource:
    id: str
    publisher: str
    channel: Channel
    authority: int
    minutes: int
    url: str = ""
    kind: Kind = "feed"
    needs_ai_topic: bool = False  # The source also covers unrelated subjects.
    query: str = ""
    domains: str = ""
    recency_minutes: int = 1440


def _feed(id: str, publisher: str, channel: Channel, authority: int, minutes: int, url: str, *, filtered: bool = False) -> RadarSource:
    return RadarSource(id, publisher, channel, authority, minutes, url, needs_ai_topic=filtered)


def _releases(repository: str, publisher: str, authority: int = 4) -> RadarSource:
    return RadarSource(f"gh-{repository.split('/')[1].lower()}", publisher, "code", authority, 30,
                       f"https://github.com/{repository}/releases.atom")


def _search(id: str, publisher: str, channel: Channel, authority: int, query: str, *,
            domains: str = "", recency: int = 1440) -> RadarSource:
    return RadarSource(id, publisher, channel, authority, 60, kind="search", needs_ai_topic=True,
                       query=query, domains=domains, recency_minutes=recency)


SOURCES: tuple[RadarSource, ...] = (
    _feed("openai", "OpenAI", "official", 5, 10, "https://openai.com/news/rss.xml"),
    _feed("deepmind", "Google DeepMind", "official", 5, 10, "https://deepmind.google/blog/rss.xml"),
    _feed("google-ai", "Google AI", "official", 5, 15, "https://blog.google/innovation-and-ai/technology/ai/rss/"),
    _feed("mistral", "Mistral AI", "official", 5, 15, "https://mistral.ai/news/rss"),
    _feed("huggingface", "Hugging Face", "official", 4, 15, "https://huggingface.co/blog/feed.xml"),
    _feed("google-research", "Google Research", "official", 5, 30, "https://research.google/blog/rss/"),
    _feed("microsoft-research", "Microsoft Research", "official", 5, 60, "https://www.microsoft.com/en-us/research/feed/", filtered=True),
    _feed("nvidia-dev", "NVIDIA Developer", "official", 4, 30, "https://developer.nvidia.com/blog/feed/", filtered=True),
    _feed("meta-eng", "Engineering at Meta", "official", 4, 60, "https://engineering.fb.com/feed/", filtered=True),
    _feed("aws-ml", "AWS Machine Learning", "official", 3, 60, "https://aws.amazon.com/blogs/machine-learning/feed/", filtered=True),
    _feed("together", "Together AI", "official", 4, 60, "https://www.together.ai/blog/rss.xml", filtered=True),
    _feed("langchain", "LangChain", "official", 4, 60, "https://www.langchain.com/blog/rss.xml"),
    _feed("vllm-blog", "vLLM", "official", 4, 60, "https://vllm.ai/blog/rss.xml"),
    _releases("vllm-project/vllm", "vLLM releases"),
    _releases("ggml-org/llama.cpp", "llama.cpp releases", 2),
    _releases("huggingface/transformers", "Transformers releases"),
    _releases("langchain-ai/langgraph", "LangGraph releases", 3),
    _releases("anthropics/claude-code", "Claude Code releases"),
    _releases("openai/codex", "Codex releases", 3),
    _releases("ollama/ollama", "Ollama releases"),
    _feed("simonwillison", "Simon Willison", "news", 4, 15, "https://simonwillison.net/atom/everything/", filtered=True),
    _feed("interconnects", "Interconnects", "news", 4, 60, "https://www.interconnects.ai/feed"),
    _feed("latent-space", "Latent Space", "news", 4, 60, "https://latent.space/feed"),
    _feed("import-ai", "Import AI", "news", 4, 120, "https://importai.substack.com/feed"),
    _feed("techcrunch-ai", "TechCrunch", "news", 3, 10, "https://techcrunch.com/category/artificial-intelligence/feed/"),
    _feed("verge-ai", "The Verge", "news", 3, 15, "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml"),
    _feed("ars-ai", "Ars Technica", "news", 3, 30, "https://arstechnica.com/ai/feed/"),
    _feed("mit-tr", "MIT Technology Review", "news", 3, 60, "https://www.technologyreview.com/topic/artificial-intelligence/feed"),
    _feed("the-decoder", "The Decoder", "news", 3, 15, "https://the-decoder.com/feed/"),
    _feed("marktechpost", "MarkTechPost", "news", 2, 30, "https://www.marktechpost.com/feed/"),
    RadarSource("hacker-news", "Hacker News", "community", 2, 10, kind="hacker_news", needs_ai_topic=True),
    RadarSource("hf-papers", "Hugging Face Papers", "research", 3, 60, "https://huggingface.co/api/daily_papers", kind="hf_papers"),
    RadarSource("hf-models", "Hugging Face trending", "community", 3, 60,
                "https://huggingface.co/api/models?sort=trendingScore&direction=-1&limit=30", kind="hf_models"),
    _search("s-anthropic", "Anthropic", "official", 5, "Anthropic Claude announcement", domains="anthropic.com,claude.com", recency=10_080),
    _search("s-news-models", "News search", "news", 2, "new AI model release"),
    _search("s-news-agents", "News search", "news", 2, "AI agents LLM developer tools launch"),
    _search("s-x-models", "X", "social", 1, "new LLM model release open weights", domains="x.com"),
    _search("s-x-agents", "X", "social", 1, "introducing AI agents coding model launch", domains="x.com"),
    _search("s-x-research", "X", "social", 1, "new LLM paper benchmark results", domains="x.com"),
    _search("s-linkedin", "LinkedIn", "social", 1, "AI engineering LLM launch announcement", domains="linkedin.com", recency=2880),
)
BY_ID = {source.id: source for source in SOURCES}

# X accounts that speak for an organisation. Everyone else keeps authority 1.
OFFICIAL_HANDLES = frozenset(handle.casefold() for handle in (
    "OpenAI", "OpenAIDevs", "AnthropicAI", "claudeai", "ClaudeDevs", "GoogleDeepMind", "GoogleAI", "GoogleAIStudio", "GeminiApp",
    "MistralAI", "huggingface", "AIatMeta", "xai", "deepseek_ai", "Alibaba_Qwen", "Kimi_Moonshot", "Zai_org",
    "NVIDIAAI", "NVIDIAAIDev", "MSFTResearch", "vllm_project", "ollama", "LangChainAI", "cursor_ai", "perplexity_ai",
    "cohere", "togethercompute", "PrimeIntellect", "Cloudflare", "github",
))
