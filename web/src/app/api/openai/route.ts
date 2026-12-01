import { PERIODS } from "@/lib/openai";
import { openAiReportCached } from "@/lib/openaiCache";

export async function GET(request: Request) {
  const raw = Number(new URL(request.url).searchParams.get("days") ?? 7);
  const days = (PERIODS as readonly number[]).includes(raw) ? raw : 7;
  const { report, at } = await openAiReportCached(days);
  return Response.json({ ...report, cachedAt: at }, { headers: { "Cache-Control": "no-store" } });
}
