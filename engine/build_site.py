"""Single-file Editorial Monograph HTML compiler."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from .validate import project_public, validate_chronicle

_TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "templates" / "monograph.html"


def _safe_embed_json(obj: Any) -> str:
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return (
        raw.replace("</", "<\\/")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _noscript_summary(data: dict[str, Any]) -> str:
    profile = data.get("profile") or {}
    lines = [
        f"<noscript><div style='max-width:720px;margin:48px auto;padding:24px;font-family:Georgia,serif;'>",
        f"<h1>{html.escape(profile.get('name', 'Chronicle'))}</h1>",
        f"<p><em>{html.escape(profile.get('tagline', ''))}</em></p>",
        f"<p>JavaScript is required for the interactive timeline. ({len(data.get('moments', []))} moments, {len(data.get('works', []))} works)</p>",
        "</div></noscript>",
    ]
    return "".join(lines)


def render_html(data: dict[str, Any], edition: str) -> str:
    """Compile a validated chronicle dict into a standalone single-file HTML string."""
    if edition not in {"private", "public"}:
        raise ValueError("edition must be 'private' or 'public'")

    template = _TEMPLATE_PATH.read_text(encoding="utf-8")
    payload = project_public(data) if edition == "public" else data
    profile = payload.get("profile") or {}
    name = profile.get("name", "Chronicle")
    tagline = profile.get("tagline", "")
    period = profile.get("period", "")
    default_mode = (payload.get("theme") or {}).get("default_mode", "light")
    accent = (payload.get("theme") or {}).get("accent", "")

    title = f"{name} — Chronicle"
    if edition == "private":
        title = f"{name} — Chronicle (Private Mirror)"
    description = f"{name} ({period}). {tagline}".strip()

    # In public mode, physically remove the private preview switch markup
    if edition == "public":
        switch_html = ""
        edition_badge = '<span class="edition-badge edition-public">PUBLIC EDITION</span>'
    else:
        edition_badge = '<span class="edition-badge edition-private" id="edition-badge">PRIVATE MIRROR</span>'
        switch_html = (
            '<div class="mode-switch" role="group" aria-label="Audit edition preview">'
            '<button type="button" class="mode-btn is-active" data-preview="full" aria-pressed="true">Full Mirror</button>'
            '<button type="button" class="mode-btn" data-preview="public" aria-pressed="false">Preview Public</button>'
            "</div>"
        )

    embedded_meta = {
        "edition": edition,
        "accent": accent,
    }
    banner_cfg = (payload.get("theme") or {}).get("banner")
    if isinstance(banner_cfg, dict):
        embedded_meta["banner"] = banner_cfg
    if edition == "private":
        embedded_meta["private_label"] = "PRIVATE MIRROR"
        embedded_meta["preview_label"] = "PUBLIC PREVIEW"

    out = template
    out = out.replace("/*__DEFAULT_THEME__*/", html.escape(default_mode))
    out = out.replace("<!--__PAGE_TITLE__-->", html.escape(title))
    out = out.replace("<!--__META_DESCRIPTION__-->", html.escape(description, quote=True))
    out = out.replace("<!--__OG_TITLE__-->", html.escape(f"{name} — Chronicle", quote=True))
    out = out.replace("<!--__OG_DESCRIPTION__-->", html.escape(description, quote=True))
    out = out.replace("<!--__EDITION_BADGE__-->", edition_badge)
    out = out.replace("<!--__MODE_SWITCH__-->", switch_html)
    out = out.replace("<!--__NOSCRIPT_SUMMARY__-->", _noscript_summary(payload))
    out = out.replace("/*__CHRONICLE_META__*/", _safe_embed_json(embedded_meta))
    out = out.replace("/*__CHRONICLE_DATA__*/", _safe_embed_json(payload))
    return out


def build_site(
    input_path: str | Path,
    *,
    mode: str = "both",
    out_dir: str | Path | None = None,
    out_file: str | Path | None = None,
    strict_privacy: bool = True,
) -> dict[str, Path]:
    """Validate and build private/public HTML outputs. Returns map of edition -> Path."""
    src = Path(input_path).expanduser().resolve()
    data = json.loads(src.read_text(encoding="utf-8"))
    errors, warnings = validate_chronicle(data, check_public=True, strict_privacy=strict_privacy)
    if errors:
        joined = "\n  - ".join(errors)
        raise ValueError(f"Validation failed for {src}:\n  - {joined}")

    target_dir = Path(out_dir).expanduser().resolve() if out_dir else src.parent
    target_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}

    if mode == "both":
        for ed in ("private", "public"):
            dest = target_dir / f"chronicle.{ed}.html"
            dest.write_text(render_html(data, ed), encoding="utf-8")
            written[ed] = dest
    else:
        dest = Path(out_file).expanduser().resolve() if out_file else target_dir / f"chronicle.{mode}.html"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(render_html(data, mode), encoding="utf-8")
        written[mode] = dest

    for w in warnings:
        print(f"WARN: {w}")
    return written
