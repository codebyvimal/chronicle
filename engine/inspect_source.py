"""Read-only source inspector driven by .digest_index.json."""

from __future__ import annotations

import io
import json
import subprocess
import zipfile
from pathlib import Path
from typing import Any

from .digest import _extract_chatgpt_thread


def _read_zip_member(archive: str, member: str) -> str:
    parts = member.split("::")
    with zipfile.ZipFile(archive) as zf:
        data = zf.read(parts[0])
        for sub in parts[1:]:
            with zipfile.ZipFile(io.BytesIO(data)) as nzf:
                data = nzf.read(sub)
        return data.decode("utf-8", errors="replace")


def _format_claude_conv(conv: dict[str, Any]) -> str:
    lines: list[str] = []
    if conv.get("summary"):
        lines.append(f"[Summary] {conv['summary']}\n")
    for m in conv.get("chat_messages") or []:
        sender = (m.get("sender") or "unknown").upper()
        txt = m.get("text") or ""
        if not txt and isinstance(m.get("content"), list):
            txt = "\n".join(
                b.get("text", "")
                for b in m["content"]
                if isinstance(b, dict) and b.get("type") == "text"
            )
        if txt.strip():
            lines.append(f"## {sender}\n{txt.strip()}\n")
    return "\n".join(lines)


def _format_chatgpt_conv(conv: dict[str, Any]) -> str:
    return "\n".join(f"## {r.upper()}\n{t.strip()}\n" for r, t in _extract_chatgpt_thread(conv))


def _format_claude_code(path: str) -> str:
    lines: list[str] = []
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            msg = obj.get("message") or {}
            role = (msg.get("role") or obj.get("type") or "").upper()
            if role not in {"USER", "HUMAN", "ASSISTANT"}:
                continue
            content = msg.get("content")
            if isinstance(content, str):
                txt = content
            elif isinstance(content, list):
                txt = "\n".join(
                    b.get("text", "")
                    for b in content
                    if isinstance(b, dict) and b.get("type") == "text"
                )
            else:
                txt = ""
            if txt.strip():
                lines.append(f"## {role}\n{txt.strip()}\n")
    return "\n".join(lines)


def inspect_ids(index_path: str | Path, ids: list[str], max_chars: int = 8000) -> str:
    """Return verbatim excerpts for requested digest IDs."""
    idx_file = Path(index_path).expanduser().resolve()
    index: dict[str, dict[str, Any]] = json.loads(idx_file.read_text(encoding="utf-8"))
    chunks: list[str] = []

    for item_id in ids:
        entry = index.get(item_id)
        if not entry:
            chunks.append(f"=== {item_id}: NOT FOUND ===\n")
            continue
        header = (
            f"=== {item_id} | {entry.get('source', '')} | "
            f"date={entry.get('date') or 'undated'} | {entry.get('title', '')} ==="
        )
        kind = entry.get("kind")
        body = ""
        if kind == "file":
            body = Path(entry["path"]).read_text(encoding="utf-8", errors="replace")
        elif kind == "zip_member":
            body = _read_zip_member(entry["archive"], entry["member"])
        elif kind in {"zip_json", "json_file"}:
            if kind == "zip_json":
                raw = _read_zip_member(entry["archive"], entry["member"])
            else:
                raw = Path(entry["path"]).read_text(encoding="utf-8", errors="replace")
            data = json.loads(raw)
            uid = entry.get("uuid")
            conv = next(
                (
                    c for c in data
                    if isinstance(c, dict)
                    and (c.get("uuid") == uid or c.get("conversation_id") == uid or c.get("id") == uid)
                ),
                None,
            )
            if conv:
                body = _format_chatgpt_conv(conv) if entry.get("source") == "chatgpt" else _format_claude_conv(conv)
            else:
                body = "(Conversation UUID not found in archive)"
        elif kind == "claude_code":
            body = _format_claude_code(entry["path"])
        elif kind == "git_repo":
            rp = Path(entry["path"])
            try:
                log_txt = subprocess.check_output(
                    ["git", "-C", str(rp), "log", "--oneline", "-n", "25"],
                    stderr=subprocess.DEVNULL,
                    text=True,
                )
            except Exception:
                log_txt = ""
            readme = ""
            for rn in ("README.md", "readme.md"):
                if (rp / rn).is_file():
                    readme = (rp / rn).read_text(encoding="utf-8", errors="replace")
                    break
            body = f"[Recent Git Log]\n{log_txt}\n\n[README]\n{readme}"
        elif kind == "github_meta":
            body = json.dumps(entry.get("record") or {}, indent=2, ensure_ascii=False)

        if max_chars > 0 and len(body) > max_chars:
            body = body[:max_chars].rstrip() + f"\n\n... [truncated at {max_chars} chars]"
        chunks.append(f"{header}\n{body}\n")

    return "\n".join(chunks)
