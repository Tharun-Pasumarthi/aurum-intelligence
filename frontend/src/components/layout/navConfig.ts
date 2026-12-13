import type { LucideIcon } from "lucide-react";
import {
  Activity,
  BarChart3,
  Bell,
  CalendarClock,
  CandlestickChart,
  Database,
  FileCheck2,
  LayoutDashboard,
  Newspaper,
  Sparkles,
} from "lucide-react";

export type PageId =
  | "overview"
  | "live-markets"
  | "historical-analysis"
  | "economic-calendar"
  | "news-intelligence"
  | "ai-forecasts"
  | "prediction-audit"
  | "model-performance"
  | "alerts-telegram"
  | "data-sources";

export interface NavItem {
  id: PageId;
  label: string;
  section: "Markets" | "Intelligence" | "Forecasting" | "Operations";
  icon: LucideIcon;
}

export const NAV_ITEMS: NavItem[] = [
  { id: "overview", label: "Overview", section: "Markets", icon: LayoutDashboard },
  { id: "live-markets", label: "Live Markets", section: "Markets", icon: CandlestickChart },
  {
    id: "historical-analysis",
    label: "Historical Analysis",
    section: "Markets",
    icon: BarChart3,
  },
  {
    id: "economic-calendar",
    label: "Economic Calendar",
    section: "Intelligence",
    icon: CalendarClock,
  },
  {
    id: "news-intelligence",
    label: "News Intelligence",
    section: "Intelligence",
    icon: Newspaper,
  },
  { id: "ai-forecasts", label: "AI Forecasts", section: "Forecasting", icon: Sparkles },
  { id: "prediction-audit", label: "Prediction Audit", section: "Forecasting", icon: FileCheck2 },
  {
    id: "model-performance",
    label: "Model Performance",
    section: "Forecasting",
    icon: Activity,
  },
  { id: "alerts-telegram", label: "Alerts & Telegram", section: "Operations", icon: Bell },
  { id: "data-sources", label: "Data Sources", section: "Operations", icon: Database },
];
