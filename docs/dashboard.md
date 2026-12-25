# Dashboard Architecture & Usage

The TachyonPulse dashboard (`dashboard/`) is a static client-side viewer for mid-review flamegraph profiles (`.folded`) and event-loop blocker logs (`.jsonl`). It makes zero external network requests at runtime and runs entirely in the browser.

## Input Formats

### Folded stacks (`.folded`)

Each non-empty line follows:

```text
frame1;frame2;frame3 <count>
```

Frame conventions recognized by `dashboard/src/lib/folded.ts`:

- `tid:NNN` → thread root (slate)
- `<task>:Task-N:0` → async task frame (cool cyan/blue palette)
- `<filename>:<funcname>:<lineno>` → Python sync frame (warm copper/amber palette; parsed from the right so Windows paths and colons stay intact)

### Blocker events (`.jsonl`)

Each non-empty line is a JSON object matching `profiler.blocker.BlockerEvent`:

```json
{"duration_ms":51.054,"callback":"block","source_file":"...","source_line":90,"timestamp":"2026-12-24T02:47:55.280702+00:00","thread_id":10396,"unwound":false}
```

Malformed lines and incomplete objects are counted in `skippedLines` without throwing. Empty files render a clear empty state.

## Bundled Real Samples

All bundled samples live in `dashboard/public/samples/` and are real outputs from `benchmarks/results/`:

- `day8-raw.folded` (8,285 bytes) — real synchronous/blocking profile capture
- `day11-async.folded` (21,144 bytes) — largest real async-aware `.folded` profile under 100 KB, demonstrating `<task>:Task-N:0` async task attribution
- `mid-review-blockers-20ms.jsonl` (4,196 bytes) — 20 real `/block` events captured at 20 ms threshold with 0 false positives on `/health` and `/work`

## Visual System & Accessibility

- Design tokens for both **dark** (default) and **light** themes live in `dashboard/src/styles/tokens.css`.
- Typography uses local system font stacks with `tabular-nums` for metrics, durations, timestamps, and sample counts.
- Every interactive control has a `:focus-visible` ring and respects `prefers-reduced-motion: reduce`.
- Flamegraph frames support mouse hover, focus tooltips, `Enter`/`Space` zoom, `Arrow` key navigation, and `Escape` zoom reset.
- The blocker table exposes `aria-sort` and keyboard-operable duration sorting.

## Running Locally

```powershell
cd dashboard
npm install
npm run build
npm test
npm run preview
```

Screenshots captured against the production `vite preview` build live under `reports/mid-review/screenshots/`.
