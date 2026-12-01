"use client";
import type { InstantResult } from "@/lib/prometheus";
import { byLabel, DASH, fmtBytes, fmtCompact, fmtNumber, fmtPercent, scalar, type Locale } from "@/lib/format";
import type { Dict } from "@/lib/i18n";

export const MODEL_COLORS = ["#6d3cff", "#0fa3a3", "#f0732b", "#e0457b", "#2f7de1", "#8fb02d"];
export function modelColor(name: string, all: string[]): string {
  const i = Math.max(0, [...all].sort().indexOf(name));
  return MODEL_COLORS[i % MODEL_COLORS.length];
}

type Tone = "brand" | "ok" | "warn" | "bad" | "neutral";
const TONE: Record<Tone, string> = {
  brand: "var(--brand)", ok: "var(--ok)", warn: "var(--warn)", bad: "var(--bad)", neutral: "var(--ink)",
};

/** Big mono figure that never overflows its card: capped by the container width per glyph (mono ≈ 0.6em). */
export function fitFont(value: string, max = "clamp(2.2rem, 1.4rem + 2.4vw, 3.6rem)"): string {
  return `min(${max}, calc(100cqi / ${(Math.max(4, value.length) * 0.62).toFixed(2)}))`;
}

export function Kpi({ label, hint, value, unit, tone = "neutral", sub, delay = 0 }: {
  label: string; hint: string; value: string; unit?: string; tone?: Tone; sub?: string; delay?: number;
}) {
  const absent = value === DASH;
  return (
    <section className={`card rise p-5 flex flex-col justify-between min-h-[150px] ${absent ? "absent" : ""}`}
      style={{ animationDelay: `${delay}ms` }} title={hint}>
      <h2 className="label">{label}</h2>
      <div style={{ containerType: "inline-size" }}>
        <p className="num font-semibold leading-none mt-4 whitespace-nowrap" style={{ color: absent ? "var(--absent)" : TONE[tone], fontSize: fitFont(value) }}>
          {value}
          {unit && !absent && <span className="text-base font-medium ml-2" style={{ color: "var(--ink-2)" }}>{unit}</span>}
        </p>
      </div>
      <p className="text-sm mt-3" style={{ color: "var(--ink-2)" }}>{sub ?? hint}</p>
    </section>
  );
}

export function StatusPill({ up, t }: { up: number | undefined; t: Dict }) {
  if (up === undefined) return <span className="label" style={{ color: "var(--absent)" }}>{t.noData}</span>;
  const ok = up >= 1;
  return (
    <span className="inline-flex items-center gap-2 rounded-full px-3 py-1 text-sm font-semibold"
      style={{ background: ok ? "var(--ok-soft)" : "var(--bad-soft)", color: ok ? "var(--ok)" : "var(--bad)" }}>
      <span className={`h-2 w-2 rounded-full ${ok ? "pulse" : ""}`} style={{ background: "currentColor" }} />
      {ok ? t.onlineWord : t.offlineWord}
    </span>
  );
}

function speedWord(s: number | undefined, t: Dict) {
  if (s === undefined) return { text: t.noMeasure, color: "var(--absent)" };
  if (s < 1) return { text: `${fmtNumber(s, "en", 2)} s`, color: "var(--ok)" };
  if (s < 3) return { text: `${fmtNumber(s, "en", 1)} s`, color: "var(--warn)" };
  return { text: `${fmtNumber(s, "en", 1)} s`, color: "var(--bad)" };
}

export function Services({ status, ttft, tokens, models, t, locale }: {
  status: InstantResult | undefined; ttft: InstantResult | undefined; tokens: InstantResult | undefined;
  models: string[]; t: Dict; locale: Locale;
}) {
  const rows = status?.state === "ok" ? status.series : [];
  const ttftBy = byLabel(ttft, "model_alias");
  const tokBy = byLabel(tokens, "model_alias");
  return (
    <section className="card p-5 rise">
      <h2 className="label mb-4">{t.services}</h2>
      {rows.length === 0 && <p className="absent rounded-xl p-6 text-sm" style={{ color: "var(--ink-2)" }}>{t.noData}</p>}
      <ul>
        {[...rows].sort((a, b) => (a.labels.model_alias ?? "").localeCompare(b.labels.model_alias ?? "")).map((s) => {
          const model = s.labels.model_alias ?? "?";
          const sp = speedWord(ttftBy[model], t);
          return (
            <li key={`${model}-${s.labels.engine_instance_id}`} style={{ borderTop: "1px solid var(--line)" }} className="py-4 first:border-t-0 grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 items-center">
              <div className="flex items-center gap-3 min-w-0">
                <span className="h-3 w-3 rounded-sm shrink-0" style={{ background: modelColor(model, models) }} />
                <span className="font-semibold truncate">{model}</span>
                <span className="label hidden sm:inline">{s.labels.engine}</span>
              </div>
              <StatusPill up={s.value} t={t} />
              <p className="text-sm col-span-2 flex flex-wrap gap-x-5" style={{ color: "var(--ink-2)" }}>
                <span>{t.firstToken}: <b className="num" style={{ color: sp.color }}>{sp.text}</b></span>
                <span>{t.served}: <b className="num" style={{ color: "var(--ink)" }}>{fmtCompact(tokBy[model] ?? null, locale)}</b></span>
              </p>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function Ring({ ratio, color }: { ratio: number | null; color: string }) {
  const r = 34, c = 2 * Math.PI * r;
  const v = ratio === null ? 0 : Math.min(1, Math.max(0, ratio));
  return (
    <svg viewBox="0 0 84 84" className="w-[84px] h-[84px] -rotate-90" aria-hidden>
      <circle cx="42" cy="42" r={r} fill="none" stroke="var(--line)" strokeWidth="9" />
      {ratio !== null && (
        <circle cx="42" cy="42" r={r} fill="none" stroke={color} strokeWidth="9" strokeLinecap="round"
          strokeDasharray={`${c * v} ${c}`} style={{ transition: "stroke-dasharray 700ms cubic-bezier(0.16,1,0.3,1)" }} />
      )}
    </svg>
  );
}

export function Gpus({ results, models, t, locale }: {
  results: Record<string, InstantResult>; models: string[]; t: Dict; locale: Locale;
}) {
  const ratio = byLabel(results.gpuMemoryUsedRatio, "gpu");
  const bytes = byLabel(results.gpuMemoryUsedBytes, "gpu");
  const util = byLabel(results.gpuUtilization, "gpu");
  const temp = byLabel(results.gpuTemperature, "gpu");
  const power = byLabel(results.gpuPower, "gpu");
  const xid = byLabel(results.gpuXidWindow, "gpu");
  const uuidOf = results.gpuMemoryUsedBytes?.state === "ok"
    ? Object.fromEntries(results.gpuMemoryUsedBytes.series.map((s) => [s.labels.gpu, s.labels.gpu_uuid])) : {};
  const modelsOf: Record<string, string[]> = {};
  if (results.gpuBindings?.state === "ok") {
    for (const s of results.gpuBindings.series) (modelsOf[s.labels.gpu_uuid] ??= []).push(s.labels.model_alias);
  }
  // Declared use without metrics (inventory unmanaged_usage) is known, not "unmapped".
  if (results.gpuUnmanaged?.state === "ok") {
    for (const s of results.gpuUnmanaged.series) (modelsOf[s.labels.gpu_uuid] ??= []).push(s.labels.owner);
  }
  const gpus = Object.keys(ratio).sort((a, b) => Number(a) - Number(b));
  const expected = scalar(results.gpuExpected);
  if (gpus.length === 0) {
    return <p className="card absent p-8 text-center" style={{ color: "var(--ink-2)" }}>{t.noGpu}</p>;
  }
  return (
    <div className="grid gap-3 grid-cols-2 md:grid-cols-4">
      {gpus.map((g, i) => {
        const r = ratio[g] ?? null;
        const errors = xid[g];
        const tone = errors !== undefined && errors > 0 ? "var(--bad)" : r !== null && r >= 0.9 ? "var(--warn)" : "var(--brand)";
        const owners = modelsOf[uuidOf[g]] ?? [];
        return (
          <article key={g} className="card p-4 rise" style={{ animationDelay: `${i * 40}ms`, borderColor: errors ? "var(--bad)" : undefined }}>
            <header className="flex items-center justify-between">
              <h3 className="num text-lg font-semibold">GPU {g}</h3>
              <span className="label" style={{ color: errors === undefined ? "var(--absent)" : errors > 0 ? "var(--bad)" : "var(--ok)" }}>
                {errors === undefined ? DASH : errors > 0 ? t.gpuError : t.healthy}
              </span>
            </header>
            <div className="relative grid place-items-center my-2">
              <Ring ratio={r} color={tone} />
              <span className="absolute num text-lg font-semibold" style={{ color: tone }}>{fmtPercent(r, locale)}</span>
            </div>
            <p className="text-center text-xs num" style={{ color: "var(--ink-2)" }}>{t.vram} {fmtBytes(bytes[g] ?? null, locale)}</p>
            <dl className="grid grid-cols-3 gap-1 mt-3 text-center">
              <div><dt className="label">{t.util}</dt><dd className="num text-sm">{fmtPercent(util[g] ?? null, locale)}</dd></div>
              <div><dt className="label">{t.temp}</dt><dd className="num text-sm">{temp[g] === undefined ? DASH : `${fmtNumber(temp[g], locale)}°`}</dd></div>
              <div><dt className="label">{t.power}</dt><dd className="num text-sm">{power[g] === undefined ? DASH : `${fmtNumber(power[g], locale)} W`}</dd></div>
            </dl>
            <p className="mt-3 flex flex-wrap gap-1 min-h-[22px]">
              {owners.length === 0 && (
                <span className="text-xs" style={{ color: r !== null && r > 0.02 ? "var(--warn)" : "var(--absent)" }}
                  title={r !== null && r > 0.02 ? t.unmapped : t.free}>
                  {r !== null && r > 0.02 ? t.unmapped : t.free}
                </span>
              )}
              {owners.map((m) => (
                <span key={m} className="text-xs font-semibold rounded-md px-2 py-0.5 text-white" style={{ background: modelColor(m, models) }}>{m}</span>
              ))}
            </p>
          </article>
        );
      })}
      {expected !== null && expected > gpus.length && (
        <p className="col-span-full label" style={{ color: "var(--warn)" }}>{gpus.length}/{expected}</p>
      )}
    </div>
  );
}

export function Alerts({ alerts, t }: { alerts: InstantResult | undefined; t: Dict }) {
  const rows = alerts?.state === "ok" ? alerts.series : [];
  return (
    <section className="card p-5 rise">
      <h2 className="label mb-3">{t.alerts}</h2>
      {alerts?.state === "error" && <p className="absent rounded-xl p-4 text-sm">{t.noData}</p>}
      {alerts?.state !== "error" && rows.length === 0 && (
        <p className="flex items-center gap-2 text-sm font-semibold" style={{ color: "var(--ok)" }}>
          <span className="h-2 w-2 rounded-full" style={{ background: "currentColor" }} />{t.noAlerts}
        </p>
      )}
      <ul className="space-y-2">
        {rows.map((a, i) => (
          <li key={i} className="rounded-xl px-3 py-2 text-sm flex justify-between gap-3"
            style={{ background: a.labels.severity === "critical" ? "var(--bad-soft)" : "var(--warn-soft)" }}>
            <b>{a.labels.alertname}</b>
            <span className="num" style={{ color: "var(--ink-2)" }}>{a.labels.target_id ?? (a.labels.gpu ? `GPU ${a.labels.gpu}` : "")}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
