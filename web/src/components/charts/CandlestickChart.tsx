"use client";

import { useEffect, useRef } from "react";
import {
  createChart,
  CandlestickSeries,
  HistogramSeries,
  createSeriesMarkers,
  ColorType,
  LineStyle,
  type IChartApi,
  type SeriesMarker,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import EmptyState from "@/components/ui/EmptyState";
import type { Candle } from "@/queries/candles";
import type { TradeMarker } from "@/queries/trades";

// lightweight-charts는 시간축을 UTC 기준으로만 렌더링한다. 캔들의 candle_time은
// 실제 UTC instant를 담고 있으므로(+09:00 오프셋 반영됨), 화면에 KST 시각을
// 그대로 보여주기 위해 +9h를 더해 "가짜 UTC"로 넘긴다.
function toChartTime(iso: string): UTCTimestamp {
  return (Math.floor(new Date(iso).getTime() / 1000) + 9 * 3600) as UTCTimestamp;
}

// entry_time/exit_time은 DB에 KST 시각이 UTC로 잘못 저장돼 있어(main.py가 naive
// datetime을 그대로 넣음), 초 단위를 보정 없이 그대로 쓰면 캔들과 같은 축에 맞는다.
function toRawTime(date: Date): UTCTimestamp {
  return Math.floor(new Date(date).getTime() / 1000) as UTCTimestamp;
}

export default function CandlestickChart({
  candles,
  marker,
}: {
  candles: Candle[];
  marker: TradeMarker | null;
}) {
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!containerRef.current || candles.length === 0) return;

    const chart: IChartApi = createChart(containerRef.current, {
      height: 450,
      layout: {
        background: { type: ColorType.Solid, color: "#0f172a" },
        textColor: "#94a3b8",
        fontSize: 11,
      },
      grid: {
        vertLines: { color: "#1e293b" },
        horzLines: { color: "#1e293b" },
      },
      rightPriceScale: {
        borderColor: "#334155",
        scaleMargins: { top: 0.1, bottom: 0.2 },
      },
      timeScale: {
        borderColor: "#334155",
        timeVisible: true,
        secondsVisible: false,
      },
    });

    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: "#22c55e",
      downColor: "#ef4444",
      wickUpColor: "#22c55e",
      wickDownColor: "#ef4444",
      borderVisible: false,
    });

    const volumeSeries = chart.addSeries(HistogramSeries, {
      priceScaleId: "volume",
      priceFormat: { type: "volume" },
    });
    chart.priceScale("volume").applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });

    candleSeries.setData(
      candles.map((c) => ({
        time: toChartTime(c.candle_time),
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
      })),
    );

    volumeSeries.setData(
      candles.map((c) => ({
        time: toChartTime(c.candle_time),
        value: c.volume,
        color: c.close >= c.open ? "#22c55e30" : "#ef444430",
      })),
    );

    if (marker) {
      const markers: SeriesMarker<Time>[] = [
        {
          time: toRawTime(marker.buyTime),
          position: "belowBar",
          shape: "arrowUp",
          color: "#22c55e",
          text: `BUY ${marker.buyPrice.toLocaleString("ko-KR")}`,
        },
        ...(marker.sellTime && marker.sellPrice !== null
          ? [
              {
                time: toRawTime(marker.sellTime),
                position: "aboveBar" as const,
                shape: "arrowDown" as const,
                color: "#ef4444",
                text: `SELL ${marker.sellPrice.toLocaleString("ko-KR")}`,
              },
            ]
          : []),
      ];
      createSeriesMarkers(candleSeries, markers);

      if (marker.targetLine !== null) {
        candleSeries.createPriceLine({
          price: marker.targetLine,
          color: "#22c55e60",
          lineStyle: LineStyle.Dashed,
          lineWidth: 1,
          title: `목표 ${Math.round(marker.targetLine).toLocaleString("ko-KR")}`,
        });
      }
      if (marker.stopLine !== null) {
        candleSeries.createPriceLine({
          price: marker.stopLine,
          color: "#ef444460",
          lineStyle: LineStyle.Dashed,
          lineWidth: 1,
          title: `손절 ${Math.round(marker.stopLine).toLocaleString("ko-KR")}`,
        });
      }
    }

    chart.timeScale().fitContent();

    const resizeObserver = new ResizeObserver((entries) => {
      const width = entries[0]?.contentRect.width;
      if (width) chart.applyOptions({ width });
    });
    resizeObserver.observe(containerRef.current);

    return () => {
      resizeObserver.disconnect();
      chart.remove();
    };
  }, [candles, marker]);

  if (candles.length === 0) {
    return (
      <div className="rounded-xl border border-slate-700 bg-slate-800/50">
        <EmptyState message="캔들 데이터 없음 — 에이전트 실행 후 1분봉이 조회되면 표시됩니다." />
      </div>
    );
  }

  return <div ref={containerRef} className="w-full rounded-xl border border-slate-700 bg-slate-800/50" />;
}
