"use client";
import { useMemo } from "react";
import type { EChartsOption } from "echarts";
import { EChart } from "@/components/EChart";
import { Alerts, Gpus, Kpi, Services, modelColor } from "@/components/sections";
import { useAge, useSeries, useSnapshot } from "@/components/useSnapshot";
import { TopBar, useApp } from "@/components/AppShell";
import { byLabel, fmtCompact, fmtNumber, scalar, withGaps } from "@/lib/format";

function css(name: string): string {
  return typeof window === "undefined" ? "#888" : getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

export function Console() {
  const { t, locale, window } = useApp();
  const { snapshot, link } = useSnapshot(window);
  const age = useAge(snapshot?.generatedAt);
  const trend = useSeries("outputTokensByModel", window);
  const r = snapshot?.results ?? {};

  const models = useMemo(() => Object.keys(byLabel(r.serviceStatus, "model_alias")).sort(), [r.serviceStatus]);
  const online = scalar(r.servicesOnline);
  const expected = scalar(r.servicesExpected);
  const waiting = scalar(r.requestsWaiting);

  const trendOption = useMemo<EChartsOption>(() => {
    const series = trend?.state === "ok" ? trend.series : [];
    return {
      animationDuration: 500,
      grid: { left: 8, right: 16, top: 16, bottom: 36, containLabel: true },
      legend: { bottom: 0, icon: "roundRect", textStyle: { color: css("--ink-2") } },
      tooltip: { trigger: "axis", valueFormatter: (v) => `${fmtNumber(Number(v), locale, 1)} tok/s` },
      xAxis: { type: "time", axisLine: { lineStyle: { color: css("--line") } }, axisLabel: { color: css("--ink-2") } },
      yAxis: { type: "value", splitLine: { lineStyle: { color: css("--line") } }, axisLabel: { color: css("--ink-2") } },
      series: series.map((s) => {
        const name = s.labels.model_alias ?? "?";
        const c = modelColor(name, models);
        return {
          name, type: "line", stack: "all", smooth: true, showSymbol: false, lineStyle: { width: 2, color: c }, itemStyle: { color: c },
          areaStyle: { opacity: 0.25, color: c }, connectNulls: false,
          data: withGaps(s.points, trend?.step ?? 60).map(([ts, v]) => [ts * 1000, v]),
        };
      }),
    };
  }, [trend, models, locale]);

  const shareOption = useMemo<EChartsOption>(() => {
    const by = byLabel(r.tokensByModel, "model_alias");
    const data = Object.entries(by).filter(([, v]) => v > 0).map(([name, value]) => ({ name, value, itemStyle: { color: modelColor(name, models) } }));
    return {
      tooltip: { trigger: "item", valueFormatter: (v) => fmtCompact(Number(v), locale) },
      legend: { bottom: 0, textStyle: { color: css("--ink-2") }, icon: "roundRect" },
      series: [{ type: "pie", radius: ["55%", "80%"], center: ["50%", "44%"], padAngle: 2,
        itemStyle: { borderRadius: 6 }, avoidLabelOverlap: true,
        label: { show: true, formatter: (p) => `${Math.round(Number((p as { percent?: number }).percent ?? 0))}%`, color: css("--ink") }, data }],
    };
  }, [r.tokensByModel, models, locale]);

  const trendEmpty = trend !== null && trend.state !== "ok";
  const shareEmpty = r.tokensByModel?.state !== "ok";

  return (
    <main className="mx-auto max-w-[1400px] px-4 sm:px-8 py-8">
      <TopBar title={t.title} subtitle={t.subtitle} link={link} age={age} />

      <div className="grid gap-4 grid-cols-1 sm:grid-cols-2 lg:grid-cols-4">
        <Kpi label={t.speed} hint={t.speedHint} unit={t.speedUnit} tone="brand"
          value={fmtNumber(scalar(r.outputTokensPerSecond), locale, 1)} />
        <Kpi label={t.served} hint={t.servedHint} tone="neutral" delay={60}
          value={fmtCompact(scalar(r.tokensServed), locale)} sub={`${t.window}: ${window}`} />
        <Kpi label={t.online} hint={t.onlineHint} delay={120}
          tone={online !== null && expected !== null && online < expected ? "bad" : "ok"}
          value={online === null ? "—" : `${fmtNumber(online, locale)}/${fmtNumber(expected, locale)}`} />
        <Kpi label={t.used} hint={t.usedHint} tone="warn" delay={180}
          value={fmtNumber(scalar(r.servicesUsed), locale)}
          sub={`${t.inFlight}: ${fmtNumber(scalar(r.requestsInFlight), locale)} · ${t.waiting}: ${fmtNumber(waiting, locale)}`} />
      </div>

      <div className="grid gap-4 mt-4 grid-cols-1 lg:grid-cols-3">
        <section className={`card p-5 lg:col-span-2 rise ${trendEmpty ? "absent" : ""}`}>
          <h2 className="label">{t.trend}</h2>
          <p className="text-sm mb-2" style={{ color: "var(--ink-2)" }}>{t.trendHint}</p>
          {trendEmpty ? <p className="py-24 text-center" style={{ color: "var(--ink-2)" }}>{t.noData}</p>
            : <EChart option={trendOption} height={280} label={t.trend} />}
        </section>
        <section className={`card p-5 rise ${shareEmpty ? "absent" : ""}`}>
          <h2 className="label">{t.share}</h2>
          <p className="text-sm mb-2" style={{ color: "var(--ink-2)" }}>{t.shareHint}</p>
          {shareEmpty ? <p className="py-24 text-center" style={{ color: "var(--ink-2)" }}>{t.noData}</p>
            : <EChart option={shareOption} height={280} label={t.share} />}
        </section>
      </div>

      <div className="grid gap-4 mt-4 grid-cols-1 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <Services status={r.serviceStatus} ttft={r.ttftP95ByModel} tokens={r.tokensByModel} models={models} t={t} locale={locale} />
        </div>
        <Alerts alerts={r.alertsFiring} t={t} />
      </div>

      <section className="mt-8">
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 mb-3">
          <h2 className="font-semibold text-xl">{t.gpus}</h2>
          <p className="text-sm" style={{ color: "var(--ink-2)" }}>{t.gpusHint}</p>
        </div>
        {snapshot && <Gpus results={r} models={models} t={t} locale={locale} />}
      </section>

      <footer className="mt-10 text-xs flex flex-wrap gap-4 justify-between" style={{ color: "var(--ink-2)" }}>
        <span>{t.absentNote}</span>
        <span className="num">{t.source}: Prometheus · source_kind={snapshot?.sourceKind ?? "—"}</span>
      </footer>
    </main>
  );
}
