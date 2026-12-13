import { useState, type ReactNode } from "react";
import { Coins, Menu, X } from "lucide-react";
import { aurumApi } from "../../api/client";
import { useApiQuery } from "../../hooks/useApiQuery";
import { StatusBadge } from "../ui/StatusBadge";
import { NAV_ITEMS, type PageId } from "./navConfig";

interface AppShellProps {
  activePage: PageId;
  onNavigate: (page: PageId) => void;
  children: ReactNode;
}

export function AppShell({ activePage, onNavigate, children }: AppShellProps) {
  const [mobileOpen, setMobileOpen] = useState(false);

  const healthQuery = useApiQuery((signal) => aurumApi.getHealth(signal), []);
  const sourcesQuery = useApiQuery((signal) => aurumApi.getSourcesStatus(signal), []);

  const sections = ["Markets", "Intelligence", "Forecasting", "Operations"] as const;

  const renderNav = () => (
    <div className="flex h-full flex-col justify-between">
      <div className="space-y-6">
        <div className="flex items-center gap-3 px-2">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-gold-500/30 bg-gold-500/15 text-gold-400">
            <Coins className="h-5 w-5" />
          </div>
          <div>
            <div className="text-sm font-bold tracking-tight text-white">Aurum Intelligence</div>
            <div className="text-[11px] text-slate-400">Gold & Silver Terminal</div>
          </div>
        </div>

        <nav className="space-y-5">
          {sections.map((section) => (
            <div key={section}>
              <div className="mb-1.5 px-3 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                {section}
              </div>
              <div className="space-y-0.5">
                {NAV_ITEMS.filter((i) => i.section === section).map((item) => {
                  const Icon = item.icon;
                  const active = activePage === item.id;
                  return (
                    <button
                      key={item.id}
                      onClick={() => {
                        onNavigate(item.id);
                        setMobileOpen(false);
                      }}
                      className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left text-xs font-medium transition ${
                        active
                          ? "border border-gold-500/30 bg-gold-500/15 text-gold-400"
                          : "border border-transparent text-slate-400 hover:bg-slate-900 hover:text-slate-100"
                      }`}
                    >
                      <Icon className="h-4 w-4 shrink-0" />
                      <span>{item.label}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3 text-[11px]">
        <div className="flex items-center justify-between text-slate-400">
          <span>API Health</span>
          <StatusBadge status={healthQuery.error ? "error" : healthQuery.data?.status ?? "PENDING"} />
        </div>
        <div className="mt-2 flex items-center justify-between text-slate-400">
          <span>Active Feeds</span>
          <span className="font-mono text-slate-200">
            {sourcesQuery.data
              ? `${sourcesQuery.data.connected_sources}/${sourcesQuery.data.total_sources}`
              : "—"}
          </span>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-slate-950 text-slate-100">
      {/* Desktop Sidebar */}
      <aside className="hidden w-64 shrink-0 border-r border-slate-800/80 bg-slate-950 p-4 lg:block">
        <div className="sticky top-4 h-[calc(100vh-2rem)] overflow-y-auto">{renderNav()}</div>
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/70"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative z-10 w-64 border-r border-slate-800 bg-slate-950 p-4">
            <button
              onClick={() => setMobileOpen(false)}
              aria-label="Close navigation"
              className="absolute right-3 top-3 rounded-lg border border-slate-800 p-1 text-slate-400"
            >
              <X className="h-4 w-4" />
            </button>
            {renderNav()}
          </aside>
        </div>
      )}

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex items-center justify-between border-b border-slate-800/80 bg-slate-950/90 px-4 py-3 backdrop-blur lg:px-8">
          <div className="flex items-center gap-3">
            <button
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation"
              className="rounded-lg border border-slate-800 p-1.5 text-slate-300 lg:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>
            <span className="text-xs font-medium text-slate-400">
              Global & Indian Precious Metals Intelligence
            </span>
          </div>

          <div className="flex items-center gap-2 text-[11px]">
            <span className="hidden text-slate-400 sm:inline">Database:</span>
            <StatusBadge
              status={healthQuery.data?.db_ok ? "connected" : "not_connected"}
              label={healthQuery.data?.db_ok ? "PostgreSQL OK" : "DB Disconnected"}
            />
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 lg:px-8">{children}</main>
      </div>
    </div>
  );
}
