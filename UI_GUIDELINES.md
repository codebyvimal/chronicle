# `chronicle` UI Guidelines — The Editorial Monograph System

These guidelines define the visual, typographic, structural, and interaction standard for `templates/monograph.html` — and for anyone customizing or building an alternate renderer on top of `chronicle.json`.

Design north star: **Stripe Press × Linear × Field Notes.** Quiet, tactile, high-craft print editorial compiled into a single offline HTML file.

---

## 1. Anti-Slop Laws

Every decision rejects generic AI-generated portfolio aesthetics:

1. **No purple/indigo/neon gradients.** Color comes from archival paper, carbon ink, and at most four restrained earth/mineral semantic inks.
2. **No glassmorphism blobs or heavy drop shadows.** Hierarchy is built strictly with spacing, typographic scale, subtle surface shifts, and `1px` hairline rules.
3. **No fake KPI cards or decorative charts.** Every number and every plotted tick on the Pulse Strip corresponds to a real dated item in `chronicle.json`.
4. **No emoji icons in chrome.** Use crisp monospace typography, geometric dots/diamonds, and minimal `1px` inline SVG marks.
5. **No empty scaffolding.** Missing optional sections (`insights`, `comparison`, `summary_stats`, `reusable_highlight`, `quote`, `antidote`) disappear completely — never render "Nothing here yet."
6. **No walls of text.** Reading measure stays within `64ch`. Cards breathe.

---

## 2. Dual-Theme Token Architecture

Both themes are tuned for long, calm reading with strong WCAG AA+ contrast.

### Archival Paper (Light — Default)
| Token | Value | Role |
|---|---|---|
| `--bg` | `#F6F3EC` | Warm rag paper canvas |
| `--surface` | `#EFECE3` | Secondary card / panel band |
| `--surface-elevated` | `#FAF8F3` | Floating tooltips, focused inputs |
| `--ink` | `#171614` | Primary carbon ink |
| `--ink-2` | `#4A4640` | Secondary body prose |
| `--ink-muted` | `#6F6A61` | Labels, dates, captions |
| `--rule` | `#DED9CE` | Primary `1px` Swiss hairline |
| `--rule-strong` | `#C7C0B2` | Accent rule & active borders |

### Warm Obsidian Desk Lamp (Dark)
| Token | Value | Role |
|---|---|---|
| `--bg` | `#121110` | Warm charcoal — never cold blue-slate |
| `--surface` | `#191816` | Subtle elevated band |
| `--surface-elevated` | `#201E1B` | Tooltips, focused inputs |
| `--ink` | `#EFECE5` | Soft ivory ink |
| `--ink-2` | `#C1BBB0` | Secondary prose |
| `--ink-muted` | `#968F83` | Labels, dates, captions |
| `--rule` | `#2B2925` | Quiet structural hairline |
| `--rule-strong` | `#3F3B35` | Focused borders |

### Restrained Semantic Inks
Only used as precision signals (stems, tiny dots, uppercase micro-labels, thin left borders):

| Semantic Role | Light | Dark | Used For |
|---|---|---|---|
| **Positive** (`positive` / `milestone`) | `#235C44` | `#5FB38C` | Completed/shipped works, milestones, wins |
| **Friction** (`friction`) | `#B4432C` | `#E47B63` | Obstacles, friction, traps |
| **Highlight** (`highlight` / `pivot`) | `#9A5A0A` | `#E0A352` | Reusable parts, pivots, turning points |
| **Spark** (`spark` / `neutral`) | `#3C5A78` | `#80A6CC` | Sparks of curiosity, active threads |
| **Muted** (`muted`) | `#6F6A61` | `#968F83` | Archived / ledger entries |

An optional `theme.accent` hex in `chronicle.json` may gently tint active selection markers without overriding semantic clarity.

An ultra-subtle SVG noise overlay (`opacity: 0.025`, `pointer-events: none`) gives the paper surface physical warmth without slowing rendering or obscuring text.

---

## 3. Three-Voice Typography System

Every voice has a single job. Never mix them arbitrarily.

| Voice | Family (with Offline Fallbacks) | Role |
|---|---|---|
| **Display Serif** | `Newsreader`, `Iowan Old Style`, `Palatino Linotype`, `Georgia`, serif | Name, chapter numerals, chapter titles, moment headlines, verbatim quotes, italic tagline |
| **Reading Sans** | `Plus Jakarta Sans`, `Inter`, ui-sans-serif, system-ui, sans-serif | Body beats, card summaries, descriptions, buttons |
| **Tabular Mono** | `JetBrains Mono`, ui-monospace, `SFMono-Regular`, Menlo, monospace | Dates (`2026·09·18`), deltas, chapter indices, metrics, receipts, uppercase micro-labels, keyboard hints |

- Always apply `font-variant-numeric: tabular-nums` to dates, counts, metrics, and indices.
- Tight display tracking (`-0.025em` on masthead name, `-0.015em` on headings).
- Generous uppercase tracking (`0.08em–0.12em`) on micro-labels (`10.5px–11px`).
- Google Fonts loads non-blockingly (`display=swap`); offline `file://` usage remains crisp on system stacks.

---

## 4. Layout Anatomy & Reading Rhythm

Max content width: **`1200px`**, generous horizontal padding (`clamp(20px, 4vw, 48px)`).

1. **Top Edition Strip (Quiet Chrome):**
   - Left: `CHRONICLE · <PERIOD>`
   - Right: Edition badge (`PRIVATE MIRROR` or `PUBLIC EDITION`), live `[Full Mirror | Preview Public]` segmented control (**private build only**), and theme toggle (`Light / Dark`).
2. **Editorial Masthead:**
   - Large serif display name (`clamp(2.4rem, 5vw, 3.85rem)`), monospace handle & optional location, external links (`↗`), italic serif tagline (`max-width: 58ch`), and a quiet inline monospace stat strip (auto-computed counts if `profile.summary_stats` is omitted).
3. **Interactive Chronological Pulse Strip (Signature Visual):**
   - Full-width inline SVG proportional to real calendar dates `[min_date .. max_date]`.
   - Vertical hairlines mark chapter boundaries with clickable chapter numerals/titles below.
   - **Above the baseline:** `Works` stems, height scaled by group layout (`featured` tallest, `parts` medium, `ledger` short), colored by `tone`.
   - **Below the baseline:** `Moments` stems colored by `polarity`, capped with a rotated square diamond when `highlight_win: true`.
   - **Collision spreading:** Stems on identical or nearby dates gently spread horizontally within a tight band so dense weeks remain individually clickable.
   - Hover shows a clean hairline floating tooltip (`date · title · type`). Click navigates directly to the target lens, scrolls the card into view, and applies a subtle 1.8s focus pulse.
4. **Sticky Adaptive Navigation & Search Bar:**
   - Translucent solid-backed hairline bar (`backdrop-filter: blur(8px)` with crisp opaque fallback).
   - Segmented lenses: `1 Timeline`, `2 Works`, and `3 Insights` *(auto-hidden if empty)*.
   - Contextual filter pills that adapt to the active lens and dataset (`All`, `Highlights` in Timeline when highlights exist; `All` + visible `work_groups` in Works).
   - Inline `/` search box filtering live across titles, beats, quotes, tags, stack, metrics, and summaries with instant match count.
5. **Lens 1 — Timeline (Swiss Split-Rail):**
   - Desktop (`>= 960px`): `220px` sticky left chapter rail (index, title, period) with scroll-spy active state + flexible main reading column.
   - Mobile (`< 960px`): Horizontal scrollable chapter jump pills above the column.
   - Moment anatomy:
     - Top hairline meta row (`YYYY·MM·DD` · optional confidence · optional `delta_badge` · optional `WIN` diamond · optional `PRIVATE` tag in mirror mode).
     - Editorial serif headline.
     - Crisp 2-column Beats list (`88px` uppercase mono kind/label left, reading sans prose right).
     - Optional italic serif quote with a `2px` left rule.
     - Interactive linked-work chips + collapsible `Receipts (N)` drawer tucked right-aligned so reading stays effortless.
6. **Lens 2 — Works (Multi-Layout Workshop):**
   - Renders each visible `work_group` in order using its declared `layout`:
     - **`featured`**: 2-column architectural card grid (`1px` border, zero drop shadow, generous padding, eyebrow date/metrics, title, outcome pill, summary, stack tags, links, `Origin →` jump).
     - **`parts`**: 2-column parts-bin card grid featuring a distinct warm highlight band for `reusable_highlight` so visitors instantly spot what they can reuse or grab.
     - **`ledger`**: Ultra-compact 1-line book-index table (`Date · Name & Summary · Stack · Metrics · Links`) that stacks cleanly on mobile.
7. **Lens 3 — Insights (Auto-Hidden When Empty):**
   - Optional 3-column `Before / After` progression ledger.
   - 2-column editorial note cards (`STRENGTH`, `PRINCIPLE`, `TRAJECTORY`, `TRAP`) with optional `OPERATING RULE` box (`antidote`) and clickable links back to supporting works/moments.
8. **Quiet Footer:**
   - Generation date, source horizon, subtle keyboard shortcut legend, and a restrained `"Compiled with chronicle"` mark.

---

## 5. Adaptive Visibility, Privacy Preview & Deep Linking

- **Data-driven UI:** Zero hardcoded domain labels. Group names, tabs, stats, and filters derive solely from `chronicle.json`.
- **Live Audit Switch (`P`):** Inside `private` HTML builds only, toggling `Preview Public` switches the rendered DOM to exact public projection rules (hiding private chapters/moments/works/notes, applying `public_override`, masking private quotes/sources) so the author can visually audit public output before publishing.
- **Physical Stripping:** Compiled `public` HTML embeds **only** projected public JSON and strips the toggle UI completely — `View Source` holds zero private data.
- **Shareable URL Parameters:** Supports `?view=timeline|works|insights`, `?theme=light|dark`, `?group=<work_group_id>`, `?q=<search>`, and `?preview=public` (in private builds) plus hash jumping (`#m-id`, `#w-id`, `#ch-id`).

---

## 6. Keyboard, Accessibility & Print Standards

- **Keyboard shortcuts** (inactive while typing in search):
  - `1` / `2` / `3` — Switch lenses
  - `⌘K` / `Ctrl+K` — Open Quick Jump Command Palette
  - `/` — Focus search
  - `S` — Open Share-as-PNG Studio (`Social Card 1200×630`, `Monograph Poster 1080×1350`, `Moment Card 1200×675`)
  - `T` — Toggle Light / Dark theme
  - `P` — Toggle Public Preview *(private edition only)*
  - `Esc` — Close modal / clear search / blur
- **Procedural Pixel-Art Diorama Banner:** Logical `320×96` canvas enlarged crisp with `image-rendering: pixelated`, shaded exclusively with an 8×8 Bayer ordered-dither matrix across muted mineral ramps, bottom 14px dissolving seamlessly into `--bg`. Six switchable worlds (`desk`, `observatory`, `greenhouse`, `harbor`, `ridge`, `library`) react live to Light/Dark mode, pointer parallax, click particle bursts, `prefers-reduced-motion`, and offscreen pausing via `IntersectionObserver`.
- **Accessibility:** Semantic `<header>`, `<nav>`, `<main>`, `<article>`, `<section>`, `<button>`, visible `:focus-visible` outlines, `aria-pressed` / `aria-selected` / `aria-expanded` states, `prefers-reduced-motion` support, and automatic fallback to `prefers-color-scheme` when no stored choice exists.
- **Security:** All JSON text is embedded with escaped `</` and rendered strictly via DOM `textContent` / safe element creation — zero raw `innerHTML` interpolation of user content.
- **Print (`@media print`):** Forces crisp white paper, hides interactive controls/tooltips/search, expands all `Receipts` drawers cleanly, prevents mid-card breaks (`break-inside: avoid`), and stacks lenses cleanly into a printable dossier.
