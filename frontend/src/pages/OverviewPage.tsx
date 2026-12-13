import { useState } from "react";
import { Database, Globe2, Sparkles } from "lucide-react";
import { aurumApi } from "../api/client";
import { PriceChart } from "../components/charts/PriceChart";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { FreshnessBadge } from "../components/ui/FreshnessBadge";
import { LoadingSkeleton } from "../components/ui/LoadingSkeleton";
import { PageHeader } from "../components/ui/PageHeader";
import { StatCard } from "../components/ui/StatCard";
import { StatusBadge } from "../components/ui/StatusBadge";
import { useApiQuery } from "../hooks/useApiQuery";
import { formatMoney } from "../utils/format";

export function OverviewPage() {
  const [selectedSymbol, setSelectedSymbol] = useState("XAUUSD");

  const overview = useApiQuery((signal) => aurumApi.getMarketOverview(undefined, signal), []);
  const history = useApiQuery(
    (signal) => aurumApi.getMarketHistory({ symbol: selectedSymbol, timeframe: "1d", limit: 90 }, signal),
    [selectedSymbol]
  );
  const sources = useApiQuery((signal) => aurumApi.getSourcesStatus(signal), []);
  const preds = useApiQuery((signal) => aurumApi.getLatestPredictions({ limit: 4 }, signal), []);

  const refreshAll = () => {
    overview.refetch();
    history.refetch();
    sources.refetch();
    preds.refetch();
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Market Intelligence Overview"
        subtitle="Real-time status across International & Indian Gold/Silver benchmarks, USD/INR, and prediction audits."
        lastUpdated={overview.lastFetchedAt}
        onRefresh={refreshAll}
      />

      {overview.error && (
        <ErrorState message={overview.error} onRetry={overview.refetch} />
      )}

      {overview.loading ? (
        <LoadingSkeleton variant="cards" count={4} />
      ) : (
        <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {(overview.data?.assets ?? []).map((asset) => (
            <button
              key={asset.symbol}
              onClick={() => setSelectedSymbol(asset.symbol)}
              className={`text-left transition ${
                selectedSymbol === asset.symbol ? "ring-1 ring-gold-500/60 rounded-xl" : ""
              }`}
            >
              <StatCard
                label={`${asset.symbol} • ${asset.market}`}
                value={formatMoney(asset.latest_close, asset.currency)}
                sublabel={`${asset.exchange} (${asset.unit})`}
                status={asset.status}
                timestamp={asset.price_timestamp}
                highlight={selectedSymbol === asset.symbol}
              />
            </button>
          ))}
        </section>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2">
          {history.loading ? (
            <LoadingSkeleton variant="chart" />
          ) : history.error ? (
            <ErrorState message={history.error} onRetry={history.refetch} />
          ) : (
            <PriceChart
              candles={history.data?.candles ?? []}
              symbol={selectedSymbol}
              timeframe="1d"
              currency={history.data?.original_currency}
              unit={history.data?.original_unit}
              status={history.data?.status ?? "not_connected"}
              emptyMessage={history.data?.message}
            />
          )}
        </div>

        <div className="space-y-4">
          <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Globe2 className="h-4 w-4 text-gold-400" />
                <h3 className="text-sm font-semibold text-white">FX & Parity Context</h3>
              </div>
              <StatusBadge status={overview.data?.status ?? "not_connected"} />
            </div>
            <div className="mt-3 flex items-baseline justify-between border-t border-slate-800 pt-3">
              <span className="text-xs text-slate-400">USD / INR Reference</span>
              <span className="text-lg font-bold text-white">
                {overview.data?.usdinr_rate
                  ? `₹${Number(overview.data.usdinr_rate).toFixed(2)}`
                  : "Not connected"}
              </span>
            </div>
            <p className="mt-2 text-[11px] text-slate-400">{overview.data?.message}</p>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-gold-400" />
                <h3 className="text-sm font-semibold text-white">AI Forecasts</h3>
              </div>
              <StatusBadge status={preds.data?.status ?? "not_available"} />
            </div>
            {preds.loading ? (
              <p className="mt-3 text-xs text-slate-400">Checking prediction ledger...</p>
            ) : (preds.data?.predictions.length ?? 0) === 0 ? (
              <p className="mt-3 text-xs text-slate-400">
                {preds.data?.message ?? "ML models are not implemented yet."}
              </p>
            ) : (
              <div className="mt-3 space-y-2">
                {preds.data!.predictions.map((p) => (
                  <div
                    key={p.id}
                    className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950 p-2.5 text-xs"
                  >
                    <div>
                      <div className="font-semibold text-slate-100">
                        {p.symbol} ({p.horizon})
                      </div>
                      <FreshnessBadge timestamp={p.prediction_created_at} />
                    </div>
                    <div className="text-right font-semibold text-gold-400">
                      {formatMoney(p.predicted_price, p.price_currency)}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Database className="h-4 w-4 text-gold-400" />
                <h3 className="text-sm font-semibold text-white">Provider Connections</h3>
              </div>
              <span className="font-mono text-xs text-slate-300">
                {sources.data
                  ? `${sources.data.connected_sources}/${sources.data.total_sources}`
                  : "—"}
              </span>
            </div>
            {sources.data && sources.data.connected_sources === 0 && (
              <div className="mt-3">
                <EmptyState
                  title="No providers connected"
                  description="Set provider API credentials in backend environment variables to begin live market ingestion."
                />
              </div>
            )}
            {sources.data && sources.data.connected_sources > 0 && (
              <div className="mt-3 space-y-1.5 text-xs">
                {sources.data.sources.slice(0, 5).map((s) => (
                  <div key={s.code} className="flex items-center justify-between">
                    <span className="text-slate-300">{s.name}</span>
                    <StatusBadge status={s.status} />
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
