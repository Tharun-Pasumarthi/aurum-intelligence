import { useEffect, useMemo, useRef } from "react";
import { createChart, ColorType, type UTCTimestamp } from "lightweight-charts";
import type { MarketHistoryCandle } from "../../types/api";
import { formatTimestampUtc, toNumeric } from "../../utils/format";
import { FreshnessBadge } from "../ui/FreshnessBadge";
import { StatusBadge } from "../ui/StatusBadge";

interface PriceChartProps {
  candles: MarketHistoryCandle[];
  symbol: string;
  timeframe: string;
  currency?: string | null;
  unit?: string | null;
  status: string;
  emptyMessage?: string;
}

export function PriceChart({
  candles,
  symbol,
  timeframe,
  currency,
  unit,
  status,
  emptyMessage,
}: PriceChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);

  const formattedCandles = useMemo(() => {
    const byTime = new Map<
      number,
      { time: UTCTimestamp; open: number; high: number; low: number; close: number }
    >();
    for (const c of candles) {
      const epoch = Math.floor(new Date(c.price_timestamp).getTime() / 1000);
      const open = toNumeric(c.open_price);
      const high = toNumeric(c.high_price);
      const low = toNumeric(c.low_price);
      const close = toNumeric(c.close_price);
      if (
        Number.isFinite(epoch) &&
        open !== null &&
        high !== null &&
        low !== null &&
        close !== null
      ) {
        byTime.set(epoch, {
          time: epoch as UTCTimestamp,
          open,
          high,
          low,
          close,
        });
      }
    }
    return Array.from(byTime.values()).sort((a, b) => a.time - b.time);
  }, [candles]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const chart = createChart(el, {
      layout: {
        background: { type: ColorType.Solid, color: "#0b1120" },
        textColor: "#94a3b8",
      },
      grid: {
        vertLines: { color: "#1e293b" },
        horzLines: { color: "#1e293b" },
      },
      rightPriceScale: {
        borderColor: "#1e293b",
      },
      timeScale: {
        borderColor: "#1e293b",
        timeVisible: true,
        secondsVisible: false,
      },
      width: el.clientWidth,
      height: 360,
    });

    const series = chart.addCandlestickSeries({
      upColor: "#10b981",
      downColor: "#ef4444",
      borderVisible: false,
      wickUpColor: "#10b981",
      wickDownColor: "#ef4444",
    });

    if (formattedCandles.length > 0) {
      series.setData(formattedCandles);
      chart.timeScale().fitContent();
    }

    const observer = new ResizeObserver((entries) => {
      for (const entry of entries) {
        chart.applyOptions({ width: Math.floor(entry.contentRect.width) });
      }
    });
    observer.observe(el);

    return () => {
      observer.disconnect();
      chart.remove();
    };
  }, [formattedCandles]);

  const latestCandle = candles.length > 0 ? candles[candles.length - 1] : null;

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="text-sm font-semibold text-white">
            {symbol} ({timeframe})
          </h3>
          {currency && unit && (
            <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] text-slate-300">
              {currency} / {unit}
            </span>
          )}
          <StatusBadge status={status} />
        </div>
        <div className="flex items-center gap-2 text-[11px] text-slate-400">
          {latestCandle && (
            <span>
              Source: <strong className="text-slate-200">{latestCandle.source_code}</strong> •{" "}
              {formatTimestampUtc(latestCandle.price_timestamp)}
            </span>
          )}
          <FreshnessBadge timestamp={latestCandle?.price_timestamp} />
        </div>
      </div>

      <div className="relative overflow-hidden rounded-lg border border-slate-800/80">
        <div ref={containerRef} className="w-full" />
        {formattedCandles.length === 0 && (
          <div className="absolute inset-0 flex flex-col items-center justify-center bg-slate-950/85 px-4 text-center">
            <p className="text-sm font-medium text-slate-200">
              No market price candles available for {symbol} ({timeframe})
            </p>
            <p className="mt-1 max-w-md text-xs text-slate-400">
              {emptyMessage ??
                "Connect an authorized data provider and ingest observations to render TradingView Lightweight Charts."}
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
