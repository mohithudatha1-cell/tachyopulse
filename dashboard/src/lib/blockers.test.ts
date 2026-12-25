import { describe, expect, it } from "vitest";
import {
  formatSourceLocation,
  parseBlockerJsonl,
  sortBlockerEvents,
} from "./blockers";

// REAL lines copied verbatim from benchmarks/results/mid-review-blockers-20ms.jsonl
const REAL_BLOCKER_EXCERPT = [
  '{"duration_ms":51.054,"callback":"block","source_file":"D:\\\\Projects\\\\TachyonPulse-repo\\\\target_app\\\\main.py","source_line":90,"timestamp":"2026-12-24T02:47:55.280702+00:00","thread_id":10396,"unwound":false}',
  '{"duration_ms":50.825,"callback":"block","source_file":"D:\\\\Projects\\\\TachyonPulse-repo\\\\target_app\\\\main.py","source_line":90,"timestamp":"2026-12-24T02:47:55.332782+00:00","thread_id":10396,"unwound":false}',
  '{"duration_ms":51.251,"callback":"block","source_file":"D:\\\\Projects\\\\TachyonPulse-repo\\\\target_app\\\\main.py","source_line":90,"timestamp":"2026-12-24T02:47:55.384725+00:00","thread_id":10396,"unwound":false}',
].join("\n");

describe("parseBlockerJsonl", () => {
  it("parses real mid-review-blockers-20ms.jsonl lines", () => {
    const log = parseBlockerJsonl(REAL_BLOCKER_EXCERPT);
    expect(log.events).toHaveLength(3);
    expect(log.skippedLines).toBe(0);
    expect(log.maxDurationMs).toBeCloseTo(51.251, 3);
    expect(log.events[0].callback).toBe("block");
    expect(log.events[0].thread_id).toBe(10396);
    expect(formatSourceLocation(log.events[0].source_file, log.events[0].source_line)).toBe(
      "main.py:90",
    );
  });

  it("handles empty input cleanly (SYNTHETIC edge case)", () => {
    const log = parseBlockerJsonl("");
    expect(log.events).toHaveLength(0);
    expect(log.maxDurationMs).toBe(0);
    expect(log.skippedLines).toBe(0);
  });

  it("skips malformed JSON, non-objects, and incomplete records (SYNTHETIC edge case)", () => {
    const synthetic = [
      "",
      "   ",
      "{not valid json",
      "[1, 2, 3]",
      '{"duration_ms": 25.0}',
      '{"duration_ms": "bad", "callback": "fn", "timestamp": "2026-01-01T00:00:00Z", "thread_id": 1}',
      '{"duration_ms": 42.5, "callback": "slow_fn", "source_file": null, "source_line": null, "timestamp": "2026-01-01T00:00:00Z", "thread_id": 7, "unwound": false}',
    ].join("\n");

    const log = parseBlockerJsonl(synthetic);
    expect(log.blankLines).toBe(2);
    expect(log.skippedLines).toBe(4);
    expect(log.events).toHaveLength(1);
    expect(log.events[0].callback).toBe("slow_fn");
    expect(log.maxDurationMs).toBe(42.5);
  });
});

describe("sortBlockerEvents", () => {
  it("sorts by duration descending and ascending without mutating input", () => {
    const log = parseBlockerJsonl(REAL_BLOCKER_EXCERPT);
    const desc = sortBlockerEvents(log.events, "desc");
    const asc = sortBlockerEvents(log.events, "asc");

    expect(desc.map((e) => e.duration_ms)).toEqual([51.251, 51.054, 50.825]);
    expect(asc.map((e) => e.duration_ms)).toEqual([50.825, 51.054, 51.251]);
    // Original order preserved
    expect(log.events.map((e) => e.duration_ms)).toEqual([51.054, 50.825, 51.251]);
  });
});
