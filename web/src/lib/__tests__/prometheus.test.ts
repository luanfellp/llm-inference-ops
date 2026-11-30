import { describe, expect, it, vi } from "vitest";
import { instantQuery } from "@/lib/prometheus";

const cfg = { url: "http://prom:9090", username: "u", password: "p", timeoutMs: 1000 };

function respond(body: unknown, status = 200) {
  return vi.fn(async () => new Response(JSON.stringify(body), { status }));
}

describe("instantQuery", () => {
  it("returns series when Prometheus answers with data", async () => {
    const fetchMock = respond({ status: "success", data: { resultType: "vector",
      result: [{ metric: { gpu: "0" }, value: [1, "0.5"] }] } });
    const r = await instantQuery(cfg, "x", fetchMock);
    expect(r).toEqual({ state: "ok", series: [{ labels: { gpu: "0" }, value: 0.5 }] });
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toContain("/api/v1/query?query=x");
    expect((init.headers as Record<string, string>).Authorization).toBe(`Basic ${btoa("u:p")}`);
  });

  it("reports absence, never zero, when the result is empty", async () => {
    const r = await instantQuery(cfg, "x", respond({ status: "success", data: { resultType: "vector", result: [] } }));
    expect(r).toEqual({ state: "absent" });
  });

  it("reports an error without leaking credentials", async () => {
    const r = await instantQuery(cfg, "x", respond({ status: "error", error: "bad" }, 422));
    expect(r.state).toBe("error");
    expect(JSON.stringify(r)).not.toContain("p@");
    expect(JSON.stringify(r)).not.toContain(btoa("u:p"));
  });

  it("treats NaN samples as absent", async () => {
    const r = await instantQuery(cfg, "x", respond({ status: "success", data: { resultType: "vector",
      result: [{ metric: {}, value: [1, "NaN"] }] } }));
    expect(r).toEqual({ state: "absent" });
  });
});
