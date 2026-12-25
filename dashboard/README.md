# TachyonPulse Dashboard

Static, zero-CDN React + TypeScript + `d3-hierarchy` viewer for TachyonPulse `.folded` stack profiles and `sys.monitoring` event-loop blocker `.jsonl` logs.

## Features

- **Dark & light themes**: Obsidian instrument dark default with a crisp paper light theme toggle (`data-theme`), persisted in `localStorage`. All colors and fonts live in `src/styles/tokens.css`.
- **Profile summary cards**: Total samples, unique functions, thread count, async task count, and skipped malformed lines.
- **Bundled real samples** (under `public/samples/`):
  - `day8-raw.folded` (8,285 bytes) — real sync/blocking capture
  - `day11-async.folded` (21,144 bytes) — real async-aware capture demonstrating `<task>:Task-N:0` styling
  - `mid-review-blockers-20ms.jsonl` (4,196 bytes) — real 20 ms threshold blocker evidence (20 `/block` events)
- **Interactive flamegraph**: Hover/focus tooltip with frame kind, `file:line`, total/self samples, and `%` shares; click or press `Enter`/`Space` to zoom; `Arrow` keys move focus; `Escape` resets zoom; live substring filter; optional hiding of `tid:NNN` thread roots; drag-and-drop local `.folded` upload.
- **Blocker events table**: Parses `.jsonl` safely (handles empty files and malformed lines), sortable by duration (`desc`/`asc`), with count and max duration summary and local `.jsonl` file upload.

## Commands

```powershell
cd dashboard
npm install
npm run build
npm test
npm run dev
npm run preview
```

## Notes

- No runtime CDN calls, no WebSocket, no live backend, no diff view.
- `jsdom` is pinned to `27.4.0` to match Node `v22.19.0` without engine warnings.
