import { useState } from "react";
import { Database, RefreshCw } from "lucide-react";
import { aurumApi } from "../api/client";
import { getAccessToken } from "../api/supabaseAuth";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { FreshnessBadge } from "../components/ui/FreshnessBadge";
import { LoadingSkeleton } from "../components/ui/LoadingSkeleton";
import { PageHeader } from "../components/ui/PageHeader";
import { StatCard } from "../components/ui/StatCard";
import { StatusBadge } from "../components/ui/StatusBadge";
import { useApiQuery } from "../hooks/useApiQuery";
import { formatTimestampUtc } from "../utils/format";

export function DataSourcesPage() {
  const sources = useApiQuery((signal) => aurumApi.getSourcesStatus(signal), []);
  const health = useApiQuery((signal) => aurumApi.getHealth(signal), []);
  const [syncing, setSyncing] = useState(false);
  const [syncMsg, setSyncMsg] = useState<string | null>(null);
  const isSignedIn = Boolean(getAccessToken());

  const refreshAll = () => {
    sources.refetch();
    health.refetch();
  };

  const handleSync = async () => {
    setSyncing(true);
    setSyncMsg(null);
    try {
      const res = await aurumApi.triggerSyncCycle(true);
      setSyncMsg(`Sync completed (${res.status}).`);
      refreshAll();
    } catch (err) {
      setSyncMsg(err instanceof Error ? err.message : "Sync failed");
    } finally {
      setSyncing(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Data Sources & Connection Health"
        subtitle="Environment credential verification and latest ingestion telemetry per market, FX, macro, and news provider."
        lastUpdated={sources.lastFetchedAt}
        onRefresh={refreshAll}
        actions={
          isSignedIn ? (
            <button
              onClick={handleSync}
              disabled={syncing}
              className="inline-flex items-center gap-1.5 rounded-lg bg-gold-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-gold-400 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
              {syncing ? "Syncing…" : "Run Ingestion Sync"}
            </button>
          ) : undefined
        }
      />

      {syncMsg && (
        <div className="rounded-lg border border-slate-700 bg-slate-900 px-4 py-2 text-xs text-slate-200">
          {syncMsg}
        </div>
      )}

      {sources.error && <ErrorState message={sources.error} onRetry={refreshAll} />}

      {sources.loading ? (
        <LoadingSkeleton variant="table" count={8} />
      ) : (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <StatCard
              label="Backend API Health"
              value={health.data?.status.toUpperCase() ?? "UNKNOWN"}
              sublabel={`Version ${health.data?.version ?? "—"} (${health.data?.environment ?? "—"})`}
              status={health.data?.status ?? "error"}
              timestamp={health.data?.timestamp}
            />
            <StatCard
              label="Configured / Connected Feeds"
              value={
                sources.data
                  ? `${sources.data.connected_sources} / ${sources.data.total_sources}`
                  : "—"
              }
              sublabel="Credentials stay strictly on backend"
              status={sources.data?.status ?? "not_connected"}
            />
            <StatCard
              label="PostgreSQL Storage"
              value={health.data?.db_ok ? "Connected" : "Disconnected"}
              sublabel={health.data?.db_error ?? "SQLAlchemy 2.0 ready"}
              status={health.data?.db_ok ? "connected" : "not_connected"}
            />
          </div>

          {(sources.data?.sources.length ?? 0) === 0 ? (
            <EmptyState
              icon={Database}
              title="No provider definitions returned"
              description="Verify the FastAPI backend is reachable at VITE_API_BASE_URL."
            />
          ) : (
            <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900/80">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 bg-slate-900 text-slate-400">
                  <tr>
                    <th className="px-4 py-3">Provider</th>
                    <th className="px-4 py-3">Category</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3">Intervals</th>
                    <th className="px-4 py-3">Required Env Vars</th>
                    <th className="px-4 py-3">Last Fetch</th>
                    <th className="px-4 py-3">Details</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {sources.data!.sources.map((src) => (
                    <tr key={src.code} className="text-slate-200">
                      <td className="px-4 py-3">
                        <div className="font-semibold text-white">{src.name}</div>
                        <div className="font-mono text-[11px] text-slate-400">{src.code}</div>
                      </td>
                      <td className="px-4 py-3">
                        <span className="rounded bg-slate-800 px-2 py-0.5 text-[10px] font-medium text-slate-300">
                          {src.category}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge status={src.status} />
                      </td>
                      <td className="px-4 py-3 font-mono text-[11px] text-slate-300">
                        {src.supported_timeframes.length > 0
                          ? src.supported_timeframes.join(", ")
                          : "—"}
                      </td>
                      <td className="px-4 py-3 font-mono text-[11px] text-slate-400">
                        {src.required_env_vars.length > 0
                          ? src.required_env_vars.join(", ")
                          : "None (Open API)"}
                      </td>
                      <td className="px-4 py-3">
                        <div className="space-y-1">
                          <FreshnessBadge timestamp={src.last_fetch_at} />
                          {src.last_fetch_at && (
                            <div className="font-mono text-[10px] text-slate-500">
                              {formatTimestampUtc(src.last_fetch_at)}
                            </div>
                          )}
                        </div>
                      </td>
                      <td className="max-w-xs px-4 py-3 text-[11px] text-slate-400">
                        {src.message}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
