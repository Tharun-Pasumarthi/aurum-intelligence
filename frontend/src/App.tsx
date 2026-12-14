import { useEffect, useState } from "react";
import { AppShell } from "./components/layout/AppShell";
import { NAV_ITEMS, type PageId } from "./components/layout/navConfig";
import { AIForecastsPage } from "./pages/AIForecastsPage";
import { AlertsTelegramPage } from "./pages/AlertsTelegramPage";
import { DataSourcesPage } from "./pages/DataSourcesPage";
import { EconomicCalendarPage } from "./pages/EconomicCalendarPage";
import { HistoricalAnalysisPage } from "./pages/HistoricalAnalysisPage";
import { LiveMarketsPage } from "./pages/LiveMarketsPage";
import { ModelPerformancePage } from "./pages/ModelPerformancePage";
import { NewsIntelligencePage } from "./pages/NewsIntelligencePage";
import { OverviewPage } from "./pages/OverviewPage";
import { PredictionAuditPage } from "./pages/PredictionAuditPage";

const VALID_PAGES = new Set<string>(NAV_ITEMS.map((i) => i.id));

function readPageFromHash(): PageId {
  const hash = window.location.hash.replace(/^#\/?/, "");
  return VALID_PAGES.has(hash) ? (hash as PageId) : "overview";
}

export default function App() {
  const [activePage, setActivePage] = useState<PageId>(readPageFromHash);

  useEffect(() => {
    const onHashChange = () => setActivePage(readPageFromHash());
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  const navigate = (page: PageId) => {
    window.location.hash = `#/${page}`;
    setActivePage(page);
  };

  const renderPage = () => {
    switch (activePage) {
      case "overview":
        return <OverviewPage />;
      case "live-markets":
        return <LiveMarketsPage />;
      case "historical-analysis":
        return <HistoricalAnalysisPage />;
      case "economic-calendar":
        return <EconomicCalendarPage />;
      case "news-intelligence":
        return <NewsIntelligencePage />;
      case "ai-forecasts":
        return <AIForecastsPage />;
      case "prediction-audit":
        return <PredictionAuditPage />;
      case "model-performance":
        return <ModelPerformancePage />;
      case "alerts-telegram":
        return <AlertsTelegramPage />;
      case "data-sources":
        return <DataSourcesPage />;
    }
  };

  return (
    <AppShell activePage={activePage} onNavigate={navigate}>
      {renderPage()}
    </AppShell>
  );
}
