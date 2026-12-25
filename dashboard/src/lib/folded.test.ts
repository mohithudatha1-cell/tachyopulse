import day15Aggregated from "../../public/samples/day15-aggregated.folded?raw";
import { describe, expect, it } from "vitest";
import { buildFlameTree, parseFoldedText, parseFrameToken } from "./folded";

// REAL lines copied verbatim from benchmarks/results/day8-raw.folded (truncated only never — exact lines).
const REAL_DAY8_SAMPLE_LINES = [
  "tid:20896;<frozen runpy>:_run_module_as_main:201;<frozen runpy>:_run_code:87;run.py:<module>:13;run.py:main:9;main.py:block:96 426",
  "tid:20896;<frozen runpy>:_run_module_as_main:201;<frozen runpy>:_run_code:87;run.py:<module>:13;run.py:main:9;main.py:cpu:81;main.py:_cpu_burn:43 43",
  "tid:20896;<frozen runpy>:_run_module_as_main:201;<frozen runpy>:_run_code:87;run.py:<module>:13;run.py:main:9;main.py:cpu:81;main.py:_cpu_burn:42 5",
].join("\n");

// REAL line copied verbatim from benchmarks/results/day11-async.folded.
const REAL_DAY11_ASYNC_LINE =
  "tid:30048;<task>:Task-1:0;server.py:Server.serve:90;server.py:Server._serve:107;server.py:Server.main_loop:248;tasks.py:sleep:732 149";

describe("parseFrameToken", () => {
  it("parses thread root tid:NNN", () => {
    expect(parseFrameToken("tid:20896")).toEqual({
      raw: "tid:20896",
      label: "tid:20896",
      file: null,
      line: null,
      kind: "thread",
    });
  });

  it("parses async task marker <task>:Task-N:0", () => {
    expect(parseFrameToken("<task>:Task-1:0")).toEqual({
      raw: "<task>:Task-1:0",
      label: "Task-1",
      file: null,
      line: null,
      kind: "async",
    });
  });

  it("preserves colons in frame paths (SYNTHETIC edge case)", () => {
    expect(parseFrameToken("C:\\app\\main.py:Class:method:120")).toEqual({
      raw: "C:\\app\\main.py:Class:method:120",
      label: "method",
      file: "C:\\app\\main.py:Class",
      line: 120,
      kind: "sync",
    });
  });
});

describe("parseFoldedText", () => {
  it("parses real day8-raw.folded lines and totals match", () => {
    const parsed = parseFoldedText(REAL_DAY8_SAMPLE_LINES);
    expect(parsed.entries).toHaveLength(3);
    expect(parsed.totalSamples).toBe(426 + 43 + 5);
    expect(parsed.skippedLines).toBe(0);
    expect(parsed.hasThreadRoots).toBe(true);
    expect(parsed.hasAsyncFrames).toBe(false);

    const tree = buildFlameTree(parsed);
    expect(tree.value).toBe(parsed.totalSamples);
  });

  it("detects async task frames from real day11-async.folded line", () => {
    const parsed = parseFoldedText(REAL_DAY11_ASYNC_LINE);
    expect(parsed.entries).toHaveLength(1);
    expect(parsed.totalSamples).toBe(149);
    expect(parsed.hasAsyncFrames).toBe(true);
    expect(parsed.entries[0].frames[1].kind).toBe("async");
    expect(parsed.entries[0].frames[1].label).toBe("Task-1");
  });

  it("handles SYNTHETIC blank, count-only, and malformed lines", () => {
    const synthetic = [
      "",
      "   ",
      "42",
      "missing_count_line",
      "a;b;c notanumber",
      "a;b;c 0",
      "tid:1;alpha.py:foo:10;beta.py:bar:20 7",
      "tid:1;alpha.py:foo:10;beta.py:baz:30 3",
    ].join("\n");

    const parsed = parseFoldedText(synthetic);
    expect(parsed.blankLines).toBe(2);
    expect(parsed.skippedLines).toBe(4);
    expect(parsed.entries).toHaveLength(2);
    expect(parsed.totalSamples).toBe(10);

    const tree = buildFlameTree(parsed);
    expect(tree.value).toBe(10);
    expect(tree.children[0].kind).toBe("thread");
    expect(tree.children[0].name).toBe("tid:1");

    const noThreadTree = buildFlameTree(parsed, { hideThreadRoots: true });
    expect(noThreadTree.value).toBe(10);
    expect(noThreadTree.children[0].name).toBe("foo");
  });

  it("parses real day15-aggregated.folded and root total equals sum of counts", () => {
    const rawText: string = day15Aggregated;
    expect(rawText.includes("\r")).toBe(false);

    const parsed = parseFoldedText(rawText);
    const expectedSum = rawText
      .split("\n")
      .filter((line: string) => line.trim().length > 0)
      .reduce((acc: number, line: string) => acc + Number.parseInt(line.trim().split(/\s+/).pop() ?? "0", 10), 0);

    expect(parsed.skippedLines).toBe(0);
    expect(parsed.totalSamples).toBe(expectedSum);

    const tree = buildFlameTree(parsed);
    expect(tree.value).toBe(expectedSum);
  });
});
