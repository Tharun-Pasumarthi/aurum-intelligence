import { useMemo, useState } from "react";
import { aurumApi } from "../api/client";
import { PriceChart } from "../components/charts/PriceChart";
import { ErrorState } from "../components/ui/ErrorState";
import { LoadingSkeleton } from "../components/ui/LoadingSkeleton";
import { PageHeader } from "../components/ui/PageHeader";
import { StatCard } from "../components/ui/StatCard";
import { useApiQuery } from "../hooks/useApiQuery";
import { formatMoney, formatTimestampUtc, toNumeric } from "../utils/format";

export function HistoricalAnalysisPage() {
  const [symbol, setSymbol] = useState("XAUUSD");
  const [timeframe, setTimeframe] = useState("1d");
  const [limit, setLimit] = useState(200);

  const history = useApiQuery(
    (signal) => aurumApi.getMarketHistory({ symbol, timeframe, limit }, signal),
    [symbol, timeframe, limit]
  );

  const summary = useMemo(() => {
    const candles = history.data?.candles ?? [];
    if (candles.length === 0) {
      return { high: null, low: null, changePct: null, lastTs: null };
    }
    let maxH = -Infinity;
    let minL = Infinity;
    for (const c of candles) {
      const h = toNumeric(c.high_price);
      const l = toNumeric(c.low_price);
      if (h !== null && h > maxH) maxH = h;
      if (l !== null && l < minL) minL = l;
    }
    const firstClose = toNumeric(candles[0].close_price);
    const lastClose = toNumeric(candles[candles.length - 1].close_price);
    const changePct =
      firstClose && lastClose && firstClose > 0
        ? ((lastClose - firstClose) / firstClose) * 100
        : null;

    return {
      high: Number.isFinite(maxH) ? maxH : null,
      low: Number.isFinite(minL) ? minL : null,
      changePct,
      lastTs: candles[candles.length - 1].price_timestamp,
    };
  }, [history.data]);

  const currency = history.data?.original_currency ?? "USD";

  return (
    <div className="space-y-6">
      <PageHeader
        title="Historical Analysis"
        subtitle="Chronological OHLCV series and period range statistics via TradingView Lightweight Charts."
        lastUpdated={history.lastFetchedAt}
        onRefresh={history.refetch}
        actions={
          <div className="flex flex-wrap gap-2">
            <select
              value={symbol}
              onChange={(e) => setSymbol(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200"
            >
              <option value="XAUUSD">XAUUSD (Intl Gold)</option>
              <option value="XAGUSD">XAGUSD (Intl Silver)</option>
              <option value="MCX_GOLD">MCX_GOLD (India 10g)</option>
              <option value="MCX_SILVER">MCX_SILVER (India 1kg)</option>
            </select>
            <select
              value={timeframe}
              onChange={(e) => setTimeframe(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200"
            >
              <option value="15m">15m</option>
              <option value="1h">1h</option>
              <option value="1d">1d</option>
              <option value="1w">1w</option>
              <option value="1mo">1mo</option>
            </select>
            <select
              value={limit}
              onChange={(e) => setLimit(Number(e.target.value))}
              className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200"
            >
              <option value={60}>60 bars</option>
              <option value={200}>200 bars</option>
              <option value={500}>500 bars</option>
            </select>
          </div>
        }
      />

      {history.error && <ErrorState message={history.error} onRetry={history.refetch} />}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <StatCard
          label="Period High"
          value={summary.high !== null ? formatMoney(summary.high, currency) : "—"}
          sublabel={`${history.data?.count ?? 0} candles`}
          timestamp={summary.lastTs}
        />
        <StatCard
          label="Period Low"
          value={summary.low !== null ? formatMoney(summary.low, currency) : "—"}
          sublabel={history.data?.original_unit ?? "Original unit"}
        />
        <StatCard
          label="Period Return"
          value={
            summary.changePct !== null
              ? `${summary.changePct >= 0 ? "+" : ""}${summary.changePct.toFixed(2)}%`
              : "—"
          }
          status={history.data?.status ?? "not_connected"}
        />
      </div>

      {history.loading ? (
        <LoadingSkeleton variant="chart" />
      ) : (
        <PriceChart
          candles={history.data?.candles ?? []}
          symbol={symbol}
          timeframe={timeframe}
          currency={history.data?.original_currency}
          unit={history.data?.original_unit}
          status={history.data?.status ?? "not_connected"}
          emptyMessage={history.data?.message}
        />
      )}

      {(history.data?.candles.length ?? 0) > 0 && (
        <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900/80">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 bg-slate-900 text-slate-400">
              <tr>
                <th className="px-4 py-2.5">Timestamp</th>
                <th className="px-4 py-2.5">Open</th>
                <th className="px-4 py-2.5">High</th>
                <th className="px-4 py-2.5">Low</th>
                <th className="px-4 py-2.5">Close</th>
                <th className="px-4 py-2.5">Source</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {history.data!.candles
                .slice(-25)
                .reverse()
                .map((c) => (
                  <tr key={c.price_timestamp} className="text-slate-200">
                    <td className="px-4 py-2 font-mono text-[11px]">
                      {formatTimestampUtc(c.price_timestamp)}
                    </td>
                    <td className="px-4 py-2">{formatMoney(c.open_price, currency)}</td>
                    <td className="px-4 py-2">{formatMoney(c.high_price, currency)}</td>
                    <td className="px-4 py-2">{formatMoney(c.low_price, currency)}</td>
                    <td className="px-4 py-2 font-semibold text-white">
                      {formatMoney(c.close_price, currency)}
                    </td>
                    <td className="px-4 py-2 text-slate-400">{c.source_code}</td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
