import { connection } from "next/server";
import { configFromEnv, instantQuery, rangeQuery } from "@/lib/prometheus";
import { SLO_INSTANT, SLO_RANGE, SLO_RANGE_SECONDS, SLO_STEP_SECONDS, buildSloView } from "@/lib/slo";

export async function GET() {
  await connection();
  const cfg = configFromEnv();
  const now = Date.now();
  const end = Math.floor(now / 1000);
  const ik = Object.keys(SLO_INSTANT) as (keyof typeof SLO_INSTANT)[];
  const rk = Object.keys(SLO_RANGE) as (keyof typeof SLO_RANGE)[];
  const [inst, rng] = await Promise.all([
    Promise.all(ik.map((k) => instantQuery(cfg, SLO_INSTANT[k]))),
    Promise.all(rk.map((k) => rangeQuery(cfg, SLO_RANGE[k], end - SLO_RANGE_SECONDS, end, SLO_STEP_SECONDS))),
  ]);
  const view = buildSloView(
    Object.fromEntries(ik.map((k, i) => [k, inst[i]])) as Parameters<typeof buildSloView>[0],
    Object.fromEntries(rk.map((k, i) => [k, rng[i]])) as Parameters<typeof buildSloView>[1],
    now,
  );
  return Response.json(view, { headers: { "Cache-Control": "no-store" } });
}
