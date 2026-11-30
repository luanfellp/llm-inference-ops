import { describe, expect, it } from "vitest";
import { byLabel, fmtBytes, fmtNumber, fmtPercent, scalar } from "@/lib/format";

describe("format", () => {
  it("returns null for absent and error results, never 0", () => {
    expect(scalar({ state: "absent" })).toBeNull();
    expect(scalar({ state: "error", message: "x" })).toBeNull();
    expect(scalar(undefined)).toBeNull();
    expect(scalar({ state: "ok", series: [{ labels: {}, value: 0 }] })).toBe(0);
  });

  it("maps series by a label", () => {
    const r = { state: "ok" as const, series: [{ labels: { gpu: "1" }, value: 2 }, { labels: { gpu: "0" }, value: 1 }] };
    expect(byLabel(r, "gpu")).toEqual({ "0": 1, "1": 2 });
    expect(byLabel({ state: "absent" }, "gpu")).toEqual({});
  });

  it("formats numbers per locale and shows a dash for null", () => {
    expect(fmtNumber(1234.5, "pt-BR", 1)).toBe("1.234,5");
    expect(fmtNumber(1234.5, "en", 1)).toBe("1,234.5");
    expect(fmtNumber(null, "en")).toBe("—");
    expect(fmtPercent(0.905, "en")).toBe("91%");
    expect(fmtBytes(136357019648, "en")).toBe("127 GiB");
    expect(fmtBytes(null, "en")).toBe("—");
  });
});

import { withGaps } from "@/lib/format";

describe("withGaps", () => {
  it("inserts a null where samples are missing so charts never draw through absent data", () => {
    const pts: [number, number][] = [[0, 1], [60, 2], [300, 3], [360, 4]];
    expect(withGaps(pts, 60)).toEqual([[0, 1], [60, 2], [120, null], [300, 3], [360, 4]]);
  });
  it("keeps contiguous series untouched and handles empty input", () => {
    expect(withGaps([[0, 1], [60, 2]], 60)).toEqual([[0, 1], [60, 2]]);
    expect(withGaps([], 60)).toEqual([]);
  });
});
