"use client";

import { useEffect, useRef } from "react";
import { AreaSeries, ColorType, createChart } from "lightweight-charts";

type CumulativePnlPoint = {
  date: string;
  cumulative: number;
};

export default function CumulativePnlChart({
  data,
  height = 250,
  title = "누적 손익",
}: {
  data: CumulativePnlPoint[];
  height?: number;
  title?: string;
}) {
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const chart = createChart(container, {
      width: container.clientWidth,
      height,
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        textColor: "#94a3b8",
      },
      grid: {
        vertLines: { color: "#1e293b" },
        horzLines: { color: "#1e293b" },
      },
      timeScale: {
        borderColor: "#1e293b",
      },
      rightPriceScale: {
        borderColor: "#1e293b",
      },
    });

    const series = chart.addSeries(AreaSeries, {
      lineColor: "#3b82f6",
      lineWidth: 2,
      topColor: "#3b82f620",
      bottomColor: "#3b82f600",
      priceFormat: {
        type: "custom",
        formatter: (value: number) => `₩${value.toLocaleString()}`,
      },
    });

    series.setData(
      data.map((d) => ({
        time: d.date,
        value: d.cumulative,
      }))
    );

    chart.timeScale().fitContent();

    const handleResize = () => {
      chart.applyOptions({ width: container.clientWidth });
    };
    window.addEventListener("resize", handleResize);

    return () => {
      window.removeEventListener("resize", handleResize);
      chart.remove();
    };
  }, [data, height]);

  return (
    <div className="rounded-xl border border-slate-700 bg-slate-800/50 p-4">
      <h2 className="mb-3 text-sm font-semibold text-slate-300">{title}</h2>
      {data.length === 0 ? (
        <div className="flex items-center justify-center text-sm text-slate-500" style={{ height }}>
          손익 데이터가 없습니다.
        </div>
      ) : (
        <div ref={containerRef} className="w-full" />
      )}
    </div>
  );
}
