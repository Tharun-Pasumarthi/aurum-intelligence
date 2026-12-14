import { useState, type FormEvent } from "react";
import { Bell, Lock, LogOut, Plus, Send, Trash2 } from "lucide-react";
import { aurumApi } from "../api/client";
import {
  getStoredSession,
  isSupabaseAuthConfigured,
  signInWithPassword,
  signOutSupabase,
  signUpWithPassword,
} from "../api/supabaseAuth";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { LoadingSkeleton } from "../components/ui/LoadingSkeleton";
import { PageHeader } from "../components/ui/PageHeader";
import { StatusBadge } from "../components/ui/StatusBadge";
import { useApiQuery } from "../hooks/useApiQuery";
import { formatTimestampUtc } from "../utils/format";

export function AlertsTelegramPage() {
  const [session, setSession] = useState(() => getStoredSession());
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [authMode, setAuthMode] = useState<"signin" | "signup">("signin");
  const [authError, setAuthError] = useState<string | null>(null);
  const [authBusy, setAuthBusy] = useState(false);

  const [ruleName, setRuleName] = useState("");
  const [ruleSymbol, setRuleSymbol] = useState("XAUUSD");
  const [ruleThreshold, setRuleThreshold] = useState("2700");
  const [chatId, setChatId] = useState("");
  const [tgFeedback, setTgFeedback] = useState<string | null>(null);

  const sources = useApiQuery((signal) => aurumApi.getSourcesStatus(signal), []);
  const rules = useApiQuery(
    (signal) => (session ? aurumApi.getAlertRules(signal) : Promise.resolve({ count: 0, rules: [] })),
    [session]
  );
  const subs = useApiQuery(
    (signal) =>
      session
        ? aurumApi.getTelegramSubscriptions(signal)
        : Promise.resolve({ count: 0, subscriptions: [] }),
    [session]
  );
  const deliveries = useApiQuery(
    (signal) =>
      session
        ? aurumApi.getAlertDeliveries(signal)
        : Promise.resolve({ count: 0, deliveries: [] }),
    [session]
  );

  const tg = sources.data?.notification_channels.find((c) => c.code === "telegram");

  const handleAuth = async (e: FormEvent) => {
    e.preventDefault();
    setAuthError(null);
    setAuthBusy(true);
    try {
      const s =
        authMode === "signin"
          ? await signInWithPassword(email, password)
          : await signUpWithPassword(email, password);
      setSession(s);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setAuthBusy(false);
    }
  };

  const handleCreateRule = async (e: FormEvent) => {
    e.preventDefault();
    setTgFeedback(null);
    try {
      await aurumApi.createAlertRule({
        name: ruleName || `${ruleSymbol} >= ${ruleThreshold}`,
        symbol: ruleSymbol,
        rule_type: "PRICE_THRESHOLD",
        condition_config: {
          symbol: ruleSymbol,
          operator: "gte",
          threshold: Number(ruleThreshold),
        },
        cooldown_minutes: 60,
      });
      setRuleName("");
      rules.refetch();
    } catch (err) {
      setTgFeedback(err instanceof Error ? err.message : "Could not create alert rule");
    }
  };

  const handleSubscribeAndTest = async (e: FormEvent) => {
    e.preventDefault();
    setTgFeedback(null);
    try {
      await aurumApi.subscribeTelegram({ chat_id: chatId });
      const res = await aurumApi.sendTestTelegram({ chat_id: chatId });
      setTgFeedback(
        res.ok
          ? "Telegram chat subscribed and test message delivered."
          : `Subscribed, but Telegram send failed: ${res.error_message ?? "Unknown error"}`
      );
      subs.refetch();
      deliveries.refetch();
    } catch (err) {
      setTgFeedback(err instanceof Error ? err.message : "Subscription failed");
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Alerts & Telegram Notifications"
        subtitle="Supabase-authenticated personal alert rules, Telegram chat bindings, and delivery logs."
        lastUpdated={sources.lastFetchedAt}
        onRefresh={() => {
          sources.refetch();
          if (session) {
            rules.refetch();
            subs.refetch();
            deliveries.refetch();
          }
        }}
        actions={
          session ? (
            <button
              onClick={() => {
                signOutSupabase();
                setSession(null);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign out ({session.email})
            </button>
          ) : undefined
        }
      />

      {sources.error && <ErrorState message={sources.error} onRetry={sources.refetch} />}

      {sources.loading ? (
        <LoadingSkeleton variant="cards" count={2} />
      ) : (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-800 bg-slate-900/80 p-4">
            <div className="flex items-center gap-3">
              <Send className="h-5 w-5 text-gold-400" />
              <div>
                <div className="text-sm font-semibold text-white">
                  {tg?.name ?? "Telegram Bot API"}
                </div>
                <div className="text-xs text-slate-400">
                  {tg?.message ?? "Telegram Bot API status unknown."}
                </div>
              </div>
            </div>
            <StatusBadge status={tg?.status ?? "not_connected"} />
          </div>

          {!session ? (
            <form
              onSubmit={handleAuth}
              className="max-w-md space-y-4 rounded-xl border border-slate-800 bg-slate-900/80 p-5"
            >
              <div className="flex items-center gap-2 text-sm font-semibold text-white">
                <Lock className="h-4 w-4 text-gold-400" />
                {authMode === "signin" ? "Sign in with Supabase Auth" : "Create Supabase Account"}
              </div>
              <p className="text-xs text-slate-400">
                User alert rules, Telegram chat bindings, and delivery logs are protected by strict per-user RLS policies.
              </p>
              {!isSupabaseAuthConfigured() && (
                <div className="rounded border border-amber-800/60 bg-amber-950/30 p-2 text-xs text-amber-300">
                  Set VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY in frontend/.env.
                </div>
              )}
              {authError && (
                <div className="rounded border border-rose-800/60 bg-rose-950/40 p-2 text-xs text-rose-300">
                  {authError}
                </div>
              )}
              <input
                type="email"
                required
                placeholder="Email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
              <input
                type="password"
                required
                minLength={6}
                placeholder="Password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
              <div className="flex items-center justify-between gap-3">
                <button
                  type="submit"
                  disabled={authBusy}
                  className="rounded-lg bg-gold-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-gold-400 disabled:opacity-50"
                >
                  {authBusy ? "Submitting…" : authMode === "signin" ? "Sign In" : "Sign Up"}
                </button>
                <button
                  type="button"
                  onClick={() => setAuthMode(authMode === "signin" ? "signup" : "signin")}
                  className="text-xs text-gold-400 hover:underline"
                >
                  {authMode === "signin" ? "Need an account? Sign up" : "Have an account? Sign in"}
                </button>
              </div>
            </form>
          ) : (
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
              <div className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/80 p-4">
                <h3 className="text-sm font-semibold text-white">Price Alert Rules</h3>
                <form onSubmit={handleCreateRule} className="grid grid-cols-1 gap-2 sm:grid-cols-4">
                  <input
                    type="text"
                    placeholder="Rule label"
                    value={ruleName}
                    onChange={(e) => setRuleName(e.target.value)}
                    className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white sm:col-span-2"
                  />
                  <select
                    value={ruleSymbol}
                    onChange={(e) => setRuleSymbol(e.target.value)}
                    className="rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs text-white"
                  >
                    <option value="XAUUSD">XAUUSD</option>
                    <option value="XAGUSD">XAGUSD</option>
                  </select>
                  <div className="flex gap-1.5">
                    <input
                      type="number"
                      step="0.01"
                      value={ruleThreshold}
                      onChange={(e) => setRuleThreshold(e.target.value)}
                      className="w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs text-white"
                    />
                    <button
                      type="submit"
                      className="inline-flex items-center rounded bg-gold-500 px-2.5 py-1.5 text-xs font-semibold text-slate-950 hover:bg-gold-400"
                    >
                      <Plus className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </form>

                {(rules.data?.rules.length ?? 0) === 0 ? (
                  <EmptyState
                    icon={Bell}
                    title="No active alert rules"
                    description="Create a threshold rule above to receive Telegram notifications."
                  />
                ) : (
                  <div className="divide-y divide-slate-800/70">
                    {rules.data!.rules.map((r) => (
                      <div key={r.id} className="flex items-center justify-between py-2.5 text-xs">
                        <div>
                          <div className="font-semibold text-white">{r.name}</div>
                          <div className="font-mono text-[11px] text-slate-400">
                            {r.symbol ?? "ALL"} • {r.rule_type} • Cooldown {r.cooldown_minutes}m
                          </div>
                        </div>
                        <button
                          onClick={async () => {
                            await aurumApi.deleteAlertRule(r.id);
                            rules.refetch();
                          }}
                          className="rounded p-1.5 text-slate-400 hover:bg-slate-800 hover:text-rose-400"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/80 p-4">
                <h3 className="text-sm font-semibold text-white">Telegram Chat Subscriptions & Log</h3>
                <form onSubmit={handleSubscribeAndTest} className="flex gap-2">
                  <input
                    type="text"
                    required
                    placeholder="Telegram numeric chat_id"
                    value={chatId}
                    onChange={(e) => setChatId(e.target.value)}
                    className="flex-1 rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
                  />
                  <button
                    type="submit"
                    className="rounded bg-gold-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-gold-400"
                  >
                    Bind & Test
                  </button>
                </form>
                {tgFeedback && (
                  <div className="rounded border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-300">
                    {tgFeedback}
                  </div>
                )}
                <div className="space-y-1.5 text-xs">
                  {(subs.data?.subscriptions ?? []).map((s) => (
                    <div
                      key={s.id}
                      className="flex items-center justify-between rounded border border-slate-800 px-3 py-1.5"
                    >
                      <span className="font-mono text-gold-400">Chat {s.chat_id}</span>
                      <StatusBadge status={s.is_active ? "ok" : "inactive"} />
                    </div>
                  ))}
                </div>
                {(deliveries.data?.deliveries.length ?? 0) > 0 && (
                  <div className="divide-y divide-slate-800/70 border-t border-slate-800 pt-2 text-[11px]">
                    {deliveries.data!.deliveries.slice(0, 6).map((d) => (
                      <div key={d.id} className="flex items-center justify-between py-1.5">
                        <span className="truncate pr-2 text-slate-300">{d.message_preview}</span>
                        <div className="flex items-center gap-2 shrink-0">
                          <StatusBadge status={d.status} />
                          <span className="font-mono text-slate-500">
                            {formatTimestampUtc(d.sent_at)}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
