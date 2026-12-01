import { mkdtempSync, copyFileSync, writeFileSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { getRun, listRuns } from "@/lib/benchmarks";
import { isBenchmarkRun } from "@/lib/benchtypes";

const FIX = path.resolve(__dirname, "../../../../fixtures/benchmarks");
const SCHEMA = path.resolve(__dirname, "../../../../config/schemas/benchmark-run.schema.json");

function dir() {
  const d = mkdtempSync(path.join(tmpdir(), "bench-"));
  for (const f of ["synthetic-baseline.json", "synthetic-candidate.json"]) {
    const run = JSON.parse(readFileSync(path.join(FIX, f), "utf8"));
    copyFileSync(path.join(FIX, f), path.join(d, `${run.run_id}.json`));
  }
  return d;
}

describe("benchmark files", () => {
  it("lists valid runs and reports invalid files without failing", async () => {
    const d = dir();
    writeFileSync(path.join(d, "broken.json"), "{not json");
    writeFileSync(path.join(d, "other.json"), JSON.stringify({ schema_version: "9" }));
    const l = await listRuns(d);
    if (l.state !== "ok") throw new Error(l.state);
    expect(l.runs).toHaveLength(2);
    expect(l.runs[0].source_kind).toBe("synthetic");
    expect(l.invalid.map((i) => i.file).sort()).toEqual(["broken.json", "other.json"]);
  });

  it("reads only listed ids (no traversal) and reports not_configured", async () => {
    const d = dir();
    const id = (await listRuns(d) as { runs: { run_id: string }[] }).runs[0].run_id;
    expect((await getRun(d, id))?.run_id).toBe(id);
    expect(await getRun(d, "../etc/passwd")).toBeNull();
    expect(await getRun(d, "missing-run")).toBeNull();
    expect(await listRuns(null)).toEqual({ state: "not_configured" });
  });

  it("the guard and the exported JSON Schema agree on required keys", () => {
    const schema = JSON.parse(readFileSync(SCHEMA, "utf8"));
    const run = JSON.parse(readFileSync(path.join(FIX, "synthetic-baseline.json"), "utf8"));
    expect(isBenchmarkRun(run)).toBe(true);
    for (const key of schema.required as string[]) expect(run).toHaveProperty(key);
    expect(isBenchmarkRun({ ...run, points: [] })).toBe(false);
  });
});
