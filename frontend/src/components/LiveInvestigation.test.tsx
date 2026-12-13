import { afterEach, expect, test, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { api } from "../api/client";
import { LiveInvestigation } from "./LiveInvestigation";

afterEach(() => vi.restoreAllMocks());

test.each([true, false])("only offers a metered run with investigation access %s", async (investigations) => {
  vi.spyOn(api, "availability").mockResolvedValue({ reads: true, investigations });
  render(<LiveInvestigation report={() => null} />);
  expect(await screen.findByText("Enable provider reads")).toBeInTheDocument();
  expect(!!screen.queryByText(/Start live run/)).toBe(investigations);
});

test("a failed availability check cannot expose live controls", async () => {
  vi.spyOn(api, "availability").mockRejectedValue(new Error("offline"));
  render(<LiveInvestigation report={() => null} />);
  expect(await screen.findByText(/Replay any run below/)).toBeInTheDocument();
  expect(screen.queryByText("Enable provider reads")).toBeNull();
});
