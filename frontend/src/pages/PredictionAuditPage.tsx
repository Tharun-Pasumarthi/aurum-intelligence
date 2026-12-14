import { useState } from "react";
import { FileCheck2 } from "lucide-react";
import { aurumApi } from "../api/client";
import { AuditDrawer } from "../components/ui/AuditDrawer";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { LoadingSkeleton } from "../components/ui/LoadingSkeleton";
import { PageHeader } from "../components/ui/PageHeader";
import { StatusBadge } from "../components/ui/StatusBadge";
import { useApiQuery } from "../hooks/useApiQuery";
import type { PredictionAuditItem } from "../types/api";
import { formatMoney, formatTimestampUtc, toNumeric } from "../utils/format";

export function PredictionAuditPage() {
  const [symbol, setSymbol] = useState("");
  const [selected, setSelected] = useState<PredictionAuditItem | null>(null);

  const preds = useApiQuery(
    (signal) =>
      aurumApi.getLatestPredictions({ symbol: symbol || undefined, limit: 100 }, signal),
    [symbol]
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="Prediction Audit Ledger"
        subtitle="Immutable record of creation price, target date, bounds, model version, feature snapshot, actual price, and signed/abs/% errors."
        lastUpdated={preds.lastFetchedAt}
        onRefresh={preds.refetch}
        actions={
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
        }
      />

      {preds.error && <ErrorState message={preds.error} onRetry={preds.refetch} />}

      {preds.loading ? (
        <LoadingSkeleton variant="table" count={6} />
      ) : (preds.data?.predictions.length ?? 0) === 0 ? (
        <EmptyState
          icon={FileCheck2}
          status={preds.data?.status ?? "not_available"}
          title="No prediction audit records"
          description={
            preds.data?.message ??
            "Prediction audit rows will appear here once forecasting models are active."
          }
        />
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900/80">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 bg-slate-900 text-slate-400">
              <tr>
                <th className="px-4 py-3">Created</th>
                <th className="px-4 py-3">Asset / Horizon</th>
                <th className="px-4 py-3">Price @ Creation</th>
                <th className="px-4 py-3">Predicted [Bounds]</th>
                <th className="px-4 py-3">Target At</th>
                <th className="px-4 py-3">Actual</th>
                <th className="px-4 py-3">Signed / % Error</th>
                <th className="px-4 py-3">Model</th>
                <th className="px-4 py-3">Resolution</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {preds.data!.predictions.map((row) => {
                const signedErr = toNumeric(row.signed_error);
                const pctErr = toNumeric(row.percentage_error);
                return (
                  <tr
                    key={row.id}
                    onClick={() => setSelected(row)}
                    className="cursor-pointer text-slate-200 transition hover:bg-slate-800/50"
                  >
                    <td className="px-4 py-2.5 font-mono text-[11px]">
                      {formatTimestampUtc(row.prediction_created_at)}
                    </td>
                    <td className="px-4 py-2.5 font-semibold text-gold-400">
                      {row.symbol} ({row.horizon})
                    </td>
                    <td className="px-4 py-2.5">
                      {formatMoney(row.market_price_at_creation, row.price_currency)}
                    </td>
                    <td className="px-4 py-2.5">
                      <span className="font-semibold text-white">
                        {formatMoney(row.predicted_price, row.price_currency)}
                      </span>
                      <span className="ml-1 text-[11px] text-slate-400">
                        [{formatMoney(row.lower_bound, row.price_currency)}–
                        {formatMoney(row.upper_bound, row.price_currency)}]
                      </span>
                    </td>
                    <td className="px-4 py-2.5 font-mono text-[11px]">
                      {formatTimestampUtc(row.target_at)}
                    </td>
                    <td className="px-4 py-2.5">
                      {row.actual_price !== null
                        ? formatMoney(row.actual_price, row.price_currency)
                        : "—"}
                    </td>
                    <td className="px-4 py-2.5 font-mono">
                      {signedErr !== null
                        ? `${signedErr >= 0 ? "+" : ""}${signedErr.toFixed(2)} (${pctErr?.toFixed(2) ?? "—"}%)`
                        : "—"}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-[11px] text-slate-400">
                      {row.model_version}
                    </td>
                    <td className="px-4 py-2.5">
                      <StatusBadge status={row.resolution_status ?? row.status} />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <AuditDrawer audit={selected} onClose={() => setSelected(null)} />
    </div>
  );
}
