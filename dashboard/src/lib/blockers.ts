/**
 * Parser and helpers for TachyonPulse event-loop blocker JSONL files.
 *
 * Each non-empty line is a JSON object matching `profiler.blocker.BlockerEvent`:
 *   {
 *     "duration_ms": 51.054,
 *     "callback": "block",
 *     "source_file": "...",
 *     "source_line": 90,
 *     "timestamp": "2026-12-24T02:47:55.280702+00:00",
 *     "thread_id": 10396,
 *     "unwound": false
 *   }
 */

export interface BlockerEvent {
  duration_ms: number;
  callback: string;
  source_file: string | null;
  source_line: number | null;
  timestamp: string;
  thread_id: number;
  unwound: boolean;
}

export interface ParsedBlockerLog {
  events: BlockerEvent[];
  maxDurationMs: number;
  skippedLines: number;
  blankLines: number;
  lineCount: number;
}

export type DurationSortDirection = "desc" | "asc";

function isValidEventObject(data: unknown): data is Record<string, unknown> {
  if (typeof data !== "object" || data === null || Array.isArray(data)) {
    return false;
  }
  const rec = data as Record<string, unknown>;
  if (typeof rec.duration_ms !== "number" || !Number.isFinite(rec.duration_ms)) {
    return false;
  }
  if (typeof rec.callback !== "string" || rec.callback.trim().length === 0) {
    return false;
  }
  if (typeof rec.timestamp !== "string" || rec.timestamp.trim().length === 0) {
    return false;
  }
  if (typeof rec.thread_id !== "number" || !Number.isFinite(rec.thread_id)) {
    return false;
  }
  return true;
}

/**
 * Parse blocker events from JSONL text.
 * Blank lines are ignored; malformed JSON lines or incomplete objects are counted in `skippedLines`.
 */
export function parseBlockerJsonl(text: string): ParsedBlockerLog {
  if (text.length === 0) {
    return {
      events: [],
      maxDurationMs: 0,
      skippedLines: 0,
      blankLines: 0,
      lineCount: 0,
    };
  }

  const lines = text.split(/\r?\n/);
  const events: BlockerEvent[] = [];
  let maxDurationMs = 0;
  let skippedLines = 0;
  let blankLines = 0;

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (line.length === 0) {
      blankLines += 1;
      continue;
    }

    let parsed: unknown;
    try {
      parsed = JSON.parse(line);
    } catch {
      skippedLines += 1;
      continue;
    }

    if (!isValidEventObject(parsed)) {
      skippedLines += 1;
      continue;
    }

    const durationMs = parsed.duration_ms as number;
    const sourceFile = typeof parsed.source_file === "string" ? parsed.source_file : null;
    const sourceLine =
      typeof parsed.source_line === "number" && Number.isFinite(parsed.source_line)
        ? Math.trunc(parsed.source_line)
        : null;

    events.push({
      duration_ms: durationMs,
      callback: String(parsed.callback),
      source_file: sourceFile,
      source_line: sourceLine,
      timestamp: String(parsed.timestamp),
      thread_id: Math.trunc(parsed.thread_id as number),
      unwound: Boolean(parsed.unwound ?? false),
    });

    if (durationMs > maxDurationMs) {
      maxDurationMs = durationMs;
    }
  }

  return {
    events,
    maxDurationMs,
    skippedLines,
    blankLines,
    lineCount: lines.length,
  };
}

/**
 * Return a copy of `events` sorted by `duration_ms`.
 */
export function sortBlockerEvents(
  events: BlockerEvent[],
  direction: DurationSortDirection,
): BlockerEvent[] {
  const copy = [...events];
  copy.sort((a, b) =>
    direction === "desc" ? b.duration_ms - a.duration_ms : a.duration_ms - b.duration_ms,
  );
  return copy;
}

/**
 * Format a source path compactly for table display while preserving the filename and line.
 */
export function formatSourceLocation(file: string | null, line: number | null): string {
  if (!file && line === null) {
    return "—";
  }
  const shortName = file ? file.split(/[\\/]/).pop() || file : "unknown";
  return line !== null ? `${shortName}:${line}` : shortName;
}

/**
 * Format an ISO-8601 UTC timestamp compactly as `YYYY-MM-DD HH:MM:SS.mmm`.
 */
export function formatTimestamp(raw: string): string {
  const parsed = new Date(raw);
  if (Number.isNaN(parsed.getTime())) {
    return raw;
  }
  return parsed.toISOString().replace("T", " ").replace("Z", "");
}
