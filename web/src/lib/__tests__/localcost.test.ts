import { describe, expect, it } from "vitest";
import { AVG_MONTH_SECONDS, compareCosts, costQueries, localCostConfigFromEnv, openAiRate } from "@/lib/localcost";
import type { OpenAiReport } from "@/lib/openai";

const report = (cost: number, unattributed: number, inTok: number, outTok: number): OpenAiReport => ({
  state: "ok", days: 7, generatedAt: 0, totalCost: { usd: cost }, unattributedCost: unattributed ? { usd: unattributed } : {},
  dailyCost: [], totals: { requests: 1, inputTokens: inTok, outputTokens: outTok }, keys: [],
});

describe("localCostConfigFromEnv", () => {
  it("defaults to energy-free, overhead 1, usd", () => {
    expect(localCostConfigFromEnv({})).toEqual({ currency: "usd", energyPricePerKwh: null, energyOverhead: 1, fixedMonthly: null });
  });
  it("rejects invalid declarations", () => {
    expect(() => localCostConfigFromEnv({ LOCAL_ENERGY_PRICE_PER_KWH: "-1" })).toThrow();
    expect(() => localCostConfigFromEnv({ LOCAL_ENERGY_OVERHEAD: "0.5" })).toThrow();
    expect(() => localCostConfigFromEnv({ LOCAL_COST_CURRENCY: "reais" })).toThrow();
  });
});

describe("costQueries", () => {
  it("uses native power and token counters without zero-fill", () => {
    const q = costQueries(7);
    expect(q.energyJoules).toContain('[7d:1m]');
    expect(q.inputTokens).toContain("vllm:prompt_tokens_total");
    expect(q.outputTokens).toContain("llamacpp:tokens_predicted_total");
    expect(Object.values(q).join(" ")).not.toContain("vector(0)");
    expect(Object.values(q).join(" ")).toContain('source_kind="native"');
    expect(() => costQueries(400)).toThrow();
  });
});

describe("openAiRate", () => {
  it("uses key-attributed cost over completion tokens", () => {
    expect(openAiRate(report(12, 2, 4e6, 1e6), "usd")).toEqual({ state: "ok", cost: 10, tokens: 5e6, perMillion: 2 });
  });
  it("never compares different currencies or empty usage", () => {
    expect(openAiRate(report(10, 0, 1e6, 0), "brl").state).toBe("currency_mismatch");
    expect(openAiRate(report(0, 0, 0, 0), "usd").state).toBe("no_usage");
    expect(openAiRate(null, "usd").state).toBe("not_configured");
  });
});

describe("compareCosts", () => {
  // 8 GPUs x 500 W for one full day = 345.6 MJ = 96 kWh.
  const usage = { energyJoules: 8 * 500 * 86400, coveredMinutes: 1440, inputTokens: 30e6, outputTokens: 10e6 };

  it("prices energy with overhead and prorates the fixed cost to covered time", () => {
    const cfg = { currency: "usd", energyPricePerKwh: 0.2, energyOverhead: 1.5, fixedMonthly: AVG_MONTH_SECONDS / 86400 * 100 };
    const c = compareCosts(cfg, usage, 1, report(12, 2, 4e6, 1e6));
    expect(c.energyKwh).toBeCloseTo(144);
    expect(c.local.energyCost).toBeCloseTo(28.8);
    expect(c.local.fixedCost).toBeCloseTo(100);
    expect(c.local.perMillion).toBeCloseTo(128.8 / 40);
    expect(c.coverage).toBe(1);
    expect(c.equivalent?.openaiCost).toBeCloseTo(80);
    expect(c.equivalent?.difference).toBeCloseTo(80 - 128.8);
  });

  it("does not invent a cost without declarations or a rate without tokens", () => {
    const none = compareCosts(localCostConfigFromEnv({}), usage, 1, null);
    expect(none.local).toMatchObject({ total: null, perMillion: null, partial: false });
    expect(none.equivalent).toBeNull();
    const noData = compareCosts({ currency: "usd", energyPricePerKwh: 0.2, energyOverhead: 1, fixedMonthly: null },
      { energyJoules: null, coveredMinutes: null, inputTokens: null, outputTokens: null }, 7, null);
    expect(noData).toMatchObject({ coverage: null, energyKwh: null, tokens: { total: null }, local: { total: null, perMillion: null } });
  });

  it("flags partial local cost when only energy is declared", () => {
    const c = compareCosts({ currency: "usd", energyPricePerKwh: 0.2, energyOverhead: 1, fixedMonthly: null }, usage, 7, null);
    expect(c.local.partial).toBe(true);
    expect(c.coverage).toBeCloseTo(1 / 7);
  });
});
