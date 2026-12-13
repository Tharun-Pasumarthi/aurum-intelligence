import { useState } from "react";
import { CandlestickChart } from "lucide-react";
import { aurumApi } from "../api/client";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { FreshnessBadge } from "../components/ui/FreshnessBadge";
import { LoadingSkeleton } from "../components/ui/LoadingSkeleton";
import { PageHeader } from "../components/ui/PageHeader";
import { StatusBadge } from "../components/ui/StatusBadge";
import { useApiQuery } from "../hooks/useApiQuery";
import { formatMoney, formatTimestampUtc, toNumeric } from "../utils/format";

export function LiveMarketsPage() {
  const [metal, setMetal] = useState<"" | "GOLD" | "SILVER">("");
  const [market, setMarket] = useState<"" | "INTL" | "INDIA">("");
  const [timeframe, setTimeframe] = useState("1d");

  const prices = useApiQuery(
    (signal) =>
      aurumApi.getMarketPrices(
        {
          metal: metal || undefined,
          market: market || undefined,
          timeframe,
          limit: 50,
        },
        signal
      ),
    [metal, market, timeframe]
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="Live Markets & Parity"
        subtitle="Stored prices preserving original currency/unit alongside calculated International INR parity (separate from actual MCX feeds)."
        lastUpdated={prices.lastFetchedAt}
        onRefresh={prices.refetch}
        actions={
          <div className="flex flex-wrap gap-2">
            <select
              value={metal}
              onChange={(e) => setMetal(e.target.value as "" | "GOLD" | "SILVER")}
              className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200"
            >
              <option value="">All Metals</option>
              <option value="GOLD">Gold</option>
              <option value="SILVER">Silver</option>
            </select>
            <select
              value={market}
              onChange={(e) => setMarket(e.target.value as "" | "INTL" | "INDIA")}
              className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200"
            >
              <option value="">All Markets</option>
              <option value="INTL">International</option>
              <option value="INDIA">India (MCX/IBJA)</option>
            </select>
            <select
              value={timeframe}
              onChange={(e) => setTimeframe(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200"
            >
              <option value="1d">1d (Daily)</option>
              <option value="1w">1w (Weekly)</option>
              <option value="1mo">1mo (Monthly)</option>
              <option value="1h">1h (Intraday)</option>
              <option value="15m">15m (Intraday)</option>
            </select>
          </div>
        }
      />

      {prices.error && <ErrorState message={prices.error} onRetry={prices.refetch} />}

      {prices.loading ? (
        <LoadingSkeleton variant="table" count={6} />
      ) : (prices.data?.prices.length ?? 0) === 0 ? (
        <EmptyState
          icon={CandlestickChart}
          status={prices.data?.status ?? "not_connected"}
          title={
            prices.data?.status === "unavailable"
              ? `Timeframe ${timeframe} unavailable`
              : "No market prices stored for this filter"
          }
          description={
            prices.data?.message ??
            "No live or historical observations exist in market_prices for the selected criteria."
          }
          hint={
            (prices.data?.supported_timeframes.length ?? 0) > 0
              ? `Supported timeframes for configured providers: ${prices.data!.supported_timeframes.join(", ")}`
              : "Configure ALPHAVANTAGE_API_KEY / TWELVEDATA_API_KEY or authorized Indian MCX feed credentials."
          }
        />
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900/80">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 bg-slate-900 text-slate-400">
              <tr>
                <th className="px-4 py-3">Symbol</th>
                <th className="px-4 py-3">Source</th>
                <th className="px-4 py-3">Observation Time</th>
                <th className="px-4 py-3">Quality / Freshness</th>
                <th className="px-4 py-3">Original Close</th>
                <th className="px-4 py-3">Calculated Intl INR Parity</th>
                <th className="px-4 py-3">Actual India MCX/IBJA</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {prices.data!.prices.map((row, idx) => {
                const isStale = Boolean(row.data_quality_flags?.is_stale);
                const fxLag = row.data_quality_flags?.fx_lag_days;
                return (
                  <tr
                    key={`${row.symbol}-${row.price_timestamp}-${idx}`}
                    className="text-slate-200"
                  >
                    <td className="px-4 py-3 font-semibold text-gold-400">
                      {row.symbol}{" "}
                      <span className="ml-1 text-[10px] font-normal text-slate-400">
                        ({row.original_currency}/{row.original_unit})
                      </span>
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status="connected" label={row.source_code} />
                    </td>
                    <td className="px-4 py-3 font-mono text-[11px]">
                      {formatTimestampUtc(row.price_timestamp)}
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <FreshnessBadge timestamp={row.price_timestamp} />
                        {isStale && <StatusBadge status="no_data" label="Stale" />}
                        {typeof fxLag === "number" && fxLag > 0 && (
                          <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-400">
                            FX lag {fxLag}d
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-3 font-semibold text-white">
                      {formatMoney(row.close_price, row.original_currency)}
                    </td>
                    <td className="px-4 py-3">
                      {toNumeric(row.calculated_intl_inr_parity) !== null ? (
                        <div>
                          <div className="font-medium text-sky-300">
                            {formatMoney(row.calculated_intl_inr_parity, "INR")}
                          </div>
                          {row.fx_observation_date && (
                            <div className="text-[10px] text-slate-500">
                              FX {row.fx_observation_date}
                            </div>
                          )}
                        </div>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="px-4 py-3">
                      {toNumeric(row.actual_india_market_inr) !== null
                        ? formatMoney(row.actual_india_market_inr, "INR")
                        : "Not connected"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
