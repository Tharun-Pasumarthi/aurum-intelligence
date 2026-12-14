import { CalendarClock } from "lucide-react";
import { aurumApi } from "../api/client";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { FreshnessBadge } from "../components/ui/FreshnessBadge";
import { LoadingSkeleton } from "../components/ui/LoadingSkeleton";
import { PageHeader } from "../components/ui/PageHeader";
import { StatusBadge } from "../components/ui/StatusBadge";
import { useApiQuery } from "../hooks/useApiQuery";
import { formatTimestampUtc } from "../utils/format";

export function EconomicCalendarPage() {
  const macro = useApiQuery((signal) => aurumApi.getMacroIntelligence(signal), []);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Economic Calendar & Macro Drivers"
        subtitle="FED, RBI, CPI, PCE, Treasury yields, and daily USD/INR reference observations."
        lastUpdated={macro.lastFetchedAt}
        onRefresh={macro.refetch}
      />

      {macro.error && <ErrorState message={macro.error} onRetry={macro.refetch} />}

      {macro.loading ? (
        <LoadingSkeleton variant="table" count={6} />
      ) : (
        <div className="space-y-6">
          {macro.data && macro.data.status !== "ok" && (
            <EmptyState
              icon={CalendarClock}
              status={macro.data.status}
              title="Awaiting live macroeconomic observations"
              description={macro.data.message}
              hint={
                macro.data.fred_configured
                  ? "FRED_API_KEY is configured; trigger an authenticated sync cycle to load US macro series."
                  : "Set FRED_API_KEY in backend environment variables to ingest FED/CPI/PCE/Yield series."
              }
            />
          )}

          <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900/80">
            <div className="flex items-center justify-between border-b border-slate-800 px-4 py-3">
              <h3 className="text-sm font-semibold text-white">Tracked Macroeconomic Series</h3>
              <span className="text-xs text-slate-400">
                {macro.data?.series.length ?? 0} series configured
              </span>
            </div>
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="px-4 py-2.5">Series</th>
                  <th className="px-4 py-2.5">Region</th>
                  <th className="px-4 py-2.5">Latest Value</th>
                  <th className="px-4 py-2.5">Change</th>
                  <th className="px-4 py-2.5">Obs Date</th>
                  <th className="px-4 py-2.5">Released (UTC)</th>
                  <th className="px-4 py-2.5">Source</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {(macro.data?.series ?? []).map((item) => {
                  const deltaNum = item.delta !== null ? Number(item.delta) : null;
                  return (
                    <tr key={item.series_code} className="text-slate-200">
                      <td className="px-4 py-2.5">
                        <div className="font-mono text-gold-400">{item.series_code}</div>
                        <div className="text-[11px] text-slate-400">{item.title}</div>
                      </td>
                      <td className="px-4 py-2.5">{item.region}</td>
                      <td className="px-4 py-2.5 font-mono font-semibold text-white">
                        {item.latest_value !== null
                          ? `${Number(item.latest_value).toFixed(2)} ${item.unit}`
                          : "—"}
                      </td>
                      <td className="px-4 py-2.5 font-mono">
                        {deltaNum !== null ? (
                          <span
                            className={
                              deltaNum > 0
                                ? "text-emerald-400"
                                : deltaNum < 0
                                  ? "text-rose-400"
                                  : "text-slate-400"
                            }
                          >
                            {deltaNum >= 0 ? `+${deltaNum.toFixed(2)}` : deltaNum.toFixed(2)}
                          </span>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td className="px-4 py-2.5 font-mono text-slate-400">
                        {item.observation_date ?? "—"}
                      </td>
                      <td className="px-4 py-2.5">
                        {item.released_at ? (
                          <FreshnessBadge timestamp={item.released_at} />
                        ) : (
                          <span className="text-slate-500">Not ingested</span>
                        )}
                      </td>
                      <td className="px-4 py-2.5">
                        <StatusBadge
                          status={item.is_configured ? "configured" : "not_connected"}
                          label={item.source_code}
                        />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {(macro.data?.occurrences.length ?? 0) > 0 && (
            <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900/80">
              <div className="border-b border-slate-800 px-4 py-3 text-sm font-semibold text-white">
                Scheduled & Released Economic Occurrences
              </div>
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 text-slate-400">
                  <tr>
                    <th className="px-4 py-2.5">Occurrence</th>
                    <th className="px-4 py-2.5">Impact</th>
                    <th className="px-4 py-2.5">Scheduled</th>
                    <th className="px-4 py-2.5">Released</th>
                    <th className="px-4 py-2.5">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {macro.data!.occurrences.map((occ) => (
                    <tr key={occ.occurrence_code} className="text-slate-200">
                      <td className="px-4 py-2.5">
                        <div className="font-semibold text-white">{occ.title}</div>
                        <div className="font-mono text-[11px] text-slate-400">
                          {occ.occurrence_code}
                        </div>
                      </td>
                      <td className="px-4 py-2.5">
                        <StatusBadge status={occ.impact_level} />
                      </td>
                      <td className="px-4 py-2.5 font-mono text-slate-400">
                        {occ.scheduled_at ? formatTimestampUtc(occ.scheduled_at) : "—"}
                      </td>
                      <td className="px-4 py-2.5 font-mono text-slate-400">
                        {occ.released_at ? formatTimestampUtc(occ.released_at) : "—"}
                      </td>
                      <td className="px-4 py-2.5">
                        <StatusBadge status={occ.status} />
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
