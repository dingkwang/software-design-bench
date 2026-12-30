// Behavior tests: timestamps of session log entries.
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { loadSessionLogs } from "./session-cost-usage.js";

const T1 = Date.parse("2026-02-21T17:46:00.000Z");
const T2 = Date.parse("2026-02-21T17:47:00.000Z");
let dir = "";

beforeEach(async () => {
  dir = await fs.mkdtemp(path.join(os.tmpdir(), "design-bench-"));
});
afterEach(async () => {
  await fs.rm(dir, { recursive: true, force: true });
});

async function load(entries: Array<{ at?: unknown; nested?: unknown; text: string }>) {
  const sessionFile = path.join(dir, "s.jsonl");
  const lines = entries.map(({ at, nested, text }) =>
    JSON.stringify({
      type: "message",
      ...(at === undefined ? {} : { timestamp: at }),
      message: { role: "user", content: text, ...(nested === undefined ? {} : { timestamp: nested }) },
    }),
  );
  await fs.writeFile(sessionFile, lines.join("\n"), "utf-8");
  return (await loadSessionLogs({ sessionFile }))?.map((e) => [e.content, e.timestamp]);
}

describe("loadSessionLogs timestamps", () => {
  it("uses 0 when nothing is valid", async () => {
    expect(await load([{ at: "not a date", text: "a" }])).toEqual([["a", 0]]);
    expect(await load([{ text: "a" }])).toEqual([["a", 0]]);
    expect(await load([{ at: "not a date", nested: "also not", text: "a" }])).toEqual([["a", 0]]);
    expect(await load([{ at: "not a date", nested: 1e20, text: "a" }])).toEqual([["a", 0]]);
  });

  it("falls back to the message timestamp", async () => {
    expect(await load([{ at: "not a date", nested: T1, text: "a" }])).toEqual([["a", T1]]);
    expect(await load([{ nested: T1, text: "a" }])).toEqual([["a", T1]]);
  });

  it("prefers a valid line timestamp and sorts by time", async () => {
    const entries = [
      { at: new Date(T2).toISOString(), nested: 5, text: "late" },
      { at: "broken", nested: T1, text: "early" },
      { at: "broken", text: "unknown" },
    ];
    expect(await load(entries)).toEqual([
      ["unknown", 0],
      ["early", T1],
      ["late", T2],
    ]);
  });
});
