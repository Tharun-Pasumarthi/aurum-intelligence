import type {
  AlertDeliveriesResponse,
  AlertRuleItem,
  AlertRulesResponse,
  HealthResponse,
  MacroIntelligenceResponse,
  MarketHistoryResponse,
  MarketOverviewResponse,
  MarketPricesResponse,
  ModelPerformanceResponse,
  NewsIntelligenceResponse,
  PredictionsLatestResponse,
  SourcesStatusResponse,
  TelegramSubscriptionItem,
  TelegramSubscriptionsResponse,
  TelegramTestResponse,
} from "../types/api";
import { getAccessToken } from "./supabaseAuth";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000/api/v1";

async function apiRequest<T>(
  method: "GET" | "POST" | "DELETE",
  path: string,
  options?: { body?: unknown; signal?: AbortSignal; auth?: boolean }
): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options?.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (options?.auth) {
    const token = getAccessToken();
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
  }

  const response = await fetch(`${API_BASE}${path}`, {
    method,
    headers,
    body: options?.body !== undefined ? JSON.stringify(options.body) : undefined,
    signal: options?.signal,
  });

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const errBody = (await response.json()) as { detail?: string };
      if (errBody.detail) detail = `${detail}: ${errBody.detail}`;
    } catch {
      // ignore non-JSON body
    }
    throw new Error(detail);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export const aurumApi = {
  getHealth: (signal?: AbortSignal) => apiRequest<HealthResponse>("GET", "/health", { signal }),

  getSourcesStatus: (signal?: AbortSignal) =>
    apiRequest<SourcesStatusResponse>("GET", "/sources/status", { signal }),

  getMarketOverview: (
    params?: { metal?: "GOLD" | "SILVER"; market?: "INTL" | "INDIA" },
    signal?: AbortSignal
  ) => {
    const qs = new URLSearchParams();
    if (params?.metal) qs.set("metal", params.metal);
    if (params?.market) qs.set("market", params.market);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiRequest<MarketOverviewResponse>("GET", `/market/overview${suffix}`, { signal });
  },

  getMarketPrices: (
    params?: {
      symbol?: string;
      metal?: "GOLD" | "SILVER";
      market?: "INTL" | "INDIA";
      timeframe?: string;
      limit?: number;
    },
    signal?: AbortSignal
  ) => {
    const qs = new URLSearchParams();
    if (params?.symbol) qs.set("symbol", params.symbol);
    if (params?.metal) qs.set("metal", params.metal);
    if (params?.market) qs.set("market", params.market);
    if (params?.timeframe) qs.set("timeframe", params.timeframe);
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiRequest<MarketPricesResponse>("GET", `/market/prices${suffix}`, { signal });
  },

  getMarketHistory: (
    params: { symbol: string; timeframe?: string; limit?: number },
    signal?: AbortSignal
  ) => {
    const qs = new URLSearchParams({ symbol: params.symbol });
    if (params.timeframe) qs.set("timeframe", params.timeframe);
    if (params.limit) qs.set("limit", String(params.limit));
    return apiRequest<MarketHistoryResponse>("GET", `/market/history?${qs.toString()}`, {
      signal,
    });
  },

  getLatestPredictions: (
    params?: { symbol?: string; horizon?: string; limit?: number },
    signal?: AbortSignal
  ) => {
    const qs = new URLSearchParams();
    if (params?.symbol) qs.set("symbol", params.symbol);
    if (params?.horizon) qs.set("horizon", params.horizon);
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiRequest<PredictionsLatestResponse>("GET", `/predictions/latest${suffix}`, { signal });
  },

  getMacroIntelligence: (signal?: AbortSignal) =>
    apiRequest<MacroIntelligenceResponse>("GET", "/macro", { signal }),

  getNewsIntelligence: (
    params?: { metal?: "GOLD" | "SILVER"; verification_status?: string; limit?: number },
    signal?: AbortSignal
  ) => {
    const qs = new URLSearchParams();
    if (params?.metal) qs.set("metal", params.metal);
    if (params?.verification_status) qs.set("verification_status", params.verification_status);
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiRequest<NewsIntelligenceResponse>("GET", `/news${suffix}`, { signal });
  },

  getModelPerformance: (signal?: AbortSignal) =>
    apiRequest<ModelPerformanceResponse>("GET", "/models/performance", { signal }),

  getAlertRules: (signal?: AbortSignal) =>
    apiRequest<AlertRulesResponse>("GET", "/alerts/rules", { signal, auth: true }),

  createAlertRule: (body: {
    name: string;
    symbol?: string;
    rule_type: string;
    condition_config: Record<string, unknown>;
    cooldown_minutes?: number;
  }) => apiRequest<AlertRuleItem>("POST", "/alerts/rules", { body, auth: true }),

  deleteAlertRule: (ruleId: string) =>
    apiRequest<void>("DELETE", `/alerts/rules/${ruleId}`, { auth: true }),

  getTelegramSubscriptions: (signal?: AbortSignal) =>
    apiRequest<TelegramSubscriptionsResponse>("GET", "/alerts/telegram", { signal, auth: true }),

  subscribeTelegram: (body: { chat_id: string; username?: string }) =>
    apiRequest<TelegramSubscriptionItem>("POST", "/alerts/telegram", { body, auth: true }),

  getAlertDeliveries: (signal?: AbortSignal) =>
    apiRequest<AlertDeliveriesResponse>("GET", "/alerts/deliveries", { signal, auth: true }),

  sendTestTelegram: (body: { chat_id: string; message?: string }) =>
    apiRequest<TelegramTestResponse>("POST", "/alerts/test", { body, auth: true }),

  triggerSyncCycle: (includeForecasts = false) =>
    apiRequest<{ status: string; details: Record<string, unknown> }>(
      "POST",
      `/ingestion/sync?include_forecasts=${includeForecasts}`,
      { auth: true }
    ),

  triggerForecast: (symbol: string, horizon: string) =>
    apiRequest<{ status: string; message: string; record_id: string | null }>(
      "POST",
      `/forecasts/run?symbol=${encodeURIComponent(symbol)}&horizon=${encodeURIComponent(horizon)}`,
      { auth: true }
    ),

  triggerBacktest: (symbol: string, horizon: string) =>
    apiRequest<{ status: string; message: string; record_id: string | null }>(
      "POST",
      `/backtesting/run?symbol=${encodeURIComponent(symbol)}&horizon=${encodeURIComponent(horizon)}`,
      { auth: true }
    ),
};
