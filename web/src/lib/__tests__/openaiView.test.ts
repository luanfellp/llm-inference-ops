import { describe, expect, it } from "vitest";
import { cacheShare, closedAverage, dailyRows, dayLabel, isStale, perDay } from "@/lib/openaiView";

describe("dayLabel", () => {
  it("labels daily buckets by their UTC day, not the browser's", () => {
    // 24 Nov 00:00 UTC is still 23 Nov in UTC-3: the bucket belongs to the 24th.
    const bucket = Date.UTC(2026, 10, 24) / 1000;
    expect(dayLabel(bucket, "pt-BR")).toBe("24/11");
  });
});

describe("perDay", () => {
  it("divides the period total by the number of days in the period", () => {
    expect(perDay(138.5, 30)).toBeCloseTo(4.6167, 3);
  });
  it("keeps absence as null", () => {
    expect(perDay(null, 7)).toBeNull();
  });
});

describe("cacheShare", () => {
  it("is cached over input tokens", () => {
    expect(cacheShare([{ inputTokens: 80, cachedTokens: 20 }, { inputTokens: 20, cachedTokens: 0 }])).toBe(0.2);
  });
  it("is null without input tokens (no ratio to show)", () => {
    expect(cacheShare([])).toBeNull();
  });
});

describe("isStale", () => {
  it("flags a report for a different period than the one selected", () => {
    expect(isStale({ state: "ok", days: 7 }, 30)).toBe(true);
    expect(isStale({ state: "ok", days: 30 }, 30)).toBe(false);
    expect(isStale({ state: "error" }, 30)).toBe(false);
  });
});

describe("dailyRows", () => {
  const D = 86400;
  const now = 10 * D + 3600; // one hour into day 10
  it("marks the running day as partial and never draws its missing cost as zero", () => {
    const rows = dailyRows([{ day: 8 * D, cost: { usd: 2 } }, { day: 9 * D, cost: {} }, { day: 10 * D, cost: {} }], "usd", now);
    expect(rows).toEqual([
      { day: 8 * D, value: 2, partial: false },
      { day: 9 * D, value: 0, partial: false }, // a closed day with no cost is a real zero
      { day: 10 * D, value: null, partial: true },
    ]);
  });
  it("averages over closed days only", () => {
    const rows = dailyRows([{ day: 9 * D, cost: { usd: 4 } }, { day: 10 * D, cost: { usd: 1 } }], "usd", now);
    expect(closedAverage(rows)).toBe(4);
    expect(closedAverage([])).toBeNull();
  });
});
