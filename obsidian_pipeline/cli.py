from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from .config import get_config
from .enhance import enhance
from . import llm, state


def main():
    parser = argparse.ArgumentParser(
        prog="note",
        description="Capture and enhance notes into your Obsidian vault.",
    )
    parser.add_argument("input", nargs="?", help="YouTube URL, web URL, or raw text. Omit to read from stdin.")
    parser.add_argument("--gpt", action="store_true", help="Use OpenAI gpt-4.1-mini")
    parser.add_argument("--ollama", action="store_true", help="Use Ollama (explicit)")
    parser.add_argument("--lmstudio", action="store_true", help="Use LM Studio (explicit)")
    parser.add_argument("--model", help="Override the model for this run (any backend)")
    parser.add_argument("--dry-run", action="store_true", help="Preview note without writing to vault")
    parser.add_argument("-y", "--yes", action="store_true", help="Skip the write confirmation prompt")
    parser.add_argument("--source", choices=["youtube", "url", "text", "file"], help="Force source type")
    parser.add_argument("--folder", help="Override LLM folder choice (must be in taxonomy)")
    parser.add_argument("-v", "--verbose", action="store_true", help="Print LLM prompts and response")
    parser.add_argument("--check-spend", action="store_true", help="Show today's OpenAI spend and exit")
    parser.add_argument("--list-models", action="store_true", help="List models available in LM Studio")
    parser.add_argument("--start-watcher", action="store_true")
    parser.add_argument("--stop-watcher", action="store_true")
    parser.add_argument("--status-watcher", action="store_true")
    parser.add_argument("--logs-watcher", action="store_true")
    parser.add_argument("--check-taxonomy", action="store_true", help="Check taxonomy vs vault style guide for drift")
    parser.add_argument("--lint", action="store_true", help="Scan vault for broken/ambiguous links and orphaned notes")

    args = parser.parse_args()

    # Watcher control commands
    if args.start_watcher:
        subprocess.run(["systemctl", "--user", "start", "obsidian-watcher"])
        return
    if args.stop_watcher:
        subprocess.run(["systemctl", "--user", "stop", "obsidian-watcher"])
        return
    if args.status_watcher:
        subprocess.run(["systemctl", "--user", "status", "obsidian-watcher"])
        return
    if args.logs_watcher:
        subprocess.run(["journalctl", "--user", "-u", "obsidian-watcher", "-f"])
        return

    if args.check_spend:
        _print_spend()
        return

    if args.list_models:
        _list_models()
        return

    if args.check_taxonomy:
        _check_taxonomy()
        return

    if args.lint:
        _run_lint()
        return

    # Determine backend
    config = get_config()
    backend = config.default_backend
    if args.gpt:
        backend = "openai"
    elif args.ollama:
        backend = "ollama"
    elif args.lmstudio:
        backend = "lmstudio"

    forced = args.gpt or args.ollama or args.lmstudio
    backend, fallback_warning = llm.resolve_backend(
        backend, config, force=forced, model_override=args.model,
    )
    if fallback_warning:
        print(f"⚠️  {fallback_warning}", file=sys.stderr)

    # Get raw input
    raw = args.input
    if raw is None:
        if sys.stdin.isatty():
            print("❌ No input provided. Pass text, a URL, or pipe from stdin.", file=sys.stderr)
            sys.exit(1)
        raw = sys.stdin.read().strip()
        if not raw:
            print("❌ Empty input from stdin.", file=sys.stderr)
            sys.exit(1)

    # Status feedback
    source_type = args.source
    if source_type is None:
        from .extractors import detect_source_type
        source_type = detect_source_type(raw)

    if source_type == "youtube":
        print("🎬 Fetching YouTube transcript...")
    elif source_type == "url":
        print("🌐 Fetching article...")
    elif source_type == "file":
        print("📄 Reading file...")
    print("🧠 Enhancing note...")

    # Interactive runs preview the note and confirm before writing.
    interactive = not args.dry_run and not args.yes and sys.stdin.isatty()
    confirm = _make_confirm() if interactive else None

    result = enhance(
        raw_input=raw,
        source_hint=source_type,
        backend=backend,
        dry_run=args.dry_run,
        model_override=args.model,
        confirm=confirm,
    )

    if not result.success:
        print(f"❌ {result.error}", file=sys.stderr)
        sys.exit(1)

    if args.verbose:
        print(f"\n--- System prompt (first 200 chars) ---\n")
        from .prompts import build_system_prompt
        print(build_system_prompt()[:200])

    if args.dry_run:
        print("\n--- DRY RUN: note content ---\n")
        print(result.note_content)
        print(f"\n--- Would write to: {result.note_path} ---")
    elif result.note_path is None:
        print("🚫 Cancelled — note not written.")
    else:
        print(f"✅ Done: {result.note_path}")

    if result.warnings:
        for w in result.warnings:
            print(f"⚠️  {w}", file=sys.stderr)


def _make_confirm():
    """Return a confirm callback that previews the note and asks before writing."""
    def _confirm(note_content: str, note_path) -> bool:
        print("\n--- Note preview ---\n")
        print(note_content)
        print(f"\n--- Will write to: {note_path} ---")
        try:
            resp = input("Write to vault? [y/N] ").strip().lower()
        except EOFError:
            return False
        return resp in ("y", "yes")
    return _confirm


def _list_models():
    import lmstudio as lms

    config = get_config()
    try:
        client = lms.Client(api_host=config.lmstudio.host)
    except Exception as e:
        print(f"Failed to connect to LM Studio at {config.lmstudio.host}: {e}", file=sys.stderr)
        sys.exit(1)

    try:
        downloaded = client.list_downloaded_models()
    except Exception as e:
        print(f"Failed to list models: {e}", file=sys.stderr)
        sys.exit(1)

    if not downloaded:
        print("No models found in LM Studio.")
        return

    current = config.lmstudio.model
    print(f"Models available in LM Studio ({config.lmstudio.host}):\n")
    for model in downloaded:
        marker = " <-- active" if model.path == current else ""
        print(f"  {model.path}{marker}")
    print(f"\nSet default: edit lmstudio.model in ~/.config/obsidian-pipeline/config.yaml")
    print(f"One-time override: note --model <path> ...")


def _print_spend():
    config = get_config()
    data = state.get_todays_spend()
    limit = config.openai.daily_spend_limit_usd
    print(f"OpenAI spend today (UTC): ${data['spend_usd']:.4f} / ${limit:.2f}")
    print(f"Calls: {data['calls']}")
    print(f"Tokens in: {data['tokens_in']}, Tokens out: {data['tokens_out']}")


def _check_taxonomy():
    from .classify import get_folders, get_tags
    import re
    config = get_config()
    style_path = Path.home() / ".local" / "share" / "obsidian-pipeline" / "config" / "vault_style.md"
    if not style_path.exists():
        print("❌ vault_style.md not found")
        return

    style_text = style_path.read_text(encoding="utf-8")
    taxonomy_folders = set(get_folders())

    # Extract folder-like patterns from vault_style.md
    mentioned = set(re.findall(r"`([0-9]+-[A-Z]+[^`]*)`", style_text))
    # A mention is fine if it exactly matches a taxonomy folder OR is a prefix of one
    def _covered(path: str) -> bool:
        path = path.rstrip("/")
        return any(f == path or f.startswith(path + "/") for f in taxonomy_folders)
    drift = {m for m in mentioned if not _covered(m)}
    if drift:
        print("⚠️  Folders mentioned in vault_style.md but not in taxonomy.yaml:")
        for f in sorted(drift):
            print(f"   {f}")
    else:
        print("✅ No taxonomy drift detected.")


def _run_lint():
    from .lint import lint_vault
    config = get_config()
    report = lint_vault(config.vault_path)

    if report.dead_links:
        print(f"❌ {len(report.dead_links)} broken link(s):")
        for link in report.dead_links:
            embed = " (embed)" if link.is_embed else ""
            print(f"   {link.source_path}:{link.line_no} — [[{link.target}]]{embed}")
    else:
        print("✅ No broken links.")

    if report.ambiguous_links:
        print(f"⚠️  {len(report.ambiguous_links)} ambiguous link(s):")
        for link in report.ambiguous_links:
            print(f"   {link.source_path}:{link.line_no} — [[{link.target}]] matches multiple notes")
    else:
        print("✅ No ambiguous links.")

    if report.orphans:
        print(f"⚠️  {len(report.orphans)} orphaned note(s) (no incoming links):")
        for path in report.orphans:
            print(f"   {path}")
    else:
        print("✅ No orphaned notes.")


if __name__ == "__main__":
    main()
