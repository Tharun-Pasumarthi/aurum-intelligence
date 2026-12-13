import { X } from "lucide-react";
import type { PredictionAuditItem } from "../../types/api";
import { formatMoney, formatTimestampUtc, toNumeric } from "../../utils/format";
import { StatusBadge } from "./StatusBadge";

interface AuditDrawerProps {
  audit: PredictionAuditItem | null;
  onClose: () => void;
}

export function AuditDrawer({ audit, onClose }: AuditDrawerProps) {
  if (!audit) return null;

  const signedErr = toNumeric(audit.signed_error);
  const absErr = toNumeric(audit.absolute_error);
  const pctErr = toNumeric(audit.percentage_error);

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/65 backdrop-blur-sm">
      <div className="h-full w-full max-w-xl overflow-y-auto border-l border-slate-800 bg-slate-950 p-6">
        <div className="flex items-start justify-between gap-4 border-b border-slate-800 pb-4">
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-base font-semibold text-gold-400">
                {audit.symbol} • {audit.horizon}
              </h3>
              <StatusBadge status={audit.resolution_status ?? audit.status} />
            </div>
            <p className="mt-1 font-mono text-xs text-slate-400">
              {audit.model_version} • schema {audit.feature_schema_version}
            </p>
          </div>
          <button
            onClick={onClose}
            aria-label="Close audit drawer"
            className="rounded-lg border border-slate-700 p-1.5 text-slate-300 hover:bg-slate-800"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="mt-5 grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
          <div className="rounded-lg border border-slate-800 bg-slate-900 p-3">
            <div className="text-slate-400">Prediction Created At</div>
            <div className="mt-1 font-mono text-slate-100">
              {formatTimestampUtc(audit.prediction_created_at)}
            </div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-900 p-3">
            <div className="text-slate-400">Target Date</div>
            <div className="mt-1 font-mono text-slate-100">
              {formatTimestampUtc(audit.target_at)}
            </div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-900 p-3">
            <div className="text-slate-400">Market Price at Creation</div>
            <div className="mt-1 text-sm font-semibold text-white">
              {formatMoney(audit.market_price_at_creation, audit.price_currency)} /{" "}
              {audit.price_unit}
            </div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-900 p-3">
            <div className="text-slate-400">Predicted Price & Bounds</div>
            <div className="mt-1 text-sm font-semibold text-gold-400">
              {formatMoney(audit.predicted_price, audit.price_currency)}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-400">
              [{formatMoney(audit.lower_bound, audit.price_currency)} –{" "}
              {formatMoney(audit.upper_bound, audit.price_currency)}]
            </div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-900 p-3">
            <div className="text-slate-400">Actual Price & Source</div>
            <div className="mt-1 text-sm font-semibold text-white">
              {audit.actual_price !== null
                ? formatMoney(audit.actual_price, audit.price_currency)
                : "Pending Target"}
            </div>
            {audit.actual_price_timestamp && (
              <div className="mt-0.5 font-mono text-[10px] text-slate-400">
                {audit.resolution_source_code ?? "source"} •{" "}
                {formatTimestampUtc(audit.actual_price_timestamp)}
              </div>
            )}
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-900 p-3">
            <div className="text-slate-400">Signed / Abs / % Error</div>
            <div className="mt-1 font-mono text-xs text-slate-100">
              {signedErr !== null
                ? `${signedErr >= 0 ? "+" : ""}${signedErr.toFixed(4)} | ${absErr?.toFixed(4)} | ${pctErr?.toFixed(3)}%`
                : "—"}
            </div>
            {audit.resolved_at && (
              <div className="mt-0.5 font-mono text-[10px] text-slate-400">
                Resolved {formatTimestampUtc(audit.resolved_at)}
              </div>
            )}
          </div>
        </div>

        <div className="mt-6">
          <h4 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
            Immutable Point-in-Time Feature Snapshot
          </h4>
          <pre className="max-h-96 overflow-auto rounded-lg border border-slate-800 bg-slate-900 p-3 text-xs text-emerald-300">
            {JSON.stringify(audit.feature_snapshot ?? {}, null, 2)}
          </pre>
        </div>
      </div>
    </div>
  );
}
