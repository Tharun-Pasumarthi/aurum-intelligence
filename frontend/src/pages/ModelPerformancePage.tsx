import { useState } from "react";
import { Activity, Play } from "lucide-react";
import { aurumApi } from "../api/client";
import { getAccessToken } from "../api/supabaseAuth";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { LoadingSkeleton } from "../components/ui/LoadingSkeleton";
import { PageHeader } from "../components/ui/PageHeader";
import { StatCard } from "../components/ui/StatCard";
import { StatusBadge } from "../components/ui/StatusBadge";
import { useApiQuery } from "../hooks/useApiQuery";
import { formatTimestampUtc } from "../utils/format";

export function ModelPerformancePage() {
  const perf = useApiQuery((signal) => aurumApi.getModelPerformance(signal), []);
  const [running, setRunning] = useState(false);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const isSignedIn = Boolean(getAccessToken());

  const handleBacktest = async () => {
    setRunning(true);
    setActionMsg(null);
    try {
      const res = await aurumApi.triggerBacktest("XAUUSD", "1D");
      setActionMsg(res.message);
      perf.refetch();
    } catch (err) {
      setActionMsg(err instanceof Error ? err.message : "Backtest failed");
    } finally {
      setRunning(false);
    }
  };

  const live = perf.data?.live_accuracy;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Model Performance & Walk-Forward Evaluation"
        subtitle="Walk-forward cross-validation metrics alongside live resolved prediction accuracy."
        lastUpdated={perf.lastFetchedAt}
        onRefresh={perf.refetch}
        actions={
          isSignedIn ? (
            <button
              onClick={handleBacktest}
              disabled={running}
              className="inline-flex items-center gap-1.5 rounded-lg bg-gold-500 px-3 py-1.5 text-xs font-semibold text-slate-950 transition hover:bg-gold-400 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              {running ? "Running…" : "Run XAUUSD 1D Backtest"}
            </button>
          ) : undefined
        }
      />

      {actionMsg && (
        <div className="rounded-lg border border-slate-700 bg-slate-900 px-4 py-2 text-xs text-slate-200">
          {actionMsg}
        </div>
      )}

      {perf.error && <ErrorState message={perf.error} onRetry={perf.refetch} />}

      {perf.loading ? (
        <LoadingSkeleton variant="cards" count={4} />
      ) : (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard
              label="Resolved Audit Samples"
              value={String(live?.sample_count ?? 0)}
              status={(live?.sample_count ?? 0) > 0 ? "ok" : "not_available"}
            />
            <StatCard
              label="Realized MAE / RMSE"
              value={
                live?.mae !== null && live?.mae !== undefined
                  ? `${live.mae.toFixed(2)} / ${(live.rmse ?? 0).toFixed(2)}`
                  : "—"
              }
              sublabel={live?.mape !== null && live?.mape !== undefined ? `MAPE ${live.mape.toFixed(2)}%` : "Awaiting resolutions"}
            />
            <StatCard
              label="Directional Accuracy"
              value={
                live?.directional_accuracy !== null && live?.directional_accuracy !== undefined
                  ? `${live.directional_accuracy.toFixed(1)}%`
                  : "—"
              }
              sublabel="Sign(predicted) vs Sign(actual)"
            />
            <StatCard
              label="Interval Coverage"
              value={
                live?.interval_coverage !== null && live?.interval_coverage !== undefined
                  ? `${live.interval_coverage.toFixed(1)}%`
                  : "—"
              }
              sublabel="Actuals inside [lower, upper]"
            />
          </div>

          {(perf.data?.models.length ?? 0) === 0 ? (
            <EmptyState
              icon={Activity}
              status={perf.data?.status ?? "not_available"}
              title="No walk-forward backtests recorded yet"
              description={
                perf.data?.message ??
                "Ingest historical OHLCV bars and run a walk-forward backtest (when signed in) to inspect fold metrics."
              }
            />
          ) : (
            <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900/80">
              <div className="border-b border-slate-800 px-4 py-3 text-sm font-semibold text-white">
                Registered Models & Walk-Forward Evaluation Runs
              </div>
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 text-slate-400">
                  <tr>
                    <th className="px-4 py-2.5">Model Version</th>
                    <th className="px-4 py-2.5">Asset / Horizon</th>
                    <th className="px-4 py-2.5">Algorithm</th>
                    <th className="px-4 py-2.5">MAE / MAPE</th>
                    <th className="px-4 py-2.5">Dir Acc</th>
                    <th className="px-4 py-2.5">Window</th>
                    <th className="px-4 py-2.5">State</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {perf.data!.models.map((m) => {
                    const ms = m.metrics_summary as Record<string, number | undefined>;
                    return (
                      <tr key={m.id} className="text-slate-200">
                        <td className="px-4 py-2.5 font-mono text-gold-400">{m.model_version}</td>
                        <td className="px-4 py-2.5">
                          {m.symbol} • {m.horizon}
                        </td>
                        <td className="px-4 py-2.5 font-mono text-slate-400">{m.algorithm}</td>
                        <td className="px-4 py-2.5 font-mono">
                          {ms.mae !== undefined
                            ? `${Number(ms.mae).toFixed(2)} (${Number(ms.mape ?? 0).toFixed(2)}%)`
                            : `${Number(ms.train_samples ?? 0)} samples`}
                        </td>
                        <td className="px-4 py-2.5 font-mono">
                          {ms.directional_accuracy !== undefined
                            ? `${Number(ms.directional_accuracy).toFixed(1)}%`
                            : "—"}
                        </td>
                        <td className="px-4 py-2.5 font-mono text-[11px] text-slate-400">
                          {formatTimestampUtc(m.train_end)}
                        </td>
                        <td className="px-4 py-2.5">
                          <StatusBadge status={m.is_active ? "ok" : "inactive"} label={m.is_active ? "ACTIVE" : "ARCHIVE"} />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
