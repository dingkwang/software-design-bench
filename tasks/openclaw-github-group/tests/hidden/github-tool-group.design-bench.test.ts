import { describe, expect, it } from "vitest";
import { listCoreToolSections, resolveCoreToolProfilePolicy } from "./tool-catalog.js";
import { isToolAllowedByPolicies } from "./tool-policy-match.js";

const github = ["github_identity_status", "github_publish"];
const allowed = (tool: string, ...policies: Parameters<typeof isToolAllowedByPolicies>[1]) =>
  isToolAllowedByPolicies(tool, policies);

describe("design bench: group:github", () => {
  it.each(github)("%s follows group:github", (tool) => {
    const coding = resolveCoreToolProfilePolicy("coding");
    expect(allowed(tool, coding)).toBe(true);
    expect(allowed(tool, coding, { deny: ["group:github"] })).toBe(false);
    expect(allowed(tool, { allow: ["group:github"] })).toBe(true);
  });

  it.each(github)("%s keeps its other groups and profiles", (tool) => {
    const coding = resolveCoreToolProfilePolicy("coding");
    expect(allowed(tool, coding, { deny: ["group:sessions"] })).toBe(false);
    expect(allowed(tool, { allow: ["group:sessions"] })).toBe(true);
    expect(allowed(tool, { allow: ["group:openclaw"] })).toBe(true);
    expect(allowed(tool, resolveCoreToolProfilePolicy("messaging"))).toBe(false);
    expect(allowed(tool, resolveCoreToolProfilePolicy("minimal"))).toBe(false);
  });

  it("covers only the GitHub tools", () => {
    const others = listCoreToolSections({ swarmEnabled: true })
      .flatMap((section) => section.tools.map((tool) => tool.id))
      .filter((id) => !github.includes(id));
    expect(others).toContain("sessions_spawn");
    expect(others.filter((id) => allowed(id, { allow: ["group:github"] }))).toEqual([]);
    expect(others.filter((id) => !allowed(id, { deny: ["group:github"] }))).toEqual([]);
  });

  it("lists each GitHub tool once in the catalog", () => {
    const ids = listCoreToolSections().flatMap((section) => section.tools.map((tool) => tool.id));
    for (const tool of github) {
      expect(ids.filter((id) => id === tool)).toHaveLength(1);
    }
  });
});
