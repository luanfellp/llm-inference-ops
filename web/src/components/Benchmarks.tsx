"use client";
import { useEffect, useMemo, useState } from "react";
import type { EChartsOption } from "echarts";
import { TopBar, useApp } from "@/components/AppShell";
import { EChart } from "@/components/EChart";
import type { Comparison } from "@/lib/benchcompare";
import type { Listing } from "@/lib/benchmarks";
import type { BenchmarkRun, BenchPoint } from "@/lib/benchtypes";
import type { Capacity } from "@/lib/capacity";
import { DASH, fmtNumber, type Locale } from "@/lib/format";
import type { Dict } from "@/lib/i18n";

type Detail = { state: "ok"; run: BenchmarkRun; capacity: Capacity } | { state: "error"; message: string };
type CompareRes = { state: "ok"; base: BenchmarkRun; cand: BenchmarkRun; comparison: Comparison } | { state: "error"; message: string };
const AXIS = "#8a8494";
const GRID = "rgba(128,128,128,0.2)";
const STATUS_TONE = { pass: "var(--ok)", fail: "var(--bad)", insufficient: "var(--absent)" } as const;

function useJson<T>(url: string | null): T | null {
  const [state, setState] = useState<{ url: string; data: T } | null>(null);
  useEffect(() => {
    if (!url) return;
    let cancelled = false;
    fetch(url, { cache: "no-store" }).then((r) => r.json()).then((d: T) => { if (!cancelled) setState({ url, data: d }); })
      .catch(() => { if (!cancelled) setState({ url, data: { state: "error", message: "console unreachable" } as T }); });
    return () => { cancelled = true; };
  }, [url]);
  return url && state?.url === url ? state.data : null;
}

const ms = (v: number | null | undefined, locale: Locale) =>
  v == null ? DASH : v >= 1000 ? `${fmtNumber(v / 1000, locale, 2)} s` : `${fmtNumber(v, locale, 0)} ms`;
const levels = (run: BenchmarkRun) => [...new Set(run.points.map((p) => p.concurrency))].sort((a, b) => a - b);
/** Worst-case trial per level for charts (max latency, min throughput). */
function perLevel(run: BenchmarkRun, pick: (p: BenchPoint) => number | null | undefined, worst: "max" | "min"): (number | null)[] {
  return levels(run).map((c) => {
    const vs = run.points.filter((p) => p.concurrency === c).map(pick).filter((v): v is number => v != null);
    return vs.length ? (worst === "max" ? Math.max(...vs) : Math.min(...vs)) : null;
  });
}

function chart(cats: number[], yName: string, series: EChartsOption["series"], yFmt: (v: number) => string, extra: Partial<EChartsOption> = {}): EChartsOption {
  return {
    animationDuration: 400,
    grid: { left: 8, right: 16, top: 28, bottom: 30, containLabel: true },
    legend: { bottom: 0, icon: "roundRect", textStyle: { color: AXIS } },
    tooltip: { trigger: "axis" },
    xAxis: { type: "category", name: yName, nameLocation: "middle", nameGap: 0, data: cats.map((c) => `c=${c}`), axisLabel: { color: AXIS } },
    yAxis: { type: "value", axisLabel: { color: AXIS, formatter: (v: number) => yFmt(v) }, splitLine: { lineStyle: { color: GRID } } },
    series, ...extra,
  };
}
const line = (name: string, data: (number | null)[], color: string, opts: Record<string, unknown> = {}) =>
  ({ name, type: "line" as const, data, connectNulls: false, showSymbol: true, symbolSize: 7, lineStyle: { width: 2, color }, itemStyle: { color }, ...opts });

function CapacityCard({ c, t }: { c: Capacity; t: Dict }) {
  const tone = c.state === "bracket" || c.state === "all_pass" ? "var(--ok)" : c.state === "none_pass" ? "var(--bad)" : "var(--warn)";
  const text = t.bnState[c.state].replace("{ok}", String(c.maxOk ?? DASH)).replace("{fail}", String(c.firstFail ?? DASH));
  return (
    <section className="card p-6 rise" style={{ borderLeft: `5px solid ${tone}` }}>
      <h2 className="label">{t.bnCapacity}</h2>
      {(c.state === "bracket" || c.state === "all_pass") && (
        <p className="num font-semibold tracking-tight mt-2" style={{ fontSize: "clamp(2rem, 1.5rem + 2vw, 3rem)", color: tone }}>
          {c.state === "bracket" ? `${c.maxOk} – ${c.firstFail}` : `≥ ${c.maxOk}`}</p>
      )}
      <p className="mt-2">{text}</p>
      <p className="text-sm mt-2" style={{ color: c.objective.source === "probe" ? "var(--warn)" : "var(--ink-2)" }}>
        {t.bnObjSource[c.objective.source]}
        {c.objective.ttftP95Seconds !== null && <> · TTFT p95 ≤ <b className="num">{c.objective.ttftP95Seconds} s</b></>}
        {c.objective.minTpsPerUserP5 !== null && <> · p5 ≥ <b className="num">{c.objective.minTpsPerUserP5} tok/s</b></>}
      </p>
      <p className="text-xs mt-2" style={{ color: "var(--ink-2)" }}>{t.bnNotUsers}</p>
    </section>
  );
}

function RunDetail({ d, t, locale }: { d: Extract<Detail, { state: "ok" }>; t: Dict; locale: Locale }) {
  const { run, capacity } = d;
  const cats = levels(run);
  const obj = capacity.objective.ttftP95Seconds;
  const tput = useMemo(() => chart(cats, "", [
    line(t.bnAggregate, perLevel(run, (p) => p.scalars.output_token_throughput, "min"), "#6d3cff", { yAxisIndex: 0, areaStyle: { opacity: 0.1, color: "#6d3cff" } }),
    line(t.bnPerUserP50, perLevel(run, (p) => p.metrics.output_token_throughput_per_user?.p50, "min"), "#0fa3a3", { yAxisIndex: 1 }),
    line(t.bnPerUserP5, perLevel(run, (p) => p.metrics.output_token_throughput_per_user?.p5, "min"), "#d97a06", { yAxisIndex: 1, lineStyle: { width: 2, type: "dashed", color: "#d97a06" } }),
  ], (v) => fmtNumber(v, locale, 0), {
    yAxis: [
      { type: "value", axisLabel: { color: AXIS, formatter: (v: number) => fmtNumber(v, locale, 0) }, splitLine: { lineStyle: { color: GRID } } },
      { type: "value", axisLabel: { color: AXIS, formatter: (v: number) => fmtNumber(v, locale, 0) }, splitLine: { show: false } },
    ],
  }), [run, cats, t, locale]);
  const ttft = useMemo(() => chart(cats, "", [
    line("p50", perLevel(run, (p) => p.metrics.time_to_first_token?.p50, "max"), "#0f9d6b"),
    line("p95", perLevel(run, (p) => p.metrics.time_to_first_token?.p95, "max"), "#d97a06",
      obj !== null ? { markLine: { symbol: "none", silent: true, lineStyle: { color: "#d6263b", type: "dashed" },
        label: { formatter: `${t.bnObjective} ${obj} s`, color: "#d6263b" }, data: [{ yAxis: obj * 1000 }] } } : {}),
    line("p99", perLevel(run, (p) => p.metrics.time_to_first_token?.p99, "max"), "#d6263b", { lineStyle: { width: 1.5, type: "dotted", color: "#d6263b" } }),
  ], (v) => ms(v, locale)), [run, cats, obj, t, locale]);
  const itl = useMemo(() => chart(cats, "", [
    line("p50", perLevel(run, (p) => p.metrics.inter_token_latency?.p50, "max"), "#2f7de1"),
    line("p95", perLevel(run, (p) => p.metrics.inter_token_latency?.p95, "max"), "#c2389b"),
  ], (v) => ms(v, locale)), [run, cats, locale]);

  const b = run.boundary, w = run.workload;
  const verdict = new Map(capacity.levels.map((l) => [l.concurrency, l]));
  return (
    <div className="grid gap-4">
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
        <CapacityCard c={capacity} t={t} />
        <section className="card p-5 rise text-sm">
          <h2 className="label mb-2">{t.bnBoundary}</h2>
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
            <dt style={{ color: "var(--ink-2)" }}>Engine</dt><dd className="num">{run.subject.engine} {run.subject.engine_revision}</dd>
            <dt style={{ color: "var(--ink-2)" }}>Model</dt><dd className="num">{run.subject.model_alias}{run.subject.gpu_count ? ` · ${run.subject.gpu_count} GPU` : ""}{run.subject.hardware_class ? ` · ${run.subject.hardware_class}` : ""}</dd>
            <dt style={{ color: "var(--ink-2)" }}>Workload</dt><dd className="num">{w.name} · ISL {w.isl_mean ?? DASH} / OSL {w.osl_mean ?? DASH}{w.ignore_eos ? " · ignore_eos" : ""}</dd>
            <dt style={{ color: "var(--ink-2)" }}>Endpoint</dt><dd className="num">{b.endpoint_type}{b.streaming ? " · streaming" : ""} · {b.measured_from}</dd>
            <dt style={{ color: "var(--ink-2)" }}>Cache</dt><dd className="num" style={{ color: b.prefix_cache === "unknown" || b.cache_isolation === "same_seed" ? "var(--warn)" : undefined }}>
              prefix {b.prefix_cache} · {b.cache_isolation}</dd>
            <dt style={{ color: "var(--ink-2)" }}>Tool</dt><dd className="num">{run.tool.name} {run.tool.version} (export {run.tool.export_schema_version})</dd>
          </dl>
        </section>
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <section className="card p-5 rise"><h3 className="label mb-1">{t.bnThroughput}</h3><EChart option={tput} height={260} label={t.bnThroughput} /></section>
        <section className="card p-5 rise"><h3 className="label mb-1">{t.bnTtft}</h3><EChart option={ttft} height={260} label={t.bnTtft} /></section>
        <section className="card p-5 rise"><h3 className="label mb-1">{t.bnItl}</h3><EChart option={itl} height={260} label={t.bnItl} /></section>
      </div>
      <section className="card p-5 rise overflow-x-auto">
        <h3 className="label mb-2">{t.bnPoints}</h3>
        <table className="w-full text-sm num">
          <thead><tr style={{ color: "var(--ink-2)" }} className="text-left">
            <th className="py-1 pr-3">{t.bnConcurrency}</th><th className="pr-3">{t.bnRequests}</th><th className="pr-3">{t.bnErrors}</th>
            <th className="pr-3">{t.bnEffective}</th><th className="pr-3">TTFT p95</th><th className="pr-3">tok/s/user p5</th><th className="pr-3">{t.bnDuration}</th><th>{t.bnStatus}</th>
          </tr></thead>
          <tbody>
            {run.points.map((p) => {
              const v = verdict.get(p.concurrency);
              return (
                <tr key={`${p.concurrency}-${p.trial}`} style={{ borderTop: "1px solid var(--line)" }}>
                  <td className="py-1.5 pr-3 font-semibold">c={p.concurrency}{p.trial ? ` #${p.trial}` : ""}</td>
                  <td className="pr-3">{p.phases.profiling.requests}</td>
                  <td className="pr-3" style={{ color: p.phases.profiling.errors ? "var(--bad)" : undefined }}>{p.phases.profiling.errors}</td>
                  <td className="pr-3">{p.effective_concurrency?.avg == null ? DASH : fmtNumber(p.effective_concurrency.avg, locale, 1)}</td>
                  <td className="pr-3">{ms(p.metrics.time_to_first_token?.p95, locale)}</td>
                  <td className="pr-3">{p.metrics.output_token_throughput_per_user?.p5 == null ? DASH : fmtNumber(p.metrics.output_token_throughput_per_user.p5, locale, 1)}</td>
                  <td className="pr-3">{p.duration_seconds == null ? DASH : `${fmtNumber(p.duration_seconds, locale, 0)} s`}</td>
                  <td>{v && <span style={{ color: STATUS_TONE[v.status] }}>{t.bnStatusName[v.status]}
                    {v.reasons.length > 0 && <span className="text-xs"> · {v.reasons.map((r) => t.bnReason[r]).join(", ")}</span>}
                    {v.lowConfidence && <span className="text-xs" style={{ color: "var(--warn)" }}> · {t.bnLowConf}</span>}</span>}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>
    </div>
  );
}

function CompareView({ r, t, locale }: { r: Extract<CompareRes, { state: "ok" }>; t: Dict; locale: Locale }) {
  const { comparison: c, base, cand } = r;
  const cats = c.levels;
  const pick = (run: BenchmarkRun, f: (p: BenchPoint) => number | null | undefined, worst: "max" | "min") => {
    const all = levels(run);
    const vals = perLevel(run, f, worst);
    return cats.map((l) => vals[all.indexOf(l)] ?? null);
  };
  const ttft = useMemo(() => chart(cats, "", [
    line(`${t.bnBase} · ${base.subject.engine_revision}`, pick(base, (p) => p.metrics.time_to_first_token?.p95, "max"), "#8a8494"),
    line(`${t.bnCand} · ${cand.subject.engine_revision}`, pick(cand, (p) => p.metrics.time_to_first_token?.p95, "max"), "#6d3cff"),
  ], (v) => ms(v, locale)), [cats, base, cand, t, locale]); // eslint-disable-line react-hooks/exhaustive-deps
  const fmtVal = (m: string, v: number | null) => v === null ? DASH : m.includes("ttft") || m.includes("itl") ? ms(v, locale)
    : m === "error_rate" ? `${fmtNumber(v, locale, 2)}%` : fmtNumber(v, locale, 1);
  const anyNoNoise = c.deltas.some((d) => d.deltaPct !== null && !d.noiseEstimate);
  return (
    <section className="card p-5 rise mt-4">
      <h2 className="label">{t.bnCompare} · {t.bnCompareKind[c.kind]}</h2>
      {c.comparability.blocking.length > 0 && <p className="text-sm mt-1" style={{ color: "var(--bad)" }}>{t.bnBlocking}: {c.comparability.blocking.map((x) => t.bnCmpReason[x as keyof Dict["bnCmpReason"]]).join(", ")}</p>}
      {c.comparability.warnings.length > 0 && <p className="text-sm mt-1" style={{ color: "var(--warn)" }}>{t.bnWarnings}: {c.comparability.warnings.map((x) => t.bnCmpReason[x as keyof Dict["bnCmpReason"]]).join(", ")}</p>}
      {cats.length === 0 ? <p className="py-6" style={{ color: "var(--ink-2)" }}>{t.bnNoCommon}</p> : (
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)] mt-3">
          <div><h3 className="label mb-1">TTFT p95</h3><EChart option={ttft} height={260} label="TTFT p95" /></div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm num">
              <thead><tr className="text-left" style={{ color: "var(--ink-2)" }}><th className="pr-2">c</th><th className="pr-2"></th><th className="pr-2">{t.bnBase}</th><th className="pr-2">{t.bnCand}</th><th>{t.bnDelta}</th></tr></thead>
              <tbody>
                {c.deltas.filter((d) => d.base !== null || d.cand !== null).map((d) => (
                  <tr key={`${d.concurrency}-${d.metric}`} style={{ borderTop: "1px solid var(--line)" }}>
                    <td className="pr-2">{d.concurrency}</td><td className="pr-2">{t.bnMetricName[d.metric]}</td>
                    <td className="pr-2">{fmtVal(d.metric, d.base)}</td><td className="pr-2">{fmtVal(d.metric, d.cand)}</td>
                    <td style={{ color: d.flagged ? "var(--bad)" : d.worse ? "var(--warn)" : "var(--ok)" }}>
                      {d.deltaPct === null ? DASH : `${d.deltaPct > 0 ? "+" : ""}${fmtNumber(d.deltaPct, locale, 1)}%`}{d.flagged ? ` · ${t.bnFlagged}` : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {anyNoNoise && <p className="text-xs mt-2" style={{ color: "var(--ink-2)" }}>{t.bnNoNoise}</p>}
          </div>
        </div>
      )}
    </section>
  );
}

export function Benchmarks() {
  const { t, locale } = useApp();
  const list = useJson<Listing>("/api/benchmarks");
  const runs = list?.state === "ok" ? list.runs : [];
  const [picked, setPicked] = useState<string | null>(null);
  const [other, setOther] = useState<string>("");
  const selected = picked ?? runs[0]?.run_id ?? null;
  const detail = useJson<Detail>(selected ? `/api/benchmarks/${selected}` : null);
  const cmp = useJson<CompareRes>(selected && other ? `/api/benchmarks/compare?base=${other}&cand=${selected}` : null);
  return (
    <main className="mx-auto max-w-[1400px] px-4 sm:px-8 py-8">
      <TopBar title={t.bnTitle} subtitle={t.bnSubtitle} showWindow={false} />
      {list === null && <p className="card absent p-10 text-center" style={{ color: "var(--ink-2)" }}>{t.connecting}</p>}
      {list?.state === "not_configured" && (
        <section className="card p-8 rise"><h2 className="font-semibold text-xl">{t.bnNotConfigured}</h2>
          <p className="mt-2" style={{ color: "var(--ink-2)" }}>{t.bnNotConfiguredHint}</p></section>
      )}
      {list?.state === "error" && <section className="card p-8" style={{ borderColor: "var(--bad)" }}><p style={{ color: "var(--bad)" }}>{list.message}</p></section>}
      {list?.state === "ok" && runs.length === 0 && <p className="card absent p-8 text-center" style={{ color: "var(--ink-2)" }}>{t.bnEmpty}</p>}
      {list?.state === "ok" && runs.length > 0 && (
        <>
          <div role="tablist" aria-label={t.bnRuns} className="flex flex-wrap gap-2 mb-3">
            {runs.map((r) => {
              const active = r.run_id === selected;
              return (
                <button key={r.run_id} role="tab" aria-selected={active} type="button" onClick={() => { setPicked(r.run_id); if (other === r.run_id) setOther(""); }}
                  className="card px-4 py-2.5 text-left transition-transform hover:-translate-y-0.5" style={active ? { outline: "2px solid var(--brand)" } : undefined}>
                  <span className="font-semibold">{r.model_alias}</span>
                  {r.source_kind === "synthetic" && <span className="ml-2 text-[11px] rounded px-1.5 py-0.5" style={{ background: "var(--surface-2)", color: "var(--warn)" }}>{t.bnSynthetic}</span>}
                  <span className="label block">{r.engine} {r.engine_revision} · {new Date(r.started_at).toLocaleDateString(locale)} · c {r.levels.join("/")}</span>
                </button>
              );
            })}
          </div>
          <label className="text-sm flex items-center gap-2 mb-5" style={{ color: "var(--ink-2)" }}>
            {t.bnCompareWith}
            <select className="card px-2 py-1 text-sm" value={other} onChange={(e) => setOther(e.target.value)}>
              <option value="">{t.bnNone}</option>
              {runs.filter((r) => r.run_id !== selected).map((r) => <option key={r.run_id} value={r.run_id}>{r.model_alias} · {r.engine} {r.engine_revision} · {new Date(r.started_at).toLocaleDateString(locale)}</option>)}
            </select>
          </label>
          {list.invalid.length > 0 && <p className="text-xs mb-3" style={{ color: "var(--warn)" }}>{list.invalid.length} {t.bnInvalid}: {list.invalid.map((i) => i.file).join(", ")}</p>}
          {detail === null && <p className="card absent p-10 text-center" style={{ color: "var(--ink-2)" }}>{t.connecting}</p>}
          {detail?.state === "error" && <p className="card p-6" style={{ color: "var(--bad)" }}>{detail.message}</p>}
          {detail?.state === "ok" && <RunDetail d={detail} t={t} locale={locale} />}
          {cmp?.state === "ok" && <CompareView r={cmp} t={t} locale={locale} />}
        </>
      )}
    </main>
  );
}
