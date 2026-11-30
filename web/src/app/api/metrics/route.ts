import { connection } from "next/server";
import { monthSpendCached } from "@/lib/budget";
import { monthlyBudgetFromEnv, renderOpenAiMetrics } from "@/lib/openai";

/** Prometheus scrape endpoint (behind the console's Basic auth) for the OpenAI budget alerts. */
export async function GET() {
  await connection(); // always dynamic: never prerender a scrape response
  const { spend, lastSuccessS } = await monthSpendCached();
  let body: string;
  try {
    body = renderOpenAiMetrics(spend, monthlyBudgetFromEnv(), lastSuccessS);
  } catch (err) {
    // Invalid budget configuration: fail the scrape loudly instead of exporting a wrong ceiling.
    return new Response(`${err instanceof Error ? err.message : "invalid budget"}\n`, { status: 500 });
  }
  return new Response(body, { headers: { "Content-Type": "text/plain; version=0.0.4; charset=utf-8", "Cache-Control": "no-store" } });
}
