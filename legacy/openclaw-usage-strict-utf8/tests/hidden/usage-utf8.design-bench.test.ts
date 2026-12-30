// Behavior tests: usage responses that are not valid UTF-8.
import { describe, expect, it } from "vitest";
import { fetchAnthropicUsage, resolveAnthropicUsageAuth } from "../anthropic/usage.js";
import { fetchOpenAIUsage, resolveOpenAIUsageAuth } from "../openai/usage.js";
import { fetchOpenRouterUsage } from "../openrouter/usage.js";
import { fetchVeniceUsage } from "./usage.js";

type Body = "good" | "bad-utf8" | "bad-json";

// MARK in the JSON is replaced by "é", or by one byte that is never valid UTF-8.
function response(payload: unknown, body: Body): Response {
  if (body === "bad-json") {
    return new Response("{nope", { status: 200 });
  }
  const [head, tail] = JSON.stringify(payload).split("MARK");
  const enc = new TextEncoder();
  const mark = body === "good" ? enc.encode("é") : new Uint8Array([0xff]);
  return new Response(new Uint8Array([...enc.encode(head), ...mark, ...enc.encode(tail)]), {
    status: 200,
  });
}

const urlOf = (input: string | URL | Request) =>
  new URL(input instanceof Request ? input.url : input).pathname;
const asFetch = (fn: (path: string) => Response) =>
  (async (input: string | URL | Request) => fn(urlOf(input))) as unknown as typeof fetch;

async function anthropic(body: Body) {
  const auth = await resolveAnthropicUsageAuth({
    config: {},
    env: { ANTHROPIC_ADMIN_API_KEY: "sk-ant-admin-test" },
    provider: "anthropic",
    resolveApiKeyFromConfigAndStore: () => undefined,
    resolveOAuthToken: async () => null,
  });
  return await fetchAnthropicUsage({
    config: {},
    env: {},
    provider: "anthropic",
    token: (auth as { token: string }).token,
    timeoutMs: 5_000,
    fetchFn: asFetch(() => response({ data: [], has_more: false, note: "MARK" }, body)),
  });
}

async function openai(body: Body) {
  const auth = await resolveOpenAIUsageAuth({
    config: {},
    env: { OPENAI_ADMIN_KEY: "sk-admin-test" },
    provider: "openai",
    resolveApiKeyFromConfigAndStore: () => undefined,
    resolveOAuthToken: async () => null,
  });
  return await fetchOpenAIUsage({
    config: {},
    env: {},
    provider: "openai",
    token: (auth as { token: string }).token,
    timeoutMs: 5_000,
    fetchFn: asFetch(() => response({ data: [], has_more: false, note: "MARK" }, body)),
  });
}

const openrouter = (key: Body, credits: Body = "good") =>
  fetchOpenRouterUsage({
    token: "t",
    timeoutMs: 5_000,
    fetchFn: asFetch((p) =>
      p.endsWith("/credits")
        ? response({ data: { total_credits: 10, total_usage: 2, note: "MARK" } }, credits)
        : response({ data: { label: "ProdMARK", usage: 2.5 } }, key),
    ),
  });

const venice = (body: Body) =>
  fetchVeniceUsage({
    token: "t",
    timeoutMs: 5_000,
    fetchFn: asFetch(() => response({ balances: { usd: 8.5 }, note: "MARK" }, body)),
  });

describe("usage responses that are not valid UTF-8", () => {
  it.each([
    ["Anthropic", anthropic],
    ["OpenAI", openai],
    ["OpenRouter", (b: Body) => openrouter(b, b)],
    ["Venice", venice],
  ])("%s treats them like malformed JSON", async (_name, run) => {
    const malformed = await run("bad-json");
    expect(malformed.error).toBeTruthy();
    expect(await run("bad-utf8")).toEqual(malformed);
    expect((await run("good")).error).toBeUndefined();
  });

  it("keeps the good OpenRouter endpoint", async () => {
    const snapshot = await openrouter("bad-utf8");
    expect(snapshot.plan).toBeUndefined();
    expect(snapshot.billing).toEqual([
      { type: "balance", label: "Account balance", amount: 8, unit: "USD" },
      { type: "spend", label: "Account usage", amount: 2, unit: "USD" },
    ]);
  });

  it("keeps valid non-ASCII text", async () => {
    expect(JSON.stringify(await openrouter("good"))).toContain("Prodé");
  });

  it("keeps the size limit", async () => {
    const big = await fetchVeniceUsage({
      token: "t",
      timeoutMs: 5_000,
      fetchFn: asFetch(() => Response.json({ balances: { usd: 1 }, pad: "x".repeat(1024 * 1024) })),
    });
    expect(big.error).toBe("Malformed usage response");
  });
});
