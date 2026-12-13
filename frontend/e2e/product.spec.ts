import { audit, expect, open, test } from "./fixtures";

const VIEWS = [
  { hash: "", nav: "Overview", heading: /Before a treasury pays/ },
  { hash: "investigations", nav: "Investigations", heading: /^Investigations$/ },
  { hash: "funding", nav: "Funding", heading: /Funding under your policy/ },
  { hash: "settlement", nav: "Settlement", heading: /one atomic message/ },
  { hash: "verification", nav: "Verification", heading: /second model agrees/ },
  { hash: "markets", nav: "Markets", heading: /What CoinGecko contributes/ },
];

test("@responsive overview falls back to the recorded treasury and lists the docket", async ({ page }) => {
  await open(page, "", VIEWS[0]!.heading);
  await expect(page.getByText(/A committed capture replayed as it was observed/).first()).toBeVisible();
  const docket = page.getByRole("region", { name: "The governance docket" });
  await expect(docket).toBeVisible();
  await expect(docket.getByRole("link", { name: "Case file" })).toHaveCount(4);
});

test("keyless mode shows recorded markets and replays without contacting live routes", async ({ page }) => {
  const requests: string[] = [];
  page.on("request", r => {
    if (r.url().includes("/api/evidence/") || r.method() === "POST") requests.push(r.url());
  });
  await open(page, "", VIEWS[0]!.heading);
  await expect(page.getByText(/Current balances may differ/)).toBeVisible();
  await open(page, "markets", VIEWS[5]!.heading);
  await expect(page.getByRole("heading", { name: /Market observations Recorded/ })).toBeVisible();
  await expect(page.locator(".quote-card")).toHaveCount(4);
  await expect(page.locator(".ribbons figure")).toHaveCount(4);
  await open(page, "investigations", VIEWS[1]!.heading);
  await expect(page.getByText(/Live reads and new investigations are unavailable/)).toBeVisible();
  await expect(page.getByRole("button", { name: /Start live run/ })).toHaveCount(0);
  expect(requests).toEqual([]);
});

test("primary navigation reaches every view", async ({ page }) => {
  await open(page, "", VIEWS[0]!.heading);
  const nav = page.getByRole("navigation", { name: "Primary" });
  for (const view of VIEWS.slice(1)) {
    await nav.getByRole("link", { name: view.nav, exact: true }).click();
    await expect(page.getByRole("heading", { level: 1, name: view.heading })).toBeVisible();
    await expect(nav.getByRole("link", { name: view.nav, exact: true })).toHaveAttribute("aria-current", "page");
  }
});

test("a historical case shows its verdict beside the held-out outcome", async ({ page }) => {
  await open(page, "case/jip8-tiprouter-rent-2024", /JIP-8/);
  await expect(page.getByRole("heading", { name: "Payday's verdict at the cutoff" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "What actually happened" })).toBeVisible();
});

test("changing the funding policy recomputes the plan on the server", async ({ page }) => {
  await open(page, "funding", VIEWS[2]!.heading);
  const status = page.getByRole("status").filter({ hasText: /policy|Recomputing/ });
  await expect(status).toHaveText("Recorded policy");
  const presets = page.getByRole("group", { name: "Amount presets" }).getByRole("button");
  const target = presets.filter({ has: page.locator(":scope[aria-pressed='false']") }).first();
  const replay = page.waitForResponse((r) => r.url().includes("/api/records/funding/plan") && r.ok());
  await target.click();
  await replay;
  await expect(status).toHaveText(/1 change from the recorded policy/);
  await page.getByRole("button", { name: "Restore the recorded policy" }).click();
  await expect(status).toHaveText("Recorded policy");
});

test("the featured investigation replays to its verdict", async ({ page }) => {
  await open(page, "investigations/unseen-b7ee", /./);
  const replay = page.getByRole("region", { name: "Investigation replay" });
  await expect(replay).toBeVisible();
  await replay.getByRole("button", { name: "Jump to verdict" }).click();
  await expect(page.getByRole("region", { name: "Run outcome" })).toBeVisible();
});

test("NVIDIA replay attributes decisions, requests and verification without a dollar estimate", async ({ page }) => {
  await open(page, "investigations/nvidia-payment-repeat", VIEWS[1]!.heading);
  const replay = page.getByRole("region", { name: "Investigation replay" });
  await replay.getByRole("button", { name: "Jump to verdict" }).click();
  const outcome = page.getByRole("region", { name: "Run outcome" });
  await expect(outcome).toContainText("Lightning 16");
  await expect(outcome).toContainText("NVIDIA requests17");
  await expect(outcome).not.toContainText("Model cost");
  await expect(page.getByText(/with Nemotron Ultra/).first()).toBeVisible();
  await expect(page.locator(".colophon-sources")).toContainText("NVIDIA");
});

for (const view of VIEWS) {
  test(`@responsive ${view.nav} meets WCAG 2.1 AA (serious and critical)`, async ({ page }) => {
    await open(page, view.hash, view.heading);
    await page.waitForLoadState("networkidle");
    await audit(page, view.nav.toLowerCase());
  });
}
