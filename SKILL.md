---
name: chronicle
description: Compile scattered AI chat exports (Claude, ChatGPT, Claude Code), notes (Notion, Obsidian, Markdown), and Git/GitHub repositories into a single-file editorial monograph website with both a full Private Mirror and a privacy-stripped Public Edition. Zero API keys, zero servers, pure Python 3 stdlib.
license: MIT
compatibility: Requires Python 3.8+ (standard library only). Optional gh CLI for GitHub metadata.
---

# Chronicle — Personal Proof-of-Work & Growth Monograph

Use this skill when the user wants to turn their messy AI chat history, notes, and repositories into a calm, honest, interactive single-file website showing their eras, turning points, struggles/pivots, wins, and works.

In all commands below, `<SKILL_DIR>` refers to the directory containing this `SKILL.md` file (alongside `chronicle.py`, `SCHEMA.md`, and `UI_GUIDELINES.md`).

## Hard Rules (Never Break)

1. **Never store user data inside the skill directory.** Write everything into a dedicated user folder (default `~/my-chronicle/`).
2. **Never mutate raw exports or note vaults.** Treat all source folders and `.zip` archives as strictly read-only.
3. **Never copy someone else's taxonomy.** Discover `chapters` and `work_groups` purely from *this* user's actual corpus. Do not force "Startup", "Research", "Reusable Kits", or "Struggle" sections onto someone whose history doesn't contain them.
4. **Follow [`SCHEMA.md`](SCHEMA.md) and [`UI_GUIDELINES.md`](UI_GUIDELINES.md)** — never edit the HTML template per user; all personalization lives in `chronicle.json`.
5. **Never invent URLs, dates, or quotes.** Every moment cites `sources[]`. Only include verified URLs found in the user's repos/notes.
6. **Protect privacy relentlessly.** Put personal vulnerabilities, private reflections, and unreleased plans behind `"visibility": "private"` (or supply a calm `public_override`). Always run `validate --public --strict` before building.

---

## Workflow

### Step 1 — Launch Local Intake Studio (Recommended) or Direct Digest

If the user has **not** already given exact source paths, launch the zero-dependency local **Intake Studio** so they can drag-and-drop raw `.zip` exports, confirm local code folders, and pick their pixel-art banner world in a calm browser page:

```bash
python3 <SKILL_DIR>/chronicle.py intake --out <OUT_DIR>
```

The command prints the `127.0.0.1` URL, opens the browser automatically, streams uploads safely into `<OUT_DIR>/sources/uploads/`, runs deterministic digestion on submit, and writes:
- `<OUT_DIR>/.intake_manifest.json` — user's selected `banner_scene`, `github_user`, `git_dirs`, uploaded sources, and real counts.
- `<OUT_DIR>/digest.json` — compact chronological summary (~35–85 KB) with `quarantined_bulk_dates`, `overlap_clusters`, `top_chats`, `top_notes`, and `repos`.
- `<OUT_DIR>/.digest_index.json` — read-only ID map for inspecting verbatim excerpts.

Read `<OUT_DIR>/.intake_manifest.json` and honor the user's chosen `banner_scene` (if `"auto"`, choose the best-fitting world in Step 4).

**Headless / Direct CLI Fallback** (when the user already passed source paths or is in a headless session):

```bash
python3 <SKILL_DIR>/chronicle.py digest \
  --out <OUT_DIR> \
  [--claude <path>] \
  [--chatgpt <path>] \
  [--claude-code <path>] \
  [--notes <path>] \
  [--git-dir <path>] \
  [--github-user <username>] \
  [--since <YYYY-MM-DD>]
```

### Step 2 — Read & Verify Pivotal Clusters

1. Read `<OUT_DIR>/digest.json`.
2. Notice `quarantined_bulk_dates` — **never trust those metadata dates**; rely on recovered in-text/media dates and Git/chat ISO timestamps.
3. For the **15–30 highest-signal overlap clusters, chats, notes, and repos**, inspect verbatim text selectively:
   ```bash
   python3 <SKILL_DIR>/chronicle.py inspect --index <OUT_DIR>/.digest_index.json cl-0012 nt-0008 gt-0003
   ```

### Step 3 — Synthesize `<OUT_DIR>/chronicle.json`

Read [`SCHEMA.md`](SCHEMA.md) and write `<OUT_DIR>/chronicle.json` matching `schema_version: "1.0"`:
- **Theme & Pixel-Art Banner (optional):** Set `"theme": { "default_mode": "light", "banner": { "scene": "<world>" } }` using the user's pick from `.intake_manifest.json`, or select the scene matching their actual work (`desk`, `observatory`, `greenhouse`, `harbor`, `ridge`, `library`, or `none`). Users can switch scenes live in the browser and export any view via **Share PNG**.
- **Profile:** Name, handle, crisp 1-sentence tagline grounded in their real work, period (`Mon YYYY — Mon YYYY`), verified links. Omit `summary_stats` unless every number is verified.
- **Work Groups (2–5):** Invent labels, descriptions, `tone` (`positive` | `highlight` | `neutral` | `muted`), and `layout` (`featured` | `parts` | `ledger`) tailored to *this* person. Put smaller/older/archived items in a `ledger` group so nothing is dropped while the page stays tight.
- **Chapters (3–7):** Sequential phases discovered from real shifts in their chats, notes, and works. Each has a defining `question` and concise 1–2 line `summary`.
- **Moments (18–35 per 1–2 years):** Merge overlapping threads into crisp turning-point cards (~30–65 words total per moment, never > 85). Pick only `beat.kind` values that fit honestly (`context`, `friction`, `spark`, `shift`, `outcome`). Cite exact `sources[]`. Set `"visibility": "private"` on raw personal reflections, or add `public_override`.
- **Works:** Include every meaningful repo/paper/essay/product/kit with verified links, concise summary, optional `outcome`, optional `reusable_highlight` (for `parts` layout), and `origin_moment_id` linking back to the moment that sparked it.
- **Insights (optional):** Include `comparison` (before/after) and grounded `notes` (`strength` | `principle` | `trajectory` | `trap`) **only** when the corpus clearly supports them. Otherwise omit `insights` entirely.

### Step 4 — Validate & Compile Both Editions

```bash
python3 <SKILL_DIR>/chronicle.py validate <OUT_DIR>/chronicle.json --public --strict
python3 <SKILL_DIR>/chronicle.py build <OUT_DIR>/chronicle.json --mode both --out-dir <OUT_DIR>
```

Outputs:
- `<OUT_DIR>/chronicle.private.html` — Full Mirror with live `[Full Mirror | Preview Public]` audit switch (`P`), animated pixel-art diorama banner, `⌘K` Quick Jump palette, and Share-as-PNG Studio (`S`).
- `<OUT_DIR>/chronicle.public.html` — Physically stripped public edition safe to deploy to GitHub Pages.

Report any warnings clearly, and show the user how to open `chronicle.private.html` in their browser (and mention `Share PNG` / `S` for exporting Social Cards, Posters, and Moment Cards).

---

## Incremental Updates

When the user drops newer exports later:
1. Run `digest` with `--since <last_source_date>` from the existing `chronicle.json`.
2. **Never modify or delete any entry with `"locked": true`.**
3. Keep all existing `id` values stable.
4. Merge new moments, works, and chapter extensions, update `generated_at` and `last_source_date`, re-validate `--public --strict`, and rebuild `--mode both`.
