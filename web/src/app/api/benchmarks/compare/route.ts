import { connection } from "next/server";
import { compareRuns } from "@/lib/benchcompare";
import { getRun, resultsDirFromEnv } from "@/lib/benchmarks";

export async function GET(request: Request) {
  await connection();
  const url = new URL(request.url);
  const dir = resultsDirFromEnv();
  const [base, cand] = await Promise.all([getRun(dir, url.searchParams.get("base") ?? ""), getRun(dir, url.searchParams.get("cand") ?? "")]);
  if (!base || !cand) return Response.json({ state: "error", message: "unknown run" }, { status: 404 });
  return Response.json({ state: "ok", base, cand, comparison: compareRuns(base, cand) }, { headers: { "Cache-Control": "no-store" } });
}
