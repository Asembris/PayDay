import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App } from "./App";

const responses: Record<string, unknown> = {
  "/api/cases": [
    { id: "a", title: "JIP-41: subDAO budgets (live, proposed)", mode: "live", as_of: "2026-12-11T12:18:07Z", obligations: 3, has_ground_truth: false },
    { id: "b", title: "JIP-5: Bug bounty (historical replay)", mode: "replay", as_of: "2024-08-20T06:57:00Z", obligations: 1, has_ground_truth: true },
  ],
  "/api/cases/a/audit": { case_id: "a", open_obligation_ids: ["x"], issues: [{ obligation_id: "x", code: "not_approved", message: "m" }] },
  "/api/cases/b/audit": { case_id: "b", open_obligation_ids: ["y"], issues: [] },
};

beforeEach(() => {
  sessionStorage.setItem("payday.intro.seen", "1");
  window.location.hash = "";
});

afterEach(() => {
  vi.unstubAllGlobals();
  sessionStorage.clear();
});

function serve(table: Record<string, unknown>) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) =>
      url in table ? new Response(JSON.stringify(table[url]), { status: 200 }) : new Response("", { status: 404 }),
    ),
  );
}

test("lists cases with their audit status", async () => {
  serve(responses);
  render(<App />);
  expect(await screen.findByRole("link", { name: "subDAO budgets" })).toBeInTheDocument();
  expect(await screen.findByText(/1 blocking issues/)).toBeInTheDocument();
  expect(await screen.findByText(/no blocking issues/i)).toBeInTheDocument();
});

test("reports an unreachable backend", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response("", { status: 503 })));
  render(<App />);
  const alerts = await screen.findAllByRole("alert");
  expect(alerts.some((a) => a.textContent?.includes("503"))).toBe(true);
});

test("credits CoinGecko on every page", async () => {
  serve(responses);
  render(<App />);
  const credits = await screen.findAllByRole("link", { name: /powered by CoinGecko API/ });
  expect(credits[0]).toHaveAttribute("href", "https://www.coingecko.com/en/api");
});

test("plays the intro once per session without a skip button, and Escape still ends it", async () => {
  sessionStorage.clear();
  serve(responses);
  render(<App />);
  const intro = screen.getByRole("dialog", { name: /opening sequence/ });
  expect(intro).toHaveFocus();
  expect(screen.queryByRole("button", { name: /skip/i })).not.toBeInTheDocument();
  fireEvent.keyDown(window, { key: "Escape" });
  expect(sessionStorage.getItem("payday.intro.seen")).toBe("1");
  await vi.waitFor(() => expect(screen.queryByRole("dialog", { name: /opening sequence/ })).not.toBeInTheDocument());
});

test("navigates to a view by hash", async () => {
  serve(responses);
  window.location.hash = "#/verification";
  render(<App />);
  expect(await screen.findByRole("heading", { level: 1, name: /second model agrees/ })).toBeInTheDocument();
});
