"use client";
import { useEffect, useMemo, useState } from "react";
import type { EChartsOption } from "echarts";
import { TopBar, useApp } from "@/components/AppShell";
import { EChart } from "@/components/EChart";
import { DASH, fmtNumber, withGaps, type Locale } from "@/lib/format";
import type { Dict } from "@/lib/i18n";
import { probeHealth, type Health, type ProbeSlo, type SloView } from "@/lib/slo";

const REFRESH_MS = 60_000;
const SMALL_SAMPLE = 100;
const TONE: Record<Health, string> = { ok: "var(--ok)", at_risk: "var(--warn)", breached: "var(--bad)", no_data: "var(--absent)" };
const RESULT_TONE: Record<string, string> = { success: "var(--ok)", timeout: "var(--warn)", no_content: "var(--warn)" };

function useSlo() {
  const [data, setData] = useState<SloView | null>(null);
  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const res = await fetch("/api/slo", { cache: "no-store" });
        const body = (await res.json()) as SloView;
        if (!cancelled) setData(body);
      } catch {
        if (!cancelled) setData({ state: "error", message: "console unreachable" });
      }
    };
    load();
    const t = setInterval(load, REFRESH_MS);
    return () => { cancelled = true; clearInterval(t); };
  }, []);
  return data;
}

const pct = (v: number | null, locale: Locale, digits = 1) => (v === null ? DASH : `${fmtNumber(v * 100, locale, digits)}%`);
const sec = (v: number | null, locale: Locale) =>
  v === null ? DASH : v < 1 ? `${fmtNumber(v * 1000, locale, 0)} ms` : `${fmtNumber(v, locale, 2)} s`;

function ago(ts: number | null, now: number, locale: Locale): string {
  if (ts === null) return DASH;
  const mins = Math.round((ts * 1000 - now) / 60000);
  const rtf = new Intl.RelativeTimeFormat(locale, { numeric: "auto" });
  return Math.abs(mins) < 120 ? rtf.format(mins, "minute") : rtf.format(Math.round(mins / 60), "hour");
}

function Stat({ label, value, sub, tone }: { label: string; value: string; sub?: string; tone?: string }) {
  return (
    <div className={value === DASH ? "absent rounded-lg" : ""}>
      <span className="label block">{label}</span>
      <span className="num text-xl font-semibold" style={tone ? { color: tone } : undefined}>{value}</span>
      {sub && <span className="block text-xs" style={{ color: "var(--ink-2)" }}>{sub}</span>}
    </div>
  );
}

function ProbeCard({ p, t, locale, now, step, delay }: { p: ProbeSlo; t: Dict; locale: Locale; now: number; step: number; delay: number }) {
  const health = probeHealth(p);
  const tone = TONE[health];
  const budget = p.budgetRemaining;
  const chart = useMemo<EChartsOption>(() => ({
    animationDuration: 400,
    grid: { left: 8, right: 8, top: 16, bottom: 30, containLabel: true },
    legend: { bottom: 0, icon: "roundRect", textStyle: { color: "#8a8494" } },
    tooltip: { trigger: "axis" },
    xAxis: { type: "time", axisLabel: { color: "#8a8494" } },
    yAxis: [
      { type: "value", axisLabel: { color: "#8a8494", formatter: (v: number) => sec(v, locale) }, splitLine: { lineStyle: { color: "rgba(128,128,128,0.2)" } } },
      { type: "value", min: 0, max: 1, axisLabel: { color: "#8a8494", formatter: (v: number) => pct(v, locale, 0) }, splitLine: { show: false } },
    ],
    series: [
      { name: t.slFirstContent, type: "line", smooth: true, showSymbol: false, connectNulls: false, lineStyle: { width: 2, color: "#6d3cff" }, itemStyle: { color: "#6d3cff" },
        data: withGaps(p.series.p95, step).map(([ts, v]) => [ts * 1000, v]),
        ...(p.objectiveSeconds !== null ? { markLine: { symbol: "none", silent: true, lineStyle: { color: "#d97a06", type: "dashed" },
          label: { formatter: `${t.slObjective} ${sec(p.objectiveSeconds, locale)}`, color: "#d97a06" }, data: [{ yAxis: p.objectiveSeconds }] } } : {}) },
      { name: t.slSli1h, type: "line", yAxisIndex: 1, step: "end", showSymbol: false, connectNulls: false, lineStyle: { width: 1.5, color: "#0f9d6b" }, itemStyle: { color: "#0f9d6b" },
        data: withGaps(p.series.sli, step).map(([ts, v]) => [ts * 1000, v]) },
    ],
  }), [p, t, locale, step]);

  const small = p.attempts7d !== null && p.attempts7d < SMALL_SAMPLE;
  return (
    <section className="card p-6 rise" style={{ animationDelay: `${delay}ms`, borderLeft: `5px solid ${tone}` }}>
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold">{p.model}</h2>
          <p className="label">{p.engine} · {p.workload} · {t.slEvery} {fmtNumber(p.intervalSeconds / 60, locale, 0)} {t.slMin}</p>
        </div>
        <span className="rounded-full px-3 py-1 text-sm font-semibold" style={{ color: tone, border: `1px solid ${tone}` }}>{t.slHealth[health]}</span>
      </header>

      <div className="mt-5 grid gap-6 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,2fr)]">
        <div>
          <p className="label">SLI · {t.slWindow}</p>
          <p className="num font-semibold tracking-tight" style={{ fontSize: "clamp(2.4rem, 1.8rem + 2vw, 3.6rem)", color: tone }}>{pct(p.sli.d7, locale)}</p>
          <p className="text-sm" style={{ color: "var(--ink-2)" }}>
            {t.slOf} {pct(p.sloTarget, locale)} · {p.attempts7d === null ? DASH : fmtNumber(p.attempts7d, locale, 0)} {t.slAttempts.toLowerCase()}
            {small && <span style={{ color: "var(--warn)" }}> · {t.slSmallSample}</span>}
          </p>
          <div className="mt-4">
            <div className="flex justify-between text-sm"><span className="label">{t.slBudget}</span>
              <span className="num font-semibold" style={{ color: budget !== null && budget <= 0 ? "var(--bad)" : "var(--ink)" }}>
                {budget === null ? DASH : budget <= 0 ? t.slExhausted : pct(budget, locale, 0)}</span></div>
            <div className="h-2.5 rounded-full mt-1.5" style={{ background: "var(--line)" }}>
              <div className="h-2.5 rounded-full" style={{ width: `${Math.max(0, Math.min(1, budget ?? 0)) * 100}%`, background: tone, transition: "width 600ms ease" }} />
            </div>
          </div>
          <div className="mt-5 grid grid-cols-2 gap-4">
            <Stat label={t.slFirstContent} value={sec(p.p95Seconds, locale)} sub={p.objectiveSeconds === null ? undefined : `${t.slObjective} ${sec(p.objectiveSeconds, locale)}`}
              tone={p.p95Seconds !== null && p.objectiveSeconds !== null && p.p95Seconds > p.objectiveSeconds ? "var(--warn)" : undefined} />
            <Stat label={t.slBurn} value={p.burn.h1 === null ? DASH : `${fmtNumber(p.burn.h1, locale, 1)}×`} sub={p.burn.h6 === null ? undefined : `6 h: ${fmtNumber(p.burn.h6, locale, 1)}×`}
              tone={p.burn.h1 !== null && p.burn.h1 > 6 ? "var(--bad)" : undefined} />
            <Stat label={t.slLastRun} value={ago(p.lastRun, now, locale)} />
            <Stat label={t.slConsecutive} value={p.consecutiveFailures === null ? DASH : fmtNumber(p.consecutiveFailures, locale, 0)}
              tone={p.consecutiveFailures !== null && p.consecutiveFailures >= 3 ? "var(--bad)" : undefined} />
          </div>
          <div className="mt-5">
            <span className="label block mb-1.5">{t.slResults}</span>
            <p className="flex flex-wrap gap-1.5">
              {Object.entries(p.results1d).sort(([, a], [, b]) => b - a).map(([r, v]) => (
                <span key={r} className="num text-xs rounded-md px-2 py-0.5" style={{ border: `1px solid ${RESULT_TONE[r] ?? "var(--bad)"}`, color: RESULT_TONE[r] ?? "var(--bad)" }}>
                  {r} · {fmtNumber(v, locale, 0)}</span>
              ))}
              {!Object.keys(p.results1d).length && <span className="text-xs" style={{ color: "var(--absent)" }}>{DASH}</span>}
            </p>
          </div>
        </div>
        <div>
          <h3 className="label mb-1">{t.slChart}</h3>
          <EChart option={chart} height={280} label={`${p.model} ${t.slChart}`} />
          {p.alerts.length > 0 && (
            <ul className="mt-2 text-sm space-y-0.5">
              {p.alerts.map((a) => <li key={a.name} style={{ color: a.severity === "critical" ? "var(--bad)" : "var(--warn)" }}>● {a.name}</li>)}
            </ul>
          )}
        </div>
      </div>
    </section>
  );
}

export function Slo() {
  const { t, locale } = useApp();
  const data = useSlo();
  return (
    <main className="mx-auto max-w-[1400px] px-4 sm:px-8 py-8">
      <TopBar title={t.slTitle} subtitle={t.slSubtitle} showWindow={false} />
      {data === null && <p className="card absent p-10 text-center" style={{ color: "var(--ink-2)" }}>{t.connecting}</p>}
      {data?.state === "error" && (
        <section className="card p-8 rise" style={{ borderColor: "var(--bad)" }}>
          <h2 className="font-semibold" style={{ color: "var(--bad)" }}>{t.noData}</h2>
          <p className="num text-sm mt-1" style={{ color: "var(--ink-2)" }}>{data.message}</p>
        </section>
      )}
      {data?.state === "ok" && data.probes.length === 0 && (
        <section className="card p-8 rise">
          <h2 className="font-semibold text-xl">{t.slNone}</h2>
          <p className="mt-2" style={{ color: "var(--ink-2)" }}>{t.slNoneHint}</p>
        </section>
      )}
      {data?.state === "ok" && (
        <div className="grid gap-5">
          {data.probes.map((p, i) => <ProbeCard key={p.id} p={p} t={t} locale={locale} now={data.generatedAt} step={data.step} delay={i * 80} />)}
        </div>
      )}
      <p className="text-xs mt-6 max-w-3xl" style={{ color: "var(--ink-2)" }}>{t.slPopulation}</p>
    </main>
  );
}
