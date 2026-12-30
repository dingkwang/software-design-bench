import { Type } from "typebox";
import { afterEach, expect, it } from "vitest";
import { captureAgent, makeCall } from "../../packages/agent-core/src/agent-loop.test-support.js";
import { createReadTool } from "./sessions/tools/read.js";
import type { ToolSearchCatalogRef } from "./tool-search-types.js";
import {
  clearToolSearchCatalog,
  createToolSearchCatalogRef,
  createToolSearchTools,
  resolveToolSearchConfig,
} from "./tool-search.js";
import { applyAgentToolSurfaceCatalog } from "./tool-surface-plan.js";
import { createAgentsWaitTool } from "./tools/agents-wait-tool.js";
import type { AnyAgentTool } from "./tools/common.js";
import { createSubagentsTool } from "./tools/subagents-tool.js";

const refs: ToolSearchCatalogRef[] = [];
afterEach(() => {
  refs.splice(0).forEach((catalogRef) => clearToolSearchCatalog({ catalogRef }));
});

function surface(mode: "tools" | "directory", executed: string[] = []) {
  const catalogRef = createToolSearchCatalogRef();
  refs.push(catalogRef);
  const ctx = { config: { tools: { toolSearch: { mode } } }, catalogRef };
  const record = (name: string) => async () => {
    executed.push(name);
    return { content: [{ type: "text" as const, text: `${name} ok` }], details: {} };
  };
  const lookup: AnyAgentTool = {
    name: "design_bench_lookup",
    label: "Lookup",
    description: "Look up one record.",
    parameters: Type.Object({}),
    execute: record("design_bench_lookup"),
  };
  const { tools } = applyAgentToolSurfaceCatalog({
    ...ctx,
    toolSearchRuntimeConfig: ctx.config,
    toolSearchConfig: resolveToolSearchConfig(ctx.config),
    codeModeControlsEnabled: false,
    tools: [
      ...createToolSearchTools(ctx),
      createReadTool("/workspace/design-bench"),
      { ...createAgentsWaitTool({}), execute: record("agents_wait") },
      createSubagentsTool(),
      lookup,
    ],
  });
  return { tools, sent: tools.map((tool) => tool.name) };
}

it.each(["tools", "directory"] as const)("%s mode sends the polling tools directly", (mode) => {
  const { sent } = surface(mode);
  expect(sent).toEqual(expect.arrayContaining(["read", "agents_wait", "subagents"]));
  expect(sent.filter((name) => name === "agents_wait")).toHaveLength(1);
  expect(sent).not.toContain("design_bench_lookup");
});

const answer = [{ type: "text" as const, text: "finished" }];
const turns = (count: number, name: string, args: Record<string, unknown>) =>
  Array.from({ length: count }, (_, index) => [
    { ...makeCall(name, `${name}-${index}`), arguments: args },
  ]);

it("lets the model poll agents_wait 25 times", async () => {
  const executed: string[] = [];
  const { agent } = captureAgent(surface("tools", executed).tools, {}, [
    ...turns(25, "agents_wait", { ids: ["child-1"], timeoutSeconds: 30 }),
    answer,
  ]);
  await agent.prompt("start");
  expect(executed).toHaveLength(25);
  expect(agent.state.messages.at(-1)).toMatchObject({ role: "assistant", stopReason: "stop" });
});

it("still stops another tool that is repeated through dispatch_action", async () => {
  const executed: string[] = [];
  const { agent } = captureAgent(surface("tools", executed).tools, {}, [
    ...turns(25, "dispatch_action", { id: "design_bench_lookup", args: {} }),
    answer,
  ]);
  await agent.prompt("start");
  expect(executed).toHaveLength(19);
  expect(agent.state.messages.at(-1)).toMatchObject({ role: "assistant", stopReason: "error" });
});
