import { describe, expect, it } from "vitest";
import { budgetView } from "@/lib/budget";

const start = 1_000_000;
const end = start + 30 * 86400;

describe("budgetView", () => {
  it("is not_configured without a budget", () => {
    expect(budgetView({ state: "ok", start, end, spend: { usd: 1 } }, null, start).state).toBe("not_configured");
  });
  it("computes the used ratio and projects once 10% of the month elapsed", () => {
    const b = { amount: 100, currency: "usd" };
    const early = budgetView({ state: "ok", start, end, spend: { usd: 5 } }, b, start + 86400);
    expect(early).toMatchObject({ state: "ok", spent: 5, usedRatio: 0.05, projected: null });
    const mid = budgetView({ state: "ok", start, end, spend: { usd: 60 } }, b, start + 15 * 86400);
    expect(mid).toMatchObject({ usedRatio: 0.6, projected: 120 });
  });
  it("passes errors through instead of showing zero spend", () => {
    expect(budgetView({ state: "error", message: "openai 500: request failed" }, { amount: 1, currency: "usd" }, start).state).toBe("error");
  });
});
