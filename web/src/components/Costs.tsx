"use client";
import { useEffect, useState } from "react";
import { TopBar, useApp } from "@/components/AppShell";
import { Kpi } from "@/components/sections";
import { DASH, fmtCompact, fmtNumber, type Locale } from "@/lib/format";
import type { Dict } from "@/lib/i18n";
import type { CostComparison, LocalCostConfig } from "@/lib/localcost";

type Payload =
  | ({ state: "ok"; declared: LocalCostConfig } & CostComparison)
  | { state: "error" | "invalid"; message: string };
const PERIODS = [1, 7, 30] as const;

function useCosts(days: number) {
  const [data, setData] = useState<Payload | null>(null);
  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const res = await fetch(`/api/costs?days=${days}`, { cache: "no-store" });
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

function money(v: number | null, currency: string, locale: Locale, digits = 2): string {
  if (v === null) return DASH;
  return new Intl.NumberFormat(locale, { style: "currency", currency: currency.toUpperCase(),
    minimumFractionDigits: digits, maximumFractionDigits: digits }).format(v);
}

function RateCard({ title, value, sub, tone, delay }: { title: string; value: string; sub: string; tone: string; delay: number }) {
  return (
    <section className={`card rise p-6 ${value === DASH ? "absent" : ""}`} style={{ animationDelay: `${delay}ms`, borderTop: `4px solid ${tone}` }}>
      <h2 className="label">{title}</h2>
      <p className="num font-semibold tracking-tight mt-3" style={{ fontSize: "clamp(2.2rem, 1.6rem + 2.4vw, 3.6rem)", color: tone }}>{value}</p>
      <p className="text-sm mt-1" style={{ color: "var(--ink-2)" }}>{sub}</p>
    </section>
  );
}

function Comparison({ c, t, locale }: { c: Extract<Payload, { state: "ok" }>; t: Dict; locale: Locale }) {
  const cur = c.currency;
  const local = c.local.perMillion;
  const oa = c.openai.state === "ok" ? c.openai.perMillion : null;
  const ratio = local !== null && oa !== null && local > 0 ? oa / local : null;
  const verdict = ratio === null ? null : ratio >= 1
    ? `${fmtNumber(ratio, locale, 1)}× ${t.coCheaper}` : `${fmtNumber(1 / ratio, locale, 1)}× ${t.coPricier}`;
  const nothingDeclared = c.declared.energyPricePerKwh === null && c.declared.fixedMonthly === null;
  return (
    <>
      {nothingDeclared && (
        <section className="card p-6 mb-4 rise" style={{ borderColor: "var(--warn)" }}>
          <h2 className="font-semibold text-lg">{t.coSetup}</h2>
          <p className="mt-1 text-sm" style={{ color: "var(--ink-2)" }}>{t.coSetupHint}</p>
        </section>
      )}
      <div className="grid gap-4 md:grid-cols-2">
        <RateCard title={t.coLocal} value={money(local, cur, locale, 3)} tone="var(--brand)" delay={0}
          sub={verdict ? `${t.coPerMillion} · ${verdict}` : t.coPerMillion} />
        <RateCard title={t.coOpenai} value={money(oa, cur, locale, 3)} tone="var(--ink)" delay={80}
          sub={c.openai.state === "ok" ? `${t.coPerMillion} · ${fmtCompact(c.openai.tokens, locale)} tokens`
            : t.coOpenaiState[c.openai.state] + (c.openai.message ? ` (${c.openai.message})` : "")} />
      </div>

      {c.equivalent && (
        <section className="card p-6 mt-4 rise" style={{ background: "var(--brand-soft)" }}>
          <h2 className="label">{t.coEquivalent}</h2>
          <div className="mt-3 flex flex-wrap items-end gap-x-10 gap-y-3">
            <p><span className="block text-sm" style={{ color: "var(--ink-2)" }}>{fmtCompact(c.tokens.total ?? 0, locale)} {t.coTokensLocal}, {t.coWouldCost}</span>
              <span className="num text-3xl font-semibold">{money(c.equivalent.openaiCost, cur, locale)}</span></p>
            <p><span className="block text-sm" style={{ color: "var(--ink-2)" }}>{t.coCostLocal}</span>
              <span className="num text-3xl font-semibold">{money(c.local.total, cur, locale)}</span></p>
            <p><span className="block text-sm" style={{ color: "var(--ink-2)" }}>{c.equivalent.difference >= 0 ? t.coSaved : t.coExtra}</span>
              <span className="num text-3xl font-semibold" style={{ color: c.equivalent.difference >= 0 ? "var(--ok)" : "var(--bad)" }}>
                {money(Math.abs(c.equivalent.difference), cur, locale)}</span></p>
          </div>
        </section>
      )}

      <div className="grid gap-4 grid-cols-2 lg:grid-cols-4 mt-4">
        <Kpi label={t.coEnergy} hint={t.coEnergy} value={c.energyKwh === null ? DASH : fmtNumber(c.energyKwh, locale, 1)} unit="kWh" tone="neutral"
          sub={c.declared.energyOverhead !== 1 ? `× ${fmtNumber(c.declared.energyOverhead, locale, 2)}` : undefined} />
        <Kpi label={t.coEnergyCost} hint={t.coEnergyCost} value={money(c.local.energyCost, cur, locale)} tone="neutral" delay={60}
          sub={c.declared.energyPricePerKwh === null ? t.coNotDeclared : `${money(c.declared.energyPricePerKwh, cur, locale, 3)}/kWh`} />
        <Kpi label={t.coFixed} hint={t.coFixed} value={money(c.local.fixedCost, cur, locale)} tone="neutral" delay={120}
          sub={c.declared.fixedMonthly === null ? t.coNotDeclared : `${money(c.declared.fixedMonthly, cur, locale, 0)}${t.coPerMonth}`} />
        <Kpi label={t.coCoverage} hint={t.coCoverage} value={c.coverage === null ? DASH : `${fmtNumber(c.coverage * 100, locale, 0)}%`} tone="neutral" delay={180}
          sub={`${c.days} ${c.days === 1 ? t.oaDay : t.oaDaysWord}`} />
        <Kpi label={t.coTokensIn} hint={t.coTokensIn} value={c.tokens.input === null ? DASH : fmtCompact(c.tokens.input, locale)} tone="neutral" delay={240} />
        <Kpi label={t.coTokensOut} hint={t.coTokensOut} value={c.tokens.output === null ? DASH : fmtCompact(c.tokens.output, locale)} tone="neutral" delay={300} />
      </div>

      {(c.local.partial || (c.coverage !== null && c.coverage < 0.95)) && (
        <ul className="mt-4 text-sm space-y-1" style={{ color: "var(--warn)" }}>
          {c.local.partial && <li>{t.coPartial}</li>}
          {c.coverage !== null && c.coverage < 0.95 && <li>{t.coLowCoverage}</li>}
        </ul>
      )}
      <section className="mt-6 text-sm max-w-3xl" style={{ color: "var(--ink-2)" }}>
        <h2 className="label mb-1">{t.coMethod}</h2>
        <p>{t.coMethodText}</p>
      </section>
    </>
  );
}

export function Costs() {
  const { t, locale } = useApp();
  const [days, setDays] = useState<number>(7);
  const data = useCosts(days);
  return (
    <main className="mx-auto max-w-[1400px] px-4 sm:px-8 py-8">
      <TopBar title={t.coTitle} subtitle={t.coSubtitle} showWindow={false} />
      <div role="group" aria-label={t.oaDays} className="card inline-flex p-1 gap-1 mb-5">
        {PERIODS.map((d) => (
          <button key={d} type="button" onClick={() => setDays(d)} aria-pressed={days === d}
            className="num px-3 py-1 rounded-lg text-sm" style={days === d ? { background: "var(--ink)", color: "var(--bg)" } : { color: "var(--ink-2)" }}>
            {d} {d === 1 ? t.oaDay : t.oaDaysWord}
          </button>
        ))}
      </div>
      {data === null && <p className="card absent p-10 text-center" style={{ color: "var(--ink-2)" }}>{t.connecting}</p>}
      {data && data.state !== "ok" && (
        <section className="card p-8 rise" style={{ borderColor: "var(--bad)" }}>
          <h2 className="font-semibold" style={{ color: "var(--bad)" }}>{t.noData}</h2>
          <p className="num text-sm mt-1" style={{ color: "var(--ink-2)" }}>{data.message}</p>
        </section>
      )}
      {data?.state === "ok" && <Comparison c={data} t={t} locale={locale} />}
    </main>
  );
}
