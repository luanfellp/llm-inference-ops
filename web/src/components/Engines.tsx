"use client";
import { useMemo, useState } from "react";
import type { EChartsOption } from "echarts";
import { TopBar, useApp } from "@/components/AppShell";
import { EChart } from "@/components/EChart";
import { StatusPill, modelColor } from "@/components/sections";
import { useAge, useSeries, useSnapshot } from "@/components/useSnapshot";
import { fmtNumber, withGaps, type Locale } from "@/lib/format";
import type { Dict } from "@/lib/i18n";
import type { Labels } from "@/lib/prometheus";

const SERIES_COLORS: Record<string, string> = {
  output: "#6d3cff", input: "#2f7de1", running: "#0fa3a3", waiting: "#f0732b",
  p50: "#0f9d6b", p95: "#d97a06", p99: "#d6263b", kv_cache: "#6d3cff", prefix_hit: "#0fa3a3",
  stop: "#0f9d6b", length: "#2f7de1", abort: "#d97a06", error: "#d6263b", repetition: "#8a63d2",
};

function css(name: string): string {
  return typeof document === "undefined" ? "#888" : getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

type Fmt = (v: number) => string;

function SeriesCard({ title, id, model, seriesLabel, fmt, t, unsupported, area = false, names }: {
  title: string; id: string; model: string; seriesLabel: string; fmt: Fmt; t: Dict;
  unsupported?: string | null; area?: boolean; names?: Record<string, string>;
}) {
  const { window } = useApp();
  const data = useSeries(unsupported ? "" : id, window, "native", model);
  const option = useMemo<EChartsOption>(() => {
    const series = data?.state === "ok" ? data.series : [];
    return {
      animationDuration: 400,
      grid: { left: 8, right: 16, top: 12, bottom: 34, containLabel: true },
      legend: { bottom: 0, icon: "roundRect", textStyle: { color: css("--ink-2") } },
      tooltip: { trigger: "axis", valueFormatter: (v) => fmt(Number(v)) },
      xAxis: { type: "time", axisLabel: { color: css("--ink-2") }, axisLine: { lineStyle: { color: css("--line") } } },
      yAxis: { type: "value", axisLabel: { color: css("--ink-2"), formatter: (v: number) => fmt(v) }, splitLine: { lineStyle: { color: css("--line") } } },
      series: series.map((s) => {
        const key = (s.labels as Labels)[seriesLabel] ?? "value";
        const c = SERIES_COLORS[key] ?? "#6d3cff";
        const pts = withGaps(s.points, data?.step ?? 60);
        // Sparse series (gaps): draw markers so an isolated measurement is still visible.
        const sparse = pts.length > s.points.length;
        return { name: names?.[key] ?? key, type: "line", smooth: true, showSymbol: sparse, symbolSize: 5, lineStyle: { width: 2, color: c },
          itemStyle: { color: c }, ...(area ? { areaStyle: { opacity: 0.18, color: c } } : {}),
          connectNulls: false, data: pts.map(([ts, v]) => [ts * 1000, v]) };
      }),
    };
  }, [data, seriesLabel, fmt, area, names]);

  const empty = !unsupported && data !== null && data.state !== "ok";
  return (
    <section className={`card p-5 rise ${unsupported || empty ? "absent" : ""}`}>
      <h3 className="label mb-2">{title}</h3>
      {unsupported ? (
        <div className="py-14 text-center">
          <p className="font-semibold" style={{ color: "var(--ink-2)" }}>{t.notExposed}</p>
          <p className="text-xs mt-1" style={{ color: "var(--absent)" }}>{unsupported}</p>
        </div>
      ) : empty ? (
        <p className="py-16 text-center" style={{ color: "var(--ink-2)" }}>{data?.state === "error" ? t.noData : t.noTraffic}</p>
      ) : (
        <EChart option={option} height={230} label={title} />
      )}
    </section>
  );
}

export function Engines() {
  const { t, locale, window } = useApp();
  const { snapshot, link } = useSnapshot(window);
  const age = useAge(snapshot?.generatedAt);
  const r = snapshot?.results ?? {};

  const services = useMemo(() => (r.serviceStatus?.state === "ok" ? r.serviceStatus.series : [])
    .map((s) => ({ model: s.labels.model_alias ?? "?", engine: s.labels.engine ?? "?", profile: s.labels.compatibility_profile ?? "", up: s.value }))
    .sort((a, b) => a.model.localeCompare(b.model)), [r.serviceStatus]);
  const models = services.map((s) => s.model);
  const [picked, setPicked] = useState<string | null>(null);
  const current = services.find((s) => s.model === picked) ?? services[0];

  const caps = useMemo(() => {
    const out: Record<string, { status: string; limitation: string }> = {};
    if (r.capabilities?.state === "ok" && current) {
      for (const s of r.capabilities.series) {
        if (s.labels.compatibility_profile === current.profile) {
          out[s.labels.capability] = { status: s.labels.status, limitation: s.labels.limitation ?? "" };
        }
      }
    }
    return out;
  }, [r.capabilities, current]);
  const unsupported = (cap: string) => {
    const c = caps[cap];
    if (!c) return Object.keys(caps).length ? t.notDeclared : null;
    return c.status === "supported" ? null : c.limitation || c.status;
  };

  const sec = (v: number) => (v < 1 ? `${fmtNumber(v * 1000, locale, 0)} ms` : `${fmtNumber(v, locale, 2)} s`);
  const tok = (v: number) => `${fmtNumber(v, locale, 1)} tok/s`;
  const count = (v: number) => fmtNumber(v, locale, 1);
  const pct = (v: number) => `${fmtNumber(v * 100, locale, 0)}%`;
  const reqs = (v: number) => `${fmtNumber(v * 60, locale, 2)}/min`;

  return (
    <main className="mx-auto max-w-[1400px] px-4 sm:px-8 py-8">
      <TopBar title={t.engineTitle} subtitle={t.engineSubtitle} link={link} age={age} />
      <div role="tablist" aria-label={t.services} className="flex flex-wrap gap-2 mb-5">
        {services.map((s) => {
          const active = s.model === current?.model;
          return (
            <button key={s.model} role="tab" aria-selected={active} type="button" onClick={() => setPicked(s.model)}
              className="card px-4 py-2.5 text-left transition-transform hover:-translate-y-0.5"
              style={active ? { outline: `2px solid ${modelColor(s.model, models)}`, outlineOffset: 0 } : undefined}>
              <span className="flex items-center gap-2 font-semibold">
                <span className="h-3 w-3 rounded-sm" style={{ background: modelColor(s.model, models) }} />{s.model}
              </span>
              <span className="label">{s.engine}</span>
            </button>
          );
        })}
        {services.length === 0 && <p className="card absent p-6" style={{ color: "var(--ink-2)" }}>{t.noData}</p>}
      </div>

      {current && (
        <>
          <div className="card p-4 mb-4 flex flex-wrap items-center gap-x-6 gap-y-2 rise">
            <StatusPill up={current.up} t={t} />
            <span className="text-sm" style={{ color: "var(--ink-2)" }}>{t.profile}: <b className="num" style={{ color: "var(--ink)" }}>{current.profile || "—"}</b></span>
            <span className="label">{window}</span>
          </div>
          <div key={current.model} className="grid gap-4 grid-cols-1 lg:grid-cols-2">
            <SeriesCard t={t} title={t.throughput} id="engineThroughput" model={current.model} seriesLabel="kind" fmt={tok} area
              names={{ output: t.output, input: t.input }} />
            <SeriesCard t={t} title={t.requests} id="engineRequests" model={current.model} seriesLabel="kind" fmt={count}
              names={{ running: t.running, waiting: t.waiting }} />
            <SeriesCard t={t} title={t.ttft} id="engineTtft" model={current.model} seriesLabel="quantile" fmt={sec} unsupported={unsupported("server_ttft")} />
            <SeriesCard t={t} title={t.itl} id="engineItl" model={current.model} seriesLabel="quantile" fmt={sec} unsupported={unsupported("server_itl")} />
            <SeriesCard t={t} title={t.tpot} id="engineTpot" model={current.model} seriesLabel="quantile" fmt={sec} unsupported={unsupported("server_tpot")} />
            <SeriesCard t={t} title={t.cache} id="engineCache" model={current.model} seriesLabel="kind" fmt={pct} unsupported={unsupported("kv_cache_usage")}
              names={{ kv_cache: t.kvCache, prefix_hit: t.prefixHit }} />
            <SeriesCard t={t} title={t.finish} id="engineFinish" model={current.model} seriesLabel="finished_reason" fmt={reqs} unsupported={unsupported("request_completions")} />
            <SeriesCard t={t} title={t.preemptions} id="enginePreemptions" model={current.model} seriesLabel="kind" fmt={reqs} unsupported={unsupported("preemptions")}
              names={{ value: t.preemptions }} />
          </div>
          <Capabilities caps={caps} t={t} locale={locale} />
        </>
      )}
    </main>
  );
}

function Capabilities({ caps, t }: { caps: Record<string, { status: string; limitation: string }>; t: Dict; locale: Locale }) {
  const rows = Object.entries(caps).sort(([a], [b]) => a.localeCompare(b));
  if (!rows.length) return null;
  const tone = (s: string) => (s === "supported" ? "var(--ok)" : s === "unsupported" ? "var(--absent)" : "var(--warn)");
  return (
    <section className="card p-5 mt-4 rise">
      <h3 className="label mb-3">{t.capabilityList}</h3>
      <ul className="grid gap-x-6 gap-y-2 sm:grid-cols-2 lg:grid-cols-3">
        {rows.map(([cap, c]) => (
          <li key={cap} className="text-sm flex gap-2 items-baseline">
            <span className="h-2 w-2 rounded-full shrink-0 translate-y-[-1px]" style={{ background: tone(c.status) }} />
            <span><b className="num">{cap}</b>{c.limitation && <span style={{ color: "var(--ink-2)" }}> — {c.limitation}</span>}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
