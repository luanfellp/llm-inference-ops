import { parseParams, snapshotFor } from "@/lib/server";

export async function GET(request: Request) {
  const snap = await snapshotFor(parseParams(new URL(request.url)));
  return Response.json(snap, { headers: { "Cache-Control": "no-store" } });
}
