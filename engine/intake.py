"""Localhost upload & intake studio server (pure Python stdlib, zero external deps).

Serves templates/intake.html on 127.0.0.1, accepts streamed raw-body file uploads
(no deprecated cgi module), auto-detects Claude/ChatGPT/Claude Code/Notes/GitHub
exports, lets users select local repos and a pixel-art banner scene, runs
engine.digest.run_digest(), writes .intake_manifest.json, and exits cleanly.
"""

from __future__ import annotations

import datetime as _dt
import http.server
import io
import json
import os
import re
import secrets
import subprocess
import threading
import urllib.parse
import webbrowser
import zipfile
from pathlib import Path
from typing import Any

from .digest import run_digest

_TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "templates" / "intake.html"

_VALID_KINDS = {"claude", "chatgpt", "notes", "claude-code", "github-json"}
_VALID_SCENES = {"auto", "desk", "observatory", "greenhouse", "harbor", "ridge", "library", "none"}
_CHUNK_SIZE = 65_536
_MAX_UPLOAD_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB safety guard

BANNER_SCENES: list[dict[str, str]] = [
    {"id": "auto", "label": "Auto", "caption": "Pick the world that fits your work"},
    {"id": "desk", "label": "Workshop", "caption": "Warm lamp, monitor & rain/stars window"},
    {"id": "observatory", "label": "Observatory", "caption": "Domed hill & deep constellation sky"},
    {"id": "greenhouse", "label": "Glasshouse", "caption": "Arched glass, ferns & fireflies"},
    {"id": "harbor", "label": "Harbor", "caption": "Wooden pier, lighthouse & rippling sea"},
    {"id": "ridge", "label": "Alpine Ridge", "caption": "Layered peaks, tent & campfire"},
    {"id": "library", "label": "Reading Room", "caption": "Tall arches, shelves & banker lamps"},
]


def _safe_filename(raw: str) -> str:
    decoded = urllib.parse.unquote(raw or "upload.bin")
    base = Path(decoded.replace("\\", "/")).name
    base = re.sub(r"[^\w.\- ()+]", "_", base).strip(" ._")
    return base[:160] or "upload.bin"


def _peek_json_kind(raw_head: str) -> tuple[str, str] | None:
    if '"chat_messages"' in raw_head or "'chat_messages'" in raw_head:
        return ("claude", "Detected Claude chat_messages export")
    if '"mapping"' in raw_head and ('"create_time"' in raw_head or '"current_node"' in raw_head):
        return ("chatgpt", "Detected ChatGPT mapping DAG export")
    if '"nameWithOwner"' in raw_head or '"stargazerCount"' in raw_head or '"pushedAt"' in raw_head:
        return ("github-json", "Detected GitHub repository JSON")
    return None


def detect_source_kind(path: Path) -> tuple[str, str]:
    """Inspect a file's extension and structure to classify its chronicle source kind."""
    name_low = path.name.lower()
    ext = path.suffix.lower()

    if ext == ".zip":
        try:
            with zipfile.ZipFile(path, "r") as zf:
                names = zf.namelist()
                lower_names = [n.lower() for n in names]
                # Check conversations.json first (Claude / ChatGPT)
                conv_matches = [n for n in names if n.lower().endswith("conversations.json")]
                if conv_matches:
                    conv_name = sorted(conv_matches, key=len)[0]
                    with zf.open(conv_name, "r") as fh:
                        head = fh.read(32_768).decode("utf-8", errors="ignore")
                    guess = _peek_json_kind(head)
                    if guess:
                        return (guess[0], f"{guess[1]} ({Path(conv_name).name} in zip)")
                # Check Claude Code JSONL bundle
                if any(n.endswith(".jsonl") for n in lower_names):
                    count = sum(1 for n in lower_names if n.endswith(".jsonl"))
                    return ("claude-code", f"Zip containing {count} JSONL session file(s)")
                # Check nested zips / Markdown / CSV (Notion / Obsidian)
                md_count = sum(1 for n in lower_names if n.endswith(".md"))
                nested_zips = sum(1 for n in lower_names if n.endswith(".zip"))
                csv_count = sum(1 for n in lower_names if n.endswith(".csv"))
                if nested_zips or md_count or csv_count:
                    parts = []
                    if nested_zips:
                        parts.append(f"{nested_zips} nested zip")
                    if md_count:
                        parts.append(f"{md_count} markdown")
                    if csv_count:
                        parts.append(f"{csv_count} csv")
                    return ("notes", "Notes archive (" + ", ".join(parts) + ")")
                # Fallback by filename hint
                if "claude" in name_low:
                    return ("claude", "Claude archive (filename match)")
                if "chatgpt" in name_low or "openai" in name_low:
                    return ("chatgpt", "ChatGPT archive (filename match)")
                return ("notes", f"Zip archive ({len(names)} file(s)) — verify type")
        except (zipfile.BadZipFile, OSError):
            return ("notes", "Unreadable zip — check archive integrity")

    if ext == ".json":
        try:
            with path.open("r", encoding="utf-8", errors="ignore") as fh:
                head = fh.read(65_536)
            guess = _peek_json_kind(head)
            if guess:
                return guess
        except OSError:
            pass
        if "claude" in name_low:
            return ("claude", "JSON file (Claude filename match)")
        if "chatgpt" in name_low or "openai" in name_low:
            return ("chatgpt", "JSON file (ChatGPT filename match)")
        if "github" in name_low or "repo" in name_low:
            return ("github-json", "JSON file (GitHub filename match)")
        return ("claude", "JSON export — verify type")

    if ext == ".jsonl":
        return ("claude-code", "JSONL coding-agent session log")

    if ext in {".md", ".markdown", ".txt", ".csv"}:
        return ("notes", f"{ext.lstrip('.').upper()} note file")

    return ("notes", "File added — select source type if needed")


def _detect_gh_user() -> str:
    try:
        proc = subprocess.run(
            ["gh", "api", "user", "-q", ".login"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if proc.returncode == 0:
            login = (proc.stdout or "").strip()
            if login and re.match(r"^[A-Za-z0-9-]+$", login):
                return login
    except (FileNotFoundError, subprocess.SubprocessError, OSError):
        pass
    return ""


def _count_shallow_git_repos(folder: Path) -> int:
    count = 0
    try:
        if (folder / ".git").exists():
            return 1
        for entry in folder.iterdir():
            if entry.is_dir() and not entry.name.startswith(".") and (entry / ".git").exists():
                count += 1
                if count >= 200:
                    break
    except OSError:
        pass
    return count


def discover_local_defaults() -> dict[str, Any]:
    """Detect non-sensitive local defaults to pre-fill the intake studio."""
    home = Path.home()
    github_user = _detect_gh_user()
    cc_path = home / ".claude" / "projects"
    cc_info: dict[str, Any] | None = None
    if cc_path.is_dir():
        try:
            sess_count = sum(1 for _ in cc_path.rglob("*.jsonl"))
        except OSError:
            sess_count = 0
        if sess_count > 0:
            cc_info = {"path": str(cc_path), "sessions": sess_count}

    candidates = [
        home / "Code",
        home / "Work",
        home / "Projects",
        home / "projects",
        home / "dev",
        home / "src",
        home / "Repos",
        home / "repos",
    ]
    seen: set[str] = set()
    git_dirs: list[dict[str, Any]] = []
    for cand in candidates:
        if not cand.is_dir():
            continue
        try:
            real = str(cand.resolve())
        except OSError:
            continue
        if real in seen:
            continue
        seen.add(real)
        repo_count = _count_shallow_git_repos(cand)
        if repo_count > 0:
            git_dirs.append({"path": str(cand), "repos": repo_count})

    note_candidates = [
        home / "Documents" / "Obsidian",
        home / "Obsidian",
        home / "Notes",
        home / "notes",
        home / "Documents" / "Notes",
    ]
    note_dirs: list[str] = []
    seen_notes: set[str] = set()
    for nc in note_candidates:
        if not nc.is_dir():
            continue
        try:
            real = str(nc.resolve())
        except OSError:
            continue
        if real in seen_notes:
            continue
        seen_notes.add(real)
        note_dirs.append(str(nc))

    return {
        "github_user": github_user,
        "claude_code": cc_info,
        "git_dirs": git_dirs,
        "note_dirs": note_dirs,
    }


def _safe_embed_json(obj: Any) -> str:
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return (
        raw.replace("</", "<\\/")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _unique_upload_path(upload_dir: Path, filename: str) -> Path:
    dest = upload_dir / filename
    if not dest.exists():
        return dest
    stem = dest.stem
    suffix = dest.suffix
    idx = 2
    while True:
        cand = upload_dir / f"{stem}-{idx}{suffix}"
        if not cand.exists():
            return cand
        idx += 1


class IntakeServer(http.server.ThreadingHTTPServer):
    """Loopback-only HTTP server backing the Chronicle Intake Studio."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        out_dir: str | Path,
        *,
        host: str = "127.0.0.1",
        port: int = 0,
        defaults: dict[str, Any] | None = None,
    ) -> None:
        self.out_dir = Path(out_dir).expanduser().resolve()
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.upload_dir = self.out_dir / "sources" / "uploads"
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.session_token = secrets.token_hex(24)
        self.defaults = defaults if defaults is not None else discover_local_defaults()
        self.files: dict[str, dict[str, Any]] = {}
        self.files_lock = threading.Lock()
        self.seq = 0
        self.result: dict[str, Any] | None = None
        self.status = "waiting"  # waiting | finished | cancelled
        self.done_event = threading.Event()
        super().__init__((host, port), _IntakeHandler)

    def url(self) -> str:
        host, port = self.server_address[:2]
        return f"http://{host}:{port}/"

    def schedule_shutdown(self, delay: float = 0.35) -> None:
        self.done_event.set()
        timer = threading.Timer(delay, self.shutdown)
        timer.daemon = True
        timer.start()


class _IntakeHandler(http.server.BaseHTTPRequestHandler):
    server: IntakeServer

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Keep terminal quiet and clean
        return

    def _send_json(self, code: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _check_token(self) -> bool:
        tok = self.headers.get("X-Chronicle-Token", "")
        if not tok or not secrets.compare_digest(tok, self.server.session_token):
            self._send_json(403, {"ok": False, "error": "Invalid session token."})
            return False
        return True

    def _read_json_body(self) -> dict[str, Any] | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"ok": False, "error": "Invalid Content-Length."})
            return None
        if length < 0 or length > 2 * 1024 * 1024:
            self._send_json(400, {"ok": False, "error": "Payload too large."})
            return None
        raw = self.rfile.read(length) if length else b"{}"
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except Exception:
            self._send_json(400, {"ok": False, "error": "Invalid JSON body."})
            return None
        if not isinstance(parsed, dict):
            self._send_json(400, {"ok": False, "error": "Expected JSON object."})
            return None
        return parsed

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path in {"/", "/index.html"}:
            tpl = _TEMPLATE_PATH.read_text(encoding="utf-8")
            cfg = {
                "token": self.server.session_token,
                "out_dir": str(self.server.out_dir),
                "defaults": self.server.defaults,
                "scenes": BANNER_SCENES,
                "kinds": [
                    {"id": "claude", "label": "Claude"},
                    {"id": "chatgpt", "label": "ChatGPT"},
                    {"id": "notes", "label": "Notes / Notion / Obsidian"},
                    {"id": "claude-code", "label": "Claude Code (.jsonl)"},
                    {"id": "github-json", "label": "GitHub Repos (.json)"},
                ],
            }
            html = tpl.replace("/*__INTAKE_CONFIG__*/", _safe_embed_json(cfg)).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return

        if parsed.path == "/api/state":
            if not self._check_token():
                return
            with self.server.files_lock:
                items = [
                    {k: v for k, v in rec.items() if k != "path"}
                    for rec in self.server.files.values()
                ]
            self._send_json(200, {"ok": True, "files": items, "status": self.server.status})
            return

        self._send_json(404, {"ok": False, "error": "Not found."})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if not self._check_token():
            return

        if parsed.path == "/api/upload":
            self._handle_upload()
            return

        m_kind = re.match(r"^/api/files/([a-z0-9_-]+)/kind$", parsed.path)
        if m_kind:
            self._handle_set_kind(m_kind.group(1))
            return

        if parsed.path == "/api/finish":
            self._handle_finish()
            return

        if parsed.path == "/api/cancel":
            self.server.status = "cancelled"
            self.server.result = {"ok": False, "status": "cancelled"}
            self._send_json(200, {"ok": True, "status": "cancelled"})
            self.server.schedule_shutdown()
            return

        self._send_json(404, {"ok": False, "error": "Not found."})

    def do_DELETE(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if not self._check_token():
            return
        m_del = re.match(r"^/api/files/([a-z0-9_-]+)$", parsed.path)
        if not m_del:
            self._send_json(404, {"ok": False, "error": "Not found."})
            return
        fid = m_del.group(1)
        with self.server.files_lock:
            rec = self.server.files.pop(fid, None)
        if not rec:
            self._send_json(404, {"ok": False, "error": "File not found."})
            return
        try:
            Path(rec["path"]).unlink(missing_ok=True)
        except OSError:
            pass
        self._send_json(200, {"ok": True, "id": fid})

    def _handle_upload(self) -> None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"ok": False, "error": "Invalid Content-Length."})
            return
        if length <= 0:
            self._send_json(400, {"ok": False, "error": "Empty upload."})
            return
        if length > _MAX_UPLOAD_BYTES:
            self._send_json(413, {"ok": False, "error": "File exceeds 2 GiB safety limit."})
            return

        raw_name = self.headers.get("X-Filename", "upload.bin")
        hint = (self.headers.get("X-Source-Hint", "auto") or "auto").strip().lower()
        safe_name = _safe_filename(raw_name)
        dest = _unique_upload_path(self.server.upload_dir, safe_name)

        remaining = length
        written = 0
        try:
            with dest.open("wb") as fh:
                while remaining > 0:
                    chunk = self.rfile.read(min(_CHUNK_SIZE, remaining))
                    if not chunk:
                        break
                    fh.write(chunk)
                    written += len(chunk)
                    remaining -= len(chunk)
        except OSError as exc:
            dest.unlink(missing_ok=True)
            self._send_json(500, {"ok": False, "error": f"Write failed: {exc}"})
            return

        if remaining > 0:
            dest.unlink(missing_ok=True)
            self._send_json(400, {"ok": False, "error": "Upload stream ended early."})
            return

        detected_kind, detail = detect_source_kind(dest)
        kind = hint if hint in _VALID_KINDS else detected_kind

        with self.server.files_lock:
            self.server.seq += 1
            fid = f"f-{self.server.seq:03d}"
            rec = {
                "id": fid,
                "filename": safe_name,
                "stored_name": dest.name,
                "path": str(dest),
                "size": written,
                "kind": kind,
                "detected_kind": detected_kind,
                "detail": detail,
            }
            self.server.files[fid] = rec

        self._send_json(200, {k: v for k, v in rec.items() if k != "path"} | {"ok": True})

    def _handle_set_kind(self, fid: str) -> None:
        payload = self._read_json_body()
        if payload is None:
            return
        kind = str(payload.get("kind", "")).strip().lower()
        if kind not in _VALID_KINDS:
            self._send_json(400, {"ok": False, "error": f"Invalid kind: {kind}"})
            return
        with self.server.files_lock:
            rec = self.server.files.get(fid)
            if not rec:
                self._send_json(404, {"ok": False, "error": "File not found."})
                return
            rec["kind"] = kind
            out = {k: v for k, v in rec.items() if k != "path"}
        self._send_json(200, {"ok": True, "file": out})

    def _handle_finish(self) -> None:
        payload = self._read_json_body()
        if payload is None:
            return

        github_user = str(payload.get("github_user") or "").strip().lstrip("@")
        raw_git_dirs = payload.get("git_dirs") or []
        raw_note_dirs = payload.get("notes_dirs") or []
        include_cc = bool(payload.get("include_claude_code", False))
        banner_scene = str(payload.get("banner_scene") or "auto").strip().lower()
        if banner_scene not in _VALID_SCENES:
            banner_scene = "auto"

        since = str(payload.get("since") or "").strip() or None
        if since and not re.match(r"^\d{4}-\d{2}-\d{2}$", since):
            self._send_json(400, {"ok": False, "error": "since must be YYYY-MM-DD."})
            return

        claude_paths: list[str] = []
        chatgpt_paths: list[str] = []
        claude_code_paths: list[str] = []
        notes_paths: list[str] = []
        github_json: str | None = None
        sources_summary: list[dict[str, Any]] = []

        # Loose single-file notes/jsonl dropped straight into upload dir
        loose_notes_dir = self.server.out_dir / "sources" / "_notes_staged"
        loose_cc_dir = self.server.out_dir / "sources" / "_cc_staged"

        with self.server.files_lock:
            records = list(self.server.files.values())

        for rec in records:
            p = Path(rec["path"])
            kind = rec["kind"]
            sources_summary.append({
                "filename": rec["filename"],
                "kind": kind,
                "size": rec["size"],
            })
            if kind == "claude":
                claude_paths.append(str(p))
            elif kind == "chatgpt":
                chatgpt_paths.append(str(p))
            elif kind == "github-json":
                github_json = str(p)
            elif kind == "claude-code":
                if p.suffix.lower() == ".jsonl":
                    loose_cc_dir.mkdir(parents=True, exist_ok=True)
                    target = loose_cc_dir / p.name
                    if not target.exists():
                        try:
                            os.link(p, target)
                        except OSError:
                            target.write_bytes(p.read_bytes())
                    if str(loose_cc_dir) not in claude_code_paths:
                        claude_code_paths.append(str(loose_cc_dir))
                else:
                    claude_code_paths.append(str(p))
            else:
                if p.suffix.lower() in {".zip"}:
                    notes_paths.append(str(p))
                else:
                    loose_notes_dir.mkdir(parents=True, exist_ok=True)
                    target = loose_notes_dir / p.name
                    if not target.exists():
                        try:
                            os.link(p, target)
                        except OSError:
                            target.write_bytes(p.read_bytes())
                    if str(loose_notes_dir) not in notes_paths:
                        notes_paths.append(str(loose_notes_dir))

        git_dirs: list[str] = []
        for raw_d in raw_git_dirs:
            d_str = str(raw_d).strip()
            if not d_str:
                continue
            dp = Path(d_str).expanduser()
            if dp.is_dir():
                git_dirs.append(str(dp))

        for raw_n in raw_note_dirs:
            n_str = str(raw_n).strip()
            if not n_str:
                continue
            np = Path(n_str).expanduser()
            if np.exists():
                notes_paths.append(str(np))

        if include_cc:
            cc_default = (self.server.defaults.get("claude_code") or {}).get("path")
            if cc_default and Path(cc_default).is_dir():
                claude_code_paths.append(cc_default)

        if not any([claude_paths, chatgpt_paths, claude_code_paths, notes_paths, git_dirs, github_user, github_json]):
            self._send_json(400, {
                "ok": False,
                "error": "Add at least one export file, a local workspace folder, or a GitHub username.",
            })
            return

        try:
            digest_path, index_path = run_digest(
                claude_paths=claude_paths,
                chatgpt_paths=chatgpt_paths,
                claude_code_paths=claude_code_paths,
                notes_paths=notes_paths,
                git_dirs=git_dirs,
                github_user=github_user or None,
                github_json=github_json,
                since=since,
                out_dir=str(self.server.out_dir),
            )
            digest_data = json.loads(digest_path.read_text(encoding="utf-8"))
        except Exception as exc:
            self._send_json(500, {"ok": False, "error": f"Digest failed: {exc}"})
            return

        manifest = {
            "schema_version": "1.0",
            "created_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
            "out_dir": str(self.server.out_dir),
            "digest_path": str(digest_path),
            "index_path": str(index_path),
            "github_user": github_user or None,
            "git_dirs": git_dirs,
            "notes_dirs": [str(Path(x).expanduser()) for x in raw_note_dirs if str(x).strip()],
            "include_claude_code": include_cc,
            "banner_scene": banner_scene,
            "since": since,
            "uploaded_files": sources_summary,
            "counts": digest_data.get("counts", {}),
            "date_span": digest_data.get("date_span", {}),
            "quarantined_bulk_dates": digest_data.get("quarantined_bulk_dates", []),
        }
        manifest_path = self.server.out_dir / ".intake_manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        self.server.status = "finished"
        self.server.result = {
            "ok": True,
            "status": "finished",
            "manifest_path": str(manifest_path),
            "digest_path": str(digest_path),
            "index_path": str(index_path),
            "counts": manifest["counts"],
            "banner_scene": banner_scene,
        }
        self._send_json(200, self.server.result)
        self.server.schedule_shutdown()


def run_intake(
    out_dir: str | Path,
    *,
    port: int = 0,
    open_browser: bool = True,
    timeout: int = 900,
) -> dict[str, Any]:
    """Run the local Chronicle Intake Studio server until submit, cancel, or timeout."""
    srv = IntakeServer(out_dir, port=port)
    url = srv.url()
    print(f"Chronicle Intake Studio running at: {url}", flush=True)
    print(f"Output folder: {srv.out_dir}", flush=True)
    print("Waiting for you to upload sources and click 'Digest Sources & Build Chronicle'...", flush=True)

    if open_browser:
        try:
            webbrowser.open(url, new=2)
        except Exception:
            pass

    thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True)
    thread.start()
    try:
        finished = srv.done_event.wait(timeout=timeout if timeout > 0 else None)
        if not finished:
            srv.status = "timeout"
            srv.result = {"ok": False, "status": "timeout"}
            srv.shutdown()
    except KeyboardInterrupt:
        srv.status = "cancelled"
        srv.result = {"ok": False, "status": "cancelled"}
        srv.shutdown()
    finally:
        thread.join(timeout=3.0)
        srv.server_close()

    return srv.result or {"ok": False, "status": srv.status}
