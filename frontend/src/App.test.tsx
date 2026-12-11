import { render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { App } from "./App";

const responses: Record<string, unknown> = {
  "/api/cases": [
    { id: "a", title: "JIP-41 case", mode: "live", as_of: "2026-12-11T12:18:07Z", obligations: 3, has_ground_truth: false },
    { id: "b", title: "JIP-5 case", mode: "replay", as_of: "2024-08-20T06:57:00Z", obligations: 1, has_ground_truth: true },
  ],
  "/api/cases/a/audit": { case_id: "a", open_obligation_ids: ["x"], issues: [{ obligation_id: "x", code: "not_approved", message: "m" }] },
  "/api/cases/b/audit": { case_id: "b", open_obligation_ids: ["y"], issues: [] },
};

afterEach(() => vi.unstubAllGlobals());

test("lists cases with their audit status", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => new Response(JSON.stringify(responses[url]), { status: 200 })),
  );
  render(<App />);
  expect(await screen.findByText("JIP-41 case")).toBeInTheDocument();
  expect(await screen.findByText(/1 blocking issues/)).toBeInTheDocument();
  expect(await screen.findByText(/no blocking issues/)).toBeInTheDocument();
});

test("reports an unreachable backend", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response("", { status: 503 })));
  render(<App />);
  expect(await screen.findByRole("alert")).toHaveTextContent("503");
});
