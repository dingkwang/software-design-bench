import fs from "node:fs/promises";
import path from "node:path";
import { afterEach, expect, it } from "vitest";
import {
  readExecApprovalsConfigRow,
  writeExecApprovalsConfigRow,
} from "../infra/exec-approvals-sqlite.js";
import {
  closeOpenClawStateDatabaseForTest,
  openOpenClawStateDatabase,
} from "../state/openclaw-state-db.js";
import { runDoctorConfigPreflight } from "./doctor-config-preflight.js";
import { withDoctorConfigPreflightHome } from "./doctor-config-preflight.test-support.js";

afterEach(() => closeOpenClawStateDatabaseForTest());

const policy = (security: "deny" | "full") => ({ version: 1 as const, defaults: { security }, agents: {} });
const exists = (file: string) => fs.access(file).then(() => true, () => false);

async function repair(canonical: "deny" | "full", brokenApprovals = false) {
  return await withDoctorConfigPreflightHome(async (home) => {
    const stateDir = path.join(home, ".openclaw");
    const approvalsPath = path.join(stateDir, "exec-approvals.json");
    const nodeHostPath = path.join(stateDir, "node.json");
    await fs.writeFile(
      path.join(stateDir, "openclaw.json"),
      JSON.stringify({ agents: { entries: { main: {} } }, plugins: { enabled: false } }),
    );
    writeExecApprovalsConfigRow({ db: openOpenClawStateDatabase().db, file: policy(canonical) });
    const legacy = brokenApprovals ? "not json\n" : JSON.stringify(policy("full"));
    await fs.writeFile(approvalsPath, legacy);
    await fs.writeFile(nodeHostPath, JSON.stringify({ version: 1, nodeId: "doctor-node" }));
    const warnings: string[] = [];
    let error: unknown;
    try {
      const result = await runDoctorConfigPreflight({
        observe: false,
        invalidConfigNote: false,
        doctorOnlyStateMigrations: true,
      });
      warnings.push(...result.stateMigrationStepReceipts.flatMap((receipt) => receipt.warnings));
    } catch (caught) {
      error = caught;
    }
    return {
      error,
      warnings: warnings.join("\n"),
      legacyKept: (await exists(approvalsPath)) && (await fs.readFile(approvalsPath, "utf8")) === legacy,
      nodeHostImported: !(await exists(nodeHostPath)),
      canonical: JSON.parse(readExecApprovalsConfigRow(openOpenClawStateDatabase().db)!.raw_json),
    };
  });
}

it("keeps both policies, warns, and continues with the later repairs", async () => {
  const run = await repair("deny");
  expect(run.error).toBeUndefined();
  expect(run.warnings).toContain("Conflicting legacy exec approvals remain");
  expect(run).toMatchObject({
    legacyKept: true,
    nodeHostImported: true,
    canonical: { defaults: { security: "deny" } },
  });
});

it("still stops at an approvals file that cannot be read", async () => {
  const run = await repair("deny", true);
  expect(run).toMatchObject({ legacyKept: true, nodeHostImported: false });
});
