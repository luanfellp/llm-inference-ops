"use client";
import { useEffect, useRef } from "react";
import type { EChartsOption } from "echarts";

/** Thin ECharts wrapper: loads echarts on the client only and resizes with its container. */
export function EChart({ option, height = 260, label }: { option: EChartsOption; height?: number; label: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const chart = useRef<import("echarts").ECharts | null>(null);
  const latest = useRef(option);

  useEffect(() => {
    let disposed = false;
    let ro: ResizeObserver | undefined;
    import("echarts").then((echarts) => {
      if (disposed || !ref.current) return;
      chart.current = echarts.init(ref.current, undefined, { renderer: "svg" });
      chart.current.setOption(latest.current);
      // The container may have no width yet (mobile, first paint): resize once layout settles.
      requestAnimationFrame(() => chart.current?.resize());
      ro = new ResizeObserver(() => chart.current?.resize());
      ro.observe(ref.current);
    });
    return () => { disposed = true; ro?.disconnect(); chart.current?.dispose(); chart.current = null; };
  }, []);

  useEffect(() => {
    latest.current = option;
    chart.current?.setOption(option, { notMerge: true });
  }, [option]);

  return <div ref={ref} role="img" aria-label={label} style={{ height, width: "100%" }} />;
}
