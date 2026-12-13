import { Clock } from "lucide-react";
import { evaluateFreshness, formatTimestampUtc } from "../../utils/format";

interface FreshnessBadgeProps {
  timestamp: string | null | undefined;
  prefix?: string;
  staleHours?: number;
}

const LEVEL_STYLES = {
  fresh: "text-emerald-300 border-emerald-500/30 bg-emerald-500/10",
  aging: "text-amber-300 border-amber-500/30 bg-amber-500/10",
  stale: "text-rose-300 border-rose-500/30 bg-rose-500/10",
  missing: "text-slate-400 border-slate-700 bg-slate-900",
};

export function FreshnessBadge({
  timestamp,
  prefix = "Updated",
  staleHours = 24,
}: FreshnessBadgeProps) {
  const { label, level } = evaluateFreshness(timestamp, staleHours);
  return (
    <span
      title={timestamp ? `${prefix}: ${formatTimestampUtc(timestamp)}` : "No observation timestamp"}
      className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] font-medium ${LEVEL_STYLES[level]}`}
    >
      <Clock className="h-3 w-3" />
      <span>{label}</span>
    </span>
  );
}
