/**
 * Parser and tree builder for TachyonPulse folded-stack profiles.
 *
 * Line format:
 *   frame1;frame2;frame3 <count>
 *
 * Frame conventions produced by TachyonPulse:
 * - Thread root: "tid:NNN"
 * - Async task marker: "<task>:Task-N:0"
 * - Python frame: "<filename>:<funcname>:<lineno>" (filename or funcname may contain colons)
 */

export type FrameKind = "root" | "thread" | "async" | "sync";

export interface ParsedFrame {
  raw: string;
  label: string;
  file: string | null;
  line: number | null;
  kind: FrameKind;
}

export interface FoldedStackEntry {
  frames: ParsedFrame[];
  count: number;
}

export interface ParsedFoldedProfile {
  entries: FoldedStackEntry[];
  totalSamples: number;
  lineCount: number;
  skippedLines: number;
  blankLines: number;
  hasThreadRoots: boolean;
  hasAsyncFrames: boolean;
  uniqueFunctions: number;
  threadCount: number;
  asyncTaskCount: number;
}

export interface FlameNode {
  id: string;
  name: string;
  raw: string;
  file: string | null;
  line: number | null;
  kind: FrameKind;
  self: number;
  value: number;
  children: FlameNode[];
}

const THREAD_ROOT_RE = /^tid:\d+$/;
const ASYNC_TASK_RE = /^<task>:Task-\d+(?::\d+)?$/;
const COUNT_ONLY_RE = /^\d+$/;

/**
 * Parse a single frame token into label, optional file:line, and frame kind.
 * Splits from the right so frame names or Windows paths containing colons stay intact.
 */
export function parseFrameToken(rawToken: string): ParsedFrame {
  const raw = rawToken.trim();
  if (THREAD_ROOT_RE.test(raw)) {
    return { raw, label: raw, file: null, line: null, kind: "thread" };
  }
  if (ASYNC_TASK_RE.test(raw)) {
    const taskName = raw.split(":")[1] ?? raw;
    return { raw, label: taskName, file: null, line: null, kind: "async" };
  }

  // Try to peel trailing ":<line>" and ":<func>" from the right.
  const lastColon = raw.lastIndexOf(":");
  if (lastColon > 0) {
    const maybeLine = raw.slice(lastColon + 1);
    if (/^\d+$/.test(maybeLine)) {
      const beforeLine = raw.slice(0, lastColon);
      const prevColon = beforeLine.lastIndexOf(":");
      if (prevColon > 0) {
        const file = beforeLine.slice(0, prevColon);
        const func = beforeLine.slice(prevColon + 1);
        const lineNum = Number.parseInt(maybeLine, 10);
        if (func.length > 0 && Number.isFinite(lineNum)) {
          return {
            raw,
            label: func,
            file: file || null,
            line: lineNum,
            kind: "sync",
          };
        }
      }
      return {
        raw,
        label: beforeLine || raw,
        file: null,
        line: Number.parseInt(maybeLine, 10),
        kind: "sync",
      };
    }
  }

  return { raw, label: raw, file: null, line: null, kind: "sync" };
}

/**
 * Parse folded-stack text into structured stack entries.
 * Blank lines are ignored silently; malformed or count-only lines are counted in `skippedLines`.
 */
export function parseFoldedText(text: string): ParsedFoldedProfile {
  const lines = text.split(/\r?\n/);
  const entries: FoldedStackEntry[] = [];
  let totalSamples = 0;
  let skippedLines = 0;
  let blankLines = 0;
  let hasThreadRoots = false;
  let hasAsyncFrames = false;
  const uniqueFuncs = new Set<string>();
  const threads = new Set<string>();
  const asyncTasks = new Set<string>();

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (line.length === 0) {
      blankLines += 1;
      continue;
    }

    // Count-only line has no stack frames.
    if (COUNT_ONLY_RE.test(line)) {
      skippedLines += 1;
      continue;
    }

    const lastSpace = line.search(/\s+\S+$/);
    if (lastSpace <= 0) {
      skippedLines += 1;
      continue;
    }

    const stackPart = line.slice(0, lastSpace).trim();
    const countPart = line.slice(lastSpace).trim();
    if (!/^\d+$/.test(countPart)) {
      skippedLines += 1;
      continue;
    }

    const count = Number.parseInt(countPart, 10);
    if (!Number.isFinite(count) || count <= 0) {
      skippedLines += 1;
      continue;
    }

    const tokens = stackPart
      .split(";")
      .map((t) => t.trim())
      .filter((t) => t.length > 0);
    if (tokens.length === 0) {
      skippedLines += 1;
      continue;
    }

    const frames = tokens.map(parseFrameToken);
    if (frames[0]?.kind === "thread") {
      hasThreadRoots = true;
      threads.add(frames[0].raw);
    }
    for (const f of frames) {
      if (f.kind === "async") {
        hasAsyncFrames = true;
        asyncTasks.add(f.raw);
      } else if (f.kind === "sync") {
        uniqueFuncs.add(f.label);
      }
    }

    entries.push({ frames, count });
    totalSamples += count;
  }

  return {
    entries,
    totalSamples,
    lineCount: lines.length,
    skippedLines,
    blankLines,
    hasThreadRoots,
    hasAsyncFrames,
    uniqueFunctions: uniqueFuncs.size,
    threadCount: threads.size,
    asyncTaskCount: asyncTasks.size,
  };
}

export interface BuildTreeOptions {
  hideThreadRoots?: boolean;
  rootLabel?: string;
}

/**
 * Build a flamegraph tree from parsed folded entries, summing sample counts.
 * Note: `root.value` always equals the sum of valid entry counts.
 */
export function buildFlameTree(
  profile: ParsedFoldedProfile,
  options: BuildTreeOptions = {},
): FlameNode {
  const hideThreadRoots = options.hideThreadRoots ?? false;
  const root: FlameNode = {
    id: "root",
    name: options.rootLabel ?? "all",
    raw: "all",
    file: null,
    line: null,
    kind: "root",
    self: 0,
    value: 0,
    children: [],
  };

  const childMaps = new WeakMap<FlameNode, Map<string, FlameNode>>();
  childMaps.set(root, new Map());

  for (const entry of profile.entries) {
    const startIdx = hideThreadRoots && entry.frames[0]?.kind === "thread" ? 1 : 0;
    const frames = entry.frames.slice(startIdx);
    let current = root;
    current.value += entry.count;

    if (frames.length === 0) {
      current.self += entry.count;
      continue;
    }

    for (let i = 0; i < frames.length; i += 1) {
      const frame = frames[i];
      let map = childMaps.get(current);
      if (!map) {
        map = new Map();
        childMaps.set(current, map);
      }
      let next = map.get(frame.raw);
      if (!next) {
        next = {
          id: `${current.id}/${i}:${frame.raw}`,
          name: frame.label,
          raw: frame.raw,
          file: frame.file,
          line: frame.line,
          kind: frame.kind,
          self: 0,
          value: 0,
          children: [],
        };
        map.set(frame.raw, next);
        current.children.push(next);
        childMaps.set(next, new Map());
      }
      next.value += entry.count;
      if (i === frames.length - 1) {
        next.self += entry.count;
      }
      current = next;
    }
  }

  return root;
}

/**
 * Deterministic warm color palette index for sync frames and cool palette for async/thread.
 */
export function hashFrameName(name: string): number {
  let hash = 2166136261;
  for (let i = 0; i < name.length; i += 1) {
    hash ^= name.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  return Math.abs(hash);
}
