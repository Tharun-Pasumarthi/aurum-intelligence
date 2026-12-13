import { RefreshCw } from "lucide-react";
import type { ReactNode } from "react";
import { FreshnessBadge } from "./FreshnessBadge";

interface PageHeaderProps {
  title: string;
  subtitle: string;
  lastUpdated?: string | null;
  onRefresh?: () => void;
  actions?: ReactNode;
}

export function PageHeader({
  title,
  subtitle,
  lastUpdated,
  onRefresh,
  actions,
}: PageHeaderProps) {
  return (
    <div className="flex flex-col justify-between gap-4 border-b border-slate-800/80 pb-5 sm:flex-row sm:items-center">
      <div>
        <h1 className="text-xl font-bold tracking-tight text-white">{title}</h1>
        <p className="mt-1 text-xs text-slate-400">{subtitle}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {lastUpdated !== undefined && (
          <FreshnessBadge timestamp={lastUpdated} prefix="Synced" />
        )}
        {actions}
        {onRefresh && (
          <button
            onClick={onRefresh}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        )}
      </div>
    </div>
  );
}
