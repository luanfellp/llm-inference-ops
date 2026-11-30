"use client";
import { useEffect, useMemo, useState } from "react";
import type { EChartsOption } from "echarts";
import { TopBar, useApp } from "@/components/AppShell";
import { EChart } from "@/components/EChart";
import { Kpi } from "@/components/sections";
import { DASH, fmtCompact, fmtNumber, type Locale } from "@/lib/format";
import type { Dict } from "@/lib/i18n";
import type { BudgetView } from "@/lib/budget";
import type { KeyReport, Money, OpenAiReport } from "@/lib/openai";

type Payload = OpenAiReport & { cachedAt?: number };
const PERIODS = [1, 7, 30] as const;

function money(m: Money | undefined, locale: Locale): string {
  const entries = Object.entries(m ?? {});
  if (!entries.length) return DASH;
  return entries.map(([cur, v]) => new Intl.NumberFormat(locale, { style: "currency", currency: cur.toUpperCase(),
    minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(v)).join(" + ");
}
function firstAmount(m: Money): number {
  return Object.values(m)[0] ?? 0;
}

function useReport(days: number) {
  const [data, setData] = useState<Payload | null>(null);
  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const res = await fetch(`/api/openai?days=${days}`, { cache: "no-store" });
        const body = (await res.json()) as Payload;
        if (!cancelled) setData(body);
      } catch {
        if (!cancelled) setData({ state: "error", message: "console unreachable" });
      }
    };
    load();
    const t = setInterval(load, 5 * 60_000);
    return () => { cancelled = true; clearInterval(t); };
  }, [days]);
  return data;
}

function relative(ts: number | null, locale: Locale, t: Dict): string {
  if (!ts) return t.oaNever;
  const diff = ts * 1000 - Date.now();
  const rtf = new Intl.RelativeTimeFormat(locale, { numeric: "auto" });
  const mins = Math.round(diff / 60000);
  if (Math.abs(mins) < 60) return rtf.format(mins, "minute");
  const hours = Math.round(mins / 60);
  if (Math.abs(hours) < 48) return rtf.format(hours, "hour");
  return rtf.format(Math.round(hours / 24), "day");
}

function KeyRow({ k, max, t, locale }: { k: KeyReport; max: number; t: Dict; locale: Locale }) {
  const share = max > 0 ? firstAmount(k.cost) / max : 0;
  const idle = k.requests === 0 && !Object.keys(k.cost).length;
  return (
    <li className="py-4 grid gap-3 md:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)_minmax(0,1fr)] items-center"
      style={{ borderTop: "1px solid var(--line)", opacity: idle ? 0.6 : 1 }}>
      <div className="min-w-0">
        <p className="font-semibold truncate">{k.name ?? <span style={{ color: "var(--warn)" }}>{t.oaUnlisted}</span>}</p>
        <p className="num text-xs truncate" style={{ color: "var(--ink-2)" }}>
          {k.redacted ?? k.id}{k.project && <> · {k.project}</>}{k.ownerType && <> · {k.ownerType}</>}
        </p>
        <p className="mt-1 flex flex-wrap gap-1">
          {k.models.slice().sort((a, b) => b.requests - a.requests).slice(0, 4).map((m) => (
            <span key={m.model} className="num text-[11px] rounded-md px-1.5 py-0.5" style={{ background: "var(--surface-2)", border: "1px solid var(--line)" }}>
              {m.model} · {fmtCompact(m.requests, locale)}
            </span>
          ))}
          {idle && <span className="text-xs" style={{ color: "var(--absent)" }}>{t.oaIdle}</span>}
        </p>
      </div>
      <div className="text-sm"><span className="label block">{t.oaRequests}</span><span className="num">{fmtCompact(k.requests, locale)}</span></div>
      <div className="text-sm">
        <span className="label block">{t.oaTokensIn} / {t.oaTokensOut}</span>
        <span className="num">{fmtCompact(k.inputTokens, locale)} / {fmtCompact(k.outputTokens, locale)}</span>
        {k.cachedTokens > 0 && <span className="num text-xs block" style={{ color: "var(--ink-2)" }}>{fmtCompact(k.cachedTokens, locale)} {t.oaCached}</span>}
      </div>
      <div>
        <span className="label block">{t.oaCost}</span>
        <span className="num text-lg font-semibold">{money(k.cost, locale)}</span>
        <span className="block h-1.5 rounded-full mt-1" style={{ background: "var(--line)" }}>
          <span className="block h-1.5 rounded-full" style={{ width: `${Math.round(share * 100)}%`, background: "var(--brand)" }} />
        </span>
        <span className="text-xs" style={{ color: "var(--ink-2)" }}>{t.oaLastUsed}: {relative(k.lastUsedAt, locale, t)}</span>
      </div>
    </li>
  );
}

function useBudget() {
  const [data, setData] = useState<BudgetView | null>(null);
  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const res = await fetch("/api/openai/budget", { cache: "no-store" });
        const body = (await res.json()) as BudgetView;
        if (!cancelled) setData(body);
      } catch {
        if (!cancelled) setData({ state: "error", message: "console unreachable" });
      }
    };
    load();
    const t = setInterval(load, 5 * 60_000);
    return () => { cancelled = true; clearInterval(t); };
  }, []);
  return data;
}

function BudgetCard({ t, locale }: { t: Dict; locale: Locale }) {
  const b = useBudget();
  if (!b || b.state === "not_configured") {
    return b ? <p className="text-sm mb-4" style={{ color: "var(--ink-2)" }}>{t.bgNotConfigured}</p> : null;
  }
  if (b.state !== "ok") {
    return (
      <section className="card p-5 mb-4 rise" style={{ borderColor: "var(--bad)" }}>
        <h2 className="label">{t.bgTitle}</h2>
        <p className="num text-sm mt-1" style={{ color: "var(--bad)" }}>{b.message}</p>
      </section>
    );
  }
  const m = (v: number) => money({ [b.budget.currency]: v }, locale);
  const willExceed = b.projected !== null && b.projected > b.budget.amount;
  const tone = b.usedRatio >= 1 ? "var(--bad)" : b.usedRatio >= 0.8 || willExceed ? "var(--warn)" : "var(--ok)";
  const status = b.usedRatio >= 1 ? t.bgOver : b.usedRatio >= 0.8 ? t.bgNear : willExceed ? t.bgWillExceed : t.bgOnTrack;
  const pct = Math.min(1, b.usedRatio);
  const ends = new Date((b.end - 1) * 1000).toLocaleDateString(locale, { day: "2-digit", month: "2-digit", timeZone: "UTC" });
  return (
    <section className="card p-5 mb-4 rise" style={{ borderColor: tone }}>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="label">{t.bgTitle}</h2>
        <span className="text-sm font-semibold" style={{ color: tone }}>{status}</span>
      </div>
      <p className="mt-2">
        <span className="num text-3xl font-semibold">{m(b.spent)}</span>
        <span style={{ color: "var(--ink-2)" }}> {t.bgOf} <b className="num">{m(b.budget.amount)}</b> · {fmtNumber(b.usedRatio * 100, locale, 0)}% {t.bgUsed}</span>
      </p>
      <div className="relative h-3 rounded-full mt-3" style={{ background: "var(--line)" }}
        role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(b.usedRatio * 100)} aria-label={t.bgTitle}>
        <div className="h-3 rounded-full" style={{ width: `${pct * 100}%`, background: tone, transition: "width 600ms ease" }} />
        <div className="absolute top-[-3px] h-[18px] w-px" style={{ left: "80%", background: "var(--ink-2)" }} title="80%" />
      </div>
      <p className="text-sm mt-2 flex flex-wrap gap-x-6 gap-y-1" style={{ color: "var(--ink-2)" }}>
        <span>{b.projected === null ? t.bgProjectionLater : <>{t.bgProjected}: <b className="num" style={{ color: willExceed ? "var(--warn)" : "var(--ink)" }}>{m(b.projected)}</b></>}</span>
        <span>{t.bgResets} <span className="num">{ends}</span></span>
      </p>
    </section>
  );
}

export function OpenAiUsage() {
  const { t, locale } = useApp();
  const [days, setDays] = useState<number>(7);
  const data = useReport(days);
  const ok = data?.state === "ok" ? data : null;

  const daily = useMemo<EChartsOption>(() => {
    const rows = ok?.dailyCost ?? [];
    const cur = Object.keys(ok?.totalCost ?? {})[0] ?? "usd";
    return {
      grid: { left: 8, right: 12, top: 12, bottom: 8, containLabel: true },
      tooltip: { trigger: "axis", valueFormatter: (v) => money({ [cur]: Number(v) }, locale) },
      xAxis: { type: "category", data: rows.map((r) => new Date(r.day * 1000).toLocaleDateString(locale, { day: "2-digit", month: "2-digit" })),
        axisLabel: { color: "#8a8494" } },
      yAxis: { type: "value", axisLabel: { color: "#8a8494" }, splitLine: { lineStyle: { color: "rgba(128,128,128,0.2)" } } },
      series: [{ type: "bar", data: rows.map((r) => r.cost[cur] ?? 0), itemStyle: { color: "#6d3cff", borderRadius: [6, 6, 0, 0] }, barMaxWidth: 36 }],
    };
  }, [ok, locale]);

  const maxCost = Math.max(0, ...(ok?.keys ?? []).map((k) => firstAmount(k.cost)));

  return (
    <main className="mx-auto max-w-[1400px] px-4 sm:px-8 py-8">
      <TopBar title={t.oaTitle} subtitle={t.oaSubtitle} showWindow={false} />
      <div role="group" aria-label={t.oaDays} className="card inline-flex p-1 gap-1 mb-5">
        {PERIODS.map((d) => (
          <button key={d} type="button" onClick={() => setDays(d)} aria-pressed={days === d}
            className="num px-3 py-1 rounded-lg text-sm" style={days === d ? { background: "var(--ink)", color: "var(--bg)" } : { color: "var(--ink-2)" }}>
            {d} {d === 1 ? t.oaDay : t.oaDaysWord}
          </button>
        ))}
      </div>

      {data?.state !== "not_configured" && <BudgetCard t={t} locale={locale} />}
      {data === null && <p className="card absent p-10 text-center" style={{ color: "var(--ink-2)" }}>{t.connecting}</p>}
      {data?.state === "not_configured" && (
        <section className="card p-8 rise">
          <h2 className="font-semibold text-xl">{t.oaNotConfigured}</h2>
          <p className="mt-2" style={{ color: "var(--ink-2)" }}>{t.oaNotConfiguredHint}</p>
        </section>
      )}
      {data?.state === "error" && (
        <section className="card p-8 rise" style={{ borderColor: "var(--bad)" }}>
          <h2 className="font-semibold" style={{ color: "var(--bad)" }}>{t.noData}</h2>
          <p className="num text-sm mt-1" style={{ color: "var(--ink-2)" }}>{data.message}</p>
        </section>
      )}

      {ok && (
        <>
          <div className="grid gap-4 grid-cols-1 sm:grid-cols-2 lg:grid-cols-4">
            <Kpi label={t.oaCost} hint={t.oaCostNote} value={money(ok.totalCost, locale)} tone="brand" sub={`${days} ${days === 1 ? t.oaDay : t.oaDaysWord}`} />
            <Kpi label={t.oaRequests} hint={t.oaRequests} value={fmtCompact(ok.totals.requests, locale)} tone="neutral" delay={60} />
            <Kpi label={t.oaTokensIn} hint={t.oaTokensIn} value={fmtCompact(ok.totals.inputTokens, locale)} tone="neutral" delay={120} />
            <Kpi label={t.oaTokensOut} hint={t.oaTokensOut} value={fmtCompact(ok.totals.outputTokens, locale)} tone="neutral" delay={180} />
          </div>
          <section className="card p-5 mt-4 rise">
            <h2 className="label mb-2">{t.oaDaily}</h2>
            {ok.dailyCost.length ? <EChart option={daily} height={220} label={t.oaDaily} />
              : <p className="absent py-12 text-center" style={{ color: "var(--ink-2)" }}>{t.noData}</p>}
          </section>
          <section className="card p-5 mt-4 rise">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="label">{t.oaKeys} · {ok.keys.length}</h2>
              {Object.keys(ok.unattributedCost).length > 0 && (
                <span className="text-sm" style={{ color: "var(--ink-2)" }}>{t.oaUnattributed}: <b className="num">{money(ok.unattributedCost, locale)}</b></span>
              )}
            </div>
            <ul className="mt-2">
              {ok.keys.map((k) => <KeyRow key={k.id} k={k} max={maxCost} t={t} locale={locale} />)}
            </ul>
            {ok.keys.length === 0 && <p className="absent rounded-xl p-6 mt-3 text-center" style={{ color: "var(--ink-2)" }}>{t.noData}</p>}
          </section>
          <p className="text-xs mt-4" style={{ color: "var(--ink-2)" }}>
            {t.oaCostNote} {data?.cachedAt && <span className="num">· {t.oaUpdated} {new Date(data.cachedAt).toLocaleTimeString(locale)}</span>}
          </p>
        </>
      )}
    </main>
  );
}
