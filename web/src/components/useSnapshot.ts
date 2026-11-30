"use client";
import { useEffect, useState } from "react";
import type { Snapshot } from "@/lib/snapshot";
import type { RangeResult } from "@/lib/prometheus";

export type LinkState = "connecting" | "live" | "stale";

/** Subscribes to the server-sent snapshot stream. The browser never queries Prometheus directly. */
export function useSnapshot(window: string, sourceKind = "native") {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [link, setLink] = useState<LinkState>("connecting");

  useEffect(() => {
    const es = new EventSource(`/api/stream?window=${window}&sk=${sourceKind}`);
    es.addEventListener("snapshot", (e) => {
      setSnapshot(JSON.parse((e as MessageEvent).data) as Snapshot);
      setLink("live");
    });
    es.addEventListener("failure", () => setLink("stale"));
    es.onerror = () => setLink("stale");
    return () => es.close();
  }, [window, sourceKind]);

  return { snapshot, link };
}

export type SeriesPayload = RangeResult & { id: string; step?: number };

/** Range series for charts, refreshed every minute. */
export function useSeries(id: string, window: string, sourceKind = "native", model?: string) {
  const [data, setData] = useState<SeriesPayload | null>(null);
  useEffect(() => {
    if (!id) return; // disabled (e.g. capability not exposed by this engine): nothing to fetch
    let cancelled = false;
    const load = async () => {
      try {
        const m = model ? `&model=${encodeURIComponent(model)}` : "";
        const res = await fetch(`/api/series?id=${id}&window=${window}&sk=${sourceKind}${m}`, { cache: "no-store" });
        const body = (await res.json()) as SeriesPayload;
        if (!cancelled) setData(body);
      } catch {
        if (!cancelled) setData({ id, state: "error", message: "unreachable" });
      }
    };
    load();
    const t = setInterval(load, 60_000);
    return () => { cancelled = true; clearInterval(t); };
  }, [id, window, sourceKind, model]);
  return data;
}

/** Seconds since the last snapshot, ticking every second. */
export function useAge(generatedAt: number | undefined) {
  // The clock is read only in effects: reading it during render blocks prerendering (cache components).
  const [now, setNow] = useState<number | null>(null);
  useEffect(() => {
    const tick = () => setNow(Date.now());
    const first = setTimeout(tick, 0);
    const t = setInterval(tick, 1000);
    return () => { clearTimeout(first); clearInterval(t); };
  }, []);
  return generatedAt && now ? Math.max(0, Math.round((now - generatedAt) / 1000)) : null;
}
