interface StatusBadgeProps {
  status: string;
  label?: string;
}

const STYLE_MAP: Record<string, string> = {
  ok: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  connected: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  RESOLVED: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  configured: "bg-sky-500/15 text-sky-300 border-sky-500/30",
  PENDING: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  no_data: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  unavailable: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  degraded: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  not_connected: "bg-slate-800 text-slate-300 border-slate-700",
  not_available: "bg-slate-800 text-slate-300 border-slate-700",
  not_implemented: "bg-slate-800 text-slate-400 border-slate-700",
  error: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  FAILED: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  EXPIRED: "bg-slate-800 text-slate-400 border-slate-700",
  VOID: "bg-slate-800 text-slate-400 border-slate-700",
};

export function StatusBadge({ status, label }: StatusBadgeProps) {
  const cls = STYLE_MAP[status] ?? "bg-slate-800 text-slate-300 border-slate-700";
  const text = label ?? status.replace(/_/g, " ");
  return (
    <span
      className={`inline-flex items-center rounded-md border px-2 py-0.5 text-[11px] font-medium uppercase tracking-wide ${cls}`}
    >
      {text}
    </span>
  );
}
