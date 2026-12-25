import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const dashboardDir = path.resolve(__dirname, "..");
const repoRoot = path.resolve(dashboardDir, "..");
const outDir = path.join(repoRoot, "reports", "mid-review", "screenshots");
const PORT = 4173;
const URL = `http://127.0.0.1:${PORT}/`;

async function waitForServer(url, timeoutMs = 15000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const res = await fetch(url);
      if (res.ok) return;
    } catch {
      // retry
    }
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error(`Preview server did not start at ${url} within ${timeoutMs}ms`);
}

async function main() {
  fs.mkdirSync(outDir, { recursive: true });

  const viteBin = path.join(dashboardDir, "node_modules", "vite", "bin", "vite.js");
  const server = spawn(
    process.execPath,
    [viteBin, "preview", "--host", "127.0.0.1", "--port", String(PORT), "--strictPort"],
    { cwd: dashboardDir, stdio: "pipe" },
  );

  const consoleErrors = [];
  const externalRequests = [];
  let browser;

  try {
    await waitForServer(URL);
    browser = await chromium.launch({ headless: true });

    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();

    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    page.on("pageerror", (err) => consoleErrors.push(String(err)));
    page.on("request", (req) => {
      if (!req.url().startsWith(URL) && !req.url().startsWith("data:")) {
        externalRequests.push(req.url());
      }
    });

    await page.goto(URL, { waitUntil: "networkidle" });
    await page.locator("svg.flamegraph-svg").waitFor({ state: "visible" });
    await page.locator(".data-table tbody tr").first().waitFor({ state: "visible" });
    await page.waitForTimeout(250);

    // 1. Real day8 sample (dark)
    await page.screenshot({
      path: path.join(outDir, "01-flamegraph-dark-1440x900.png"),
      fullPage: false,
    });

    // 2. Real day8 sample (light)
    await page.getByRole("button", { name: /Switch to light theme/i }).click();
    await page.waitForTimeout(200);
    await page.screenshot({
      path: path.join(outDir, "02-flamegraph-light-1440x900.png"),
      fullPage: false,
    });

    // Back to dark for remaining screenshots
    await page.getByRole("button", { name: /Switch to dark theme/i }).click();
    await page.waitForTimeout(200);

    // 3. Async sample (day11-async.folded)
    await page.locator("#sample-selector").selectOption("day11-async");
    await page.locator(".loaded-file-pill", { hasText: "day11-async.folded" }).waitFor();
    await page.waitForTimeout(250);
    await page.screenshot({
      path: path.join(outDir, "03-async-sample-dark-1440x900.png"),
      fullPage: false,
    });

    // 4. Zoomed state (back to day8, click 'block' frame)
    await page.locator("#sample-selector").selectOption("day8");
    await page.locator(".loaded-file-pill", { hasText: "day8-raw.folded" }).waitFor();
    await page.waitForTimeout(200);
    const zoomTarget = page.getByRole("button", { name: /^Handle\._run,/ });
    await zoomTarget.click();
    await page.locator(".zoom-bar", { hasText: "Zoomed into" }).waitFor();
    await page.locator(".flamegraph-panel").scrollIntoViewIfNeeded();
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.waitForTimeout(200);
    await page.screenshot({
      path: path.join(outDir, "04-zoomed-state-dark-1440x900.png"),
      fullPage: false,
    });

    // 5. Blockers panel (scrolled into view)
    await page.locator(".blockers-panel").scrollIntoViewIfNeeded();
    await page.waitForTimeout(200);
    await page.screenshot({
      path: path.join(outDir, "05-blockers-panel-dark-1440x900.png"),
      fullPage: false,
    });

    // 6. Mobile viewport (390x844)
    const mobileCtx = await browser.newContext({ viewport: { width: 390, height: 844 } });
    const mobilePage = await mobileCtx.newPage();
    await mobilePage.goto(URL, { waitUntil: "networkidle" });
    await mobilePage.locator("svg.flamegraph-svg").waitFor({ state: "visible" });
    await mobilePage.locator(".data-table tbody tr").first().waitFor({ state: "visible" });
    await mobilePage.waitForTimeout(250);
    await mobilePage.screenshot({
      path: path.join(outDir, "06-mobile-390x844.png"),
      fullPage: false,
    });
    await mobileCtx.close();

    console.log("Captured 6 screenshots to", outDir);
    console.log("Console errors:", consoleErrors.length, consoleErrors);
    console.log("External requests:", externalRequests.length, externalRequests);
  } finally {
    if (browser) await browser.close();
    server.kill("SIGTERM");
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
