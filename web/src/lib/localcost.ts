/**
 * Local inference cost vs the OpenAI organization's effective price (ADR-023).
 *
 * Nothing here is a vendor price list. Local cost = measured GPU energy (DCGM board power, native
 * source) x operator-declared tariff and overhead, plus an optional declared fixed monthly cost,
 * prorated to the time actually covered by telemetry. OpenAI's rate is what this organization paid:
 * key-attributed cost / completion tokens from the Admin API, over the same days.
 */
import type { OpenAiReport } from "@/lib/openai";

export const COST_WINDOWS = [1, 7, 30] as const;
export const AVG_MONTH_SECONDS = (365.25 / 12) * 86400;

export type LocalCostConfig = {
  currency: string;
  energyPricePerKwh: number | null;
  energyOverhead: number; // e.g. 1.4 = +40% for CPU, cooling, PSU losses; 1 = GPU boards only
  fixedMonthly: number | null; // hardware amortization + hosting, declared
};

function positive(env: Record<string, string | undefined>, name: string, allowZero = false): number | null {
  const raw = env[name]?.trim();
  if (!raw) return null;
  const n = Number(raw);
  if (!Number.isFinite(n) || n < 0 || (!allowZero && n === 0)) throw new Error(`${name} must be a ${allowZero ? "non-negative" : "positive"} number`);
  return n;
}

export function localCostConfigFromEnv(env: Record<string, string | undefined> = process.env): LocalCostConfig {
  const currency = (env.LOCAL_COST_CURRENCY ?? "usd").trim().toLowerCase();
  if (!/^[a-z]{3}$/.test(currency)) throw new Error("LOCAL_COST_CURRENCY must be an ISO-4217 code");
  const overhead = positive(env, "LOCAL_ENERGY_OVERHEAD") ?? 1;
  if (overhead < 1) throw new Error("LOCAL_ENERGY_OVERHEAD must be >= 1 (1 = GPU boards only)");
  return {
    currency,
    energyPricePerKwh: positive(env, "LOCAL_ENERGY_PRICE_PER_KWH", true),
    energyOverhead: overhead,
    fixedMonthly: positive(env, "LOCAL_FIXED_MONTHLY_COST", true),
  };
}

const SK = 'source_kind="native"';
const tokens = (names: string[], days: number) => "sum(" + names.map((n) =>
  `label_replace(increase(${n}{${SK}}[${days}d]), "counter", "${n}", "", "")`).join(" or ") + ")";

/** Instant queries over the window. Subqueries at 1m: a minute without power data adds nothing. */
export function costQueries(days: number): Record<"energyJoules" | "coveredMinutes" | "inputTokens" | "outputTokens", string> {
  if (!(COST_WINDOWS as readonly number[]).includes(days)) throw new Error(`invalid window: ${days}`);
  const power = `sum(inferenceops:gpu_power_watts{${SK}})`;
  return {
    energyJoules: `sum_over_time((${power})[${days}d:1m]) * 60`,
    coveredMinutes: `count_over_time((${power})[${days}d:1m])`,
    inputTokens: tokens(["llamacpp:prompt_tokens_total", "vllm:prompt_tokens_total"], days),
    outputTokens: tokens(["llamacpp:tokens_predicted_total", "vllm:generation_tokens_total"], days),
  };
}

export type LocalUsage = { energyJoules: number | null; coveredMinutes: number | null; inputTokens: number | null; outputTokens: number | null };

export type OpenAiRate =
  | { state: "not_configured" | "error" | "no_usage" | "currency_mismatch"; message?: string }
  | { state: "ok"; cost: number; tokens: number; perMillion: number };

export type CostComparison = {
  days: number;
  currency: string;
  coverage: number | null; // fraction of the window with GPU power telemetry
  energyKwh: number | null;
  tokens: { input: number | null; output: number | null; total: number | null };
  local: {
    energyCost: number | null; // null: tariff not declared
    fixedCost: number | null; // null: not declared
    total: number | null; // null when neither part is declared
    perMillion: number | null; // null without tokens or without any declared cost
    partial: boolean; // true when only one of energy/fixed is declared
  };
  openai: OpenAiRate;
  equivalent: { openaiCost: number; difference: number } | null;
};

export function openAiRate(report: OpenAiReport | null, currency: string): OpenAiRate {
  if (!report || report.state === "not_configured") return { state: "not_configured" };
  if (report.state === "error") return { state: "error", message: report.message };
  const currencies = Object.keys(report.totalCost);
  if (currencies.length && !currencies.includes(currency)) return { state: "currency_mismatch", message: currencies.join(", ") };
  const cost = (report.totalCost[currency] ?? 0) - (report.unattributedCost[currency] ?? 0);
  const t = report.totals.inputTokens + report.totals.outputTokens;
  if (t <= 0 || cost <= 0) return { state: "no_usage" };
  return { state: "ok", cost, tokens: t, perMillion: (cost / t) * 1e6 };
}

export function compareCosts(cfg: LocalCostConfig, usage: LocalUsage, days: number, report: OpenAiReport | null): CostComparison {
  const windowMinutes = days * 1440;
  const covered = usage.coveredMinutes;
  const energyKwh = usage.energyJoules === null ? null : (usage.energyJoules / 3.6e6) * cfg.energyOverhead;
  const energyCost = energyKwh !== null && cfg.energyPricePerKwh !== null ? energyKwh * cfg.energyPricePerKwh : null;
  // Fixed cost is prorated to the covered time, so it matches the tokens actually measured.
  const fixedCost = cfg.fixedMonthly !== null && covered !== null ? cfg.fixedMonthly * (covered * 60) / AVG_MONTH_SECONDS : null;
  const total = energyCost === null && fixedCost === null ? null : (energyCost ?? 0) + (fixedCost ?? 0);
  const allTokens = usage.inputTokens === null && usage.outputTokens === null ? null : (usage.inputTokens ?? 0) + (usage.outputTokens ?? 0);
  const perMillion = total !== null && allTokens ? (total / allTokens) * 1e6 : null;
  const openai = openAiRate(report, cfg.currency);
  const equivalent = openai.state === "ok" && allTokens && total !== null
    ? { openaiCost: (allTokens / 1e6) * openai.perMillion, difference: (allTokens / 1e6) * openai.perMillion - total }
    : null;
  return {
    days, currency: cfg.currency,
    coverage: covered === null ? null : Math.min(1, covered / windowMinutes),
    energyKwh,
    tokens: { input: usage.inputTokens, output: usage.outputTokens, total: allTokens },
    local: { energyCost, fixedCost, total, perMillion, partial: (energyCost === null) !== (fixedCost === null) },
    openai, equivalent,
  };
}
