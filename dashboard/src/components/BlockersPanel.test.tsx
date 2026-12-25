import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import blockersSampleText from "../../public/samples/mid-review-blockers-20ms.jsonl?raw";
import { BlockersPanel } from "./BlockersPanel";
import { parseBlockerJsonl } from "../lib/blockers";

describe("BlockersPanel", () => {
  it("renders real blocker events, summary, and toggles sort order", () => {
    const log = parseBlockerJsonl(blockersSampleText);

    render(
      <BlockersPanel
        log={log}
        sourceName="mid-review-blockers-20ms.jsonl"
        loading={false}
        error={null}
        onLoadSample={vi.fn()}
        onOpenFile={vi.fn()}
      />,
    );

    expect(screen.getByText("Event-loop blocker events")).toBeTruthy();
    expect(screen.getByText(String(log.events.length))).toBeTruthy();
    expect(screen.getByText(`${log.maxDurationMs.toFixed(3)} ms`)).toBeTruthy();

    const sortBtn = screen.getByRole("button", { name: /Sort by duration/i });
    expect(sortBtn.getAttribute("aria-label")).toContain("descending");

    fireEvent.click(sortBtn);
    expect(sortBtn.getAttribute("aria-label")).toContain("ascending");
  });

  it("renders an empty state when a file contains zero events", () => {
    const emptyLog = parseBlockerJsonl("");
    render(
      <BlockersPanel
        log={emptyLog}
        sourceName="empty-blockers.jsonl"
        loading={false}
        error={null}
        onLoadSample={vi.fn()}
        onOpenFile={vi.fn()}
      />,
    );

    expect(screen.getByText(/No blocker events recorded/)).toBeTruthy();
  });
});
