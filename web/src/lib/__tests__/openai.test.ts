import { describe, expect, it, vi } from "vitest";
import { buildOpenAiReport, openAiConfigFromEnv } from "@/lib/openai";

const page = (data: unknown[], next: string | null = null) => ({ object: "page", data, has_more: next !== null, next_page: next });
const list = (data: unknown[]) => ({ object: "list", data, has_more: false, first_id: null, last_id: null });

function api(routes: Record<string, unknown[]>) {
  const calls: string[] = [];
  const fetchImpl = vi.fn(async (url: string, init?: RequestInit) => {
    calls.push(url);
    expect((init?.headers as Record<string, string>).Authorization).toBe("Bearer sk-admin-test");
    const path = new URL(url).pathname + (new URL(url).searchParams.get("page") ? `#${new URL(url).searchParams.get("page")}` : "");
    const body = routes[path]?.shift();
    if (!body) return new Response(JSON.stringify({ error: { message: `unexpected ${path}` } }), { status: 404 });
    return new Response(JSON.stringify(body), { status: 200 });
  });
  return { fetchImpl, calls };
}

const cfg = { adminKey: "sk-admin-test", baseUrl: "https://api.openai.com", timeoutMs: 1000 };
const NOW = 1_800_000_000;

describe("openAiConfigFromEnv", () => {
  it("is null without an admin key", () => {
    expect(openAiConfigFromEnv({})).toBeNull();
    expect(openAiConfigFromEnv({ OPENAI_ADMIN_KEY: "sk-admin-x" })?.adminKey).toBe("sk-admin-x");
  });
});

describe("buildOpenAiReport", () => {
  it("reports not_configured without calling the API", async () => {
    const fetchImpl = vi.fn();
    const r = await buildOpenAiReport(null, 7, NOW, fetchImpl);
    expect(r.state).toBe("not_configured");
    expect(fetchImpl).not.toHaveBeenCalled();
  });

  it("aggregates usage and cost per key across pages and maps key names", async () => {
    const { fetchImpl } = api({
      "/v1/organization/projects": [list([{ id: "proj_1", name: "Platform", status: "active" }])],
      "/v1/organization/projects/proj_1/api_keys": [list([
        { id: "key_a", name: "backend", redacted_value: "sk-...abcd", last_used_at: NOW - 60, owner: { type: "service_account" } },
      ])],
      "/v1/organization/usage/completions": [
        page([{ object: "bucket", start_time: NOW - 86400, end_time: NOW, results: [
          { object: "organization.usage.completions.result", input_tokens: 1000, output_tokens: 200, input_cached_tokens: 300,
            num_model_requests: 10, api_key_id: "key_a", project_id: "proj_1", model: "gpt-4.1-mini" },
        ] }], "p2"),
      ],
      "/v1/organization/usage/completions#p2": [
        page([{ object: "bucket", start_time: NOW - 86400, end_time: NOW, results: [
          { object: "organization.usage.completions.result", input_tokens: 50, output_tokens: 5, input_cached_tokens: null,
            num_model_requests: 1, api_key_id: "key_gone", project_id: "proj_1", model: "gpt-4.1" },
        ] }]),
      ],
      "/v1/organization/costs": [page([
        { object: "bucket", start_time: NOW - 86400, end_time: NOW, results: [
          { object: "organization.costs.result", amount: { value: 1.25, currency: "usd" }, api_key_id: "key_a", project_id: "proj_1", line_item: "gpt-4.1-mini, input" },
          { object: "organization.costs.result", amount: { value: 0.5, currency: "usd" }, api_key_id: "key_a", project_id: "proj_1", line_item: "gpt-4.1-mini, output" },
          { object: "organization.costs.result", amount: { value: 0.1, currency: "usd" }, api_key_id: null, project_id: "proj_1", line_item: "file search" },
        ] },
      ])],
    });
    const r = await buildOpenAiReport(cfg, 7, NOW, fetchImpl);
    if (r.state !== "ok") throw new Error(JSON.stringify(r));
    const a = r.keys.find((k) => k.id === "key_a")!;
    expect(a).toMatchObject({ name: "backend", redacted: "sk-...abcd", project: "Platform", requests: 10,
      inputTokens: 1000, outputTokens: 200, cachedTokens: 300 });
    expect(a.cost).toEqual({ usd: 1.75 });
    const gone = r.keys.find((k) => k.id === "key_gone")!;
    expect(gone.name).toBeNull();
    expect(gone.cachedTokens).toBe(0);
    expect(r.unattributedCost).toEqual({ usd: 0.1 });
    expect(r.totalCost).toEqual({ usd: 1.85 });
    expect(r.dailyCost).toEqual([{ day: NOW - 86400, cost: { usd: 1.85 } }]);
    expect(JSON.stringify(r)).not.toContain("sk-admin-test");
  });

  it("returns an error without echoing the admin key", async () => {
    const fetchImpl = vi.fn(async () => new Response(JSON.stringify({ error: { message: "Invalid key sk-admin-test" } }), { status: 401 }));
    const r = await buildOpenAiReport(cfg, 7, NOW, fetchImpl);
    expect(r.state).toBe("error");
    expect(JSON.stringify(r)).not.toContain("sk-admin-test");
  });

  it("only accepts a short allowlist of periods", async () => {
    await expect(buildOpenAiReport(cfg, 400, NOW, vi.fn())).rejects.toThrow();
  });
});
