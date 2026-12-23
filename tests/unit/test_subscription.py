"""Subscription writers: no tools, no Fieldnote secrets, clear failures."""

import asyncio
import json
import sys
from pathlib import Path

import pytest

from fieldnote.domain.outputs import SocialOutput
from fieldnote.providers import subscription
from fieldnote.providers.base import ProviderError
from fieldnote.providers.subscription import (
    AgentGateway,
    SubscriptionGateway,
    child_environment,
    find_program,
)
from fieldnote.settings import Settings

MESSAGES = [{"role": "system", "content": "Write posts."}, {"role": "user", "content": '{"brief": "caches"}'}]
ANSWER = {"title": "Caches", "linkedin": "Post.", "x_post": "", "x_thread": []}


def fake(monkeypatch, *, code=0, out="", err="", answer=None):
    seen = {}

    async def run(command, prompt, folder, timeout):
        seen.update(command=command, prompt=prompt)
        if "--system-prompt-file" in command:
            seen["rules"] = Path(command[command.index("--system-prompt-file") + 1]).read_text(encoding="utf-8")
        if answer is not None:
            Path(command[command.index("-o") + 1]).write_text(json.dumps(answer), encoding="utf-8")
        return code, out, err

    monkeypatch.setattr(subscription, "_run", run)
    return seen


async def test_codex_runs_without_tools_or_user_configuration(monkeypatch):
    usage = json.dumps({"type": "turn.completed", "usage": {"input_tokens": 90, "output_tokens": 10}})
    seen = fake(monkeypatch, out=usage, answer=ANSWER)
    result = await SubscriptionGateway("codex", "codex", model="some-model").generate(SocialOutput, MESSAGES, "social:0")
    assert result.data.linkedin == "Post." and result.usage == {"prompt_tokens": 90, "completion_tokens": 10} and result.cost_usd is None
    command = seen["command"]
    assert command[command.index("--sandbox") + 1] == "read-only" and command[command.index("--web-search") + 1] == "disabled"
    assert {"--ignore-user-config", "--ephemeral"} <= set(command)
    assert {command[i + 1] for i, part in enumerate(command) if part == "--disable"} >= {"shell_tool", "apps", "plugins"}
    assert "caches" in seen["prompt"] and not any("caches" in part for part in command)  # Untrusted text is never an argument.


async def test_claude_runs_without_tools_and_returns_the_structured_answer(monkeypatch):
    out = json.dumps({"is_error": False, "result": "", "structured_output": ANSWER, "usage": {"input_tokens": 5, "output_tokens": 2}, "modelUsage": {"claude-x": {}}})
    seen = fake(monkeypatch, out=out)
    result = await SubscriptionGateway("claude", "claude").generate(SocialOutput, MESSAGES, "social:0")
    command = seen["command"]
    assert result.resolved_model == "claude-x" and command[command.index("--tools") + 1] == "" and "--strict-mcp-config" in command
    assert seen["rules"] == "Write posts." and "caches" in seen["prompt"]


@pytest.mark.parametrize(("message", "expected", "retryable"), [
    ("You've hit your usage limit. Try again at 2:24 PM.", "subscription_limit_reached", False),
    ("Not logged in · Please run /login", "subscription_signed_out", False),
    ("stream disconnected", "provider_unavailable", True),
])
async def test_program_failures_are_named_without_leaking_their_text(monkeypatch, message, expected, retryable):
    fake(monkeypatch, code=1, out=json.dumps({"type": "turn.failed", "error": {"message": message}}))
    with pytest.raises(ProviderError) as caught:
        await SubscriptionGateway("codex", "codex").generate(SocialOutput, MESSAGES, "social:0")
    assert caught.value.code == expected and caught.value.retryable is retryable and message not in str(caught.value)
    fake(monkeypatch, code=1, out=json.dumps({"is_error": True, "result": message}))
    with pytest.raises(ProviderError) as caught:
        await SubscriptionGateway("claude", "claude").generate(SocialOutput, MESSAGES, "social:0")
    assert caught.value.code == expected


async def test_wrong_shape_is_a_schema_failure(monkeypatch):
    fake(monkeypatch, answer={"linkedin": 4})
    with pytest.raises(ProviderError) as caught:
        await SubscriptionGateway("codex", "codex").generate(SocialOutput, MESSAGES, "social:0")
    assert caught.value.code == "provider_schema_invalid"


async def test_child_process_gets_no_keys_and_stops_at_the_time_limit(monkeypatch, tmp_path):
    for name in ("OPENROUTER_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "DATABASE_URL"):
        monkeypatch.setenv(name, "private")
    assert "private" not in child_environment().values()
    script = "import os,sys; print(sys.stdin.read().upper(), sorted(k for k in os.environ if 'KEY' in k or 'DATABASE' in k))"
    code, out, _ = await subscription._run([sys.executable, "-c", script], "text", str(tmp_path), 30)
    assert code == 0 and out.strip() == "TEXT []"
    with pytest.raises(ProviderError) as caught:
        await subscription._run([sys.executable, "-c", "import time; time.sleep(60)"], "", str(tmp_path), 0.5)
    assert caught.value.code == "provider_timeout"


async def test_agent_answers_through_files_and_can_correct_a_mistake(tmp_path):
    gateway = AgentGateway(tmp_path, timeout=10)
    gateway.poll_seconds = 0.01
    task = asyncio.create_task(gateway.generate(SocialOutput, MESSAGES, "attempt:1:social:0"))
    while not (requests := list(tmp_path.glob("*.request.md"))):
        await asyncio.sleep(0.01)
    text = requests[0].read_text(encoding="utf-8")
    assert "Write posts." in text and '"linkedin"' in text and "caches" in text
    answer = tmp_path / requests[0].name.replace(".request.md", ".answer.json")
    problem = tmp_path / requests[0].name.replace(".request.md", ".problem.txt")
    assert answer.name in text
    answer.write_text('{"title": 5}', encoding="utf-8")
    while not problem.exists():
        await asyncio.sleep(0.01)
    assert "title" in problem.read_text(encoding="utf-8")
    answer.write_text(json.dumps(ANSWER), encoding="utf-8")
    assert (await task).data.title == "Caches"
    assert not list(tmp_path.iterdir())


def test_program_from_the_desktop_app_is_found(monkeypatch, tmp_path):
    monkeypatch.setattr(subscription.shutil, "which", lambda name: None)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("APPDATA", raising=False)
    assert find_program("codex") is None
    program = tmp_path / "OpenAI/Codex/bin/abc/codex.exe"
    program.parent.mkdir(parents=True)
    program.touch()
    assert find_program("codex") == str(program)


def test_a_subscription_is_only_for_its_owner_and_needs_no_openrouter_key():
    settings = Settings(_env_file=None, live_mode=True, model_provider="codex", tinyfish_api_key="key")
    assert settings.model_provider == "codex" and settings.openrouter_api_key is None and settings.model_timeout_seconds == 300
    with pytest.raises(ValueError):
        Settings(_env_file=None, model_provider="claude")
    with pytest.raises(ValueError):
        Settings(_env_file=None, live_mode=True, model_provider="claude", tinyfish_api_key="key", auth_mode="oidc", oidc_issuer="https://id.example.com",
                 oidc_client_id="id", session_secret="s" * 32)
