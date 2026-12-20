// `diffweb code_flamegraph`'s drawing half (code_flamegraph.py gathers the data).
//
//   bun diffweb/code_flamegraph.ts DATA.json OUT.svg|OUT.png WIDTH SCALE
//
// The page's own mapHtml and app.css lay the map out in a headless browser,
// with larger text and every level, so the picture cannot drift from the
// page. A .png is a screenshot of that. An .svg is redrawn from the browser's
// layout: a rect for each box and bar, each label cut to fit as the page cuts
// it, and each bar's tooltip as its <title>. GitHub shows an SVG in a comment
// as an image, where nothing hovers; opened on its own (click it), the
// tooltips work.

import { readFileSync, writeFileSync } from "node:fs";
import { fitCounts, mapHtml, pickForm, textScale, type MapFile } from "./web/flame.ts";

const [dataFile, out, widthArg, scaleArg] = process.argv.slice(2);
if (!dataFile || !out) {
  console.error("usage: bun diffweb/code_flamegraph.ts DATA.json OUT.svg|OUT.png [WIDTH] [SCALE]");
  process.exit(2);
}
const width = Number(widthArg || 1600);
const scale = Number(scaleArg || 2);
const data = JSON.parse(readFileSync(dataFile, "utf8")) as { name: string; range: string; commit: string; root: string; map: MapFile[] };

let chromium: typeof import("playwright").chromium;
try {
  ({ chromium } = await import("playwright"));
} catch {
  console.error("playwright is not installed: bun install --cwd diffweb && bunx --cwd diffweb playwright install chromium");
  process.exit(2);
}

const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

// Bigger than the page: this is read as a picture, often scaled down. A big
// change draws smaller (textScale), so more of its bars keep a label.
const lines = data.map.reduce((n, f) => n + f.added + f.removed, 0);
const k = textScale(lines);
const z = (n: number) => `${Math.round(n * k * 10) / 10}px`;
const BIG = `
  body { margin: 0; padding: 20px; background: var(--bg); width: ${width}px; box-sizing: border-box; }
  .fg-title { font: 700 ${z(17)}/${z(24)} ui-monospace, monospace; color: var(--fg); margin-bottom: 4px; }
  .fg-commit { font: ${z(13)}/${z(20)} ui-monospace, monospace; color: var(--fg); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .fg-range { font: ${z(12)}/${z(18)} ui-monospace, monospace; color: var(--dim); margin-bottom: 10px; }
  .flame-ctl { font-size: ${z(12)}; margin-bottom: 10px; }
  .flame .flame-ctl > .dim, .flame .levels-seg { display: none; }  /* nothing to click in a picture */
  .phd .pn { height: ${z(20)}; font: 700 ${z(14)}/${z(20)} ui-monospace, monospace; }
  .pcounts { height: ${z(18)}; font: ${z(12)}/${z(18)} ui-monospace, monospace; }
  .fbar { height: ${z(26)}; font: ${z(12)}/${z(26)} ui-monospace, monospace; }
`;
const css = readFileSync(new URL("./static/app.css", import.meta.url), "utf8");
const html = `<!doctype html><html><head><meta charset="utf-8"><style>${css}${BIG}</style></head><body>` +
  `<div class="fg-title">${esc(data.name)}</div><div class="fg-commit">${esc(data.commit)}</div>` +
  `<div class="fg-range">${esc(data.range)}</div>` +
  `<div id="flame" class="flame">${mapHtml(data.map, 99, "", data.root)}</div></body></html>`;

const browser = await chromium.launch({ channel: "chromium" });
const page = await browser.newPage({ viewport: { width, height: 800 }, deviceScaleFactor: scale, colorScheme: "light" });
await page.setContent(html);
// The header's counts pick their form by measuring, as on the page.
await page.addScriptTag({ content: `${pickForm.toString()}\n(${fitCounts.toString()})(document.getElementById("flame"));` });

if (out.endsWith(".png")) {
  await page.locator("body").screenshot({ path: out });
} else {
  writeFileSync(out, await page.evaluate(drawSvg));
}
await browser.close();

// Runs in the page: the laid-out map, as an SVG.
function drawSvg(): string {
  const e = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  const root = document.body.getBoundingClientRect();
  const px = (n: number) => Math.round(n * 10) / 10;
  const box = (el: Element) => {
    const r = el.getBoundingClientRect();
    return { x: px(r.left - root.left), y: px(r.top - root.top), w: px(r.width), h: px(r.height) };
  };
  const vars = getComputedStyle(document.querySelector(".flame")!);  // the soft colours live there
  const v = (name: string) => vars.getPropertyValue(name).trim();
  const ctx = document.createElement("canvas").getContext("2d")!;
  const FONT = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'DejaVu Sans Mono', monospace";

  // The text an element shows, cut with an ellipsis to `room` as CSS cuts it.
  const fit = (text: string, font: string, room: number) => {
    ctx.font = font;
    if (ctx.measureText(text).width <= room) return text;
    let lo = 0, hi = text.length;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (ctx.measureText(text.slice(0, mid) + "…").width <= room) lo = mid; else hi = mid - 1;
    }
    return lo ? text.slice(0, lo) + "…" : "";
  };
  // Every visible text node under `el`, as <text>, cut to `clip` when given.
  const texts = (el: Element, clip?: Element): string => {
    const outp: string[] = [];
    const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
      const raw = n.textContent ?? "";
      if (!raw.trim()) continue;
      const parent = n.parentElement!;
      const cs = getComputedStyle(parent);
      if (cs.visibility === "hidden") continue;
      const range = document.createRange();
      range.selectNodeContents(n);
      const r = range.getBoundingClientRect();
      if (!r.width) continue;
      let text = raw.replace(/\s+$/, "");
      const x = r.left - root.left;
      if (clip && clip.scrollWidth > clip.clientWidth) {  // only where the page cuts it too
        const c = clip.getBoundingClientRect();
        const ccs = getComputedStyle(clip);
        text = fit(text, `${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`, c.right - parseFloat(ccs.paddingRight) - r.left);
        if (!text) continue;
      }
      const lead = raw.length - raw.trimStart().length;  // keep "code 3,565": the space is its own run
      outp.push(`<text x="${px(x + (lead ? ctx.measureText(raw.slice(0, lead)).width : 0))}" y="${px(r.top - root.top + r.height / 2)}"` +
        ` fill="${resolve(cs.color)}" font-size="${cs.fontSize}" font-weight="${cs.fontWeight}">${e(text.trimStart())}</text>`);
    }
    return outp.join("");
  };
  // A bar's fill: the page's left-to-right blend of code, tests and docs.
  const soft = { code: v("--k-code-soft"), test: v("--k-test-soft"), docs: v("--k-docs-soft") };
  // As #rrggbb: the browser hands color-mix() back as color(srgb ...), which
  // older SVG viewers do not read. One pixel painted and read back.
  const resolve = (c: string) => {
    ctx.clearRect(0, 0, 1, 1);
    ctx.fillStyle = c;
    ctx.fillRect(0, 0, 1, 1);
    const [r, g, b] = ctx.getImageData(0, 0, 1, 1).data;
    return "#" + [r, g, b].map((n) => n!.toString(16).padStart(2, "0")).join("");
  };
  const colours = { code: resolve(soft.code), test: resolve(soft.test), docs: resolve(soft.docs) };
  const grads: string[] = [];
  const fillOf = (el: HTMLElement): string => {
    // "code 0 a%, test a% b%, docs b% 100%": the percentages are a, a, b, b, 100.
    const pc = [...el.getAttribute("style")!.matchAll(/([\d.]+)%/g)].map((m) => Number(m[1]));
    if (pc.length < 3) return colours.code;
    const a = pc[0]!, b = pc[2]!;
    const only = a >= 100 ? colours.code : a <= 0 && b >= 100 ? colours.test : a <= 0 && b <= 0 ? colours.docs : "";
    if (only) return only;
    const id = `g${grads.length}`;
    grads.push(`<linearGradient id="${id}"><stop offset="${a}%" stop-color="${colours.code}"/><stop offset="${a}%" stop-color="${colours.test}"/>` +
      `<stop offset="${b}%" stop-color="${colours.test}"/><stop offset="${b}%" stop-color="${colours.docs}"/></linearGradient>`);
    return `url(#${id})`;
  };

  const parts: string[] = [];
  for (const el of document.querySelectorAll(".fg-title, .fg-range")) parts.push(texts(el));
  const commit = document.querySelector(".fg-commit")!;
  parts.push(texts(commit, commit));
  // The legend: its swatches are ::before boxes, which have no node to measure.
  for (const sw of document.querySelectorAll<HTMLElement>(".mapkey > span")) {
    const b = box(sw);
    const before = getComputedStyle(sw, "::before");
    const size = parseFloat(before.width) || 9;
    parts.push(`<rect x="${b.x}" y="${px(b.y + (b.h - size) / 2)}" width="${size}" height="${size}" rx="2" fill="${resolve(before.backgroundColor)}"/>`);
    parts.push(texts(sw));
  }
  for (const pb of document.querySelectorAll(".pbox")) {
    const b = box(pb);
    parts.push(`<rect x="${b.x + 0.5}" y="${b.y + 0.5}" width="${b.w - 1}" height="${b.h - 1}" rx="6" fill="none" stroke="${v("--line")}"/>`);
    const hd = pb.querySelector<HTMLElement>(".phd")!;
    const h = box(hd);
    parts.push(`<g class="hd"><title>${e(hd.dataset.tip ?? "")}</title><rect x="${h.x}" y="${h.y}" width="${h.w}" height="${h.h}" fill="transparent"/>` +
      texts(hd.querySelector(".pn")!, hd.querySelector(".pn")!) + texts(hd.querySelector(".pcounts")!) + `</g>`);
  }
  for (const bar of document.querySelectorAll<HTMLElement>(".fbar")) {
    const b = box(bar);
    if (b.w < 0.5) continue;
    const fill = bar.classList.contains("more") ? "url(#more)" : fillOf(bar);
    parts.push(`<g class="bar"><title>${e(bar.dataset.tip ?? "")}</title>` +
      `<rect x="${b.x}" y="${b.y}" width="${b.w}" height="${b.h}" rx="2" fill="${fill}"/>${texts(bar, bar)}</g>`);
  }
  const W = Math.ceil(document.body.scrollWidth), H = Math.ceil(document.body.getBoundingClientRect().height);
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}"` +
    ` font-family="${FONT}" dominant-baseline="central">` +
    `<style>.bar:hover rect, .hd:hover rect { stroke: ${v("--accent")}; stroke-width: 2; } text { pointer-events: none; white-space: pre; }</style>` +
    `<defs>${grads.join("")}<pattern id="more" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">` +
    `<rect width="8" height="8" fill="${v("--bg")}"/><rect width="4" height="8" fill="${v("--panel")}"/></pattern></defs>` +
    `<rect width="100%" height="100%" fill="${v("--bg")}"/>${parts.join("")}</svg>`;
}
