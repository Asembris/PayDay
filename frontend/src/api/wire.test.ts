import { afterEach, expect, test, vi } from "vitest";
import { parseWire } from "./json";
import { streamInvestigation } from "./live";
import { fromRaw } from "../lib/format";

afterEach(() => vi.unstubAllGlobals());

test("keeps u64 and negative integer tokens exact without changing quoted text", () => {
  const [raw, neg, safe, text] = parseWire<[string, string, number, string]>(
    '[18446744073709551615,-9007199254740993,9007199254740991,"quoted \\"18446744073709551615\\""]');
  expect(fromRaw(raw, 9)).toBe("18446744073.709551615");
  expect(neg).toBe("-9007199254740993");
  expect(safe).toBe(Number.MAX_SAFE_INTEGER);
  expect(text).toBe('quoted "18446744073709551615"');
  expect(() => fromRaw(Number(raw), 9)).toThrow();
});

test("reads fragmented NDJSON and keeps terminal balance precision", async () => {
  const parts = ['{"run_id":"r","seq":0,"phase":"planning"}\n{"run_id":"r","seq":1,"phase":"revi',
    'sing"}\n{"run_id":"r","status":"investigated","trace":[],"raw":210150709070881107}'];
  const body = new ReadableStream({ start(c) { parts.forEach(p => c.enqueue(new TextEncoder().encode(p))); c.close(); } });
  vi.stubGlobal("fetch", vi.fn(async () => new Response(body)));
  const event = vi.fn();
  const result = await streamInvestigation({ treasury: "test" }, new AbortController().signal, event);
  expect(event.mock.calls.map(([e]) => e.phase)).toEqual(["planning", "revising"]);
  expect(result).toHaveProperty("raw", "210150709070881107");
});

test("rejects a truncated run without retrying a billable request", async () => {
  const fetch = vi.fn(async () => new Response('{"run_id":"r","seq":1,"phase":"finished"}\n'));
  vi.stubGlobal("fetch", fetch);
  await expect(streamInvestigation({ proposal: "test" }, new AbortController().signal, vi.fn())).rejects.toThrow("interrupted");
  expect(fetch).toHaveBeenCalledTimes(1);
});
