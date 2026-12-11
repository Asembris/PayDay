import AxeBuilder from "@axe-core/playwright";
import { expect, test as base, type Page } from "@playwright/test";

// Provider-backed evidence requires a judge invitation; without one the product falls back to recordings.
const EXPECTED_DENIAL = /\/api\/evidence\/live\//;

type Guard = { external: string[]; failures: string[]; consoleErrors: string[] };

export const test = base.extend<{ guard: Guard }>({
  guard: [
    async ({ page, baseURL }, use) => {
      const origin = new URL(baseURL!).origin;
      const guard: Guard = { external: [], failures: [], consoleErrors: [] };
      // Skip the once-per-session cinematic intro; its own behaviour is covered by unit tests.
      await page.addInitScript(() => sessionStorage.setItem("payday.intro.seen", "1"));
      // The browser may only ever talk to the Payday origin: block and record anything else.
      await page.route(
        (url) => url.origin !== origin && url.protocol.startsWith("http"),
        (route) => {
          guard.external.push(route.request().url());
          return route.abort("blockedbyclient");
        },
      );
      page.on("response", (r) => {
        if (r.status() >= 400 && !(r.status() === 401 && EXPECTED_DENIAL.test(r.url()))) {
          guard.failures.push(`${r.status()} ${r.request().method()} ${r.url()}`);
        }
      });
      page.on("console", (m) => {
        if (m.type() === "error" && !/status of 401/.test(m.text())) guard.consoleErrors.push(m.text());
      });
      page.on("pageerror", (e) => guard.consoleErrors.push(e.message));
      await use(guard);
      expect(guard.external, "third-party browser requests").toEqual([]);
      expect(guard.failures, "unexpected HTTP failures").toEqual([]);
      expect(guard.consoleErrors, "console errors").toEqual([]);
    },
    { auto: true },
  ],
});

export { expect };

export async function open(page: Page, hash: string, heading: RegExp | string) {
  await page.goto(`/#/${hash}`);
  await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
}

/** WCAG 2.1 A/AA scan; serious and critical findings fail the run, the rest are attached. */
export async function audit(page: Page, name: string) {
  const result = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze();
  await test.info().attach(`axe-${name}.json`, {
    body: JSON.stringify(result.violations, null, 2),
    contentType: "application/json",
  });
  const blocking = result.violations
    .filter((v) => v.impact === "serious" || v.impact === "critical")
    .map((v) => `${v.id} (${v.impact}): ${v.nodes.length} × ${v.help}`);
  expect(blocking, `${name}: serious or critical accessibility violations`).toEqual([]);
}
