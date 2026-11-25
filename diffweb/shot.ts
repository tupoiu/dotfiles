// Screenshot the running diffweb and report what the browser saw.
//
// Looking at the page is a required step before handing work back (see
// plans/README.md): tests do not show you a control rendering as a tofu box, a
// colour with no contrast, or a layout that wrapped.
//
//   bun diffweb/shot.ts                         # catalog + first diff page, both themes
//   bun diffweb/shot.ts --port 8766 --out /tmp/x
//   bun diffweb/shot.ts /profiles /w/abc123     # explicit paths
//   bun diffweb/shot.ts /w/abc123 --click '#skeleton' --selector '#skeleton-view'
//   bun diffweb/shot.ts /w/abc123 /w/def456 --width 1400,700 --script check.ts
//
// Flags:
//   --port N           the server (8765)
//   --out DIR          where the PNGs go (/tmp/diffweb-shots)
//   --theme T          light, dark or both (both)
//   --width W[,W...]   viewport widths, one run each (1440)
//   --wait CSS         wait for this element before anything else
//   --click CSS        click it (wait for it first); repeat for several, in order
//   --selector CSS     shoot only this element, not the whole page
//   --script FILE      a module whose default export runs against the page
//                      after the clicks: `export default async (page, ctx) => ...`.
//                      Whatever it returns is printed as JSON, so a measurement
//                      script needs no server, theme or error handling of its
//                      own, and no playwright import (it is handed the page).
//                      ctx is { path, scheme, width, base }.
//   --timeout MS       per page, load to shot (30000); a slow page is named
//                      and skipped rather than killing the run
//   --no-shot          run the clicks and script, but write no PNG
//
// A full-page shot is cut at four viewports: past that it reads as a stripe.
// Use --selector to see something further down.
//
// Exits non-zero if a page logged an error, timed out, or its script threw,
// so it is usable as a check.

import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import type { Browser, Page } from "playwright";

let chromium: typeof import("playwright").chromium;
try {
  ({ chromium } = await import("playwright"));
} catch {
  console.error(
    "playwright is not installed. Once, from the repo root:\n" +
      "  bun install --cwd diffweb\n" +
      "  bunx --cwd diffweb playwright install --with-deps chromium",
  );
  process.exit(2);
}

// --- arguments ----------------------------------------------------------------

const VALUE_FLAGS = ["port", "out", "theme", "width", "wait", "click", "selector", "script", "timeout"] as const;
type ValueFlag = (typeof VALUE_FLAGS)[number];
const BOOL_FLAGS = ["no-shot"] as const;

const given: Record<ValueFlag, string[]> = Object.fromEntries(VALUE_FLAGS.map((f) => [f, []])) as never;
const bools = new Set<string>();
const paths: string[] = [];
const argv = process.argv.slice(2);
for (let i = 0; i < argv.length; i++) {
  const a = argv[i]!;
  if (!a.startsWith("--")) {
    if (!a.startsWith("/")) die(`a page path starts with "/": ${a}`);
    paths.push(a);
    continue;
  }
  const name = a.slice(2);
  if ((BOOL_FLAGS as readonly string[]).includes(name)) { bools.add(name); continue; }
  if (!(VALUE_FLAGS as readonly string[]).includes(name)) die(`unknown flag ${a}`);
  const value = argv[++i];
  if (value === undefined) die(`${a} needs a value`);
  given[name as ValueFlag].push(value);
}
const one = (f: ValueFlag, fallback: string) => given[f].at(-1) ?? fallback;

function die(msg: string): never {
  console.error(`shot.ts: ${msg} (see the top of diffweb/shot.ts for the flags)`);
  process.exit(2);
}

const base = `http://127.0.0.1:${one("port", "8765")}`;
const out = one("out", "/tmp/diffweb-shots");
const theme = one("theme", "both");
if (!["light", "dark", "both"].includes(theme)) die(`--theme is light, dark or both, not ${theme}`);
const schemes = theme === "both" ? (["light", "dark"] as const) : [theme as "light" | "dark"];
const widths = one("width", "1440").split(",").map(Number);
if (widths.some((w) => !(w > 0))) die(`--width takes numbers, e.g. 1400,700`);
const timeout = Number(one("timeout", "30000"));
const waitFor = given.wait.at(-1);
const clicks = given.click;
const selector = given.selector.at(-1);
const shoot = !bools.has("no-shot");
const HEIGHT = 900;
const MAX_SCREENS = 4;

type Script = (page: Page, ctx: { path: string; scheme: string; width: number; base: string }) => unknown;
let script: Script | null = null;
if (given.script.length) {
  const file = resolve(given.script.at(-1)!);
  const mod = await import(pathToFileURL(file).href).catch((e: Error) => die(`cannot load ${file}: ${e.message}`));
  if (typeof mod.default !== "function") die(`${file} needs a default export: async (page, ctx) => ...`);
  script = mod.default as Script;
}

mkdirSync(out, { recursive: true });

if (!paths.length) {
  // Default to the two pages every change tends to touch.
  const catalog = await (await fetch(base + "/")).text();
  const first = catalog.match(/\/w\/([a-f0-9]{12})/);
  paths.push("/", ...(first ? [first[0]] : []));
}

// --- the run ------------------------------------------------------------------

// The bundled headless *shell* renders some glyphs as tofu boxes that a real
// browser draws correctly, so always ask for the full build.
let browser: Browser;
try {
  browser = await chromium.launch({ channel: "chromium" });
} catch (err) {
  console.error(`could not launch the full chromium build: ${(err as Error).message.split("\n")[0]}`);
  console.error("if it is a missing shared library: bunx --cwd diffweb playwright install --with-deps chromium");
  process.exit(2);
}

const withTimeout = <T>(p: Promise<T>, ms: number): Promise<T> =>
  Promise.race([p, new Promise<T>((_, no) => setTimeout(() => no(new Error(`timed out after ${ms}ms`)), ms))]);

let problems = 0;
for (const width of widths) {
  for (const scheme of schemes) {
    // A fresh context per page, so one page's localStorage cannot change the next.
    for (const path of paths) {
      const context = await browser.newContext({ viewport: { width, height: HEIGHT }, colorScheme: scheme });
      const page = await context.newPage();
      page.setDefaultTimeout(timeout);
      const errors: string[] = [];
      page.on("pageerror", (e) => errors.push(String(e)));
      page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
      page.on("response", (r) => { if (r.status() >= 400) errors.push(`${r.status()} ${r.url()}`); });

      const label = `${path} [${scheme}${widths.length > 1 ? ` ${width}px` : ""}]`;
      const started = performance.now();
      try {
        await withTimeout((async () => {
          // "load", then a few seconds' grace for the network to go quiet: a
          // big branch fetches file after file and may never be idle.
          await page.goto(base + path, { waitUntil: "load" });
          await page.waitForLoadState("networkidle", { timeout: 5000 }).catch(() => {});
          // Diff pages render client-side; wait for the decoration pass to
          // finish. Only on a diff page: elsewhere it would never come. (The
          // options are the third argument; the second is passed to the function.)
          if (path.startsWith("/w/")) {
            await page
              .waitForFunction(() => document.querySelectorAll(".dw-file .chevron").length > 0, undefined, { timeout: 4000 })
              .catch(() => {});
          }
          const loaded = performance.now() - started;
          if (waitFor) await page.waitForSelector(waitFor);
          for (const c of clicks) await page.click(c);
          if (clicks.length) await page.waitForLoadState("networkidle", { timeout: 5000 }).catch(() => {});
          let result: unknown;
          if (script) result = await script(page, { path, scheme, width, base });
          let shot = "";
          if (shoot) {
            const name = (path === "/" ? "catalog" : path.replace(/[^\w]+/g, "-").replace(/^-|-$/g, "")) +
              `-${scheme}${widths.length > 1 ? `-${width}` : ""}`;
            const file = `${out}/${name}.png`;
            if (selector) {
              await page.locator(selector).first().screenshot({ path: file });
              shot = file;
            } else {
              const tall = await page.evaluate(() => document.documentElement.scrollHeight);
              const cap = HEIGHT * MAX_SCREENS;
              await page.screenshot({ path: file, fullPage: true, ...(tall > cap ? { clip: { x: 0, y: 0, width, height: cap } } : {}) });
              shot = tall > cap ? `${file}  (cut at ${cap}px of ${tall}px)` : file;
            }
          }
          console.log(`${label}  loaded in ${Math.round(loaded)}ms  ${shot}  (${await page.title()})`);
          if (result !== undefined) console.log(`  ${JSON.stringify(result)}`);
        })(), timeout);
      } catch (e) {
        errors.push(`${(e as Error).message.split("\n")[0]}`);
      }
      for (const e of errors) console.error(`  ${label} ${e}`);
      problems += errors.length;
      await context.close();
    }
  }
}

await browser.close();
console.log(problems ? `\n${problems} problem(s) - look at them` : "\nno page errors");
// Prompt at the point of use: nobody remembers the friction an hour later.
console.log("read the PNGs, then log how this tool did in diffweb/TOOLING_ROADMAP.md");
process.exit(problems ? 1 : 0);
