# `chronicle` Data Schema (`SCHEMA.md`)

> Formal JSON Schema: [`schema/chronicle.schema.json`](schema/chronicle.schema.json) · Version: **`1.0`**

`chronicle` turns scattered AI chats, notes, and work artifacts into a single-file editorial monograph. The **core contract is fixed** so the compiler and UI stay reliable; the **taxonomy, chapters, and buckets are 100% discovered per person** so two people's chronicles never feel forced into the same template.

---

## 1. The 3 Universal Primitives (+ 1 Optional Layer)

| Primitive | Purpose | Fixed vs. Personal |
|---|---|---|
| **`chapters`** | Sequential eras/seasons spanning the person's timeline. | **Personal:** 3 chapters or 8, named from *their* actual arc. |
| **`moments`** | Pivotal dated turning points with structured narrative `beats` and verifiable `sources`. | **Personal:** Pick only the `beat.kind` values that fit (`context`, `friction`, `spark`, `shift`, `outcome`). Never force a "friction" label onto pure curiosity. |
| **`works`** | Things built, published, written, researched, or archived — grouped via user-defined `work_groups`. | **Personal:** Each person defines 2–5 `work_groups` with `layout`: `featured`, `parts`, or `ledger`. |
| **`insights`** *(optional)* | Before/after progression ledger + recurring strengths, principles, traps, or trajectories. | **Optional:** Omit completely and the third tab vanishes automatically. |

### How Taxonomy Adapts Across Domains

Never copy another person's categories. Derive `chapters` and `work_groups` purely from the source corpus:

| Persona | Example `work_groups` | Example `chapters` |
|---|---|---|
| **Indie Maker** | `Live Products` (`featured`) · `Open-Source Kits` (`parts`) · `Experiments` (`ledger`) | *First Weekend Apps* · *Shipping in Public* · *Calm Craft* |
| **ML Researcher** | `Papers & Models` (`featured`) · `Datasets & Benchmarks` (`parts`) · `Essays & Talks` (`ledger`) | *Foundations* · *Retrieval Experiments* · *Open Evaluations* |
| **Designer / Writer** | `Case Studies` (`featured`) · `Systems & Templates` (`parts`) · `Drafts & Notes` (`ledger`) | *Client Studio* · *Design Systems* · *Independent Publishing* |
| **Systems Engineer** | `Shipped Systems` (`featured`) · `Libraries & Tools` (`parts`) · `Prototypes` (`ledger`) | *Tooling Foundations* · *Distributed Runtime* · *Maintenance & Craft* |

---

## 2. Anti-Clutter & Word-Budget Rules

A monograph earns trust through compression, not completeness dumps:

1. **Moments ceiling:** Target **18–35 turning points** per 1–2 years (typically 3–6 per chapter). Merge back-and-forth sessions on the same arc into a single moment with `date` and `end_date`.
2. **Moment word budget:** Keep combined `beats[].text` around **30–65 words** (hard warning at 85 words). Write crisp, factual prose with zero hype or therapy clichés.
3. **Works completeness via `ledger`:** Account for every meaningful artifact, but put older, smaller, or retired works into a `work_group` with `"layout": "ledger"` so 20 entries occupy 20 crisp lines instead of 20 giant cards.
4. **No empty chrome:** Do not invent `summary_stats`, `insights`, or `reusable_highlight` fields when the data does not support them. The UI cleanly hides any missing optional element.

---

## 3. Date Truth Hierarchy

Bulk exports routinely corrupt metadata dates (for example, re-importing notes stamps dozens of files with the same day). Always resolve dates in this order:

1. **Explicit in-text dates** written by the user (`August 30, 2026`, `2026-03-09`, `Dec 3, 2026`).
2. **Media / attachment filenames** (`IMG_20250807_...`, `PXL_20260309_...`).
3. **Git commit timestamps & chat ISO `created_at`** (high trust).
4. **Non-bulk note metadata** (dates NOT flagged in `digest.json`'s `quarantined_bulk_dates`).
5. **Cross-source overlap** (match an undated note against the nearest overlapping chat/commit cluster and state the confidence in `date_confidence`).

Always use `YYYY-MM-DD` strings in JSON.

---

## 4. Receipt Discipline

Every moment represents a grounded historical claim:

- Cite at least one entry in `sources[]` (`{ "type": "git", "ref": "...", "date": "2026-09-18" }`).
- Allowed `type` values are open strings (`git`, `github`, `claude`, `chatgpt`, `claude-code`, `notion`, `obsidian`, `notes`, `journal`, `event`).
- Mark sensitive citation references (e.g., personal diary titles) with `"visibility": "private"` so they appear in the Private Mirror and are stripped from Public Edition.

---

## 5. Privacy & Public Projection Contract

Two HTML editions compile from **one** `chronicle.json`:

- **`private` edition (Full Mirror):** Keeps everything. Includes a live `[Full Mirror | Preview Public]` toggle so the author can audit exactly what strangers will see.
- **`public` edition (Shareable Site):** Physically strips data at build time **before** embedding JSON into HTML:
  1. Removes every chapter, moment, work, work_group, summary stat, comparison row, and insight note with `"visibility": "private"`.
  2. Applies `public_override` (`title` and/or `beats`) on any public moment that benefits from calmer public framing.
  3. Strips any `quote` or `source` entry marked `"visibility": "private"`.
  4. Prunes dangling `work_ids`, `moment_ids`, and `origin_moment_id` links pointing to removed private entries.
  5. Runs automated leak checks for emails (outside explicit `mailto:` profile links), phone numbers, API tokens/keys, and local OS home paths (`/home/...`, `/Users/...`, `C:\Users\...`).

Use `"visibility": "private"` freely for raw vulnerability, health/personal reflections, unreleased plans, or private client work. Never put secrets or API keys anywhere in `chronicle.json`.

---

## 6. Incremental Update & Locking Contract

When updating an existing `chronicle.json` with newer exports:

1. Run `chronicle.py digest --since <last_source_date> ...` to surface only new or updated material.
2. **Respect `"locked": true`:** Any moment, work, or insight note with `"locked": true` was curated by the human author. Never rewrite, re-label, re-date, or delete it.
3. Keep existing `id` values stable so anchor links and cross-references never break.
4. Append new moments/works (or extend the final chapter / open a new chapter if a clear phase shift occurred).
5. Update `generated_at` and `last_source_date`.
6. Always run `chronicle.py validate <file> --public --strict` before rebuilding.

---

## 7. Optional `theme.banner` Configuration

Every compiled monograph renders a procedural, Bayer-dithered pixel-art diorama banner above the masthead (auto-matched from your work if omitted):

| Field | Allowed Values | Purpose |
|---|---|---|
| `scene` | `desk`, `observatory`, `greenhouse`, `harbor`, `ridge`, `library`, `none` | Default pixel-art world (`none` hides the banner cleanly). |
| `time` | `auto`, `day`, `dusk`, `night` | Optional lighting hint (`auto` follows light/dark theme). |
| `seed` | string or integer | Optional deterministic seed for starfield / cloud placement. |

## 8. Quick Reference: Minimal Valid Document

```json
{
  "schema_version": "1.0",
  "generated_at": "2026-06-15",
  "theme": {
    "default_mode": "light",
    "banner": {
      "scene": "desk"
    }
  },
  "profile": {
    "name": "Alex Rivera",
    "handle": "@alexr",
    "tagline": "Building small, durable tools for curious readers.",
    "period": "Jan 2025 — Jun 2026"
  },
  "work_groups": [
    {
      "id": "published",
      "label": "Published Works",
      "description": "Completed projects with public links.",
      "tone": "positive",
      "layout": "featured"
    }
  ],
  "chapters": [
    {
      "id": "ch-01",
      "index": "01",
      "title": "First Principles",
      "period": "Jan — Jun 2025",
      "start_date": "2025-01-01",
      "end_date": "2025-06-30",
      "question": "What is worth keeping simple?",
      "summary": "Trading feature sprawl for small tools finished on weekends."
    }
  ],
  "moments": [
    {
      "id": "m-01",
      "chapter_id": "ch-01",
      "date": "2025-03-14",
      "polarity": "milestone",
      "title": "First Weekend Release",
      "beats": [
        { "kind": "spark", "text": "Wanted a plain-text bookmark viewer with zero account setup." },
        { "kind": "outcome", "text": "Shipped a 40 KB single-file reader in two evenings." }
      ],
      "work_ids": ["w-01"],
      "sources": [{ "type": "git", "ref": "github.com/alexr/shelf", "date": "2025-03-14" }],
      "visibility": "public"
    }
  ],
  "works": [
    {
      "id": "w-01",
      "group_id": "published",
      "chapter_id": "ch-01",
      "name": "Shelf",
      "date": "2025-03-14",
      "summary": "Zero-server single-file bookmark reader.",
      "links": [{ "label": "GitHub", "url": "https://github.com/alexr/shelf" }],
      "origin_moment_id": "m-01",
      "visibility": "public"
    }
  ]
}
```
