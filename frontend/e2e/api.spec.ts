import { expect, test } from "@playwright/test";

// Authorization boundaries and offline contracts of the real backend, exercised over HTTP.
test.describe("offline API boundary", () => {
  test("health, cases and recorded archive are public", async ({ request }) => {
    expect(await (await request.get("/api/health")).json()).toMatchObject({ status: "ok" });
    const cases = await (await request.get("/api/cases")).json();
    expect(cases).toHaveLength(4);
    const recorded = await request.get("/api/investigations/recorded");
    expect(recorded.ok()).toBeTruthy();
    const audit = await request.get("/api/cases/jip8-tiprouter-rent-2024/audit");
    expect((await audit.json()).case_id).toBe("jip8-tiprouter-rent-2024");
  });

  test("provider-backed evidence requires authorization", async ({ request }) => {
    for (const path of ["/api/evidence/live/markets/SOL", "/api/evidence/live/treasuries/5eosrve6LktMZgVNszYzebgmmC7BjLK8NoWyRQtcmGTF"]) {
      expect((await request.get(path)).status(), path).toBe(401);
    }
    const forged = await request.get("/api/evidence/live/markets/SOL", {
      headers: { "x-payday-invitation": "x".repeat(40) },
    });
    expect(forged.status()).toBe(401);
  });

  test("live investigations refuse unauthenticated, forged and oversized requests", async ({ request }) => {
    const body = { case_id: "jip8-tiprouter-rent-2024", max_cost_usd: "0.01" };
    expect((await request.post("/api/investigations", { data: body })).status()).toBe(401);
    const forged = await request.post("/api/investigations/stream", {
      data: body,
      headers: { authorization: `Bearer ${"f".repeat(48)}` },
    });
    expect(forged.status()).toBe(401);
    const oversized = await request.post("/api/investigations", {
      data: { case_id: "x".repeat(17 * 1024) },
      headers: { "content-type": "application/json" },
    });
    expect(oversized.status()).toBe(413);
  });

  test("the frontend is served from the API origin", async ({ request }) => {
    const index = await request.get("/");
    expect(index.headers()["content-type"]).toContain("text/html");
    expect(await index.text()).toContain('<div id="root">');
    expect((await request.get("/api/unknown-route")).status()).toBe(404);
  });
});
