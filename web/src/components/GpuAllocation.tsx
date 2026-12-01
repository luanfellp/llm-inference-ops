"use client";
import { DASH, fmtBytes, fmtNumber, fmtPercent, type Locale } from "@/lib/format";
import type { Dict } from "@/lib/i18n";
import type { Allocation, GpuRow, GpuState, ServiceView } from "@/lib/allocation";

/** Semantic colour per state: green = capacity available, brand = serving, amber = needs a look, red = broken. */
export const STATE_TONE: Record<GpuState, string> = {
  allocated: "var(--brand)", unmanaged: "var(--ink-2)", free: "var(--ok)", unexplained: "var(--warn)",
  unobserved: "var(--warn)", down: "var(--bad)", suspect: "var(--bad)", unknown: "var(--absent)",
};
const SUMMARY_ORDER: GpuState[] = ["free", "allocated", "unmanaged", "unexplained", "down", "unobserved", "suspect", "unknown"];

function Chip({ state, t }: { state: GpuState; t: Dict }) {
  const tone = STATE_TONE[state];
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-semibold whitespace-nowrap"
      style={{ color: tone, background: `color-mix(in srgb, ${tone} 13%, transparent)` }}>
      <span className="h-1.5 w-1.5 rounded-full" style={{ background: "currentColor" }} />{t.gaState[state]}
    </span>
  );
}

function Service({ s, t, locale }: { s: ServiceView; t: Dict; locale: Locale }) {
  const up = s.up === 1 ? "var(--ok)" : s.up === 0 ? "var(--bad)" : "var(--absent)";
  return (
    <li className="pt-2 mt-2" style={{ borderTop: "1px dashed var(--line)" }}>
      <p className="flex items-center gap-1.5 min-w-0">
        <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: up }}
          aria-label={s.up === 1 ? t.onlineWord : s.up === 0 ? t.offlineWord : t.noMeasure} />
        <span className="font-semibold truncate">{s.model}</span>
      </p>
      <p className="num text-xs truncate" style={{ color: "var(--ink-2)" }}>{s.engine} · {s.instanceId}</p>
      <p className="num text-xs mt-0.5 flex flex-wrap gap-x-3" style={{ color: "var(--ink-2)" }}>
        {s.kv !== null && <span>KV {fmtPercent(s.kv, locale)}</span>}
        <span>{t.gaRunning} {s.running === null ? DASH : fmtNumber(s.running, locale)}</span>
        <span style={{ color: s.waiting ? "var(--warn)" : undefined }}>{t.gaWaiting} {s.waiting === null ? DASH : fmtNumber(s.waiting, locale)}</span>
      </p>
    </li>
  );
}

function Tile({ row, i, t, locale }: { row: GpuRow; i: number; t: Dict; locale: Locale }) {
  const tone = STATE_TONE[row.state];
  const ratio = row.usedBytes !== null && row.totalBytes ? row.usedBytes / row.totalBytes : null;
  return (
    <article className={`card p-4 rise flex flex-col ${row.state === "unknown" ? "absent" : ""}`}
      style={{ animationDelay: `${i * 35}ms`, boxShadow: `inset 3px 0 0 ${tone}, var(--shadow)` }}>
      <header className="flex items-center justify-between gap-2">
        <h3 className="num font-semibold">{row.gpu === null ? "GPU ?" : `GPU ${row.gpu}`}</h3>
        <Chip state={row.state} t={t} />
      </header>
      <div className="mt-3">
        <div className="h-1.5 rounded-full overflow-hidden" style={{ background: "var(--line)" }}>
          {ratio !== null && <div className="h-full rounded-full origin-left" style={{ transform: `scaleX(${Math.min(1, ratio)})`, background: tone }} />}
        </div>
        <p className="num text-xs mt-1 flex justify-between" style={{ color: "var(--ink-2)" }}>
          <span>{row.usedBytes === null ? DASH : fmtBytes(row.usedBytes, locale)}{row.totalBytes !== null && <> / {fmtBytes(row.totalBytes, locale)}</>}</span>
          <span>{row.utilization === null ? "" : `${t.gaUtil} ${fmtPercent(row.utilization, locale)}`}</span>
        </p>
      </div>
      {row.services.length > 0 && <ul className="text-sm">{row.services.map((s) => <Service key={s.targetId} s={s} t={t} locale={locale} />)}</ul>}
      {row.services.length === 0 && (
        <p className="text-xs mt-2 leading-snug" style={{ color: row.state === "unexplained" ? "var(--warn)" : "var(--ink-2)" }}>
          {row.state === "unmanaged" ? <>{t.gaUnmanagedBy} <b className="num">{row.owner}</b> · {t.gaNoMetrics}</> : t.gaHint[row.state]}
        </p>
      )}
      {row.gpu === null && <p className="num text-[11px] mt-auto pt-2 truncate" style={{ color: "var(--ink-2)" }}>{row.uuid}</p>}
    </article>
  );
}

export function GpuAllocation({ map, t, locale }: { map: Allocation | null; t: Dict; locale: Locale }) {
  if (!map) return <p className="card absent p-8 text-center" style={{ color: "var(--ink-2)" }}>{t.connecting}</p>;
  if (map.rows.length === 0) return <p className="card absent p-8 text-center" style={{ color: "var(--ink-2)" }}>{t.noGpu}</p>;
  const attention = map.summary.unexplained + map.summary.down + map.summary.unobserved + map.summary.suspect + map.summary.unknown;
  return (
    <section aria-labelledby="ga-title" className="mb-6">
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3 mb-3">
        <div>
          <h2 id="ga-title" className="label">{t.gaTitle}</h2>
          <p className="mt-1 flex items-baseline gap-2">
            <span className="num font-semibold leading-none" style={{ fontSize: "clamp(1.8rem, 1.3rem + 1.4vw, 2.6rem)", color: map.summary.free ? "var(--ok)" : "var(--ink)" }}>
              {map.summary.free}</span>
            <span style={{ color: "var(--ink-2)" }}>{map.summary.free === 1 ? t.gaFreeOne : t.gaFreeMany} / {map.summary.total}
              {map.freeGpuBytes !== null && <> · <span className="num" style={{ color: "var(--ink)" }}>{fmtBytes(map.freeGpuBytes, locale)}</span> {t.gaAvailable}</>}
            </span>
          </p>
        </div>
        <ul className="flex flex-wrap gap-1.5" aria-label={t.gaTitle}>
          {SUMMARY_ORDER.filter((s) => map.summary[s] > 0).map((s) => (
            <li key={s} className="inline-flex items-center gap-1"><Chip state={s} t={t} /><span className="num text-xs" style={{ color: "var(--ink-2)" }}>{map.summary[s]}</span></li>
          ))}
        </ul>
      </div>
      {attention > 0 && <p role="status" className="text-sm mb-3" style={{ color: "var(--warn)" }}>{t.gaAttention}</p>}
      <div className="grid gap-3 grid-cols-1 sm:grid-cols-2 lg:grid-cols-4">
        {map.rows.map((row, i) => <Tile key={row.uuid} row={row} i={i} t={t} locale={locale} />)}
      </div>
    </section>
  );
}
