import { mkdirSync, writeFileSync } from "node:fs";
import { test } from "@playwright/test";
import { mockApi, OWNER } from "./support";

// T-003 read-only UX sweep. Records findings, never fails. API is the network mock in support.ts,
// so screens without a mock show their error/empty state (that is part of what is audited).
const OUT = process.env.UX_AUDIT_OUT ?? "ux-audit-out";
const PATHS = [
  "/", "/sign-in", "/sign-up", "/forgot-password", "/home", "/inbox", "/inbox?conversation=1",
  "/inbox/handoffs", "/customers", "/deals", "/requests", "/problems", "/meetings", "/analytics",
  "/brain", "/brain/documents", "/brain/review", "/my-pi", "/my-pi/agents", "/my-pi/knowledge",
  "/my-pi/behaviour", "/my-pi/tools", "/my-pi/test", "/my-pi/follow-ups", "/team",
  "/notifications", "/health", "/settings", "/settings/business", "/settings/team",
  "/settings/whatsapp", "/settings/billing", "/settings/security", "/setup", "/customer",
];
const WIDTHS = [390, 1280];

type Finding = Record<string, unknown>;
const results: Finding[] = [];

test.describe.configure({ mode: "serial" });
test.setTimeout(600_000);

test("ux sweep", async ({ page }) => {
  mkdirSync(OUT, { recursive: true });
  await mockApi(page, OWNER);
  for (const width of WIDTHS) {
    await page.setViewportSize({ width, height: 900 });
    for (const path of PATHS) {
      const consoleErrors: string[] = [];
      const onConsole = (m: { type(): string; text(): string }) => {
        if (m.type() === "error") consoleErrors.push(m.text().slice(0, 160));
      };
      page.on("console", onConsole);
      let status = 0;
      try {
        const res = await page.goto(path, { waitUntil: "networkidle", timeout: 20000 });
        status = res?.status() ?? 0;
      } catch (e) {
        results.push({ path, width, navError: String(e).slice(0, 120) });
        page.off("console", onConsole);
        continue;
      }
      const info = await page.evaluate(() => {
        const vis = (el: Element) => {
          const r = (el as HTMLElement).getBoundingClientRect();
          const s = getComputedStyle(el);
          return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none";
        };
        const name = (el: Element) =>
          (el.getAttribute("aria-label") || el.getAttribute("aria-labelledby") ||
            (el as HTMLElement).innerText || el.getAttribute("title") || "").trim();
        const interactive = [...document.querySelectorAll("a[href],button,[role=button],input,select,textarea")].filter(vis);
        const small = interactive.filter((el) => {
          const r = el.getBoundingClientRect();
          return r.width < 24 || r.height < 24;
        });
        const unnamed = interactive.filter((el) => {
          if (el.tagName === "INPUT" || el.tagName === "SELECT" || el.tagName === "TEXTAREA") {
            const id = el.id;
            return !(el.getAttribute("aria-label") || el.getAttribute("aria-labelledby") ||
              (id && document.querySelector(`label[for="${CSS.escape(id)}"]`)) || el.closest("label") ||
              el.getAttribute("type") === "hidden");
          }
          return !name(el) && !el.querySelector("img[alt]:not([alt=''])");
        });
        const wide = [...document.querySelectorAll("body *")].filter((el) => {
          const r = el.getBoundingClientRect();
          return vis(el) && r.right > window.innerWidth + 1 && getComputedStyle(el).position !== "fixed";
        });
        return {
          title: document.title,
          lang: document.documentElement.lang,
          h1: document.querySelectorAll("h1").length,
          main: document.querySelectorAll("main,[role=main]").length,
          overflow: document.documentElement.scrollWidth > window.innerWidth,
          imgNoAlt: [...document.images].filter((i) => !i.hasAttribute("alt")).length,
          unnamed: unnamed.slice(0, 5).map((e) => e.outerHTML.slice(0, 100)),
          unnamedCount: unnamed.length,
          smallCount: small.length,
          small: small.slice(0, 4).map((e) => name(e).slice(0, 30) || e.tagName),
          wide: wide.slice(0, 3).map((e) => e.tagName + "." + String((e as HTMLElement).className).slice(0, 40)),
          text: document.body.innerText.replace(/\s+/g, " ").slice(0, 140),
        };
      });
      const slug = path.replace(/[^a-z0-9]+/gi, "_") || "root";
      await page.screenshot({ path: `${OUT}/${slug}-${width}.png`, fullPage: false });
      results.push({ path, width, status, consoleErrors: [...new Set(consoleErrors)].slice(0, 3), ...info });
      page.off("console", onConsole);
    }
  }
  writeFileSync(`${OUT}/results.json`, JSON.stringify(results, null, 1));
});
