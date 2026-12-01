"use client";
import { useEffect, useMemo, useState } from "react";
import type { EChartsOption } from "echarts";
import { TopBar, useApp } from "@/components/AppShell";
import { EChart } from "@/components/EChart";
import { fitFont } from "@/components/sections";
import { DASH, fmtCompact, fmtNumber, type Locale } from "@/lib/format";
import type { Dict } from "@/lib/i18n";
import type { BudgetView } from "@/lib/budget";
import type { KeyReport, Money, OpenAiReport } from "@/lib/openai";
import { cacheShare, closedAverage, dailyRows, dayLabel, isStale, perDay } from "@/lib/openaiView";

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
        <span className="label block">{t.oaTokensInOut}</span>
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

const ALERT_AT = 0.8; // matches OpenAiBudgetNearLimit in monitoring/alerts/openai.yml

function fill(template: string, vars: Record<string, string | number>): string {
  return template.replace(/\{(\w+)\}/g, (_, k) => String(vars[k] ?? ""));
}

function cssVar(name: string, fallback: string): string {
  if (typeof document === "undefined") return fallback;
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
}

function BudgetCard({ t, locale }: { t: Dict; locale: Locale }) {
  const b = useBudget();
  if (!b || b.state === "not_configured") {
    return b ? <p className="text-sm mb-6" style={{ color: "var(--ink-2)" }}>{t.bgNotConfigured}</p> : null;
  }
  if (b.state !== "ok") {
    return (
      <section className="card p-5 mb-6 rise" style={{ borderColor: "var(--bad)" }}>
        <h2 className="label">{t.bgTitle}</h2>
        <p className="num text-sm mt-1" style={{ color: "var(--bad)" }}>{b.message}</p>
      </section>
    );
  }
  const m = (v: number) => money({ [b.budget.currency]: v }, locale);
  const willExceed = b.projected !== null && b.projected > b.budget.amount;
  const tone = b.usedRatio >= 1 ? "var(--bad)" : b.usedRatio >= ALERT_AT || willExceed ? "var(--warn)" : "var(--ok)";
  const status = b.usedRatio >= 1 ? t.bgOver : b.usedRatio >= ALERT_AT ? t.bgNear : willExceed ? t.bgWillExceed : t.bgOnTrack;
  const utc = (s: number) => new Date(s * 1000).toLocaleDateString(locale, { day: "2-digit", month: "2-digit", timeZone: "UTC" });
  const monthDays = Math.round((b.end - b.start) / 86400);
  const today = Math.min(monthDays, Math.floor(b.elapsed * monthDays) + 1);
  const pct = (x: number) => `${Math.min(100, Math.max(0, x * 100))}%`;
  return (
    <section className="card p-5 sm:p-6 mb-6 rise relative overflow-hidden"
      style={{ background: `linear-gradient(120deg, color-mix(in srgb, ${tone} 7%, var(--surface)) 0%, var(--surface) 55%)` }}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="label">{t.bgTitle}</h2>
          <p className="mt-3 flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <span className="num font-semibold leading-none" style={{ fontSize: "clamp(2rem, 1.5rem + 1.6vw, 2.75rem)" }}>{m(b.spent)}</span>
            <span style={{ color: "var(--ink-2)" }}>{t.bgOf} <b className="num" style={{ color: "var(--ink)" }}>{m(b.budget.amount)}</b></span>
          </p>
        </div>
        <span className="inline-flex items-center gap-2 rounded-full px-3 py-1 text-sm font-semibold"
          style={{ background: `color-mix(in srgb, ${tone} 14%, transparent)`, color: tone }}>
          <span className="h-2 w-2 rounded-full" style={{ background: "currentColor" }} />
          {status} · <span className="num">{fmtNumber(b.usedRatio * 100, locale, b.usedRatio < 0.1 && b.usedRatio > 0 ? 1 : 0)}%</span>
        </span>
      </div>

      <div className="relative mt-6 mb-7">
        <div className="h-2.5 rounded-full overflow-hidden" style={{ background: "var(--line)" }}
          role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(b.usedRatio * 100)} aria-label={t.bgTitle}>
          <div className="h-full rounded-full origin-left" style={{ transform: `scaleX(${Math.min(1, b.usedRatio)})`, background: tone, transition: "transform 600ms cubic-bezier(0.16, 1, 0.3, 1)" }} />
        </div>
        {/* pace: where spend would be if the budget were consumed evenly through the month */}
        <div className="absolute -top-1.5 h-5.5 w-0.5 rounded-full" style={{ left: pct(b.elapsed), background: "var(--ink)" }} aria-hidden />
        <span className="absolute top-5 text-xs whitespace-nowrap" style={{ left: pct(b.elapsed), color: "var(--ink)",
          transform: `translateX(${b.elapsed < 0.15 ? "-1px" : b.elapsed > 0.85 ? "-100%" : "-50%"})` }}>
          {t.bgToday} · <span className="num">{fill(t.bgDayOf, { d: today, n: monthDays })}</span>
        </span>
        <div className="absolute -top-1 h-4.5 w-px" style={{ left: pct(ALERT_AT), background: "var(--warn)" }} aria-hidden />
        <span className="absolute -top-6 text-xs whitespace-nowrap -translate-x-1/2 num" style={{ left: pct(ALERT_AT), color: "var(--warn)" }}>{t.bgAlertAt}</span>
      </div>

      <dl className="text-sm grid gap-x-8 gap-y-2 sm:grid-cols-[auto_auto_1fr]" style={{ color: "var(--ink-2)" }}>
        <div>
          <dt className="inline">{b.projected === null ? t.bgProjectionLater : `${t.bgProjected}: `}</dt>
          {b.projected !== null && <dd className="inline num font-semibold" style={{ color: willExceed ? "var(--warn)" : "var(--ink)" }}>{m(b.projected)}</dd>}
        </div>
        <div><dt className="inline">{t.bgResets} </dt><dd className="inline num" style={{ color: "var(--ink)" }}>{utc(b.end - 1)}</dd></div>
        <div className="sm:text-right">
          {b.latestDay === null ? <dd>{t.bgNoneYet}</dd>
            : <><dt className="inline">{t.bgLatest} </dt><dd className="inline num" style={{ color: "var(--ink)" }}>{utc(b.latestDay)}</dd></>}
        </div>
      </dl>
    </section>
  );
}

function PeriodPicker({ days, setDays, t }: { days: number; setDays: (d: number) => void; t: Dict }) {
  return (
    <div role="group" aria-label={t.oaDays} className="card inline-flex p-1 gap-1">
      {PERIODS.map((d) => (
        <button key={d} type="button" onClick={() => setDays(d)} aria-pressed={days === d}
          className="num px-3 py-1 rounded-lg text-sm transition-colors hover:text-[var(--ink)]"
          style={days === d ? { background: "var(--ink)", color: "var(--bg)" } : { color: "var(--ink-2)" }}>
          {d === 1 ? "24h" : `${d}d`}
        </button>
      ))}
    </div>
  );
}

function Stat({ label, value, note }: { label: string; value: string; note: string | null }) {
  return (
    <div className="py-3.5" style={{ borderTop: "1px solid var(--line)" }}>
      <dt className="label">{label}</dt>
      <dd className="mt-1 flex flex-wrap items-baseline gap-x-3">
        <span className="num text-2xl font-semibold">{value}</span>
        {note && <span className="text-sm" style={{ color: "var(--ink-2)" }}>{note}</span>}
      </dd>
    </div>
  );
}

export function OpenAiUsage() {
  const { t, locale, theme } = useApp();
  const [days, setDays] = useState<number>(7);
  const data = useReport(days);
  const ok = data?.state === "ok" ? data : null;
  const loading = data === null || isStale(data, days);
  const cur = Object.keys(ok?.totalCost ?? {})[0] ?? "usd";

  const rows = useMemo(() => (ok ? dailyRows(ok.dailyCost, cur, Math.floor(ok.generatedAt / 1000)) : []), [ok, cur]);
  const avgDay = closedAverage(rows);

  const daily = useMemo<EChartsOption>(() => {
    const brand = cssVar("--brand", "#9b7bff");
    const ink2 = cssVar("--ink-2", "#a39daf");
    const line = cssVar("--line", "#2a2733");
    const compact = (v: number) => new Intl.NumberFormat(locale, { style: "currency", currency: cur.toUpperCase(), maximumFractionDigits: v >= 10 ? 0 : 1 }).format(v);
    return {
      grid: { left: 4, right: 8, top: 18, bottom: 4, containLabel: true },
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" },
        formatter: (ps) => {
          const p = (Array.isArray(ps) ? ps : [ps])[0];
          const r = rows[p.dataIndex];
          const v = r.value === null ? t.noData : money({ [cur]: r.value }, locale);
          return `${dayLabel(r.day, locale)}${r.partial ? ` · ${t.oaPartial}` : ""}<br/><b>${v}</b>`;
        } },
      xAxis: { type: "category", data: rows.map((r) => dayLabel(r.day, locale) + (r.partial ? "*" : "")),
        axisLabel: { color: ink2, hideOverlap: true }, axisLine: { lineStyle: { color: line } }, axisTick: { show: false } },
      yAxis: { type: "value", axisLabel: { color: ink2, formatter: (v: number) => compact(v) }, splitLine: { lineStyle: { color: line, type: "dashed" } } },
      series: [{
        type: "bar", barMaxWidth: 28,
        data: rows.map((r) => ({ value: r.value ?? "-", itemStyle: r.partial
          ? { color: "transparent", borderColor: brand, borderWidth: 1.5, borderType: "dashed", borderRadius: [4, 4, 0, 0] }
          : { color: brand, borderRadius: [4, 4, 0, 0] } })),
        emphasis: { itemStyle: { opacity: 0.8 } },
        markLine: avgDay !== null ? { symbol: "none", silent: true, lineStyle: { color: ink2, type: "dashed" },
          label: { color: ink2, formatter: `${t.oaAvg} ${compact(avgDay)}`, position: "insideEndTop" }, data: [{ yAxis: avgDay }] } : undefined,
      }],
    };
    // `theme` is not read here, but flipping it changes the CSS tokens cssVar() reads.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows, avgDay, locale, cur, t, theme]);

  const maxCost = Math.max(0, ...(ok?.keys ?? []).map((k) => firstAmount(k.cost)));
  const period = (d: number) => (d === 1 ? `24 h` : `${d} ${t.oaDaysWord}`);
  const reqPerDay = ok ? perDay(ok.totals.requests, ok.days) : null;
  const cache = ok ? cacheShare(ok.keys) : null;
  const ratio = ok && ok.totals.outputTokens > 0 ? ok.totals.inputTokens / ok.totals.outputTokens : null;
  const totalText = ok ? money(ok.totalCost, locale) : DASH;

  return (
    <main className="mx-auto max-w-[1400px] px-4 sm:px-8 py-8">
      <TopBar title={t.oaTitle} subtitle={t.oaSubtitle} showWindow={false}
        controls={data?.state !== "not_configured" ? <PeriodPicker days={days} setDays={setDays} t={t} /> : null} />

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
        <div aria-busy={loading} style={{ opacity: loading ? 0.45 : 1, transition: "opacity 200ms ease" }}>
          {loading && <p role="status" className="text-sm mb-3" style={{ color: "var(--ink-2)" }}>{t.oaLoadingPeriod}</p>}
          <section className="card rise grid lg:grid-cols-[minmax(0,1fr)_minmax(0,2.2fr)] overflow-hidden">
            <div className="p-5 sm:p-6 lg:border-r" style={{ borderColor: "var(--line)" }}>
              <h2 className="label">{t.oaCost} · <span className="num">{period(ok.days)}</span></h2>
              <div style={{ containerType: "inline-size" }}>
                <p className="num font-semibold leading-none mt-4 whitespace-nowrap" style={{ color: "var(--brand)", fontSize: fitFont(totalText, "3.4rem") }}>{totalText}</p>
              </div>
              <p className="text-sm mt-2" style={{ color: "var(--ink-2)" }}>
                {avgDay !== null && <><span className="num" style={{ color: "var(--ink)" }}>{money({ [cur]: avgDay }, locale)}</span> {t.oaPerDay}</>}
              </p>
              <dl className="mt-5">
                <Stat label={t.oaRequests} value={fmtCompact(ok.totals.requests, locale)}
                  note={ok.days > 1 && reqPerDay !== null ? `${fmtCompact(reqPerDay, locale)} ${t.oaPerDay}` : null} />
                <Stat label={t.oaTokensIn} value={fmtCompact(ok.totals.inputTokens, locale)}
                  note={cache !== null ? `${fmtNumber(cache * 100, locale, 0)}% ${t.oaCacheShare}` : null} />
                <Stat label={t.oaTokensOut} value={fmtCompact(ok.totals.outputTokens, locale)}
                  note={ratio !== null ? `1 ${fill(t.oaOutRatio, { n: fmtNumber(ratio, locale, 0) })}` : null} />
              </dl>
            </div>
            <div className="p-5 sm:p-6 flex flex-col">
              <div className="flex items-baseline justify-between gap-2">
                <h2 className="label">{t.oaDaily}</h2>
                <span className="text-xs" style={{ color: "var(--ink-2)" }}>{t.oaDayUtc} · * {t.oaPartial}</span>
              </div>
              {ok.dailyCost.length ? <div className="flex-1 min-h-[240px] mt-2"><EChart option={daily} height={340} label={t.oaDaily} /></div>
                : <p className="absent flex-1 py-12 text-center rounded-xl mt-2" style={{ color: "var(--ink-2)" }}>{t.noData}</p>}
            </div>
          </section>
          <section className="card p-5 sm:p-6 mt-6 rise">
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
        </div>
      )}
    </main>
  );
}
