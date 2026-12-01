"use client";
import { useMemo, useState } from "react";
import type { EChartsOption } from "echarts";
import { TopBar, useApp } from "@/components/AppShell";
import { EChart } from "@/components/EChart";
import { Kpi } from "@/components/sections";
import { GpuAllocation, STATE_TONE } from "@/components/GpuAllocation";
import { allocationInput, allocationMap, type GpuState } from "@/lib/allocation";
import { useAge, useSeries, useSnapshot, type SeriesPayload } from "@/components/useSnapshot";
import { DASH, byLabel, fmtNumber, fmtPercent, scalar, withGaps, type Locale } from "@/lib/format";
import type { Dict } from "@/lib/i18n";

type Metric = "vram" | "util" | "temp" | "power";
const METRICS: Metric[] = ["vram", "util", "temp", "power"];
const SERIES_ID: Record<Metric, string> = { vram: "gpuHistVram", util: "gpuHistUtil", temp: "gpuHistTemp", power: "gpuHistPower" };
const WINDOWS = ["1h", "6h", "24h", "7d"] as const;
// Eight distinguishable hues, fixed per GPU index so a GPU keeps its color across charts.
const GPU_COLORS = ["#6d3cff", "#2f7de1", "#0fa3a3", "#0f9d6b", "#d97a06", "#d6263b", "#c2389b", "#7a6a55"];
const gpuColor = (g: string) => GPU_COLORS[Number(g) % GPU_COLORS.length] ?? "#888";

function formatter(metric: Metric, locale: Locale): (v: number) => string {
  if (metric === "vram" || metric === "util") return (v) => fmtPercent(v, locale);
  if (metric === "temp") return (v) => `${fmtNumber(v, locale, 0)} °C`;
  return (v) => `${fmtNumber(v, locale, 0)} W`;
}

function byGpu(data: SeriesPayload | null): Record<string, [number, number][]> {
  if (data?.state !== "ok") return {};
  return Object.fromEntries(data.series.map((s) => [s.labels.gpu ?? "?", s.points]));
}

function lineOption(series: Record<string, [number, number][]>, step: number, fmt: (v: number) => string,
  names: (g: string) => string, metric: Metric, compact = false): EChartsOption {
  const ratio = metric === "vram" || metric === "util";
  return {
    animationDuration: compact ? 0 : 400,
    grid: compact ? { left: 2, right: 2, top: 4, bottom: 2 } : { left: 8, right: 16, top: 12, bottom: 56, containLabel: true },
    legend: compact ? undefined : { bottom: 0, icon: "roundRect", type: "scroll", textStyle: { color: "#8a8494" } },
    tooltip: compact ? undefined : { trigger: "axis", valueFormatter: (v) => (v === null || v === undefined ? DASH : fmt(Number(v))) },
    xAxis: { type: "time", show: !compact, axisLabel: { color: "#8a8494" } },
    yAxis: { type: "value", show: !compact, min: ratio ? 0 : undefined, max: ratio ? 1 : undefined,
      axisLabel: { color: "#8a8494", formatter: (v: number) => fmt(v) }, splitLine: { lineStyle: { color: "rgba(128,128,128,0.2)" } } },
    series: Object.keys(series).sort((a, b) => Number(a) - Number(b)).map((g) => {
      const pts = withGaps(series[g], step);
      return { name: names(g), type: "line", smooth: true, showSymbol: pts.length > series[g].length, symbolSize: 4, connectNulls: false,
        lineStyle: { width: compact ? 1.5 : 2, color: gpuColor(g) }, itemStyle: { color: gpuColor(g) },
        ...(compact ? { areaStyle: { opacity: 0.15, color: gpuColor(g) } } : {}),
        data: pts.map(([ts, v]) => [ts * 1000, v]) };
    }),
  };
}

function XidTimeline({ data, names, t }: { data: SeriesPayload | null; names: (g: string) => string; t: Dict }) {
  const events = useMemo(() => {
    const out: [number, number, number][] = [];
    for (const [g, pts] of Object.entries(byGpu(data))) {
      for (const [ts, v] of pts) if (v > 0) out.push([ts * 1000, Number(g), v]);
    }
    return out;
  }, [data]);
  const gpus = Object.keys(byGpu(data)).sort((a, b) => Number(a) - Number(b));
  const option = useMemo<EChartsOption>(() => ({
    grid: { left: 8, right: 16, top: 8, bottom: 24, containLabel: true },
    tooltip: { formatter: (p) => { const v = (p as unknown as { value: [number, number, number, string] }).value;
      return `${names(v[3])}<br/>${new Date(v[0]).toLocaleString()}<br/>XID: ${v[2]}`; } },
    xAxis: { type: "time", axisLabel: { color: "#8a8494" } },
    yAxis: { type: "category", data: gpus.map((g) => `GPU ${g}`), axisLabel: { color: "#8a8494" } },
    series: [{ type: "scatter", symbolSize: 12, itemStyle: { color: "#d6263b" },
      data: events.map(([ts, g, v]) => [ts, gpus.indexOf(String(g)), v, String(g)]) }],
  }), [events, gpus, names]);
  if (data === null) return null;
  if (data.state !== "ok") return <p className="absent rounded-xl p-6 text-center" style={{ color: "var(--ink-2)" }}>{t.noData}</p>;
  if (!events.length) return <p className="py-6 text-center font-semibold" style={{ color: "var(--ok)" }}>✓ {t.ghNoXid}</p>;
  return <EChart option={option} height={Math.max(160, gpus.length * 26 + 50)} label={t.ghXidTitle} />;
}

export function GpuHistory() {
  const { t, locale } = useApp();
  const [window, setWindow] = useState<(typeof WINDOWS)[number]>("24h");
  const [metric, setMetric] = useState<Metric>("vram");
  const { snapshot, link } = useSnapshot(window);
  const age = useAge(snapshot?.generatedAt);
  const r = snapshot?.results ?? {};
  const hist = useSeries(SERIES_ID[metric], window);
  const xid = useSeries("gpuHistXid", window);
  const fmt = formatter(metric, locale);
  const step = hist?.step ?? 60;

  const allocation = useMemo(() => (snapshot ? allocationMap(allocationInput(snapshot.results)) : null), [snapshot]);
  /** Who is on a GPU, per the allocation map: services, a declared unmanaged owner, or nothing. */
  const ownersOf = useMemo(() => {
    const byGpu = Object.fromEntries((allocation?.rows ?? []).filter((row) => row.gpu !== null).map((row) => [row.gpu as string,
      row.services.length ? [...new Set(row.services.map((x) => x.model))] : row.owner ? [row.owner] : []]));
    return (g: string) => byGpu[g] ?? [];
  }, [allocation]);
  const stateOf = useMemo(() => {
    const byGpu = Object.fromEntries((allocation?.rows ?? []).map((row) => [row.gpu ?? row.uuid, row.state]));
    return (g: string) => byGpu[g] ?? null;
  }, [allocation]);
  const names = useMemo(() => (g: string) => {
    const o = ownersOf(g);
    return o.length ? `GPU ${g} · ${o.join(", ")}` : `GPU ${g}`;
  }, [ownersOf]);

  const series = useMemo(() => byGpu(hist), [hist]);
  const big = useMemo(() => lineOption(series, step, fmt, names, metric), [series, step, fmt, names, metric]);
  const now = { util: byLabel(r.gpuUtilization, "gpu"), temp: byLabel(r.gpuTemperature, "gpu"), power: byLabel(r.gpuPower, "gpu"),
    vram: byLabel(r.gpuMemoryUsedRatio, "gpu") };
  const gpus = Object.keys(now.vram).sort((a, b) => Number(a) - Number(b));
  const vals = (o: Record<string, number>) => Object.values(o);
  const avgUtil = vals(now.util).length ? vals(now.util).reduce((a, b) => a + b, 0) / vals(now.util).length : null;
  const totalPower = vals(now.power).length ? vals(now.power).reduce((a, b) => a + b, 0) : null;
  const maxTemp = vals(now.temp).length ? Math.max(...vals(now.temp)) : null;
  const xidGpus = xid?.state === "ok" ? xid.series.filter((s) => s.points.some(([, v]) => v > 0)).length : null;
  const expected = scalar(r.gpuExpected);

  return (
    <main className="mx-auto max-w-[1400px] px-4 sm:px-8 py-8">
      <TopBar title={t.ghTitle} subtitle={t.ghSubtitle} link={link} age={age} showWindow={false} />
      <GpuAllocation map={allocation} t={t} locale={locale} />

      <div className="flex flex-wrap items-center justify-between gap-3 mb-5">
        <div role="tablist" aria-label={t.ghHistory} className="card inline-flex p-1 gap-1">
          {METRICS.map((m) => (
            <button key={m} role="tab" type="button" aria-selected={metric === m} onClick={() => setMetric(m)}
              className="px-3 py-1 rounded-lg text-sm font-semibold" style={metric === m ? { background: "var(--brand-soft)", color: "var(--brand)" } : { color: "var(--ink-2)" }}>
              {t.ghMetric[m]}</button>
          ))}
        </div>
        <div role="group" aria-label={t.window} className="card inline-flex p-1 gap-1">
          {WINDOWS.map((w) => (
            <button key={w} type="button" onClick={() => setWindow(w)} aria-pressed={window === w}
              className="num px-3 py-1 rounded-lg text-sm" style={window === w ? { background: "var(--ink)", color: "var(--bg)" } : { color: "var(--ink-2)" }}>{w}</button>
          ))}
        </div>
      </div>

      <div className="grid gap-4 grid-cols-2 lg:grid-cols-5">
        <Kpi label={t.ghReporting} hint={t.ghReporting} value={gpus.length ? String(gpus.length) : DASH} sub={expected !== null ? `/ ${expected}` : undefined}
          tone={expected !== null && gpus.length < expected ? "warn" : "neutral"} />
        <Kpi label={t.ghAvgUtil} hint={t.ghAvgUtil} value={avgUtil === null ? DASH : fmtPercent(avgUtil, locale)} tone="neutral" delay={60} />
        <Kpi label={t.ghPowerNow} hint={t.ghPowerNow} value={totalPower === null ? DASH : fmtNumber(totalPower, locale, 0)} unit="W" tone="neutral" delay={120} />
        <Kpi label={t.ghMaxTemp} hint={t.ghMaxTemp} value={maxTemp === null ? DASH : fmtNumber(maxTemp, locale, 0)} unit="°C" tone={maxTemp !== null && maxTemp >= 85 ? "warn" : "neutral"} delay={180} />
        <Kpi label={t.ghXidGpus} hint={t.ghXidTitle} value={xidGpus === null ? DASH : String(xidGpus)} tone={xidGpus ? "bad" : "neutral"} delay={240} sub={window} />
      </div>

      <section className="card p-5 mt-4 rise">
        <h2 className="label mb-2">{t.ghMetric[metric]} · {window}</h2>
        {hist?.state === "ok" ? <EChart option={big} height={320} label={`${t.ghMetric[metric]} ${window}`} />
          : <p className="absent rounded-xl py-20 text-center" style={{ color: "var(--ink-2)" }}>{hist === null ? t.connecting : t.noData}</p>}
      </section>

      <section className="card p-5 mt-4 rise">
        <h2 className="label mb-2">{t.ghXidTitle} · {window}</h2>
        <XidTimeline data={xid} names={names} t={t} />
      </section>

      <h2 className="label mt-6 mb-2">{t.ghHistory} · {t.ghMetric[metric]}</h2>
      <div className="grid gap-3 grid-cols-1 sm:grid-cols-2 lg:grid-cols-4">
        {gpus.map((g, i) => <GpuCard key={g} g={g} i={i} owners={ownersOf(g)} state={stateOf(g)} points={series[g] ?? []} step={step} metric={metric}
          current={now[metric][g] ?? null} fmt={fmt} t={t} xid={xid} />)}
      </div>
    </main>
  );
}

function GpuCard({ g, i, owners, state, points, step, metric, current, fmt, t, xid }: {
  g: string; i: number; owners: string[]; state: GpuState | null; points: [number, number][]; step: number; metric: Metric;
  current: number | null; fmt: (v: number) => string; t: Dict; xid: SeriesPayload | null;
}) {
  const option = useMemo(() => lineOption({ [g]: points }, step, fmt, () => `GPU ${g}`, metric, true), [g, points, step, fmt, metric]);
  const values = points.map(([, v]) => v);
  const peak = values.length ? Math.max(...values) : null;
  const avg = values.length ? values.reduce((a, b) => a + b, 0) / values.length : null;
  const hadXid = xid?.state === "ok" && xid.series.some((s) => s.labels.gpu === g && s.points.some(([, v]) => v > 0));
  return (
    <article className="card p-4 rise" style={{ animationDelay: `${i * 40}ms`, borderTop: `3px solid ${gpuColor(g)}`, borderColor: hadXid ? "var(--bad)" : undefined }}>
      <header className="flex items-baseline justify-between gap-2">
        <h3 className="num font-semibold">GPU {g}</h3>
        <span className="num text-lg font-semibold">{current === null ? DASH : fmt(current)}</span>
      </header>
      <p className="text-xs truncate" style={{ color: owners.length ? "var(--ink)" : state ? STATE_TONE[state] : "var(--absent)" }}>
        {owners.length ? owners.join(", ") : state ? t.gaState[state] : DASH}</p>
      <div className="mt-2">{points.length ? <EChart option={option} height={70} label={`GPU ${g}`} />
        : <div className="absent rounded-md h-[70px]" />}</div>
      <p className="num text-xs mt-1 flex justify-between" style={{ color: "var(--ink-2)" }}>
        <span>{t.ghAvg} {avg === null ? DASH : fmt(avg)}</span><span>{t.ghPeak} {peak === null ? DASH : fmt(peak)}</span>
      </p>
      {hadXid && <p className="text-xs font-semibold mt-1" style={{ color: "var(--bad)" }}>XID</p>}
    </article>
  );
}
