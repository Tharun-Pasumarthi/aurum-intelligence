import { FreshnessBadge } from "./FreshnessBadge";
import { StatusBadge } from "./StatusBadge";

interface StatCardProps {
  label: string;
  value: string;
  sublabel?: string;
  status?: string;
  timestamp?: string | null;
  highlight?: boolean;
}

export function StatCard({
  label,
  value,
  sublabel,
  status,
  timestamp,
  highlight = false,
}: StatCardProps) {
  return (
    <div
      className={`rounded-xl border p-4 transition ${
        highlight
          ? "border-gold-500/40 bg-slate-900"
          : "border-slate-800 bg-slate-900/70"
      }`}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium text-slate-400">{label}</span>
        {status && <StatusBadge status={status} />}
      </div>
      <div className="mt-2 text-2xl font-bold tracking-tight text-white">{value}</div>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
        {sublabel ? (
          <span className="text-[11px] text-slate-400">{sublabel}</span>
        ) : (
          <span />
        )}
        {timestamp !== undefined && <FreshnessBadge timestamp={timestamp} />}
      </div>
    </div>
  );
}
