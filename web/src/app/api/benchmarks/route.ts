import { connection } from "next/server";
import { listRuns, resultsDirFromEnv } from "@/lib/benchmarks";

export async function GET() {
  await connection();
  return Response.json(await listRuns(resultsDirFromEnv()), { headers: { "Cache-Control": "no-store" } });
}
