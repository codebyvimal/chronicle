"""Date recovery and bulk-import spike detection."""

from __future__ import annotations

import datetime as _dt
import re
from collections import Counter

_MONTHS = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

_MIN_YEAR = 2015
_MAX_YEAR = 2035

_ISO_RE = re.compile(r"(?<![\dA-Za-z])(20\d{2})-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])(?![\d])")
_MDY_TEXT_RE = re.compile(
    r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:t|tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d{2})\b",
    re.IGNORECASE,
)
_DMY_TEXT_RE = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s+"
    r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:t|tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"\.?,?\s+(20\d{2})\b",
    re.IGNORECASE,
)
_MEDIA_COMPACT_RE = re.compile(
    r"(?:IMG|PXL|VID|Screenshot|PHOTO|PIC)[_-]?(20\d{2})(\d{2})(\d{2})(?:[_-]|\b)",
    re.IGNORECASE,
)
_MEDIA_DASH_RE = re.compile(
    r"(?:IMG|PXL|VID|Screenshot|PHOTO|PIC)[_-]?(20\d{2})-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])",
    re.IGNORECASE,
)
_SLASH_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(20\d{2})\b")
_CREATED_LINE_RE = re.compile(
    r"^(?:created|date|written|updated|last\s+touched|published)\s*:\s*(.+)$",
    re.IGNORECASE | re.MULTILINE,
)


def _valid_iso(y: int, m: int, d: int) -> str | None:
    if not (_MIN_YEAR <= y <= _MAX_YEAR):
        return None
    try:
        return _dt.date(y, m, d).isoformat()
    except ValueError:
        return None


def parse_iso_date(val: object) -> str | None:
    """Parse an ISO timestamp, epoch seconds, or natural date string to YYYY-MM-DD."""
    if val is None:
        return None
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        try:
            if val > 1e12:
                val = val / 1000.0
            dt = _dt.datetime.fromtimestamp(val, tz=_dt.timezone.utc).date()
            return _valid_iso(dt.year, dt.month, dt.day)
        except (OSError, OverflowError, ValueError):
            return None
    if not isinstance(val, str):
        return None
    s = val.strip()
    if not s:
        return None

    m = _ISO_RE.search(s)
    if m:
        return _valid_iso(int(m.group(1)), int(m.group(2)), int(m.group(3)))

    m = _MDY_TEXT_RE.search(s)
    if m:
        mo = _MONTHS.get(m.group(1).lower().rstrip("."))
        if mo:
            return _valid_iso(int(m.group(3)), mo, int(m.group(2)))

    m = _DMY_TEXT_RE.search(s)
    if m:
        mo = _MONTHS.get(m.group(2).lower().rstrip("."))
        if mo:
            return _valid_iso(int(m.group(3)), mo, int(m.group(1)))

    m = _SLASH_RE.search(s)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if a > 12 and b <= 12:
            return _valid_iso(y, b, a)
        if b > 12 and a <= 12:
            return _valid_iso(y, a, b)
        if a <= 12 and b <= 12:
            return _valid_iso(y, a, b)

    return None


def extract_in_text_dates(text: str) -> list[tuple[str, str, str]]:
    """Return list of (iso_date, precision, source_kind) found inside text."""
    results: list[tuple[str, str, str]] = []
    seen: set[tuple[str, str]] = set()

    def _add(iso: str | None, precision: str, kind: str) -> None:
        if iso and (iso, kind) not in seen:
            seen.add((iso, kind))
            results.append((iso, precision, kind))

    for m in _MEDIA_DASH_RE.finditer(text):
        _add(_valid_iso(int(m.group(1)), int(m.group(2)), int(m.group(3))), "day", "media-filename")
    for m in _MEDIA_COMPACT_RE.finditer(text):
        _add(_valid_iso(int(m.group(1)), int(m.group(2)), int(m.group(3))), "day", "media-filename")

    for m in _ISO_RE.finditer(text):
        _add(_valid_iso(int(m.group(1)), int(m.group(2)), int(m.group(3))), "day", "in-text")

    for m in _MDY_TEXT_RE.finditer(text):
        mo = _MONTHS.get(m.group(1).lower().rstrip("."))
        if mo:
            _add(_valid_iso(int(m.group(3)), mo, int(m.group(2))), "day", "in-text")

    for m in _DMY_TEXT_RE.finditer(text):
        mo = _MONTHS.get(m.group(2).lower().rstrip("."))
        if mo:
            _add(_valid_iso(int(m.group(3)), mo, int(m.group(1))), "day", "in-text")

    for m in _SLASH_RE.finditer(text):
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if a > 12 and b <= 12:
            _add(_valid_iso(y, b, a), "day", "in-text")
        elif b > 12 and a <= 12:
            _add(_valid_iso(y, a, b), "day", "in-text")
        elif a <= 12 and b <= 12:
            _add(_valid_iso(y, a, b), "day", "in-text")

    return results


def detect_bulk_import_dates(date_list: list[str]) -> set[str]:
    """Identify dates with suspicious bulk-import spikes."""
    clean = [d for d in date_list if isinstance(d, str) and len(d) == 10]
    if not clean:
        return set()
    counts = Counter(clean)
    threshold = max(12, int(len(clean) * 0.20))
    return {d for d, c in counts.items() if c >= threshold}


def extract_metadata_date(text: str) -> tuple[str | None, str | None]:
    """Extract explicit Date:/Created:/Last Touched: header values from top of a note."""
    head = text[:1200]
    for m in _CREATED_LINE_RE.finditer(head):
        key = m.group(0).split(":", 1)[0].strip().lower()
        val = m.group(1).strip().strip('"').strip("'")
        parsed = parse_iso_date(val)
        if parsed:
            return parsed, key
    return None, None


def strip_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Parse minimal flat YAML frontmatter without external deps."""
    if not text.startswith("---"):
        return {}, text
    lines = text.splitlines()
    if len(lines) < 3 or lines[0].strip() != "---":
        return {}, text
    meta: dict[str, str] = {}
    end_idx = None
    for i in range(1, min(len(lines), 80)):
        if lines[i].strip() == "---":
            end_idx = i
            break
        if ":" in lines[i]:
            k, v = lines[i].split(":", 1)
            meta[k.strip().lower()] = v.strip().strip('"').strip("'")
    if end_idx is None:
        return {}, text
    body = "\n".join(lines[end_idx + 1 :])
    return meta, body


def recover_note_date(
    text: str,
    filename: str,
    meta_created: str | None,
    bulk_dates: set[str],
) -> tuple[str | None, str]:
    """Recover the truest date for a note using the Date Truth Hierarchy."""
    # 1. Explicit date in filename (e.g. 2026-03-14 - Title.md or IMG_...)
    fn_dates = extract_in_text_dates(filename)
    for d, _prec, kind in fn_dates:
        if d not in bulk_dates:
            return d, f"filename ({kind})"

    # 2. Frontmatter or header date if not a bulk-import spike
    if meta_created and meta_created not in bulk_dates:
        # Check if body contains an explicit non-bulk *earlier* header/body date when meta is close to import
        pass

    _, body = strip_frontmatter(text)
    body_head = body[:1800]
    body_dates = extract_in_text_dates(body_head)

    # Prefer media filenames inside note (real photo capture timestamp)
    for d, _prec, kind in body_dates:
        if kind == "media-filename":
            return d, "media-filename"

    # Prefer in-text dates written inside the top 1800 chars (avoiding bulk dates)
    for d, _prec, kind in body_dates:
        if kind == "in-text" and d not in bulk_dates:
            return d, "in-text"

    # Check deeper in body if top had none
    if len(body) > 1800:
        deeper = extract_in_text_dates(body[1800:6000])
        for d, _prec, kind in deeper:
            if kind == "media-filename":
                return d, "media-filename"
        for d, _prec, kind in deeper:
            if kind == "in-text" and d not in bulk_dates:
                return d, "in-text"

    # Fall back to non-bulk metadata date
    if meta_created and meta_created not in bulk_dates:
        return meta_created, "metadata"

    # If everything matched a bulk date, mark undated rather than lying
    if meta_created and meta_created in bulk_dates:
        return None, "quarantined-bulk-date"

    return None, "undated"
