import "server-only";
import { readFile, readdir, stat } from "node:fs/promises";
import path from "node:path";
import { isBenchmarkRun, summarize, type BenchmarkRun, type RunSummary } from "@/lib/benchtypes";

/**
 * Benchmark records on disk (ADR-025): one JSON per run in BENCHMARK_RESULTS_DIR, read only by the
 * server. Ids are validated and must be one of the listed files (no path traversal); oversized or
 * invalid files are reported, never fatal.
 */
export const MAX_FILE_BYTES = 1024 * 1024;
const ID_RE = /^[a-z0-9][a-z0-9-]{0,62}$/;

export type Listing =
  | { state: "not_configured" }
  | { state: "error"; message: string }
  | { state: "ok"; runs: RunSummary[]; invalid: { file: string; reason: string }[] };

const cache = new Map<string, { mtimeMs: number; run: BenchmarkRun | null; reason?: string }>();

export function resultsDirFromEnv(env: Record<string, string | undefined> = process.env): string | null {
  return env.BENCHMARK_RESULTS_DIR?.trim() || null;
}

async function load(file: string): Promise<{ run: BenchmarkRun | null; reason?: string }> {
  const s = await stat(file);
  const hit = cache.get(file);
  if (hit && hit.mtimeMs === s.mtimeMs) return hit;
  let entry: { mtimeMs: number; run: BenchmarkRun | null; reason?: string };
  if (s.size > MAX_FILE_BYTES) {
    entry = { mtimeMs: s.mtimeMs, run: null, reason: "file too large" };
  } else {
    try {
      const data: unknown = JSON.parse(await readFile(file, "utf8"));
      entry = isBenchmarkRun(data) && `${data.run_id}.json` === path.basename(file)
        ? { mtimeMs: s.mtimeMs, run: data }
        : { mtimeMs: s.mtimeMs, run: null, reason: "not a BenchmarkRun 1.0 (or file name differs from run_id)" };
    } catch {
      entry = { mtimeMs: s.mtimeMs, run: null, reason: "invalid JSON" };
    }
  }
  cache.set(file, entry);
  return entry;
}

async function runFiles(dir: string): Promise<string[]> {
  const names = await readdir(dir);
  return names.filter((n) => n.endsWith(".json") && ID_RE.test(n.slice(0, -5))).sort();
}

export async function listRuns(dir: string | null): Promise<Listing> {
  if (!dir) return { state: "not_configured" };
  try {
    const runs: RunSummary[] = [];
    const invalid: { file: string; reason: string }[] = [];
    for (const name of await runFiles(dir)) {
      const { run, reason } = await load(path.join(dir, name));
      if (run) runs.push(summarize(run));
      else invalid.push({ file: name, reason: reason ?? "invalid" });
    }
    runs.sort((a, b) => b.started_at.localeCompare(a.started_at));
    return { state: "ok", runs, invalid };
  } catch {
    return { state: "error", message: "benchmark results directory is not readable" };
  }
}

export async function getRun(dir: string | null, id: string): Promise<BenchmarkRun | null> {
  if (!dir || !ID_RE.test(id)) return null;
  const name = `${id}.json`;
  if (!(await runFiles(dir).catch(() => [] as string[])).includes(name)) return null;
  return (await load(path.join(dir, name))).run;
}
