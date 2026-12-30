import "./worker-session-tool-executor.test-support.js";
import { describe, expect, it, vi } from "vitest";
import { createSubagentsTool } from "../../agents/tools/subagents-tool.js";
import { createWorkerGatewayToolProxies } from "../../worker/worker-gateway-tools.js";

const { workerSessionToolTestMocks, SOURCE, installWorkerSessionToolTestFixture } =
  await import("./worker-session-tool-executor.test-support.js");

type GatewayClient = Parameters<typeof createWorkerGatewayToolProxies>[1];

describe("time a worker allows for a Gateway tool call", () => {
  const getFixture = installWorkerSessionToolTestFixture(workerSessionToolTestMocks());

  async function deadline(name: string, args: Record<string, unknown>) {
    const { setEntry, placements, sourceClaim, identity, createToolRuntime } = getFixture();
    setEntry(SOURCE.sessionKey, SOURCE.sessionId);
    await placements.authorizeWorkerTurnTools(sourceClaim, ["subagents", "sessions_send"]);
    const runtime = createToolRuntime({
      prepareTools: async (tools) => [...tools, createSubagentsTool()],
    });
    const invokeGatewayTool = vi.fn<GatewayClient["invokeGatewayTool"]>(async () => ({
      type: "res",
      id: "response",
      ok: true,
      payload: { content: [] },
    }));
    const proxies = createWorkerGatewayToolProxies(await runtime.getSurface(identity), {
      invokeGatewayTool,
      cancelGatewayTool: vi.fn<GatewayClient["cancelGatewayTool"]>(),
    });
    await proxies.find((tool) => tool.name === name)!.execute("call", args);
    // Without a value the connection applies its own 30 second default, and never less than that.
    return Math.max(30_000, invokeGatewayTool.mock.calls[0]?.[1]?.timeoutMs ?? 0);
  }

  it.each([
    [undefined, 30],
    [31, 31],
    [45, 45],
    [60, 60],
  ])("outlives a subagents wait of %s seconds", async (timeoutSeconds, seconds) => {
    const allowed = await deadline("subagents", { action: "wait", runIds: ["run-1"], timeoutSeconds });
    expect(allowed).toBeGreaterThanOrEqual((seconds + 5) * 1_000);
  });

  it("keeps the time of other tools", async () => {
    expect(await deadline("sessions_send", { sessionKey: "x", message: "hi", timeoutSeconds: 10 })).toBe(70_000);
  });
});
