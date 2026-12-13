import type { LucideIcon } from "lucide-react";
import { Database } from "lucide-react";
import { StatusBadge } from "./StatusBadge";

interface EmptyStateProps {
  title: string;
  description: string;
  status?: string;
  icon?: LucideIcon;
  hint?: string;
}

export function EmptyState({
  title,
  description,
  status = "not_connected",
  icon: Icon = Database,
  hint,
}: EmptyStateProps) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-700 bg-slate-900/50 px-6 py-12 text-center">
      <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-slate-700 bg-slate-900 text-gold-400">
        <Icon className="h-5 w-5" />
      </div>
      <div className="mt-3">
        <StatusBadge status={status} />
      </div>
      <h3 className="mt-3 text-base font-semibold text-slate-100">{title}</h3>
      <p className="mt-1.5 max-w-lg text-xs leading-relaxed text-slate-400">{description}</p>
      {hint && (
        <div className="mt-4 rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 font-mono text-[11px] text-slate-300">
          {hint}
        </div>
      )}
    </div>
  );
}
