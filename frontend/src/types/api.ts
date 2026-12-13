export type DecimalValue = string | number;

export interface HealthResponse {
  status: "ok" | "degraded" | string;
  db_ok: boolean;
  db_error: string | null;
  environment: string;
  version: string;
  timestamp: string;
}

export interface SourceStatusItem {
  code: string;
  name: string;
  category: string;
  is_configured: boolean;
  status: "connected" | "configured" | "not_connected" | "error" | string;
  required_env_vars: string[];
  supported_timeframes: string[];
  trust_tier: number | null;
  is_verified: boolean | null;
  last_fetch_at: string | null;
  last_fetch_status: string | null;
  message: string;
}

export interface NotificationChannelStatusItem {
  code: string;
  name: string;
  channel_type: string;
  is_configured: boolean;
  is_enabled: boolean;
  status: string;
  required_env_vars: string[];
  message: string;
}

export interface SourcesStatusResponse {
  status: string;
  connected_sources: number;
  total_sources: number;
  sources: SourceStatusItem[];
  notification_channels: NotificationChannelStatusItem[];
}

export interface AssetOverviewItem {
  symbol: string;
  name: string;
  metal: "GOLD" | "SILVER" | string;
  market: "INTL" | "INDIA" | string;
  exchange: string;
  currency: string;
  unit: string;
  purity: string;
  status: "ok" | "no_data" | "not_connected" | string;
  latest_close: DecimalValue | null;
  timeframe: string | null;
  price_timestamp: string | null;
  calculated_intl_inr_parity: DecimalValue | null;
  actual_india_market_inr: DecimalValue | null;
  landed_parity_inr: DecimalValue | null;
  premium_discount_pct: DecimalValue | null;
  normalization_basis: string;
  fx_observation_date: string | null;
  data_quality_flags: Record<string, unknown>;
}

export interface MarketOverviewResponse {
  status: "ok" | "no_data" | "not_connected" | string;
  message: string;
  usdinr_rate: DecimalValue | null;
  usdinr_observation_date: string | null;
  assets: AssetOverviewItem[];
}

export interface MarketPriceItem {
  symbol: string;
  metal: string;
  market: string;
  source_code: string;
  timeframe: string;
  price_timestamp: string;
  open_price: DecimalValue;
  high_price: DecimalValue;
  low_price: DecimalValue;
  close_price: DecimalValue;
  volume: DecimalValue | null;
  open_interest: DecimalValue | null;
  original_currency: string;
  original_unit: string;
  usdinr_rate: DecimalValue | null;
  fx_observation_date: string | null;
  calculated_intl_inr_parity: DecimalValue | null;
  actual_india_market_inr: DecimalValue | null;
  landed_parity_inr: DecimalValue | null;
  premium_discount_pct: DecimalValue | null;
  normalization_basis: string;
  data_quality_flags: Record<string, unknown>;
}

export interface MarketPricesResponse {
  status: string;
  message: string;
  supported_timeframes: string[];
  count: number;
  prices: MarketPriceItem[];
}

export interface MarketHistoryCandle {
  price_timestamp: string;
  open_price: DecimalValue;
  high_price: DecimalValue;
  low_price: DecimalValue;
  close_price: DecimalValue;
  volume: DecimalValue | null;
  open_interest: DecimalValue | null;
  original_currency: string;
  original_unit: string;
  source_code: string;
  data_quality_flags: Record<string, unknown>;
}

export interface MarketHistoryResponse {
  symbol: string;
  timeframe: string;
  status: string;
  message: string;
  supported_timeframes: string[];
  original_currency: string | null;
  original_unit: string | null;
  count: number;
  candles: MarketHistoryCandle[];
}

export interface PredictionAuditItem {
  id: string;
  symbol: string;
  horizon: "INTRADAY" | "1D" | "7D" | "30D" | string;
  prediction_created_at: string;
  market_price_at_creation: DecimalValue;
  price_currency: string;
  price_unit: string;
  target_at: string;
  predicted_price: DecimalValue;
  lower_bound: DecimalValue;
  upper_bound: DecimalValue;
  confidence_level: DecimalValue;
  model_version: string;
  feature_schema_version: string;
  feature_snapshot: Record<string, unknown>;
  status: "PENDING" | "RESOLVED" | "EXPIRED" | "VOID" | string;
  actual_price: DecimalValue | null;
  signed_error: DecimalValue | null;
  absolute_error: DecimalValue | null;
  percentage_error: DecimalValue | null;
  direction_correct: boolean | null;
  within_bounds: boolean | null;
  actual_price_timestamp: string | null;
  resolution_source_code: string | null;
  resolution_status: string | null;
  resolved_at: string | null;
}

export interface PredictionsLatestResponse {
  status: "ok" | "not_available" | "not_connected" | string;
  ml_engine_status: string;
  message: string;
  count: number;
  predictions: PredictionAuditItem[];
}

export interface MacroSeriesItem {
  series_code: string;
  title: string;
  region: string;
  category: string;
  frequency: string;
  unit: string;
  source_code: string;
  is_configured: boolean;
  latest_value: DecimalValue | null;
  previous_value: DecimalValue | null;
  delta: DecimalValue | null;
  observation_date: string | null;
  released_at: string | null;
}

export interface EconomicOccurrenceItem {
  occurrence_code: string;
  series_code: string;
  region: string;
  title: string;
  impact_level: string;
  scheduled_at: string | null;
  released_at: string | null;
  status: string;
}

export interface MacroIntelligenceResponse {
  status: string;
  message: string;
  fred_configured: boolean;
  series: MacroSeriesItem[];
  occurrences: EconomicOccurrenceItem[];
}

export interface NewsArticleItem {
  id: string;
  source_code: string;
  source_name: string;
  title: string;
  url: string;
  published_at: string;
  fetched_at: string;
  raw_summary: string | null;
  verification_status: string;
  corroboration_count: number;
  macro_tags: string[];
  linked_symbols: string[];
  finbert_label: string | null;
  finbert_pos: DecimalValue | null;
  finbert_neg: DecimalValue | null;
  finbert_neu: DecimalValue | null;
  sentiment_score: DecimalValue | null;
  sentiment_model_version: string | null;
}

export interface NewsIntelligenceResponse {
  status: string;
  message: string;
  news_provider_configured: boolean;
  count: number;
  articles: NewsArticleItem[];
}

export interface LiveAccuracySummary {
  sample_count: number;
  mae: number | null;
  rmse: number | null;
  mape: number | null;
  directional_accuracy: number | null;
  interval_coverage: number | null;
}

export interface MLModelPerformanceItem {
  id: string;
  symbol: string;
  model_version: string;
  horizon: string;
  algorithm: string;
  feature_schema_version: string;
  train_start: string;
  train_end: string;
  metrics_summary: Record<string, unknown>;
  is_active: boolean;
  created_at: string;
}

export interface ModelPerformanceResponse {
  status: string;
  message: string;
  live_accuracy: LiveAccuracySummary;
  models: MLModelPerformanceItem[];
}

export interface AlertRuleItem {
  id: string;
  name: string;
  symbol: string | null;
  rule_type: string;
  condition_config: Record<string, unknown>;
  cooldown_minutes: number;
  is_enabled: boolean;
  last_triggered_at: string | null;
  created_at: string;
}

export interface AlertRulesResponse {
  count: number;
  rules: AlertRuleItem[];
}

export interface TelegramSubscriptionItem {
  id: string;
  chat_id: string;
  username: string | null;
  is_verified: boolean;
  is_active: boolean;
  subscribed_at: string;
  last_notified_at: string | null;
}

export interface TelegramSubscriptionsResponse {
  count: number;
  subscriptions: TelegramSubscriptionItem[];
}

export interface AlertDeliveryItem {
  id: string;
  channel_code: string;
  rule_id: string | null;
  subscription_id: string | null;
  status: string;
  message_preview: string;
  error_message: string | null;
  sent_at: string;
}

export interface AlertDeliveriesResponse {
  count: number;
  deliveries: AlertDeliveryItem[];
}

export interface TelegramTestResponse {
  ok: boolean;
  error_message: string | null;
}
