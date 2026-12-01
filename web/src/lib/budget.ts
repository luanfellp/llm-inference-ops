import "server-only";
import { fetchMonthSpend, monthlyBudgetFromEnv, openAiConfigFromEnv, type Budget, type MonthSpend } from "@/lib/openai";

/** Month-to-date spend shared by /api/metrics and /api/openai; the Costs API is read at most every 5 min. */
const TTL_MS = 5 * 60 * 1000;
let cached: { at: number; spend: MonthSpend } | null = null;
let lastSuccessS: number | null = null;

export async function monthSpendCached(nowMs: number = Date.now()): Promise<{ spend: MonthSpend; lastSuccessS: number | null }> {
  if (cached && nowMs - cached.at < TTL_MS) return { spend: cached.spend, lastSuccessS };
  const spend = await fetchMonthSpend(openAiConfigFromEnv(), Math.floor(nowMs / 1000));
  if (spend.state === "ok") {
    cached = { at: nowMs, spend };
    lastSuccessS = Math.floor(nowMs / 1000);
  }
  return { spend, lastSuccessS };
}

export type BudgetView =
  | { state: "not_configured" }
  | { state: "invalid"; message: string }
  | { state: "error"; message: string }
  | {
      state: "ok"; budget: Budget; spent: number; usedRatio: number; projected: number | null; start: number; end: number;
      elapsed: number; // fraction of the UTC month already gone, 0..1 (pace reference for the bar)
      latestDay: number | null; // last day OpenAI has consolidated costs for (UTC s)
    };

/** Linear projection only once 10% of the month has elapsed (earlier it is mostly noise). */
export function budgetView(spend: MonthSpend, budget: Budget | null, nowS: number): BudgetView {
  if (!budget) return { state: "not_configured" };
  if (spend.state === "not_configured") return { state: "not_configured" };
  if (spend.state === "error") return { state: "error", message: spend.message };
  const spent = spend.spend[budget.currency] ?? 0;
  const elapsed = Math.min(1, Math.max(0, (nowS - spend.start) / (spend.end - spend.start)));
  return { state: "ok", budget, spent, usedRatio: spent / budget.amount,
    projected: elapsed >= 0.1 ? spent / elapsed : null, start: spend.start, end: spend.end,
    elapsed, latestDay: spend.latestDay };
}

export async function currentBudgetView(nowMs: number = Date.now()): Promise<BudgetView> {
  let budget: Budget | null;
  try {
    budget = monthlyBudgetFromEnv();
  } catch (err) {
    return { state: "invalid", message: err instanceof Error ? err.message : "invalid budget" };
  }
  if (!budget) return { state: "not_configured" };
  const { spend } = await monthSpendCached(nowMs);
  return budgetView(spend, budget, Math.floor(nowMs / 1000));
}
