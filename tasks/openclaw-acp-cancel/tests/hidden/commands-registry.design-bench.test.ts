import { beforeEach, describe, expect, it } from "vitest";
import { setActivePluginRegistry } from "../plugins/runtime.js";
import { createTestRegistry } from "../test-utils/channel-plugins.js";
import type { CommandTurnContext } from "./command-turn-context.js";
import { isActiveRunSafeCommandTurn } from "./commands-registry.js";

const turn = (commandName: string, body: string, authorized: boolean): CommandTurnContext =>
  ({ kind: "text-slash", source: "text", commandName, body, authorized }) as CommandTurnContext;

beforeEach(() => setActivePluginRegistry(createTestRegistry([])));

describe("typed commands beside an active run", () => {
  it.each([
    ["acp", "/acp cancel", true],
    ["acp", "/ACP CANCEL agent:main:acp:other", true],
    ["acp", "  /acp   cancel  ", true],
    ["acp", "/acp sessions", true],
    ["acp", "/acp help", true],
    ["acp", "/acp", true],
    ["acp", "/acp steer go on", false],
    ["acp", "/acp steer cancel", false],
    ["acp", "/acp close", false],
    ["acp", "/acp spawn codex", false],
    ["acp", "/acp status", false],
    ["acp", "/acp doctor", false],
    ["acp", "/acp set-mode plan", false],
    ["acp", "/acp cancelled", false],
    ["login", "/login cancel", true],
    ["login", "/login CANCEL", true],
    ["login", "/login openai", false],
    ["login", "/login", false],
    ["stop", "/stop", true],
  ] as const)("%s: %s -> %s", (name, body, expected) => {
    for (const authorized of [true, false]) {
      expect(isActiveRunSafeCommandTurn({ commandTurn: turn(name, body, authorized), cfg: {} })).toBe(
        authorized && expected,
      );
    }
  });
});
