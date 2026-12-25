"""Comprehensive unit tests for the universal chronicle engine."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.build_site import build_site, render_html
from engine.dates import detect_bulk_import_dates, extract_in_text_dates, parse_iso_date, recover_note_date
from engine.digest import run_digest
from engine.inspect_source import inspect_ids
from engine.validate import load_json, project_public, validate_chronicle


class DateRecoveryTests(unittest.TestCase):
    def test_parse_iso_and_natural(self) -> None:
        self.assertEqual(parse_iso_date("2026-08-30T12:37:00Z"), "2026-08-30")
        self.assertEqual(parse_iso_date("August 30, 2026"), "2026-08-30")
        self.assertEqual(parse_iso_date("12 Apr 2025"), "2025-04-12")
        self.assertEqual(parse_iso_date(1700000000), "2023-11-14")
        self.assertIsNone(parse_iso_date("not a date"))

    def test_media_filename_extraction(self) -> None:
        found = extract_in_text_dates("Photo attached: IMG_20250807_051421.jpeg and PXL_2026-03-09.jpg")
        dates = {d for d, _, _ in found}
        self.assertIn("2025-08-07", dates)
        self.assertIn("2026-03-09", dates)

    def test_bulk_spike_quarantine(self) -> None:
        dates = ["2026-05-11"] * 18 + ["2025-04-04", "2025-08-07", "2026-01-12"]
        bulk = detect_bulk_import_dates(dates)
        self.assertEqual(bulk, {"2026-05-11"})

        d1, c1 = recover_note_date("Written on April 4, 2025 about goals.", "Entry.md", "2026-05-11", bulk)
        self.assertEqual(d1, "2025-04-04")
        self.assertEqual(c1, "in-text")

        d2, c2 = recover_note_date("No real date here.", "Entry.md", "2026-05-11", bulk)
        self.assertIsNone(d2)
        self.assertEqual(c2, "quarantined-bulk-date")


class DigestAndInspectTests(unittest.TestCase):
    def test_multi_source_digest_and_inspect(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)

            # 1. Synthetic Claude zip
            claude_zip = td / "claude.zip"
            claude_data = [
                {
                    "uuid": "c-1",
                    "name": "Designing a tiny parser",
                    "summary": "Planned a clean stdlib parser.",
                    "created_at": "2026-03-10T09:00:00Z",
                    "updated_at": "2026-03-10T10:00:00Z",
                    "chat_messages": [
                        {"sender": "human", "text": "Let us design a tiny parser with zero dependencies."},
                        {"sender": "assistant", "text": "Start with a deterministic tokenizer and tests."},
                    ],
                }
            ]
            with zipfile.ZipFile(claude_zip, "w") as zf:
                zf.writestr("conversations.json", json.dumps(claude_data))

            # 2. Synthetic ChatGPT zip (mapping DAG)
            cgpt_zip = td / "chatgpt.zip"
            cgpt_data = [
                {
                    "conversation_id": "g-1",
                    "title": "Caching strategies",
                    "create_time": 1773187200,  # 2026-03-11 UTC
                    "update_time": 1773187200,
                    "current_node": "n2",
                    "mapping": {
                        "n1": {
                            "parent": None,
                            "message": {
                                "author": {"role": "user"},
                                "content": {"parts": ["How should I cache static builds?"]},
                            },
                        },
                        "n2": {
                            "parent": "n1",
                            "message": {
                                "author": {"role": "assistant"},
                                "content": {"parts": ["Use content hashes for immutable assets."]},
                            },
                        },
                    },
                }
            ]
            with zipfile.ZipFile(cgpt_zip, "w") as zf:
                zf.writestr("conversations.json", json.dumps(cgpt_data))

            # 3. Synthetic Claude Code jsonl
            cc_dir = td / "claude-code" / "demo-proj"
            cc_dir.mkdir(parents=True)
            (cc_dir / "sess1.jsonl").write_text(
                json.dumps({"timestamp": "2026-03-12T10:00:00Z", "cwd": "/tmp/demo-proj", "message": {"role": "user", "content": "Write unit tests for parser"}}) + "\n"
                + json.dumps({"timestamp": "2026-03-12T10:01:00Z", "cwd": "/tmp/demo-proj", "message": {"role": "assistant", "content": "Adding unittest suite now."}}) + "\n",
                encoding="utf-8",
            )

            # 4. Synthetic Notion nested zip with 15 bogus bulk dates + recovered in-text date
            notes_zip = td / "notion.zip"
            inner_buf = td / "inner.zip"
            with zipfile.ZipFile(inner_buf, "w") as izf:
                for i in range(15):
                    body = f"Created: May 11, 2026\n\n# Note {i}\n"
                    if i == 0:
                        body += "Written March 10, 2026 — started building the tiny parser today.\n"
                    izf.writestr(f"Note {i} {'a'*32}.md", body)
            with zipfile.ZipFile(notes_zip, "w") as zf:
                zf.write(inner_buf, arcname="ExportBlock.zip")

            # 5. Temporary local git repo
            git_ws = td / "ws"
            repo = git_ws / "tiny-parser"
            repo.mkdir(parents=True)
            (repo / "README.md").write_text("# tiny-parser\nZero dependency parser.\n", encoding="utf-8")
            (repo / "parser.py").write_text("print('ok')\n", encoding="utf-8")
            subprocess.check_call(["git", "-C", str(repo), "init", "-q"])
            subprocess.check_call(["git", "-C", str(repo), "config", "user.name", "Test User"])
            subprocess.check_call(["git", "-C", str(repo), "config", "user.email", "test@example.org"])
            subprocess.check_call(["git", "-C", str(repo), "add", "."])
            subprocess.check_call(
                ["git", "-C", str(repo), "commit", "-q", "-m", "init"],
                env={"GIT_AUTHOR_DATE": "2026-03-11T12:00:00Z", "GIT_COMMITTER_DATE": "2026-03-11T12:00:00Z", "PATH": "/usr/bin:/bin"},
            )

            out_dir = td / "out"
            dig_path, idx_path = run_digest(
                claude_paths=[str(claude_zip)],
                chatgpt_paths=[str(cgpt_zip)],
                claude_code_paths=[str(td / "claude-code")],
                notes_paths=[str(notes_zip)],
                git_dirs=[str(git_ws)],
                out_dir=str(out_dir),
            )
            dig = json.loads(dig_path.read_text(encoding="utf-8"))
            self.assertEqual(dig["counts"]["chats_total"], 3)
            self.assertEqual(dig["counts"]["notes_total"], 15)
            self.assertEqual(dig["counts"]["repos_local"], 1)
            self.assertIn("2026-05-11", dig["quarantined_bulk_dates"])
            self.assertTrue(any(n["date"] == "2026-03-10" for n in dig["top_notes"]))
            self.assertGreaterEqual(dig["counts"]["overlap_clusters"], 1)

            # Inspect works on zip, nested zip, and git repo
            txt = inspect_ids(idx_path, ["cl-0001", "cg-0001", "nt-0001", "gt-0001"], max_chars=2000)
            self.assertIn("zero dependencies", txt)
            self.assertIn("content hashes", txt)
            self.assertIn("started building the tiny parser", txt)
            self.assertIn("Zero dependency parser", txt)


class ValidationAndBuildTests(unittest.TestCase):
    def test_demos_validate_and_build_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for slug in ("indie-maker", "researcher"):
                ex = ROOT / "examples" / f"{slug}.chronicle.json"
                data = load_json(str(ex))
                errs, _warns = validate_chronicle(data, check_public=True, strict_privacy=True)
                self.assertEqual(errs, [], f"Errors in {slug}: {errs}")
                written = build_site(ex, mode="both", out_dir=Path(tmp) / slug)
                for ed, fp in written.items():
                    html = fp.read_text(encoding="utf-8")
                    self.assertLess(len(html.encode("utf-8")), 120_000)
                    self.assertNotIn("/*__CHRONICLE_DATA__*/", html)
                    self.assertNotIn("/*__CHRONICLE_META__*/", html)

            # Public indie-maker strips private moment, private quote, private work, private stat, and override
            im_pub = (Path(tmp) / "indie-maker" / "chronicle.public.html").read_text(encoding="utf-8")
            self.assertNotIn("Rough Launch Review & Stepping Back", im_pub)
            self.assertNotIn("Half-finished ambition feels heavier", im_pub)
            self.assertNotIn("Workspace Monolith (Retired)", im_pub)
            self.assertNotIn("Notes digested", im_pub)
            self.assertNotIn("PRIVATE MIRROR", im_pub)
            self.assertNotIn("Preview Public", im_pub)
            self.assertIn("Cutting Scope to One Active Build", im_pub)
            self.assertIn("Extract the Part, Retire the Shell", im_pub)
            self.assertNotIn("Designing Sync Before Writing the Reader", im_pub)

            # Researcher has zero Insights and zero startup/maker hardcoded sections
            res_pub = (Path(tmp) / "researcher" / "chronicle.public.html").read_text(encoding="utf-8")
            self.assertNotIn('"insights":', res_pub)
            self.assertNotIn("Startup", res_pub)
            self.assertNotIn("Scrapyard", res_pub)
            self.assertNotIn("Cookie Jar", res_pub)
            self.assertIn("CiteCheck-1K", res_pub)

    def test_privacy_leak_guard(self) -> None:
        base = load_json(str(ROOT / "examples" / "researcher.chronicle.json"))
        cases = [
            ("email", "Reach me at secret@private-domain.org"),
            ("phone", "Call me on +1 415 555 0199"),
            ("home_path", "Stored in /home/alice/secrets/file.txt"),
            ("token", "Token is ghp_abcdefghijklmnopqrstuvwxyz1234"),
        ]
        for label, bad_text in cases:
            doc = copy.deepcopy(base)
            doc["works"][0]["summary"] = bad_text
            errs, _ = validate_chronicle(doc, check_public=True, strict_privacy=True)
            self.assertTrue(any("Privacy leak" in e for e in errs), f"Failed to catch {label}: {errs}")

    def test_bad_references_caught(self) -> None:
        doc = load_json(str(ROOT / "examples" / "researcher.chronicle.json"))
        doc["moments"][0]["chapter_id"] = "missing-ch"
        doc["moments"][0]["work_ids"].append("missing-work")
        doc["moments"][0]["date"] = "2026-13-40"
        errs, _ = validate_chronicle(doc)
        self.assertGreaterEqual(len(errs), 3)

    def test_zero_personal_data_in_repo(self) -> None:
        forbidden = [
            "vimal",
            "codebyvimal",
            "lampside",
            "vels",
            "quest-tomato",
            "omarchy-focus-gate",
            "bhaskararajapuram",
            "arul-study",
            "vimworks",
            "cookie jar",
            "alchemist",
            "scrapyard",
            "long fires",
            "startup fire",
        ]
        hits: list[str] = []
        for fp in ROOT.rglob("*"):
            if not fp.is_file():
                continue
            if "__pycache__" in fp.parts or ".git" in fp.parts:
                continue
            if fp.name == "test_engine.py":
                continue
            try:
                content = fp.read_text(encoding="utf-8", errors="ignore").lower()
            except Exception:
                continue
            # Allow the repository publishing slug itself in README.md and install.sh
            if fp.name in {"README.md", "install.sh"}:
                content = content.replace("codebyvimal/chronicle", "")
            import re
            for term in forbidden:
                pat = re.compile(r"\b" + re.escape(term) + r"\b", re.IGNORECASE)
                if pat.search(content):
                    hits.append(f"{fp.relative_to(ROOT)} contains '{term}'")
        self.assertEqual(hits, [], f"Personal/hardcoded terms leaked into product repo: {hits}")


if __name__ == "__main__":
    unittest.main()
