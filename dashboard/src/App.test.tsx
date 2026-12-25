import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import day8SampleText from "../public/samples/day8-raw.folded?raw";
import blockersSampleText from "../public/samples/mid-review-blockers-20ms.jsonl?raw";
import { App } from "./App";

describe("App", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (String(url).includes("blockers")) {
          return { ok: true, status: 200, text: async () => blockersSampleText };
        }
        return { ok: true, status: 200, text: async () => day8SampleText };
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    window.localStorage.clear();
    document.documentElement.removeAttribute("data-theme");
  });

  it("toggles between dark and light themes", async () => {
    render(<App />);
    await screen.findByRole("img", { name: /Flamegraph with/i });
    await screen.findAllByText("main.py:90");
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");

    const toggle = screen.getByRole("button", { name: /Switch to light theme/i });
    fireEvent.click(toggle);
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");

    const toggleBack = screen.getByRole("button", { name: /Switch to dark theme/i });
    fireEvent.click(toggleBack);
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
  });
});
