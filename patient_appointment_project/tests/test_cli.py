"""CLI tests: commands and turn rollback in-process, plus startup run as a separate process."""

import os
import subprocess
import sys
from pathlib import Path

import openai
import pytest

from cli import main as cli
from agent.config import Settings, load_settings
from agent.session import Session
from conftest import FakeClient, response

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SETTINGS = Settings(provider="openai", model="m", base_url=None, api_key_env="OPENAI_API_KEY", api_key="k")


def new_messages():
    return [{"role": "system", "content": "prompt"}]


def run_cli(*args, stdin=""):
    env = {**os.environ, "OPENAI_API_KEY": "", "AGENT_PROVIDER": "openai"}  # set even when empty, so a local .env can't override it
    return subprocess.run(
        [sys.executable, "-m", "cli.main", *args],
        input=stdin, capture_output=True, text=True, cwd=PROJECT_ROOT, env=env, timeout=60,
    )


def test_debug_toggles():
    assert cli.handle_command("/debug", debug=False) is True
    assert cli.handle_command("/debug", debug=True) is False


def test_help_covers_every_command():
    """Guards against adding a command to handle_command without documenting it in /help."""
    documented = {usage for usage, _ in cli.HELP_ENTRIES}
    for command in ("/debug", "/help"):
        assert command in documented


def test_successful_turn_is_kept():
    messages = new_messages()

    ok = cli.answer(FakeClient([response("hi")]), SETTINGS, "hello", messages, Session(), debug=False)

    assert ok is True
    assert [m["role"] for m in messages] == ["system", "user", "assistant"]


def test_failed_turn_is_rolled_back():
    messages = new_messages()
    error = openai.OpenAIError("connection dropped")

    ok = cli.answer(FakeClient([error]), SETTINGS, "hello", messages, Session(), debug=False)

    assert ok is False
    assert [m["role"] for m in messages] == ["system"]


def test_unknown_provider_is_rejected():
    with pytest.raises(ValueError, match="Unknown provider"):
        load_settings("nope")


def test_ollama_needs_no_key():
    assert load_settings("ollama").needs_key is False


def test_starts_without_api_key_and_exits_on_quit():
    proc = run_cli(stdin="/help\nquit\n")

    assert proc.returncode == 0
    assert "OPENAI_API_KEY is not set" in proc.stdout
    assert "/debug" in proc.stdout


@pytest.mark.live
def test_live_one_shot():
    """Real model call with the key from the environment: uv run pytest -m live"""
    proc = subprocess.run(
        [sys.executable, "-m", "cli.main", "Say hello in one short sentence."],
        capture_output=True, text=True, cwd=PROJECT_ROOT, timeout=120,
    )

    assert proc.returncode == 0, proc.stdout


def test_conversation_closes_after_handoff(monkeypatch, capsys):
    """After a successful handoff, the CLI shows the utterance and the reference, then stops asking for input."""
    from conftest import tool_call
    from services import handoff as handoff_module

    monkeypatch.setattr(handoff_module.client, "request",
                        lambda *a, **k: {"success": True, "handoffId": "ho_9", "status": "queued"})
    arguments = {"reason": "user_requested", "summary": "Wants a person.", "utterance": "Connecting you with our staff."}
    monkeypatch.setattr(cli, "make_client", lambda settings: FakeClient([response(tool_calls=[tool_call("handoff", arguments)])]))
    monkeypatch.setattr(sys, "argv", ["agent"])
    inputs = iter(["Can I talk to a human?"])
    monkeypatch.setattr(cli.console, "input", lambda prompt: next(inputs))  # a second prompt would raise StopIteration

    cli.main()

    out = capsys.readouterr().out
    assert "Connecting you with our staff." in out and "Handoff reference: ho_9" in out
