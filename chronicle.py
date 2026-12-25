#!/usr/bin/env python3
"""chronicle — zero-dependency compiler for personal proof-of-work monographs."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine import __version__
from engine.build_site import build_site
from engine.digest import run_digest
from engine.inspect_source import inspect_ids
from engine.intake import run_intake
from engine.validate import load_json, validate_chronicle


def _cmd_intake(args: argparse.Namespace) -> int:
    result = run_intake(
        args.out,
        port=args.port,
        open_browser=not args.no_open,
        timeout=args.timeout,
    )
    status = result.get("status")
    if status == "finished" and result.get("ok"):
        counts = result.get("counts") or {}
        print(f"Manifest written: {result['manifest_path']}")
        print(f"Digest written:   {result['digest_path']}")
        print(
            "Summary: "
            f"{counts.get('chats_total', 0)} chats, "
            f"{counts.get('notes_total', 0)} notes, "
            f"{counts.get('repos_local', 0) + counts.get('repos_github', 0)} repos, "
            f"{counts.get('overlap_clusters', 0)} overlap clusters, "
            f"banner={result.get('banner_scene', 'auto')}"
        )
        return 0
    if status == "cancelled":
        print("Intake cancelled by user.", file=sys.stderr)
        return 2
    print("Intake timed out before submission.", file=sys.stderr)
    return 3


def _cmd_digest(args: argparse.Namespace) -> int:
    digest_path, index_path = run_digest(
        claude_paths=args.claude,
        chatgpt_paths=args.chatgpt,
        claude_code_paths=args.claude_code,
        notes_paths=args.notes,
        git_dirs=args.git_dir,
        github_user=args.github_user,
        github_json=args.github_json,
        since=args.since,
        out_dir=args.out,
    )
    print(f"Digest written: {digest_path} ({digest_path.stat().st_size:,} bytes)")
    print(f"Index written:  {index_path}")
    return 0


def _cmd_inspect(args: argparse.Namespace) -> int:
    print(inspect_ids(args.index, args.ids, max_chars=args.max_chars))
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    data = load_json(args.file)
    errors, warnings = validate_chronicle(
        data,
        check_public=args.public,
        strict_privacy=args.strict or args.public,
    )
    for w in warnings:
        print(f"WARN: {w}", file=sys.stderr)
    if errors:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        print(f"Validation failed with {len(errors)} error(s).", file=sys.stderr)
        return 1
    print(f"OK: {args.file} ({len(warnings)} warning(s))")
    return 0


def _cmd_build(args: argparse.Namespace) -> int:
    written = build_site(
        args.file,
        mode=args.mode,
        out_dir=args.out_dir,
        out_file=args.out,
        strict_privacy=not args.no_strict_privacy,
    )
    for ed, path in written.items():
        print(f"Built {ed:7s}: {path} ({path.stat().st_size:,} bytes)")
    return 0


def _cmd_demo(args: argparse.Namespace) -> int:
    examples_dir = ROOT / "examples"
    out_dir = Path(args.out_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    for ex in sorted(examples_dir.glob("*.chronicle.json")):
        slug = ex.name.replace(".chronicle.json", "")
        sub = out_dir / slug
        written = build_site(ex, mode="both", out_dir=sub)
        for ed, path in written.items():
            print(f"Demo {slug} ({ed}): {path} ({path.stat().st_size:,} bytes)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="chronicle",
        description="Compile AI chats, notes, and work artifacts into a single-file editorial monograph.",
    )
    parser.add_argument("--version", action="version", version=f"chronicle {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_int = sub.add_parser("intake", help="Launch local HTML upload studio to collect exports and digest them.")
    p_int.add_argument("--out", required=True, help="Output directory for uploads, digest.json, and .intake_manifest.json.")
    p_int.add_argument("--port", type=int, default=0, help="Local port (0 picks an available port).")
    p_int.add_argument("--no-open", action="store_true", help="Do not automatically open the browser.")
    p_int.add_argument("--timeout", type=int, default=900, help="Idle timeout in seconds (0 disables timeout).")
    p_int.set_defaults(func=_cmd_intake)

    p_dig = sub.add_parser("digest", help="Deterministically digest raw exports into a compact digest.json.")
    p_dig.add_argument("--claude", action="append", default=[], help="Claude export .zip, conversations.json, or .md folder.")
    p_dig.add_argument("--chatgpt", action="append", default=[], help="ChatGPT export .zip or conversations.json.")
    p_dig.add_argument("--claude-code", action="append", default=[], help="Claude Code local projects folder (~/.claude/projects).")
    p_dig.add_argument("--notes", action="append", default=[], help="Notion/Obsidian .zip or Markdown folder.")
    p_dig.add_argument("--git-dir", action="append", default=[], help="Directory containing local Git repositories.")
    p_dig.add_argument("--github-user", help="GitHub username (uses authenticated gh CLI).")
    p_dig.add_argument("--github-json", help="Pre-exported GitHub repositories JSON file.")
    p_dig.add_argument("--since", help="Only include items updated on/after YYYY-MM-DD.")
    p_dig.add_argument("--out", required=True, help="Output directory for digest.json and .digest_index.json.")
    p_dig.set_defaults(func=_cmd_digest)

    p_ins = sub.add_parser("inspect", help="Read verbatim source excerpts by digest ID.")
    p_ins.add_argument("--index", required=True, help="Path to .digest_index.json.")
    p_ins.add_argument("ids", nargs="+", help="One or more digest IDs (e.g. cl-0012 nt-0004 gt-0003).")
    p_ins.add_argument("--max-chars", type=int, default=8000, help="Maximum characters per item.")
    p_ins.set_defaults(func=_cmd_inspect)

    p_val = sub.add_parser("validate", help="Validate chronicle.json schema, references, and public privacy.")
    p_val.add_argument("file", help="Path to chronicle.json.")
    p_val.add_argument("--public", action="store_true", help="Verify public projection and enforce privacy leak scan.")
    p_val.add_argument("--strict", action="store_true", help="Treat privacy warnings as hard errors.")
    p_val.set_defaults(func=_cmd_validate)

    p_bld = sub.add_parser("build", help="Compile chronicle.json into single-file HTML monograph(s).")
    p_bld.add_argument("file", help="Path to chronicle.json.")
    p_bld.add_argument("--mode", choices=["private", "public", "both"], default="both")
    p_bld.add_argument("--out-dir", help="Output directory (defaults to input file directory).")
    p_bld.add_argument("--out", help="Explicit output path (single-mode builds only).")
    p_bld.add_argument("--no-strict-privacy", action="store_true", help="Downgrade privacy scan matches to warnings.")
    p_bld.set_defaults(func=_cmd_build)

    p_demo = sub.add_parser("demo", help="Compile built-in synthetic neutral demos.")
    p_demo.add_argument("--out-dir", required=True, help="Output directory for compiled demo sites.")
    p_demo.set_defaults(func=_cmd_demo)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
