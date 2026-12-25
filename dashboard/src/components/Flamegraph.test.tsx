import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import day8SampleText from "../../public/samples/day8-raw.folded?raw";
import { Flamegraph } from "./Flamegraph";
import { buildFlameTree, parseFoldedText } from "../lib/folded";

function loadRealDay8Sample(): string {
  return day8SampleText;
}

describe("Flamegraph", () => {
  it("renders the real day8-raw.folded sample without throwing", () => {
    const parsed = parseFoldedText(loadRealDay8Sample());
    const tree = buildFlameTree(parsed);

    const { container } = render(<Flamegraph root={tree} searchQuery="" />);
    const svg = container.querySelector("svg.flamegraph-svg");
    expect(svg).not.toBeNull();
    expect(svg?.getAttribute("aria-label")).toContain(String(parsed.totalSamples));

    const rects = container.querySelectorAll("rect.flame-rect");
    expect(rects.length).toBeGreaterThan(5);
    expect(screen.getByRole("button", { name: "Reset zoom" })).toBeTruthy();
  });

  it("highlights matching frames on search and supports zoom + reset", () => {
    const parsed = parseFoldedText(loadRealDay8Sample());
    const tree = buildFlameTree(parsed);

    const { container } = render(<Flamegraph root={tree} searchQuery="_cpu_burn" />);
    const matched = container.querySelectorAll("rect.flame-rect-matched");
    expect(matched.length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/matching frame/)).toBeTruthy();

    const blockFrame = screen.getByRole("button", { name: /^block,/ });
    fireEvent.click(blockFrame);
    expect(screen.getByText(/Zoomed into/)).toBeTruthy();

    const resetBtn = screen.getByRole("button", { name: "Reset zoom" });
    fireEvent.click(resetBtn);
    expect(screen.queryByText(/Zoomed into/)).toBeNull();
  });
});
