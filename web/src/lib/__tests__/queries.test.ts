import { describe, expect, it } from "vitest";
import { QUERIES, renderQuery } from "@/lib/queries";

describe("query catalog", () => {
  it("has unique ids", () => {
    const ids = QUERIES.map((q) => q.id);
    expect(new Set(ids).size).toBe(ids.length);
  });

  it("scopes every query to one source_kind and never zero-fills", () => {
    for (const q of QUERIES) {
      const promql = renderQuery(q, { sourceKind: "native", range: "1h" });
      expect(promql, q.id).toContain('source_kind="native"');
      expect(promql, q.id).not.toMatch(/vector\(0\)/);
      expect(promql, q.id).not.toContain("$");
    }
  });

  it("rejects source kinds outside the allowlist", () => {
    expect(() => renderQuery(QUERIES[0], { sourceKind: 'native"} or up{x="', range: "1h" })).toThrow();
  });

  it("rejects ranges that are not simple durations", () => {
    expect(() => renderQuery(QUERIES[0], { sourceKind: "native", range: "1h]) or vector(1" })).toThrow();
  });
});

import { RANGE_QUERIES, rangeExpr } from "@/lib/queries";

describe("range queries", () => {
  it("aggregate each chart bucket so short spikes are never skipped between steps", () => {
    for (const q of RANGE_QUERIES) {
      const e = rangeExpr(q, { sourceKind: "native", range: "5m" }, 720);
      expect(e, q.id).toMatch(/^(avg|min|max)_over_time\(\(.+\)\[720s:\]\)$/);
    }
  });
  it("uses min for status (an outage inside a bucket stays visible) and max for queues", () => {
    const by = Object.fromEntries(RANGE_QUERIES.map((q) => [q.id, rangeExpr(q, { sourceKind: "native", range: "5m" }, 60)]));
    expect(by.serviceStatus.startsWith("min_over_time")).toBe(true);
    expect(by.requestsWaiting.startsWith("max_over_time")).toBe(true);
    expect(by.outputTokensByModel.startsWith("avg_over_time")).toBe(true);
  });
  it("rejects a non-positive or fractional step", () => {
    expect(() => rangeExpr(RANGE_QUERIES[0], { sourceKind: "native", range: "5m" }, 0)).toThrow();
    expect(() => rangeExpr(RANGE_QUERIES[0], { sourceKind: "native", range: "5m" }, 1.5)).toThrow();
  });
});
