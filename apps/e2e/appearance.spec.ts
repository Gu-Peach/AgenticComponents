import { expect, test, type Page } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";
import { importSceneFromLibrary, openProjectFolder } from "./scene-library";

async function sampleContrast(page: Page) {
  return page.evaluate(() => {
    const css = getComputedStyle(document.documentElement);
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 1;
    const ctx = canvas.getContext("2d", { willReadFrequently: true })!;
    function paint(color: string) {
      ctx.fillStyle = color;
      ctx.fillRect(0, 0, 1, 1);
    }
    function pixel() {
      return Array.from(ctx.getImageData(0, 0, 1, 1).data).slice(0, 3);
    }
    const luminance = (values: number[]) =>
      values
        .map((v) => v / 255)
        .map((n) => (n <= 0.04045 ? n / 12.92 : ((n + 0.055) / 1.055) ** 2.4))
        .reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0);
    const ratio = (a: number[], b: number[]) => {
      const hi = Math.max(luminance(a), luminance(b)),
        lo = Math.min(luminance(a), luminance(b));
      return Number(((hi + 0.05) / (lo + 0.05)).toFixed(3));
    };
    const samples = new Map<
      string,
      {
        name: string;
        foreground: number[];
        background: number[];
        ratio: number;
        threshold: number;
      }
    >();
    function record(
      name: string,
      foreground: string,
      background: string[],
      threshold = 4.5,
    ) {
      paint(css.getPropertyValue("--workspace"));
      background.forEach(paint);
      const bg = pixel();
      paint(foreground);
      const fg = pixel();
      const key = [fg, bg, threshold].join("/");
      if (!samples.has(key))
        samples.set(key, {
          name,
          foreground: fg,
          background: bg,
          ratio: ratio(fg, bg),
          threshold,
        });
    }
    for (const element of document.querySelectorAll<HTMLElement>(
      ".panel-heading,.inspector *,.statusbar *,.panel-switch *,[role=dialog] pre *,.asset-folder-toggle,.scene-library button *,.viewport-toolstrip button svg",
    )) {
      if (
        !element.getClientRects().length ||
        element.closest("[disabled],[hidden]")
      )
        continue;
      const icon = element.tagName.toLowerCase() === "svg";
      if (
        !icon &&
        ![...element.childNodes].some(
          (n) => n.nodeType === 3 && n.textContent?.trim(),
        )
      )
        continue;
      const bg: string[] = [];
      for (
        let current: Element | null = element;
        current;
        current = current.parentElement
      )
        bg.unshift(getComputedStyle(current).backgroundColor);
      record(
        element.tagName.toLowerCase() +
          " " +
          (element.textContent?.trim() ?? "").slice(0, 24),
        getComputedStyle(element).color,
        bg,
        icon ? 3 : 4.5,
      );
    }
    const v = (name: string) => css.getPropertyValue("--" + name);
    for (const token of ["accent", "interface", "selection"])
      record(token, v(token), [v("panel")], 3);
    record("工艺点与描边", v("process"), [v("process-outline")], 3);
    return {
      theme: document.documentElement.dataset.theme,
      viewport: [innerWidth, innerHeight],
      dpr: devicePixelRatio,
      samples: [...samples.values()],
    };
  });
}

test("first visit follows light preference, unavailable storage keeps a usable session, text and code have contrast", async ({
  page,
}) => {
  test.setTimeout(120000);
  await page.emulateMedia({ colorScheme: "light" });
  await page.addInitScript(() =>
    Object.defineProperty(window, "localStorage", {
      get() {
        throw new DOMException("Denied", "SecurityError");
      },
    }),
  );
  await page.goto("/");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await importSceneFromLibrary(page, "S08");
  const bom = await openProjectFolder(page);
  await bom.getByRole("button", { name: "选择 T1", exact: true }).click();
  await bom.getByRole("button", { name: /已有工艺/ }).click();
  const dialog = page.getByRole("dialog", { name: /查看/ });
  await expect(dialog).toContainText("index_to_robot");
  const light = await sampleContrast(page);
  await page.getByRole("button", { name: "切换到深色" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(dialog).toContainText("index_to_robot");
  const dark = await sampleContrast(page);
  if (process.env.AC_EVIDENCE) {
    await mkdir(".agentic/evidence", { recursive: true });
    await writeFile(
      ".agentic/evidence/contrast.json",
      JSON.stringify([light, dark], null, 2),
    );
  }
  for (const row of [light, dark]) {
    expect(row.samples.length).toBeGreaterThanOrEqual(10);
    expect(
      row.samples.filter((pair) => pair.ratio < pair.threshold),
      row.theme,
    ).toEqual([]);
  }
});
