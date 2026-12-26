// Optional print edition: use the workbench's local Playwright and a local Chrome.
// The offline viewer + SVG build has no dependency on this script or Playwright.
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { execFileSync } from "node:child_process";
import { writeFile } from "node:fs/promises";

const here = new URL("./", import.meta.url);
const requireApp = createRequire(new URL("../../../apps/package.json", here));
const { chromium } = requireApp("playwright");

execFileSync(process.execPath, [fileURLToPath(new URL("build.mjs", here)), "--check"], {
  stdio: "inherit",
});

const browser = await chromium.launch({
  headless: true,
  ...(process.env.CHROME_PATH
    ? { executablePath: process.env.CHROME_PATH }
    : { channel: "chrome" }),
  args: ["--disable-background-networking", "--disable-gpu"],
});
try {
  const page = await browser.newPage({ offline: true });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(new URL("output/index.html?print=all", here).href);
  await page.waitForSelector("#prints .printPage", { state: "attached", timeout: 10000 });
  await page.emulateMedia({ media: "print" });
  const result = await page.evaluate(async () => {
    await document.fonts.ready;
    return {
      scenes: document.querySelectorAll("#prints h1").length,
      pages: document.querySelectorAll(".printPage").length,
      labels: [...document.querySelectorAll("#prints .node text")].map((t) => t.textContent),
      expected: JSON.parse(document.querySelector("#source").textContent).length,
    };
  });
  const data = await page.pdf({
    preferCSSPageSize: true,
    printBackground: true,
    tagged: true,
    outline: true,
  });
  if (errors.length || result.scenes !== result.expected || !result.pages || !result.labels.length)
    throw Error("打印布局异常 " + errors.join(" "));
  const output = new URL("output/工艺控制树.pdf", here);
  await writeFile(output, data);
  console.log(
    fileURLToPath(output),
    result.scenes + " 个场景",
    result.pages + " 页",
    result.labels.length + " 个动作",
  );
} finally {
  await browser.close();
}
