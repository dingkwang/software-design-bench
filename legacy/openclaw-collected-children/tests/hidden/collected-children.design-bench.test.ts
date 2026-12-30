import { expect, it } from "vitest";
import { withOpenClawTestState } from "../../test-utils/openclaw-test-state.js";
import {
  hasAcceptedSessionSpawn,
  hasOwedSessionSpawn,
  mergeAcceptedSessionSpawnsForRun,
} from "../accepted-session-spawn.js";
import { createOperationalRunInstanceRef } from "../operational-run-instance.js";
import { persistRegistryFixture } from "../subagents/registry/subagent-registry-state.fixture.test-support.js";
import { createAgentsWaitTool } from "./agents-wait-tool.js";
import { collectorRun } from "./agents-wait-tool.test-support.js";
import { withGatewayToolCallerIdentity } from "./gateway-caller-context.js";

const key = "agent:main:main";
const child = (id: string, status?: "done" | "failed") => ({
  ...collectorRun(id, key),
  delivery: { status: "not_required" as const },
  completionRequesterSessionId: "parent",
  completionRequesterLifecycleRevision: "revision-1",
  ...(status ? { collectorCompletion: { status } } : {}),
  ...(status === "done" ? { completion: { required: false, resultText: "reviewed" } } : {}),
});
const receipt = (runId: string, expectsCompletionMessage = false) => ({
  runId,
  childSessionKey: `agent:worker:subagent:${runId}`,
  expectsCompletionMessage,
  collector: true as const,
});

async function owedAfterWait(accepted: ReturnType<typeof receipt>[], ids: string[]) {
  let settled: ReturnType<typeof mergeAcceptedSessionSpawnsForRun> = [];
  let otherRun: typeof settled = [];
  await withOpenClawTestState(
    { env: { OPENCLAW_TEST_READ_SUBAGENT_RUNS_FROM_SQLITE: "1" } },
    async () => {
      const children = [
        child("done-1", "done"),
        child("done-2", "done"),
        child("failed", "failed"),
        child("pending"),
      ];
      persistRegistryFixture(new Map(children.map((entry) => [entry.runId, entry])));
      const run = createOperationalRunInstanceRef("parent-run");
      const other = createOperationalRunInstanceRef("parent-run");
      mergeAcceptedSessionSpawnsForRun(run, accepted);
      mergeAcceptedSessionSpawnsForRun(other, accepted);
      const tool = createAgentsWaitTool({ agentSessionKey: key, agentId: "main" });
      await withGatewayToolCallerIdentity(
        { agentId: "main", sessionKey: key, operationalRunInstance: run },
        () => tool.execute("wait", { ids, timeoutSeconds: 0 }),
      );
      // A harness reports the same receipts again when the run ends.
      settled = mergeAcceptedSessionSpawnsForRun(run, accepted);
      otherRun = mergeAcceptedSessionSpawnsForRun(other);
    },
  );
  expect(hasAcceptedSessionSpawn(settled)).toBe(true);
  expect(settled.map((spawn) => spawn.runId)).toEqual(accepted.map((spawn) => spawn.runId));
  expect(hasOwedSessionSpawn(otherRun)).toBe(true);
  return hasOwedSessionSpawn(settled);
}

it("owes nothing after the run read the result of every child", async () => {
  expect(await owedAfterWait([receipt("done-1"), receipt("done-2")], ["done-1", "done-2"])).toBe(
    false,
  );
});

it("still owes a child whose result was not read", async () => {
  expect(await owedAfterWait([receipt("done-1"), receipt("done-2")], ["done-1"])).toBe(true);
});

it.each(["failed", "pending"])("still owes a %s child", async (id) => {
  expect(await owedAfterWait([receipt("done-1"), receipt(id)], ["done-1", id])).toBe(true);
});

it("still owes a completion message that the child has to send", async () => {
  expect(await owedAfterWait([receipt("done-1", true)], ["done-1"])).toBe(true);
});
