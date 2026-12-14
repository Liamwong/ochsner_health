"""CLI entry point. Run with: uv run agent (or python -m cli.main)"""

import argparse
from datetime import date

import openai
from rich.console import Console
from rich.markup import escape
from rich.table import Table
from rich.text import Text

from agent.loop import Result, build_system_prompt, get_agent_reply
from agent.session import Session
from agent.config import DEBUG, PROVIDERS, Settings, load_settings, make_client

EXIT_COMMANDS = {"exit", "quit"}

# (usage, description) for /help, in display order
HELP_ENTRIES = [
    ("<message>", "Find a provider or book an appointment. Follow-up messages use the conversation so far."),
    ("/debug", "Toggle debug output: after each reply, show tool calls, flow step changes, time per step and token usage."),
    ("/help", "Show this list."),
    ("exit, quit", "Leave the CLI. Ctrl-D also exits."),
    ("Ctrl-C", "While a reply is loading: cancel that message. At the prompt: exit."),
]

console = Console()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Appointment scheduling assistant in your terminal.")
    parser.add_argument("prompt", nargs="*", help="Run one message and exit, instead of starting a chat")
    parser.add_argument("--provider", choices=list(PROVIDERS), help="Model provider (default: $AGENT_PROVIDER or openai)")
    parser.add_argument("--model", help="Model name (default: $AGENT_MODEL or the provider's default)")
    return parser.parse_args()


def render_result(result: Result) -> None:
    if result.error:
        console.print(f"[bold red]Error:[/bold red] {escape(result.error)}")
    if result.reply:
        console.print(result.reply, markup=False, highlight=False)
    total = result.timings.get("total")
    if total is not None:
        console.print(f"[dim]({total:.2f}s)[/dim]")


def render_debug(result: Result) -> None:
    """Show each tool call with any flow step change it caused, where the turn ended, the time per step and token
    usage, for /debug."""
    for call in result.tool_calls:
        outcome = call["result"]
        status = "ok" if outcome.get("success") else f"error: {outcome.get('error')}"
        console.print(f"[dim]\\[tool] {escape(call['name'])}({escape(str(call['arguments']))}) -> {escape(status)}[/dim]")
        if "transition" in call:
            t = call["transition"]
            console.print(f"[dim]\\[flow] {escape(t['from'])} -> {escape(t['to'])} ({escape(t['reason'])})[/dim]")
    console.print(f"[dim]\\[step] now: {escape(result.position)}[/dim]")
    timings = ", ".join(f"{step} {seconds:.2f}s" for step, seconds in result.timings.items())
    console.print(f"[dim]\\[timings] {timings}[/dim]")
    if result.usage:
        tokens = ", ".join(f"{name} {count}" for name, count in result.usage.items())
        console.print(f"[dim]\\[usage] {tokens}[/dim]")


def render_help() -> None:
    table = Table("Command", "What it does", header_style="bold", show_lines=True)
    for usage, description in HELP_ENTRIES:
        table.add_row(Text(usage, style="cyan"), description)
    console.print(table)


def handle_command(command: str, debug: bool) -> bool:
    """Run a /command. Returns the new debug setting."""
    if command == "/debug":
        debug = not debug
        console.print(f"[dim]Debug {'on' if debug else 'off'}.[/dim]")
    elif command == "/help":
        render_help()
    else:
        console.print(f"[yellow]Unknown command:[/yellow] {escape(command)}")
    return debug


def describe_api_error(error: openai.OpenAIError) -> str:
    """Status code and the server's own message, e.g. '404: Model not found'."""
    if isinstance(error, openai.APIStatusError):
        body = error.body if isinstance(error.body, dict) else {}
        detail = body.get("error", body)
        message = detail.get("message") if isinstance(detail, dict) else None
        return f"{error.status_code}: {message or error.message}"
    return f"{error.__class__.__name__}: {error}"


def answer(client, settings: Settings, text: str, messages: list, session: Session, debug: bool) -> bool:
    """Run one turn. A failed turn is rolled back so the history never holds a half-finished exchange.
    Returns True on success."""
    checkpoint = len(messages)
    messages.append({"role": "user", "content": text})
    failure = None
    try:
        with console.status("Thinking... (Ctrl-C to cancel)"):
            result = get_agent_reply(client, settings.model, messages, session)
    except KeyboardInterrupt:
        failure = "[dim]Cancelled.[/dim]"
    except openai.AuthenticationError as e:
        failure = (
            f"[bold red]Error:[/bold red] {settings.provider} rejected the API key ({escape(describe_api_error(e))}). "
            f"Check that {settings.api_key_env} is set and valid."
        )
    except openai.APIStatusError as e:
        failure = f"[bold red]Error:[/bold red] {settings.provider} returned an error ({escape(describe_api_error(e))})."
    except openai.OpenAIError as e:
        failure = (
            f"[bold red]Error:[/bold red] Could not reach {settings.provider} ({escape(describe_api_error(e))}). "
            "Check your network and try again."
        )
    except Exception as e:
        # Keep the session alive on unexpected bugs; the message helps diagnose them.
        failure = f"[bold red]Unexpected error:[/bold red] {escape(f'{e.__class__.__name__}: {e}')}"

    if failure:
        del messages[checkpoint:]
        console.print(failure)
        return False

    if result.error:
        del messages[checkpoint:]
    render_result(result)
    if debug:
        render_debug(result)
    return result.error is None


def render_handoff_closing(session: Session) -> None:
    """Printed by code after the handoff utterance, so the reference number always comes from the API."""
    console.print(f"[bold]Handoff reference: {escape(session.handoff_id)}. This conversation is now closed.[/bold]")


def main() -> None:
    args = parse_args()
    settings = load_settings(args.provider, args.model)
    client = make_client(settings)
    session = Session()
    messages = [{"role": "system", "content": build_system_prompt(date.today(), session)}]

    if settings.needs_key:
        console.print(
            f"[bold yellow]Warning:[/bold yellow] {settings.api_key_env} is not set; messages will fail until it is."
        )

    if args.prompt:
        ok = answer(client, settings, " ".join(args.prompt), messages, session, DEBUG)
        if session.ended:
            render_handoff_closing(session)
        raise SystemExit(0 if ok or session.ended else 1)

    console.print(f"[bold]Scheduling Assistant[/bold] ({escape(settings.provider)}: {escape(settings.model)}). "
                  "Type /help for commands, 'exit' or 'quit' to leave.")
    debug = DEBUG
    while True:
        try:
            text = console.input("[bold cyan]> [/bold cyan]").strip()
        except (EOFError, KeyboardInterrupt):
            console.print()
            break

        if not text:
            continue
        if text.lower() in EXIT_COMMANDS:
            break
        if text.startswith("/"):
            debug = handle_command(text.lower(), debug)
            continue

        answer(client, settings, text, messages, session, debug)
        if session.ended:
            render_handoff_closing(session)
            break


if __name__ == "__main__":
    main()
