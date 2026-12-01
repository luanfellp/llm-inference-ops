import "server-only";

/**
 * OpenAI organization usage and costs per API key, read server-side with an Admin API key.
 * Endpoints (developers.openai.com API reference): /v1/organization/usage/completions,
 * /v1/organization/costs, /v1/organization/projects and /projects/{id}/api_keys.
 * The admin key never leaves the server and is never echoed in errors. Costs are OpenAI's own
 * figures (grouped by api_key_id), not estimates.
 */

export type OpenAiConfig = { adminKey: string; baseUrl: string; timeoutMs: number };
export type Money = Record<string, number>; // currency (lowercase ISO-4217) → amount

export type KeyModelUsage = { model: string; requests: number; inputTokens: number; outputTokens: number };
export type KeyReport = {
  id: string;
  name: string | null; // null: key seen in usage but not listed (deleted or another org scope)
  redacted: string | null;
  project: string | null;
  lastUsedAt: number | null;
  ownerType: string | null;
  requests: number;
  inputTokens: number;
  outputTokens: number;
  cachedTokens: number;
  cost: Money;
  models: KeyModelUsage[];
};

export type OpenAiReport =
  | { state: "not_configured" }
  | { state: "error"; message: string }
  | {
      state: "ok";
      days: number;
      generatedAt: number;
      totalCost: Money;
      unattributedCost: Money; // costs OpenAI did not attribute to a key (e.g. tools, storage)
      dailyCost: { day: number; cost: Money }[];
      totals: { requests: number; inputTokens: number; outputTokens: number };
      keys: KeyReport[];
    };

export const PERIODS = [1, 7, 30] as const;

type Fetch = (input: string, init?: RequestInit) => Promise<Response>;

export function openAiConfigFromEnv(env: Record<string, string | undefined> = process.env): OpenAiConfig | null {
  const adminKey = env.OPENAI_ADMIN_KEY?.trim();
  if (!adminKey) return null;
  return {
    adminKey,
    baseUrl: (env.OPENAI_BASE_URL ?? "https://api.openai.com").replace(/\/+$/, ""),
    timeoutMs: Number(env.OPENAI_TIMEOUT_MS ?? 15000),
  };
}

class OpenAiError extends Error {}

async function get<T>(cfg: OpenAiConfig, path: string, params: [string, string][], fetchImpl: Fetch): Promise<T> {
  const qs = new URLSearchParams(params).toString();
  let res: Response;
  try {
    res = await fetchImpl(`${cfg.baseUrl}${path}${qs ? `?${qs}` : ""}`, {
      headers: { Authorization: `Bearer ${cfg.adminKey}`, Accept: "application/json" },
      signal: AbortSignal.timeout(cfg.timeoutMs),
      cache: "no-store",
    });
  } catch (err) {
    throw new OpenAiError(err instanceof Error && err.name === "TimeoutError" ? "openai timeout" : "openai unreachable");
  }
  if (!res.ok) {
    // The provider message can quote the key: report only the status class.
    const hint = res.status === 401 || res.status === 403 ? "admin key rejected (needs an Admin API key)" : "request failed";
    throw new OpenAiError(`openai ${res.status}: ${hint}`);
  }
  return (await res.json()) as T;
}

type Page<T> = { data: T[]; has_more: boolean; next_page?: string | null; last_id?: string | null };

/** Usage/costs pages use `page=<next_page>`; list endpoints use `after=<last_id>`. */
async function all<T>(cfg: OpenAiConfig, path: string, params: [string, string][], fetchImpl: Fetch, cursor: "page" | "after"): Promise<T[]> {
  const out: T[] = [];
  let token: string | null = null;
  for (let i = 0; i < 50; i++) {
    const p: Page<T> = await get<Page<T>>(cfg, path, token ? [...params, [cursor, token]] : params, fetchImpl);
    out.push(...p.data);
    token = cursor === "page" ? p.next_page ?? null : p.last_id ?? null;
    if (!p.has_more || !token) return out;
  }
  throw new OpenAiError("openai pagination did not end");
}

type Bucket<R> = { start_time: number; end_time: number; results: R[] };
type UsageResult = {
  input_tokens: number; output_tokens: number; input_cached_tokens?: number | null; num_model_requests: number;
  api_key_id: string | null; project_id: string | null; model: string | null;
};
type CostResult = { amount: { value: number; currency: string }; api_key_id: string | null; project_id: string | null; line_item: string | null };
type Project = { id: string; name: string; status: string };
type ApiKey = { id: string; name: string; redacted_value: string; last_used_at: number | null; owner?: { type?: string } };

const round = (x: number) => Math.round(x * 1e6) / 1e6;
function add(m: Money, currency: string, value: number): Money {
  return { ...m, [currency]: round((m[currency] ?? 0) + value) };
}

export async function buildOpenAiReport(cfg: OpenAiConfig | null, days: number, nowS: number, fetchImpl: Fetch = fetch): Promise<OpenAiReport> {
  if (!(PERIODS as readonly number[]).includes(days)) throw new Error(`invalid period: ${days}`);
  if (!cfg) return { state: "not_configured" };
  const start = String(nowS - days * 86400);
  const end = String(nowS);
  try {
    const projects = await all<Project>(cfg, "/v1/organization/projects", [["limit", "100"]], fetchImpl, "after");
    const listed = (await Promise.all(projects.map(async (p) =>
      (await all<ApiKey>(cfg, `/v1/organization/projects/${encodeURIComponent(p.id)}/api_keys`, [["limit", "100"]], fetchImpl, "after"))
        .map((k) => ({ key: k, project: p.name }))))).flat();
    const usage = await all<Bucket<UsageResult>>(cfg, "/v1/organization/usage/completions",
      [["start_time", start], ["end_time", end], ["bucket_width", "1d"], ["limit", "31"], ["group_by", "api_key_id"], ["group_by", "model"]],
      fetchImpl, "page");
    const costs = await all<Bucket<CostResult>>(cfg, "/v1/organization/costs",
      [["start_time", start], ["end_time", end], ["bucket_width", "1d"], ["limit", "180"], ["group_by", "api_key_id"], ["group_by", "line_item"]],
      fetchImpl, "page");

    const keys = new Map<string, KeyReport>();
    const blank = (id: string): KeyReport => ({ id, name: null, redacted: null, project: null, lastUsedAt: null, ownerType: null,
      requests: 0, inputTokens: 0, outputTokens: 0, cachedTokens: 0, cost: {}, models: [] });
    for (const { key, project } of listed) {
      keys.set(key.id, { ...blank(key.id), name: key.name, redacted: key.redacted_value, project,
        lastUsedAt: key.last_used_at, ownerType: key.owner?.type ?? null });
    }

    const totals = { requests: 0, inputTokens: 0, outputTokens: 0 };
    for (const b of usage) {
      for (const r of b.results) {
        const id = r.api_key_id ?? "unattributed";
        const k = keys.get(id) ?? blank(id);
        const model = r.model ?? "unknown";
        const prev = k.models.find((m) => m.model === model);
        const models = prev
          ? k.models.map((m) => m.model === model ? { ...m, requests: m.requests + r.num_model_requests,
              inputTokens: m.inputTokens + r.input_tokens, outputTokens: m.outputTokens + r.output_tokens } : m)
          : [...k.models, { model, requests: r.num_model_requests, inputTokens: r.input_tokens, outputTokens: r.output_tokens }];
        keys.set(id, { ...k, models, requests: k.requests + r.num_model_requests, inputTokens: k.inputTokens + r.input_tokens,
          outputTokens: k.outputTokens + r.output_tokens, cachedTokens: k.cachedTokens + (r.input_cached_tokens ?? 0) });
        totals.requests += r.num_model_requests;
        totals.inputTokens += r.input_tokens;
        totals.outputTokens += r.output_tokens;
      }
    }

    let totalCost: Money = {};
    let unattributedCost: Money = {};
    const dailyCost: { day: number; cost: Money }[] = [];
    for (const b of costs) {
      let dayCost: Money = {};
      for (const r of b.results) {
        const cur = r.amount.currency.toLowerCase();
        totalCost = add(totalCost, cur, r.amount.value);
        dayCost = add(dayCost, cur, r.amount.value);
        if (!r.api_key_id) {
          unattributedCost = add(unattributedCost, cur, r.amount.value);
          continue;
        }
        const k = keys.get(r.api_key_id) ?? blank(r.api_key_id);
        keys.set(r.api_key_id, { ...k, cost: add(k.cost, cur, r.amount.value) });
      }
      dailyCost.push({ day: b.start_time, cost: dayCost });
    }

    const sorted = [...keys.values()].sort((a, b) =>
      (Object.values(b.cost)[0] ?? 0) - (Object.values(a.cost)[0] ?? 0) || b.requests - a.requests);
    return { state: "ok", days, generatedAt: nowS * 1000, totalCost, unattributedCost, dailyCost, totals, keys: sorted };
  } catch (err) {
    return { state: "error", message: err instanceof OpenAiError ? err.message : "openai report failed" };
  }
}

// ------------------------------------------------------------------ monthly budget (alerting)
// OpenAI exposes no supported "remaining balance" endpoint, only spend. The budget is therefore an
// operator-declared monthly ceiling (OPENAI_MONTHLY_BUDGET), compared with the month-to-date spend
// reported by the Costs API. Months are UTC calendar months, like the API's daily buckets.

export type Budget = { amount: number; currency: string };

export function monthlyBudgetFromEnv(env: Record<string, string | undefined> = process.env): Budget | null {
  const raw = env.OPENAI_MONTHLY_BUDGET?.trim();
  if (!raw) return null;
  const amount = Number(raw);
  if (!Number.isFinite(amount) || amount <= 0) throw new Error("OPENAI_MONTHLY_BUDGET must be a positive number");
  const currency = (env.OPENAI_BUDGET_CURRENCY ?? "usd").trim().toLowerCase();
  if (!/^[a-z]{3}$/.test(currency)) throw new Error("OPENAI_BUDGET_CURRENCY must be an ISO-4217 code");
  return { amount, currency };
}

export function monthBounds(nowS: number): { start: number; end: number } {
  const d = new Date(nowS * 1000);
  return {
    start: Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), 1) / 1000,
    end: Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 1) / 1000,
  };
}

export type MonthSpend =
  | { state: "not_configured" }
  | { state: "error"; message: string }
  /** latestDay: start (UTC s) of the last daily bucket with any cost; null when none yet this month. */
  | { state: "ok"; start: number; end: number; spend: Money; latestDay: number | null };

export async function fetchMonthSpend(cfg: OpenAiConfig | null, nowS: number, fetchImpl: Fetch = fetch): Promise<MonthSpend> {
  if (!cfg) return { state: "not_configured" };
  const { start, end } = monthBounds(nowS);
  try {
    const buckets = await all<Bucket<CostResult>>(cfg, "/v1/organization/costs",
      [["start_time", String(start)], ["end_time", String(nowS)], ["bucket_width", "1d"], ["limit", "31"]], fetchImpl, "page");
    let spend: Money = {};
    let latestDay: number | null = null;
    for (const b of buckets) {
      for (const r of b.results) spend = add(spend, r.amount.currency.toLowerCase(), r.amount.value);
      if (b.results.length && (latestDay === null || b.start_time > latestDay)) latestDay = b.start_time;
    }
    return { state: "ok", start, end, spend, latestDay };
  } catch (err) {
    return { state: "error", message: err instanceof OpenAiError ? err.message : "openai costs failed" };
  }
}

/**
 * Prometheus text exposition for the alert rules in monitoring/rules/openai.yml.
 * Absence is never zero: spend is emitted only after a successful read; a currency with no cost
 * in an answered month is a real 0 for the budget currency.
 */
export function renderOpenAiMetrics(m: MonthSpend, budget: Budget | null, lastSuccessS: number | null): string {
  if (m.state === "not_configured") return "";
  const lines: string[] = [];
  const gauge = (name: string, help: string, samples: [string, number][]) => {
    lines.push(`# HELP ${name} ${help}`, `# TYPE ${name} gauge`, ...samples.map(([l, v]) => `${name}${l} ${v}`));
  };
  gauge("inferenceops_openai_costs_up", "1 if the last read of the OpenAI Costs API succeeded.", [["", m.state === "ok" ? 1 : 0]]);
  if (lastSuccessS !== null) {
    gauge("inferenceops_openai_costs_last_success_timestamp_seconds", "Unix time of the last successful Costs API read.", [["", lastSuccessS]]);
  }
  if (m.state === "ok") {
    const spend: Money = budget && !(budget.currency in m.spend) ? { ...m.spend, [budget.currency]: 0 } : m.spend;
    gauge("inferenceops_openai_month_spend", "Month-to-date (UTC) cost reported by the OpenAI Costs API.",
      Object.entries(spend).map(([cur, v]) => [`{currency="${cur}"}`, v]));
    gauge("inferenceops_openai_month_start_timestamp_seconds", "Start of the current UTC billing month.", [["", m.start]]);
    gauge("inferenceops_openai_month_end_timestamp_seconds", "End of the current UTC billing month.", [["", m.end]]);
  }
  if (budget) {
    gauge("inferenceops_openai_month_budget", "Operator-declared monthly OpenAI budget (OPENAI_MONTHLY_BUDGET).",
      [[`{currency="${budget.currency}"}`, budget.amount]]);
  }
  return lines.join("\n") + "\n";
}
