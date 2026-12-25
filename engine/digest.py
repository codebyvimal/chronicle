"""Deterministic streaming source digest engine (pure stdlib).

Supports:
- Claude exports (.zip, conversations.json, or Markdown directory)
- ChatGPT exports (.zip or conversations.json)
- Claude Code local sessions (~/.claude/projects/**/*.jsonl)
- Notes / Notion / Obsidian (.zip with nested zips, or folder of .md / .csv)
- Local Git workspaces (1-2 levels deep)
- GitHub repos (via gh CLI or pre-exported JSON file)
"""

from __future__ import annotations

import collections
import csv
import datetime as _dt
import io
import json
import os
import re
import subprocess
import zipfile
from pathlib import Path
from typing import Any

from .dates import (
    detect_bulk_import_dates,
    extract_metadata_date,
    parse_iso_date,
    recover_note_date,
    strip_frontmatter,
)

_NOTION_ID_RE = re.compile(r"\s+[0-9a-f]{32}(?=\.|$)", re.IGNORECASE)
_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "your", "have", "about",
    "what", "when", "where", "into", "just", "like", "more", "some", "will", "been",
    "they", "their", "them", "then", "than", "make", "made", "using", "how", "why",
    "not", "but", "can", "all", "one", "two", "new", "out", "get", "got", "also",
    "are", "was", "were", "you", "its", "our", "his", "her", "day", "time", "work",
    "life", "help", "need", "want", "idea", "ideas", "plan", "notes", "note", "untitled",
    "project", "build", "building", "app", "file", "code", "data", "page", "list",
    "mode", "chat", "claude", "chatgpt", "notion", "obsidian", "md", "csv", "json",
    "https", "http", "com", "org", "www", "github", "true", "false", "null", "none",
}
_WORD_RE = re.compile(r"[a-z][a-z0-9+#-]{2,24}")

_EXT_LANG = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".kt": "Kotlin",
    ".java": "Java",
    ".rs": "Rust",
    ".go": "Go",
    ".cpp": "C++",
    ".cc": "C++",
    ".c": "C",
    ".h": "C/C++",
    ".hpp": "C++",
    ".cs": "C#",
    ".rb": "Ruby",
    ".swift": "Swift",
    ".sh": "Shell",
    ".qml": "QML",
    ".html": "HTML",
    ".css": "CSS",
    ".sql": "SQL",
    ".ipynb": "Notebook",
}
_SKIP_DIRS = {
    ".git", "node_modules", ".venv", "venv", "dist", "build", "target",
    "__pycache__", ".next", ".gradle", "out", "vendor",
}


def _clean_text(s: str, limit: int = 240) -> str:
    s = re.sub(r"\s+", " ", s or "").strip()
    if len(s) > limit:
        return s[: limit - 1].rstrip() + "…"
    return s


def _clean_notion_title(name: str) -> str:
    base = Path(name).stem
    base = _NOTION_ID_RE.sub("", base).strip()
    return base or Path(name).stem


def _keywords(text: str, limit: int = 8) -> list[str]:
    counts: collections.Counter[str] = collections.Counter()
    for w in _WORD_RE.findall((text or "").lower()):
        if w not in _STOPWORDS and not w.isdigit():
            counts[w] += 1
    return [k for k, _ in counts.most_common(limit)]


def _normalize_git_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    if url.startswith("git@github.com:"):
        slug = url.split("git@github.com:", 1)[1]
        return f"https://github.com/{slug[:-4] if slug.endswith('.git') else slug}"
    if url.startswith("https://github.com/") and url.endswith(".git"):
        return url[:-4]
    if url.startswith("http://") or url.startswith("https://"):
        return url[:-4] if url.endswith(".git") else url
    return ""


def _iter_claude_messages(conv: dict[str, Any]) -> tuple[int, int, str, str]:
    msgs = conv.get("chat_messages") or []
    words = 0
    first_user = ""
    last_user = ""
    for m in msgs:
        text = m.get("text") or ""
        if not text and isinstance(m.get("content"), list):
            parts = []
            for blk in m["content"]:
                if isinstance(blk, dict) and blk.get("type") == "text":
                    parts.append(blk.get("text") or "")
            text = "\n".join(parts)
        words += len(text.split())
        sender = (m.get("sender") or "").lower()
        if sender == "human" and text.strip():
            if not first_user:
                first_user = text
            last_user = text
    return len(msgs), words, first_user, last_user


def _extract_chatgpt_thread(conv: dict[str, Any]) -> list[tuple[str, str]]:
    """Walk ChatGPT's mapping DAG from current_node back to root."""
    mapping = conv.get("mapping") or {}
    if not isinstance(mapping, dict) or not mapping:
        return []
    node_id = conv.get("current_node")
    chain: list[tuple[str, str]] = []
    visited: set[str] = set()
    if node_id and node_id in mapping:
        while node_id and node_id not in visited:
            visited.add(node_id)
            node = mapping.get(node_id) or {}
            msg = node.get("message")
            if isinstance(msg, dict):
                role = ((msg.get("author") or {}).get("role") or "").lower()
                if role in {"user", "assistant"}:
                    content = msg.get("content") or {}
                    parts = content.get("parts") or []
                    text = "\n".join(str(p) for p in parts if isinstance(p, str))
                    if text.strip():
                        chain.append((role, text))
            node_id = node.get("parent")
        chain.reverse()
    else:
        items = []
        for node in mapping.values():
            msg = (node or {}).get("message")
            if isinstance(msg, dict):
                role = ((msg.get("author") or {}).get("role") or "").lower()
                if role in {"user", "assistant"}:
                    parts = (msg.get("content") or {}).get("parts") or []
                    text = "\n".join(str(p) for p in parts if isinstance(p, str))
                    ts = msg.get("create_time") or 0
                    if text.strip():
                        items.append((ts, role, text))
        items.sort(key=lambda x: x[0])
        chain = [(r, t) for _, r, t in items]
    return chain


def _read_json_from_zip_or_path(path: Path, target_name: str = "conversations.json") -> tuple[Any, dict[str, str]]:
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            match = next((n for n in names if Path(n).name == target_name), None)
            if not match:
                match = next((n for n in names if n.lower().endswith(".json")), None)
            if not match:
                raise ValueError(f"No {target_name} found inside {path}")
            return json.loads(zf.read(match).decode("utf-8", errors="replace")), {
                "kind": "zip_json",
                "archive": str(path),
                "member": match,
            }
    return json.loads(path.read_text(encoding="utf-8", errors="replace")), {
        "kind": "json_file",
        "path": str(path),
    }


def _parse_claude_source(
    src: Path,
    since: str | None,
    chats: list[dict[str, Any]],
    index: dict[str, dict[str, Any]],
    counter_start: int,
) -> int:
    idx = counter_start
    if src.is_dir():
        for md in sorted(src.rglob("*.md")):
            raw = md.read_text(encoding="utf-8", errors="replace")
            meta, body = strip_frontmatter(raw)
            d = parse_iso_date(meta.get("date") or meta.get("created")) or parse_iso_date(md.name)
            if since and d and d < since:
                continue
            words = len(body.split())
            msg_count = len(re.findall(r"^#{1,4}\s+(?:Human|User|Assistant|Claude)\b", body, re.M)) or max(1, words // 180)
            title = meta.get("title") or re.sub(r"^\d{4}-\d{2}-\d{2}\s*[-–]\s*", "", md.stem)
            cid = f"cl-{idx:04d}"
            idx += 1
            chats.append({
                "id": cid,
                "source": "claude",
                "date": d,
                "title": _clean_text(title, 120),
                "messages": msg_count,
                "words": words,
                "snippet": _clean_text(body, 220),
                "keywords": _keywords(title + " " + body[:1200]),
            })
            index[cid] = {"kind": "file", "path": str(md), "title": title, "date": d, "source": "claude"}
        return idx

    data, loc = _read_json_from_zip_or_path(src, "conversations.json")
    if not isinstance(data, list):
        return idx
    for conv in data:
        if not isinstance(conv, dict):
            continue
        d = parse_iso_date(conv.get("created_at")) or parse_iso_date(conv.get("updated_at"))
        upd = parse_iso_date(conv.get("updated_at")) or d
        if since and upd and upd < since:
            continue
        title = conv.get("name") or "(Untitled chat)"
        msg_count, words, first_u, last_u = _iter_claude_messages(conv)
        summary = conv.get("summary") or ""
        snippet = _clean_text(summary or first_u or last_u, 220)
        cid = f"cl-{idx:04d}"
        idx += 1
        chats.append({
            "id": cid,
            "source": "claude",
            "date": d,
            "updated": upd,
            "title": _clean_text(title, 120),
            "messages": msg_count,
            "words": words,
            "snippet": snippet,
            "keywords": _keywords(title + " " + summary + " " + first_u[:600]),
        })
        index[cid] = {
            **loc,
            "source": "claude",
            "uuid": conv.get("uuid"),
            "title": title,
            "date": d,
        }
    return idx


def _parse_chatgpt_source(
    src: Path,
    since: str | None,
    chats: list[dict[str, Any]],
    index: dict[str, dict[str, Any]],
    counter_start: int,
) -> int:
    idx = counter_start
    data, loc = _read_json_from_zip_or_path(src, "conversations.json")
    if not isinstance(data, list):
        return idx
    for conv in data:
        if not isinstance(conv, dict):
            continue
        d = parse_iso_date(conv.get("create_time")) or parse_iso_date(conv.get("update_time"))
        upd = parse_iso_date(conv.get("update_time")) or d
        if since and upd and upd < since:
            continue
        title = conv.get("title") or "(Untitled chat)"
        thread = _extract_chatgpt_thread(conv)
        words = sum(len(t.split()) for _, t in thread)
        first_u = next((t for r, t in thread if r == "user"), "")
        cid = f"cg-{idx:04d}"
        idx += 1
        chats.append({
            "id": cid,
            "source": "chatgpt",
            "date": d,
            "updated": upd,
            "title": _clean_text(title, 120),
            "messages": len(thread),
            "words": words,
            "snippet": _clean_text(first_u, 220),
            "keywords": _keywords(title + " " + first_u[:600]),
        })
        index[cid] = {
            **loc,
            "source": "chatgpt",
            "uuid": conv.get("conversation_id") or conv.get("id"),
            "title": title,
            "date": d,
        }
    return idx


def _parse_claude_code_source(
    src: Path,
    since: str | None,
    chats: list[dict[str, Any]],
    index: dict[str, dict[str, Any]],
    counter_start: int,
) -> int:
    idx = counter_start
    if not src.exists():
        return idx
    files = sorted(src.rglob("*.jsonl")) if src.is_dir() else [src]
    for fp in files:
        first_ts = None
        last_ts = None
        cwd_name = fp.parent.name
        user_prompts: list[str] = []
        turns = 0
        words = 0
        try:
            with fp.open("r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    ts = parse_iso_date(obj.get("timestamp"))
                    if ts:
                        if not first_ts or ts < first_ts:
                            first_ts = ts
                        if not last_ts or ts > last_ts:
                            last_ts = ts
                    if obj.get("cwd"):
                        cwd_name = Path(str(obj["cwd"])).name or cwd_name
                    msg = obj.get("message") or {}
                    role = (msg.get("role") or obj.get("type") or "").lower()
                    if role in {"user", "human", "assistant"}:
                        turns += 1
                        content = msg.get("content")
                        txt = ""
                        if isinstance(content, str):
                            txt = content
                        elif isinstance(content, list):
                            txt = " ".join(
                                b.get("text", "")
                                for b in content
                                if isinstance(b, dict) and b.get("type") == "text"
                            )
                        words += len(txt.split())
                        if role in {"user", "human"} and txt.strip() and len(user_prompts) < 3:
                            user_prompts.append(txt.strip())
        except OSError:
            continue
        if since and last_ts and last_ts < since:
            continue
        if not turns:
            continue
        first_p = user_prompts[0] if user_prompts else ""
        title = f"[{cwd_name}] {_clean_text(first_p, 80)}" if first_p else f"[{cwd_name}] session"
        cid = f"cc-{idx:04d}"
        idx += 1
        chats.append({
            "id": cid,
            "source": "claude-code",
            "date": first_ts,
            "updated": last_ts,
            "title": title,
            "messages": turns,
            "words": words,
            "snippet": _clean_text(" / ".join(user_prompts), 220),
            "keywords": _keywords(cwd_name + " " + " ".join(user_prompts)),
        })
        index[cid] = {"kind": "claude_code", "path": str(fp), "title": title, "date": first_ts, "source": "claude-code"}
    return idx


def _collect_note_entries_from_zip(zf: zipfile.ZipFile, archive_path: str, prefix: str = "") -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for name in zf.namelist():
        if name.endswith("/") or "__MACOSX" in name:
            continue
        lower = name.lower()
        if lower.endswith(".zip"):
            try:
                nested_bytes = zf.read(name)
                with zipfile.ZipFile(io.BytesIO(nested_bytes)) as nzf:
                    entries.extend(_collect_note_entries_from_zip(nzf, archive_path, prefix=f"{prefix}{name}::"))
            except zipfile.BadZipFile:
                continue
        elif lower.endswith(".md") or lower.endswith(".csv"):
            try:
                raw = zf.read(name).decode("utf-8", errors="replace")
            except Exception:
                continue
            entries.append({
                "name": name,
                "raw": raw,
                "loc": {"kind": "zip_member", "archive": archive_path, "member": f"{prefix}{name}"},
            })
    return entries


def _parse_notes_source(
    src: Path,
    since: str | None,
    notes: list[dict[str, Any]],
    csv_tables: list[dict[str, Any]],
    index: dict[str, dict[str, Any]],
    counter_start: int,
) -> tuple[int, list[str]]:
    raw_entries: list[dict[str, Any]] = []
    if src.suffix.lower() == ".zip":
        with zipfile.ZipFile(src) as zf:
            raw_entries = _collect_note_entries_from_zip(zf, str(src))
    elif src.is_dir():
        for fp in sorted(src.rglob("*")):
            if not fp.is_file():
                continue
            if any(part in {".obsidian", ".trash", ".git", "node_modules"} for part in fp.parts):
                continue
            if fp.suffix.lower() in {".md", ".csv"}:
                raw = fp.read_text(encoding="utf-8", errors="replace")
                rel = str(fp.relative_to(src))
                raw_entries.append({
                    "name": rel,
                    "raw": raw,
                    "loc": {"kind": "file", "path": str(fp)},
                })

    # Pass 1: collect metadata dates to detect bulk-import spikes
    meta_dates: list[str] = []
    parsed_meta: list[tuple[str | None, dict[str, str], str]] = []
    for e in raw_entries:
        if e["name"].lower().endswith(".csv"):
            parsed_meta.append((None, {}, e["raw"]))
            continue
        fm, body = strip_frontmatter(e["raw"])
        md = parse_iso_date(fm.get("created") or fm.get("date"))
        if not md:
            md, _ = extract_metadata_date(body)
        if md:
            meta_dates.append(md)
        parsed_meta.append((md, fm, body))

    bulk_dates = detect_bulk_import_dates(meta_dates)
    idx = counter_start
    for e, (md, fm, body) in zip(raw_entries, parsed_meta):
        name = e["name"]
        if name.lower().endswith(".csv"):
            try:
                reader = list(csv.reader(io.StringIO(e["raw"])))
                if reader:
                    csv_tables.append({
                        "title": _clean_notion_title(name),
                        "path": name,
                        "rows": max(0, len(reader) - 1),
                        "columns": reader[0][:12],
                    })
            except Exception:
                pass
            continue

        rec_date, conf = recover_note_date(e["raw"], name, md, bulk_dates)
        if since and rec_date and rec_date < since:
            continue
        title = fm.get("title") or _clean_notion_title(name)
        headings = re.findall(r"^#{1,3}\s+(.+)$", body, re.M)[:6]
        words = len(body.split())
        snippet = _clean_text(re.sub(r"^#+\s.*$", "", body, flags=re.M), 220)
        nid = f"nt-{idx:04d}"
        idx += 1
        notes.append({
            "id": nid,
            "date": rec_date,
            "date_confidence": conf,
            "title": _clean_text(title, 120),
            "path": name,
            "words": words,
            "headings": [_clean_text(h, 80) for h in headings],
            "snippet": snippet,
            "keywords": _keywords(title + " " + body[:1200]),
        })
        index[nid] = {**e["loc"], "source": "notes", "title": title, "date": rec_date}

    return idx, sorted(bulk_dates)


def _git_cmd(repo: Path, args: list[str]) -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(repo), *args],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=10,
        ).strip()
    except Exception:
        return ""


def _top_languages(repo: Path) -> list[str]:
    counts: collections.Counter[str] = collections.Counter()
    seen = 0
    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS and not d.startswith(".")]
        for fn in files:
            lang = _EXT_LANG.get(Path(fn).suffix.lower())
            if lang:
                counts[lang] += 1
            seen += 1
            if seen > 1500:
                break
        if seen > 1500:
            break
    return [lang for lang, _ in counts.most_common(3)]


def _parse_git_dir(
    git_dir: Path,
    since: str | None,
    repos: list[dict[str, Any]],
    index: dict[str, dict[str, Any]],
    counter_start: int,
) -> int:
    if not git_dir.is_dir():
        return counter_start
    candidates: list[Path] = []
    for child in sorted(git_dir.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        if (child / ".git").exists():
            candidates.append(child)
        else:
            for sub in sorted(child.iterdir()):
                if sub.is_dir() and not sub.name.startswith(".") and (sub / ".git").exists():
                    candidates.append(sub)

    idx = counter_start
    for repo in candidates:
        last_d = parse_iso_date(_git_cmd(repo, ["log", "-n", "1", "--format=%cs"]))
        first_d = parse_iso_date(_git_cmd(repo, ["log", "--reverse", "--format=%cs", "-n", "1"]))
        # Accurate first date via full short log tail
        all_dates = _git_cmd(repo, ["log", "--format=%cs"])
        if all_dates:
            lines = [ln for ln in all_dates.splitlines() if ln.strip()]
            commit_count = len(lines)
            last_d = lines[0]
            first_d = lines[-1]
        else:
            commit_count = 0
        if since and last_d and last_d < since:
            continue
        remote = _normalize_git_url(_git_cmd(repo, ["remote", "get-url", "origin"]))
        readme_text = ""
        for rname in ("README.md", "readme.md", "README.rst"):
            rp = repo / rname
            if rp.is_file():
                readme_text = rp.read_text(encoding="utf-8", errors="replace")[:2000]
                break
        rid = f"gt-{idx:04d}"
        idx += 1
        langs = _top_languages(repo)
        repos.append({
            "id": rid,
            "source": "git-local",
            "name": repo.name,
            "created": first_d,
            "updated": last_d,
            "commits": commit_count,
            "languages": langs,
            "url": remote,
            "snippet": _clean_text(re.sub(r"[#*`>\[\]]", " ", readme_text), 220),
            "keywords": _keywords(repo.name + " " + " ".join(langs) + " " + readme_text[:800]),
        })
        index[rid] = {
            "kind": "git_repo",
            "path": str(repo),
            "title": repo.name,
            "date": first_d,
            "source": "git-local",
        }
    return idx


def _parse_github_json(
    path: Path,
    since: str | None,
    repos: list[dict[str, Any]],
    index: dict[str, dict[str, Any]],
    counter_start: int,
) -> int:
    data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    if not isinstance(data, list):
        return counter_start
    idx = counter_start
    for r in data:
        if not isinstance(r, dict):
            continue
        created = parse_iso_date(r.get("created") or r.get("createdAt"))
        updated = parse_iso_date(r.get("pushed") or r.get("updated") or r.get("pushedAt") or r.get("updatedAt")) or created
        if since and updated and updated < since:
            continue
        lang = r.get("language")
        if isinstance(lang, dict):
            lang = lang.get("name")
        langs = [lang] if lang else []
        desc = r.get("description") or ""
        url = r.get("url") or r.get("html_url") or ""
        commits = r.get("commit_count")
        if commits is None:
            commits = len(r.get("commits") or [])
        rid = f"gh-{idx:04d}"
        idx += 1
        repos.append({
            "id": rid,
            "source": "github",
            "name": r.get("name") or "",
            "is_private": bool(r.get("is_private") or r.get("isPrivate")),
            "created": created,
            "updated": updated,
            "commits": int(commits or 0),
            "stars": int(r.get("stars") or r.get("stargazerCount") or 0),
            "languages": langs,
            "url": url,
            "snippet": _clean_text(desc, 220),
            "keywords": _keywords((r.get("name") or "") + " " + desc),
        })
        index[rid] = {"kind": "github_meta", "source": "github", "record": r, "title": r.get("name"), "date": created}
    return idx


def _parse_github_user(
    username: str,
    since: str | None,
    repos: list[dict[str, Any]],
    index: dict[str, dict[str, Any]],
    counter_start: int,
) -> int:
    try:
        out = subprocess.check_output(
            [
                "gh", "repo", "list", username,
                "--limit", "200",
                "--json", "name,description,isPrivate,createdAt,pushedAt,updatedAt,primaryLanguage,stargazerCount,url",
            ],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=30,
        )
        raw = json.loads(out)
    except Exception:
        return counter_start
    idx = counter_start
    for r in raw:
        created = parse_iso_date(r.get("createdAt"))
        updated = parse_iso_date(r.get("pushedAt") or r.get("updatedAt")) or created
        if since and updated and updated < since:
            continue
        pl = r.get("primaryLanguage") or {}
        langs = [pl["name"]] if isinstance(pl, dict) and pl.get("name") else []
        desc = r.get("description") or ""
        rid = f"gh-{idx:04d}"
        idx += 1
        repos.append({
            "id": rid,
            "source": "github",
            "name": r.get("name") or "",
            "is_private": bool(r.get("isPrivate")),
            "created": created,
            "updated": updated,
            "commits": 0,
            "stars": int(r.get("stargazerCount") or 0),
            "languages": langs,
            "url": r.get("url") or "",
            "snippet": _clean_text(desc, 220),
            "keywords": _keywords((r.get("name") or "") + " " + desc),
        })
        index[rid] = {"kind": "github_meta", "source": "github", "record": r, "title": r.get("name"), "date": created}
    return idx


def _build_overlap_clusters(
    chats: list[dict[str, Any]],
    notes: list[dict[str, Any]],
    repos: list[dict[str, Any]],
    limit: int = 35,
) -> list[dict[str, Any]]:
    """Find 5-day windows where chats, notes, and/or repos intersect."""
    events: list[tuple[_dt.date, str, dict[str, Any]]] = []
    for c in chats:
        if c.get("date"):
            events.append((_dt.date.fromisoformat(c["date"]), "chat", c))
    for n in notes:
        if n.get("date"):
            events.append((_dt.date.fromisoformat(n["date"]), "note", n))
    for r in repos:
        if r.get("created"):
            events.append((_dt.date.fromisoformat(r["created"]), "repo", r))
    events.sort(key=lambda x: x[0])

    clusters: list[dict[str, Any]] = []
    i = 0
    while i < len(events):
        start_d = events[i][0]
        end_d = start_d + _dt.timedelta(days=5)
        bucket: list[tuple[_dt.date, str, dict[str, Any]]] = []
        j = i
        while j < len(events) and events[j][0] <= end_d:
            bucket.append(events[j])
            j += 1
        kinds = {k for _, k, _ in bucket}
        chat_items = [x for _, k, x in bucket if k == "chat"]
        note_items = [x for _, k, x in bucket if k == "note"]
        repo_items = [x for _, k, x in bucket if k == "repo"]
        if len(kinds) >= 2 and (len(repo_items) >= 1 or len(note_items) >= 1):
            score = (
                len(kinds) * 15
                + len(repo_items) * 10
                + len(note_items) * 5
                + min(len(chat_items), 8) * 3
                + sum(1 for c in chat_items if c.get("messages", 0) >= 20) * 6
            )
            kw_counter: collections.Counter[str] = collections.Counter()
            for _, _, x in bucket:
                for kw in x.get("keywords", []):
                    kw_counter[kw] += 1
            clusters.append({
                "start": bucket[0][0].isoformat(),
                "end": bucket[-1][0].isoformat(),
                "score": score,
                "shared_keywords": [k for k, c in kw_counter.most_common(6) if c >= 2],
                "chats": [{"id": c["id"], "date": c["date"], "title": c["title"], "msgs": c["messages"]} for c in sorted(chat_items, key=lambda z: -z["words"])[:5]],
                "notes": [{"id": n["id"], "date": n["date"], "title": n["title"], "conf": n["date_confidence"]} for n in sorted(note_items, key=lambda z: -z["words"])[:5]],
                "repos": [{"id": r["id"], "date": r["created"], "name": r["name"], "commits": r["commits"]} for r in repo_items[:6]],
            })
            i = j
        else:
            i += 1

    clusters.sort(key=lambda x: -x["score"])
    selected = clusters[:limit]
    selected.sort(key=lambda x: x["start"])
    return selected


def run_digest(
    *,
    claude_paths: list[str] | None = None,
    chatgpt_paths: list[str] | None = None,
    claude_code_paths: list[str] | None = None,
    notes_paths: list[str] | None = None,
    git_dirs: list[str] | None = None,
    github_user: str | None = None,
    github_json: str | None = None,
    since: str | None = None,
    out_dir: str,
) -> tuple[Path, Path]:
    """Run deterministic digest across all supplied sources and write digest.json + .digest_index.json."""
    out = Path(out_dir).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)

    chats: list[dict[str, Any]] = []
    notes: list[dict[str, Any]] = []
    csv_tables: list[dict[str, Any]] = []
    repos: list[dict[str, Any]] = []
    index: dict[str, dict[str, Any]] = {}
    quarantined_dates: set[str] = set()

    cl_i = cg_i = cc_i = nt_i = gt_i = gh_i = 1
    for p in claude_paths or []:
        cl_i = _parse_claude_source(Path(p).expanduser(), since, chats, index, cl_i)
    for p in chatgpt_paths or []:
        cg_i = _parse_chatgpt_source(Path(p).expanduser(), since, chats, index, cg_i)
    for p in claude_code_paths or []:
        cc_i = _parse_claude_code_source(Path(p).expanduser(), since, chats, index, cc_i)
    for p in notes_paths or []:
        nt_i, q = _parse_notes_source(Path(p).expanduser(), since, notes, csv_tables, index, nt_i)
        quarantined_dates.update(q)
    for p in git_dirs or []:
        gt_i = _parse_git_dir(Path(p).expanduser(), since, repos, index, gt_i)
    if github_json:
        gh_i = _parse_github_json(Path(github_json).expanduser(), since, repos, index, gh_i)
    if github_user:
        gh_i = _parse_github_user(github_user, since, repos, index, gh_i)

    # Monthly histogram
    monthly: dict[str, dict[str, int]] = collections.defaultdict(lambda: {"chats": 0, "notes": 0, "repos": 0})
    all_dates: list[str] = []
    for c in chats:
        if c.get("date"):
            monthly[c["date"][:7]]["chats"] += 1
            all_dates.append(c["date"])
    for n in notes:
        if n.get("date"):
            monthly[n["date"][:7]]["notes"] += 1
            all_dates.append(n["date"])
    for r in repos:
        if r.get("created"):
            monthly[r["created"][:7]]["repos"] += 1
            all_dates.append(r["created"])

    top_chats = sorted(chats, key=lambda x: -(x["words"] + x["messages"] * 40))[:65]
    top_chats.sort(key=lambda x: x.get("date") or "9999")

    top_notes = sorted(notes, key=lambda x: (0 if x.get("date") else 1, -x["words"]))[:55]
    top_notes.sort(key=lambda x: x.get("date") or "9999")

    # Compact entries (drop internal keywords from final JSON except overlap clusters)
    def _strip_kw(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out_items = []
        for item in items:
            cp = {k: v for k, v in item.items() if k != "keywords"}
            out_items.append(cp)
        return out_items

    clusters = _build_overlap_clusters(chats, notes, repos, limit=35)
    all_dates.sort()

    digest = {
        "schema_version": "1.0",
        "generated_at": _dt.date.today().isoformat(),
        "since": since,
        "date_span": {
            "earliest": all_dates[0] if all_dates else None,
            "latest": all_dates[-1] if all_dates else None,
        },
        "counts": {
            "chats_total": len(chats),
            "chats_words": sum(c["words"] for c in chats),
            "notes_total": len(notes),
            "notes_dated": sum(1 for n in notes if n.get("date")),
            "notes_words": sum(n["words"] for n in notes),
            "csv_tables": len(csv_tables),
            "repos_local": sum(1 for r in repos if r["source"] == "git-local"),
            "repos_github": sum(1 for r in repos if r["source"] == "github"),
            "overlap_clusters": len(clusters),
        },
        "quarantined_bulk_dates": sorted(quarantined_dates),
        "monthly_activity": dict(sorted(monthly.items())),
        "overlap_clusters": clusters,
        "top_chats": _strip_kw(top_chats),
        "top_notes": _strip_kw(top_notes),
        "csv_tables": csv_tables[:25],
        "repos": _strip_kw(sorted(repos, key=lambda r: (r["source"], r.get("created") or "9999", r["name"]))),
    }

    digest_path = out / "digest.json"
    index_path = out / ".digest_index.json"
    digest_path.write_text(json.dumps(digest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    index_path.write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return digest_path, index_path
