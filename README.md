# chronicle

**Resumes flatten you. Contribution graphs hide the story. Hundreds of hours of real problem-solving are buried inside AI chat exports, messy notes, and half-finished repos.**

`chronicle` is a zero-dependency **Agent Skill + static compiler** that turns your scattered AI chats, notes, and repositories into a calm, interactive, **single-file Editorial Monograph website**—100% locally, with zero API keys and zero servers.

From one editable `chronicle.json`, it compiles **two editions**:

- **`chronicle.private.html` (Full Mirror):** Your unfiltered arc across chapters—recovered dates, turning points, honest struggles, wins, and every project—plus a live `Full Mirror | Preview Public` audit toggle (`P`).
- **`chronicle.public.html` (Public Edition):** Physically strips every private entry, quote, citation, email, token, and local path at build time before embedding JSON—safe to host straight on GitHub Pages.

---

## Why It Fits Everyone

There are **zero hardcoded persona buckets**. The core contract has only 3 universal primitives—`Chapters`, `Moments`, and `Works` (plus optional `Insights`)—and adapts automatically to whoever runs it:

- An **indie maker** might get *Live Products*, *Open-Source Kits*, and *Experiments*.
- An **ML researcher** might get *Papers & Models*, *Datasets & Benchmarks*, and *Essays & Talks*—with no `Insights` tab at all if omitted.
- A **designer or writer** might get *Case Studies*, *Systems & Templates*, and *Drafts*.

Any optional section, filter pill, or field that isn't present simply disappears.

---

## Use in One Line (Any Agent)

Works with **Claude Code, Codex, Cursor, OpenCode, Antigravity, Copilot, Windsurf**, and any other Agent Skills–compatible tool. Requires only **Python 3.8+** (standard library only — zero pip packages, zero API keys).

### Option A — Universal Agent Skills CLI (recommended)

```bash
npx skills add codebyvimal/chronicle
```

### Option B — Zero-Node Shell Installer (skill + `chronicle` CLI)

```bash
curl -fsSL https://raw.githubusercontent.com/codebyvimal/chronicle/main/install.sh | sh
```

Installs into `~/.agents/skills/chronicle`, auto-links into any detected agent skill directories (`~/.claude`, `~/.codex`, `~/.cursor`, `~/.config/opencode`, `~/.gemini`), and links `~/.local/bin/chronicle`.

### Option C — Zero-Install One-Line Prompt (paste into any coding agent)

> *"Use https://github.com/codebyvimal/chronicle (clone to `~/.agents/skills/chronicle` if needed) and follow `SKILL.md` to build my chronicle in `~/my-chronicle`."*

---

## Quickstart

### 1. Preview the Built-in Synthetic Demos (1 second)

```bash
python3 ~/.agents/skills/chronicle/chronicle.py demo --out-dir /tmp/chronicle-demos
```

Opens two completely different personas (`indie-maker` and `researcher`) so you can inspect the typography, interactive Pulse Strip, dark/light themes, and adaptive layout immediately.

### 2. Build Yours With Any Coding Agent

**Instant Mode (30s — no export wait):**
> *"Build my chronicle in `~/my-chronicle` from my GitHub `@username` and `~/Code`."*

**Full Mode (deep history — supports raw `.zip` exports without unzipping):**
Drop your Claude `.zip`, ChatGPT `.zip`, Notion `.zip` (handles nested zip-in-zip), or Obsidian folder into `~/my-chronicle/sources/`, then ask:
> *"Build my chronicle in `~/my-chronicle` using `~/my-chronicle/sources`, my GitHub `@username`, and `~/Code`."*

### 3. Web-Only Fallback (No CLI Agent)

```bash
python3 chronicle.py digest \
  --claude ~/Downloads/claude-export.zip \
  --chatgpt ~/Downloads/chatgpt-export.zip \
  --notes ~/Downloads/notion-export.zip \
  --git-dir ~/Code \
  --out ~/my-chronicle
```

Upload the tiny `digest.json` (plus `SCHEMA.md`) to Claude/ChatGPT on the web, save the returned `chronicle.json` in `~/my-chronicle/`, then run:

```bash
python3 chronicle.py validate ~/my-chronicle/chronicle.json --public --strict
python3 chronicle.py build ~/my-chronicle/chronicle.json --mode both --out-dir ~/my-chronicle
```

---

## Key Features

- **Local Drag-and-Drop Intake Studio (`intake.py` + `templates/intake.html`):** Run `python3 chronicle.py intake --out ~/my-chronicle` to open a zero-upload-to-cloud localhost page where you drop Claude/ChatGPT/Notion `.zip` files, auto-detect local repos, pick your pixel-art world, and digest everything offline.
- **Bayer-Dithered Pixel-Art Diorama Banners:** 6 procedural, theme-reactive worlds (*Workshop*, *Observatory*, *Glasshouse*, *Harbor*, *Alpine Ridge*, *Reading Room*) rendered with authentic 8×8 ordered dithering, pointer parallax, click particle bursts, and seamless paper/obsidian edge dissolves — zero external images or assets.
- **Offline Share-as-PNG Studio (`S`):** Export crisp Retina PNGs directly from `file://` with zero CORS or servers — **Social Card (`1200×630`)**, **Monograph Poster (`1080×1350`)**, and per-moment **Moment Card (`1200×675`)** — defaulting to Public-Safe projection with Download PNG and Copy Image.
- **Zero-dependency streaming parser (`digest.py`):** Handles huge `.zip` exports from Claude, ChatGPT (`mapping` DAG), Claude Code (`~/.claude/projects/**/*.jsonl`), Notion (nested zips), Obsidian Markdown vaults, local Git repos, and GitHub (`gh` CLI).
- **Bulk-import date recovery (`dates.py`):** Automatically detects and quarantines broken bulk-import timestamp spikes, recovering real dates from inside text and media filenames (`IMG_YYYYMMDD_...`).
- **Receipt-backed & lockable:** Every moment cites `sources[]`. Add `"locked": true` on any entry you edit by hand and future incremental `--since` updates won't touch it.
- **Automated privacy guard (`validate.py`):** Fails hard if emails (outside explicit `mailto:` profile links), phone numbers, API tokens, local home paths, or `visibility: "private"` entries survive public projection.
- **Editorial Monograph UI (`templates/monograph.html`):** Dual archival paper / warm obsidian themes, 3-voice typography (`Newsreader` + `Plus Jakarta Sans` + `JetBrains Mono`), interactive proportional SVG Pulse Strip with chapter spotlighting, Swiss split-rail Timeline, adaptive `featured` / `parts` / `ledger` Works views, reading progress hairline, `⌘K` Quick Jump palette, keyboard navigation (`1–3`, `/`, `⌘K`, `S`, `T`, `P`, `Esc`), and print stylesheet.

---

## Repository Map

```text
chronicle/
├── chronicle.py                  # Unified stdlib CLI (digest, inspect, validate, build, demo)
├── install.sh                    # Zero-Node one-line installer for all agents + CLI
├── SKILL.md                      # Agent skill instructions
├── SCHEMA.md                     # Human + agent data contract
├── UI_GUIDELINES.md              # Editorial Monograph design specification
├── schema/chronicle.schema.json  # Formal JSON Schema (Draft 2020-12)
├── engine/
│   ├── dates.py                  # Date extraction & bulk-import spike quarantine
│   ├── digest.py                 # Multi-source streaming digester & overlap clusters
│   ├── intake.py                 # Localhost drag-and-drop Upload Studio server
│   ├── inspect_source.py         # Read-only verbatim excerpt reader
│   ├── validate.py               # Schema check, public projection & leak scanner
│   └── build_site.py             # Single-file HTML compiler
├── templates/
│   ├── intake.html               # Local drag-and-drop upload page with pixel previews
│   └── monograph.html            # Single-file UI, pixel banner & Share-as-PNG studio
├── examples/                     # Neutral synthetic demos (indie-maker, researcher)
└── tests/test_engine.py          # Automated test suite
```

## License

MIT
