"""Schema validator, public projection engine, and privacy leak guard."""

from __future__ import annotations

import copy
import datetime as _dt
import json
import re
from typing import Any

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_URL_RE = re.compile(r"^(https?://|mailto:)")

_VALID_VIS = {"public", "private"}
_VALID_TONES = {"positive", "highlight", "neutral", "muted"}
_VALID_LAYOUTS = {"featured", "parts", "ledger"}
_VALID_POLARITIES = {"pivot", "milestone", "friction", "spark"}
_VALID_BEAT_KINDS = {"context", "friction", "spark", "shift", "outcome"}
_VALID_INSIGHT_KINDS = {"strength", "trap", "principle", "trajectory"}
_VALID_BANNER_SCENES = {"desk", "observatory", "greenhouse", "harbor", "ridge", "library", "none"}
_VALID_BANNER_TIMES = {"auto", "day", "dusk", "night"}

# Privacy leak detectors for public projection
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+\d{1,3}[\s-]?)?(?:\(?\d{3}\)?[\s-]?)\d{3}[\s-]?\d{4}(?!\d)")
_TOKEN_RE = re.compile(
    r"(?:\bsk-[A-Za-z0-9_-]{16,}|\bghp_[A-Za-z0-9]{20,}|\bgho_[A-Za-z0-9]{20,}|"
    r"\bgithub_pat_[A-Za-z0-9_]{20,}|\bAIza[0-9A-Za-z_-]{20,}|"
    r"\bBearer\s+[A-Za-z0-9._-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)"
)
_HOME_PATH_RE = re.compile(r"(?:/home/[a-zA-Z0-9._-]+|/Users/[a-zA-Z0-9._-]+|[A-Za-z]:\\Users\\[a-zA-Z0-9._-]+)")


def _is_valid_date(val: Any) -> bool:
    if not isinstance(val, str) or not _ISO_DATE_RE.match(val):
        return False
    try:
        _dt.date.fromisoformat(val)
        return True
    except ValueError:
        return False


def project_public(data: dict[str, Any]) -> dict[str, Any]:
    """Return a clean deep copy with ALL private content physically stripped."""
    doc = copy.deepcopy(data)

    # Profile stats
    profile = doc.get("profile") or {}
    if isinstance(profile.get("summary_stats"), list):
        profile["summary_stats"] = [
            s for s in profile["summary_stats"] if s.get("visibility", "public") != "private"
        ]
    doc["profile"] = profile

    # Work groups
    groups = [
        g for g in (doc.get("work_groups") or []) if g.get("visibility", "public") != "private"
    ]
    visible_group_ids = {g["id"] for g in groups if "id" in g}
    doc["work_groups"] = groups

    # Chapters
    chapters = [
        c for c in (doc.get("chapters") or []) if c.get("visibility", "public") != "private"
    ]
    visible_chapter_ids = {c["id"] for c in chapters if "id" in c}
    doc["chapters"] = chapters

    # Works
    works = []
    for w in doc.get("works") or []:
        if w.get("visibility", "public") == "private":
            continue
        if w.get("group_id") not in visible_group_ids:
            continue
        if w.get("chapter_id") and w["chapter_id"] not in visible_chapter_ids:
            w.pop("chapter_id", None)
        works.append(w)
    visible_work_ids = {w["id"] for w in works if "id" in w}

    # Moments
    moments = []
    for m in doc.get("moments") or []:
        if m.get("visibility", "public") == "private":
            continue
        if m.get("chapter_id") not in visible_chapter_ids:
            continue
        ov = m.pop("public_override", None)
        if isinstance(ov, dict):
            if ov.get("title"):
                m["title"] = ov["title"]
            if ov.get("beats"):
                m["beats"] = ov["beats"]
        q = m.get("quote")
        if isinstance(q, dict) and q.get("visibility") == "private":
            m.pop("quote", None)
        m["sources"] = [
            s for s in (m.get("sources") or []) if s.get("visibility", "public") != "private"
        ]
        if isinstance(m.get("work_ids"), list):
            m["work_ids"] = [wid for wid in m["work_ids"] if wid in visible_work_ids]
        moments.append(m)
    visible_moment_ids = {m["id"] for m in moments if "id" in m}
    doc["moments"] = moments

    # Prune dangling origin_moment_id on works
    for w in works:
        if w.get("origin_moment_id") and w["origin_moment_id"] not in visible_moment_ids:
            w.pop("origin_moment_id", None)
    doc["works"] = works

    # Drop empty chapters if all their moments and works were private
    populated_ch = {m["chapter_id"] for m in moments} | {
        w["chapter_id"] for w in works if w.get("chapter_id")
    }
    if populated_ch:
        doc["chapters"] = [c for c in chapters if c["id"] in populated_ch]

    # Insights
    insights = doc.get("insights")
    if isinstance(insights, dict):
        comp = insights.get("comparison")
        if isinstance(comp, dict) and isinstance(comp.get("rows"), list):
            comp["rows"] = [
                r for r in comp["rows"] if r.get("visibility", "public") != "private"
            ]
            if not comp["rows"]:
                insights.pop("comparison", None)
        if isinstance(insights.get("notes"), list):
            clean_notes = []
            for n in insights["notes"]:
                if n.get("visibility", "public") == "private":
                    continue
                if isinstance(n.get("work_ids"), list):
                    n["work_ids"] = [wid for wid in n["work_ids"] if wid in visible_work_ids]
                if isinstance(n.get("moment_ids"), list):
                    n["moment_ids"] = [mid for mid in n["moment_ids"] if mid in visible_moment_ids]
                clean_notes.append(n)
            insights["notes"] = clean_notes
        if not insights.get("comparison") and not insights.get("notes"):
            doc.pop("insights", None)

    return doc


def _scan_leaks(obj: Any, allowed_emails: set[str], path: str = "$") -> list[str]:
    issues: list[str] = []
    if isinstance(obj, dict):
        if obj.get("visibility") == "private":
            issues.append(f"Privacy leak: {path}.visibility == 'private' survived public projection")
        for k, v in obj.items():
            issues.extend(_scan_leaks(v, allowed_emails, f"{path}.{k}"))
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            issues.extend(_scan_leaks(item, allowed_emails, f"{path}[{i}]"))
    elif isinstance(obj, str):
        for em in _EMAIL_RE.findall(obj):
            if em.lower() not in allowed_emails:
                issues.append(f"Privacy leak: email '{em}' in public text at {path}")
        for ph in _PHONE_RE.findall(obj):
            # Ignore ISO-like sequences or date ranges
            digits = re.sub(r"\D", "", ph)
            if len(digits) >= 10:
                issues.append(f"Privacy leak: phone-like number '{ph}' in public text at {path}")
        m = _TOKEN_RE.search(obj)
        if m:
            issues.append(f"Privacy leak: token/secret pattern at {path}")
        m = _HOME_PATH_RE.search(obj)
        if m:
            issues.append(f"Privacy leak: local home path '{m.group(0)}' at {path}")
    return issues


def validate_chronicle(
    data: dict[str, Any],
    *,
    check_public: bool = True,
    strict_privacy: bool = True,
) -> tuple[list[str], list[str]]:
    """Validate a chronicle document. Returns (errors, warnings)."""
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(data, dict):
        return ["Root document must be a JSON object"], []

    if data.get("schema_version") != "1.0":
        errors.append("schema_version must be '1.0'")
    if not _is_valid_date(data.get("generated_at")):
        errors.append("generated_at must be a valid YYYY-MM-DD date")
    if "last_source_date" in data and not _is_valid_date(data.get("last_source_date")):
        errors.append("last_source_date must be a valid YYYY-MM-DD date")

    theme = data.get("theme")
    if theme is not None:
        if not isinstance(theme, dict):
            errors.append("theme must be an object")
        else:
            if theme.get("default_mode") not in {None, "light", "dark"}:
                errors.append("theme.default_mode must be 'light' or 'dark'")
            if theme.get("accent") is not None and not _HEX_RE.match(str(theme["accent"])):
                errors.append("theme.accent must be a #RRGGBB hex color")
            banner = theme.get("banner")
            if banner is not None:
                if not isinstance(banner, dict):
                    errors.append("theme.banner must be an object")
                else:
                    if banner.get("scene") is not None and banner.get("scene") not in _VALID_BANNER_SCENES:
                        errors.append(
                            f"theme.banner.scene must be one of {sorted(_VALID_BANNER_SCENES)}"
                        )
                    if banner.get("time") is not None and banner.get("time") not in _VALID_BANNER_TIMES:
                        errors.append(
                            f"theme.banner.time must be one of {sorted(_VALID_BANNER_TIMES)}"
                        )
                    if banner.get("seed") is not None and not isinstance(banner.get("seed"), (str, int)):
                        errors.append("theme.banner.seed must be a string or integer")

    # Profile
    profile = data.get("profile")
    allowed_emails: set[str] = set()
    if not isinstance(profile, dict):
        errors.append("profile must be an object")
    else:
        for req in ("name", "tagline", "period"):
            if not isinstance(profile.get(req), str) or not profile[req].strip():
                errors.append(f"profile.{req} is required")
        for i, lk in enumerate(profile.get("links") or []):
            url = (lk or {}).get("url", "")
            if not _URL_RE.match(url):
                errors.append(f"profile.links[{i}].url must start with http://, https://, or mailto:")
            elif url.startswith("mailto:"):
                allowed_emails.add(url[7:].split("?", 1)[0].strip().lower())

    # Work groups
    groups = data.get("work_groups")
    group_ids: set[str] = set()
    if not isinstance(groups, list) or not groups:
        errors.append("work_groups must be a non-empty array")
    else:
        for i, g in enumerate(groups):
            gid = g.get("id", "")
            if not isinstance(gid, str) or not _ID_RE.match(gid):
                errors.append(f"work_groups[{i}].id invalid: '{gid}'")
            elif gid in group_ids:
                errors.append(f"Duplicate work_groups id: '{gid}'")
            group_ids.add(gid)
            if not g.get("label"):
                errors.append(f"work_groups[{i}].label is required")
            if g.get("tone") not in _VALID_TONES:
                errors.append(f"work_groups[{i}].tone must be one of {sorted(_VALID_TONES)}")
            if g.get("layout") not in _VALID_LAYOUTS:
                errors.append(f"work_groups[{i}].layout must be one of {sorted(_VALID_LAYOUTS)}")
            if g.get("visibility", "public") not in _VALID_VIS:
                errors.append(f"work_groups[{i}].visibility invalid")

    # Chapters
    chapters = data.get("chapters")
    chapter_ids: set[str] = set()
    if not isinstance(chapters, list) or not chapters:
        errors.append("chapters must be a non-empty array")
    else:
        for i, c in enumerate(chapters):
            cid = c.get("id", "")
            if not isinstance(cid, str) or not _ID_RE.match(cid):
                errors.append(f"chapters[{i}].id invalid: '{cid}'")
            elif cid in chapter_ids:
                errors.append(f"Duplicate chapters id: '{cid}'")
            chapter_ids.add(cid)
            for req in ("index", "title", "period"):
                if not c.get(req):
                    errors.append(f"chapters[{i}].{req} is required")
            if not _is_valid_date(c.get("start_date")):
                errors.append(f"chapters[{i}].start_date invalid")
            if not _is_valid_date(c.get("end_date")):
                errors.append(f"chapters[{i}].end_date invalid")
            if c.get("visibility", "public") not in _VALID_VIS:
                errors.append(f"chapters[{i}].visibility invalid")

    # Works (collect ids first for cross-ref)
    works = data.get("works")
    work_ids: set[str] = set()
    if not isinstance(works, list):
        errors.append("works must be an array")
        works = []
    else:
        for i, w in enumerate(works):
            wid = w.get("id", "")
            if not isinstance(wid, str) or not _ID_RE.match(wid):
                errors.append(f"works[{i}].id invalid: '{wid}'")
            elif wid in work_ids:
                errors.append(f"Duplicate works id: '{wid}'")
            work_ids.add(wid)
            if w.get("group_id") not in group_ids:
                errors.append(f"works[{i}].group_id '{w.get('group_id')}' not found in work_groups")
            if w.get("chapter_id") and w["chapter_id"] not in chapter_ids:
                errors.append(f"works[{i}].chapter_id '{w['chapter_id']}' not found in chapters")
            if not w.get("name"):
                errors.append(f"works[{i}].name is required")
            if not _is_valid_date(w.get("date")):
                errors.append(f"works[{i}].date invalid: '{w.get('date')}'")
            if not w.get("summary"):
                errors.append(f"works[{i}].summary is required")
            if w.get("visibility") not in _VALID_VIS:
                errors.append(f"works[{i}].visibility must be 'public' or 'private'")
            for j, lk in enumerate(w.get("links") or []):
                if not _URL_RE.match((lk or {}).get("url", "")):
                    errors.append(f"works[{i}].links[{j}].url must start with http://, https://, or mailto:")

    # Moments
    moments = data.get("moments")
    moment_ids: set[str] = set()
    if not isinstance(moments, list):
        errors.append("moments must be an array")
        moments = []
    else:
        for i, m in enumerate(moments):
            mid = m.get("id", "")
            if not isinstance(mid, str) or not _ID_RE.match(mid):
                errors.append(f"moments[{i}].id invalid: '{mid}'")
            elif mid in moment_ids:
                errors.append(f"Duplicate moments id: '{mid}'")
            moment_ids.add(mid)
            if m.get("chapter_id") not in chapter_ids:
                errors.append(f"moments[{i}].chapter_id '{m.get('chapter_id')}' not found in chapters")
            if not _is_valid_date(m.get("date")):
                errors.append(f"moments[{i}].date invalid: '{m.get('date')}'")
            if m.get("end_date") and not _is_valid_date(m.get("end_date")):
                errors.append(f"moments[{i}].end_date invalid: '{m.get('end_date')}'")
            if m.get("polarity") not in _VALID_POLARITIES:
                errors.append(f"moments[{i}].polarity must be one of {sorted(_VALID_POLARITIES)}")
            if not m.get("title"):
                errors.append(f"moments[{i}].title is required")
            if m.get("visibility") not in _VALID_VIS:
                errors.append(f"moments[{i}].visibility must be 'public' or 'private'")
            beats = m.get("beats")
            if not isinstance(beats, list) or not beats:
                errors.append(f"moments[{i}].beats must be a non-empty array")
            else:
                word_total = 0
                for j, b in enumerate(beats):
                    if b.get("kind") not in _VALID_BEAT_KINDS:
                        errors.append(f"moments[{i}].beats[{j}].kind invalid: '{b.get('kind')}'")
                    txt = b.get("text", "")
                    if not isinstance(txt, str) or not txt.strip():
                        errors.append(f"moments[{i}].beats[{j}].text is required")
                    else:
                        word_total += len(txt.split())
                if word_total > 85:
                    warnings.append(f"Moment '{mid}' beats are {word_total} words (recommended <= 65, hard warn > 85)")
            sources = m.get("sources")
            if not isinstance(sources, list):
                errors.append(f"moments[{i}].sources must be an array")
            elif len(sources) == 0:
                warnings.append(f"Moment '{mid}' has no sources[] receipts")
            for wid in m.get("work_ids") or []:
                if wid not in work_ids:
                    errors.append(f"moments[{i}].work_ids references missing work '{wid}'")
            ov = m.get("public_override")
            if isinstance(ov, dict) and isinstance(ov.get("beats"), list):
                for j, b in enumerate(ov["beats"]):
                    if b.get("kind") not in _VALID_BEAT_KINDS:
                        errors.append(f"moments[{i}].public_override.beats[{j}].kind invalid")

    # Verify work.origin_moment_id cross-refs
    for i, w in enumerate(works):
        om = w.get("origin_moment_id")
        if om and om not in moment_ids:
            errors.append(f"works[{i}].origin_moment_id references missing moment '{om}'")

    # Insights
    insights = data.get("insights")
    if insights is not None:
        if not isinstance(insights, dict):
            errors.append("insights must be an object")
        else:
            note_ids: set[str] = set()
            for i, n in enumerate(insights.get("notes") or []):
                nid = n.get("id", "")
                if not isinstance(nid, str) or not _ID_RE.match(nid):
                    errors.append(f"insights.notes[{i}].id invalid: '{nid}'")
                elif nid in note_ids:
                    errors.append(f"Duplicate insights.notes id: '{nid}'")
                note_ids.add(nid)
                if n.get("kind") not in _VALID_INSIGHT_KINDS:
                    errors.append(f"insights.notes[{i}].kind invalid: '{n.get('kind')}'")
                if n.get("visibility") not in _VALID_VIS:
                    errors.append(f"insights.notes[{i}].visibility must be 'public' or 'private'")
                for wid in n.get("work_ids") or []:
                    if wid not in work_ids:
                        errors.append(f"insights.notes[{i}].work_ids references missing work '{wid}'")
                for mid in n.get("moment_ids") or []:
                    if mid not in moment_ids:
                        errors.append(f"insights.notes[{i}].moment_ids references missing moment '{mid}'")

    # Privacy leak check against projected public view
    if check_public and not errors:
        pub = project_public(data)
        leaks = _scan_leaks(pub, allowed_emails)
        if leaks:
            if strict_privacy:
                errors.extend(leaks)
            else:
                warnings.extend(leaks)

    return errors, warnings


def load_json(path: str) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)
