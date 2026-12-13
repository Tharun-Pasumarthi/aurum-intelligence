import { useState } from "react";
import { Sparkles } from "lucide-react";
import { aurumApi } from "../api/client";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { FreshnessBadge } from "../components/ui/FreshnessBadge";
import { LoadingSkeleton } from "../components/ui/LoadingSkeleton";
import { PageHeader } from "../components/ui/PageHeader";
import { StatusBadge } from "../components/ui/StatusBadge";
import { useApiQuery } from "../hooks/useApiQuery";
import { formatMoney, formatTimestampUtc } from "../utils/format";

export function AIForecastsPage() {
  const [symbol, setSymbol] = useState("");
  const [horizon, setHorizon] = useState("");

  const preds = useApiQuery(
    (signal) =>
      aurumApi.getLatestPredictions(
        {
          symbol: symbol || undefined,
          horizon: horizon || undefined,
          limit: 20,
        },
        signal
      ),
    [symbol, horizon]
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="AI Forecasts"
        subtitle="Multi-horizon forecasts (Intraday, 1-day, 7-day, 30-day) with calibrated bounds."
        lastUpdated={preds.lastFetchedAt}
        onRefresh={preds.refetch}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {preds.data && (
              <StatusBadge
                status={preds.data.ml_engine_status}
                label={`ML Engine: ${preds.data.ml_engine_status.replace(/_/g, " ")}`}
              />
            )}
            <select
              value={symbol}
              onChange={(e) => setSymbol(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200"
            >
              <option value="">All Symbols</option>
              <option value="XAUUSD">XAUUSD</option>
              <option value="XAGUSD">XAGUSD</option>
              <option value="MCX_GOLD">MCX_GOLD</option>
              <option value="MCX_SILVER">MCX_SILVER</option>
            </select>
            <select
              value={horizon}
              onChange={(e) => setHorizon(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200"
            >
              <option value="">All Horizons</option>
              <option value="INTRADAY">Intraday</option>
              <option value="1D">1-Day</option>
              <option value="7D">7-Day</option>
              <option value="30D">30-Day</option>
            </select>
          </div>
        }
      />

      {preds.error && <ErrorState message={preds.error} onRetry={preds.refetch} />}

      {preds.loading ? (
        <LoadingSkeleton variant="cards" count={4} />
      ) : (preds.data?.predictions.length ?? 0) === 0 ? (
        <EmptyState
          icon={Sparkles}
          status={preds.data?.status ?? "not_available"}
          title="No forecasts generated yet"
          description={
            preds.data?.message ??
            "ML forecasting models are not implemented yet. No synthetic forecasts are displayed."
          }
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {preds.data!.predictions.map((p) => (
            <div
              key={p.id}
              className="rounded-xl border border-slate-800 bg-slate-900/80 p-4"
            >
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold text-gold-400">
                  {p.symbol} • {p.horizon}
                </span>
                <StatusBadge status={p.status} />
              </div>
              <div className="mt-2 text-2xl font-bold text-white">
                {formatMoney(p.predicted_price, p.price_currency)}
              </div>
              <div className="mt-1 text-xs text-slate-400">
                Bounds: {formatMoney(p.lower_bound, p.price_currency)} –{" "}
                {formatMoney(p.upper_bound, p.price_currency)}
              </div>
              <div className="mt-3 space-y-1 border-t border-slate-800 pt-2 text-[11px] text-slate-400">
                <div>Base: {formatMoney(p.market_price_at_creation, p.price_currency)}</div>
                <div>Target: {formatTimestampUtc(p.target_at)}</div>
                <div className="pt-1">
                  <FreshnessBadge timestamp={p.prediction_created_at} prefix="Created" />
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
