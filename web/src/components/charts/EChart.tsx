"use client";

import { useEffect, useRef } from "react";

type Props = {
  option: Record<string, unknown>;
  height: number;
  label: string;
  onEvents?: Record<string, (p: unknown) => void>;
  className?: string;
  /** Narrowest width the chart is drawn at; on a narrower screen it scrolls sideways instead of crowding. */
  minWidth?: number;
};

/**
 * One ECharts instance, created when the chart comes near the viewport. The library is
 * loaded on demand, so pages render and become interactive without it.
 */
export default function EChart({ option, height, label, onEvents, className = "", minWidth }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const chartRef = useRef<{ setOption: (o: unknown, opts?: unknown) => void; dispose: () => void; resize: () => void; on: (e: string, f: (p: unknown) => void) => void; off: (e: string) => void } | null>(null);
  const optionRef = useRef(option);
  optionRef.current = option;
  const eventsRef = useRef(onEvents);
  eventsRef.current = onEvents;

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    let disposed = false;
    let ro: ResizeObserver | null = null;
    const io = new IntersectionObserver(
      async (entries) => {
        if (!entries.some((e) => e.isIntersecting)) return;
        io.disconnect();
        const echarts = (await import("@/lib/echarts-setup")).default;
        if (disposed) return;
        const chart = echarts.init(el, undefined, { renderer: "svg" });
        chartRef.current = chart as unknown as typeof chartRef.current;
        // A copy: ECharts takes the rules for narrow screens (media) out of the object it is given.
        chart.setOption({ ...optionRef.current });
        for (const name of Object.keys(eventsRef.current ?? {})) {
          chart.on(name, (p: unknown) => eventsRef.current?.[name]?.(p));
        }
        ro = new ResizeObserver(() => chart.resize());
        ro.observe(el);
      },
      { rootMargin: "300px" },
    );
    io.observe(el);
    return () => {
      disposed = true;
      io.disconnect();
      ro?.disconnect();
      chartRef.current?.dispose();
      chartRef.current = null;
    };
  }, []);

  useEffect(() => {
    chartRef.current?.setOption({ ...option }, { notMerge: true });
  }, [option]);

  const chart = <div ref={ref} role="img" aria-label={label} className={className} style={{ height, width: "100%", minWidth }} />;
  if (!minWidth) return chart;
  return (
    <>
      <p className="mb-2 text-xs text-muted sm:hidden">Swipe sideways to see the whole chart.</p>
      <div className="overflow-x-auto overscroll-x-contain">{chart}</div>
    </>
  );
}
